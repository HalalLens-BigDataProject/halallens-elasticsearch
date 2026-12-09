param(
    [string]$ElasticsearchUrl = "http://127.0.0.1:9200",

    [string]$KnowledgeBaseIndex = "knowledge-base-v1"
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$ElasticsearchUrl = $ElasticsearchUrl.TrimEnd("/")

$indexes = @(
    @{
        Name = $KnowledgeBaseIndex
        Mapping = "mappings/knowledge-base-mapping.json"
    },
    @{
        Name = "products-v4"
        Mapping = "mappings/products-mapping.json"
    },
    @{
        Name = "bloom-evaluation"
        Mapping = "mappings/bloom-evaluation-mapping.json"
    },
    @{
        Name = "flagged-ingredients-5m"
        Mapping = "mappings/flagged-ingredients-mapping.json"
    }
)

Write-Host "Connecting to Elasticsearch..." -ForegroundColor Cyan

$health = Invoke-RestMethod `
    -Uri "$ElasticsearchUrl/_cluster/health" `
    -Method Get

Write-Host "Cluster status: $($health.status)"

foreach ($index in $indexes) {

    $indexName = $index.Name
    $mappingPath = Join-Path $projectRoot $index.Mapping

    if (-not (Test-Path $mappingPath)) {
        throw "Mapping file not found: $mappingPath"
    }

    Write-Host "`nChecking index: $indexName"

    $mapping = Get-Content $mappingPath -Raw -Encoding UTF8

    $statusCode = curl.exe -sS -o NUL -w "%{http_code}" `
        --head "$ElasticsearchUrl/$indexName"

    if ($LASTEXITCODE -ne 0) {
        throw "Failed to connect to Elasticsearch."
    }

    if ($statusCode -eq "200") {

        $mappingObject = $mapping | ConvertFrom-Json

        $mappingBody = $mappingObject.mappings |
            ConvertTo-Json -Depth 100 -Compress

        $response = Invoke-RestMethod `
            -Uri "$ElasticsearchUrl/$indexName/_mapping" `
            -Method Put `
            -ContentType "application/json" `
            -Body $mappingBody

        if (-not $response.acknowledged) {
            throw "Mapping update failed: $indexName"
        }

        Write-Host "Mapping synchronized: $indexName" `
            -ForegroundColor Green

        continue
    }

    if ($statusCode -ne "404") {
        throw "Unexpected HTTP status: $statusCode"
    }

    $response = Invoke-RestMethod `
        -Uri "$ElasticsearchUrl/$indexName" `
        -Method Put `
        -ContentType "application/json" `
        -Body $mapping

    if (-not $response.acknowledged -or `
        -not $response.shards_acknowledged) {

        throw "Index creation failed: $indexName"
    }

    Write-Host "Index created: $indexName" `
        -ForegroundColor Green
}

Write-Host "`nIndex setup completed." -ForegroundColor Green
