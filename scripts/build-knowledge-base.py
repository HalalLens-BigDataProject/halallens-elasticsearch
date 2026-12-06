import csv
import json
import re
import hashlib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "data" / "sources"
OUTPUT = ROOT / "output"

VALID_STATUSES = {
    "HALAL",
    "HARAM",
    "MUSHBOOH",
    "NEEDS_VERIFICATION"
}


def normalize(value):
    return value.strip().lower()


def read_csv(filename):
    with (SOURCES / filename).open(
        encoding="utf-8-sig",
        newline=""
    ) as file:
        return list(csv.DictReader(file))


def parse_bool(value):
    normalized = normalize(value)

    if normalized not in {"true", "false"}:
        raise ValueError(f"Invalid boolean: {value}")

    return normalized == "true"


def parse_aliases(value):
    return sorted({
        normalize(alias)
        for alias in value.split("|")
        if alias.strip()
    })


def validate_status(status):
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid status: {status}")

    return status


def make_evidence(source, url, description, title):
    return {
        "title": title,
        "source": source,
        "url": url,
        "description": description
    }


def stable_id(name):
    digest = hashlib.sha256(
        normalize(name).encode("utf-8")
    ).hexdigest()[:16]

    return f"ING-{digest}"


def build_knowledge_base():

    additives = read_csv("e-number-halal-status.csv")
    general = read_csv("general-ingredients.csv")
    overrides = read_csv("classification-overrides.csv")

    name_counts = Counter(
        normalize(row["common_name"])
        for row in additives
        if row["common_name"].strip()
    )

    curated_terms = set()

    for row in general + overrides:
        curated_terms.add(normalize(row["ingredient_name"]))
        curated_terms.update(parse_aliases(row["aliases"]))

    override_map = {}

    for row in overrides:
        code = normalize(row["e_code"])

        if code in override_map:
            raise ValueError(f"Duplicate override: {code}")

        override_map[code] = row

    records = []
    seen_codes = set()
    review_items = []

    for row in additives:

        code = normalize(row["e_code"])
        original_name = normalize(row["common_name"])

        if not re.fullmatch(r"e\d+[a-z]*", code):
            raise ValueError(f"Invalid E-number: {code}")

        if code in seen_codes:
            raise ValueError(f"Duplicate E-number: {code}")

        seen_codes.add(code)

        status = validate_status(row["halal_status"])

        reason = row["summary"].strip()

        evidence = [
            make_evidence(
                "HalalLens",
                row["source_url"],
                reason,
                f"E-number reference: {code.upper()}"
            )
        ]

        record = {
            "ingredient_id": f"ADD-{code.upper()}",
            "ingredient_name": code,
            "aliases": [],
            "e_numbers": [code],
            "classification": status,
            "origin": "unknown",
            "reason": reason,
            "evidence": evidence,
            "requires_verification": parse_bool(
                row["source_dependent"]
            ),
            "is_verified": False
        }

        if code in override_map:

            override = override_map[code]

            record.update({
                "ingredient_name": normalize(
                    override["ingredient_name"]
                ),
                "aliases": parse_aliases(
                    override["aliases"]
                ),
                "classification": validate_status(
                    override["classification"]
                ),
                "origin": override["origin"],
                "reason": override["reason"],
                "requires_verification": parse_bool(
                    override["requires_verification"]
                )
            })

            record["evidence"].append(
                make_evidence(
                    override["source"],
                    override["source_url"],
                    override["reason"],
                    "Curated classification review"
                )
            )

        else:

            review_reason = None

            if not original_name:
                review_reason = "Missing common name"

            elif name_counts[original_name] > 1:
                review_reason = "Ambiguous common name"

            elif original_name in curated_terms:
                review_reason = "Conflicts with curated term"

            else:
                review_reason = "Auto-extracted name requires review"

            review_items.append({
                "e_code": code,
                "original_name": original_name,
                "source_classification": status,
                "review_reason": review_reason
            })

        records.append(record)

    unknown_overrides = set(override_map) - seen_codes

    if unknown_overrides:
        raise ValueError(
            f"Overrides without matching codes: {unknown_overrides}"
        )

    for row in general:

        name = normalize(row["ingredient_name"])

        records.append({
            "ingredient_id": stable_id(name),
            "ingredient_name": name,
            "aliases": parse_aliases(row["aliases"]),
            "e_numbers": [],
            "classification": validate_status(
                row["classification"]
            ),
            "origin": row["origin"],
            "reason": row["reason"],
            "evidence": [
                make_evidence(
                    row["source"],
                    row["source_url"],
                    row["reason"],
                    "General ingredient reference"
                )
            ],
            "requires_verification": parse_bool(
                row["requires_verification"]
            ),
            "is_verified": False
        })

    return records, review_items


def validate_records(records):

    seen_ids = set()
    term_owners = {}

    for record in records:

        ingredient_id = record["ingredient_id"]

        if ingredient_id in seen_ids:
            raise ValueError(f"Duplicate ID: {ingredient_id}")

        seen_ids.add(ingredient_id)

        terms = (
            [record["ingredient_name"]]
            + record["aliases"]
            + record["e_numbers"]
        )

        for term in terms:

            term = normalize(term)

            if not term:
                raise ValueError("Empty ingredient term")

            previous = term_owners.get(term)

            if previous and previous != ingredient_id:
                raise ValueError(f"Conflicting term: {term}")

            term_owners[term] = ingredient_id

        if not record["evidence"]:
            raise ValueError(f"Missing evidence: {ingredient_id}")

    return len(term_owners)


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


def main():

    records, review_items = build_knowledge_base()

    import runpy

    enrichment = runpy.run_path(
        str(ROOT / "scripts" / "enrich-additive-names.py")
    )

    records, rejected_names = enrichment["enrich_records"](
        records
    )

    OUTPUT.mkdir(parents=True, exist_ok=True)

    save_json(
        OUTPUT / "official-name-conflicts.json",
        rejected_names
    )

    named_codes = {
        code
        for record in records
        for code in record["e_numbers"]
        if record["ingredient_name"] != code
    }

    review_items = [
        item
        for item in review_items
        if item["e_code"] not in named_codes
    ]

    total_terms = validate_records(records)

    records.sort(key=lambda row: row["ingredient_id"])

    version = hashlib.sha256(
        json.dumps(
            records,
            sort_keys=True,
            ensure_ascii=False
        ).encode("utf-8")
    ).hexdigest()

    counts = Counter(
        record["classification"]
        for record in records
    )

    summary = {
        "knowledge_base_version": version,
        "total_records": len(records),
        "total_unique_terms": total_terms,
        "classification_counts": dict(counts),
        "records_requiring_name_review": len(review_items),
        "verified_records": sum(
            record["is_verified"]
            for record in records
        )
    }

    OUTPUT.mkdir(parents=True, exist_ok=True)

    save_json(
        OUTPUT / "knowledge-base-candidate.json",
        records
    )

    save_json(
        OUTPUT / "knowledge-base-review.json",
        review_items
    )

    save_json(
        OUTPUT / "knowledge-base-summary.json",
        summary
    )

    print("Knowledge Base build completed.")
    print(json.dumps(summary, indent=2))
    print("All ingredient IDs and lookup terms are unique.")
    print("Original source files remain unchanged.")


if __name__ == "__main__":
    main()
