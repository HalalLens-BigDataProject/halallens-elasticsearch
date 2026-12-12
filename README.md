# HalalLens — Elasticsearch

Elasticsearch storage, knowledge base management, and information retrieval component of HalalLens, an academic Big Data Engineering and Information Retrieval project for ingredient-based halal food analysis.

## Overview

This repository provides versioned ingredient knowledge bases, strict Elasticsearch mappings, exact ingredient lookup, product search, aggregation templates, data validation, product export/import utilities, and storage for classification and Bloom filter evaluation metrics. The active release is V5; earlier snapshots and experiments are retained for comparison.

## Architecture

```text
Open Food Facts / scan requests
        |
Kafka ingestion and Spark cleaning (team components)
        |
products-clean-v5
        |
Spark classification: normalization + Bloom filter + exact lookup
        |---- Elasticsearch: knowledge-base-v5 (read)
        |---- Elasticsearch: products-v5 (write)
        |---- Elasticsearch: pipeline_metrics (write)
        |
products-classified-v5
        |
Downstream windowed analytics (team component)
        |
flagged-ingredients-5m
```

Batch analytics, Kibana dashboards, and the web application consume the appropriate outputs through separate team components.

## Technology Stack

| Technology | Role |
|---|---|
| Elasticsearch 9.6.0 | Active V5 local deployment |
| Python 3, requests, python-dotenv | Provisioning, loading, validation and export |
| Kafka 3.9.1 | Streaming communication |
| Spark 3.4.4 / Scala | Cleaning and classification integration |
| Docker | Local infrastructure |
| Kibana | Downstream visualization |

Earlier experiments used Elasticsearch 8.13.4. Their results are historical, not new V5 compatibility tests.

## Knowledge Base Evolution

| Metric | V1 | V2 | V3 | V4 | V5 |
|---|---:|---:|---:|---:|---:|
| Ingredient records | 773 | 795 | 847 | 3,480 | 3,595 |
| Unique lookup terms | 1,179 | 1,210 | 1,262 | 6,042 | 6,185 |
| HALAL | 599 | 599 | 599 | 708 | 390 |
| HARAM | 4 | 4 | 24 | 24 | 54 |
| MUSHBOOH | 137 | 141 | 164 | 199 | 256 |
| NEEDS_VERIFICATION | 33 | 51 | 60 | 2,549 | 2,895 |

V1 established the initial ingredient and additive reference. V2 expanded common terms; V3 added sensitive ingredients and origin-related verification; V4 expanded identity coverage using product and taxonomy references; V5 extends coverage and applies more conservative evidence and classification decisions.

The active snapshot is `data/processed/knowledge-base-v5.json`.

V5 knowledge base version (SHA-256, excluding `updated_at`):

```text
924b161d88fbb7fa311a653a9463b259543144e31425e4598adb4fb8e2e8dec1
```

Each record contains a stable ingredient ID, canonical name, aliases, E-numbers, classification, origin, reason, evidence, verification flags and update timestamp. Canonical names, aliases and E-numbers use a lowercase/trim keyword normalizer. Evidence is stored as nested objects.

## Data Sources and Attribution

The knowledge base uses E-number reference classifications, UK Food Standards Agency additive identity references, IFANCA ingredient guidance, and terms identified from Open Food Facts product data. These references do not establish independent certification of individual products.

See `data/sources/SOURCES.md` and `DATA_LICENSE.md` for source attribution and licensing information. Open Food Facts database data is subject to the Open Database License, with individual contents subject to the Database Contents License.

## Active Integration Contract

| Destination | Purpose |
|---|---|
| `knowledge-base-v5` | Exact ingredient lookup |
| `products-v5` | Classified product documents |
| `bloom-evaluation` | Bloom filter evaluation results |
| `pipeline_metrics` | Classification micro-batch and dataset metrics |
| `flagged-ingredients-5m` | Downstream five-minute ingredient statistics |
| `products-clean-v5` | Kafka classification input |
| `products-classified-v5` | Kafka classification output |

