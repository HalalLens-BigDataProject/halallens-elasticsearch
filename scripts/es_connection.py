import os
import requests

from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(
    PROJECT_ROOT / ".env",
    encoding="utf-8-sig"
)

BASE_URL = os.getenv(
    "ELASTICSEARCH_URL",
    "http://127.0.0.1:9201"
).rstrip("/")

TIMEOUT = int(
    os.getenv("ELASTICSEARCH_TIMEOUT", "120")
)

PRODUCTS_INDEX = os.getenv(
    "PRODUCTS_INDEX",
    "products-v5"
)

KNOWLEDGE_BASE_INDEX = os.getenv(
    "KNOWLEDGE_BASE_INDEX",
    "knowledge-base-v5"
)

BLOOM_EVALUATION_INDEX = os.getenv(
    "BLOOM_EVALUATION_INDEX",
    "bloom-evaluation"
)

FLAGGED_INGREDIENTS_INDEX = os.getenv(
    "FLAGGED_INGREDIENTS_INDEX",
    "flagged-ingredients-5m"
)
PIPELINE_METRICS_INDEX = os.getenv(
    "PIPELINE_METRICS_INDEX",
    "pipeline_metrics"
)

session = requests.Session()

username = os.getenv("ELASTICSEARCH_USERNAME", "")
password = os.getenv("ELASTICSEARCH_PASSWORD", "")
ca_cert = os.getenv("ELASTICSEARCH_CA_CERT", "")

if username or password:

    if not username or not password:
        raise ValueError(
            "Both Elasticsearch username and password are required."
        )

    if not BASE_URL.startswith("https://"):
        raise ValueError(
            "Use HTTPS for authenticated Elasticsearch connections."
        )

    session.auth = (username, password)

if ca_cert:

    certificate = Path(ca_cert).expanduser()

    if not certificate.is_absolute():
        certificate = PROJECT_ROOT / certificate

    if not certificate.is_file():
        raise FileNotFoundError(certificate)

    session.verify = str(certificate)


def request(method, endpoint, body=None,
            content_type="application/json"):

    arguments = {
        "timeout": TIMEOUT,
        "headers": {
            "Content-Type": content_type
        }
    }

    if isinstance(body, (dict, list)):
        arguments["json"] = body

    elif body is not None:

        arguments["data"] = (
            body.encode("utf-8")
            if isinstance(body, str)
            else body
        )

    response = session.request(
        method,
        BASE_URL + endpoint,
        **arguments
    )

    response.raise_for_status()

    result = response.json()

    if result.get("timed_out", False):
        raise RuntimeError("Elasticsearch request timed out.")

    if result.get("_shards", {}).get("failed", 0):
        raise RuntimeError("Elasticsearch shard failure.")

    return result


def index_exists(index):

    response = session.head(
        BASE_URL + "/" + index,
        timeout=TIMEOUT
    )

    if response.status_code == 404:
        return False

    response.raise_for_status()

    return True
