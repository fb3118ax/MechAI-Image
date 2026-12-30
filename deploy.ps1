# Creates and deploys the image + text MechAI in its OWN resources. Run from this folder.
# Safe to re-run. Needs: az login, Docker Desktop running, .env with OPENAI_API_KEY.
param(
  [string]$Subscription = "MechAI",
  [string]$Rg       = "mechai-img-rg",
  [string]$Location = "centralindia",
  [string]$Acr      = "mechaiimgregistry",   # globally unique
  [string]$Storage  = "mechaiimgstorepj",    # globally unique, lowercase
  [string]$Cosmos   = "mechai-img-cosmos-pj",# globally unique
  [string]$EnvName  = "mechai-img-env",
  [string]$App      = "mechai-img-backend"
)
Set-Location $PSScriptRoot
function Check($step) { if ($LASTEXITCODE -ne 0) { Write-Host "FAILED: $step" -ForegroundColor Red; exit 1 } }

# 0. Preconditions
foreach ($p in ".env", "image_manifest.json", "images", "BMW_RAG_db\chroma.sqlite3") {
  if (-not (Test-Path $p)) { Write-Host "Missing $p" -ForegroundColor Red; exit 1 }
}
$cfg = @{}
Get-Content .env | Where-Object { $_ -match '^\s*[^#].*=' } | ForEach-Object {
  $k, $v = $_ -split '=', 2
  $cfg[$k.Trim()] = $v.Trim().Trim('"').Trim("'")
}
if (-not $cfg.OPENAI_API_KEY) { Write-Host "OPENAI_API_KEY not in .env" -ForegroundColor Red; exit 1 }
docker info *> $null; Check "Docker is not running"

az account set --subscription $Subscription; Check "az login / subscription"
foreach ($ns in "Microsoft.App","Microsoft.OperationalInsights","Microsoft.DocumentDB","Microsoft.Storage","Microsoft.ContainerRegistry") {
  az provider register -n $ns --wait; Check "register $ns"
}
az group create -n $Rg -l $Location -o none; Check "resource group"

# 1. Images -> Blob Storage (files are publicly readable by URL)
az storage account create -g $Rg -n $Storage -l $Location --sku Standard_LRS --allow-blob-public-access true -o none; Check "storage account"
az storage container create --account-name $Storage -n manual-images --public-access blob --auth-mode key -o none; Check "blob container"
az storage blob upload-batch --account-name $Storage -d manual-images -s images --overwrite --auth-mode key -o none; Check "image upload"
$imageUrl = "https://$Storage.blob.core.windows.net/manual-images"

# 2. Cosmos DB (app.py creates the containers itself)
if (-not (az cosmosdb list -g $Rg --query "[?name=='$Cosmos'].name" -o tsv)) {
  az cosmosdb create -g $Rg -n $Cosmos --locations regionName=$Location --capabilities EnableServerless -o none; Check "cosmos account"
}
az cosmosdb sql database create -g $Rg -a $Cosmos -n mechai-db -o none; Check "cosmos database"
$conn = az cosmosdb keys list -g $Rg -n $Cosmos --type connection-strings --query "connectionStrings[0].connectionString" -o tsv; Check "cosmos keys"

# 3. Registry and image
az acr create -g $Rg -n $Acr --sku Basic --admin-enabled true -o none; Check "registry"
az acr login -n $Acr; Check "registry login"
$image = "$Acr.azurecr.io/mechai-img-backend:$(Get-Date -Format yyyyMMddHHmm)"
docker build -t $image .; Check "docker build"
docker push $image; Check "docker push"

# 4. Container App
if (-not (az containerapp env list -g $Rg --query "[?name=='$EnvName'].name" -o tsv)) {
  az containerapp env create -g $Rg -n $EnvName -l $Location -o none; Check "environment"
}
$secrets = @("openai-key=$($cfg.OPENAI_API_KEY)", "cosmos-conn=$conn")
$vars = @("OPENAI_API_KEY=secretref:openai-key", "COSMOS_CONNECTION_STRING=secretref:cosmos-conn", "IMAGE_BASE_URL=$imageUrl")
if ($cfg.LANGCHAIN_API_KEY) {
  $secrets += "langchain-key=$($cfg.LANGCHAIN_API_KEY)"
  $vars += "LANGCHAIN_API_KEY=secretref:langchain-key", "LANGCHAIN_TRACING_V2=true", "LANGCHAIN_PROJECT=mechai-img"
  if ($cfg.LANGCHAIN_ENDPOINT) { $vars += "LANGCHAIN_ENDPOINT=$($cfg.LANGCHAIN_ENDPOINT)" }
}
if (-not (az containerapp list -g $Rg --query "[?name=='$App'].name" -o tsv)) {
  $pw = az acr credential show -n $Acr --query "passwords[0].value" -o tsv; Check "registry password"
  az containerapp create -g $Rg -n $App --environment $EnvName --image $image `
    --registry-server "$Acr.azurecr.io" --registry-username $Acr --registry-password $pw `
    --target-port 8000 --ingress external --min-replicas 0 --max-replicas 1 --cpu 1 --memory 2Gi `
    --secrets $secrets --env-vars $vars -o none; Check "container app create"
} else {
  az containerapp secret set -g $Rg -n $App --secrets $secrets -o none; Check "secrets"
  az containerapp update -g $Rg -n $App --image $image --set-env-vars $vars -o none; Check "container app update"
}
$fqdn = az containerapp show -g $Rg -n $App --query properties.configuration.ingress.fqdn -o tsv
Write-Host "`nBackend: https://$fqdn" -ForegroundColor Green
Write-Host "In Vercel set VITE_API_URL=https://$fqdn and redeploy."
