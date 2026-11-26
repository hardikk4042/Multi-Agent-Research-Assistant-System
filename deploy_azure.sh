#!/usr/bin/env bash
# ============================================================
# deploy_azure.sh — ResearchMind Azure Container Apps Deployment
#
# Prerequisites:
#   az login
#   az extension add --name containerapp --upgrade
#
# Usage:
#   chmod +x deploy_azure.sh
#   ./deploy_azure.sh
#
# Costs:
#   min-replicas=0 → scale-to-zero when idle (preserves credits)
# ============================================================
set -euo pipefail

# ── Configuration ────────────────────────────────────────────
# Override any of these via environment variables before running.
RESOURCE_GROUP="${RESOURCE_GROUP:-researchmind-rg}"
LOCATION="${LOCATION:-eastus}"
ACR_NAME="${ACR_NAME:-researchmindacr$RANDOM}"   # must be globally unique
ACA_ENV="${ACA_ENV:-researchmind-env}"
STORAGE_ACCOUNT="${STORAGE_ACCOUNT:-researchmindstorage$RANDOM}"
STORAGE_SHARE_CP="${STORAGE_SHARE_CP:-checkpoints}"
STORAGE_SHARE_UL="${STORAGE_SHARE_UL:-uploads}"

BACKEND_APP="${BACKEND_APP:-researchmind-backend}"
FRONTEND_APP="${FRONTEND_APP:-researchmind-frontend}"

# API Keys — set these before running or export from your shell
GEMINI_API_KEY="${GEMINI_API_KEY:?Set GEMINI_API_KEY before running}"
TAVILY_API_KEY="${TAVILY_API_KEY:-}"   # optional

echo "========================================================"
echo "  ResearchMind — Azure Container Apps Deployment"
echo "========================================================"
echo "Resource Group : $RESOURCE_GROUP"
echo "Location       : $LOCATION"
echo "ACR            : $ACR_NAME"
echo "ACA Env        : $ACA_ENV"
echo ""

# ── 1. Resource Group ────────────────────────────────────────
echo "[1/8] Creating resource group..."
az group create \
  --name "$RESOURCE_GROUP" \
  --location "$LOCATION" \
  --output none

# ── 2. Azure Container Registry ─────────────────────────────
echo "[2/8] Creating Azure Container Registry..."
az acr create \
  --resource-group "$RESOURCE_GROUP" \
  --name "$ACR_NAME" \
  --sku Basic \
  --admin-enabled true \
  --output none

ACR_LOGIN_SERVER=$(az acr show \
  --name "$ACR_NAME" \
  --query loginServer \
  --output tsv)

echo "    ACR: $ACR_LOGIN_SERVER"

# ── 3. Build & Push images to ACR ───────────────────────────
echo "[3/8] Building & pushing backend image to ACR..."
az acr build \
  --registry "$ACR_NAME" \
  --image "researchmind-backend:latest" \
  --file "backend/Dockerfile" \
  .

echo "[3/8] Building & pushing frontend image to ACR..."
az acr build \
  --registry "$ACR_NAME" \
  --image "researchmind-frontend:latest" \
  --file "frontend/Dockerfile" \
  ./frontend

# ── 4. Azure Storage for persistent volumes ──────────────────
echo "[4/8] Creating Storage Account & File Shares..."
az storage account create \
  --name "$STORAGE_ACCOUNT" \
  --resource-group "$RESOURCE_GROUP" \
  --location "$LOCATION" \
  --sku Standard_LRS \
  --output none

STORAGE_KEY=$(az storage account keys list \
  --account-name "$STORAGE_ACCOUNT" \
  --resource-group "$RESOURCE_GROUP" \
  --query "[0].value" \
  --output tsv)

# Create file shares for checkpoints and uploads
for SHARE in "$STORAGE_SHARE_CP" "$STORAGE_SHARE_UL"; do
  az storage share create \
    --name "$SHARE" \
    --account-name "$STORAGE_ACCOUNT" \
    --account-key "$STORAGE_KEY" \
    --output none
done

# ── 5. Container Apps Environment ───────────────────────────
echo "[5/8] Creating Container Apps Environment..."
az containerapp env create \
  --name "$ACA_ENV" \
  --resource-group "$RESOURCE_GROUP" \
  --location "$LOCATION" \
  --output none

# Mount Azure File Shares as storage for the environment
az containerapp env storage set \
  --name "$ACA_ENV" \
  --resource-group "$RESOURCE_GROUP" \
  --storage-name "checkpoints-storage" \
  --azure-file-account-name "$STORAGE_ACCOUNT" \
  --azure-file-account-key "$STORAGE_KEY" \
  --azure-file-share-name "$STORAGE_SHARE_CP" \
  --access-mode ReadWrite \
  --output none

