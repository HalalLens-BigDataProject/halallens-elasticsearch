import json

from pathlib import Path
from collections import Counter
from urllib.request import Request, urlopen
from urllib.error import HTTPError

BASE_URL = "http://127.0.0.1:9200"

SOURCE_INDEX = "knowledge-base-v3"
TARGET_INDEX = "knowledge-base-v4"

EXPECTED_RECORDS = 3480
EXPECTED_TERMS = 6042


def request(method, endpoint, body=None,
            content_type="application/json"):

    if isinstance(body, dict):
        body = json.dumps(body).encode("utf-8")

    elif isinstance(body, str):
        body = body.encode("utf-8")

    req = Request(
        BASE_URL + endpoint,
        data=body,
        method=method,
        headers={"Content-Type": content_type}
    )

    with urlopen(req, timeout=120) as response:
        return json.load(response)


def index_exists(index):

    req = Request(
        BASE_URL + "/" + index,
        method="HEAD"
    )

    try:
        with urlopen(req, timeout=30):
            return True

    except HTTPError as error:

        if error.code == 404:
            return False

        raise


def normalize(term):

    term = term.strip().lower()

    if term.startswith("en:"):
        term = term[3:]

    return " ".join(term.split())


def validate_records(records):

    assert len(records) == EXPECTED_RECORDS

    ids = set()
    lookup = {}

    for record in records:

        identifier = record["ingredient_id"]

        assert identifier not in ids

        ids.add(identifier)

        assert record["classification"] in {
            "HALAL",
            "HARAM",
            "MUSHBOOH",
            "NEEDS_VERIFICATION"
        }

        terms = (
            [record["ingredient_name"]]
            + record.get("aliases", [])
            + record.get("e_numbers", [])
        )

        for value in terms:

            term = normalize(value)

            assert term

            if term in lookup:

                assert lookup[term] == identifier, (
                    "Conflicting lookup term: " + term
                )

            lookup[term] = identifier

    assert len(lookup) == EXPECTED_TERMS

    return lookup


records = json.loads(
    Path("data/processed/knowledge-base-v4.json")
    .read_text(encoding="utf-8")
)

lookup = validate_records(records)

print("Local records validated:", len(records))
print("Unique lookup terms:", len(lookup))

assert not index_exists(TARGET_INDEX), (
    "Target index already exists. "
    "No existing index was modified."
)

original = request(
    "GET",
    "/" + SOURCE_INDEX
)[SOURCE_INDEX]

settings = original["settings"]["index"]

mapping = {
    "settings": {
        "number_of_shards": 1,
        "number_of_replicas": 0,
        "analysis": settings.get("analysis", {})
    },
    "mappings": original["mappings"]
}

response = request(
    "PUT",
    "/" + TARGET_INDEX,
    mapping
)

assert response["acknowledged"]

print("Created:", TARGET_INDEX)

indexed = 0

for start in range(0, len(records), 200):

    group = records[start:start + 200]

    lines = []

    for record in group:

        lines.append(json.dumps({
            "create": {
                "_index": TARGET_INDEX,
                "_id": record["ingredient_id"]
            }
        }))

        lines.append(json.dumps(
            record,
            ensure_ascii=False
        ))

    body = "\n".join(lines) + "\n"

    result = request(
        "POST",
        "/_bulk",
        body,
        "application/x-ndjson"
    )

    if result["errors"]:

        raise RuntimeError(json.dumps(
            result,
            ensure_ascii=False
        ))

    assert len(result["items"]) == len(group)

    indexed += len(group)

    print(
        "Indexed:",
        indexed,
        "/",
        len(records)
    )


request(
    "POST",
    "/" + TARGET_INDEX + "/_refresh"
)

count = request(
    "GET",
    "/" + TARGET_INDEX + "/_count"
)["count"]

assert count == EXPECTED_RECORDS

result = request(
    "POST",
    "/" + TARGET_INDEX + "/_search",
    {
        "size": 10000,
        "track_total_hits": True,
        "query": {
            "match_all": {}
        }
    }
)

assert not result["timed_out"]
assert result["_shards"]["failed"] == 0
assert result["hits"]["total"]["value"] == count

loaded = [
    hit["_source"]
    for hit in result["hits"]["hits"]
]

loaded_lookup = validate_records(loaded)

assert loaded_lookup == lookup

expected = {
    record["ingredient_id"]: record
    for record in records
}

actual = {
    record["ingredient_id"]: record
    for record in loaded
}

assert actual == expected

distribution = dict(Counter(
    record["classification"]
    for record in loaded
))

assert distribution == {
    "HALAL": 708,
    "HARAM": 24,
    "MUSHBOOH": 199,
    "NEEDS_VERIFICATION": 2549
}

summary = {
    "index": TARGET_INDEX,
    "records": count,
    "unique_lookup_terms": len(loaded_lookup),
    "classification_distribution": distribution,
    "source_data_matches_index": True,
    "duplicate_ids": 0,
    "conflicting_lookup_terms": 0
}

Path(
    "output/analysis/v4-elasticsearch-validation.json"
).write_text(
    json.dumps(summary, indent=2),
    encoding="utf-8"
)

print("\nElasticsearch validation:")
print(json.dumps(summary, indent=2))

for index in [
    "knowledge-base-v1",
    "knowledge-base-v3",
    "knowledge-base-v4"
]:

    count = request(
        "GET",
        "/" + index + "/_count"
    )["count"]

    print(index, ":", count)

print("\nKnowledge Base V4 loaded and validated successfully.")
