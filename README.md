# HalalLens — Elasticsearch

Elasticsearch storage, knowledge base management, and information retrieval component of HalalLens, an academic Big Data Engineering project for intelligent ingredient-based halal food analysis.

## Overview

This repository provides:

- Versioned ingredient knowledge bases.
- Elasticsearch index mappings and provisioning scripts.
- Exact ingredient lookup and product retrieval.
- Search and aggregation query templates.
- Knowledge base enrichment and validation.
- Storage for classified products and Bloom filter evaluation results.
- Data access for downstream analytics and Kibana dashboards.

## System Architecture

```text
Open Food Facts Dataset
          |
          v
Kafka Producer
          |
          v
Kafka: products-raw
          |
          v
Spark Structured Streaming: Cleaning
          |
          v
Kafka: products-clean
          |
          v
Spark Classification
    Bloom Filter + Exact Lookup
          |
          +---- Elasticsearch: knowledge-base-v4
          |
          +---- Elasticsearch: products-v4
          |
          v
Kafka: products-classified-v4
          |
          v
Spark Windowed Streaming
          |
          v
Elasticsearch: flagged-ingredients-5m
```

The repository also supports the `scan-requests` topic integration through the wider team architecture.

## Technology Stack

| Technology | Version / Purpose |
|---|---|
| Elasticsearch | 8.13.4 |
| Python Elasticsearch Client | 8.13.2 |
| Apache Kafka | 3.9.1 |
| Apache Spark | 3.4.4 |
| Scala | Streaming classification |
| Python | Knowledge base management and validation |
| Docker | Local deployment |
| Kibana | Downstream visualization |

## Knowledge Base Evolution

The knowledge base was developed through four versioned snapshots to improve ingredient coverage and support more conservative classification decisions.

| Metric | V1 | V2 | V3 |
|---|---:|---:|---:|
| Ingredient records | 773 | 795 | 847 |
| Unique lookup terms | 1,179 | 1,210 | 1,262 |
| HALAL | 599 | 599 | 599 |
| HARAM | 4 | 4 | 24 |
| MUSHBOOH | 137 | 141 | 164 |
| NEEDS_VERIFICATION | 33 | 51 | 60 |

### Knowledge Base V1

The initial snapshot combines additive classifications, standardized additive names, E-numbers, aliases, and general ingredient records.

### Knowledge Base V2

The second snapshot improves coverage by adding commonly encountered ingredients and alternative ingredient names identified during real product evaluation.

### Knowledge Base V3

The third snapshot introduces additional sensitive ingredient records, including animal-derived ingredients, alcoholic ingredients, and ingredients requiring origin verification.

V4 is the active knowledge base used by the final classification pipeline.

### Ingredient Record Structure

Each knowledge base record contains:

- Unique ingredient ID.
- Canonical ingredient name.
- Alternative names and aliases.
- E-numbers.
- Classification.
- Ingredient origin.
- Classification reasoning.
- Verification flags.
- Supporting evidence.
- Update timestamp.

The knowledge base uses version identifiers to maintain consistency between Elasticsearch records and the Bloom filter.

## Data Sources

The knowledge base uses:

- External E-number classification references.
- UK Food Standards Agency additive identity references.
- IFANCA ingredient guidance.
- Ingredient terms identified from Open Food Facts product data.

Source attribution and licensing information are maintained in `data/sources/SOURCES.md`.

Imported classifications and additional enrichment records are academic reference data and are not independently certified religious rulings.

## Elasticsearch Indexes

| Index | Purpose |
|---|---|
| knowledge-base-v1 | Initial ingredient knowledge base |
| knowledge-base-v2 | Extended ingredient knowledge base |
| knowledge-base-v3 | Historical knowledge base |
| knowledge-base-v4 | Final expanded knowledge base |
| products | Historical classified products |
| products-v4 | Final classified products |
| bloom-evaluation | Bloom filter benchmark and evaluation results |
| flagged-ingredients-5m | Windowed ingredient statistics |

All application indexes use strict dynamic mappings to maintain schema consistency.

### Product Storage

Classified product documents include product metadata, ingredient information, classification results, flagged and unknown ingredients, supporting evidence, processing latency, Bloom filter statistics, and knowledge base version information.

