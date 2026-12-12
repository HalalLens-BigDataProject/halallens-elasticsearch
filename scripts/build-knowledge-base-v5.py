import json
import hashlib

from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

SOURCE = Path("data/processed/knowledge-base-v4.json")
TARGET = Path("data/processed/knowledge-base-v5.json")

records = json.loads(
    SOURCE.read_text(encoding="utf-8-sig")
)

assert len(records) == 3480

before = Counter(
    record["classification"]
    for record in records
)

by_name = {
    record["ingredient_name"].lower().strip(): record
    for record in records
}

changes = []

timestamp = datetime.now(
    timezone.utc
).isoformat()


def normalize(value):

    value = value.strip().lower()

    if value.startswith("en:"):
        value = value[3:]

    return " ".join(value.split())


def term_owners():

    owners = {}

    for record in records:

        terms = (
            [record["ingredient_name"]]
            + record.get("aliases", [])
            + record.get("e_numbers", [])
        )

        for term in terms:

            key = normalize(term)

            if key in owners:

                assert (
                    owners[key]["ingredient_id"]
                    == record["ingredient_id"]
                ), "Conflicting term: " + key

            owners[key] = record

    return owners


def update(
    name,
    classification,
    origin,
    reason,
    source,
    url
):

    record = by_name.get(name)

    if record is None:

        print("Not found:", name)
        return

    old_status = record["classification"]
    old_reason = record.get("reason")

    record["classification"] = classification
    record["origin"] = origin
    record["reason"] = reason
    record["requires_verification"] = (
        classification != "HALAL"
    )
    record["is_verified"] = False
    record["updated_at"] = timestamp

    record["evidence"] = [{
        "title": "V5 ingredient reference review",
        "source": source,
        "url": url,
        "description": (
            "Reference-based ingredient assessment. "
            "Product manufacturing and certification "
            "have not been independently verified."
        )
    }]

    changes.append({
        "ingredient_id": record["ingredient_id"],
        "ingredient": name,
        "old_status": old_status,
        "new_status": classification,
        "old_reason": old_reason,
        "new_reason": reason,
        "source": url
    })

    print(
        name,
        "|", old_status,
        "->", classification
    )


PLANT_SOURCE = "IFANCA"

PLANT_URL = (
    "https://ifancahalal.pk/our-food/"
)

PLANT_REASON = (
    "Identified plant-derived food ingredient, "
    "permissible in its pure form under the project "
    "reference policy. Added substances, processing "
    "conditions and contamination are not verified."
)

plant_names = [
    "fruit juice",
    "fruit juice concentrate",
    "passion fruit juice",
    "citrus fruit juice",
    "concentrated grapefruit juice",
    "pink grapefruit juice",
    "grapefruit juice",
    "fruit juice from concentrate",
    "pink grapefruit juice from concentrate",
    "tomato juice",
    "pasteurized orange juice",
    "pasteurized lemon juice",
    "pure pasteurized orange juice",
    "mustard",
    "pea",
    "olive",
    "green bean",
    "pecan nut",
    "spinach",
    "sunflower seed",
    "peach",
    "durum wheat flour",
    "durum wheat semolina",
    "barley malt flour",
    "peanut oil",
    "non gmo canola oil",
    "high oleic canola oil",
    "non gmo corn starch",
    "native corn starch",
    "pregelatinized wheat starch",
    "pregelatinized rice flour"
]

for name in plant_names:

    update(
        name,
        "HALAL",
        "plant",
        PLANT_REASON,
        PLANT_SOURCE,
        PLANT_URL
    )


dairy_names = [
    "pasteurised whole milk",
    "pasteurised goat milk",
    "pasteurized semi skimmed milk",
    "pasteurized skimmed milk",
    "pasteurized milk and cream"
]

for name in dairy_names:

    update(
        name,
        "HALAL",
        "animal",
        (
            "Milk or cream from permissible animals "
            "is considered permissible in pure form. "
            "Added ingredients and manufacturing "
            "conditions remain unverified."
        ),
        PLANT_SOURCE,
        PLANT_URL
    )


egg_names = [
    "free range pasteurised egg",
    "whole liquid pasteurised egg",
    "pasteurised egg yolk",
    "pasteurised free range egg yolk",
    "pasteurized fresh egg"
]

for name in egg_names:

    update(
        name,
        "HALAL",
        "animal",
        (
            "Ordinary food eggs from permissible birds "
            "are considered permissible in pure form. "
            "Manufacturing conditions remain unverified."
        ),
        PLANT_SOURCE,
        PLANT_URL
    )


