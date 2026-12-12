import json
import sqlite3
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

BASE = "http://127.0.0.1:9201"
EXPECTED = 100000

TOPICS = {
    "raw": "products-raw",
    "clean": "products-clean-v5",
    "classified": "products-classified-v5"
}

STATUS = {
    "halal": "HALAL",
    "haram": "HARAM",
    "mushbooh": "MUSHBOOH",
    "verification_need": "NEEDS_VERIFICATION"
}

FIELDS = {
    "ingredients_halal": [
        "halal_ingredients", "ingredients_halal"
    ],
    "ingredients_haram": [
        "haram_ingredients", "ingredients_haram"
    ],
    "ingredients_suspect": [
        "suspect_ingredients", "ingredients_suspect",
        "mushbooh_ingredients"
    ],
    "ingredients_unknown": [
        "unknown_ingredients", "ingredients_unknown"
    ],
    "ingredients_needs_verification": [
        "needs_verification_ingredients",
        "ingredients_needs_verification",
        "verification_ingredients"
    ]
}

PROTECTED = {
    "en:flavouring",
    "en:emulsifier",
    "en:preservative",
    "en:modified-starch",
    "en:starch",
    "en:fat",
    "en:vegetable-fat",
    "en:colour"
}

errors = Counter()
counts = {}
examples = []


def fail(kind, barcode="", detail=""):
    errors[kind] += 1

    if len(examples) < 30:
        examples.append({
            "kind": kind,
            "barcode": barcode,
            "detail": str(detail)[:500]
        })


def request(path, body=None, method=None):
    data = None

    if body is not None:
        data = json.dumps(body).encode("utf-8")

    req = urllib.request.Request(
        BASE + path,
        data=data,
        headers={"Content-Type": "application/json"},
        method=method
    )

    with urllib.request.urlopen(req, timeout=120) as response:
        return json.load(response)


def read_topic(stage, topic, db):
    print("\nReading:", topic, flush=True)

    command = [
        "docker", "exec", "halallens-kafka",
        "/opt/kafka/bin/kafka-console-consumer.sh",
        "--bootstrap-server", "localhost:9092",
        "--topic", topic,
        "--partition", "0",
        "--offset", "earliest",
        "--max-messages", str(EXPECTED),
        "--timeout-ms", "60000",
        "--consumer-property", "enable.auto.commit=false"
    ]

    count = 0

    with tempfile.TemporaryFile() as stderr:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=stderr
        )

        for line in process.stdout:
            count += 1

            try:
                item = json.loads(line)
                barcode = item.get("code" if stage == "raw" else "barcode")

                if not isinstance(barcode, str) or not barcode:
                    fail(stage + "_invalid_barcode")
                    continue

                if stage in ("raw", "clean"):
                    if "ingredients_text" not in item:
                        fail(stage + "_missing_ingredients_text", barcode)

                    payload = {
                        "ingredients_text": item.get("ingredients_text"),
                        "event_time": item.get("event_time"),
                        "original_ingredients": item.get(
                            "ingredients_tags" if stage == "raw"
                            else "raw_ingredients_tags"
                        ),
                        "original_additives": item.get(
                            "additives_tags" if stage == "raw"
                            else "raw_additives_tags"
                        )
                    }

                    if stage == "clean":
                        payload["retained_ingredients"] = item.get("ingredients")

                    if stage == "clean":
                        removed = item.get("removed_ingredients")

                        if not isinstance(removed, list):
                            fail("invalid_removed_ingredients", barcode)
                        else:
                            forbidden = PROTECTED.intersection(removed)

                            if forbidden:
                                fail(
                                    "protected_ingredients_removed",
                                    barcode,
                                    sorted(forbidden)
                                )
                else:
                    payload = item

                    for field in FIELDS:
                        if not isinstance(item.get(field), list):
                            fail("invalid_kafka_field", barcode, field)

                    if item.get("status") not in STATUS:
                        fail("invalid_kafka_status", barcode)

                try:
                    db.execute(
                        "INSERT INTO " + stage +
                        " VALUES (?, ?)",
                        (
                            barcode,
                            json.dumps(
                                payload,
                                ensure_ascii=False
                            )
                        )
                    )

                except sqlite3.IntegrityError:
                    fail(stage + "_duplicate_barcode", barcode)

            except (ValueError, TypeError) as exc:
                fail(stage + "_invalid_message", detail=exc)

            if count % 10000 == 0:
                db.commit()
                print(stage, count, "/", EXPECTED, flush=True)

        code = process.wait()

        if code != 0:
            stderr.seek(0)
            fail(
                stage + "_consumer_error",
                detail=stderr.read().decode("utf-8", errors="replace")
            )

    db.commit()
    counts[stage + "_messages"] = count
    counts[stage + "_unique"] = db.execute(
        "SELECT COUNT(*) FROM " + stage
    ).fetchone()[0]

    if count != EXPECTED:
        fail(stage + "_incorrect_count")


