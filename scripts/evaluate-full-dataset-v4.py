import json
import csv
import requests

from pathlib import Path
from collections import Counter

BASE_URL = "http://127.0.0.1:9200"
INDEX = "products-v4"

VERSION = (
    "1e6ff57a9d42c26990a3d28acce0d775"
    "bcdbf8fabb0f10e12974f650370dd8cb"
)

SOURCE = (
    Path.home() / "Downloads" / "products_100k_v2.jsonl"
)

OUTPUT = Path("output/evaluation")
OUTPUT.mkdir(parents=True, exist_ok=True)

session = requests.Session()


def request(method, endpoint, body=None):

    response = session.request(
        method,
        BASE_URL + endpoint,
        json=body,
        timeout=120
    )

    response.raise_for_status()

    result = response.json()

    if result.get("timed_out"):
        raise RuntimeError("Elasticsearch request timed out")

    if result.get("_shards", {}).get("failed", 0):
        raise RuntimeError("Elasticsearch shard failure")

    return result


fields = [
    "product_id",
    "barcode",
    "halal_status",
    "knowledge_base_version",
    "ingredient_count",
    "matched_ingredient_count",
    "unknown_ingredient_count",
    "exact_lookup_count",
    "avoided_lookup_count",
    "bloom_filter_hits",
    "bloom_filter_misses",
    "bloom_false_positives",
    "processing_time_ms",
    "unknown_ingredients",
    "flagged_ingredients",
    "is_test_data"
]

statuses = Counter()
versions = Counter()
unknown_terms = Counter()
flagged_terms = Counter()

barcodes = set()
product_ids = set()

totals = Counter()

processed = 0
duplicate_barcodes = 0
duplicate_product_ids = 0
missing_barcodes = 0
missing_product_ids = 0
test_products = 0
invalid_metrics = 0

required_numeric_fields = [
    "ingredient_count",
    "matched_ingredient_count",
    "unknown_ingredient_count",
    "exact_lookup_count",
    "avoided_lookup_count",
    "bloom_filter_hits",
    "bloom_filter_misses",
    "bloom_false_positives",
    "processing_time_ms"
]

result = request(
    "POST",
    "/" + INDEX + "/_search?scroll=2m",
    {
        "size": 1000,
        "sort": ["_doc"],
        "track_total_hits": True,
        "_source": fields,
        "query": {"match_all": {}}
    }
)

scroll_id = result["_scroll_id"]
expected_count = result["hits"]["total"]["value"]

try:

    while result["hits"]["hits"]:

        for hit in result["hits"]["hits"]:

            product = hit["_source"]
            processed += 1

            barcode = str(
                product.get("barcode") or ""
            ).strip()

            product_id = str(
                product.get("product_id") or ""
            ).strip()

            if not barcode:
                missing_barcodes += 1
            elif barcode in barcodes:
                duplicate_barcodes += 1
            else:
                barcodes.add(barcode)

            if not product_id:
                missing_product_ids += 1
            elif product_id in product_ids:
                duplicate_product_ids += 1
            else:
                product_ids.add(product_id)

            statuses[
                product.get("halal_status", "MISSING")
            ] += 1

            versions[
                product.get("knowledge_base_version", "MISSING")
            ] += 1

            if product.get("is_test_data"):
                test_products += 1

            if any(
                field not in product
                or product[field] is None
                for field in required_numeric_fields
            ):
                invalid_metrics += 1

            for field in required_numeric_fields:

                totals[field] += product.get(field) or 0

            unknown_terms.update({
                str(term)
                for term in (
                    product.get("unknown_ingredients") or []
                )
            })

            flagged_terms.update({
                str(item["name"])
                for item in (
                    product.get("flagged_ingredients") or []
                )
                if item.get("name")
            })

        if processed % 10000 == 0:
            print("Analyzed:", processed, "/", expected_count)

        result = request(
            "POST",
            "/_search/scroll",
            {
                "scroll": "2m",
                "scroll_id": scroll_id
            }
        )

        scroll_id = result.get("_scroll_id", scroll_id)

finally:

    request(
        "DELETE",
        "/_search/scroll",
        {"scroll_id": [scroll_id]}
    )


assert processed == expected_count

source_barcodes = set()
source_rows = 0

with SOURCE.open(encoding="utf-8") as file:

    for line in file:

        if not line.strip():
            continue

        product = json.loads(line)
        source_rows += 1

        barcode = str(
            product.get("code") or ""
        ).strip()

        if barcode:
            source_barcodes.add(barcode)


