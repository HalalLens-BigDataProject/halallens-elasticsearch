# HalalLens V5 — Local Setup Guide

This guide explains how each team member can prepare a local HalalLens environment. Each member runs the services on their own computer during development. The final integrated demonstration can be run from one agreed team computer.

## 1. Repositories and shared resources

Clone both repositories:

```powershell
git clone https://github.com/HalalLens-BigDataProject/halallens-elasticsearch.git
git clone https://github.com/HalalLens-BigDataProject/halallens-spark-bloom-filter.git
```

The Elasticsearch repository contains the V5 knowledge base, mappings, import/export scripts, queries, and evaluation outputs.

The Spark/Bloom Filter repository contains the classification implementation and Kafka/Spark integration.

The V5 product export must be shared separately with the team. It is not stored in GitHub:

```text
products-v5/
├── manifest.json
└── products-v5.jsonl.gz
```

Copy both files into the Elasticsearch repository, preserving this layout:

```text
halallens-elasticsearch/
└── output/
    └── exports/
        └── products-v5/
            ├── manifest.json
            └── products-v5.jsonl.gz
```

The manifest identifies the data file, expected document counts, classification distribution, Knowledge Base version, SHA-256 checksum, and exported index definition. Do not edit either file.

## 2. Local services and connection settings

Each member runs their own local services. `localhost` and `127.0.0.1` always refer to that member's own computer, not another team member's computer.

Recommended local endpoints:

| Service | Local address |
|---|---|
| Elasticsearch HTTP | `http://127.0.0.1:9200` |
| Kafka bootstrap server | `localhost:9092` |
| Kibana | `http://127.0.0.1:5601` (if using the default local setup) |

The original development computer used Elasticsearch port `9201` because of its Docker port mapping. Other members should use the port actually mapped on their own computers. Do not copy a connection URL with `9201` unless their Elasticsearch service is also mapped to that port.

Do not share a real `.env` file, passwords, API keys, certificates, or tokens. Share only `.env.example`; each member creates their own local `.env`.

## 3. Python environment for the Elasticsearch repository

Open PowerShell in `halallens-elasticsearch` and create a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If PowerShell blocks activation, use the Python executable directly instead:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Create the local environment file:

```powershell
Copy-Item .env.example .env
```

Edit `.env` and set the local Elasticsearch URL. For a default local port mapping:

```dotenv
ELASTICSEARCH_URL=http://127.0.0.1:9200
ELASTICSEARCH_USERNAME=
ELASTICSEARCH_PASSWORD=
ELASTICSEARCH_CA_CERT=
ELASTICSEARCH_TIMEOUT=120

PRODUCTS_INDEX=products-v5
KNOWLEDGE_BASE_INDEX=knowledge-base-v5
BLOOM_EVALUATION_INDEX=bloom-evaluation
FLAGGED_INGREDIENTS_INDEX=flagged-ingredients-5m
PIPELINE_METRICS_INDEX=pipeline_metrics
```

Leave authentication fields empty for an unauthenticated local development instance. If the local cluster requires authentication, use that member's own credentials and HTTPS configuration. Never commit `.env`.

The repository's current `requirements.txt` specifies the supported Python package ranges. Install from that file rather than independently selecting package versions.

## 4. Start and check Elasticsearch

Start the member's local Elasticsearch 9.x service using the installation method selected for that computer (Docker or a local installation).

Check the endpoint configured in `.env`:

```powershell
curl.exe http://127.0.0.1:9200
curl.exe "http://127.0.0.1:9200/_cluster/health?pretty"
```

If the member uses another local port, replace `9200` consistently in the commands and `.env`.

Do not continue until the cluster responds successfully.

## 5. Load the V5 Knowledge Base

The repository includes:

```text
data/processed/knowledge-base-v5.json
mappings/knowledge-base-mapping.json
scripts/load-knowledge-base.py
```

First run validation only:

```powershell
python scripts/load-knowledge-base.py --dry-run
```

The expected V5 validation summary is:

- Records: `3595`
- Unique lookup terms: `6185`
- Knowledge Base version: `924b161d88fbb7fa311a653a9463b259543144e31425e4598adb4fb8e2e8dec1`

The dry run does not modify Elasticsearch.

After confirming the summary and ensuring the target is the member's intended local index, load the Knowledge Base:

