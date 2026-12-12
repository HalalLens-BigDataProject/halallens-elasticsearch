import argparse
import hashlib
import json
import re

from pathlib import Path
from collections import Counter

from es_connection import (
    PROJECT_ROOT,
    KNOWLEDGE_BASE_INDEX,
    request,
    index_exists
)


VALID_STATUSES = {
    "HALAL",
    "HARAM",
    "MUSHBOOH",
    "NEEDS_VERIFICATION"
}


def normalize(value):

    return " ".join(value.strip().lower().split())


def validate_records(records):

    if not isinstance(records, list) or not records:
        raise ValueError("Knowledge base must be a non-empty list.")

    identifiers = set()
    lookup = {}

    for record in records:

        identifier = record["ingredient_id"]

        if not identifier or identifier in identifiers:
            raise ValueError(
                "Invalid or duplicate ingredient ID: " + str(identifier)
            )

        identifiers.add(identifier)

        if record["classification"] not in VALID_STATUSES:
            raise ValueError(
                "Invalid classification: " + identifier
            )

        for field in [
            "is_verified",
            "requires_verification"
        ]:

            if not isinstance(record.get(field), bool):
                raise ValueError(
                    "Invalid boolean field: " + identifier
                    + " / " + field
                )

        terms = (
            [record["ingredient_name"]]
            + record.get("aliases", [])
            + record.get("e_numbers", [])
        )

        for term in terms:

            key = normalize(term)

            if not key:
                raise ValueError(
                    "Empty lookup term: " + identifier
                )

            owner = lookup.get(key)

            if owner is not None and owner != identifier:
                raise ValueError(
                    "Conflicting lookup term: " + key
                )

            lookup[key] = identifier

    for term, identifier in lookup.items():

        without_prefix = term.removeprefix("en:")

        candidates = {
            without_prefix,
            normalize(without_prefix.replace("-", " "))
        }

        owners = {
            lookup[candidate]
            for candidate in candidates
            if candidate in lookup
        }

        owners.add(identifier)

        if len(owners) > 1:
            raise ValueError(
                "Ambiguous normalized lookup: " + term
            )

    return lookup


def calculate_version(records):

    ordered = sorted(
        records,
        key=lambda record: record["ingredient_id"]
    )

    content = [
        {
            key: value
            for key, value in record.items()
            if key != "updated_at"
        }
        for record in ordered
    ]

    serialized = json.dumps(
        content,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":")
    )

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()


def read_index(index):

    documents = {}

    result = request(
        "POST",
        "/" + index + "/_search?scroll=2m",
        {
            "size": 500,
            "sort": ["_doc"],
            "query": {"match_all": {}}
        }
    )

    scroll_id = result["_scroll_id"]

    try:

        while result["hits"]["hits"]:

            for hit in result["hits"]["hits"]:

                identifier = hit["_id"]

                if identifier in documents:
                    raise RuntimeError(
                        "Duplicate indexed ID: " + identifier
                    )

                documents[identifier] = hit["_source"]

            result = request(
                "POST",
                "/_search/scroll",
                {
                    "scroll": "2m",
                    "scroll_id": scroll_id
                }
            )

            scroll_id = result["_scroll_id"]

    finally:

        request(
            "DELETE",
            "/_search/scroll",
            {"scroll_id": [scroll_id]}
        )

    return documents


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--file",
        default=str(
            PROJECT_ROOT
            / "data/processed/knowledge-base-v5.json"
        )
    )

    parser.add_argument(
        "--index",
        default=KNOWLEDGE_BASE_INDEX
    )

    parser.add_argument(
        "--dry-run",
        action="store_true"
    )

    args = parser.parse_args()

    index = args.index

    if not re.fullmatch(
        r"[a-z0-9][a-z0-9._-]*",
        index
    ):

        raise ValueError("Invalid index name.")

    source = Path(args.file)

    records = json.loads(
        source.read_text(encoding="utf-8-sig")
    )

    lookup = validate_records(records)

    version = calculate_version(records)

    distribution = dict(
        Counter(
            record["classification"]
            for record in records
        )
    )

    expected = {
        record["ingredient_id"]: record
        for record in records
    }

    summary = {
        "index": index,
        "records": len(records),
        "unique_lookup_terms": len(lookup),
        "knowledge_base_version": version,
        "classification_distribution": distribution
    }

    print("\n===== KNOWLEDGE BASE VALIDATION =====")

    print(json.dumps(summary, indent=2))

    mapping = json.loads(
        (
            PROJECT_ROOT
            / "mappings/knowledge-base-mapping.json"
        ).read_text(encoding="utf-8-sig")
    )

    if args.dry_run:

        print("\nDRY RUN PASSED.")
        print("No Elasticsearch data was modified.")
        return

    exists = index_exists(index)

    if not exists:

        response = request(
            "PUT",
            "/" + index,
            mapping
        )

        if not response.get("acknowledged"):
            raise RuntimeError("Index creation failed.")

        print("Index created:", index)

    actual_mapping = request(
        "GET",
        "/" + index + "/_mapping"
    )[index]["mappings"]

    if actual_mapping != mapping["mappings"]:

        raise RuntimeError(
            "Target index mapping differs from expected mapping."
        )

    request("POST", "/" + index + "/_refresh")

    existing_count = request(
        "GET",
        "/" + index + "/_count"
    )["count"]

    if existing_count > 0:

        actual = read_index(index)

        if actual != expected:

            raise RuntimeError(
                "Target index contains different data. "
                "No existing documents were overwritten."
            )

        print("Existing knowledge base matches source.")

    else:

        for start in range(0, len(records), 200):

            group = records[start:start + 200]

            lines = []

            for record in group:

                lines.append(
                    json.dumps({
                        "create": {
                            "_index": index,
                            "_id": record["ingredient_id"]
                        }
                    })
                )

                lines.append(
                    json.dumps(
                        record,
                        ensure_ascii=False
                    )
                )

            response = request(
                "POST",
                "/_bulk",
                "\n".join(lines) + "\n",
                "application/x-ndjson"
            )

            if response.get("errors"):

                failures = [
                    item
                    for item in response["items"]
                    if item["create"].get("error")
                ]

                raise RuntimeError(
                    json.dumps(
                        failures[:5],
                        ensure_ascii=False
                    )
                )

            if len(response["items"]) != len(group):
                raise RuntimeError("Bulk response mismatch.")

            print(
                "Indexed:",
                min(start + len(group), len(records)),
                "/",
                len(records)
            )

    request("POST", "/" + index + "/_refresh")

    actual = read_index(index)

    if actual != expected:
        raise RuntimeError("Source validation failed.")

    count = request(
        "GET",
        "/" + index + "/_count"
    )["count"]

    if count != len(records):
        raise RuntimeError("Document count mismatch.")

    summary["source_data_matches_index"] = True
    summary["duplicate_ids"] = 0
    summary["conflicting_lookup_terms"] = 0

    output = PROJECT_ROOT / "output/validation"

    output.mkdir(parents=True, exist_ok=True)

    (output / (index + "-validation.json")).write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8"
    )

    print("\nKNOWLEDGE BASE LOADED AND VALIDATED.")


if __name__ == "__main__":
    main()