lecithin_names = [
    "sunflower lecithin",
    "gmo free soy lecithin",
    "non gmo sunflower lecithin",
    "rapeseed lecithin",
    "soya and sunflower lecithin"
]

for name in lecithin_names:

    update(
        name,
        "HALAL",
        "plant",
        (
            "The ingredient explicitly identifies "
            "a plant source of lecithin. Manufacturing "
            "conditions and additional substances "
            "remain unverified."
        ),
        "IFANCA",
        (
            "https://ifanca.org/resources/"
            "frequently-asked-questions-spring-2002/"
        )
    )


update(
    "carnauba wax",
    "HALAL",
    "plant",
    (
        "Carnauba wax is obtained from Brazilian "
        "wax palm leaves and buds. It is not "
        "an insect-derived wax. The pure ingredient "
        "is permissible under the project policy."
    ),
    "US FDA - 21 CFR 184.1978",
    (
        "https://www.ecfr.gov/current/title-21/"
        "section-184.1978"
    )
)


update(
    "e428",
    "MUSHBOOH",
    "animal",
    (
        "Gelatin is produced from animal collagen. "
        "Its animal source and production process "
        "must be established. Plant-based gelling "
        "alternatives are not gelatin."
    ),
    "IFANCA - Halal Shoppers Guide",
    (
        "https://ifanca.org/resources/"
        "halal-shoppers-guide-to-ingredients/"
    )
)


update(
    "lecithins",
    "MUSHBOOH",
    "variable",
    (
        "Lecithin can originate from plant or "
        "animal sources. When the source is not "
        "identified, additional verification is "
        "required."
    ),
    "IFANCA",
    (
        "https://ifanca.org/resources/"
        "frequently-asked-questions-spring-2002/"
    )
)


def add_alias(name, alias):

    owners = term_owners()

    record = by_name.get(name)

    if record is None:

        print("Missing alias target:", name)
        return

    key = normalize(alias)

    existing = owners.get(key)

    if existing is not None:

        if existing["ingredient_id"] != record["ingredient_id"]:

            print(
                "Alias conflict skipped:",
                alias,
                "| Owner:",
                existing["ingredient_name"]
            )

        return

    record.setdefault("aliases", []).append(alias)

    record["aliases"] = sorted(
        set(record["aliases"])
    )

    record["updated_at"] = timestamp

    changes.append({
        "ingredient_id": record["ingredient_id"],
        "ingredient": name,
        "added_alias": alias
    })

    print("Alias added:", alias, "->", name)


for alias in [
    "pasteurised milk",
    "pasteurised-milk",
    "pasteurized milk",
    "pasteurized-milk",
    "pasteurised cow s milk",
    "pasteurised-cow-s-milk",
    "pasteurized cow s milk",
    "pasteurized-cow-s-milk"
]:

    add_alias("milk", alias)


add_alias("canola oil", "canola")

add_alias("mono and diglycerides", "monoglycerides")

owners = term_owners()

after = Counter(
    record["classification"]
    for record in records
)

assert len(records) == 3480

assert len({
    record["ingredient_id"]
    for record in records
}) == len(records)

assert after["HARAM"] == before["HARAM"]

records.sort(
    key=lambda record: record["ingredient_id"]
)

hash_records = [
    {
        key: value
        for key, value in record.items()
        if key != "updated_at"
    }
    for record in records
]

version = hashlib.sha256(
    json.dumps(
        hash_records,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":")
    ).encode("utf-8")
).hexdigest()


TARGET.write_text(
    json.dumps(
        records,
        indent=2,
        ensure_ascii=False
    ),
    encoding="utf-8"
)

output = Path("output/analysis")
output.mkdir(parents=True, exist_ok=True)

summary = {
    "version": "V5-candidate",
    "knowledge_base_version": version,
    "records": len(records),
    "unique_lookup_terms": len(owners),
    "previous_distribution": dict(before),
    "new_distribution": dict(after),
    "changes": len(changes)
}

(output / "v5-knowledge-base-summary.json").write_text(
    json.dumps(summary, indent=2),
    encoding="utf-8"
)

(output / "v5-knowledge-base-changes.json").write_text(
    json.dumps(changes, indent=2, ensure_ascii=False),
    encoding="utf-8"
)

print("\n===== BEFORE =====")
print(json.dumps(dict(before), indent=2))

print("\n===== AFTER =====")
print(json.dumps(dict(after), indent=2))

print("\n===== SUMMARY =====")
print(json.dumps(summary, indent=2))

print("\nV5 CANDIDATE CREATED SUCCESSFULLY.")
