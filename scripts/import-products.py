import argparse
import gzip
import hashlib
import json
import re

from pathlib import Path
from collections import Counter

from es_connection import (
    PRODUCTS_INDEX,
    request,
    index_exists
)


def file_hash(path):

    digest = hashlib.sha256()

    with path.open("rb") as file:

        for block in iter(
            lambda: file.read(1024 * 1024),
            b""
        ):
            digest.update(block)

    return digest.hexdigest()


def read_documents(path):

    with gzip.open(
        path,
        "rt",
        encoding="utf-8"
    ) as file:

        for line in file:

            if line.strip():
                yield json.loads(line)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--manifest",
        required=True
    )

    parser.add_argument(
        "--index",
        default=PRODUCTS_INDEX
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

    manifest_path = Path(args.manifest).resolve()

    manifest = json.loads(
        manifest_path.read_text(encoding="utf-8-sig")
    )

    if manifest["format_version"] != 1:
        raise ValueError("Unsupported export format.")

    filename = manifest["data_file"]

    if Path(filename).name != filename:
        raise ValueError("Invalid export filename.")

    data_path = manifest_path.parent / filename

    print("Validating SHA256...")

    if file_hash(data_path) != manifest["sha256"]:
        raise RuntimeError("File checksum mismatch.")

    identifiers = set()
    barcodes = set()
    statuses = Counter()
    versions = Counter()
    expected_hashes = {}

    def document_hash(source):

        serialized = json.dumps(
            source,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":")
        )

        return hashlib.sha256(
            serialized.encode("utf-8")
        ).hexdigest()

    count = 0

    print("Validating product records...")

    for document in read_documents(data_path):

        identifier = document["_id"]
        source = document["_source"]

        barcode = source.get("barcode")

        if not isinstance(barcode, str) or not barcode:
            raise RuntimeError("Invalid barcode.")

        if identifier in identifiers:
            raise RuntimeError("Duplicate document ID.")

        if barcode in barcodes:
            raise RuntimeError("Duplicate barcode.")

        identifiers.add(identifier)
        barcodes.add(barcode)

        expected_hashes[identifier] = document_hash(source)

        statuses[source["halal_status"]] += 1
        versions[source["knowledge_base_version"]] += 1

        count += 1

    assert count == manifest["document_count"]
    assert len(barcodes) == manifest["unique_barcodes"]
    assert len(identifiers) == manifest["unique_document_ids"]

    assert dict(statuses) == manifest[
        "classification_distribution"
    ]

    assert dict(versions) == manifest[
        "knowledge_base_versions"
    ]

    print("Validated documents:", count)
    print("Unique barcodes:", len(barcodes))
    print("Classification:", dict(statuses))

    if args.dry_run:

        print("\nIMPORT DRY RUN PASSED.")
        print("No Elasticsearch data was modified.")
        return

    definition = manifest["index_definition"]

    if index_exists(index):

        request("POST", "/" + index + "/_refresh")

        existing = request(
            "GET",
            "/" + index + "/_count"
        )["count"]

        if existing != 0:
            raise RuntimeError(
                "Target index is not empty. Import cancelled."
            )

        actual_mapping = request(
            "GET",
            "/" + index + "/_mapping"
        )[index]["mappings"]

        if actual_mapping != definition["mappings"]:
            raise RuntimeError("Target mapping mismatch.")

    else:

        result = request(
            "PUT",
            "/" + index,
            definition
        )

        if not result.get("acknowledged"):
            raise RuntimeError("Index creation failed.")

    def index_batch(documents):

        lines = []

        for document in documents:

            lines.append(json.dumps({
                "create": {
                    "_index": index,
                    "_id": document["_id"]
                }
            }))

            lines.append(
                json.dumps(
                    document["_source"],
                    ensure_ascii=False
                )
            )

        result = request(
            "POST",
            "/_bulk",
            "\n".join(lines) + "\n",
            "application/x-ndjson"
        )

        if result.get("errors"):

            failures = [
                item
                for item in result["items"]
                if item["create"].get("error")
            ]

            raise RuntimeError(
                json.dumps(failures[:5])
            )

        if len(result["items"]) != len(documents):
            raise RuntimeError("Bulk response mismatch.")

    batch = []
    imported = 0

    for document in read_documents(data_path):

        batch.append(document)

        if len(batch) == 200:

            index_batch(batch)

            imported += len(batch)
            batch.clear()

            if imported % 10000 == 0:
                print("Imported:", imported)

    if batch:

        index_batch(batch)
        imported += len(batch)

    request("POST", "/" + index + "/_refresh")

    actual_count = request(
        "GET",
        "/" + index + "/_count"
    )["count"]

    assert actual_count == count
    assert imported == count

    print("Validating indexed document contents...")

    result = request(
        "POST",
        "/" + index + "/_search?scroll=3m",
        {
            "size": 500,
            "sort": ["_doc"],
            "query": {"match_all": {}}
        }
    )

    scroll_id = result["_scroll_id"]

    validated = set()

    try:

        while result["hits"]["hits"]:

            for hit in result["hits"]["hits"]:

                identifier = hit["_id"]

                if identifier in validated:
                    raise RuntimeError("Duplicate indexed document.")

                if expected_hashes.get(identifier) != document_hash(
                    hit["_source"]
                ):
                    raise RuntimeError(
                        "Indexed document mismatch: " + identifier
                    )

                validated.add(identifier)

            result = request(
                "POST",
                "/_search/scroll",
                {
                    "scroll": "3m",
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

    assert validated == identifiers

    print("\n===== IMPORT SUMMARY =====")
    print("Target index:", index)
    print("Imported documents:", imported)
    print("Validated documents:", len(validated))
    print("Source content matches index: True")

    print("\nPRODUCT IMPORT COMPLETED AND VALIDATED.")


if __name__ == "__main__":
    main()
