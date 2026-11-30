import json
import os
import hashlib
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter

from dotenv import load_dotenv
from elasticsearch import Elasticsearch
from elasticsearch.helpers import scan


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

OUTPUT_DIR = PROJECT_ROOT / "output"

BLOOM_FILE = OUTPUT_DIR / "halal_ingredients.json"

REFERENCE_FILE = OUTPUT_DIR / "ingredient-reference.json"

FLAGGED_CLASSIFICATIONS = {
    "HARAM",
    "MUSHBOOH",
    "NEEDS_VERIFICATION"
}


def normalize(value):

    return value.strip().lower()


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


def fetch_ingredients(client):

    ingredients = []

    documents = scan(
        client,
        index=INDEX_NAME,
        query={
            "query": {
                "match_all": {}
            }
        },
        size=500
    )

    for document in documents:

        ingredients.append(document["_source"])

    if not ingredients:
        raise ValueError("Knowledge base is empty.")

    print(
        f"Retrieved {len(ingredients)} ingredients."
    )

    return ingredients


def get_ingredient_terms(ingredient):

    terms = (
        [ingredient["ingredient_name"]]
        + ingredient.get("aliases", [])
        + ingredient.get("e_numbers", [])
    )

    return {
        normalize(term)
        for term in terms
        if normalize(term)
    }


def build_export_data(ingredients):

    flagged_terms = set()

    known_terms = {}

    classification_counts = Counter()

    for ingredient in ingredients:

        classification = ingredient["classification"]

        classification_counts[classification] += 1

        terms = get_ingredient_terms(ingredient)

        reference = {
            "ingredient_id": ingredient["ingredient_id"],
            "ingredient_name": ingredient["ingredient_name"],
            "classification": classification,
            "origin": ingredient.get("origin", "unknown"),
            "reason": ingredient.get("reason", ""),
            "evidence": ingredient.get("evidence", []),
            "requires_verification": ingredient.get(
                "requires_verification", True
            ),
            "is_verified": ingredient.get(
                "is_verified", False
            )
        }

        for term in terms:

            if term in known_terms:

                if (
                    known_terms[term]["ingredient_id"]
                    != ingredient["ingredient_id"]
                ):
                    raise ValueError(
                        f"Conflicting ingredient term: {term}"
                    )

            known_terms[term] = reference

            if (
                classification in FLAGGED_CLASSIFICATIONS
                or reference["requires_verification"]
            ):
                flagged_terms.add(term)

    return (
        sorted(flagged_terms),
        known_terms,
        classification_counts
    )


def calculate_version(flagged_terms, known_terms):

    content = {
        "flagged_terms": flagged_terms,
        "known_terms": known_terms
    }

    serialized = json.dumps(
        content,
        sort_keys=True,
        ensure_ascii=False
    )

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()


def save_json(file_path, data):

    temporary_file = file_path.with_suffix(".tmp")

    with open(
        temporary_file,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            data,
            file,
            indent=2,
            ensure_ascii=False,
            sort_keys=True
        )

    temporary_file.replace(file_path)

    print(f"Exported: {file_path.name}")


def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    client = connect_elasticsearch()

    try:
        ingredients = fetch_ingredients(client)
    finally:
        client.close()

    flagged_terms, known_terms, counts = (
        build_export_data(ingredients)
    )

    version = calculate_version(
        flagged_terms,
        known_terms
    )

    reference_data = {
        "knowledge_base_version": version,
        "exported_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "total_ingredients": len(ingredients),
        "total_known_terms": len(known_terms),
        "total_flagged_terms": len(flagged_terms),
        "classification_counts": dict(counts),
        "flagged_terms": flagged_terms,
        "known_terms": known_terms
    }

    save_json(
        BLOOM_FILE,
        flagged_terms
    )

    save_json(
        REFERENCE_FILE,
        reference_data
    )

    print("\nExport Summary")

    print("-" * 45)

    print(
        f"Total ingredients: {len(ingredients)}"
    )

    print(
        f"Total known terms: {len(known_terms)}"
    )

    print(
        f"Total flagged terms: {len(flagged_terms)}"
    )

    print("\nClassification distribution:")

    for classification, count in sorted(counts.items()):

        print(f"{classification}: {count}")

    print(f"\nKnowledge base version: {version}")

    print("\nIngredient export completed successfully.")


if __name__ == "__main__":
    main()