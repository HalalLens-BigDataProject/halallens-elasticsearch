import json
import os
import re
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


def read_queries(filename):

    path = ROOT / "queries" / filename

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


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

        def replace(match):

            key = match.group(1)

            if key not in parameters:
                raise ValueError(
                    f"Missing query parameter: {key}"
                )

            return str(parameters[key])

        return re.sub(
            r"\{\{(\w+)\}\}",
            replace,
            value
        )

    return value


class QueryTemplateTests(unittest.TestCase):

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
                "Elasticsearch is not available."
            )

        cls.search_queries = read_queries(
            "search-queries.json"
        )

        cls.aggregation_queries = read_queries(
            "aggregation-queries.json"
        )

        cls.parameters = {
            "ingredient": "gelatin",
            "query": "chocolate",
            "classification": "HALAL",
            "barcode": "0000101209159",
            "request_id": "test-request"
        }

    @classmethod
    def tearDownClass(cls):
        cls.client.close()

    def execute_query(self, template, parameters):

        body = render_template(
            template["body"],
            parameters
        )

        result = self.client.search(
            index=template["index"],
            body=body
        )

        self.assertFalse(result["timed_out"])

        self.assertEqual(
            result["_shards"]["failed"],
            0
        )

        return result

    def test_search_query_count(self):

        self.assertEqual(
            len(self.search_queries),
            17
        )

    def test_aggregation_query_count(self):

        self.assertEqual(
            len(self.aggregation_queries),
            14
        )

    def test_all_search_queries(self):

        for name, template in self.search_queries.items():

            with self.subTest(query=name):

                result = self.execute_query(
                    template,
                    self.parameters
                )

                self.assertIn("hits", result)

                print(f"[PASS] Search: {name}")

    def test_all_aggregation_queries(self):

        for name, template in self.aggregation_queries.items():

            with self.subTest(query=name):

                result = self.execute_query(
                    template,
                    {}
                )

                self.assertIn(
                    "aggregations",
                    result
                )

                print(f"[PASS] Aggregation: {name}")

    def test_exact_ingredient_template(self):

        template = self.search_queries[
            "exact_ingredient_lookup"
        ]

        for term in [
            "gelatin",
            "gelatine",
            "e441",
            "GELATIN"
        ]:

            with self.subTest(term=term):

                result = self.execute_query(
                    template,
                    {"ingredient": term}
                )

                hits = result["hits"]["hits"]

                self.assertEqual(
                    result["hits"]["total"]["value"],
                    1
                )

                self.assertEqual(
                    hits[0]["_source"]["ingredient_id"],
                    "ADD-E441"
                )

    def test_unknown_ingredient_template(self):

        result = self.execute_query(
            self.search_queries[
                "exact_ingredient_lookup"
            ],
            {"ingredient": "unknown-test-ingredient"}
        )

        self.assertEqual(
            result["hits"]["total"]["value"],
            0
        )

    def test_ingredient_search_ranking(self):

        result = self.execute_query(
            self.search_queries["ingredient_search"],
            {"query": "curcumin"}
        )

        hits = result["hits"]["hits"]

        self.assertTrue(hits)

        self.assertEqual(
            hits[0]["_source"]["ingredient_id"],
            "ADD-E100"
        )

    def test_ingredient_alias_search(self):

        result = self.execute_query(
            self.search_queries["ingredient_search"],
            {"query": "carmine"}
        )

        hits = result["hits"]["hits"]

        self.assertTrue(hits)

        self.assertEqual(
            hits[0]["_source"]["ingredient_id"],
            "ADD-E120"
        )

    def test_knowledge_base_distribution(self):

        result = self.execute_query(
            self.aggregation_queries[
                "knowledge_base_distribution"
            ],
            {}
        )

        counts = {
            bucket["key"]: bucket["doc_count"]
            for bucket in result["aggregations"]
                                ["classification_counts"]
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

    def test_active_knowledge_base(self):

        count = self.client.count(
            index="knowledge-base-v1"
        )["count"]

        self.assertEqual(count, 773)

        for template in (
            list(self.search_queries.values())
            + list(self.aggregation_queries.values())
        ):

            self.assertNotEqual(
                template["index"],
                "knowledge-base"
            )


if __name__ == "__main__":
    unittest.main()