Stable document identifiers support idempotent Elasticsearch writes when streaming batches are retried.

Kafka publication and Elasticsearch indexing are separate operations and are not transactionally atomic.

## Repository Structure

```text
halallens-elasticsearch/
├── config/
│   └── elasticsearch.yml
├── data/
│   ├── processed/
│   │   └── knowledge-base.json
│   └── sources/
│       ├── SOURCES.md
│       ├── classification-overrides.csv
│       ├── e-number-halal-status.csv
│       ├── general-ingredients.csv
│       └── official-additive-names.csv
├── mappings/
│   ├── knowledge-base-mapping.json
│   ├── products-mapping.json
│   ├── bloom-evaluation-mapping.json
│   └── flagged-ingredients-mapping.json
├── queries/
│   ├── search-queries.json
│   └── aggregation-queries.json
├── scripts/
│   ├── build-knowledge-base.py
│   ├── enrich-additive-names.py
│   ├── enrich-knowledge-base.py
│   ├── enrich-sensitive-ingredients.py
│   ├── fetch-additive-names.py
│   ├── create-indexes.ps1
│   ├── create-indexes.sh
│   ├── load-knowledge-base.py
│   ├── load-knowledge-base-v2.py
│   ├── load-knowledge-base-v3.py
│   └── export-ingredients.py
├── tests/
├── output/
├── .env.example
├── requirements.txt
└── README.md
```

## Installation

### Requirements

- Python 3.
- Elasticsearch 8.13.4.
- Docker Desktop or an equivalent Elasticsearch deployment.
- PowerShell on Windows or Bash on Linux.

### Windows Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Configure the environment file according to the Elasticsearch deployment.

### Verify Elasticsearch

```powershell
curl.exe "http://localhost:9200/_cluster/health?pretty"
```

### Create Indexes

```powershell
.\scripts\create-indexes.ps1
```

The provisioning script creates missing indexes and synchronizes supported mappings without intentionally deleting existing documents.

### Build and Load Knowledge Base V1

```powershell
python scripts/build-knowledge-base.py

python scripts/load-knowledge-base.py --data output/knowledge-base-candidate.json --index knowledge-base-v1
```

### Build and Load Knowledge Base V2

```powershell
python scripts/enrich-knowledge-base.py
python scripts/load-knowledge-base-v2.py
```

### Build and Load Knowledge Base V3

```powershell
python scripts/enrich-sensitive-ingredients.py
python scripts/load-knowledge-base-v3.py
```

Knowledge base versions must be generated in sequence using the required source snapshots.

Do not modify the active knowledge base while a classification stream is running.

### Verify Knowledge Base V3

```powershell
curl.exe "http://localhost:9200/knowledge-base-v3/_count?pretty"
```

Expected record count: `847`.

### Export Ingredient Terms

```powershell
python scripts/export-ingredients.py
```

The export utility generates ingredient lookup terms and knowledge base metadata. Its target index must correspond to the intended knowledge base snapshot.

Generated output files include:

- `output/known-ingredient-terms.json`
- `output/knowledge-base-metadata.json`

## Bloom Filter Integration

The Spark classification component builds a Bloom filter from all known ingredient lookup terms, including canonical names, aliases, and E-numbers.

For each candidate ingredient:

1. The normalized term is checked against the Bloom filter.
2. A negative result avoids an Elasticsearch lookup.
3. A positive result triggers an exact Elasticsearch lookup.
4. Elasticsearch returns the ingredient classification and supporting evidence when an exact match exists.
5. Unresolved ingredients are handled conservatively.

The Bloom filter is used to optimize membership checking, not to determine whether an ingredient is halal.

### Active Bloom Filter Configuration

| Parameter | Value |
|---|---:|
| Expected insertions | 6,042 |
| Target false positive rate | 0.001 |
| Bit array size | 86,870 bits |
| Hash functions | 10 |
| Allocated bit storage | 10,864 bytes |
| Fill ratio | 0.500242 |
| Estimated false positive rate | 0.000981 |

The estimated false positive rate is based on the filter configuration and occupancy. Actual workload-dependent false positives are measured separately.

## Information Retrieval

The repository includes 17 search query templates supporting:

