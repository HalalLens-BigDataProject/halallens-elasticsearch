import csv
import json
import unicodedata

from pathlib import Path
from collections import defaultdict, Counter

root = Path("output/analysis/v5")

source = root / "refinement/knowledge-base-v5.json"

records = json.loads(
    source.read_text(encoding="utf-8-sig")
)

with (root / "complete-taxonomy-resolution.csv").open(
    encoding="utf-8-sig"
) as file:

    inventory = list(csv.DictReader(file))


def normalize(value):

    return " ".join(
        value.strip().lower().split()
    )


def candidates(value):

    original = normalize(value)

    compatible = normalize(
        unicodedata.normalize("NFKC", original)
    )

    result = set()

    for term in [original, compatible]:

        term = term.removeprefix("en:").strip()

        result.add(term)

        result.add(
            normalize(term.replace("-", " "))
        )

    return {term for term in result if term}


def record_terms(record):

    return (
        [record["ingredient_name"]]
        + record.get("aliases", [])
        + record.get("e_numbers", [])
    )


lookup = defaultdict(set)

by_id = {
    record["ingredient_id"]: record
    for record in records
}

for record in records:

    for term in record_terms(record):

        lookup[normalize(term)].add(
            record["ingredient_id"]
        )


def owners(term):

    result = set()

    for candidate in candidates(term):

        result.update(lookup.get(candidate, set()))

    return result


changes = []
unresolved = []

for row in inventory:

    if row["current_classification"] != "UNKNOWN":
        continue

    if row["identity_resolution"] != "EXACT_TAXONOMY_IDENTITY":
        continue

    term = row["term"]

    identities = json.loads(
        row["taxonomy_identities"]
    )

    identity = identities[0]

    canonical = identity["identity"].split("|", 1)[1]

    references = [canonical]

    english = identity.get("names", {}).get("en")

    if english:
        references.append(english)

    matched = set()

    for reference in references:
        matched.update(owners(reference))

    if len(matched) != 1:

        unresolved.append({
            "term": term,
            "taxonomy_identity": canonical,
            "reason": "No unique knowledge base record"
        })

        continue

    identifier = next(iter(matched))

    record = by_id[identifier]

    alias = normalize(term).removeprefix("en:")

    existing = owners(alias)

    if existing - {identifier}:

        unresolved.append({
            "term": term,
            "reason": "Conflicting alias"
        })

        continue

    if existing == {identifier}:
        continue

    record.setdefault("aliases", []).append(alias)

    lookup[alias].add(identifier)

    changes.append({
        "term": term,
        "alias": alias,
        "ingredient_id": identifier,
        "canonical_name": record["ingredient_name"],
        "classification": record["classification"],
        "taxonomy_identity": canonical,
        "product_frequency": int(
            row["clean_product_frequency"]
        )
    })


output = root / "identity-resolution"

output.mkdir(parents=True, exist_ok=True)

(output / "knowledge-base-v5.json").write_text(
    json.dumps(records, indent=2, ensure_ascii=False),
    encoding="utf-8"
)

(output / "identity-resolution-changes.json").write_text(
    json.dumps(changes, indent=2, ensure_ascii=False),
    encoding="utf-8"
)

(output / "unresolved-identities.json").write_text(
    json.dumps(unresolved, indent=2, ensure_ascii=False),
    encoding="utf-8"
)

summary = {
    "records": len(records),
    "added_aliases": len(changes),
    "unresolved_identities": len(unresolved),
    "classification_changes": 0,
    "potentially_affected_term_product_occurrences": sum(
        item["product_frequency"]
        for item in changes
    ),
    "classification_distribution": dict(
        Counter(
            record["classification"]
            for record in records
        )
    )
}

(output / "identity-resolution-summary.json").write_text(
    json.dumps(summary, indent=2),
    encoding="utf-8"
)

print(json.dumps(summary, indent=2))

print("\nADDED ALIASES:")

for change in changes:

    print(
        change["term"],
        "->",
        change["canonical_name"],
        "|",
        change["classification"]
    )

print("\nIDENTITY RESOLUTION COMPLETED.")
