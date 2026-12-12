import argparse
import json
import re

from es_connection import (
    PROJECT_ROOT,
    PRODUCTS_INDEX,
    KNOWLEDGE_BASE_INDEX,
    BLOOM_EVALUATION_INDEX,
    FLAGGED_INGREDIENTS_INDEX,
    PIPELINE_METRICS_INDEX,
    request,
    index_exists
)

parser = argparse.ArgumentParser()

parser.add_argument(
    "--knowledge-base-index",
    default=KNOWLEDGE_BASE_INDEX
)

parser.add_argument(
    "--products-index",
    default=PRODUCTS_INDEX
)

parser.add_argument(
    "--dry-run",
    action="store_true"
)

args = parser.parse_args()

indexes = {
    args.knowledge_base_index:
        "knowledge-base-mapping.json",

    args.products_index:
        "products-mapping.json",

    BLOOM_EVALUATION_INDEX:
        "bloom-evaluation-mapping.json",

    FLAGGED_INGREDIENTS_INDEX:
        "flagged-ingredients-mapping.json",
    PIPELINE_METRICS_INDEX:
        "pipeline-metrics-mapping.json"
}

if len(indexes) != 5:
    raise ValueError("Index names must be distinct.")

for index in indexes:

    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", index):
        raise ValueError("Invalid index name: " + index)

print("===== ELASTICSEARCH INDEX SETUP =====")

health = request("GET", "/_cluster/health")

print("Cluster status:", health["status"])

for index, filename in indexes.items():

    path = PROJECT_ROOT / "mappings" / filename

    mapping = json.loads(
        path.read_text(encoding="utf-8-sig")
    )

    print("\nIndex:", index)

    if index_exists(index):

        print("Already exists. Preserving existing index.")

        actual = request(
            "GET",
            "/" + index + "/_mapping"
        )[index]["mappings"]

        expected = mapping["mappings"]

        if actual != expected:
            print(
                "NOTICE: Existing mapping differs "
                "from the repository mapping."
            )

        continue

    if args.dry_run:

        print("DRY RUN: Would create index.")

        continue

    result = request(
        "PUT",
        "/" + index,
        mapping
    )

    if not result.get("acknowledged"):

        raise RuntimeError(
            "Index creation failed: " + index
        )

    print("Created successfully.")

print("\nINDEX SETUP COMPLETED.")
