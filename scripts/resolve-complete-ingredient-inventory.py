import json
import csv
import re
import unicodedata

from pathlib import Path
from collections import Counter, defaultdict

OUTPUT = Path("output/analysis/v5")

RAW_PATH = (
    Path.home()
    / "Downloads"
    / "products_100k_v2.jsonl"
)

def normalize(value):

    value = unicodedata.normalize(
        "NFKC", str(value)
    ).casefold().strip()

    value = re.sub(r"[-_]+", " ", value)

    return " ".join(value.split())


taxonomy = {}
name_index = defaultdict(set)

print("Loading taxonomy files...")

for filename in ["ingredients.json", "additives.json"]:

    path = Path("output/taxonomies") / filename

    records = json.loads(
        path.read_text(encoding="utf-8-sig")
    )

    for key, record in records.items():

        identity = filename + "|" + key

        taxonomy[identity] = record

        name_index[normalize(key)].add(identity)

        for language, name in record.get("name", {}).items():

            if not isinstance(name, str):

                continue

            term = normalize(language + ":" + name)

            name_index[term].add(identity)


print("Taxonomy records:", len(taxonomy))
print("Indexed taxonomy names:", len(name_index))

raw_products = {}

print("\nLoading original product context...")

with RAW_PATH.open(encoding="utf-8-sig") as file:

    for line in file:

        if not line.strip():
            continue

        product = json.loads(line)

        barcode = str(product["code"]).strip()

        raw_products[barcode] = {
            "product_name": product.get("product_name"),
            "ingredients_text": product.get("ingredients_text"),
            "ingredients_tags": product.get("ingredients_tags", []),
            "additives_tags": product.get("additives_tags", [])
        }

assert len(raw_products) == 100000

counts = Counter()

context_path = OUTPUT / "ingredient-context-examples.jsonl"

target_path = OUTPUT / "ingredient-context-restored.jsonl"

with context_path.open(encoding="utf-8-sig") as source:

    with target_path.open("w", encoding="utf-8") as target:

        for line in source:

            row = json.loads(line)

            for example in row["examples"]:

                barcode = str(example["barcode"]).strip()

                original = raw_products.get(barcode)

                if original is None:

                    counts["missing_product"] += 1
                    continue

                example["ingredients_text"] = (
                    original["ingredients_text"]
                )

                counts["restored_examples"] += 1

                if example["ingredients_text"]:

                    counts["non_empty_text"] += 1

            target.write(
                json.dumps(row, ensure_ascii=False) + "\n"
            )

assert counts["missing_product"] == 0

assert (
    counts["restored_examples"]
    == counts["non_empty_text"]
)

print("\nAnalyzing all ingredient terms...")

with (
    OUTPUT / "complete-ingredient-inventory.csv"
).open(encoding="utf-8-sig") as file:

    inventory = list(csv.DictReader(file))

assert len(inventory) == 50683

results = []
resolution_counts = Counter()
unknown_resolution = Counter()
frequency_counts = Counter()

for row in inventory:

    term = row["term"]

    key = normalize(term)

    matches = sorted(name_index.get(key, set()))

    if len(matches) == 1:

        status = "EXACT_TAXONOMY_IDENTITY"

    elif len(matches) > 1:

        status = "AMBIGUOUS_TAXONOMY_IDENTITY"

    else:

        status = "NO_TAXONOMY_IDENTITY"

    identities = []

    for identity in matches:

        record = taxonomy[identity]

        identities.append({
            "identity": identity,
            "names": record.get("name", {}),
            "parents": record.get("parents", []),
            "vegan": record.get("vegan", {}),
            "vegetarian": record.get("vegetarian", {})
        })

    resolution_counts[status] += 1

    if row["current_classification"] == "UNKNOWN":

        unknown_resolution[status] += 1

        frequency_counts[status] += int(
            row["clean_product_frequency"]
        )

    row["identity_resolution"] = status

    row["taxonomy_identities"] = json.dumps(
        identities,
        ensure_ascii=False
    )

    results.append(row)

with (
    OUTPUT / "complete-taxonomy-resolution.csv"
).open("w", newline="", encoding="utf-8-sig") as file:

    writer = csv.DictWriter(
        file,
        fieldnames=list(results[0].keys())
    )

    writer.writeheader()
    writer.writerows(results)

summary = {
    "raw_products": len(raw_products),
    "analyzed_terms": len(results),
    "context_restoration": dict(counts),
    "taxonomy_records": len(taxonomy),
    "taxonomy_resolution": dict(resolution_counts),
    "unknown_term_resolution": dict(unknown_resolution),
    "unknown_term_product_frequencies": dict(frequency_counts)
}

(OUTPUT / "taxonomy-resolution-summary.json").write_text(
    json.dumps(summary, indent=2),
    encoding="utf-8"
)

print("\n===== FINAL SUMMARY =====")

print(json.dumps(summary, indent=2))

print("\n===== TOP UNKNOWN RESOLVED TERMS =====")

resolved = [
    row for row in results
    if row["current_classification"] == "UNKNOWN"
    and row["identity_resolution"] == "EXACT_TAXONOMY_IDENTITY"
]

resolved.sort(
    key=lambda row: -int(row["clean_product_frequency"])
)

for row in resolved[:40]:

    print(
        row["term"],
        "| Products:",
        row["clean_product_frequency"],
        "| Identity:",
        json.loads(row["taxonomy_identities"])[0]["identity"]
    )

print("\nTAXONOMY RESOLUTION COMPLETED.")
