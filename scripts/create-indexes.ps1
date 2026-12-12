param(
    [string]$ElasticsearchUrl = "",
    [string]$KnowledgeBaseIndex = "",
    [string]$ProductsIndex = "",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

if ($ElasticsearchUrl) {
    $env:ELASTICSEARCH_URL = $ElasticsearchUrl
}

$arguments = @(
    (Join-Path $PSScriptRoot "create-indexes.py")
)

if ($KnowledgeBaseIndex) {
    $arguments += "--knowledge-base-index"
    $arguments += $KnowledgeBaseIndex
}

if ($ProductsIndex) {
    $arguments += "--products-index"
    $arguments += $ProductsIndex
}

if ($DryRun) {
    $arguments += "--dry-run"
}

python @arguments

if ($LASTEXITCODE -ne 0) {
    throw "Elasticsearch index setup failed."
}
