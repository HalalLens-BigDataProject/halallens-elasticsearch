import json
import csv
import re

from pathlib import Path
from collections import Counter, defaultdict
from urllib.request import Request, urlopen

BASE_URL = "http://127.0.0.1:9200"

RAW_PATH = (
    Path.home()
    / "Downloads"
    / "products_100k_v2.jsonl"
)

KB_PATH = Path(
    "data/processed/knowledge-base-v5.json"
)

OUTPUT = Path("output/analysis/v5")
OUTPUT.mkdir(parents=True, exist_ok=True)


def normalize(value):

    value = str(value).strip().lower()

    return " ".join(value.split())


def candidates(value):

    value = normalize(value)

    value = value.removeprefix("en:").strip()

    spaced = normalize(
        value.replace("-", " ")
    )

    return list(dict.fromkeys(
        term for term in [value, spaced]
        if term
    ))


records = json.loads(
    KB_PATH.read_text(encoding="utf-8-sig")
)

lookup = {}

for record in records:

    terms = (
        [record["ingredient_name"]]
        + record.get("aliases", [])
        + record.get("e_numbers", [])
    )

    for term in terms:

        key = normalize(term)

        if key in lookup:

            assert (
                lookup[key]["ingredient_id"]
                == record["ingredient_id"]
            ), "Conflicting term: " + key

        lookup[key] = record


def resolve(term):

    matches = {}

    for candidate in candidates(term):

        record = lookup.get(candidate)

        if record:

            matches[record["ingredient_id"]] = record

    if not matches:

        return "UNKNOWN", None

    if len(matches) > 1:

        return "AMBIGUOUS", None

    record = next(iter(matches.values()))

    return record["classification"], record


def request(method, endpoint, body=None):

    data = None

    if body is not None:

        data = json.dumps(body).encode("utf-8")

    req = Request(
        BASE_URL + endpoint,
        data=data,
        method=method,
        headers={
            "Content-Type": "application/json"
        }
    )

    with urlopen(req, timeout=120) as response:

        result = json.load(response)

    if result.get("timed_out"):

        raise RuntimeError("Request timed out")

    if result.get("_shards", {}).get("failed", 0):

        raise RuntimeError("Shard failure")

    return result


raw_ingredients = Counter()
raw_additives = Counter()

raw_products = 0
raw_barcodes = set()

print("\nReading complete raw dataset...")

with RAW_PATH.open(
    encoding="utf-8-sig"
) as file:

    for line in file:

        if not line.strip():

            continue

        product = json.loads(line)

        raw_products += 1

        raw_barcodes.add(
            str(product.get("code", "")).strip()
        )

        raw_ingredients.update(
            set(
                normalize(term)
                for term in (
                    product.get("ingredients_tags") or []
                )
                if term
            )
        )

        raw_additives.update(
            set(
                normalize(term)
                for term in (
                    product.get("additives_tags") or []
                )
                if term
            )
        )

assert raw_products == 100000
assert len(raw_barcodes) == 100000
assert "" not in raw_barcodes

print("Raw products:", raw_products)

print(
    "Unique raw ingredients:",
    len(raw_ingredients)
)

print(
    "Unique raw additives:",
    len(raw_additives)
)


clean_ingredients = Counter()
clean_additives = Counter()

product_statuses = defaultdict(Counter)

examples = defaultdict(list)

clean_products = 0
clean_barcodes = set()

result = request(
    "POST",
    "/products-v4/_search?scroll=3m",
    {
        "size": 500,
        "sort": ["_doc"],
        "_source": [
            "barcode",
            "product_name",
            "ingredients_text",
            "ingredients",
            "additives",
            "halal_status"
        ],
        "query": {
            "match_all": {}
        }
    }
)

scroll_id = result["_scroll_id"]

print("\nReading complete cleaned dataset...")

try:

    while result["hits"]["hits"]:

        for hit in result["hits"]["hits"]:

            product = hit["_source"]

            clean_products += 1

            barcode = str(
                product.get("barcode", "")
            ).strip()

            clean_barcodes.add(barcode)

            ingredients = {
                normalize(term)
                for term in (
                    product.get("ingredients") or []
                )
                if term
            }

            additives = {
                normalize(term)
                for term in (
                    product.get("additives") or []
                )
                if term
            }

            clean_ingredients.update(ingredients)
            clean_additives.update(additives)

            for term in ingredients | additives:

                product_statuses[term][
                    product["halal_status"]
                ] += 1

                if len(examples[term]) < 3:

                    examples[term].append({
                        "barcode": barcode,
                        "product_name": product.get(
                            "product_name"
                        ),
                        "ingredients_text": product.get(
                            "ingredients_text"
                        )
                    })

            if clean_products % 10000 == 0:

                print(
                    "Clean products analyzed:",
                    clean_products
                )

        result = request(
            "POST",
            "/_search/scroll",
            {
                "scroll": "3m",
                "scroll_id": scroll_id
            }
        )

        scroll_id = result["_scroll_id"]

finally:

    request(
        "DELETE",
        "/_search/scroll",
        {
            "scroll_id": [scroll_id]
        }
    )

assert clean_products == 100000
assert len(clean_barcodes) == 100000
assert raw_barcodes == clean_barcodes


noise_terms = {
    "contains one and more of the following",
    "contains less than 2 of",
    "contains 2 and less of each of the following",
    "contains 2 and less of the following",
    "less than 2 of",
    "contains less than 2 of the following",
    "to preserve freshness",
    "to promote color retention",
    "to retard spoilage",
    "ingredients"
}