- Exact ingredient lookup.
- Canonical ingredient name and alias search.
- E-number lookup.
- Product barcode and request ID search.
- Product name and brand search.
- Classification filtering.
- Nested flagged ingredient search.
- Unknown ingredient retrieval.
- Combined product and ingredient search.

Query placeholders must be replaced with actual input values before execution.

### Example: Exact Ingredient Lookup

```json
GET knowledge-base-v4/_search
{
  "query": {
    "bool": {
      "should": [
        {
          "term": {
            "ingredient_name": "gelatin"
          }
        },
        {
          "term": {
            "aliases": "gelatin"
          }
        },
        {
          "term": {
            "e_numbers": "gelatin"
          }
        }
      ],
      "minimum_should_match": 1
    }
  }
}
```

### Example: Product Classification Distribution

```json
GET products-v4/_search
{
  "size": 0,
  "aggs": {
    "classification_distribution": {
      "terms": {
        "field": "halal_status",
        "size": 4
      }
    }
  }
}
```

## Analytics Support

The repository includes 14 aggregation query templates supporting:

- Knowledge base classification distribution.
- Product classification distribution.
- Flagged ingredient statistics.
- Unknown ingredient statistics.
- Ingredient coverage.
- Processing latency.
- Bloom filter evaluation.
- Elasticsearch lookup reduction.
- Event-time analytics.
- Five-minute ingredient windows.

These queries support downstream analytics and visualization components.

## Evaluation Results

### Knowledge Base Coverage

Knowledge base enrichment was evaluated using the same 1,100 real product inputs.

| Metric | Previous snapshots | V3 |
|---|---:|---:|
| Ingredient terms | 19,308 | 19,308 |
| Matched ingredient terms | 10,128 | 10,585 |
| Unresolved ingredient terms | 9,180 | 8,723 |
| Ingredient coverage | 52.45% | 54.82% |

V3 resolved 457 additional ingredient terms.

Ingredient coverage measures knowledge base matching, not independently verified classification accuracy.

### Bloom Filter Optimization

The target false positive rate was reduced from 0.01 to 0.001.

Both configurations were evaluated on the same 1,100 real product inputs using Knowledge Base V3.

| Metric | Initial V3 | Optimized V3 |
|---|---:|---:|
| Target FPR | 1% | 0.1% |
| Bit array size | 12,097 | 18,145 |
| Hash functions | 7 | 10 |
| Allocated bit storage | 1,520 bytes | 2,272 bytes |
| Candidate lookups | 27,772 | 27,772 |
| Exact lookups | 11,003 | 10,587 |
| Avoided lookups | 16,769 | 17,185 |
| Observed false positives | 418 | 2 |
| Lookup reduction | 60.38% | 61.88% |

The optimized configuration reduced observed false positives by approximately 99.52%, while preserving agreement across the evaluated product classification fields.

Classification agreement does not represent ground-truth halal classification accuracy.

Detailed evaluation results are maintained in the `halallens-spark-bloom-filter` repository.

## Automated Testing

Run the Python test suite:

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

| Test Suite | Passed |
|---|---:|
| Knowledge base unit tests | 21 |
| Elasticsearch integration tests | 15 |
| Query template tests | 10 |
| Total | 46 |

All 46 tests passed during Elasticsearch 8.13.4 compatibility validation.

All 31 search and aggregation templates were successfully executed during local validation.

Additional exact-lookup validation was performed for Knowledge Base V3.

## Streaming Integration

The Elasticsearch component has been integrated with the Kafka and Spark Structured Streaming pipeline using real Open Food Facts product records.

The integration includes:

- Bulk indexing of classified products.
- Versioned knowledge base lookups.
- Stable product document identifiers.
- Strict mapping validation.
- Bloom filter performance metrics.
- Streaming checkpoint recovery.
- Persistent Docker volumes.

The complete 100,000-product dataset evaluation was successfully completed on December 9, 2026.

## Resource Management and Recovery

The project was evaluated on a local workstation with limited available memory.

Concurrent Kafka, Elasticsearch, Spark, and producer execution demonstrated end-to-end streaming integration.

For larger dataset processing, pipeline stages can be executed sequentially while retaining Kafka as the message buffer. This reduces simultaneous JVM resource usage.