missing_from_index = source_barcodes - barcodes
unexpected_in_index = barcodes - source_barcodes

exact = totals["exact_lookup_count"]
avoided = totals["avoided_lookup_count"]
false_positives = totals["bloom_false_positives"]

candidates = exact + avoided

true_negatives = avoided
negative_candidates = true_negatives + false_positives


def percentage(value, total):

    return round(
        100 * value / total, 6
    ) if total else 0


validation = {
    "source_rows": source_rows,
    "source_unique_barcodes": len(source_barcodes),
    "indexed_products": processed,
    "unique_barcodes": len(barcodes),
    "unique_product_ids": len(product_ids),
    "duplicate_barcodes": duplicate_barcodes,
    "duplicate_product_ids": duplicate_product_ids,
    "missing_barcodes": missing_barcodes,
    "missing_product_ids": missing_product_ids,
    "missing_products_from_index": len(missing_from_index),
    "unexpected_products_in_index": len(unexpected_in_index),
    "test_products": test_products,
    "invalid_metrics": invalid_metrics,
    "knowledge_base_versions": dict(versions),
    "all_products_use_v4": (
        dict(versions) == {VERSION: processed}
    )
}

summary = {
    "validation": validation,
    "classification": {
        "counts": dict(statuses),
        "percentages": {
            status: percentage(count, processed)
            for status, count in statuses.items()
        }
    },
    "ingredient_matching": {
        "total_ingredients": totals["ingredient_count"],
        "matched_ingredients": totals["matched_ingredient_count"],
        "unknown_ingredients": totals["unknown_ingredient_count"],
        "coverage_percent": percentage(
            totals["matched_ingredient_count"],
            totals["ingredient_count"]
        )
    },
    "bloom_filter": {
        "target_false_positive_probability": 0.001,
        "total_candidate_lookups": candidates,
        "exact_lookups": exact,
        "avoided_lookups": avoided,
        "bloom_hits": totals["bloom_filter_hits"],
        "bloom_misses": totals["bloom_filter_misses"],
        "false_positives": false_positives,
        "lookup_reduction_percent": percentage(
            avoided, candidates
        ),
        "observed_false_positive_rate_percent": percentage(
            false_positives, negative_candidates
        ),
        "estimated_exact_lookup_reduction_factor": round(
            candidates / exact, 6
        ) if exact else None
    },
    "processing": {
        "total_product_processing_time_ms": round(
            totals["processing_time_ms"], 4
        ),
        "average_product_processing_time_ms": round(
            totals["processing_time_ms"] / processed, 4
        ) if processed else None
    }
}


def save_json(path, data):

    path.write_text(
        json.dumps(
            data,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )


save_json(
    OUTPUT / "v4-full-dataset-evaluation.json",
    summary
)

save_json(
    OUTPUT / "v4-product-validation.json",
    validation
)

save_json(
    OUTPUT / "v4-missing-products.json",
    sorted(missing_from_index)
)

save_json(
    OUTPUT / "v4-unexpected-products.json",
    sorted(unexpected_in_index)
)


def save_frequency(filename, counter):

    with (OUTPUT / filename).open(
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.writer(file)

        writer.writerow([
            "ingredient",
            "product_frequency"
        ])

        writer.writerows(counter.most_common())


save_frequency(
    "v4-unknown-ingredients.csv",
    unknown_terms
)

save_frequency(
    "v4-flagged-ingredients.csv",
    flagged_terms
)

print("\nFINAL DATASET EVALUATION")
print(json.dumps(summary, indent=2))

print("\nTop 20 unknown ingredients:")

for term, count in unknown_terms.most_common(20):
    print(term, "|", count)

print("\nTop 20 flagged ingredients:")

for term, count in flagged_terms.most_common(20):
    print(term, "|", count)

print("\nEvaluation files saved to:", OUTPUT)

passed = (
    source_rows == 100000
    and len(source_barcodes) == 100000
    and processed == 100000
    and len(barcodes) == 100000
    and len(product_ids) == 100000
    and duplicate_barcodes == 0
    and duplicate_product_ids == 0
    and missing_barcodes == 0
    and missing_product_ids == 0
    and not missing_from_index
    and not unexpected_in_index
    and test_products == 0
    and invalid_metrics == 0
    and validation["all_products_use_v4"]
    and set(statuses).issubset({
        "HALAL",
        "HARAM",
        "MUSHBOOH",
        "NEEDS_VERIFICATION"
    })
)

assert passed, "Final dataset validation failed"

print("\nFINAL DATASET VALIDATION PASSED")
