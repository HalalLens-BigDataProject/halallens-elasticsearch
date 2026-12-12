import json
from pathlib import Path
from collections import Counter

from es_connection import request, BASE_URL, PROJECT_ROOT

PRODUCTS = "products-v5"
KB = "knowledge-base-v5"

results = []


def search(index, body):
    return request("POST", "/" + index + "/_search", body)


def check(name, condition, details=None):
    passed = bool(condition)

    results.append({
        "test": name,
        "passed": passed,
        "details": details
    })

    print(name, "->", "PASSED" if passed else "FAILED")


def main():

    print("Elasticsearch:", BASE_URL)

    version = request("GET", "/")["version"]["number"]

    if not version.startswith("9."):
        raise RuntimeError("Expected Elasticsearch 9.")

    product_count = request(
        "GET", "/" + PRODUCTS + "/_count"
    )["count"]

    check("Product count", product_count == 100000, product_count)

    kb_count = request(
        "GET", "/" + KB + "/_count"
    )["count"]

    check("Knowledge base count", kb_count == 3595, kb_count)

    response = search(PRODUCTS, {
        "size": 2,
        "query": {
            "term": {
                "barcode": "0021140019127"
            }
        }
    })

    hits = response["hits"]["hits"]

    check("Exact barcode search", len(hits) == 1)

    if hits:
        product = hits[0]["_source"]

        check(
            "Original ingredients text",
            bool(product.get("ingredients_text"))
        )

        check(
            "Product classification",
            product.get("halal_status") == "MUSHBOOH"
        )

        check(
            "Classification reasons",
            bool(product.get("reasons"))
        )

        check(
            "Flagged ingredient evidence",
            any(
                item.get("evidence")
                for item in product.get("flagged_ingredients", [])
            )
        )

    for term in [
        "gelatin", "gelatine", "E441", "GELATIN", "e441"
    ]:

        response = search(KB, {
            "size": 2,
            "query": {
                "bool": {
                    "minimum_should_match": 1,
                    "should": [
                        {"term": {"ingredient_name": term}},
                        {"term": {"aliases": term}},
                        {"term": {"e_numbers": term}}
                    ]
                }
            }
        })

        hits = response["hits"]["hits"]

        check(
            "Ingredient lookup: " + term,
            len(hits) == 1
            and hits[0]["_source"]["ingredient_id"] == "ADD-E441"
        )

    response = search(PRODUCTS, {
        "size": 5,
        "query": {
            "match": {
                "product_name": {
                    "query": "barbecue sauce",
                    "operator": "and"
                }
            }
        }
    })

    hits = response["hits"]["hits"]

    check(
        "Full-text product search",
        len(hits) > 0,
        [hit["_source"]["product_name"] for hit in hits]
    )

    response = search(PRODUCTS, {
        "size": 5,
        "query": {
            "bool": {
                "filter": [
                    {"term": {"halal_status": "HARAM"}},
                    {"term": {"ingredients_haram": "pork"}}
                ]
            }
        }
    })

    hits = response["hits"]["hits"]

    check(
        "Combined status and ingredient filter",
        len(hits) > 0 and all(
            hit["_source"]["halal_status"] == "HARAM"
            and "pork" in hit["_source"]["ingredients_haram"]
            for hit in hits
        )
    )

    response = search(PRODUCTS, {
        "size": 5,
        "query": {
            "nested": {
                "path": "flagged_ingredients",
                "query": {
                    "bool": {
                        "filter": [
                            {
                                "term": {
                                    "flagged_ingredients.name": "pork"
                                }
                            },
                            {
                                "term": {
                                    "flagged_ingredients.classification": "HARAM"
                                }
                            }
                        ]
                    }
                },
                "inner_hits": {}
            }
        }
    })

    check(
        "Nested ingredient search",
        len(response["hits"]["hits"]) > 0
    )

    response = search(PRODUCTS, {
        "size": 5,
        "query": {
            "nested": {
                "path": "flagged_ingredients",
                "query": {
                    "nested": {
                        "path": "flagged_ingredients.evidence",
                        "query": {
                            "term": {
                                "flagged_ingredients.evidence.source":
                                    "American Halal Foundation"
                            }
                        }
                    }
                }
            }
        }
    })

    check(
        "Nested evidence search",
        len(response["hits"]["hits"]) > 0
    )

    response = search(PRODUCTS, {
        "size": 0,
        "track_total_hits": True,
        "aggs": {
            "classification": {
                "terms": {
                    "field": "halal_status",
                    "size": 10
                }
            },
            "ingredients": {
                "sum": {"field": "ingredient_count"}
            },
            "matched": {
                "sum": {"field": "matched_ingredient_count"}
            },
            "unknown": {
                "sum": {"field": "unknown_ingredient_count"}
            },
            "exact": {
                "sum": {"field": "exact_lookup_count"}
            },
            "avoided": {
                "sum": {"field": "avoided_lookup_count"}
            },
            "false_positives": {
                "sum": {"field": "bloom_false_positives"}
            },
            "average_processing_time": {
                "avg": {"field": "processing_time_ms"}
            }
        }
    })

    aggs = response["aggregations"]

    counts = {
        item["key"]: item["doc_count"]
        for item in aggs["classification"]["buckets"]
    }

    check(
        "Live classification aggregation",
        counts == {
            "HALAL": 7003,
            "HARAM": 4222,
            "MUSHBOOH": 63426,
            "NEEDS_VERIFICATION": 25349
        },
        counts
    )

    total = aggs["ingredients"]["value"]
    matched = aggs["matched"]["value"]
    unknown = aggs["unknown"]["value"]
    exact = aggs["exact"]["value"]
    avoided = aggs["avoided"]["value"]

    check(
        "Ingredient aggregation consistency",
        total == matched + unknown
    )

    check(
        "Bloom metric aggregation",
        exact == 2346793 and avoided == 527933
    )

    categories = {
        "halal": "ingredients_halal",
        "haram": "ingredients_haram",
        "suspect": "ingredients_suspect",
        "unknown": "unknown_ingredients",
        "needs_verification": "ingredients_needs_verification"
    }

    top_ingredients = {}

    for category, field in categories.items():

        response = search(PRODUCTS, {
            "size": 0,
            "aggs": {
                "top": {
                    "terms": {
                        "field": field,
                        "size": 10
                    }
                }
            }
        })

        buckets = response["aggregations"]["top"]["buckets"]

        top_ingredients[category] = buckets

        check(
            "Live ingredient aggregation: " + category,
            bool(buckets)
        )

    dashboard_metrics = {
        "products": product_count,
        "knowledge_base_records": kb_count,
        "classification": counts,
        "ingredient_occurrences": total,
        "matched_occurrences": matched,
        "unknown_occurrences": unknown,
        "coverage_percent": matched / total * 100,
        "exact_lookups": exact,
        "avoided_lookups": avoided,
        "lookup_reduction_percent": avoided / (exact + avoided) * 100,
        "false_positives": aggs["false_positives"]["value"],
        "average_processing_time_ms":
            aggs["average_processing_time"]["value"],
        "top_ingredients": top_ingredients
    }

    passed = sum(item["passed"] for item in results)

    report = {
        "elasticsearch_version": version,
        "total_tests": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "validation_passed": passed == len(results),
        "tests": results,
        "dashboard_metrics": dashboard_metrics
    }

    output = PROJECT_ROOT / "results" / "evaluation"
    output.mkdir(parents=True, exist_ok=True)

    path = output / "v5-live-search-validation.json"

    path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    print("\n===== LIVE SEARCH VALIDATION =====")
    print("Total tests:", len(results))
    print("Passed:", passed)
    print("Failed:", len(results) - passed)
    print("Results:", path)

    if passed != len(results):
        raise RuntimeError("LIVE SEARCH VALIDATION FAILED.")

    print("ALL LIVE SEARCH AND AGGREGATION TESTS PASSED.")


if __name__ == "__main__":
    main()