def compare_stages(db):
    print("\nComparing Kafka stages...", flush=True)

    for left, right in [
        ("raw", "clean"),
        ("clean", "classified")
    ]:
        for a, b in [(left, right), (right, left)]:
            missing = db.execute(
                "SELECT COUNT(*) FROM " + a +
                " LEFT JOIN " + b +
                " USING(barcode) WHERE " +
                b + ".barcode IS NULL"
            ).fetchone()[0]

            if missing:
                errors[a + "_missing_from_" + b] += missing

    for barcode, raw, clean in db.execute(
        "SELECT raw.barcode, raw.payload, clean.payload "
        "FROM raw JOIN clean USING(barcode)"
    ):
        original = json.loads(raw).get("ingredients_text")
        retained = json.loads(clean).get("ingredients_text")

        if original != retained:
            fail("original_text_mismatch", barcode)

        raw_item = json.loads(raw)
        clean_item = json.loads(clean)

        for field in (
            "event_time",
            "original_ingredients",
            "original_additives"
        ):
            if raw_item.get(field) != clean_item.get(field):
                fail("raw_clean_field_mismatch", barcode, field)

        raw_tags = set()

        for field in ("original_ingredients", "original_additives"):
            values = raw_item.get(field)

            if isinstance(values, list):
                raw_tags.update(
                    value.strip().lower()
                    for value in values
                    if isinstance(value, str)
                )

        retained_tags = clean_item.get("retained_ingredients")

        if not isinstance(retained_tags, list):
            fail("invalid_retained_ingredients", barcode)
        else:
            retained_set = {
                value.strip().lower()
                for value in retained_tags
                if isinstance(value, str)
            }

            missing_protected = (
                raw_tags.intersection(PROTECTED) - retained_set
            )

            if missing_protected:
                fail(
                    "protected_ingredients_missing",
                    barcode,
                    sorted(missing_protected)
                )


