# HalalLens — Elasticsearch

The Elasticsearch storage and information retrieval component of HalalLens,
an academic Big Data Engineering project for ingredient-based halal food analysis.

## Overview

This repository provides the knowledge base, Elasticsearch mappings,
index provisioning scripts, search queries, aggregation queries,
and validation tools used by the HalalLens data pipeline.

## Architecture

```text
Kafka: products-raw / scan-requests
                |
                v
Spark Structured Streaming: Cleaning
                |
                v
Kafka: products-clean
                |
                v
Spark Scala: Bloom Filter + Exact Lookup
                |
                +---- Elasticsearch: knowledge-base-v1
                |
                +---- Elasticsearch: products
                |
                v
Kafka: products-classified
                |
                v
Spark Windowed Streaming
                |
                v
Elasticsearch: flagged-ingredients-5m
```

Elasticsearch also stores Bloom filter evaluation results and supports
the web application, batch analytics, and Kibana dashboards.

## Knowledge Base

The current knowledge base contains:

| Metric | Value |
|---|---:|
| Ingredient records | 773 |
| Additive records | 705 |
| General ingredient records | 68 |
| Unique lookup terms | 1179 |
| Flagged lookup terms | 294 |
| HALAL | 599 |
| MUSHBOOH | 137 |
| HARAM | 4 |
| NEEDS_VERIFICATION | 33 |

Ingredient records include canonical names, aliases, E-numbers,
classification, origin, reasoning, verification flags, and evidence.

## Data Sources

- HalalLens external E-number classification reference.
- UK Food Standards Agency additive identity reference.
- IFANCA ingredient guidance.

Source attribution, licensing, and limitations are documented in
`data/sources/SOURCES.md`.

## Elasticsearch Indexes

| Index | Purpose |
|---|---|
| knowledge-base-v1 | Ingredient knowledge base |
| products | Classified product records |
| bloom-evaluation | Bloom filter evaluation results |
| flagged-ingredients-5m | Windowed flagged ingredient statistics |

All index mappings use strict dynamic mapping.

## Repository Structure

```text
halallens-elasticsearch/
├── config/
├── data/
│   ├── sources/
│   └── processed/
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
│   ├── fetch-additive-names.py
│   ├── create-indexes.ps1
│   ├── create-indexes.sh
│   ├── load-knowledge-base.py
│   └── export-ingredients.py
├── tests/
├── output/
├── .env.example
├── requirements.txt
└── README.md
```

## Requirements

- Python 3
- Elasticsearch
- PowerShell on Windows or Bash on Linux
- Python dependencies listed in requirements.txt

The current implementation has been tested locally against
Elasticsearch 9.5.6. Compatibility with the team's Elasticsearch
8.13.4 environment remains to be validated.

The Python Elasticsearch client version must match the target
Elasticsearch environment.

## Installation

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Start Elasticsearch before running the following commands.

### Create Indexes

```powershell
.\scripts\create-indexes.ps1
```

The provisioning script creates missing indexes and synchronizes
existing mappings without deleting existing documents.

### Build Knowledge Base

```powershell
python scripts/build-knowledge-base.py
```

Generated validation reports are stored in the output directory.

### Load Knowledge Base

```powershell
python scripts/load-knowledge-base.py --data output/knowledge-base-candidate.json --index knowledge-base-v1
```

Use a fresh versioned index when replacing a knowledge base snapshot
with a different set of ingredient IDs.

### Export Ingredient Terms

```powershell
python scripts/export-ingredients.py
```

Generated files:

- output/known-ingredient-terms.json
- output/knowledge-base-metadata.json

The export includes all known ingredient names, aliases,
and E-numbers, not only flagged ingredients.

## Bloom Filter Integration

The Scala classification component builds its Bloom filter
from all known ingredient lookup terms.

A negative membership result indicates that a term is absent
from the current knowledge base snapshot.

A positive membership result requires an exact Elasticsearch
lookup to retrieve the ingredient classification and evidence.

A Bloom filter does not determine whether an ingredient is halal.

The knowledge base must remain consistent during each classification run.
The filter must be rebuilt when its source snapshot changes.

## Information Retrieval

The repository provides 17 search query templates supporting:

- Exact ingredient lookup
- Ingredient name and alias search
- E-number lookup
- Product barcode search
- Product name and brand search
- Product request ID lookup
- Classification filtering
- Products containing particular ingredients
- Unknown ingredient retrieval

Query placeholders must be replaced with actual input values
before execution.

## Analytics

The repository provides 14 aggregation query templates supporting:

- Knowledge base classification distribution
- Product classification distribution
- Flagged and unknown ingredient statistics
- Ingredient coverage
- Processing latency
- Bloom filter evaluation
- Elasticsearch request reduction metrics
- Event-time analytics
- Five-minute flagged ingredient windows

## Automated Tests

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

| Test Suite | Passed |
|---|---:|
| Knowledge base unit tests | 21 |
| Elasticsearch knowledge base integration tests | 15 |
| Query template tests | 10 |
| Total | 46 |

All 31 search and aggregation templates executed successfully
in the local Elasticsearch environment.

Additional export validation confirmed:

- 1179 unique lookup terms
- All-known-terms membership scope
- Knowledge base version consistency
- Unknown ingredient exclusion

## Integration Status and Limitations

- The current knowledge base is an academic reference snapshot.
- Imported classifications are not independently verified rulings.
- Ingredient-level analysis does not establish product certification.
- 377 original additive records still require name review.
- Product coverage must be evaluated using the cleaned dataset.
- Streaming output schemas must be coordinated across team components.
- Analytics against empty indexes validate query execution,
  not the correctness of future streaming results.
- Elasticsearch 8.13.4 compatibility requires additional testing.
- Bash provisioning has not yet been tested locally.
- Development test records must be distinguished from real product records.

## Security

Environment files containing credentials, local virtual environments,
certificates, and generated outputs are excluded from version control.

Local unauthenticated Elasticsearch access is intended for development only.

## Project Scope

This repository is responsible for Elasticsearch storage,
knowledge base management, information retrieval,
and analytics query templates.

Kafka ingestion, product cleaning, windowed streaming,
batch analytics, dashboard development, and the web application
are maintained in separate project repositories.

## Team Environment Compatibility

Validated on December 9, 2026:

- Elasticsearch server: 8.13.4
- Python Elasticsearch client: 8.13.2
- Apache Kafka: 3.9.1
- Docker-based local environment

All 46 automated tests passed on Elasticsearch 8.13.4.
All 773 knowledge base records were indexed successfully.
The exported 1179 lookup terms and knowledge base version
match the previously validated snapshot.

The windowed streaming mapping supports the downstream
fields ingredient, kind, and count.

Full streaming integration and real product evaluation
remain separate validation stages.
