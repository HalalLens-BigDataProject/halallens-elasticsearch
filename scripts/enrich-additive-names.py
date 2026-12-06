import csv
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "data" / "sources" / "official-additive-names.csv"


def normalize(value):
    return value.strip().lower()


def extract_names(value):

    names = []

    for name in value.split(";"):

        name = re.sub(
            r"^\s*\([ivx]+\)\s*",
            "",
            name,
            flags=re.IGNORECASE
        )

        name = normalize(name)

        if name and name not in names:
            names.append(name)

    return names


def load_official_names():

    with SOURCE.open(
        encoding="utf-8-sig",
        newline=""
    ) as file:

        rows = list(csv.DictReader(file))

    records = {}

    for row in rows:

        code = normalize(row["e_code"])

        if code in records:
            raise ValueError(
                f"Duplicate official code: {code}"
            )

        records[code] = row

    return records


def official_evidence(row):

    return {
        "title": "Official additive identity reference",
        "source": row["source"],
        "url": row["source_url"],
        "description": (
            f'{row["e_code"]}: {row["official_name"]}. '
            "Identity reference only; not a halal ruling."
        )
    }


def enrich_records(records):

    official = load_official_names()

    code_records = {}

    for record in records:

        for code in record["e_numbers"]:
            code_records[normalize(code)] = record

    matched_count = 0
    added_count = 0

    proposals = defaultdict(set)
    protected_terms = {}

    for record in records:

        terms = (
            [record["ingredient_name"]]
            + record["aliases"]
            + record["e_numbers"]
        )

        for term in terms:
            protected_terms[normalize(term)] = (
                record["ingredient_id"]
            )

    for code, row in official.items():

        names = extract_names(
            row["official_name"]
        )

        if code in code_records:

            record = code_records[code]

            record["evidence"].append(
                official_evidence(row)
            )

            matched_count += 1

        else:

            record = {
                "ingredient_id": f"ADD-{code.upper()}",
                "ingredient_name": code,
                "aliases": [],
                "e_numbers": [code],
                "classification": "NEEDS_VERIFICATION",
                "origin": "unknown",
                "reason": (
                    "Official additive identity is available, "
                    "but halal classification requires evidence."
                ),
                "evidence": [
                    official_evidence(row)
                ],
                "requires_verification": True,
                "is_verified": False
            }

            records.append(record)
            code_records[code] = record

            protected_terms[code] = (
                record["ingredient_id"]
            )

            added_count += 1

        for name in names:
            proposals[name].add(
                record["ingredient_id"]
            )

    accepted_count = 0
    rejected_names = []

    records_by_id = {
        record["ingredient_id"]: record
        for record in records
    }

    for name, owners in sorted(proposals.items()):

        if len(owners) != 1:

            rejected_names.append({
                "name": name,
                "reason": "Multiple official code owners",
                "ingredient_ids": sorted(owners)
            })

            continue

        owner = next(iter(owners))

        existing_owner = protected_terms.get(name)

        if existing_owner and existing_owner != owner:

            rejected_names.append({
                "name": name,
                "reason": "Conflicts with an existing lookup term",
                "ingredient_ids": sorted({
                    owner,
                    existing_owner
                })
            })

            continue

        record = records_by_id[owner]

        if name != record["ingredient_name"]:
            record["aliases"].append(name)

        protected_terms[name] = owner

        accepted_count += 1

    for record in records:

        record["aliases"] = sorted(
            set(record["aliases"])
        )

    for code, row in official.items():

        record = code_records[code]

        if record["ingredient_name"] != code:
            continue

        names = extract_names(row["official_name"])

        for name in names:

            if (
                name in record["aliases"]
                and protected_terms.get(name)
                == record["ingredient_id"]
            ):

                record["ingredient_name"] = name

                record["aliases"].remove(name)

                break

    print(f"Matched official codes: {matched_count}")
    print(f"Added unclassified codes: {added_count}")
    print(f"Accepted official names: {accepted_count}")
    print(f"Rejected ambiguous names: {len(rejected_names)}")

    return records, rejected_names
