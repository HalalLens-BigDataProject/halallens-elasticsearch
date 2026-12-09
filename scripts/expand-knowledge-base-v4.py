import json
import csv
import hashlib

from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

OUTPUT = Path("output")
ANALYSIS = OUTPUT / "analysis"

NOW = datetime.now(timezone.utc).isoformat()

SOURCE_URL = (
    "https://static.openfoodfacts.org/"
    "data/taxonomies/ingredients.json"
)


def read_json(path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def write_json(path, data):
    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)


def normalize(term):
    term = term.strip().lower()

    if term.startswith("en:"):
        term = term[3:]

    return " ".join(term.split())


def candidates(term):
    term = normalize(term)

    return {
        term,
        term.replace("-", " ")
    }


def record_terms(record):
    terms = (
        [record["ingredient_name"]]
        + record.get("aliases", [])
        + record.get("e_numbers", [])
    )

    return {normalize(term) for term in terms}


records = read_json(
    OUTPUT / "knowledge-base-v4-candidate.json"
)

catalog = read_json(
    ANALYSIS / "ingredient-identity-catalog.json"
)

taxonomy = read_json(
    OUTPUT / "taxonomies/ingredients.json"
)

lookup = {}

for record in records:
    for term in record_terms(record):
        if term in lookup:
            assert (
                lookup[term]["ingredient_id"]
                == record["ingredient_id"]
            )

        lookup[term] = record


def find_matches(term):
    matches = {}

    for candidate in candidates(term):
        if candidate in lookup:
            record = lookup[candidate]
            matches[record["ingredient_id"]] = record

    return list(matches.values())


added = 0
skipped = 0
conflicts = []

initial_count = len(records)

catalog.sort(
    key=lambda item: item["frequency"],
    reverse=True
)

for item in catalog:

    tag = item["term"]

    if find_matches(tag):
        skipped += 1
        continue

    entry = taxonomy.get(tag)

    if not entry:
        skipped += 1
        continue

    canonical = normalize(tag).replace("-", " ")

    name = normalize(
        entry.get("name", {}).get("en", canonical)
    )

    aliases = {normalize(tag)}

    if name != canonical:
        aliases.add(name)

    terms = aliases | {canonical}

    overlapping = [
        term for term in terms
        if term in lookup
    ]

    if overlapping:
        conflicts.append({
            "tag": tag,
            "name": name,
            "frequency": item["frequency"],
            "overlapping_terms": overlapping
        })
        continue

    identifier = hashlib.sha256(
        tag.encode("utf-8")
    ).hexdigest()[:24]

    record = {
        "ingredient_id": "v4-tax-" + identifier,
        "ingredient_name": canonical,
        "aliases": sorted(aliases - {canonical}),
        "e_numbers": [],
        "classification": "NEEDS_VERIFICATION",
        "origin": "unknown",
        "is_verified": False,
        "requires_verification": True,
        "reason": (
            "Ingredient identity recognized using "
            "Open Food Facts taxonomy. "
            "Halal classification requires "
            "independent supporting evidence."
        ),
        "evidence": [
            {
                "title": "Open Food Facts taxonomy",
                "source": "Open Food Facts",
                "url": SOURCE_URL,
                "description": (
                    "Identity reference: " + tag
                    + ". Not a halal certification source."
                )
            }
        ],
        "updated_at": NOW
    }

    records.append(record)

    for term in record_terms(record):
        lookup[term] = record

    added += 1


def evaluate(category):

    total = 0
    recognized = 0
    unresolved = 0
    ambiguous = 0

    distribution = Counter()

    path = ANALYSIS / (category + "-frequency.csv")

    with path.open(encoding="utf-8") as file:

        for row in csv.DictReader(file):

            term = row["term"]
            count = int(row["product_frequency"])

            total += count

            matches = find_matches(term)

            if not matches:
                unresolved += count
                continue

            if len(matches) > 1:
                ambiguous += count
                continue

            recognized += count

            status = matches[0]["classification"]
            distribution[status] += count

    return {
        "total_occurrences": total,
        "recognized_occurrences": recognized,
        "unresolved_occurrences": unresolved,
        "ambiguous_occurrences": ambiguous,
        "identity_coverage_percent": round(
            100 * recognized / total, 4
        ),
        "classification_occurrences": dict(distribution),
        "halal_haram_label_coverage_percent": round(
            100 * (
                distribution["HALAL"]
                + distribution["HARAM"]
            ) / total,
            4
        )
    }


ids = [record["ingredient_id"] for record in records]

assert len(ids) == len(set(ids))

records.sort(
    key=lambda record: record["ingredient_id"]
)

summary = {
    "initial_records": initial_count,
    "additional_records": added,
    "skipped_records": skipped,
    "alias_conflicts": len(conflicts),
    "total_records": len(records),
    "unique_lookup_terms": len(lookup),
    "classification_distribution": dict(
        Counter(
            record["classification"]
            for record in records
        )
    ),
    "ingredients": evaluate("ingredient"),
    "additives": evaluate("additive")
}

write_json(
    OUTPUT / "knowledge-base-v4-expanded.json",
    records
)

write_json(
    ANALYSIS / "v4-alias-conflicts.json",
    conflicts
)

write_json(
    ANALYSIS / "knowledge-base-v4-expanded-summary.json",
    summary
)

print(json.dumps(summary, indent=2))

print("\nKnowledge Base V4 expansion completed.")
