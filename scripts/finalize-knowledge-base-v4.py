import json
import csv
import hashlib

from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

OUTPUT = Path("output")
ANALYSIS = OUTPUT / "analysis"

NOW = datetime.now(timezone.utc).isoformat()

AHF = "https://halalfoundation.org/halal-ingredients-matrix/"

ISA = (
    "https://www.halalcertification.org/news-events/"
    "blog/halal-suitability-vs-halal-certification"
)

IFANCA = (
    "https://ifanca.org/resources/"
    "frequently-asked-questions-spring-2002/"
)

IFANCA_GUIDE = (
    "https://ifanca.org/resources/"
    "halal-shoppers-guide-to-ingredients/"
)

FSA = (
    "https://data.food.gov.uk/regulated-products/"
    "food_authorisations/e-500"
)

records = json.loads(
    (OUTPUT / "knowledge-base-v4-reviewed.json")
    .read_text(encoding="utf-8")
)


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


plant_basic = {
    "flour",
    "cereal flour",
    "barley flour",
    "wholemeal flour",
    "whole wheat flour",
    "soya flour",
    "semolina",
    "starch",
    "corn starch",
    "potato starch",
    "wheat starch",
    "tapioca",
    "cocoa powder"
}

sugar_basic = {
    "added sugar",
    "disaccharide",
    "monosaccharide",
    "fructose",
    "glucose",
    "dextrose",
    "corn syrup",
    "corn syrup solids",
    "glucose fructose syrup",
    "high fructose corn syrup",
    "invert sugar",
    "molasses",
    "maltodextrin"
}

plant_oils = {
    "vegetable oil",
    "vegetable oil and fat",
    "palm oil and fat",
    "palm kernel oil",
    "palm kernel oil and fat",
    "canola oil",
    "virgin olive oil",
    "extra virgin olive oil",
    "cottonseed oil",
    "corn oil",
    "vegetable fat"
}

plain_dairy = {
    "skimmed milk",
    "semi skimmed milk",
    "whole milk",
    "cream",
    "butter",
    "milkfat"
}

fruit_products = {
    "lemon juice",
    "concentrated lemon juice",
    "apple juice",
    "grape juice",
    "tomato concentrate",
    "tomato puree"
}

mineral_basic = {
    "iron",
    "reduced iron",
    "ferrous sulfate"
}

sensitive = {
    "modified starch",
    "modified corn starch",
    "ferment",
    "microbial culture",
    "lactic ferments",
    "yeast extract",
    "autolyzed yeast extract",
    "hydrolysed vegetable protein",
    "vanillin",
    "condiment",
    "preservative",
    "e341i - monocalcium phosphate",
    "vitamin a",
    "vitamin d",
    "cholecalciferol",
    "retinyl palmitate",
    "vitamin b12"
}

changes = []

