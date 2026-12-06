import os
import json
import hashlib
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

from dotenv import load_dotenv
from elasticsearch import Elasticsearch
from elasticsearch.helpers import scan

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "output"

load_dotenv(ROOT / ".env")

URL = os.getenv(
    "ELASTICSEARCH_URL",
    "http://127.0.0.1:9200"
)

INDEX = os.getenv(
    "KNOWLEDGE_BASE_INDEX",
    "knowledge-base-v1"
)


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

    client = Elasticsearch(URL, **options)

    if not client.ping():
        client.close()
        raise ConnectionError("Elasticsearch is not available.")

    return client


def fetch_ingredients(client):

    records = []

    for hit in scan(
        client,
        index=INDEX,
        query={"query": {"match_all": {}}},
        size=500
    ):

        record = dict(hit["_source"])

        record.pop("updated_at", None)

        records.append(record)

    if not records:
        raise ValueError("Knowledge base is empty.")

    records.sort(key=lambda row: row["ingredient_id"])

    return records


def build_export(records):

    owners = {}
    counts = Counter()
    flagged_terms = set()

    for record in records:

        ingredient_id = record["ingredient_id"]
        classification = record["classification"]

        counts[classification] += 1

        terms = (
            [record["ingredient_name"]]
            + record.get("aliases", [])
            + record.get("e_numbers", [])
        )

        for term in terms:

            term = normalize(term)

            if not term:
                raise ValueError("Empty lookup term.")

            if term in owners and owners[term] != ingredient_id:
                raise ValueError(f"Conflicting term: {term}")

            owners[term] = ingredient_id

            if (
                classification != "HALAL"
                or record.get("requires_verification", True)
            ):
                flagged_terms.add(term)

    known_terms = sorted(owners)

    version = hashlib.sha256(
        json.dumps(
            records,
            sort_keys=True,
            ensure_ascii=False
        ).encode("utf-8")
    ).hexdigest()

    metadata = {
        "knowledge_base_version": version,
        "index": INDEX,
        "exported_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "total_ingredients": len(records),
        "total_known_terms": len(known_terms),
        "total_flagged_terms": len(flagged_terms),
        "classification_counts": dict(counts),
        "bloom_filter_scope": "ALL_KNOWN_TERMS"
    }

    return known_terms, metadata


def save_json(path, data):

    temporary = path.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(
            data,
            indent=2,
            ensure_ascii=False
        ) + "\n",
        encoding="utf-8"
    )

    temporary.replace(path)

    print(f"Exported: {path.name}")


def main():

    OUTPUT.mkdir(parents=True, exist_ok=True)

    client = connect_elasticsearch()

    try:
        records = fetch_ingredients(client)
    finally:
        client.close()

    known_terms, metadata = build_export(records)

    save_json(
        OUTPUT / "known-ingredient-terms.json",
        known_terms
    )

    save_json(
        OUTPUT / "knowledge-base-metadata.json",
        metadata
    )

    print("\nExport Summary")
    print(json.dumps(metadata, indent=2))

    print("\nIngredient export completed successfully.")


if __name__ == "__main__":
    main()
