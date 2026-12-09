import json
from pathlib import Path
from urllib.request import Request, urlopen

BASE_URL = "http://127.0.0.1:9200"
SOURCE_INDEX = "knowledge-base-v1"
TARGET_INDEX = "knowledge-base-v2"

def request(method, endpoint, body=None, content_type="application/json"):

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

    with urlopen(req) as response:
        return json.load(response)

records = json.loads(
    Path("data/processed/knowledge-base-v2.json")
    .read_text(encoding="utf-8")
)

original = request("GET", "/" + SOURCE_INDEX)[SOURCE_INDEX]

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

for start in range(0, len(records), 200):

    group = records[start:start + 200]
    lines = []

    for record in group:

        lines.append(json.dumps({
            "index": {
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

    print("Indexed:", len(group))

request("POST", "/" + TARGET_INDEX + "/_refresh")

v1 = request("GET", "/" + SOURCE_INDEX + "/_count")
v2 = request("GET", "/" + TARGET_INDEX + "/_count")

assert v1["count"] == 773
assert v2["count"] == len(records) == 795

print("\nV1 records:", v1["count"])
print("V2 records:", v2["count"])
print("Both knowledge base versions are available.")
