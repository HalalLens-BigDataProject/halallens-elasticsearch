import argparse
import json
import os
from pathlib import Path
from datetime import datetime, timezone

from dotenv import load_dotenv
from elasticsearch import Elasticsearch
from elasticsearch.helpers import bulk


PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")

ELASTICSEARCH_URL = os.getenv(
    "ELASTICSEARCH_URL",
    "http://127.0.0.1:9200"
)

INDEX_NAME = os.getenv(
    "KNOWLEDGE_BASE_INDEX",
    "knowledge-base"
)

DATA_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "knowledge-base.json"
)

VALID_CLASSIFICATIONS = {
    "HALAL",
    "HARAM",
    "MUSHBOOH",
    "NEEDS_VERIFICATION"
}


def connect_elasticsearch():

    options = {
        "request_timeout": int(
            os.getenv("ELASTICSEARCH_TIMEOUT", "30")
        )
    }

    username = os.getenv("ELASTICSEARCH_USERNAME")
    password = os.getenv("ELASTICSEARCH_PASSWORD")
    ca_cert = os.getenv("ELASTICSEARCH_CA_CERT")

    if username and password:
        options["basic_auth"] = (username, password)

    if ca_cert:
        options["ca_certs"] = ca_cert

    client = Elasticsearch(
        ELASTICSEARCH_URL,
        **options
    )

    if not client.ping():
        client.close()
        raise ConnectionError(
            "Cannot connect to Elasticsearch."
        )

    print("Connected to Elasticsearch successfully.")

    return client


def load_ingredients():

    with open(DATA_FILE, "r", encoding="utf-8") as file:
        ingredients = json.load(file)

    if not isinstance(ingredients, list):
        raise ValueError(
            "Knowledge base must contain a JSON array."
        )

    if not ingredients:
        raise ValueError("Knowledge base is empty.")

    print(f"Loaded {len(ingredients)} ingredients.")

    return ingredients


def validate_ingredients(ingredients):

    seen_ids = set()
    seen_terms = {}

    for ingredient in ingredients:

        ingredient_id = ingredient["ingredient_id"]
        name = ingredient["ingredient_name"]
        classification = ingredient["classification"]

        if not ingredient_id.strip() or not name.strip():
            raise ValueError("Missing ingredient ID or name.")

        if ingredient_id in seen_ids:
            raise ValueError(
                f"Duplicate ingredient ID: {ingredient_id}"
            )

        if classification not in VALID_CLASSIFICATIONS:
            raise ValueError(
                f"Invalid classification: {classification}"
            )

        seen_ids.add(ingredient_id)

        terms = (
            [name]
            + ingredient.get("aliases", [])
            + ingredient.get("e_numbers", [])
        )

        for term in terms:

            normalized = term.strip().lower()

            if not normalized:
                raise ValueError("Empty ingredient term.")

            previous_id = seen_terms.get(normalized)

            if previous_id and previous_id != ingredient_id:
                raise ValueError(
                    f"Conflicting ingredient term: {normalized}"
                )

            seen_terms[normalized] = ingredient_id

    print("Ingredient validation completed successfully.")


def generate_actions(ingredients):

    for ingredient in ingredients:

        document = ingredient.copy()

        document["updated_at"] = datetime.now(
            timezone.utc
        ).isoformat()

        yield {
            "_op_type": "index",
            "_index": INDEX_NAME,
            "_id": document["ingredient_id"],
            "_source": document
        }


def index_ingredients(client, ingredients):

    if not client.indices.exists(index=INDEX_NAME):
        raise RuntimeError(
            f"Index does not exist: {INDEX_NAME}"
        )

    success, errors = bulk(
        client,
        generate_actions(ingredients),
        chunk_size=500,
        refresh="wait_for",
        raise_on_error=True
    )

    print(f"Successfully indexed: {success}")
    print(f"Indexing errors: {len(errors)}")

    count = client.count(index=INDEX_NAME)["count"]

    print(f"Total documents in {INDEX_NAME}: {count}")


def main():

    global DATA_FILE, INDEX_NAME

    parser = argparse.ArgumentParser(
        description="Validate and index a knowledge base"
    )

    parser.add_argument(
        "--data",
        type=Path,
        default=DATA_FILE,
        help="Knowledge base JSON file"
    )

    parser.add_argument(
        "--index",
        default=INDEX_NAME,
        help="Target Elasticsearch index"
    )

    args = parser.parse_args()

    DATA_FILE = args.data.resolve()
    INDEX_NAME = args.index

    print(f"Data file: {DATA_FILE}")
    print(f"Target index: {INDEX_NAME}")

    ingredients = load_ingredients()

    validate_ingredients(ingredients)

    client = connect_elasticsearch()

    try:
        index_ingredients(client, ingredients)
    finally:
        client.close()

    print("Knowledge base indexing completed.")


if __name__ == "__main__":
    main()