Historical indexes and topics are not automatically migrated or removed. The five-minute index is provisioned here, but its population and downstream validation belong to the windowed analytics component.

### Product document fields

| Field | Purpose |
|---|---|
| `barcode` | Product identifier represented as a string; preserve leading zeros |
| `product_name`, `brand` | Product search |
| `halal_status` | HALAL, HARAM, MUSHBOOH, NEEDS_VERIFICATION |
| `ingredients_halal`, `ingredients_haram` | Known ingredient categories |
| `ingredients_suspect`, `ingredients_needs_verification` | Ingredients requiring caution or verification |
| `unknown_ingredients` | Unresolved ingredient terms |
| `flagged_ingredients` | Nested ingredient details and evidence |
| `requires_verification` | Additional verification indicator |
| `event_time` | Original event time |
| `classification_version`, `knowledge_base_version` | Version consistency |

These are Elasticsearch fields, not a substitute for the Kafka event schema. Refer to `KafkaEventCodec.scala` in the companion repository for the serialized event contract.

### Windowed and pipeline metrics

The windowed index uses `ingredient`, `kind`, `count`, `window_start`, and `window_end`. The metrics index includes `metric_type`, `pipeline_stage`, version identifiers, product counts, lookup counts, false positives, reduction percentages and processing durations. Dataset-level snapshots and micro-batches must be filtered separately to avoid double counting.

## Repository Structure

```text
config/                      Elasticsearch configuration
data/processed/              Versioned knowledge bases
data/sources/                Reference data and attribution
mappings/                    Five active index mapping definitions
queries/                     Search and aggregation templates
scripts/                     Provisioning, loading, enrichment and validation
results/evaluation/          Recorded experiment and validation results
results/figures/             Historical experiment figures
tests/                       Automated tests
output/                      Local generated outputs
.env.example                 Environment template
requirements.txt             Python dependencies
```

## Setup and Deployment

