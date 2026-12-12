import csv
import json

from pathlib import Path
from collections import Counter, defaultdict

root = Path("output/analysis/v5")

records = json.loads(
    (root / "identity-resolution/knowledge-base-v5.json")
    .read_text(encoding="utf-8-sig")
)

frequencies = Counter()
examples = defaultdict(list)

with (root / "complete-ingredient-inventory.csv").open(
    encoding="utf-8-sig"
) as file:

    for row in csv.DictReader(file):

        identifier = row.get("ingredient_id", "")

        if not identifier:
            continue

        frequency = int(
            row.get("clean_product_frequency") or 0
        )

        frequencies[identifier] += frequency

        examples[identifier].append({
            "term": row["term"],
            "frequency": frequency
        })

results = []

for record in records:

    identifier = record["ingredient_id"]

    results.append({
        "ingredient_id": identifier,
        "ingredient_name": record["ingredient_name"],
        "classification": record["classification"],
        "origin": record["origin"],
        "requires_verification": record["requires_verification"],
        "is_verified": record["is_verified"],
        "term_product_frequency": frequencies[identifier],
        "reason": record["reason"],
        "e_numbers": record.get("e_numbers", []),
        "aliases": record.get("aliases", []),
        "evidence": record.get("evidence", []),
        "observed_terms": sorted(
            examples[identifier],
            key=lambda item: -item["frequency"]
        )
    })

results.sort(
    key=lambda row: -row["term_product_frequency"]
)

output = root / "classification-review"

output.mkdir(parents=True, exist_ok=True)

(output / "complete-classification-review.json").write_text(
    json.dumps(results, ensure_ascii=False, indent=2),
    encoding="utf-8"
)

for status in [
    "HALAL",
    "HARAM",
    "MUSHBOOH",
    "NEEDS_VERIFICATION"
]:

    subset = [
        row for row in results
        if row["classification"] == status
    ]

    (output / (status.lower() + ".json")).write_text(
        json.dumps(subset, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    print(status, "| Records:", len(subset))

print("\nTOTAL RECORDS:", len(results))
print("CLASSIFICATION REVIEW DATA READY.")