```powershell
python scripts/load-knowledge-base.py
```

The script creates the index if it does not exist. If the index already contains data, the script compares it with the supplied source and refuses to overwrite different data. Do not delete or recreate an existing index just to make the script run.

## 6. Import the 100,000 classified V5 products

Make sure both shared export files are in:

```text
output/exports/products-v5/
```

Run the importer's dry run first:

```powershell
python scripts/import-products.py --manifest output/exports/products-v5/manifest.json --index products-v5 --dry-run
```

The importer validates the compressed file's SHA-256, document IDs, barcodes, classification counts, and Knowledge Base version before indexing anything.

Expected export details:

- Documents: `100000`
- Unique document IDs: `100000`
- Unique barcodes: `100000`
- Knowledge Base version: `924b161d88fbb7fa311a653a9463b259543144e31425e4598adb4fb8e2e8dec1`
- SHA-256: `b68d1541d62466b16cd6ea56829750450c88bcb31240ae12bb5cda498df08913`

Only after the dry run passes, import the products:

```powershell
python scripts/import-products.py --manifest output/exports/products-v5/manifest.json --index products-v5
```

Important safety behavior:

- If `products-v5` does not exist, the importer creates it using the index definition stored in the manifest.
- If `products-v5` already exists, it must be empty and its mapping must exactly match the manifest mapping.
- A non-empty target index causes the import to be cancelled.
- The importer uses create-only bulk operations and validates the indexed document contents after import.

**Do not pre-create `products-v5` with a different mapping.** For a fresh machine, let `import-products.py` create this index from the manifest. This avoids a mapping mismatch.

After import, verify:

```powershell
curl.exe "http://127.0.0.1:9200/products-v5/_count?pretty"
curl.exe "http://127.0.0.1:9200/knowledge-base-v5/_count?pretty"
```

Expected counts are `100000` and `3595`, respectively.

## 7. Create the remaining Elasticsearch indices

After the Knowledge Base and products have been loaded, create the remaining project indices and check the configured mappings:

```powershell
python scripts/create-indexes.py --knowledge-base-index knowledge-base-v5 --products-index products-v5
```

This script also handles:

- `bloom-evaluation`
- `flagged-ingredients-5m`
- `pipeline_metrics`

Existing indices are preserved. If an existing mapping differs from the repository mapping, the script reports a notice; review that notice rather than deleting or recreating an index containing data.

For a non-destructive preview of this script, use:

```powershell
python scripts/create-indexes.py --knowledge-base-index knowledge-base-v5 --products-index products-v5 --dry-run
```

Note: the dry run reports which missing indices would be created; it does not perform the setup.

## 8. Kafka topics and event contract

The project uses these V5 topic names:

| Purpose | Topic |
|---|---|
| Raw product events | `products-raw` |
| Cleaned product events | `products-clean-v5` |
| Classified product events | `products-classified-v5` |
| Scan requests | `scan-requests` |

The classification application reads from `products-clean-v5` and publishes classified events to `products-classified-v5`.

The classification input event expects fields including:

- `barcode`
- `request_id`
- `source` (`dataset` or `scan`)
- `event_time` (ISO-8601 timestamp)
- `product_name`
- `brands`
- `ingredients_text`
- `ingredients`
- `e_numbers`
- `countries`

The classified Kafka event uses these field names:

- `barcode`
- `product_name`
- `status`
- `ingredients_halal`
- `ingredients_haram`
- `ingredients_suspect`
- `ingredients_unknown`
- `ingredients_needs_verification`
- `event_time`
- `request_id`

Kafka status values are lowercase: `halal`, `haram`, `mushbooh`, and `verification_need`. These differ from the uppercase `halal_status` values stored in Elasticsearch.

Each member should create and run only the topics and consumers needed for their assigned component. Do not start a second classification consumer against the same topic and checkpoint unless the team has deliberately configured a separate test run.

## 9. Spark and Bloom Filter configuration

The Spark/Bloom Filter repository has its own configuration file:

```text
config/application.conf
```

The checked-in development configuration has used:

- Spark master: `local[*]`
- Kafka bootstrap: `localhost:9092`
- Input topic: `products-clean-v5`
- Output topic: `products-classified-v5`
- Elasticsearch URL: configurable
- Knowledge Base index: `knowledge-base-v5`
- Products index: `products-v5`
- Bloom Filter target false-positive probability: `0.001`