Persistent Docker volumes preserve Kafka and Elasticsearch data, while Spark checkpoints preserve streaming progress across application restarts.

Sequential execution is a resource-management strategy and is not equivalent to a fully concurrent throughput benchmark.

## Limitations

- Knowledge base classifications are academic reference data.
- Ingredient-level analysis does not establish product certification.
- Some ingredient origins cannot be determined from product labels.
- Imported evidence and classification records require further independent review.
- Unresolved ingredients require additional verification.
- Approximately 377 original additive records require further name review.
- Coverage and classification agreement do not measure ground-truth accuracy.
- Local single-node execution does not demonstrate multi-node cluster scalability.
- Kafka and Elasticsearch writes are not transactionally atomic.
- Full dataset integrity validation is complete. Downstream analytics require separate validation.
- Bash provisioning has not been tested locally.

## Security

Credentials, environment files, local virtual environments, certificates, and generated outputs are excluded from version control.

Unauthenticated Elasticsearch access is intended for local development only and must not be exposed publicly.

## Project Responsibilities

This repository is responsible for:

- Elasticsearch storage and index design.
- Knowledge base construction and enrichment.
- Ingredient retrieval and exact lookup.
- Search and aggregation query templates.
- Data validation and integration testing.
- Supporting Bloom filter classification and evaluation.

Kafka ingestion, cleaning, batch analytics, windowed streaming, dashboard development, and the web application are maintained in separate team repositories.


## Final Knowledge Base V4

| Metric | V1 | V2 | V3 | V4 |
|---|---:|---:|---:|---:|
| Records | 773 | 795 | 847 | 3,480 |
| Unique terms | 1,179 | 1,210 | 1,262 | 6,042 |
| HALAL | 599 | 599 | 599 | 708 |
| HARAM | 4 | 4 | 24 | 24 |
| MUSHBOOH | 137 | 141 | 164 | 199 |
| NEEDS_VERIFICATION | 33 | 51 | 60 | 2,549 |

V4 uses Open Food Facts taxonomy references to expand ingredient
identity coverage. Classification decisions remain academic
reference judgments and require independent review.

### Knowledge Base Coverage

| Metric | V3 | V4 |
|---|---:|---:|
| Raw ingredient identity coverage | 37.33% | 93.38% |
| Raw additive identity coverage | 86.80% | 99.93% |

![Knowledge base growth](results/figures/knowledge-base-growth.png)

![Knowledge base coverage](results/figures/knowledge-base-coverage.png)

## Final Dataset Evaluation

The complete dataset was processed through Kafka, Spark cleaning,
Bloom-assisted classification and Elasticsearch indexing.

### Data Integrity

| Metric | Result |
|---|---:|
| Original products | 100,000 |
| Indexed products | 100,000 |
| Unique barcodes | 100,000 |
| Duplicate products | 0 |
| Missing products | 0 |
| Unexpected products | 0 |
| Invalid metrics | 0 |
| Products using V4 | 100% |

### Classification Results

| Status | Products | Percentage |
|---|---:|---:|
| HALAL | 4,787 | 4.787% |
| HARAM | 4,224 | 4.224% |
| MUSHBOOH | 59,305 | 59.305% |
| NEEDS_VERIFICATION | 31,684 | 31.684% |

![Product classification](results/figures/product-classification-v4.png)

### Ingredient Matching

| Metric | Result |
|---|---:|
| Total ingredient occurrences | 1,920,031 |
| Matched ingredients | 1,752,203 |
| Unknown ingredients | 167,828 |
| Matching coverage | 91.2591% |

![Ingredient matching](results/figures/ingredient-matching-v4.png)

### Bloom Filter Performance

| Metric | Result |
|---|---:|
| Candidate lookups | 2,741,711 |
| Exact lookups | 2,181,322 |
| Avoided lookups | 560,389 |
| Lookup reduction | 20.4394% |
| Real workload false positives | 211 |
| Real workload FPR | 0.037638% |
| Synthetic observed FPR | 0.1016% |
| Observed synthetic false negatives | 0 |
| Bloom Filter estimated memory | 10,944 bytes |
| HashSet estimated memory | 532,048 bytes |
| Estimated memory reduction | 97.94% |
| Average product processing time | 57.9693 ms |

