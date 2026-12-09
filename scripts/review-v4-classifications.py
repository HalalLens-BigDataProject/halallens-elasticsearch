import json
import csv

from pathlib import Path
from collections import Counter

OUTPUT = Path("output")
ANALYSIS = OUTPUT / "analysis"


def normalize(term):
    term = term.strip().lower()

    if term.startswith("en:"):
        term = term[3:]

    return " ".join(term.split())


with (OUTPUT / "knowledge-base-v4-expanded.json").open(
    encoding="utf-8"
) as file:
    records = json.load(file)


lookup = {}
records_by_id = {}

for record in records:

    identifier = record["ingredient_id"]
    records_by_id[identifier] = record

    terms = (
        [record["ingredient_name"]]
        + record.get("aliases", [])
        + record.get("e_numbers", [])
    )

    for term in terms:
        lookup[normalize(term)] = identifier


frequencies = Counter()

with (ANALYSIS / "ingredient-frequency.csv").open(
    encoding="utf-8"
) as file:

    for row in csv.DictReader(file):

        term = normalize(row["term"])
        count = int(row["product_frequency"])

        candidates = {
            term,
            term.replace("-", " ")
        }

        matches = {
            lookup[candidate]
            for candidate in candidates
            if candidate in lookup
        }

        if len(matches) != 1:
            continue

        identifier = next(iter(matches))

        record = records_by_id[identifier]

        if record["classification"] == "NEEDS_VERIFICATION":
            frequencies[identifier] += count


review = []

for identifier, count in frequencies.most_common():

    record = records_by_id[identifier]

    review.append({
        "ingredient_id": identifier,
        "ingredient_name": record["ingredient_name"],
        "aliases": record.get("aliases", []),
        "e_numbers": record.get("e_numbers", []),
        "frequency": count,
        "classification": record["classification"],
        "origin": record["origin"],
        "reason": record["reason"],
        "evidence": record.get("evidence", [])
    })


with (ANALYSIS / "v4-classification-review.json").open(
    "w", encoding="utf-8"
) as file:

    json.dump(review, file, indent=2, ensure_ascii=False)


with (ANALYSIS / "v4-classification-review.csv").open(
    "w", newline="", encoding="utf-8"
) as file:

    writer = csv.writer(file)

    writer.writerow([
        "ingredient_id",
        "ingredient_name",
        "frequency",
        "classification",
        "origin"
    ])

    for item in review:

        writer.writerow([
            item["ingredient_id"],
            item["ingredient_name"],
            item["frequency"],
            item["classification"],
            item["origin"]
        ])


total = sum(frequencies.values())

print("Records requiring review:", len(review))
print("Total occurrences requiring review:", total)

print("\nPriority impact:")

for limit in [25, 50, 100, 200, 500]:

    covered = sum(
        item["frequency"]
        for item in review[:limit]
    )

    print(
        "Top", limit,
        "| Occurrences:", covered,
        "| Review workload coverage:",
        round(100 * covered / total, 2) if total else 0,
        "%"
    )


print("\nTop 200 ingredients requiring classification:")

for index, item in enumerate(review[:200], 1):

    print(
        index,
        "|", item["ingredient_name"],
        "|", item["frequency"]
    )


print("\nAlias conflicts:")

with (ANALYSIS / "v4-alias-conflicts.json").open(
    encoding="utf-8"
) as file:

    print(json.dumps(json.load(file), indent=2))

print("\nClassification review generated successfully.")
