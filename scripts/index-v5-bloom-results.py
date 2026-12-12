import json

from pathlib import Path
from datetime import datetime, timezone

from es_connection import (
    PROJECT_ROOT,
    BASE_URL,
    BLOOM_EVALUATION_INDEX,
    request,
    index_exists
)

VERSION = (
    "924b161d88fbb7fa311a653a9463b259543"
    "144e31425e4598adb4fb8e2e8dec1"
)

results_dir = (
    PROJECT_ROOT.parent
    / "halallens-spark-bloom-filter"
    / "results/evaluation"
)

membership = json.loads(
    (results_dir / "knowledge-base-v5-bloom-evaluation.json")
    .read_text(encoding="utf-8-sig")
)

workload = json.loads(
    (results_dir / "real-workload-v5-benchmark.json")
    .read_text(encoding="utf-8-sig")
)

summary = json.loads(
    (results_dir / "real-workload-v5-summary.json")
    .read_text(encoding="utf-8-sig")
)

cluster = request("GET", "/")

es_version = cluster["version"]["number"]

assert es_version.startswith("9.")
assert membership["elasticsearch_version"] == es_version
assert membership["knowledge_base_version"] == VERSION
assert summary["knowledge_base_version"] == VERSION
assert membership["known_terms"] == 6185
assert membership["knowledge_base_records"] == 3595

tp = membership["true_positives"]
tn = membership["true_negatives"]
fp = membership["false_positives"]
fn = membership["false_negatives"]

assert tp == 6185
assert fn == 0
assert fp + tn == 1000000
assert len(workload) == 15

common = {
    "run_id": "knowledge-base-v5-final",
    "knowledge_base_version": VERSION,
    "known_terms_count": membership["known_terms"]
}

documents = {
    "v5-bloom-membership": {
        **common,
        "experiment_id": "v5-membership",
        "strategy": "bloom_filter",
        "evaluation_type": "synthetic_membership",
        "dataset_size": membership["knowledge_base_records"],
        "query_count": tp + tn + fp + fn,
        "true_positives": tp,
        "true_negatives": tn,
        "false_positives": fp,
        "false_negatives": fn,
        "target_false_positive_rate":
            membership["target_false_positive_probability"],
        "theoretical_false_positive_rate":
            membership["theoretical_false_positive_rate"],
        "observed_false_positive_rate":
            fp / (fp + tn),
        "false_negative_rate":
            fn / (fn + tp),
        "accuracy":
            (tp + tn) / (tp + tn + fp + fn),
        "bit_size": membership["bit_size"],
        "hash_functions": membership["hash_functions"],
        "fill_ratio": membership["fill_ratio"],
        "memory_bytes":
            membership["bloom_estimated_memory_bytes"],
        "random_seed": membership["random_seed"],
        "is_test_data": True
    },

    "v5-hashset-memory": {
        **common,
        "experiment_id": "v5-memory-comparison",
        "strategy": "hash_set",
        "evaluation_type": "memory_comparison",
        "dataset_size": membership["knowledge_base_records"],
        "memory_bytes":
            membership["hashset_estimated_memory_bytes"],
        "is_test_data": True
    }
}

strategies = {
    "elasticsearch-only": "elasticsearch_only",
    "bloom-elasticsearch": "bloom_filter",
    "hashset-elasticsearch": "hash_set"
}

seen = set()

