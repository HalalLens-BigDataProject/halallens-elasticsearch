import json
import os
import urllib.request
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

BASE = os.environ.get(
    "ELASTICSEARCH_URL",
    "http://127.0.0.1:9201"
).rstrip("/")

INDEX = "pipeline_metrics"


def load(path):
    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def request(method, path, body=None):
    data = None

    if body is not None:
        data = json.dumps(body).encode("utf-8")

    req = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"}
    )

    with urllib.request.urlopen(req, timeout=60) as response:
        return json.load(response)


audit = load(
    ROOT.parent /
    "halallens-spark-bloom-filter" /
    "results/evaluation/v5-full-dataset-exact-audit.json"
)

validation = load(
    ROOT /
    "results/evaluation/v5-kafka-elasticsearch-validation.json"
)

integrity = load(
    ROOT /
    "results/evaluation/v5-release-integrity.json"
)

mapping = load(
    ROOT / "mappings/pipeline-metrics-mapping.json"
)

if not audit["validation_passed"]:
    raise RuntimeError("Exact audit did not pass")

if not validation["validation_passed"]:
    raise RuntimeError("Kafka validation did not pass")

if audit["errors"] or validation["errors"]:
    raise RuntimeError("Validation errors exist")

cluster = request("GET", "/")

if cluster["cluster_uuid"] != "cwXxd-ugRgy18HcYzEfx8A":
    raise RuntimeError("Unexpected Elasticsearch cluster")

if cluster["version"]["number"] != audit["elasticsearch_version"]:
    raise RuntimeError("Elasticsearch version mismatch")

live_count = request("GET", "/products-v5/_count")

counts = validation["counts"]
products = audit["products_audited"]

for field in (
    "raw_unique",
    "clean_unique",
    "classified_unique",
    "elasticsearch_checked"
):
    if counts[field] != products:
        raise RuntimeError("Dataset count mismatch: " + field)

if live_count["count"] != products:
    raise RuntimeError("Live product count changed")

try:
    existing = request("GET", "/" + INDEX + "/_mapping")

    actual = existing[INDEX]["mappings"]

    if actual.get("dynamic") != "strict":
        raise RuntimeError("Unexpected dynamic mapping")

    if actual["properties"] != mapping["mappings"]["properties"]:
        raise RuntimeError("Pipeline metrics mapping mismatch")

    print("Existing mapping validated")

except urllib.error.HTTPError as exc:
    if exc.code != 404:
        raise

    created = request("PUT", "/" + INDEX, mapping)

    if not created.get("acknowledged"):
        raise RuntimeError("Index creation failed")

    print("Created:", INDEX)

metrics = audit["candidate_occurrence_metrics"]
statuses = audit["stored_classification"]

document = {
    "metric_type": "dataset_snapshot",
    "pipeline_stage": "end_to_end_validation",
    "classification_version": "5.0",
    "knowledge_base_version": audit["knowledge_base_version"],
    "elasticsearch_version": audit["elasticsearch_version"],
    "timestamp": validation["evaluated_at"],
    "run_id": "v5-dataset-100k",
    "products_count": products,
    "raw_count": counts["raw_unique"],
    "clean_count": counts["clean_unique"],
    "classified_count": counts["classified_unique"],
    "indexed_count": live_count["count"],
    "ingredient_occurrences": audit["ingredient_occurrences"],
    "matched_occurrences": audit["matched_occurrences"],
    "unknown_occurrences": audit["unknown_occurrences"],
    "coverage_percent": (
        audit["matched_occurrences"] /
        audit["ingredient_occurrences"] * 100
    ),
    "candidate_queries": metrics["queries"],
    "exact_lookup_count": metrics["exact_requests"],
    "avoided_lookup_count": metrics["avoided_requests"],
    "bloom_true_positives": metrics["true_positives"],
    "bloom_true_negatives": metrics["true_negatives"],
    "bloom_false_positives": metrics["false_positives"],
    "bloom_false_negatives": metrics["false_negatives"],
    "false_positive_rate_percent": metrics[
        "false_positive_rate_percent"
    ],
    "lookup_reduction_percent": metrics[
        "request_reduction_percent"
    ],
    "audit_duration_ms": audit["audit_elapsed_ms"],
    "halal_count": statuses["HALAL"],
    "haram_count": statuses["HARAM"],
    "mushbooh_count": statuses["MUSHBOOH"],
    "needs_verification_count": statuses["NEEDS_VERIFICATION"],
    "classification_mismatches": audit[
        "classification_mismatches"
    ],
    "validation_errors": (
        sum(audit["errors"].values()) +
        sum(validation["errors"].values())
    ),
    "validation_passed": True,
    "is_test_data": False,
    "source": "full_dataset_validation"
}

result = request(
    "PUT",
    "/" + INDEX + "/_doc/v5-dataset-100k?refresh=wait_for",
    document
)

if result["result"] not in ("created", "updated"):
    raise RuntimeError("Metrics indexing failed")

stored = request(
    "GET",
    "/" + INDEX + "/_doc/v5-dataset-100k"
)

if stored["_source"] != document:
    raise RuntimeError("Stored metrics mismatch")

print(json.dumps(stored["_source"], indent=2))
print("PIPELINE METRICS SNAPSHOT PASSED.")