def review_category(term, status):

    normalized = normalize(
        term.removeprefix("en:")
        .replace("-", " ")
    )

    if normalized in noise_terms:

        return "POSSIBLE_LABEL_ARTIFACT"

    if re.fullmatch(
        r"\d+(?:[.,]\d+)?",
        normalized
    ):

        return "NUMERIC_ARTIFACT"

    if status == "UNKNOWN":

        return "IDENTITY_REVIEW"

    if status == "AMBIGUOUS":

        return "MATCH_CONFLICT"

    if status == "NEEDS_VERIFICATION":

        return "EVIDENCE_REVIEW"

    if status == "MUSHBOOH":

        return "SOURCE_REVIEW"

    return "REFERENCE_AUDIT"


all_terms = (
    set(raw_ingredients)
    | set(raw_additives)
    | set(clean_ingredients)
    | set(clean_additives)
)

rows = []

status_counts = Counter()
review_counts = Counter()

for term in all_terms:

    status, record = resolve(term)

    category = review_category(
        term, status
    )

    statuses = product_statuses[term]

    row = {
        "term": term,

        "normalized_candidates": json.dumps(
            candidates(term),
            ensure_ascii=False
        ),

        "raw_ingredient_frequency":
            raw_ingredients[term],

        "raw_additive_frequency":
            raw_additives[term],

        "clean_ingredient_frequency":
            clean_ingredients[term],

        "clean_additive_frequency":
            clean_additives[term],

        "clean_product_frequency":
            sum(statuses.values()),

        "halal_products":
            statuses["HALAL"],

        "haram_products":
            statuses["HARAM"],

        "mushbooh_products":
            statuses["MUSHBOOH"],

        "needs_verification_products":
            statuses["NEEDS_VERIFICATION"],

        "current_classification": status,

        "ingredient_id":
            record["ingredient_id"]
            if record else "",

        "canonical_name":
            record["ingredient_name"]
            if record else "",

        "origin":
            record.get("origin", "")
            if record else "",

        "reason":
            record.get("reason", "")
            if record else "",

        "evidence": json.dumps(
            record.get("evidence", [])
            if record else [],
            ensure_ascii=False
        ),

        "review_category": category
    }

    rows.append(row)

    status_counts[status] += 1
    review_counts[category] += 1


rows.sort(
    key=lambda row: (
        -row["clean_product_frequency"],
        -row["raw_ingredient_frequency"],
        row["term"]
    )
)


def write_csv(name, selected):

    with (OUTPUT / name).open(
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0].keys())
        )

        writer.writeheader()
        writer.writerows(selected)


write_csv(
    "complete-ingredient-inventory.csv",
    rows
)

write_csv(
    "unknown-ingredients.csv",
    [
        row for row in rows
        if row["current_classification"]
        in {"UNKNOWN", "AMBIGUOUS"}
    ]
)

write_csv(
    "mushbooh-ingredients.csv",
    [
        row for row in rows
        if row["current_classification"]
        == "MUSHBOOH"
    ]
)

write_csv(
    "verification-ingredients.csv",
    [
        row for row in rows
        if row["current_classification"]
        == "NEEDS_VERIFICATION"
    ]
)

write_csv(
    "label-artifacts.csv",
    [
        row for row in rows
        if row["review_category"] in {
            "POSSIBLE_LABEL_ARTIFACT",
            "NUMERIC_ARTIFACT"
        }
    ]
)

write_csv(
    "halal-ingredients.csv",
    [
        row for row in rows
        if row["current_classification"]
        == "HALAL"
    ]
)

write_csv(
    "haram-ingredients.csv",
    [
        row for row in rows
        if row["current_classification"]
        == "HARAM"
    ]
)

with (
    OUTPUT / "ingredient-context-examples.jsonl"
).open(
    "w",
    encoding="utf-8"
) as file:

    for term, products in examples.items():

        file.write(
            json.dumps({
                "term": term,
                "examples": products
            }, ensure_ascii=False)
            + "\n"
        )


summary = {
    "raw_products": raw_products,
    "clean_products": clean_products,
    "barcode_agreement": True,

    "unique_raw_ingredients":
        len(raw_ingredients),

    "unique_raw_additives":
        len(raw_additives),

    "unique_clean_ingredients":
        len(clean_ingredients),

    "unique_clean_additives":
        len(clean_additives),

    "total_unique_terms":
        len(all_terms),

    "knowledge_base_records":
        len(records),

    "knowledge_base_lookup_terms":
        len(lookup),

    "classification_distribution":
        dict(status_counts),

    "review_categories":
        dict(review_counts)
}

(OUTPUT / "inventory-summary.json").write_text(
    json.dumps(summary, indent=2),
    encoding="utf-8"
)

print("\n===== COMPLETE INVENTORY SUMMARY =====")

print(json.dumps(summary, indent=2))

for status in [
    "UNKNOWN",
    "AMBIGUOUS",
    "MUSHBOOH",
    "NEEDS_VERIFICATION"
]:

    print("\n===== TOP TERMS:", status, "=====")

    selected = [
        row for row in rows
        if row["current_classification"] == status
    ]

    for row in selected[:40]:

        print(
            row["term"],
            "| Products:",
            row["clean_product_frequency"],
            "| Canonical:",
            row["canonical_name"]
        )

print("\nOutput directory:", OUTPUT)

print("\nCOMPLETE INGREDIENT INVENTORY PASSED.")