Before running Spark on a member's computer, make sure the Elasticsearch URL and Kafka bootstrap address in that member's local configuration point to their own services. Do not overwrite the shared configuration with machine-specific credentials or paths.

The 100,000-product export already contains classified products. Importing that export is for downstream analytics, search, and dashboard work; it is not a reason to rerun the classification pipeline.

## 10. Kibana and dashboards

When Kibana is running locally, connect it to the same local Elasticsearch instance used by the project.

Useful data views include:

- `products-v5`
- `knowledge-base-v5`
- `pipeline_metrics`
- `flagged-ingredients-5m` (after the windowed analytics component has written data)
- `bloom-evaluation`

For product time-based visualizations, use an appropriate date field such as `event_time` or `analyzed_at`, depending on the query and dashboard purpose.

The `flagged-ingredients-5m` index is intended for windowed analytics output. Its presence does not mean that the windowed analytics job has already populated it.

## 11. Team responsibilities and final demonstration

Each member develops and tests their assigned component locally. The final demonstration is run from one agreed computer with the integrated services and components configured on that computer.

The intended integration flow is:

```text
Product source / scan
        |
        v
Kafka raw topic
        |
        v
Cleaning component
        |
        v
products-clean-v5
        |
        v
Spark classification + Bloom Filter
        |
        v
products-classified-v5
        |
        +------> Elasticsearch products-v5
        |
        +------> Windowed analytics
        |              |
        |              v
        |       flagged-ingredients-5m
        |
        v
Batch analytics / Web application / Kibana dashboards
```

The exact start order and ownership of the cleaning, batch analytics, windowed analytics, dashboard, and web application components should follow the team's agreed implementation. This guide does not claim that another member's component is complete merely because its topic or index has been created.

## 12. Troubleshooting and safety

### Elasticsearch connection refused

- Confirm Elasticsearch is running.
- Confirm the local port mapping.
- Check `ELASTICSEARCH_URL` in `.env`.
- Remember that `127.0.0.1` points to the current computer.

### Product import reports checksum mismatch

- Re-download both export files.
- Do not edit or re-compress `products-v5.jsonl.gz`.
- Confirm that the manifest and data file are from the same export folder.

### Product import reports target index is not empty

- Do not delete the index automatically.
- Check whether it contains useful data.
- The importer intentionally refuses to import into a non-empty target.

### Product import reports mapping mismatch

- Do not force the import.
- Ensure `products-v5` was not pre-created with a different mapping.
- For a fresh target, leave `products-v5` absent and let the importer create it from the manifest.

### Knowledge Base loader reports different existing data

- Do not delete or overwrite the index.
- Confirm that the correct V5 JSON file and index name are being used.
- The loader is designed to preserve existing non-matching data.

### Kafka consumer does not receive events

- Confirm Kafka is running locally.
- Confirm the topic exists and the producer is publishing to the exact V5 topic.
- Confirm the consumer is configured with the same bootstrap address.
- Check the event field names and timestamp format against the contract above.

## 13. Classification limitations

HalalLens is an academic informational and decision-support prototype. It is not an official halal certification system and does not provide definitive religious rulings.

The current Knowledge Base does not cover every food ingredient, additive, derivative, source, or manufacturing process. As a result, classifications may be incomplete or inaccurate when relevant ingredient information is missing or uncertain.

Successful technical validation confirms consistency of the implementation against the current Knowledge Base; it does not establish religious accuracy. Future work can expand the ingredient inventory and include review by qualified Islamic scholars and food science specialists.

## 14. Final local setup checklist

- [ ] Both repositories cloned.
- [ ] Local Elasticsearch and Kafka are running.
- [ ] `.env` created locally and not committed.
- [ ] V5 Knowledge Base dry run passed and Knowledge Base loaded.
- [ ] Both V5 export files copied into `output/exports/products-v5/`.
- [ ] Product import dry run passed.
- [ ] 100,000 products imported and validated.
- [ ] Remaining Elasticsearch indices created or checked.
- [ ] Kafka topics required by the assigned component are available.
- [ ] Spark configuration points to local services.
- [ ] Kibana data views created if required for the assigned component.
- [ ] Local component tested independently before the integrated demonstration.