az containerapp env storage set \
  --name "$ACA_ENV" \
  --resource-group "$RESOURCE_GROUP" \
  --storage-name "uploads-storage" \
  --azure-file-account-name "$STORAGE_ACCOUNT" \
  --azure-file-account-key "$STORAGE_KEY" \
  --azure-file-share-name "$STORAGE_SHARE_UL" \
  --access-mode ReadWrite \
  --output none

# ── 6. ACR credentials for ACA ──────────────────────────────
ACR_USERNAME=$(az acr credential show \
  --name "$ACR_NAME" \
  --query username \
  --output tsv)
ACR_PASSWORD=$(az acr credential show \
  --name "$ACR_NAME" \
  --query "passwords[0].value" \
  --output tsv)

# ── 7. Deploy Backend Container App ─────────────────────────
echo "[6/8] Deploying backend Container App..."
az containerapp create \
  --name "$BACKEND_APP" \
  --resource-group "$RESOURCE_GROUP" \
  --environment "$ACA_ENV" \
  --image "$ACR_LOGIN_SERVER/researchmind-backend:latest" \
  --registry-server "$ACR_LOGIN_SERVER" \
  --registry-username "$ACR_USERNAME" \
  --registry-password "$ACR_PASSWORD" \
  --target-port 8000 \
  --ingress external \
  --min-replicas 0 \
  --max-replicas 3 \
  --cpu 0.5 \
  --memory 1.0Gi \
  --secrets \
    "gemini-api-key=$GEMINI_API_KEY" \
    "tavily-api-key=${TAVILY_API_KEY:-placeholder}" \
  --env-vars \
    "LLM_PROVIDER=gemini" \
    "GEMINI_MODEL=gemini-2.5-flash-lite" \
    "GEMINI_API_KEY=secretref:gemini-api-key" \
    "TAVILY_API_KEY=secretref:tavily-api-key" \
  --volume-mount-definitions \
    "checkpoints-vol:/app/backend/checkpoints:checkpoints-storage" \
    "uploads-vol:/app/backend/uploads:uploads-storage" \
  --output none

BACKEND_URL=$(az containerapp show \
  --name "$BACKEND_APP" \
  --resource-group "$RESOURCE_GROUP" \
  --query "properties.configuration.ingress.fqdn" \
  --output tsv)

echo "    Backend URL: https://$BACKEND_URL"

# ── 8. Deploy Frontend Container App ────────────────────────
echo "[7/8] Deploying frontend Container App..."
# Note: The nginx conf in the frontend image uses 'backend' as the
# upstream hostname. For ACA, we override this via env var so the
# nginx config template can substitute the actual backend URL.
# If your nginx.conf uses a hardcoded 'backend', update it to use
# the BACKEND_URL env var or use ACA's internal DNS (see note below).
az containerapp create \
  --name "$FRONTEND_APP" \
  --resource-group "$RESOURCE_GROUP" \
  --environment "$ACA_ENV" \
  --image "$ACR_LOGIN_SERVER/researchmind-frontend:latest" \
  --registry-server "$ACR_LOGIN_SERVER" \
  --registry-username "$ACR_USERNAME" \
  --registry-password "$ACR_PASSWORD" \
  --target-port 80 \
  --ingress external \
  --min-replicas 0 \
  --max-replicas 2 \
  --cpu 0.25 \
  --memory 0.5Gi \
  --env-vars "BACKEND_URL=https://$BACKEND_URL" \
  --output none

FRONTEND_URL=$(az containerapp show \
  --name "$FRONTEND_APP" \
  --resource-group "$RESOURCE_GROUP" \
  --query "properties.configuration.ingress.fqdn" \
  --output tsv)

# ── Done ─────────────────────────────────────────────────────
echo ""
echo "[8/8] Deployment complete!"
echo "========================================================"
echo "  Frontend : https://$FRONTEND_URL"
echo "  Backend  : https://$BACKEND_URL"
echo "  API docs : https://$BACKEND_URL/docs"
echo "  Health   : https://$BACKEND_URL/api/health"
echo "========================================================"
echo ""
echo "NOTE: ACA internal service-to-service (frontend → backend):"
echo "  Container Apps in the same environment reach each other at"
echo "  http://<app-name>  (internal ingress) or the external FQDN."
echo "  Update frontend nginx.conf's proxy_pass to use the internal"
echo "  ACA hostname: http://$BACKEND_APP"
echo ""
echo "To tear down everything:"
echo "  az group delete --name $RESOURCE_GROUP --yes --no-wait"
