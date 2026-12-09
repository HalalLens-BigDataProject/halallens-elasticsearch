import json
import time
import csv
import statistics
import random
import requests

from pathlib import Path

BASE_URL = "http://127.0.0.1:9200"
SOURCE_INDEX = "products-v4"

SHARD_COUNTS = [1, 2, 4]
REPETITIONS = 30
WARMUP = 5

OUTPUT = Path("output/evaluation")
OUTPUT.mkdir(parents=True, exist_ok=True)

session = requests.Session()


def request(method, endpoint, body=None, timeout=600):

    response = session.request(
        method,
        BASE_URL + endpoint,
        json=body,
        timeout=timeout
    )

    response.raise_for_status()

    result = response.json()

    if result.get("timed_out"):
        raise RuntimeError("Request timed out")

    if result.get("_shards", {}).get("failed", 0):
        raise RuntimeError("Shard failure")

    return result


original = request(
    "GET",
    "/" + SOURCE_INDEX
)[SOURCE_INDEX]

source_count = request(
    "GET",
    "/" + SOURCE_INDEX + "/_count"
)["count"]

assert source_count == 100000

indexes = {}

for shards in SHARD_COUNTS:

    suffix = "shard" if shards == 1 else "shards"

    index = (
        "products-benchmark-"
        + str(shards)
        + suffix
    )

    indexes[shards] = index

    response = session.head(
        BASE_URL + "/" + index
    )

    if response.status_code == 404:

        mapping = {
            "settings": {
                "number_of_shards": shards,
                "number_of_replicas": 0,
                "refresh_interval": "-1",
                "analysis": original["settings"]["index"].get(
                    "analysis", {}
                )
            },
            "mappings": original["mappings"]
        }

        request(
            "PUT",
            "/" + index,
            mapping
        )

        print("\nCreated:", index)

        start = time.perf_counter()

        result = request(
            "POST",
            "/_reindex?wait_for_completion=true",
            {
                "source": {
                    "index": SOURCE_INDEX
                },
                "dest": {
                    "index": index,
                    "op_type": "create"
                }
            }
        )

        assert not result["failures"]
        assert result["created"] == source_count

        elapsed = time.perf_counter() - start

        print(
            "Reindex time:",
            round(elapsed, 2),
            "seconds"
        )

        request(
            "PUT",
            "/" + index + "/_settings",
            {
                "index": {
                    "refresh_interval": "1s"
                }
            }
        )

        request(
            "POST",
            "/" + index + "/_refresh"
        )

    elif response.status_code == 200:

        print("Already exists:", index)

    else:
        response.raise_for_status()

    count = request(
        "GET",
        "/" + index + "/_count"
    )["count"]

    assert count == source_count

    metadata = request(
        "GET",
        "/" + index
    )[index]

    assert int(
        metadata["settings"]["index"]["number_of_shards"]
    ) == shards

    assert metadata["mappings"] == original["mappings"]

    print("Validated:", index, "| Products:", count)


sample = request(
    "POST",
    "/" + SOURCE_INDEX + "/_search",
    {
        "size": 1,
        "_source": ["barcode"],
        "query": {
            "exists": {
                "field": "barcode"
            }
        }
    }
)

barcode = sample["hits"]["hits"][0]["_source"]["barcode"]

queries = {
    "exact_barcode": {
        "size": 10,
        "track_total_hits": True,
        "query": {
            "term": {
                "barcode": barcode
            }
        }
    },

    "full_text_search": {
        "size": 10,
        "track_total_hits": True,
        "query": {
            "match": {
                "product_name": "chocolate"
            }
        }
    },

    "classification_filter": {
        "size": 10,
        "track_total_hits": True,
        "query": {
            "term": {
                "halal_status": "MUSHBOOH"
            }
        }
    },

    "nested_ingredient_search": {
        "size": 10,
        "track_total_hits": True,
        "query": {
            "nested": {
                "path": "flagged_ingredients",
                "query": {
                    "term": {
                        "flagged_ingredients.classification": "HARAM"
                    }
                }
            }
        }
    },

    "classification_aggregation": {
        "size": 0,
        "track_total_hits": True,
        "aggs": {
            "statuses": {
                "terms": {
                    "field": "halal_status",
                    "size": 4
                }
            }
        }
    },

    "processing_metrics_aggregation": {
        "size": 0,
        "track_total_hits": True,
        "aggs": {
            "average_latency": {
                "avg": {
                    "field": "processing_time_ms"
                }
            },
            "total_lookups": {
                "sum": {
                    "field": "exact_lookup_count"
                }
            },
            "avoided_lookups": {
                "sum": {
                    "field": "avoided_lookup_count"
                }
            }
        }
    }
}


def search(index, body):

    return request(
        "POST",
        "/" + index + "/_search?request_cache=false",
        body
    )


