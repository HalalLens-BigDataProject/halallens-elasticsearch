import json
import csv
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

OUTPUT = Path("output")
ANALYSIS = OUTPUT / "analysis"

NOW = datetime.now(timezone.utc).isoformat()

PLANT_SOURCE = (
    "https://www.halalcertification.org/news-events/"
    "blog/halal-suitability-vs-halal-certification"
)

GENERAL_SOURCE = "https://ifancahalal.pk/our-food/"

SENSITIVE_SOURCE = (
    "https://ifanca.org/resources/"
    "halal-shoppers-guide-to-ingredients/"
)

ENZYME_SOURCE = (
    "https://ifanca.org/resources/the-enzyme-enigma/"
)

with (OUTPUT / "knowledge-base-v4-expanded.json").open(
    encoding="utf-8"
) as file:
    records = json.load(file)


def normalize(term):
    term = term.strip().lower()

    if term.startswith("en:"):
        term = term[3:]

    return " ".join(term.split())


def record_terms(record):
    return {
        normalize(term)
        for term in (
            [record["ingredient_name"]]
            + record.get("aliases", [])
            + record.get("e_numbers", [])
        )
    }


plant_ingredients = {
    "vegetable",
    "root vegetable",
    "onion family vegetable",
    "fruit vegetable",
    "leaf vegetable",
    "taproot vegetable",
    "pod and seed vegetable",
    "stalk vegetable",
    "plant",
    "cereal",
    "oat",
    "oat flakes",
    "legume",
    "pulse",
    "seed",
    "nut",
    "tree nut",
    "fruit",
    "berries",
    "citrus fruit",
    "malaceous fruit",
    "prunus species fruit",
    "tuber",
    "herb",
    "spice",
    "soya",
    "rapeseed",
    "cottonseed",
    "sunflower",
    "palm",
    "chili pepper",
    "paprika",
    "bell pepper",
    "red bell pepper",
    "pepper",
    "jalapeno pepper",
    "parsley",
    "celery",
    "mustard seed",
    "brassica",
    "pineapple",
    "cranberry",
    "cherry",
    "cashew nuts",
    "basil",
    "raisin",
    "ginger",
    "durum wheat",
    "coriander",
    "dehydrated onion",
    "dried garlic"
}

simple_ingredients = {
    "sea salt",
    "filtered water",
    "carbonated water",
    "cane sugar",
    "brown sugar"
}

sensitive_ingredients = {
    "flavouring",
    "oil and fat",
    "fat",
    "oil",
    "animal",
    "animal protein",
    "meat",
    "broth",
    "emulsifier",
    "colour",
    "protein",
    "e322i - lecithin",
    "cheese",
    "cheddar",
    "parmigiano reggiano",
    "milk proteins",
    "caseinate",
    "sodium caseinate"
}

cheese_ingredients = {
    "cheese",
    "cheddar",
    "parmigiano reggiano"
}

changes = []

for record in records:

    if record["classification"] != "NEEDS_VERIFICATION":
        continue

    name = normalize(record["ingredient_name"])

    if name in plant_ingredients:

        status = "HALAL"
        origin = "plant"

        reason = (
            "Naturally permissible plant ingredient "
            "under the project's ingredient-level policy. "
            "Processing aids and contamination are not "
            "verified by this classification."
        )

        source = PLANT_SOURCE

    elif name in simple_ingredients:

        status = "HALAL"

        origin = (
            "plant"
            if "sugar" in name
            else "mineral"
        )

        reason = (
            "Simple ingredient considered permissible "
            "in its plain form. Manufacturing conditions "
            "and additional components remain unverified."
        )

        source = GENERAL_SOURCE

    elif name in sensitive_ingredients:

        status = "MUSHBOOH"
        origin = "unknown"

        reason = (
            "Ingredient suitability depends on its "
            "origin, processing aids or manufacturing "
            "conditions. Supplier verification is required."
        )

        source = (
            ENZYME_SOURCE
            if name in cheese_ingredients
            else SENSITIVE_SOURCE
        )

    else:
        continue

    changes.append({
        "ingredient_id": record["ingredient_id"],
        "ingredient_name": record["ingredient_name"],
        "previous_classification": record["classification"],
        "new_classification": status,
        "source": source
    })

    record["classification"] = status
    record["origin"] = origin
    record["reason"] = reason

    record["is_verified"] = False

    record["requires_verification"] = (
        status != "HALAL"
    )

    record["updated_at"] = NOW

    record.setdefault("evidence", []).append({
        "title": "Ingredient suitability guidance",
        "source": (
            "Islamic Services of America"
            if source == PLANT_SOURCE
            else "IFANCA"
        ),
        "url": source,
        "description": reason
    })


