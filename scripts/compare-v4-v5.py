import csv
import json
import requests
from pathlib import Path
from collections import Counter

V4_URL = "http://127.0.0.1:9200"
V5_URL = "http://127.0.0.1:9201"

V4_INDEX = "products-v4"
V5_INDEX = "products-v5"

OUTPUT = Path("results/evaluation")
OUTPUT.mkdir(parents=True, exist_ok=True)

session = requests.Session()

def fetch_products(base_url, index):
    url = base_url + "/" + index + "/_search"
    response = session.post(
        url,
        params={"scroll": "2m"},
        json={
            "size": 1000,
            "sort": ["_doc"],
            "query": {"match_all": {}}
        },
        timeout=120
    )
    response.raise_for_status()
    data = response.json()

    products = {}
    duplicates = []
    total = 0
    scroll_id = data.get("_scroll_id")

    try:
        while True:
            hits = data["hits"]["hits"]

            if not hits:
                break

            for hit in hits:
                total += 1
                product = hit["_source"]
                barcode = product.get("barcode")

                if not barcode:
                    continue

                barcode = str(barcode)

                if barcode in products:
                    duplicates.append(barcode)
                else:
                    products[barcode] = product

            print(index, "retrieved:", total)

            if not scroll_id:
                break

            response = session.post(
                base_url + "/_search/scroll",
                json={"scroll": "2m", "scroll_id": scroll_id},
                timeout=120
            )
            response.raise_for_status()
            data = response.json()
            scroll_id = data.get("_scroll_id")

    finally:
        if scroll_id:
            session.delete(
                base_url + "/_search/scroll",
                json={"scroll_id": [scroll_id]},
                timeout=30
            )

    return products, duplicates, total


def category_counts(products):
    fields = {
        "HALAL": "ingredients_halal",
        "HARAM": "ingredients_haram",
        "SUSPECT": "ingredients_suspect",
        "UNKNOWN": "unknown_ingredients",
        "NEEDS_VERIFICATION": "ingredients_needs_verification"
    }

    result = Counter()

    for product in products.values():
        for category, field in fields.items():
            result[category] += len(product.get(field) or [])

    return dict(result)


def status_counts(products):
    return dict(Counter(
        str(p.get("halal_status", "MISSING")).upper()
        for p in products.values()
    ))


print("\n========== FETCHING V4 ==========")
v4, dup4, total4 = fetch_products(V4_URL, V4_INDEX)

print("\n========== FETCHING V5 ==========")
v5, dup5, total5 = fetch_products(V5_URL, V5_INDEX)

v4_codes = set(v4)
v5_codes = set(v5)

common = v4_codes & v5_codes
v4_only = v4_codes - v5_codes
v5_only = v5_codes - v4_codes

status_transitions = Counter()
changed_categories = Counter()
changed_products = []

for barcode in sorted(common):
    old = v4[barcode]
    new = v5[barcode]

    old_status = str(old.get("halal_status", "MISSING")).upper()
    new_status = str(new.get("halal_status", "MISSING")).upper()

    if old_status != new_status:
        status_transitions[(old_status, new_status)] += 1

    categories = [
        "ingredients_halal",
        "ingredients_haram",
        "ingredients_suspect",
        "unknown_ingredients",
        "ingredients_needs_verification"
    ]

    changes = {}

    for field in categories:
        old_values = set(old.get(field) or [])
        new_values = set(new.get(field) or [])

        added = sorted(new_values - old_values)
        removed = sorted(old_values - new_values)

        if added or removed:
            changes[field] = {
                "added": added,
                "removed": removed
            }
            changed_categories[field] += 1

    if old_status != new_status or changes:
        changed_products.append({
            "barcode": barcode,
            "v4_status": old_status,
            "v5_status": new_status,
            "ingredient_changes": changes
        })


metrics = {}

for version, products in [("V4", v4), ("V5", v5)]:
    metrics[version] = {}

    for field in [
        "exact_lookup_count",
        "avoided_lookup_count",
        "bloom_false_positives",
        "processing_time_ms",
        "ingredient_count",
        "unknown_ingredient_count"
    ]:
        values = [
            p[field]
            for p in products.values()
            if isinstance(p.get(field), (int, float))
        ]

        metrics[version][field] = {
            "total": sum(values),
            "average": round(sum(values) / len(values), 4) if values else None
        }


summary = {
    "comparison": "HalalLens V4 vs V5",
    "datasets": {
        "V4": {
            "documents": total4,
            "unique_barcodes": len(v4_codes),
            "duplicate_barcodes": len(dup4)
        },
        "V5": {
            "documents": total5,
            "unique_barcodes": len(v5_codes),
            "duplicate_barcodes": len(dup5)
        }
    },
    "barcode_comparison": {
        "common_products": len(common),
        "v4_only": len(v4_only),
        "v5_only": len(v5_only),
        "exact_same_product_set": v4_codes == v5_codes
    },
    "classification": {
        "v4": status_counts(v4),
        "v5": status_counts(v5),
        "transitions": {
            old + " -> " + new: count
            for (old, new), count in status_transitions.items()
        }
    },
    "ingredient_categories": {
        "v4": category_counts(v4),
        "v5": category_counts(v5),
        "products_with_category_changes": dict(changed_categories)
    },
    "metrics": metrics,
    "changed_products": len(changed_products)
}

with open(OUTPUT / "v4-v5-comparison.json", "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=2, ensure_ascii=False)

with open(OUTPUT / "v4-v5-status-transitions.csv", "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(
        f,
        fieldnames=["barcode", "v4_status", "v5_status", "ingredient_changes"]
    )
    writer.writeheader()

    for p in changed_products:
        writer.writerow({
            "barcode": p["barcode"],
            "v4_status": p["v4_status"],
            "v5_status": p["v5_status"],
            "ingredient_changes": json.dumps(
                p["ingredient_changes"], ensure_ascii=False
            )
        })

with open(OUTPUT / "v4-v5-barcode-differences.csv", "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.writer(f)
    writer.writerow(["barcode", "version"])

    for barcode in sorted(v4_only):
        writer.writerow([barcode, "V4_ONLY"])

    for barcode in sorted(v5_only):
        writer.writerow([barcode, "V5_ONLY"])

print("\n========== COMPARISON RESULTS ==========")
print(json.dumps(summary, indent=2, ensure_ascii=False))

print("\n========== FILES CREATED ==========")
print(OUTPUT / "v4-v5-comparison.json")
print(OUTPUT / "v4-v5-status-transitions.csv")
print(OUTPUT / "v4-v5-barcode-differences.csv")

print("\nV4 VS V5 COMPARISON COMPLETED.")
