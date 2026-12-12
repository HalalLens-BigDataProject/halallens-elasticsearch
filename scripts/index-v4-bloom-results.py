import json
import math

from pathlib import Path
from datetime import datetime, timezone

from es_connection import (
    PROJECT_ROOT,
    BLOOM_EVALUATION_INDEX,
    request,
    index_exists
)

membership_path = (
    PROJECT_ROOT.parent
    / "halallens-spark-bloom-filter"
    / "results/evaluation"
    / "knowledge-base-v4-bloom-evaluation.json"
)

workload_path = (
    PROJECT_ROOT
    / "results/evaluation/v4-full-dataset-evaluation.json"
)

membership = json.loads(
    membership_path.read_text(encoding="utf-8-sig")
)

workload = json.loads(
    workload_path.read_text(encoding="utf-8-sig")
)

validation = workload["validation"]

versions = validation["knowledge_base_versions"]

if len(versions) != 1:
    raise ValueError("Expected a single knowledge base version.")

version = next(iter(versions))

if not validation["all_products_use_v4"]:
    raise ValueError("Dataset contains mixed versions.")

tp = membership["true_positives"]
tn = membership["true_negatives"]
fp = membership["false_positives"]
fn = membership["false_negatives"]

query_count = tp + tn + fp + fn

assert tp == membership["known_terms"]
assert fn == 0
assert fp + tn == membership["negative_queries"]

metrics = workload["bloom_filter"]

candidates = metrics["total_candidate_lookups"]
exact = metrics["exact_lookups"]
avoided = metrics["avoided_lookups"]
real_fp = metrics["false_positives"]

assert candidates == exact + avoided
assert metrics["bloom_hits"] == exact
assert metrics["bloom_misses"] == avoided

timestamp = datetime.now(timezone.utc).isoformat()

common = {
    "run_id": "knowledge-base-v4-final",
    "knowledge_base_version": version,
    "known_terms_count": membership["known_terms"]
}

documents = {
    "v4-bloom-membership": {
        **common,
        "experiment_id": "v4-membership",
        "strategy": "bloom_filter",
        "evaluation_type": "synthetic_membership",
        "dataset_size": membership["knowledge_base_records"],
        "query_count": query_count,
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
            (tp + tn) / query_count,
        "bit_size": membership["bit_size"],
        "hash_functions": membership["hash_functions"],
        "fill_ratio": membership["fill_ratio"],
        "memory_bytes":
            membership["bloom_estimated_memory_bytes"],
        "random_seed": membership["random_seed"],
        "is_test_data": True
    },

    "v4-hashset-memory": {
        **common,
        "experiment_id": "v4-memory-comparison",
        "strategy": "hash_set",
        "evaluation_type": "memory_comparison",
        "dataset_size": membership["knowledge_base_records"],
        "memory_bytes":
            membership["hashset_estimated_memory_bytes"],
        "is_test_data": True
    },

    "v4-real-workload": {
        **common,
        "experiment_id": "v4-full-dataset",
        "strategy": "bloom_filter",
        "evaluation_type": "real_workload",
        "dataset_size": validation["indexed_products"],
        "query_count": candidates,
        "false_positives": real_fp,
        "target_false_positive_rate":
            metrics["target_false_positive_probability"],
        "observed_false_positive_rate":
            real_fp / (avoided + real_fp),
        "elasticsearch_requests": exact,
        "avoided_requests": avoided,
        "request_reduction_rate":
            avoided / candidates,
        "is_test_data": False
    }
}

index = BLOOM_EVALUATION_INDEX

if not index_exists(index):

    mapping = json.loads(
        (
            PROJECT_ROOT
            / "mappings/bloom-evaluation-mapping.json"
        ).read_text(encoding="utf-8-sig")
    )

    result = request("PUT", "/" + index, mapping)

    if not result.get("acknowledged"):
        raise RuntimeError("Index creation failed.")

properties = request(
    "GET",
    "/" + index + "/_mapping"
)[index]["mappings"]["properties"]

before = request(
    "GET",
    "/" + index + "/_count"
)["count"]

print("Documents before:", before)

for identifier, document in documents.items():

    unexpected_fields = set(document) - set(properties)

    if unexpected_fields:
        raise ValueError(
            "Unexpected mapping fields: "
            + str(unexpected_fields)
        )

    existing = request(
        "POST",
        "/" + index + "/_search",
        {
            "size": 1,
            "query": {
                "ids": {
                    "values": [identifier]
                }
            }
        }
    )["hits"]["hits"]

    if existing:

        previous = existing[0]["_source"].copy()

        previous.pop("evaluated_at", None)

        if previous != document:
            raise RuntimeError(
                "Existing experiment has different values: "
                + identifier
            )

        print("Already indexed:", identifier)
        continue

    document["evaluated_at"] = timestamp

    response = request(
        "PUT",
        "/" + index + "/_create/"
        + identifier + "?refresh=wait_for",
        document
    )

    if response.get("result") != "created":
        raise RuntimeError(
            "Unexpected indexing result: " + identifier
        )

    print("Indexed:", identifier)

    document.pop("evaluated_at")

after = request(
    "GET",
    "/" + index + "/_count"
)["count"]

print("Documents after:", after)

result = request(
    "POST",
    "/" + index + "/_search",
    {
        "size": 10,
        "query": {
            "ids": {
                "values": list(documents)
            }
        }
    }
)

assert len(result["hits"]["hits"]) == 3

for hit in result["hits"]["hits"]:

    stored = hit["_source"].copy()
    stored.pop("evaluated_at", None)

    assert stored == documents[hit["_id"]]

summary = {
    "index": index,
    "knowledge_base_version": version,
    "documents_before": before,
    "documents_after": after,
    "validated_experiments": list(documents),
    "validation_passed": True
}

output = PROJECT_ROOT / "output/validation"
output.mkdir(parents=True, exist_ok=True)

(output / "v4-bloom-index-validation.json").write_text(
    json.dumps(summary, indent=2),
    encoding="utf-8"
)

print(json.dumps(summary, indent=2))

print("\nV4 BLOOM EVALUATION INDEXED AND VALIDATED.")
