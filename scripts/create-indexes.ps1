param(
    [string]$ElasticsearchUrl = "http://127.0.0.1:9200"
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$ElasticsearchUrl = $ElasticsearchUrl.TrimEnd("/")

$indexes = @(
    @{
        Name = "knowledge-base"
        Mapping = "mappings/knowledge-base-mapping.json"
    },
    @{
        Name = "products"
        Mapping = "mappings/products-mapping.json"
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

    $statusCode = curl.exe -sS -o NUL -w "%{http_code}" `
        --head "$ElasticsearchUrl/$indexName"

    if ($LASTEXITCODE -ne 0) {
        throw "Failed to connect to Elasticsearch."
    }

    if ($statusCode -eq "200") {
        Write-Host "Index already exists: $indexName" `
            -ForegroundColor Yellow

        continue
    }

    if ($statusCode -ne "404") {
        throw "Unexpected HTTP status: $statusCode"
    }

    $mapping = Get-Content $mappingPath -Raw -Encoding UTF8

    $response = Invoke-RestMethod `
        -Uri "$ElasticsearchUrl/$indexName" `
        -Method Put `
        -ContentType "application/json" `
        -Body $mapping

    if ($response.acknowledged -and $response.shards_acknowledged) {
        Write-Host "Index created successfully: $indexName" `
            -ForegroundColor Green
    }
    else {
        throw "Index creation was not fully acknowledged: $indexName"
    }
}

Write-Host "`nIndex setup completed." -ForegroundColor Green