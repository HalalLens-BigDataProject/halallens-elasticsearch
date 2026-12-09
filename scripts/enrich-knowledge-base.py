import json
import hashlib
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict
from urllib.request import urlopen

URL = "http://127.0.0.1:9200"

with urlopen(
    URL + "/knowledge-base-v1/_search?size=10000&track_total_hits=true"
) as response:
    result = json.load(response)

records = [
    hit["_source"]
    for hit in result["hits"]["hits"]
]

assert not result["timed_out"]
assert result["_shards"]["failed"] == 0
assert len(records) == result["hits"]["total"]["value"]

def normalize(value):
    return value.strip().lower()

def build_term_index(records):
    index = defaultdict(set)

    for record in records:
        terms = (
            [record["ingredient_name"]]
            + record.get("aliases", [])
            + record.get("e_numbers", [])
        )

        for term in terms:
            index[normalize(term)].add(
                record["ingredient_id"]
            )

    return index

before = build_term_index(records)

by_id = {
    record["ingredient_id"]: record
    for record in records
}

updates = {
    "ING-850cd387f3ba6429": [
        "natural flavouring",
        "natural flavoring"
    ],
    "ING-ab4a7be3fc11c601": [
        "artificial flavouring",
        "artificial flavoring"
    ],
    "ADD-E322": [
        "lecithin"
    ]
}

added = 0

for ingredient_id, aliases in updates.items():

    record = by_id[ingredient_id]

    for alias in aliases:

        term = normalize(alias)

        owners = before.get(term, set())

        if owners - {ingredient_id}:
            raise ValueError(
                "Alias conflict: " + term
            )

        if term not in before:

            record["aliases"].append(term)

            before[term].add(ingredient_id)

            record["updated_at"] = datetime.now(
                timezone.utc
            ).isoformat()

            added += 1

            print(
                "Added:",
                term,
                "->",
                record["ingredient_name"]
            )

    record["aliases"] = sorted(
        set(record["aliases"])
    )


# Additional reference records

flavor_source = (
    "https://ifanca.org/resources/"
    "another-warning-dont-ignore-flavors-in-your-food/"
)

general_source = (
    "https://ifanca.org/resources/"
    "halal-shoppers-guide-to-ingredients/"
)

new_entries = [
    (
        "whey powder",
        [],
        "MUSHBOOH",
        "animal",
        "Enzyme origin and cheese production require verification.",
        flavor_source
    ),
    (
        "whey protein",
        [],
        "MUSHBOOH",
        "animal",
        "Processing enzymes and production methods require verification.",
        flavor_source
    ),
    (
        "lactose",
        [],
        "MUSHBOOH",
        "animal",
        "Enzyme-assisted production may require source verification.",
        flavor_source
    ),
    (
        "natural and artificial flavouring",
        ["natural and artificial flavoring"],
        "MUSHBOOH",
        "variable",
        "Flavor compositions and carriers require verification.",
        flavor_source
    )
]

unresolved_entries = [
    ("chocolate", [], "variable"),
    ("milk chocolate", [], "variable"),
    ("semi sweet chocolate", [], "variable"),
    ("milk powder", [], "animal"),
    ("skimmed milk powder", [], "animal"),
    ("whole milk powder", [], "animal"),
    ("milkfat", ["milk fat"], "animal"),
    ("glucose", [], "variable"),
    ("vegetable oil", [], "plant"),
    ("corn syrup", [], "plant"),
    ("dextrose", [], "variable"),
    ("yeast", [], "variable"),
    ("fruit juice", [], "plant"),
    ("milk proteins", [], "animal"),
    ("protein", [], "unknown"),
    ("animal protein", [], "animal"),
    ("soy lecithin", ["soya lecithin"], "plant"),
    ("camomile flower", ["chamomile flower"], "plant")
]

for name, aliases, origin in unresolved_entries:

    new_entries.append((
        name,
        aliases,
        "NEEDS_VERIFICATION",
        origin,
        "Insufficient ingredient-specific evidence for a final reference classification.",
        general_source
    ))

new_records_count = 0

for name, aliases, classification, origin, reason, url in new_entries:

    terms = [name] + aliases

    conflicts = [
        term for term in terms
        if normalize(term) in before
    ]

    if conflicts:

        print("Skipped existing terms:", conflicts)
        continue

    ingredient_id = "ING-" + hashlib.sha256(
        normalize(name).encode("utf-8")
    ).hexdigest()[:16]

    if ingredient_id in by_id:
        raise ValueError("Duplicate ingredient ID: " + ingredient_id)

    record = {
        "ingredient_id": ingredient_id,
        "ingredient_name": name,
        "aliases": sorted(set(aliases)),
        "e_numbers": [],
        "classification": classification,
        "origin": origin,
        "reason": reason,
        "evidence": [
            {
                "title": "Reference classification guidance",
                "source": "IFANCA",
                "url": url,
                "description": (
                    reason if classification == "MUSHBOOH"
                    else "General guidance only. No ingredient-specific ruling established."
                )
            }
        ],
        "requires_verification": True,
        "is_verified": False,
        "updated_at": datetime.now(timezone.utc).isoformat()
    }

    records.append(record)

    by_id[ingredient_id] = record

    for term in terms:
        before[normalize(term)].add(ingredient_id)

    new_records_count += 1

    print(
        "New record:",
        name,
        "|",
        classification
    )

print("New ingredient records:", new_records_count)


records.sort(
    key=lambda record: record["ingredient_id"]
)

after = build_term_index(records)

canonical_records = [
    {
        key: value
        for key, value in record.items()
        if key != "updated_at"
    }
    for record in records
]

canonical = json.dumps(
    canonical_records,
    sort_keys=True,
    ensure_ascii=False,
    separators=(",", ":")
)

version = hashlib.sha256(
    canonical.encode("utf-8")
).hexdigest()

output = Path(
    "data/processed/knowledge-base-v2.json"
)

output.write_text(
    json.dumps(
        records,
        indent=2,
        ensure_ascii=False
    ),
    encoding="utf-8"
)

print("\n=== ENRICHMENT SUMMARY ===")
print("Records:", len(records))
print("Original terms:", 1179)
print("Added aliases:", added)
print("New unique terms:", len(after))
print("Knowledge base version:", version)
print("Output:", output)
print("Original Elasticsearch index unchanged.")