![Lookup reduction](results/figures/elasticsearch-lookup-reduction.png)

![Memory comparison](results/figures/bloom-vs-hashset-memory.png)

![False positive rate](results/figures/bloom-false-positive-rate.png)

## Final Integration Configuration

| Component | Value |
|---|---|
| Kafka input topic | products-clean |
| Kafka output topic | products-classified-v4 |
| Knowledge base index | knowledge-base-v4 |
| Products index | products-v4 |
| Classification checkpoint | checkpoints/classification-v4 |

Historical indexes and Kafka topics are preserved for comparison.

The downstream analytics and dashboard components must use the V4
destinations for the final dataset.

## V4 Deployment and Reproduction

The V4 loader uses the included knowledge base snapshot
and mapping directly. Historical indexes are not required.

Run:

    python scripts/load-knowledge-base-v4.py

The loader validates all records and refuses to overwrite an
existing V4 index.

The V4 snapshot is included in the repository.
See DATA_LICENSE.md for licensing and attribution requirements.

The development scripts require historical indexes, taxonomy
snapshots and intermediate frequency analysis files.

Final evaluation:

    python scripts/evaluate-full-dataset-v4.py
    python scripts/generate-v4-figures.py

The evaluation requires the original dataset and completed product
index. Figure generation also requires the companion Scala
evaluation output.

Selected results are preserved under results/evaluation and
results/figures.

## V4 Evaluation Limitations

- Ingredient matching coverage does not measure halal accuracy.
- Taxonomy ancestors may influence product classification.
- Some unknown terms are labeling or parsing artifacts.
- Religious reference evidence requires independent review.
- Lookup reduction uses a theoretical all-candidate baseline.
- Memory measurements are JVM object-size estimates.
- Mean processing latency is not total streaming execution time.
- The final replay used local Spark execution.
- The system does not provide official halal certification.



## Quick Start - Final V4

Start Elasticsearch before running these commands
from the repository root:

    python -m pip install -r requirements.txt
    python scripts/load-knowledge-base-v4.py
    powershell -ExecutionPolicy Bypass -File scripts/create-indexes.ps1 -KnowledgeBaseIndex knowledge-base-v4

Verify the knowledge base:

    curl.exe http://localhost:9200/knowledge-base-v4/_count

Expected knowledge base records: 3480.

The product index is populated by the Spark classification pipeline.
On a fresh deployment it is initially empty.

## Shard Configuration Evaluation

The same 100,000 products were reindexed into three experimental
indexes with identical mappings and different primary shard counts.

Each query was measured 30 times after five warm-up executions.
All six query types passed result-count and aggregation validation.

### Mean Query Latency (ms)

| Query | 1 Shard | 2 Shards | 4 Shards |
|---|---:|---:|---:|
| Barcode lookup | 5.5603 | 6.1713 | 6.3987 |
| Full-text search | 7.8886 | 7.9647 | 8.3852 |
| Classification filter | 6.9453 | 6.7870 | 8.4999 |
| Nested search | 8.9809 | 9.4209 | 8.4976 |
| Classification aggregation | 8.3341 | 7.7863 | 7.6477 |
| Processing metrics aggregation | 10.8484 | 9.6581 | 8.6342 |

### Storage and Reindexing

| Metric | 1 Shard | 2 Shards | 4 Shards |
|---|---:|---:|---:|
| Storage (MiB) | 253.563 | 256.2452 | 259.6505 |
| Reindex time (seconds) | 35.48 | 21.49 | 13.80 |

### Selected Configuration

One primary shard and zero replicas per index were selected
for the current single-node development environment.

One shard provides competitive search latency and lower storage
overhead. Four shards performed better for several aggregation
queries.

Reindex times were measured once in sequential order and may
be affected by caching and warm-up effects.

The experiment does not establish multi-node scalability
or high availability.

Reproduce the experiment:

    python scripts/benchmark-shards.py

Results are available in results/evaluation/shard-benchmark.json
and results/evaluation/shard-benchmark.csv.


## Academic Use

HalalLens is an academic Big Data Engineering project developed for educational and experimental purposes. Its classifications are decision-support outputs and must not be interpreted as official halal certification.