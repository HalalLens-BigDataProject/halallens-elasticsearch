import json
from pathlib import Path
from urllib.request import Request, urlopen

BASE_URL = "http://127.0.0.1:9200"

def request(endpoint, body=None):

    data = None if body is None else json.dumps(body).encode("utf-8")

    req = Request(
        BASE_URL + endpoint,
        data=data,
        headers={"Content-Type": "application/json"}
    )

    with urlopen(req, timeout=120) as response:
        return json.load(response)


print("\n===== PRODUCT CLASSIFICATION =====")

result = request(
    "/products-v4/_search",
    {
        "size": 0,
        "aggs": {
            "statuses": {
                "terms": {
                    "field": "halal_status",
                    "size": 10
                }
            }
        }
    }
)

for bucket in result["aggregations"]["statuses"]["buckets"]:
    print(bucket["key"], ":", bucket["doc_count"])


report = {}

for status in ["MUSHBOOH", "NEEDS_VERIFICATION", "HARAM"]:

    print("\n===== TOP INGREDIENTS:", status, "=====")

    result = request(
        "/products-v4/_search",
        {
            "size": 0,
            "query": {
                "term": {
                    "halal_status": status
                }
            },
            "aggs": {
                "flagged": {
                    "nested": {
                        "path": "flagged_ingredients"
                    },
                    "aggs": {
                        "matching_status": {
                            "filter": {
                                "term": {
                                    "flagged_ingredients.classification": status
                                }
                            },
                            "aggs": {
                                "ingredients": {
                                    "terms": {
                                        "field": "flagged_ingredients.name",
                                        "size": 30
                                    },
                                    "aggs": {
                                        "products": {
                                            "reverse_nested": {}
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    )

    buckets = (
        result["aggregations"]["flagged"]
        ["matching_status"]["ingredients"]["buckets"]
    )

    report[status] = []

    for bucket in buckets:

        row = {
            "ingredient": bucket["key"],
            "occurrences": bucket["doc_count"],
            "affected_products": bucket["products"]["doc_count"]
        }

        report[status].append(row)

        print(
            row["ingredient"],
            "| Occurrences:", row["occurrences"],
            "| Products:", row["affected_products"]
        )


print("\n===== UNKNOWN INGREDIENTS =====")

result = request(
    "/products-v4/_search",
    {
        "size": 0,
        "aggs": {
            "unknown": {
                "terms": {
                    "field": "unknown_ingredients",
                    "size": 30
                }
            }
        }
    }
)

report["unknown"] = result["aggregations"]["unknown"]["buckets"]

for bucket in report["unknown"]:
    print(bucket["key"], "| Products:", bucket["doc_count"])


records = json.loads(
    Path("data/processed/knowledge-base-v4.json")
    .read_text(encoding="utf-8-sig")
)

print("\n===== KNOWLEDGE BASE REASONS =====")

top_names = {
    row["ingredient"].lower().strip()
    for status in ["MUSHBOOH", "NEEDS_VERIFICATION", "HARAM"]
    for row in report[status]
}

details = []

for record in records:

    name = record["ingredient_name"].lower().strip()

    if name in top_names:

        detail = {
            "name": record["ingredient_name"],
            "classification": record["classification"],
            "origin": record.get("origin"),
            "reason": record.get("reason"),
            "aliases": record.get("aliases", []),
            "evidence": record.get("evidence", [])
        }

        details.append(detail)

        print("\nIngredient:", detail["name"])
        print("Status:", detail["classification"])
        print("Origin:", detail["origin"])
        print("Reason:", detail["reason"])


report["knowledge_base_details"] = details

output = Path("output/analysis")
output.mkdir(parents=True, exist_ok=True)

(output / "v4-classification-diagnosis.json").write_text(
    json.dumps(report, indent=2, ensure_ascii=False),
    encoding="utf-8"
)

print("\nCLASSIFICATION DIAGNOSIS COMPLETED.")
