import csv
import json
import re
import hashlib
import requests

from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

OUTPUT = Path("output")
ANALYSIS = OUTPUT / "analysis"
TAXONOMIES = OUTPUT / "taxonomies"

OFF_URL = "https://static.openfoodfacts.org/data/taxonomies/"
IFANCA_URL = "https://ifanca.org/resources/halal-shoppers-guide-to-ingredients/"

NOW = datetime.now(timezone.utc).isoformat()


def normalize(term):
    term = term.strip().lower()
    term = re.sub(r"^en:", "", term)
    return re.sub(r"\s+", " ", term)


def candidates(term):
    term = normalize(term)
    return {term, term.replace("-", " ")}


def read_json(path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def write_json(path, data):
    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def load_v3():
    response = requests.get(
        "http://localhost:9200/knowledge-base-v3/_search",
        params={"size": 10000, "track_total_hits": "true"},
        timeout=60
    )

    response.raise_for_status()

    data = response.json()
    hits = data["hits"]["hits"]

    assert not data["timed_out"]
    assert data["_shards"]["failed"] == 0
    assert len(hits) == data["hits"]["total"]["value"]
    assert len(hits) == 847

    return [hit["_source"] for hit in hits]


def record_terms(record):
    terms = (
        [record["ingredient_name"]]
        + record.get("aliases", [])
        + record.get("e_numbers", [])
    )

    return {normalize(term) for term in terms}


def build_lookup(records):
    lookup = {}

    for record in records:
        for term in record_terms(record):
            if term in lookup:
                if lookup[term] != record["ingredient_id"]:
                    raise ValueError("Conflicting term: " + term)

            lookup[term] = record["ingredient_id"]

    return lookup


def is_known(term, lookup):
    return bool(candidates(term) & lookup.keys())


def make_record(term, name, status, origin, reason,
                evidence, e_numbers=None, aliases=None):

    identifier = hashlib.sha256(
        term.encode("utf-8")
    ).hexdigest()[:24]

    return {
        "ingredient_id": "v4-" + identifier,
        "ingredient_name": name,
        "aliases": sorted(set(aliases or [])),
        "e_numbers": e_numbers or [],
        "classification": status,
        "origin": origin,
        "is_verified": False,
        "requires_verification": status != "HALAL",
        "reason": reason,
        "evidence": evidence,
        "updated_at": NOW
    }


def add_record(record, records, lookup):
    terms = record_terms(record)

    if any(term in lookup for term in terms):
        return False

    records.append(record)

    for term in terms:
        lookup[term] = record["ingredient_id"]

    return True


def read_frequency(category):
    path = ANALYSIS / (category + "-frequency.csv")

    with path.open(encoding="utf-8") as file:
        return [
            (row["term"], int(row["product_frequency"]))
            for row in csv.DictReader(file)
        ]


def measure_coverage(rows, lookup):
    total = sum(count for _, count in rows)

    matched = sum(
        count for term, count in rows
        if is_known(term, lookup)
    )

    return {
        "total_occurrences": total,
        "matched_occurrences": matched,
        "unresolved_occurrences": total - matched,
        "coverage_percent": round(
            100 * matched / total, 4
        ) if total else 0
    }


records = load_v3()

records.sort(key=lambda row: row["ingredient_id"])

lookup = build_lookup(records)

ingredient_taxonomy = read_json(
    TAXONOMIES / "ingredients.json"
)

additive_taxonomy = read_json(
    TAXONOMIES / "additives.json"
)

ingredient_rows = read_frequency("ingredient")
additive_rows = read_frequency("additive")

before = {
    "ingredients": measure_coverage(ingredient_rows, lookup),
    "additives": measure_coverage(additive_rows, lookup)
}

added = Counter()
identity_catalog = []
review_queue = []


def taxonomy_evidence(category, term):
    return {
        "title": "Open Food Facts taxonomy",
        "source": "Open Food Facts",
        "url": OFF_URL + category + ".json",
        "description": (
            "Ingredient identity reference for " + term
            + ". This source does not establish halal status."
        )
    }


sensitive_ingredients = {
    "en:flavouring",
    "en:cheese",
    "en:broth",
    "en:fat",
    "en:oil-and-fat",
    "en:emulsifier",
    "en:colour"
}


for term, frequency in additive_rows:

    if is_known(term, lookup):
        continue

    entry = additive_taxonomy.get(term)

    if not entry:
        review_queue.append({
            "term": term,
            "frequency": frequency,
            "category": "additive",
            "reason": "Taxonomy identity unavailable"
        })
        continue

    code = normalize(term)

    if not re.fullmatch(r"e\d{3,4}[a-z0-9]*", code):
        review_queue.append({
            "term": term,
            "frequency": frequency,
            "category": "additive",
            "reason": "Non-standard additive identifier"
        })
        continue

    name = entry.get("name", {}).get("en", code)

    record = make_record(
        term=term,
        name=name.lower(),
        status="NEEDS_VERIFICATION",
        origin="unknown",
        reason=(
            "Additive identity recognized. "
            "Halal status and manufacturing origin "
            "require independent verification."
        ),
        evidence=[taxonomy_evidence("additives", term)],
        e_numbers=[code]
    )

    if add_record(record, records, lookup):
        added["additives"] += 1


for term, frequency in ingredient_rows:

    if is_known(term, lookup):
        continue

    entry = ingredient_taxonomy.get(term)

    if not entry:
        review_queue.append({
            "term": term,
            "frequency": frequency,
            "category": "ingredient",
            "reason": "Taxonomy identity unavailable"
        })
        continue

    name = entry.get("name", {}).get("en", term)

    identity_catalog.append({
        "term": term,
        "name": name,
        "frequency": frequency,
        "parents": entry.get("parents", []),
        "has_children": bool(entry.get("children")),
        "vegan": entry.get("vegan", {}).get("en"),
        "vegetarian": entry.get("vegetarian", {}).get("en")
    })

    if term not in sensitive_ingredients:
        continue

    record = make_record(
        term=term,
        name=normalize(term).replace("-", " "),
        status="NEEDS_VERIFICATION",
        origin="unknown",
        reason=(
            "Ingredient identity is known, but its origin "
            "or manufacturing process requires verification."
        ),
        evidence=[
            taxonomy_evidence("ingredients", term),
            {
                "title": "Halal Shopper's Guide",
                "source": "IFANCA",
                "url": IFANCA_URL,
                "description": (
                    "General guidance for investigating "
                    "ingredients of uncertain origin."
                )
            }
        ]
    )

    if add_record(record, records, lookup):
        added["sensitive_ingredients"] += 1


lookup = build_lookup(records)

after = {
    "ingredients": measure_coverage(ingredient_rows, lookup),
    "additives": measure_coverage(additive_rows, lookup)
}

records.sort(key=lambda row: row["ingredient_id"])

summary = {
    "v3_records": 847,
    "v4_candidate_records": len(records),
    "unique_lookup_terms": len(lookup),
    "added_records": dict(added),
    "classification_distribution": dict(
        Counter(row["classification"] for row in records)
    ),
    "before": before,
    "after": after,
    "taxonomy_recognized_unmatched_terms": len(identity_catalog),
    "review_queue_size": len(review_queue)
}

write_json(
    OUTPUT / "knowledge-base-v4-candidate.json",
    records
)

write_json(
    ANALYSIS / "ingredient-identity-catalog.json",
    identity_catalog
)

write_json(
    ANALYSIS / "v4-review-queue.json",
    review_queue
)

write_json(
    ANALYSIS / "knowledge-base-v4-build-summary.json",
    summary
)

print(json.dumps(summary, indent=2))

print("\nTop recognized ingredients requiring enrichment:")

for item in identity_catalog[:100]:
    print(
        item["term"],
        item["frequency"],
        "vegan:", item["vegan"],
        "vegetarian:", item["vegetarian"]
    )