def compare_elasticsearch(db):
    mapping = request("/products-v5/_mapping")
    properties = mapping["products-v5"]["mappings"]["properties"]

    resolved = {}

    for kafka_field, candidates in FIELDS.items():
        available = [
            field for field in candidates
            if field in properties
        ]

        if len(available) != 1:
            fail(
                "unresolved_es_field",
                detail={
                    "kafka_field": kafka_field,
                    "candidates": available
                }
            )
        else:
            resolved[kafka_field] = available[0]

    print("Resolved ES fields:", resolved, flush=True)

    if len(resolved) != len(FIELDS):
        return

    count_result = request("/products-v5/_count")
    counts["elasticsearch_count"] = count_result["count"]

    if count_result["count"] != EXPECTED:
        fail("incorrect_elasticsearch_count")

    source_fields = [
        "barcode",
        "halal_status",
        "ingredients_text",
        *resolved.values()
    ]

    response = request(
        "/products-v5/_search?scroll=2m",
        {
            "size": 500,
            "sort": ["_doc"],
            "_source": source_fields,
            "query": {"match_all": {}}
        }
    )

    scroll_id = response.get("_scroll_id")
    checked = 0

    db.execute(
        "CREATE TABLE es_seen (barcode TEXT PRIMARY KEY)"
    )

    try:
        while True:
            if response.get("timed_out"):
                raise RuntimeError("Elasticsearch search timed out")

            if response.get("_shards", {}).get("failed", 0):
                raise RuntimeError("Elasticsearch shard failure")

            hits = response["hits"]["hits"]

            if not hits:
                break

            for hit in hits:
                checked += 1
                item = hit["_source"]
                barcode = item.get("barcode")

                if not isinstance(barcode, str) or not barcode:
                    fail("invalid_es_barcode")
                    continue

                try:
                    db.execute(
                        "INSERT INTO es_seen VALUES (?)",
                        (barcode,)
                    )
                except sqlite3.IntegrityError:
                    fail("duplicate_es_barcode", barcode)

                row = db.execute(
                    "SELECT classified.payload, clean.payload "
                    "FROM classified JOIN clean USING(barcode) "
                    "WHERE barcode = ?",
                    (barcode,)
                ).fetchone()

                if row is None:
                    fail("es_product_missing_from_kafka", barcode)
                    continue

                kafka = json.loads(row[0])
                clean = json.loads(row[1])

                if STATUS.get(kafka.get("status")) != item.get(
                    "halal_status"
                ):
                    fail("classification_mismatch", barcode)

                if clean.get("ingredients_text") != item.get(
                    "ingredients_text"
                ):
                    fail("indexed_text_mismatch", barcode)

                for kafka_field, es_field in resolved.items():
                    a = kafka.get(kafka_field)
                    b = item.get(es_field)

                    if (
                        not isinstance(a, list)
                        or not isinstance(b, list)
                        or not all(isinstance(x, str) for x in a + b)
                    ):
                        fail(
                            "invalid_category_array",
                            barcode,
                            kafka_field
                        )
                    elif sorted(a) != sorted(b):
                        fail(
                            "category_mismatch",
                            barcode,
                            kafka_field
                        )

                if checked % 10000 == 0:
                    print(
                        "Compared:", checked, "/", EXPECTED,
                        flush=True
                    )

            response = request(
                "/_search/scroll",
                {
                    "scroll": "2m",
                    "scroll_id": scroll_id
                }
            )

            scroll_id = response.get("_scroll_id", scroll_id)

    finally:
        if scroll_id:
            request(
                "/_search/scroll",
                {"scroll_id": [scroll_id]},
                method="DELETE"
            )

    counts["elasticsearch_checked"] = checked

    missing = db.execute(
        "SELECT COUNT(*) FROM classified "
        "LEFT JOIN es_seen USING(barcode) "
        "WHERE es_seen.barcode IS NULL"
    ).fetchone()[0]

    if missing:
        errors["kafka_products_missing_from_es"] += missing

    if checked != EXPECTED:
        fail("incorrect_checked_count")


report_path = Path(
    "results/evaluation/v5-kafka-elasticsearch-validation.json"
)

report_path.parent.mkdir(parents=True, exist_ok=True)

try:
    with tempfile.TemporaryDirectory() as temp:
        db = sqlite3.connect(
            str(Path(temp) / "validation.sqlite")
        )

        try:
            for stage, topic in TOPICS.items():
                db.execute(
                    "CREATE TABLE " + stage +
                    " (barcode TEXT PRIMARY KEY, payload TEXT)"
                )

                read_topic(stage, topic, db)

            compare_stages(db)
            compare_elasticsearch(db)

        finally:
            db.close()

except Exception as exc:
    fail("execution_error", detail=repr(exc))

report = {
    "evaluated_at": datetime.now(timezone.utc).isoformat(),
    "expected_products": EXPECTED,
    "counts": counts,
    "errors": dict(errors),
    "error_examples": examples,
    "validation_passed": not errors
}

report_path.write_text(
    json.dumps(report, indent=2, ensure_ascii=False),
    encoding="utf-8"
)

print(json.dumps(report, indent=2, ensure_ascii=False))
print("Report:", report_path)

if errors:
    raise SystemExit("VALIDATION FAILED")

print("KAFKA-ELASTICSEARCH VALIDATION PASSED.")