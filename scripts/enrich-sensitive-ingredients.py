import json
import hashlib
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict, Counter

source = Path("data/processed/knowledge-base-v2.json")
target = Path("data/processed/knowledge-base-v3.json")

records = json.loads(source.read_text(encoding="utf-8"))

assert len(records) == 795

guide = "https://ifanca.org/resources/halal-shoppers-guide-to-ingredients/"
general = "https://ifanca.org/faqs/what-is-halal/"
alcohol = "https://ifanca.org/resources/alcohol-a-great-sin-and-some-benefit/"
vinegar = "https://ifanca.org/resources/is-vinegar-halal/"
enzyme = "https://ifanca.org/resources/the-enzyme-enigma/"

def normalize(term):
    return " ".join(term.lower().strip().split())

terms = defaultdict(set)

ids = {record["ingredient_id"] for record in records}

for record in records:
    for term in (
        [record["ingredient_name"]]
        + record["aliases"]
        + record["e_numbers"]
    ):
        terms[normalize(term)].add(record["ingredient_id"])

assert all(len(owners) == 1 for owners in terms.values())

groups = [
    (
        "HARAM",
        "animal",
        "Explicit pork-derived ingredient prohibited under the reference policy.",
        general,
        [
            "pork meat", "pork breast", "pork snouts",
            "pork tongue", "pork liver", "pork sausage",
            "pork stock", "pork bone", "pork by product",
            "rehydrated pork blood", "british pork",
            "british outdoor bred pork"
        ]
    ),
    (
        "HARAM",
        "variable",
        "Explicit alcoholic beverage prohibited under the reference policy.",
        alcohol,
        [
            "wine", "white wine", "red wine",
            "chablis wine", "jamaican rum",
            "williams pear brandy", "rum 60 vol",
            "teacher s blended scotch whisky"
        ]
    ),
    (
        "MUSHBOOH",
        "animal",
        "Animal source and halal slaughter require verification.",
        guide,
        [
            "poultry", "chicken meat", "chicken breast",
            "chicken broth", "poultry broth",
            "chicken fat", "poultry fat", "chicken bone",
            "beef gelatin", "beef broth", "beef fat",
            "minced beef", "beef meat", "chicken dices",
            "beef braising steak", "white chicken",
            "mostly dark chicken meat", "aberdeen angus beef"
        ]
    ),
    (
        "MUSHBOOH",
        "variable",
        "Enzyme source and processing require verification.",
        enzyme,
        [
            "enzyme", "coagulating enzyme",
            "microbial rennet", "vegetarian rennet",
            "microbial coagulating enzyme"
        ]
    ),
    (
        "NEEDS_VERIFICATION",
        "variable",
        "Vinegar must be distinguished from alcoholic beverages. Production details require review.",
        vinegar,
        [
            "wine vinegar", "white wine vinegar",
            "red wine vinegar"
        ]
    ),
    (
        "NEEDS_VERIFICATION",
        "variable",
        "The ingredient name alone does not establish its composition or source.",
        guide,
        [
            "alcohol", "bacon", "smoked bacon",
            "rum flavouring", "root beer concentrate",
            "animal"
        ]
    )
]

added = 0

for classification, origin, reason, url, names in groups:

    for name in names:

        name = normalize(name)

        if name in terms:
            print("Skipped existing:", name)
            continue

        ingredient_id = "ING-" + hashlib.sha256(
            name.encode("utf-8")
        ).hexdigest()[:16]

        assert ingredient_id not in ids

        record = {
            "ingredient_id": ingredient_id,
            "ingredient_name": name,
            "aliases": [],
            "e_numbers": [],
            "classification": classification,
            "origin": origin,
            "reason": reason,
            "evidence": [
                {
                    "title": "Halal ingredient reference guidance",
                    "source": "IFANCA",
                    "url": url,
                    "description": reason
                }
            ],
            "requires_verification": classification != "HARAM",
            "is_verified": False,
            "updated_at": datetime.now(timezone.utc).isoformat()
        }

        records.append(record)
        ids.add(ingredient_id)
        terms[name].add(ingredient_id)

        added += 1

        print("Added:", name, "|", classification)

records.sort(key=lambda record: record["ingredient_id"])

assert len(ids) == len(records)
assert all(len(owners) == 1 for owners in terms.values())

canonical = [
    {
        key: value
        for key, value in record.items()
        if key != "updated_at"
    }
    for record in records
]

version = hashlib.sha256(
    json.dumps(
        canonical,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":")
    ).encode("utf-8")
).hexdigest()

target.write_text(
    json.dumps(records, indent=2, ensure_ascii=False),
    encoding="utf-8"
)

print("\n=== KNOWLEDGE BASE V3 ===")
print("Original records:", 795)
print("Added records:", added)
print("Total records:", len(records))
print("Unique terms:", len(terms))
print("Conflicting terms:", 0)
print("Duplicate IDs:", 0)

for status, count in sorted(
    Counter(r["classification"] for r in records).items()
):
    print(status, ":", count)

print("Knowledge base version:", version)
print("Output:", target)
print("Running Elasticsearch indices unchanged.")