def signature(result):

    return {
        "total_hits": result["hits"]["total"]["value"],
        "aggregations": result.get("aggregations", {})
    }


print("\nValidating query result agreement...")

for name, body in queries.items():

    expected = signature(
        search(indexes[1], body)
    )

    for shards in [2, 4]:

        actual = signature(
            search(indexes[shards], body)
        )

        assert actual["total_hits"] == expected["total_hits"]

        if name == "classification_aggregation":

            expected_counts = {
                b["key"]: b["doc_count"]
                for b in expected["aggregations"]["statuses"]["buckets"]
            }

            actual_counts = {
                b["key"]: b["doc_count"]
                for b in actual["aggregations"]["statuses"]["buckets"]
            }

            assert expected_counts == actual_counts

        if name == "processing_metrics_aggregation":

            for key in expected["aggregations"]:

                a = actual["aggregations"][key]["value"]
                b = expected["aggregations"][key]["value"]

                assert abs(a - b) <= max(
                    0.000001,
                    abs(b) * 0.000000001
                )

    print(name, "| Result agreement passed")


print("\nWarming up indexes...")

for name, body in queries.items():

    for index in indexes.values():

        for _ in range(WARMUP):
            search(index, body)


measurements = {
    (shards, name): []
    for shards in SHARD_COUNTS
    for name in queries
}

server_times = {
    key: []
    for key in measurements
}

random_generator = random.Random(42)

print("\nRunning benchmark...")

for repetition in range(REPETITIONS):

    tasks = list(measurements.keys())
    random_generator.shuffle(tasks)

    for shards, name in tasks:

        start = time.perf_counter()

        result = search(
            indexes[shards],
            queries[name]
        )

        elapsed = (
            time.perf_counter() - start
        ) * 1000

        measurements[(shards, name)].append(elapsed)

        server_times[(shards, name)].append(
            result["took"]
        )

    if (repetition + 1) % 5 == 0:

        print(
            "Completed repetitions:",
            repetition + 1,
            "/",
            REPETITIONS
        )


def percentile95(values):

    ordered = sorted(values)

    position = (len(ordered) - 1) * 0.95

    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)

    return (
        ordered[lower]
        + (position - lower)
        * (ordered[upper] - ordered[lower])
    )


results = []

for (shards, name), times in measurements.items():

    row = {
        "shards": shards,
        "query": name,
        "repetitions": REPETITIONS,
        "mean_latency_ms": round(
            statistics.mean(times), 4
        ),
        "median_latency_ms": round(
            statistics.median(times), 4
        ),
        "p95_latency_ms": round(
            percentile95(times), 4
        ),
        "mean_server_time_ms": round(
            statistics.mean(
                server_times[(shards, name)]
            ), 4
        )
    }

    results.append(row)


storage = []

for shards, index in indexes.items():

    stats = request(
        "GET",
        "/" + index + "/_stats/store,docs"
    )

    primary = stats["_all"]["primaries"]

    storage.append({
        "shards": shards,
        "index": index,
        "products": source_count,
        "lucene_documents": primary["docs"]["count"],
        "storage_bytes": primary["store"]["size_in_bytes"],
        "storage_mib": round(
            primary["store"]["size_in_bytes"] / 1048576,
            4
        )
    })


summary = {
    "source_index": SOURCE_INDEX,
    "products": source_count,
    "nodes": 1,
    "replicas": 0,
    "shard_counts": SHARD_COUNTS,
    "warmup_per_query": WARMUP,
    "repetitions_per_query": REPETITIONS,
    "random_seed": 42,
    "request_cache_enabled": False,
    "query_result_validation_passed": True,
    "query_results": results,
    "storage_results": storage
}

(OUTPUT / "shard-benchmark.json").write_text(
    json.dumps(summary, indent=2),
    encoding="utf-8"
)

with (OUTPUT / "shard-benchmark.csv").open(
    "w", newline="", encoding="utf-8"
) as file:

    writer = csv.DictWriter(
        file,
        fieldnames=list(results[0].keys())
    )

    writer.writeheader()
    writer.writerows(results)


print("\n=== QUERY PERFORMANCE ===")

for row in results:

    print(
        "Shards:", row["shards"],
        "| Query:", row["query"],
        "| Mean:", row["mean_latency_ms"], "ms",
        "| Median:", row["median_latency_ms"], "ms",
        "| P95:", row["p95_latency_ms"], "ms"
    )


print("\n=== STORAGE COMPARISON ===")

for row in storage:

    print(
        "Shards:", row["shards"],
        "| Storage:", row["storage_mib"], "MiB",
        "| Documents:", row["lucene_documents"]
    )

print("\nSHARD BENCHMARK COMPLETED SUCCESSFULLY.")