for row in workload:

    strategy = row["strategy"]
    repetition = row["repetition"]

    assert strategy in strategies
    assert 1 <= repetition <= 5
    assert (strategy, repetition) not in seen

    seen.add((strategy, repetition))

    assert row["knowledge_base_version"] == VERSION
    assert row["elasticsearch_version"] == es_version
    assert row["dataset_size"] == 100
    assert row["known_terms_count"] == 6185
    assert row["query_count"] == 2682
    assert row["incorrect_exact_results"] == 0
    assert row["false_negatives"] == 0

    assert (
        row["elasticsearch_requests"]
        + row["avoided_requests"]
        == row["query_count"]
    )

    identifier = (
        "v5-workload-" + strategy
        + "-r" + str(repetition)
    )

    document = {
        **common,
        "experiment_id": "v5-real-workload-benchmark",
        "evaluation_type": "real_workload_benchmark",
        "strategy": strategies[strategy],
        "dataset_size": row["dataset_size"],
        "query_count": row["query_count"],
        "repetition": repetition,
        "random_seed": row["sample_seed"],
        "elasticsearch_requests":
            row["elasticsearch_requests"],
        "avoided_requests":
            row["avoided_requests"],
        "request_reduction_rate":
            row["request_reduction_rate"],
        "build_time_ms": row["build_time_ms"],
        "lookup_time_ms": row["lookup_time_ms"],
        "total_time_ms": row["total_time_ms"],
        "average_latency_ms": row["average_latency_ms"],
        "throughput_per_second":
            row["throughput_per_second"],
        "is_test_data": True
    }

    if strategy != "elasticsearch-only":

        document.update({
            "true_positives": row["true_positives"],
            "true_negatives": row["true_negatives"],
            "false_positives": row["false_positives"],
            "false_negatives": row["false_negatives"],
            "observed_false_positive_rate":
                row["observed_false_positive_rate"],
            "false_negative_rate":
                row["false_negative_rate"],
            "memory_bytes": row["memory_bytes"]
        })

    if strategy == "bloom-elasticsearch":

        document["target_false_positive_rate"] = (
            membership["target_false_positive_probability"]
        )

    documents[identifier] = document

assert len(documents) == 17

assert seen == {
    (strategy, repetition)
    for strategy in strategies
    for repetition in range(1, 6)
}

index = BLOOM_EVALUATION_INDEX

if not index_exists(index):

    raise RuntimeError(
        "Bloom evaluation index does not exist."
    )

properties = request(
    "GET",
    "/" + index + "/_mapping"
)[index]["mappings"]["properties"]

before = request(
    "GET",
    "/" + index + "/_count"
)["count"]

print("Elasticsearch URL:", BASE_URL)
print("Elasticsearch version:", es_version)
print("Documents before:", before)

for identifier, document in documents.items():

    unexpected = set(document) - set(properties)

    if unexpected:

        raise ValueError(
            "Unexpected mapping fields: "
            + str(unexpected)
        )

existing_result = request(
    "POST",
    "/" + index + "/_search",
    {
        "size": len(documents),
        "query": {
            "ids": {
                "values": list(documents)
            }
        }
    }
)

existing = {}

for hit in existing_result["hits"]["hits"]:

    previous = hit["_source"].copy()

    previous.pop("evaluated_at", None)

    if previous != documents[hit["_id"]]:

        raise RuntimeError(
            "Existing experiment has different values: "
            + hit["_id"]
        )

    existing[hit["_id"]] = previous

timestamp = datetime.now(timezone.utc).isoformat()

created = 0

for identifier, document in documents.items():

    if identifier in existing:

        print("Already indexed:", identifier)
        continue

    payload = {
        **document,
        "evaluated_at": timestamp
    }

    result = request(
        "PUT",
        "/" + index + "/_create/"
        + identifier + "?refresh=wait_for",
        payload
    )

    if result.get("result") != "created":

        raise RuntimeError(
            "Indexing failed: " + identifier
        )

    created += 1

    print("Indexed:", identifier)

after = request(
    "GET",
    "/" + index + "/_count"
)["count"]

result = request(
    "POST",
    "/" + index + "/_search",
    {
        "size": len(documents),
        "query": {
            "ids": {
                "values": list(documents)
            }
        }
    }
)

hits = result["hits"]["hits"]

assert len(hits) == len(documents)

assert {hit["_id"] for hit in hits} == set(documents)

for hit in hits:

    stored = hit["_source"].copy()

    stored.pop("evaluated_at", None)

    assert stored == documents[hit["_id"]]

validation = {
    "elasticsearch_url": BASE_URL,
    "elasticsearch_version": es_version,
    "index": index,
    "knowledge_base_version": VERSION,
    "documents_before": before,
    "documents_created": created,
    "documents_after": after,
    "validated_v5_documents": len(documents),
    "validated_experiments": list(documents),
    "validation_passed": True
}

output = PROJECT_ROOT / "output/validation"

output.mkdir(parents=True, exist_ok=True)

(output / "v5-bloom-index-validation.json").write_text(
    json.dumps(validation, indent=2),
    encoding="utf-8"
)

print(json.dumps(validation, indent=2))

print("\nV5 BLOOM EVALUATION INDEXED AND VALIDATED.")