for record in records:

    if record["classification"] != "NEEDS_VERIFICATION":
        continue

    name = normalize(record["ingredient_name"])

    status = None
    origin = record["origin"]
    source = AHF
    source_name = "American Halal Foundation"

    if name in plant_basic or name in sugar_basic:

        status = "HALAL"

        if name in plant_basic:
            origin = "plant"
        else:
            origin = "variable"

        reason = (
            "Generally permissible ingredient identity "
            "in its plain form under the academic "
            "classification policy. Processing aids "
            "and supplier compliance remain unverified."
        )

    elif name in plant_oils:

        status = "HALAL"
        origin = "plant"

        reason = (
            "Explicitly plant-derived oil or fat, "
            "considered permissible in pure form. "
            "Refining, additives and production "
            "conditions require separate verification."
        )

    elif name in plain_dairy:

        status = "HALAL"
        origin = "animal"

        source = ISA
        source_name = "Islamic Services of America"

        reason = (
            "Plain dairy ingredient from a permissible "
            "animal source is generally permissible. "
            "Added ingredients and processing aids "
            "remain unverified."
        )

    elif name in fruit_products:

        status = "HALAL"
        origin = "plant"

        reason = (
            "Plain fruit or vegetable preparation "
            "is generally permissible when free "
            "from prohibited additives and fermentation."
        )

    elif name in mineral_basic:

        status = "HALAL"
        origin = "mineral"

        reason = (
            "Mineral ingredient considered permissible "
            "in its pure food-grade form. Carriers "
            "and manufacturing conditions are unverified."
        )

    elif name == "soy lecithin":

        status = "HALAL"
        origin = "plant"

        source = IFANCA
        source_name = "IFANCA"

        reason = (
            "Soy lecithin explicitly identifies "
            "a plant source. Product-level manufacturing "
            "conditions remain unverified."
        )

    elif name == "e500ii - sodium hydrogen carbonate":

        status = "HALAL"
        origin = "mineral"

        source = FSA
        source_name = "UK Food Standards Agency"

        reason = (
            "Sodium hydrogen carbonate is an inorganic "
            "chemical ingredient. Its plain chemical "
            "identity has no inherent animal origin. "
            "This is an academic suitability assessment, "
            "not a certification."
        )

    elif name in sensitive:

        status = "MUSHBOOH"

        source = IFANCA_GUIDE
        source_name = "IFANCA"

        reason = (
            "Ingredient identity alone does not establish "
            "the suitability of its source, carriers, "
            "processing aids or manufacturing process. "
            "Supplier verification is required."
        )

    if status is None:
        continue

    changes.append({
        "ingredient_id": record["ingredient_id"],
        "ingredient_name": name,
        "previous_classification": record["classification"],
        "new_classification": status,
        "source": source
    })

    record["classification"] = status
    record["origin"] = origin
    record["reason"] = reason
    record["is_verified"] = False
    record["requires_verification"] = status != "HALAL"
    record["updated_at"] = NOW

    record.setdefault("evidence", []).append({
        "title": "Ingredient suitability reference",
        "source": source_name,
        "url": source,
        "description": reason
    })

    if name == "e500ii - sodium hydrogen carbonate":

        record["evidence"].append({
            "title": "General ingredient risk guidance",
            "source": "American Halal Foundation",
            "url": AHF,
            "description": (
                "General suitability guidance. "
                "The chemical identity reference "
                "does not itself establish halal status."
            )
        })


lookup = {}

for record in records:

    for term in record_terms(record):

        if term in lookup:
            assert (
                lookup[term]["ingredient_id"]
                == record["ingredient_id"]
            ), "Conflicting term: " + term

        lookup[term] = record


def evaluate(category):

    total = 0
    unknown = 0
    ambiguous = 0

    distribution = Counter()

    path = ANALYSIS / (category + "-frequency.csv")

    with path.open(encoding="utf-8") as file:

        for row in csv.DictReader(file):

            term = normalize(row["term"])
            frequency = int(row["product_frequency"])

            total += frequency

            candidates = {
                term,
                term.replace("-", " ")
            }

            matches = {
                lookup[value]["ingredient_id"]:
                lookup[value]
                for value in candidates
                if value in lookup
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


ids = [record["ingredient_id"] for record in records]

assert len(ids) == len(set(ids))

records.sort(
    key=lambda record: record["ingredient_id"]
)

stable_records = [
    {
        key: value
        for key, value in record.items()
        if key != "updated_at"
    }
    for record in records
]

version = hashlib.sha256(
    json.dumps(
        stable_records,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":")
    ).encode("utf-8")
).hexdigest()


summary = {
    "knowledge_base": "V4",
    "candidate_version_sha256": version,
    "total_records": len(records),
    "unique_lookup_terms": len(lookup),
    "updated_records": len(changes),
    "classification_changes": dict(
        Counter(
            item["new_classification"]
            for item in changes
        )
    ),
    "classification_distribution": dict(
        Counter(
            record["classification"]
            for record in records
        )
    ),
    "ingredients": evaluate("ingredient"),
    "additives": evaluate("additive")
}


def save(path, data):
    path.write_text(
        json.dumps(
            data,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )


save(
    OUTPUT / "knowledge-base-v4-final-candidate.json",
    records
)

save(
    ANALYSIS / "knowledge-base-v4-final-summary.json",
    summary
)

save(
    ANALYSIS / "v4-final-classification-changes.json",
    changes
)

print(json.dumps(summary, indent=2))

print("\nUpdated classifications:")

for change in changes:
    print(
        change["ingredient_name"],
        "->",
        change["new_classification"]
    )

print("\nFinal V4 candidate generated successfully.")