lookup = {}

for record in records:

    for term in record_terms(record):

        if term in lookup:
            assert (
                lookup[term]["ingredient_id"]
                == record["ingredient_id"]
            )

        lookup[term] = record


alias_added = False

if "cow's milk" in lookup:

    record = lookup["cow's milk"]

    aliases = {
        "cow-s-milk",
        "cow s milk"
    }

    if all(
        alias not in lookup
        or lookup[alias]["ingredient_id"]
        == record["ingredient_id"]
        for alias in aliases
    ):

        record["aliases"] = sorted(
            set(record.get("aliases", []))
            | aliases
        )

        record["updated_at"] = NOW

        alias_added = True


lookup = {}

for record in records:

    for term in record_terms(record):

        if term in lookup:
            assert (
                lookup[term]["ingredient_id"]
                == record["ingredient_id"]
            )

        lookup[term] = record


def evaluate(category):

    distribution = Counter()

    total = 0
    unknown = 0
    ambiguous = 0

    with (ANALYSIS / (category + "-frequency.csv")).open(
        encoding="utf-8"
    ) as file:

        for row in csv.DictReader(file):

            term = normalize(row["term"])
            frequency = int(row["product_frequency"])

            total += frequency

            candidates = {
                term,
                term.replace("-", " ")
            }

            matches = {
                lookup[candidate]["ingredient_id"]:
                lookup[candidate]
                for candidate in candidates
                if candidate in lookup
            }

            if not matches:
                unknown += frequency
                continue

            if len(matches) > 1:
                ambiguous += frequency
                continue

            record = next(iter(matches.values()))

            distribution[
                record["classification"]
            ] += frequency

    recognized = total - unknown - ambiguous

    return {
        "total_occurrences": total,
        "recognized_occurrences": recognized,
        "unknown_occurrences": unknown,
        "ambiguous_occurrences": ambiguous,
        "identity_coverage_percent": round(
            100 * recognized / total, 4
        ),
        "classification_occurrences": dict(distribution),
        "halal_haram_label_coverage_percent": round(
            100 * (
                distribution["HALAL"]
                + distribution["HARAM"]
            ) / total,
            4
        )
    }


summary = {
    "total_records": len(records),
    "unique_lookup_terms": len(lookup),
    "updated_records": len(changes),
    "classification_changes": dict(
        Counter(
            item["new_classification"]
            for item in changes
        )
    ),
    "cow_milk_alias_added": alias_added,
    "classification_distribution": dict(
        Counter(
            record["classification"]
            for record in records
        )
    ),
    "ingredients": evaluate("ingredient"),
    "additives": evaluate("additive")
}


with (OUTPUT / "knowledge-base-v4-reviewed.json").open(
    "w", encoding="utf-8"
) as file:

    json.dump(
        records,
        file,
        ensure_ascii=False,
        indent=2
    )


with (ANALYSIS / "v4-classification-changes.json").open(
    "w", encoding="utf-8"
) as file:

    json.dump(changes, file, indent=2)


with (ANALYSIS / "knowledge-base-v4-reviewed-summary.json").open(
    "w", encoding="utf-8"
) as file:

    json.dump(summary, file, indent=2)


print(json.dumps(summary, indent=2))

print("\nUpdated ingredient classifications:")

for change in changes:
    print(
        change["ingredient_name"],
        "|",
        change["previous_classification"],
        "->",
        change["new_classification"]
    )

print("\nKnowledge Base V4 review completed.")
