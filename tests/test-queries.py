import json
import os
import hashlib
import unittest

from pathlib import Path

from dotenv import load_dotenv
from elasticsearch import Elasticsearch


PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")

ELASTICSEARCH_URL = os.getenv(
    "ELASTICSEARCH_URL",
    "http://127.0.0.1:9200"
)

KNOWLEDGE_BASE_INDEX = os.getenv(
    "KNOWLEDGE_BASE_INDEX",
    "knowledge-base"
)

PRODUCTS_INDEX = os.getenv(
    "PRODUCTS_INDEX",
    "products"
)


def read_json(path):

    with open(path, "r", encoding="utf-8") as file:

        return json.load(file)


def render_template(value, parameters):

    if isinstance(value, dict):

        return {
            key: render_template(item, parameters)
            for key, item in value.items()
        }

    if isinstance(value, list):

        return [
            render_template(item, parameters)
            for item in value
        ]

    if isinstance(value, str):

        for key, replacement in parameters.items():

            placeholder = "{{" + key + "}}"

            value = value.replace(
                placeholder,
                str(replacement)
            )

    return value


class ElasticsearchIntegrationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        options = {
            "request_timeout": int(
                os.getenv("ELASTICSEARCH_TIMEOUT", "30")
            )
        }

        username = os.getenv("ELASTICSEARCH_USERNAME")
        password = os.getenv("ELASTICSEARCH_PASSWORD")
        ca_cert = os.getenv("ELASTICSEARCH_CA_CERT")

        if username and password:

            options["basic_auth"] = (
                username,
                password
            )

        if ca_cert:

            options["ca_certs"] = ca_cert

        cls.client = Elasticsearch(
            ELASTICSEARCH_URL,
            **options
        )

        cls.search_queries = read_json(
            PROJECT_ROOT
            / "queries"
            / "search-queries.json"
        )

        cls.aggregation_queries = read_json(
            PROJECT_ROOT
            / "queries"
            / "aggregation-queries.json"
        )

        cls.ingredients = read_json(
            PROJECT_ROOT
            / "data"
            / "processed"
            / "knowledge-base.json"
        )

    @classmethod
    def tearDownClass(cls):

        cls.client.close()

    def resolve_index(self, index):

        indexes = {
            "knowledge-base": KNOWLEDGE_BASE_INDEX,
            "products": PRODUCTS_INDEX
        }

        return indexes.get(index, index)

    def execute_query(
        self,
        template,
        parameters=None
    ):

        parameters = parameters or {}

        body = render_template(
            template["body"],
            parameters
        )

        index = self.resolve_index(
            template["index"]
        )

        return self.client.search(
            index=index,
            body=body
        )

    def exact_lookup(self, ingredient):

        response = self.execute_query(
            self.search_queries[
                "exact_ingredient_lookup"
            ],
            {
                "ingredient": ingredient
            }
        )

        return [
            hit["_source"]
            for hit in response["hits"]["hits"]
        ]

    def assert_ingredient(
        self,
        term,
        expected_id,
        expected_classification
    ):

        results = self.exact_lookup(term)

        self.assertEqual(len(results), 1)

        self.assertEqual(
            results[0]["ingredient_id"],
            expected_id
        )

        self.assertEqual(
            results[0]["classification"],
            expected_classification
        )

    def test_01_connection(self):

        self.assertTrue(self.client.ping())

    def test_02_knowledge_base_index(self):

        self.assertTrue(
            self.client.indices.exists(
                index=KNOWLEDGE_BASE_INDEX
            )
        )

    def test_03_products_index(self):

        self.assertTrue(
            self.client.indices.exists(
                index=PRODUCTS_INDEX
            )
        )

    def test_04_document_count(self):

        response = self.client.count(
            index=KNOWLEDGE_BASE_INDEX
        )

        self.assertEqual(
            response["count"],
            len(self.ingredients)
        )

    def test_05_normalizer(self):

        response = self.client.indices.analyze(
            index=KNOWLEDGE_BASE_INDEX,
            normalizer="ingredient_normalizer",
            text="  GELATIN  "
        )

        self.assertEqual(
            response["tokens"][0]["token"],
            "gelatin"
        )

    def test_06_canonical_name(self):

        self.assert_ingredient(
            "gelatin",
            "ING004",
            "MUSHBOOH"
        )

    def test_07_alias(self):

        self.assert_ingredient(
            "gelatine",
            "ING004",
            "MUSHBOOH"
        )

    def test_08_e_number(self):

        self.assert_ingredient(
            "E441",
            "ING004",
            "MUSHBOOH"
        )

    def test_09_normalized_lookup(self):

        self.assert_ingredient(
            "  GELATIN  ",
            "ING004",
            "MUSHBOOH"
        )

    def test_10_haram_ingredient(self):

        self.assert_ingredient(
            "pork fat",
            "ING002",
            "HARAM"
        )

    def test_11_halal_ingredient(self):

        self.assert_ingredient(
            "sucrose",
            "ING008",
            "HALAL"
        )

    def test_12_unknown_ingredient(self):

        results = self.exact_lookup(
            "unknown ingredient"
        )

        self.assertEqual(len(results), 0)

    def test_13_classification_aggregation(self):

        response = self.execute_query(
            self.aggregation_queries[
                "knowledge_base_distribution"
            ]
        )

        buckets = response["aggregations"][
            "classification_counts"
        ]["buckets"]

        actual = {
            bucket["key"]: bucket["doc_count"]
            for bucket in buckets
        }

        expected = {
            "HALAL": 3,
            "HARAM": 3,
            "MUSHBOOH": 4
        }

        self.assertEqual(actual, expected)

    def test_14_verification_aggregation(self):

        response = self.execute_query(
            self.aggregation_queries[
                "knowledge_base_verification"
            ]
        )

        buckets = response["aggregations"][
            "verification_status"
        ]["buckets"]

        verified = {
            bucket["key_as_string"]:
                bucket["doc_count"]
            for bucket in buckets
        }

        self.assertEqual(
            verified.get("false", 0),
            10
        )

        self.assertEqual(
            verified.get("true", 0),
            0
        )

        required_buckets = response["aggregations"][
            "requires_verification"
        ]["buckets"]

        required = {
            bucket["key_as_string"]:
                bucket["doc_count"]
            for bucket in required_buckets
        }

        self.assertEqual(
            required.get("true", 0),
            4
        )

    def test_15_all_aggregation_queries(self):

        for name, template in (
            self.aggregation_queries.items()
        ):

            with self.subTest(query=name):

                response = self.execute_query(
                    template
                )

                self.assertIn(
                    "aggregations",
                    response
                )

                self.assertFalse(
                    response["timed_out"]
                )

                self.assertEqual(
                    response["_shards"]["failed"],
                    0
                )

    def test_16_all_search_queries(self):

        parameters = {
            "ingredient": "gelatin",
            "query": "chocolate",
            "classification": "MUSHBOOH",
            "barcode": "TEST-001",
            "request_id": "TEST-REQUEST-001"
        }

        for name, template in (
            self.search_queries.items()
        ):

            with self.subTest(query=name):

                response = self.execute_query(
                    template,
                    parameters
                )

                self.assertIn(
                    "hits",
                    response
                )

                self.assertFalse(
                    response["timed_out"]
                )

                self.assertEqual(
                    response["_shards"]["failed"],
                    0
                )

    def test_17_exported_terms(self):

        bloom_terms = read_json(
            PROJECT_ROOT
            / "output"
            / "halal_ingredients.json"
        )

        reference = read_json(
            PROJECT_ROOT
            / "output"
            / "ingredient-reference.json"
        )

        self.assertEqual(
            len(bloom_terms),
            21
        )

        self.assertEqual(
            len(bloom_terms),
            len(set(bloom_terms))
        )

        self.assertEqual(
            len(reference["known_terms"]),
            27
        )

        self.assertEqual(
            bloom_terms,
            reference["flagged_terms"]
        )

        self.assertTrue(
            set(bloom_terms).issubset(
                reference["known_terms"]
            )
        )

        self.assertIn(
            "gelatin",
            bloom_terms
        )

        self.assertIn(
            "e441",
            bloom_terms
        )

        self.assertNotIn(
            "sugar",
            bloom_terms
        )

        self.assertIn(
            "sugar",
            reference["known_terms"]
        )

    def test_18_version_integrity(self):

        reference = read_json(
            PROJECT_ROOT
            / "output"
            / "ingredient-reference.json"
        )

        content = {
            "flagged_terms":
                reference["flagged_terms"],

            "known_terms":
                reference["known_terms"]
        }

        serialized = json.dumps(
            content,
            sort_keys=True,
            ensure_ascii=False
        )

        calculated_version = hashlib.sha256(
            serialized.encode("utf-8")
        ).hexdigest()

        self.assertEqual(
            calculated_version,
            reference["knowledge_base_version"]
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)