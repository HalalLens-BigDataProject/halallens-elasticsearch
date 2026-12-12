import argparse
import csv
import hashlib
import json
import math
import statistics

from collections import Counter
from pathlib import Path

from es_connection import BASE_URL, PROJECT_ROOT, request


INDEX = "products-v5"

KB_VERSION = (
    "924b161d88fbb7fa311a653a9463b259543"
    "144e31425e4598adb4fb8e2e8dec1"
)

STATUSES = [
    "HALAL",
    "HARAM",
    "MUSHBOOH",
    "NEEDS_VERIFICATION"
]

CATEGORIES = {
    "halal": "ingredients_halal",
    "haram": "ingredients_haram",
    "suspect": "ingredients_suspect",
    "unknown": "unknown_ingredients",
    "needs_verification": "ingredients_needs_verification"
}

METRICS = [
    "ingredient_count",
    "matched_ingredient_count",
    "unknown_ingredient_count",
    "exact_lookup_count",
    "avoided_lookup_count",
    "bloom_filter_hits",
    "bloom_filter_misses",
    "bloom_false_positives"
]


def percentage(a, b):
    return a / b * 100 if b else None


def load_source(path):
    products = {}

    with path.open(encoding="utf-8-sig") as file:
        for line in file:
            if not line.strip():
                continue

            product = json.loads(line)
            barcode = product["code"]

            if not isinstance(barcode, str) or not barcode:
                raise ValueError("Invalid source barcode.")

            if barcode in products:
                raise ValueError("Duplicate source barcode: " + barcode)

            products[barcode] = product

    return products


def read_index(index):
    response = request(
        "POST",
        "/" + index + "/_search?scroll=5m",
        {
            "size": 500,
            "sort": ["_doc"],
            "track_total_hits": True
        }
    )

    scroll_id = response.get("_scroll_id")

    try:
        while True:
            hits = response["hits"]["hits"]

            if not hits:
                break

            for hit in hits:
                yield hit["_source"]

            response = request(
                "POST",
                "/_search/scroll",
                {
                    "scroll": "5m",
                    "scroll_id": scroll_id
                }
            )

            scroll_id = response.get("_scroll_id", scroll_id)

    finally:
        if scroll_id:
            request(
                "DELETE",
                "/_search/scroll",
                {"scroll_id": [scroll_id]}
            )


def save_json(path, data):
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )


def save_frequency(path, counter):
    with path.open(
        "w", encoding="utf-8-sig", newline=""
    ) as file:

        writer = csv.writer(file)
        writer.writerow(["ingredient", "product_count"])
        writer.writerows(counter.most_common())


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--source",
        type=Path,
        default=Path.home() / "Downloads/products_100k_v2.jsonl"
    )

    parser.add_argument(
        "--preflight",
        action="store_true"
    )

    args = parser.parse_args()

    server = request("GET", "/")
    es_version = server["version"]["number"]

    if not es_version.startswith("9."):
        raise RuntimeError("Expected Elasticsearch 9.")

    source = load_source(args.source)

    count = request(
        "GET",
        "/" + INDEX + "/_count"
    )["count"]

    kb_count = request(
        "GET",
        "/knowledge-base-v5/_count"
    )["count"]

    mapping = request(
        "GET",
        "/" + INDEX + "/_mapping"
    )[INDEX]["mappings"]["properties"]

    required = set(METRICS) | set(CATEGORIES.values()) | {
        "barcode",
        "product_id",
        "halal_status",
        "ingredients_text",
        "knowledge_base_version",
        "classification_version",
        "is_test_data",
        "processing_time_ms"
    }

    missing = required - set(mapping)

    print("Elasticsearch:", BASE_URL)
    print("Version:", es_version)
    print("Source products:", len(source))
    print("Indexed products:", count)
    print("Knowledge base records:", kb_count)
    print("Missing mapping fields:", sorted(missing))

    if missing:
        raise RuntimeError("Required mapping fields missing.")

    if len(source) != 100000 or count != 100000:
        raise RuntimeError("Unexpected dataset size.")

    if kb_count != 3595:
        raise RuntimeError("Unexpected knowledge base size.")

    if args.preflight:
        print("PREFLIGHT PASSED.")
        return

    errors = Counter()
    statuses = Counter()
    versions = Counter()
    classifier_versions = Counter()
    metrics = Counter()

    category_counts = Counter()

    frequencies = {
        category: Counter()
        for category in CATEGORIES
    }

    barcodes = set()
    product_ids = set()
    times = []
    product_statuses = []

    processed = 0

    for product in read_index(INDEX):

        processed += 1

        barcode = product.get("barcode")
        product_id = product.get("product_id")
        status = product.get("halal_status")

        if not barcode:
            errors["missing_barcode"] += 1
        elif barcode in barcodes:
            errors["duplicate_barcode"] += 1

        barcodes.add(barcode)

        if not product_id:
            errors["missing_product_id"] += 1
        elif product_id in product_ids:
            errors["duplicate_product_id"] += 1

        product_ids.add(product_id)

        if barcode not in source:
            errors["unexpected_barcode"] += 1
        elif product.get("ingredients_text") != source[barcode].get(
            "ingredients_text"
        ):
            errors["original_text_mismatch"] += 1

        if not product.get("ingredients_text"):
            errors["missing_original_text"] += 1

        if status not in STATUSES:
            errors["invalid_status"] += 1

        statuses[str(status)] += 1

        versions[str(product.get("knowledge_base_version"))] += 1

        classifier_versions[
            str(product.get("classification_version"))
        ] += 1

        if product.get("is_test_data") is not False:
            errors["unexpected_test_data"] += 1

        values = {}

        for field in METRICS:
            value = product.get(field)

            if type(value) is not int or value < 0:
                errors["invalid_" + field] += 1
                value = 0

            values[field] = value
            metrics[field] += value

        if (
            values["matched_ingredient_count"]
            + values["unknown_ingredient_count"]
            != values["ingredient_count"]
        ):
            errors["ingredient_count_mismatch"] += 1

        if (
            values["bloom_filter_hits"]
            != values["exact_lookup_count"]
        ):
            errors["bloom_hit_mismatch"] += 1

        if (
            values["bloom_filter_misses"]
            != values["avoided_lookup_count"]
        ):
            errors["bloom_miss_mismatch"] += 1

        if (
            values["bloom_false_positives"]
            > values["exact_lookup_count"]
        ):
            errors["invalid_false_positive_count"] += 1

        categories = {}

        for category, field in CATEGORIES.items():

            terms = product.get(field)

            if not isinstance(terms, list):
                errors["invalid_array_" + field] += 1
                terms = []

            valid = [
                term for term in terms
                if isinstance(term, str) and term.strip()
            ]

            if len(valid) != len(terms):
                errors["invalid_terms_" + field] += 1

            unique = set(valid)

            if len(unique) != len(valid):
                errors["duplicate_terms_" + field] += 1

            categories[category] = unique

            category_counts[category] += len(unique)
            frequencies[category].update(unique)

        if (
            len(categories["unknown"])
            != values["unknown_ingredient_count"]
        ):
            errors["unknown_count_mismatch"] += 1

        if categories["haram"]:
            expected = "HARAM"

        elif categories["suspect"]:
            expected = "MUSHBOOH"

        elif (
            categories["unknown"]
            or categories["needs_verification"]
            or not categories["halal"]
        ):
            expected = "NEEDS_VERIFICATION"

        else:
            expected = "HALAL"

        if status != expected:
            errors["classification_priority_mismatch"] += 1

        elapsed = product.get("processing_time_ms")

        if (
            isinstance(elapsed, (int, float))
            and not isinstance(elapsed, bool)
            and math.isfinite(elapsed)
            and elapsed >= 0
        ):
            times.append(elapsed)
        else:
            errors["invalid_processing_time"] += 1

        product_statuses.append({
            "barcode": barcode,
            "halal_status": status
        })

        if processed % 10000 == 0:
            print("Validated:", processed, "/", count)

    missing_barcodes = set(source) - barcodes
    unexpected_barcodes = barcodes - set(source)

    if missing_barcodes:
        errors["missing_source_products"] = len(missing_barcodes)

    if unexpected_barcodes:
        errors["unexpected_indexed_products"] = len(unexpected_barcodes)

    if versions != Counter({KB_VERSION: count}):
        errors["knowledge_base_version_mismatch"] += 1

    if classifier_versions != Counter({"5.0": count}):
        errors["classification_version_mismatch"] += 1

    if processed != count:
        errors["document_count_mismatch"] += 1

    exact = metrics["exact_lookup_count"]
    avoided = metrics["avoided_lookup_count"]
    false_positives = metrics["bloom_false_positives"]

    candidates = exact + avoided

    total = metrics["ingredient_count"]
    matched = metrics["matched_ingredient_count"]
    unknown = metrics["unknown_ingredient_count"]

    summary = {
        "validation": {
            "validation_passed": not errors,
            "elasticsearch_version": es_version,
            "source_rows": len(source),
            "indexed_products": processed,
            "unique_barcodes": len(barcodes),
            "unique_product_ids": len(product_ids),
            "knowledge_base_versions": dict(versions),
            "classification_versions": dict(classifier_versions),
            "errors": dict(errors)
        },

        "classification": {
            "counts": {
                status: statuses[status]
                for status in STATUSES
            },
            "percentages": {
                status: percentage(statuses[status], processed)
                for status in STATUSES
            }
        },

        "ingredient_matching": {
            "total_ingredients": total,
            "matched_ingredients": matched,
            "unknown_ingredients": unknown,
            "coverage_percent": percentage(matched, total)
        },

        "ingredient_categories": dict(category_counts),

        "bloom_filter": {
            "known_terms": 6185,
            "target_false_positive_probability": 0.001,
            "total_candidate_lookups": candidates,
            "exact_lookups": exact,
            "avoided_lookups": avoided,
            "false_positives": false_positives,
            "bloom_hits": metrics["bloom_filter_hits"],
            "bloom_misses": metrics["bloom_filter_misses"],
            "lookup_reduction_percent": percentage(
                avoided, candidates
            ),
            "observed_false_positive_rate_percent": percentage(
                false_positives,
                avoided + false_positives
            )
        },

        "processing": {
            "total_product_processing_time_ms": sum(times),
            "average_product_processing_time_ms": (
                statistics.mean(times) if times else None
            ),
            "median_product_processing_time_ms": (
                statistics.median(times) if times else None
            ),
            "maximum_product_processing_time_ms": (
                max(times) if times else None
            ),
            "p95_product_processing_time_ms": (
                sorted(times)[math.ceil(len(times) * 0.95) - 1]
                if times else None
            )
        },

        "top_ingredients": {
            category: counter.most_common(20)
            for category, counter in frequencies.items()
        },

        "notes": [
            "Ingredient coverage is not halal classification accuracy.",
            "Ingredient category counts represent unique terms per product.",
            "Candidate lookups may exceed ingredient occurrences.",
            "Workload FPR assumes Bloom-negative candidates are true negatives.",
            "Product processing time is not streaming wall-clock time.",
            "Full Kafka payload agreement requires separate validation."
        ]
    }

    validation_dir = PROJECT_ROOT / "output/validation"
    validation_dir.mkdir(parents=True, exist_ok=True)

    save_json(
        validation_dir / "v5-dataset-validation.json",
        summary["validation"]
    )

    print(json.dumps(summary, indent=2, ensure_ascii=False))

    if errors:
        raise RuntimeError("FINAL DATASET VALIDATION FAILED.")

    output = PROJECT_ROOT / "results/evaluation"
    output.mkdir(parents=True, exist_ok=True)

    save_json(
        output / "v5-full-dataset-evaluation.json",
        summary
    )

    for category, counter in frequencies.items():
        save_frequency(
            output / ("v5-" + category + "-ingredients.csv"),
            counter
        )

    with (
        output / "v5-product-statuses.csv"
    ).open("w", encoding="utf-8", newline="") as file:

        writer = csv.DictWriter(
            file,
            fieldnames=["barcode", "halal_status"]
        )

        writer.writeheader()
        writer.writerows(product_statuses)

    print("V5 FULL DATASET EVALUATION PASSED.")
    print("Results directory:", output)


if __name__ == "__main__":
    main()