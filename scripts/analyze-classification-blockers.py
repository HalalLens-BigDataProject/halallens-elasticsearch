import json
from collections import Counter
from pathlib import Path
from urllib.request import Request, urlopen

BASE_URL = "http://127.0.0.1:9200"

def request(method, endpoint, body=None):

    data = None

    if body is not None:
        data = json.dumps(body).encode("utf-8")

    req = Request(
        BASE_URL + endpoint,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"}
    )

    with urlopen(req, timeout=120) as response:
        return json.load(response)


def normalize(value):

    value = value.lower().strip()
    value = value.removeprefix("en:")
    value = value.replace("-", " ")

    return " ".join(value.split())


generic_lecithin = {
    "lecithin",
    "lecithins",
    "e322",
    "e322i",
    "e322i lecithin"
}

plant_lecithin = {
    "soy lecithin",
    "soya lecithin",
    "sunflower lecithin",
    "rapeseed lecithin",
    "gmo free soy lecithin",
    "non gmo sunflower lecithin",
    "soya and sunflower lecithin"
}

noise = {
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

counts = Counter()
only_mushbooh = Counter()
pairs = Counter()
noise_counts = Counter()
examples = []

result = request(
    "POST",
    "/products-v4/_search?scroll=2m",
    {
        "size": 500,
        "sort": ["_doc"],
        "_source": [
            "product_name",
            "barcode",
            "halal_status",
            "ingredients",
            "additives",
            "ingredients_text",
            "flagged_ingredients",
            "unknown_ingredients"
        ],
        "query": {"match_all": {}}
    }
)

scroll_id = result["_scroll_id"]

try:

    while result["hits"]["hits"]:

        for hit in result["hits"]["hits"]:

            product = hit["_source"]

            counts["products"] += 1

            terms = {
                normalize(term)
                for term in (
                    product.get("ingredients", [])
                    + product.get("additives", [])
                )
            }

            unknown = {
                normalize(term)
                for term in product.get(
                    "unknown_ingredients", []
                )
            }

            suspicious = {
                normalize(record["name"])
                for record in product.get(
                    "flagged_ingredients", []
                )
                if record["classification"] == "MUSHBOOH"
            }

            status = product["halal_status"]

            if status == "MUSHBOOH":

                if len(suspicious) == 1:

                    name = next(iter(suspicious))
                    only_mushbooh[name] += 1

            general = terms & generic_lecithin
            specific = terms & plant_lecithin

            if general:
                counts["generic_lecithin"] += 1

            if specific:
                counts["plant_lecithin"] += 1

            if general and specific:

                counts["both_lecithin_types"] += 1

                for g in general:
                    for s in specific:
                        pairs[g + " | " + s] += 1

                if status == "MUSHBOOH":

                    counts["both_in_mushbooh"] += 1

                    if suspicious and suspicious <= generic_lecithin:

                        counts["only_generic_lecithin_mushbooh"] += 1

                if len(examples) < 10:

                    examples.append({
                        "name": product.get("product_name"),
                        "barcode": product.get("barcode"),
                        "status": status,
                        "generic_terms": sorted(general),
                        "specific_terms": sorted(specific),
                        "ingredients_text": product.get(
                            "ingredients_text"
                        ),
                        "suspicious": sorted(suspicious),
                        "unknown": sorted(unknown)
                    })

            artifacts = unknown & noise

            if artifacts:

                counts["products_with_noise"] += 1

                for term in artifacts:
                    noise_counts[term] += 1

                if unknown <= noise:

                    counts["only_noise_unknown"] += 1

        result = request(
            "POST",
            "/_search/scroll",
            {
                "scroll": "2m",
                "scroll_id": scroll_id
            }
        )

        scroll_id = result["_scroll_id"]

finally:

    request(
        "DELETE",
        "/_search/scroll",
        {"scroll_id": [scroll_id]}
    )

assert counts["products"] == 100000

report = {
    "counts": dict(counts),
    "single_mushbooh_blockers": only_mushbooh.most_common(30),
    "lecithin_pairs": pairs.most_common(30),
    "noise_terms": noise_counts.most_common(),
    "examples": examples
}

output = Path("output/analysis")
output.mkdir(parents=True, exist_ok=True)

(output / "v4-classification-blockers.json").write_text(
    json.dumps(report, indent=2, ensure_ascii=False),
    encoding="utf-8"
)

print("\n===== SUMMARY =====")

for key, value in counts.items():
    print(key, ":", value)

print("\n===== SINGLE MUSHBOOH BLOCKERS =====")

for name, count in only_mushbooh.most_common(30):
    print(name, ":", count)

print("\n===== LECITHIN PAIRS =====")

for name, count in pairs.most_common(20):
    print(name, ":", count)

print("\n===== NOISE TERMS =====")

for name, count in noise_counts.most_common():
    print(name, ":", count)

print("\n===== PRODUCT EXAMPLES =====")

for example in examples[:5]:
    print(json.dumps(
        example,
        indent=2,
        ensure_ascii=True
    ))

print("\nCLASSIFICATION BLOCKER ANALYSIS COMPLETED.")
