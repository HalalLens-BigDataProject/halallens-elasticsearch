import argparse
import gzip
import hashlib
import json

from pathlib import Path
from datetime import datetime, timezone
from collections import Counter

from es_connection import (
    PROJECT_ROOT,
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


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--index",
        default=PRODUCTS_INDEX
    )

    parser.add_argument(
        "--expected-count",
        type=int,
        default=None
    )

    args = parser.parse_args()

    index = args.index

    if not index_exists(index):
        raise RuntimeError("Index does not exist: " + index)

    output = PROJECT_ROOT / "output/exports" / index

    output.mkdir(parents=True, exist_ok=True)

    target = output / (index + ".jsonl.gz")
    temporary = output / (index + ".jsonl.gz.part")
    manifest_path = output / "manifest.json"

    if target.exists() or manifest_path.exists():
        raise RuntimeError(
            "Export already exists. Preserve or move it first."
        )

    request("POST", "/" + index + "/_refresh")

    expected = request(
        "GET",
        "/" + index + "/_count"
    )["count"]

    if (
        args.expected_count is not None
        and expected != args.expected_count
    ):
        raise RuntimeError("Unexpected source document count.")

    mapping = request(
        "GET",
        "/" + index + "/_mapping"
    )[index]["mappings"]

    settings = request(
        "GET",
        "/" + index + "/_settings"
    )[index]["settings"]["index"]

    index_definition = {
        "settings": {
            "number_of_shards": settings["number_of_shards"],
            "number_of_replicas": settings["number_of_replicas"]
        },
        "mappings": mapping
    }

    if "analysis" in settings:
        index_definition["settings"]["analysis"] = settings["analysis"]

    result = request(
        "POST",
        "/" + index + "/_search?scroll=3m",
        {
            "size": 500,
            "sort": ["_doc"],
            "track_total_hits": True,
            "query": {"match_all": {}}
        }
    )

    scroll_id = result["_scroll_id"]

    count = 0
    identifiers = set()
    barcodes = set()
    statuses = Counter()
    versions = Counter()

    print("Exporting:", index)
    print("Expected documents:", expected)

    try:

        with gzip.open(
            temporary,
            "wt",
            encoding="utf-8"
        ) as file:

            while result["hits"]["hits"]:

                for hit in result["hits"]["hits"]:

                    identifier = hit["_id"]
                    source = hit["_source"]

                    if identifier in identifiers:
                        raise RuntimeError("Duplicate document ID.")

                    barcode = source.get("barcode")

                    if not isinstance(barcode, str) or not barcode:
                        raise RuntimeError("Invalid barcode.")

                    identifiers.add(identifier)
                    barcodes.add(barcode)

                    statuses[source["halal_status"]] += 1
                    versions[source["knowledge_base_version"]] += 1

                    file.write(
                        json.dumps(
                            {
                                "_id": identifier,
                                "_source": source
                            },
                            ensure_ascii=False
                        ) + "\n"
                    )

                    count += 1

                    if count % 10000 == 0:
                        print("Exported:", count)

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

    if count != expected:
        raise RuntimeError("Export document count mismatch.")

    if len(identifiers) != count:
        raise RuntimeError("Document ID validation failed.")

    if len(barcodes) != count:
        raise RuntimeError("Duplicate product barcodes detected.")

    temporary.replace(target)

    manifest = {
        "format_version": 1,
        "source_index": index,
        "data_file": target.name,
        "sha256": file_hash(target),
        "document_count": count,
        "unique_document_ids": len(identifiers),
        "unique_barcodes": len(barcodes),
        "classification_distribution": dict(statuses),
        "knowledge_base_versions": dict(versions),
        "index_definition": index_definition,
        "exported_at": datetime.now(timezone.utc).isoformat()
    }

    manifest_path.write_text(
        json.dumps(
            manifest,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n===== EXPORT SUMMARY =====")
    print("Documents:", count)
    print("Unique barcodes:", len(barcodes))
    print("Classification:", dict(statuses))
    print("SHA256:", manifest["sha256"])
    print("Compressed size MB:", round(
        target.stat().st_size / 1024 / 1024, 2
    ))
    print("Output:", output)

    print("\nPRODUCT EXPORT COMPLETED.")


if __name__ == "__main__":
    main()
