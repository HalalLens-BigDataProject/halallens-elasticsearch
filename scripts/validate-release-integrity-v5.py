import hashlib
import importlib.util
import json

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from es_connection import request, PROJECT_ROOT, BASE_URL

INDEX = "knowledge-base-v5"
PRODUCTS = "products-v5"

loader_path = PROJECT_ROOT / "scripts/load-knowledge-base.py"

spec = importlib.util.spec_from_file_location(
    "knowledge_base_loader",
    loader_path
)

loader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loader)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():

    print("Elasticsearch:", BASE_URL)

    server = request("GET", "/")
    version = server["version"]["number"]

    require(
        version.startswith("9."),
        "Expected Elasticsearch 9."
    )

    source_path = (
        PROJECT_ROOT /
        "data/processed/knowledge-base-v5.json"
    )

    records = json.loads(
        source_path.read_text(encoding="utf-8-sig")
    )

    lookup = loader.validate_records(records)

    expected = {
        record["ingredient_id"]: record
        for record in records
    }

    source_version = loader.calculate_version(records)

    indexed_records = loader.read_index(INDEX)

    index_version = loader.calculate_version(
        list(indexed_records.values())
    )

    require(
        len(records) == 3595,
        "Unexpected knowledge base size."
    )

    require(
        len(lookup) == 6185,
        "Unexpected lookup vocabulary size."
    )

    require(
        expected == indexed_records,
        "Knowledge base content mismatch."
    )

    require(
        source_version == index_version,
        "Knowledge base fingerprint mismatch."
    )

    print("Knowledge base content: PASSED")
    print("Source fingerprint:", source_version)
    print("Index fingerprint:", index_version)

    mapping = json.loads(
        (
            PROJECT_ROOT /
            "mappings/knowledge-base-mapping.json"
        ).read_text(encoding="utf-8-sig")
    )

    actual_mapping = request(
        "GET",
        "/" + INDEX + "/_mapping"
    )[INDEX]["mappings"]

    require(
        actual_mapping == mapping["mappings"],
        "Knowledge base mapping mismatch."
    )

    config_path = (
        PROJECT_ROOT.parent /
        "halallens-spark-bloom-filter" /
        "config/application.conf"
    )

    config = config_path.read_text(encoding="utf-8-sig")

    require(
        'knowledge-base-version = "' + source_version + '"' in config,
        "Classification configuration fingerprint mismatch."
    )

    response = request(
        "POST",
        "/" + PRODUCTS + "/_search",
        {
            "size": 0,
            "track_total_hits": True,
            "aggs": {
                "kb_versions": {
                    "terms": {
                        "field": "knowledge_base_version",
                        "size": 20
                    }
                },
                "classifier_versions": {
                    "terms": {
                        "field": "classification_version",
                        "size": 20
                    }
                },
                "invalid_release_documents": {
                    "filter": {
                        "bool": {
                            "must_not": {
                                "bool": {
                                    "filter": [
                                        {
                                            "term": {
                                                "knowledge_base_version":
                                                    source_version
                                            }
                                        },
                                        {
                                            "term": {
                                                "classification_version":
                                                    "5.0"
                                            }
                                        },
                                        {
                                            "term": {
                                                "is_test_data": False
                                            }
                                        },
                                        {
                                            "term": {
                                                "source": "dataset"
                                            }
                                        }
                                    ]
                                }
                            }
                        }
                    }
                }
            }
        }
    )

    total = response["hits"]["total"]["value"]
    aggs = response["aggregations"]

    invalid = aggs[
        "invalid_release_documents"
    ]["doc_count"]

    require(total == 100000, "Unexpected product count.")
    require(invalid == 0, "Invalid release documents found.")

    distribution = Counter(
        record["classification"]
        for record in records
    )

    report = {
        "validation_passed": True,
        "validated_at": datetime.now(timezone.utc).isoformat(),
        "elasticsearch_version": version,
        "elasticsearch_cluster_uuid": server["cluster_uuid"],
        "knowledge_base_index": INDEX,
        "products_index": PRODUCTS,
        "knowledge_base_records": len(records),
        "known_terms": len(lookup),
        "source_file_sha256": hashlib.sha256(
            source_path.read_bytes()
        ).hexdigest(),
        "knowledge_base_version": source_version,
        "indexed_knowledge_base_version": index_version,
        "source_matches_index": True,
        "mapping_matches": True,
        "configuration_matches": True,
        "indexed_products": total,
        "invalid_release_documents": invalid,
        "classification_distribution": dict(distribution),
        "product_knowledge_base_versions": {
            item["key"]: item["doc_count"]
            for item in aggs["kb_versions"]["buckets"]
        },
        "product_classification_versions": {
            item["key"]: item["doc_count"]
            for item in aggs["classifier_versions"]["buckets"]
        }
    }

    output = PROJECT_ROOT / "results/evaluation"
    output.mkdir(parents=True, exist_ok=True)

    path = output / "v5-release-integrity.json"

    path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    print(json.dumps(report, indent=2))
    print("\nV5 RELEASE INTEGRITY PASSED.")
    print("Saved:", path)


if __name__ == "__main__":
    main()