Start Elasticsearch before provisioning the indexes. The local V5 endpoint is `http://127.0.0.1:9201`.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` only if a local configuration does not already exist. Ensure `requests` and `python-dotenv` are installed. Configure the endpoint and credentials for the actual deployment.

```dotenv
ELASTICSEARCH_URL=http://127.0.0.1:9201
KNOWLEDGE_BASE_INDEX=knowledge-base-v5
PRODUCTS_INDEX=products-v5
BLOOM_EVALUATION_INDEX=bloom-evaluation
FLAGGED_INGREDIENTS_INDEX=flagged-ingredients-5m
PIPELINE_METRICS_INDEX=pipeline_metrics
ELASTICSEARCH_TIMEOUT=120
```

### Fresh deployment

```powershell
curl.exe "http://127.0.0.1:9201/_cluster/health?pretty"
python scripts/load-knowledge-base.py --dry-run
python scripts/create-indexes.py --dry-run
python scripts/create-indexes.py
python scripts/load-knowledge-base.py
curl.exe "http://127.0.0.1:9201/knowledge-base-v5/_count?pretty"
```

Expected knowledge base count: **3,595**. A fresh products index is initially empty. It is populated by classification or a validated product import, not by the knowledge base loader.

The Windows and Bash wrappers delegate provisioning to `create-indexes.py`:

```powershell
.\scripts\create-indexes.ps1 -DryRun
```

```bash
bash scripts/create-indexes.sh --dry-run
```

Provisioning preserves existing indexes and reports mapping differences without updating them. The loader validates identifiers, lookup terms, classification values and version, refuses to overwrite different existing data, and verifies indexed content against the source. A failed partial bulk load may require a new empty target after investigation; do not delete a shared index to recover automatically.

## Information Retrieval

The repository includes search and aggregation query templates. Use the active V5 index names instead of historical destinations when adapting older templates. Replace placeholders with actual values.

Exact ingredient lookup (Kibana Dev Tools):

```http
GET knowledge-base-v5/_search
{
  "query": {
    "bool": {
      "should": [
        {"term": {"ingredient_name": "gelatin"}},
        {"term": {"aliases": "gelatin"}},
        {"term": {"e_numbers": "gelatin"}}
      ],
      "minimum_should_match": 1
    }
  }
}
```

Product barcode lookup:

```http
GET products-v5/_search
{
  "query": {"term": {"barcode": "REPLACE_WITH_BARCODE"}}
}
```

Classification distribution:

```http
GET products-v5/_search
{
  "size": 0,
  "aggs": {
    "classification_distribution": {
      "terms": {"field": "halal_status", "size": 4}
    }
  }
}
```

Use `_count` to count root product or ingredient documents. `_cat/indices` also includes nested Lucene documents and is not the root record count.

## Final V5 Evaluation — 100,000 Products

The V5 replay and independent exact audit evaluated 100,000 real Open Food Facts products. The active product index contains 100,000 root documents.

| Product status | V4 | V5 | V5 percentage |
|---|---:|---:|---:|
| HALAL | 4,787 | 7,003 | 7.003% |
| HARAM | 4,224 | 4,222 | 4.222% |
| MUSHBOOH | 59,305 | 63,426 | 63.426% |
| NEEDS_VERIFICATION | 31,684 | 25,349 | 25.349% |

| Matching metric | V4 | V5 |
|---|---:|---:|
| Ingredient occurrences | 1,920,031 | 2,036,857 |
| Matched occurrences | 1,752,203 | 1,897,481 |
| Unknown occurrences | 167,828 | 139,376 |
| Matching coverage | 91.2591% | 93.1573% |

The occurrence totals differ between versions; coverage is not a fixed-term paired accuracy comparison.

| Bloom-assisted lookup metric | V5 |
|---|---:|
| Candidate queries | 2,874,726 |
| Exact lookups | 2,346,793 |
| Avoided lookups | 527,933 |
| Lookup reduction | 18.3646% |
| False positives | 384 |
| False negatives | 0 |
| Observed FPR | 0.072684% |
| Estimated Bloom memory | 11,200 bytes |
| Estimated HashSet memory | 593,824 bytes |
| Estimated memory reduction | 98.11% |
| Exact audit classification mismatches | 0 |
| Exact audit validation errors | 0 |

Lookup reduction is measured against a theoretical all-candidate exact-lookup baseline. Memory figures are estimates of membership structures, not complete runtime memory. Zero mismatches and false negatives are observed results for this workload, not proof of religious accuracy or universal error-free behavior.

## Historical Experiments

Earlier 1,100-product evaluation: V3 matching coverage improved from 52.45% to 54.82%, resolving 457 additional occurrences. Reducing the target Bloom FPR from 1% to 0.1% reduced observed false positives from 418 to 2 and increased lookup reduction from 60.38% to 61.88% on the same workload.

V4 full-dataset lookup reduction was 20.4394%, with 211 false positives and an observed FPR of 0.037638%. V4 memory estimates were 10,944 bytes (Bloom) and 532,048 bytes (HashSet). These are historical workload measurements.

### Shard configuration experiment (historical V4)

The same 100,000 products were reindexed into experimental indexes with one, two and four primary shards. Each query was measured 30 times after five warm-ups.

| Mean query latency (ms) | 1 shard | 2 shards | 4 shards |
|---|---:|---:|---:|
| Barcode lookup | 5.5603 | 6.1713 | 6.3987 |
| Full-text search | 7.8886 | 7.9647 | 8.3852 |
| Classification filter | 6.9453 | 6.7870 | 8.4999 |
| Nested search | 8.9809 | 9.4209 | 8.4976 |
| Classification aggregation | 8.3341 | 7.7863 | 7.6477 |
| Processing metrics aggregation | 10.8484 | 9.6581 | 8.6342 |
| Storage (MiB) | 253.563 | 256.2452 | 259.6505 |
| Reindex time (s) | 35.48 | 21.49 | 13.80 |

One primary shard and zero replicas were selected for local single-node development. This does not demonstrate multi-node scalability or high availability. Reindex times may be affected by caching and execution order. See `results/evaluation/shard-benchmark.json` and `results/evaluation/shard-benchmark.csv`.

## Validation and Reproduction

Historical Elasticsearch 8.13.4 validation passed 46 tests (21 knowledge base, 15 integration, 10 query template) and executed 31 query templates. These counts are not a new V5 test run.

V5 validation includes knowledge base dry-run validation, full-dataset evaluation, Kafka–Elasticsearch consistency, live search validation, release integrity and the companion independent exact audit.

Selected scripts and results:

| Script | Recorded output under `results/evaluation/` |
|---|---|
| `evaluate-full-dataset-v5.py` | `v5-full-dataset-evaluation.json` |
| `validate-kafka-elasticsearch-v5.py` | `v5-kafka-elasticsearch-validation.json` |
| `validate-live-search-v5.py` | `v5-live-search-validation.json` |
| `validate-release-integrity-v5.py` | `v5-release-integrity.json` |
| `compare-v4-v5.py` | V4/V5 comparison artifacts |
| Companion `FullDatasetV5Audit.scala` | `v5-full-dataset-exact-audit.json` in the Scala repository |

Per-product statuses and ingredient category CSVs are included. Historical reconstruction scripts may require external datasets, snapshots and intermediate files. The released V5 knowledge base can be loaded directly without rebuilding the historical versions.

For product transfer to a teammate's separate Elasticsearch instance, use `scripts/export-products.py` and `scripts/import-products.py`. Consult each script's `--help` for paths and options. Transfer the export and accompanying manifest together; validate the import before writing to an empty compatible target. Local Elasticsearch data is not transferred by a Git clone.

## Resource Management and Security

Local development uses persistent Docker volumes and Spark checkpoints. Sequential Kafka-backed replay reduces concurrent JVM memory demands but is not equivalent to a concurrent throughput benchmark. Stable product document IDs support idempotent indexing; Kafka publication and Elasticsearch indexing are not one atomic transaction.

Keep credentials, `.env`, certificates and local working outputs out of Git. Unauthenticated access is for local development only. The Python connection helper supports authenticated HTTPS and CA certificates. Fresh-machine deployment and Bash provisioning have not been fully validated.

## Limitations and Future Work

HalalLens is an academic prototype for ingredient-based decision support, not a source of definitive religious rulings or official halal certification. Its classifications are not guaranteed to be religiously accurate or comprehensive. The knowledge base covers only a limited subset of existing ingredients, additives, derivatives, origins, manufacturing methods and real-world circumstances. Product labels often omit relevant information, and evidence or classifications may be incomplete, uncertain or incorrect.

Technical validation confirms consistency with the current reference data and implemented rules; it does not establish ground-truth halal accuracy. Higher matching coverage does not necessarily mean better religious classification. Unknown ingredients must not be treated as automatically permissible.

Future development should expand ingredient and multilingual coverage, improve normalization, review evidence with qualified Islamic scholars and food science specialists, incorporate reliable certification and manufacturing information, and establish independently reviewed ground-truth evaluation. Multi-node performance, fresh deployment, and downstream analytics also require separate validation.

## Project Responsibilities

This repository owns Elasticsearch storage, index design, knowledge base management, exact ingredient retrieval, search/aggregation support, data validation and integration support. Ingestion, cleaning, windowed streaming, batch analytics, dashboards and web development are separate team responsibilities.

Companion repository: https://github.com/HalalLens-BigDataProject/halallens-spark-bloom-filter
