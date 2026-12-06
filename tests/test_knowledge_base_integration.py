import os
import unittest
from pathlib import Path

from dotenv import load_dotenv
from elasticsearch import Elasticsearch

ROOT = Path(__file__).resolve().parent.parent

load_dotenv(ROOT / ".env")

URL = os.getenv(
    "ELASTICSEARCH_URL",
    "http://127.0.0.1:9200"
)

INDEX = os.getenv(
    "KB_TEST_INDEX",
    "knowledge-base-v1"
)


class ElasticsearchKnowledgeBaseTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        options = {"request_timeout": 30}

        username = os.getenv("ELASTICSEARCH_USERNAME")
        password = os.getenv("ELASTICSEARCH_PASSWORD")
        ca_cert = os.getenv("ELASTICSEARCH_CA_CERT")

        if username and password:
            options["basic_auth"] = (username, password)

        if ca_cert:
            options["ca_certs"] = ca_cert

        cls.client = Elasticsearch(URL, **options)

        if not cls.client.ping():
            raise ConnectionError(
                "Elasticsearch is not available"
            )

        if not cls.client.indices.exists(index=INDEX):
            raise RuntimeError(
                f"Index does not exist: {INDEX}"
            )

    @classmethod
    def tearDownClass(cls):
        cls.client.close()

    def exact_lookup(self, term):

        term = term.strip().lower()

        result = self.client.search(
            index=INDEX,
            body={
                "size": 2,
                "track_total_hits": True,
                "query": {
                    "bool": {
                        "should": [
                            {"term": {
                                "ingredient_name": term
                            }},
                            {"term": {
                                "aliases": term
                            }},
                            {"term": {
                                "e_numbers": term
                            }}
                        ],
                        "minimum_should_match": 1
                    }
                }
            }
        )

        self.assertFalse(result["timed_out"])
        self.assertEqual(result["_shards"]["failed"], 0)

        hits = result["hits"]["hits"]

        self.assertLessEqual(
            result["hits"]["total"]["value"],
            1,
            f"Ambiguous lookup: {term}"
        )

        return hits[0]["_source"] if hits else None

    def test_document_count(self):

        result = self.client.count(index=INDEX)

        self.assertEqual(result["count"], 773)

    def test_exact_e_number(self):

        record = self.exact_lookup("e100")

        self.assertEqual(
            record["ingredient_id"],
            "ADD-E100"
        )

    def test_official_name(self):

        record = self.exact_lookup("curcumin")

        self.assertEqual(
            record["ingredient_id"],
            "ADD-E100"
        )

    def test_alias_lookup(self):

        record = self.exact_lookup("orange yellow s")

        self.assertEqual(
            record["ingredient_id"],
            "ADD-E110"
        )

    def test_carmine_alias(self):

        record = self.exact_lookup("carmine")

        self.assertEqual(
            record["ingredient_id"],
            "ADD-E120"
        )

    def test_case_insensitivity(self):

        record = self.exact_lookup("GELATIN")

        self.assertEqual(
            record["ingredient_id"],
            "ADD-E441"
        )

    def test_whitespace_normalization(self):

        record = self.exact_lookup("  gelatin  ")

        self.assertEqual(
            record["ingredient_id"],
            "ADD-E441"
        )

    def test_halal_classification(self):

        for term in ["water", "sugar", "salt"]:

            record = self.exact_lookup(term)

            self.assertEqual(
                record["classification"],
                "HALAL"
            )

    def test_haram_classification(self):

        record = self.exact_lookup("pork")

        self.assertEqual(
            record["classification"],
            "HARAM"
        )

    def test_mushbooh_classification(self):

        record = self.exact_lookup("glycerin")

        self.assertEqual(
            record["classification"],
            "MUSHBOOH"
        )

        self.assertTrue(
            record["requires_verification"]
        )

    def test_unknown_ingredient(self):

        record = self.exact_lookup(
            "unknown-test-ingredient"
        )

        self.assertIsNone(record)

    def test_full_text_search(self):

        result = self.client.search(
            index=INDEX,
            body={
                "query": {
                    "match": {
                        "ingredient_name.text": "gelatin"
                    }
                }
            }
        )

        ids = {
            hit["_source"]["ingredient_id"]
            for hit in result["hits"]["hits"]
        }

        self.assertIn("ADD-E441", ids)

    def test_classification_aggregation(self):

        result = self.client.search(
            index=INDEX,
            body={
                "size": 0,
                "aggs": {
                    "classifications": {
                        "terms": {
                            "field": "classification",
                            "size": 10
                        }
                    }
                }
            }
        )

        counts = {
            bucket["key"]: bucket["doc_count"]
            for bucket in result["aggregations"]
                                ["classifications"]
                                ["buckets"]
        }

        self.assertEqual(
            counts,
            {
                "HALAL": 599,
                "MUSHBOOH": 137,
                "HARAM": 4,
                "NEEDS_VERIFICATION": 33
            }
        )

    def test_evidence_retrieval(self):

        record = self.exact_lookup("e422")

        sources = {
            evidence["source"]
            for evidence in record["evidence"]
        }

        self.assertIn("HalalLens", sources)
        self.assertIn("IFANCA", sources)

    def test_verification_flag(self):

        record = self.exact_lookup("gelatin")

        self.assertTrue(
            record["requires_verification"]
        )

        self.assertFalse(
            record["is_verified"]
        )


if __name__ == "__main__":
    unittest.main()
