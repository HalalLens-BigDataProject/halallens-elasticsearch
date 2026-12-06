import json
import unittest
import runpy
import hashlib
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parent.parent

BUILDER = ROOT / "scripts" / "build-knowledge-base.py"

DATA = ROOT / "output" / "knowledge-base-candidate.json"

SUMMARY = ROOT / "output" / "knowledge-base-summary.json"


class KnowledgeBaseTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        builder = runpy.run_path(str(BUILDER))
        builder["main"]()

        cls.records = json.loads(
            DATA.read_text(encoding="utf-8")
        )

        cls.summary = json.loads(
            SUMMARY.read_text(encoding="utf-8")
        )

        cls.lookup = {}

        for record in cls.records:

            terms = (
                [record["ingredient_name"]]
                + record["aliases"]
                + record["e_numbers"]
            )

            for term in terms:
                cls.lookup[term.strip().lower()] = record

    def test_knowledge_base_not_empty(self):
        self.assertGreater(len(self.records), 0)

    def test_unique_ingredient_ids(self):

        ids = [
            record["ingredient_id"]
            for record in self.records
        ]

        self.assertEqual(len(ids), len(set(ids)))

    def test_unique_lookup_terms(self):

        owners = {}

        for record in self.records:

            terms = (
                [record["ingredient_name"]]
                + record["aliases"]
                + record["e_numbers"]
            )

            for term in terms:

                term = term.strip().lower()

                self.assertTrue(term)

                if term in owners:
                    self.assertEqual(
                        owners[term],
                        record["ingredient_id"]
                    )

                owners[term] = record["ingredient_id"]

    def test_valid_classifications(self):

        valid = {
            "HALAL",
            "HARAM",
            "MUSHBOOH",
            "NEEDS_VERIFICATION"
        }

        for record in self.records:
            self.assertIn(record["classification"], valid)

    def test_all_records_have_evidence(self):

        for record in self.records:

            self.assertTrue(record["evidence"])

            for evidence in record["evidence"]:

                self.assertTrue(evidence["source"])
                self.assertTrue(evidence["description"])
                self.assertTrue(
                    evidence["url"].startswith("https://")
                )

    def test_boolean_fields(self):

        for record in self.records:

            self.assertIsInstance(
                record["is_verified"], bool
            )

            self.assertIsInstance(
                record["requires_verification"], bool
            )

    def test_e_number_lookup(self):

        self.assertEqual(
            self.lookup["e100"]["ingredient_id"],
            "ADD-E100"
        )

    def test_official_name_lookup(self):

        self.assertEqual(
            self.lookup["curcumin"]["ingredient_id"],
            "ADD-E100"
        )

    def test_official_alias_lookup(self):

        self.assertEqual(
            self.lookup["orange yellow s"]["ingredient_id"],
            "ADD-E110"
        )

    def test_carmine_alias(self):

        self.assertEqual(
            self.lookup["carmine"]["ingredient_id"],
            "ADD-E120"
        )

    def test_glycerol_override(self):

        self.assertEqual(
            self.lookup["e422"]["classification"],
            "MUSHBOOH"
        )

        self.assertTrue(
            self.lookup["e422"]["requires_verification"]
        )

    def test_gelatin_alias(self):

        self.assertEqual(
            self.lookup["gelatine"]["ingredient_id"],
            "ADD-E441"
        )

    def test_general_halal_ingredients(self):

        for term in ["water", "sugar", "salt", "rice"]:

            self.assertEqual(
                self.lookup[term]["classification"],
                "HALAL"
            )

    def test_general_haram_ingredients(self):

        for term in ["pork", "lard", "porcine gelatin"]:

            self.assertEqual(
                self.lookup[term]["classification"],
                "HARAM"
            )

    def test_source_dependent_ingredients(self):

        for term in [
            "rennet",
            "animal fat",
            "vanilla extract"
        ]:

            self.assertEqual(
                self.lookup[term]["classification"],
                "MUSHBOOH"
            )

            self.assertTrue(
                self.lookup[term]["requires_verification"]
            )

    def test_unclassified_records(self):

        unknown = [
            record
            for record in self.records
            if record["classification"]
            == "NEEDS_VERIFICATION"
        ]

        self.assertGreater(len(unknown), 0)

        for record in unknown:
            self.assertTrue(
                record["requires_verification"]
            )

    def test_unknown_ingredient(self):

        self.assertNotIn(
            "unknown-test-ingredient",
            self.lookup
        )

    def test_summary_counts(self):

        self.assertEqual(
            self.summary["total_records"],
            len(self.records)
        )

        self.assertEqual(
            self.summary["total_unique_terms"],
            len(self.lookup)
        )

    def test_classification_distribution(self):

        counts = Counter(
            record["classification"]
            for record in self.records
        )

        self.assertEqual(
            self.summary["classification_counts"],
            dict(counts)
        )

    def test_version_hash(self):

        version = hashlib.sha256(
            json.dumps(
                self.records,
                sort_keys=True,
                ensure_ascii=False
            ).encode("utf-8")
        ).hexdigest()

        self.assertEqual(
            version,
            self.summary["knowledge_base_version"]
        )

    def test_reproducible_build(self):

        original = DATA.read_bytes()

        builder = runpy.run_path(str(BUILDER))
        builder["main"]()

        self.assertEqual(
            original,
            DATA.read_bytes()
        )


if __name__ == "__main__":
    unittest.main()
