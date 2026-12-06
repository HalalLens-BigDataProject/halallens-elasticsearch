#!/usr/bin/env bash

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

ELASTICSEARCH_URL="${ELASTICSEARCH_URL:-http://127.0.0.1:9200}"
ELASTICSEARCH_URL="${ELASTICSEARCH_URL%/}"

KNOWLEDGE_BASE_INDEX="${KNOWLEDGE_BASE_INDEX:-knowledge-base-v1}"

create_index() {

    local index_name="$1"
    local mapping_file="$2"
    local status_code
    local mapping_body

    echo "Checking index: $index_name"

    if [[ ! -f "$mapping_file" ]]; then
        echo "Mapping file not found: $mapping_file"
        exit 1
    fi

    status_code=$(curl -sS -o /dev/null -w "%{http_code}" \
        --head "$ELASTICSEARCH_URL/$index_name")

    if [[ "$status_code" == "200" ]]; then

        mapping_body=$(python -c \
            'import json, sys; print(json.dumps(json.load(open(sys.argv[1], encoding="utf-8-sig"))["mappings"]))' \
            "$mapping_file")

        curl --fail-with-body -sS \
            -X PUT "$ELASTICSEARCH_URL/$index_name/_mapping" \
            -H "Content-Type: application/json" \
            --data-binary "$mapping_body"

        echo
        echo "Mapping synchronized: $index_name"
        return
    fi

    if [[ "$status_code" != "404" ]]; then
        echo "Unexpected HTTP status: $status_code"
        exit 1
    fi

    curl --fail-with-body -sS \
        -X PUT "$ELASTICSEARCH_URL/$index_name" \
        -H "Content-Type: application/json" \
        --data-binary "@$mapping_file"

    echo
    echo "Index created: $index_name"
}

echo "Connecting to Elasticsearch..."

curl --fail-with-body -sS "$ELASTICSEARCH_URL/_cluster/health"

echo

create_index "$KNOWLEDGE_BASE_INDEX" \
    "$PROJECT_ROOT/mappings/knowledge-base-mapping.json"

create_index "products" \
    "$PROJECT_ROOT/mappings/products-mapping.json"

create_index "bloom-evaluation" \
    "$PROJECT_ROOT/mappings/bloom-evaluation-mapping.json"

create_index "flagged-ingredients-5m" \
    "$PROJECT_ROOT/mappings/flagged-ingredients-mapping.json"

echo "Index setup completed."
