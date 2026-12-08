# Market Intelligence MCP Server — Deployment Guide

## Overview

The MCP server runs as an Azure Container App. The Docker image is built and pushed to Azure Container Registry (ACR), then deployed via the Azure CLI (`az`).

---

## Prerequisites

- Azure CLI (`az`) installed and logged in
- Docker installed (local machine or WSL)
- An Azure subscription with permissions to create Container Apps and ACR

---

## Repository Structure

```
market_intelligence/
├── mcp_server.py               # FastMCP entry point (stdio + HTTP modes)
├── mi_server/                  # MCP server package (config, pipeline, tools)
├── collectors/                 # Data collector modules
├── Dockerfile                  # Container image definition
├── requirements_mcp.txt        # Python dependencies for the MCP server
└── docs/
    └── Deployment.md           # This file
```

> **Important:** The server package is named `mi_server/` (not `mcp/`). The name `mcp` is reserved by the official MCP Python SDK which `fastmcp` depends on.

---

## Azure Resources (placeholders)

Replace these with your own resource names before deploying:

| Resource | Example name |
|---|---|
| Container Registry | `<YOUR_ACR_NAME>` |
| Container App | `market-intel-mcp-server` |
| Resource Group | `<YOUR_RESOURCE_GROUP>` |
| Container App Environment | `<YOUR_CONTAINER_APP_ENVIRONMENT>` |

**Live URL (after deploy):**
```
https://<YOUR_CONTAINER_APP>.<REGION>.azurecontainerapps.io
```

MCP endpoint: `/mcp`  
Health endpoint: `/health`

---

## 1. Build and Push the Docker Image

**Step 1 — Reset stale credentials (if needed)**

```bash
az logout || true
az account clear || true
rm -rf ~/.azure
```

**Step 2 — Login with device code**

```bash
az login --use-device-code \
  --scope https://management.azure.com//.default https://containerregistry.azure.net//.default
```

Open `https://microsoft.com/devicelogin` and enter the code shown.

**Step 3 — Set subscription**

```bash
az account set --subscription "<YOUR_AZURE_SUBSCRIPTION_ID>"
```

**Step 4 — Verify tokens**

```bash
az account get-access-token --resource https://management.azure.com/ --query expiresOn -o tsv
az account get-access-token --resource https://containerregistry.azure.net/ --query expiresOn -o tsv
```

Both must return an expiry timestamp.

**Step 5 — Login Docker to ACR**

```bash
TOKEN=$(az acr login -n <YOUR_ACR_NAME> --expose-token --query accessToken -o tsv)
docker login <YOUR_ACR_NAME>.azurecr.io \
  -u 00000000-0000-0000-0000-000000000000 \
  -p "$TOKEN"
```

**Step 6 — Build and push**

> **Important:** Always use `--no-cache` when rebuilding after code changes. Without it, Docker may reuse a cached layer and the running container can silently stay on the old version.

```bash
cd /path/to/market_intelligence

docker build --no-cache -t market-intel-mcp:latest .
docker tag market-intel-mcp:latest <YOUR_ACR_NAME>.azurecr.io/market-intel-mcp:latest
docker push <YOUR_ACR_NAME>.azurecr.io/market-intel-mcp:latest
```

---

## 2. Deploy the Container App

> Only needed on first deploy. For updates after a new image push, see Section 3.

```powershell
$creds = az acr credential show --name <YOUR_ACR_NAME> | ConvertFrom-Json
$password = $creds.passwords[0].value
$envId = "/subscriptions/<YOUR_AZURE_SUBSCRIPTION_ID>/resourceGroups/<YOUR_RESOURCE_GROUP>/providers/Microsoft.App/managedEnvironments/<YOUR_CONTAINER_APP_ENVIRONMENT>"

az containerapp create `
  --name market-intel-mcp-server `
  --resource-group <YOUR_RESOURCE_GROUP> `
  --environment $envId `
  --image <YOUR_ACR_NAME>.azurecr.io/market-intel-mcp:latest `
  --target-port 80 `
  --ingress external `
  --min-replicas 0 `
  --max-replicas 5 `
  --env-vars MCP_TRANSPORT=http PORT=80 `
  --registry-server <YOUR_ACR_NAME>.azurecr.io `
  --registry-username $creds.username `
  --registry-password $password
```

---

## 3. Update the Container App (After New Image Push)

After rebuilding and pushing a new image, run this from PowerShell.

> **Important:** Pushing a new image to ACR does **not** automatically update the running container. You must explicitly trigger a new revision after every push.

> **Important:** If the image tag is the same (`latest`), Azure Container Apps may detect no change and keep the old revision. Use the `DEPLOY_TS` trick below to force a new revision every time.

```powershell
az containerapp update `
  --name market-intel-mcp-server `
  --resource-group <YOUR_RESOURCE_GROUP> `
  --image <YOUR_ACR_NAME>.azurecr.io/market-intel-mcp:latest `
  --set-env-vars MCP_TRANSPORT=http PORT=80 "DEPLOY_TS=$(Get-Date -UFormat %s)"
```

### Verify the update took effect

**Step 1 — Check a new revision was created:**

```powershell
az containerapp revision list `
  -n market-intel-mcp-server `
  -g <YOUR_RESOURCE_GROUP> `
  -o table
```

**Step 2 — Confirm the new tools are live:**

```powershell
$response = Invoke-WebRequest `
  -Uri "https://<YOUR_CONTAINER_APP>.<REGION>.azurecontainerapps.io/mcp" `
  -Method POST `
  -Headers @{ "Content-Type" = "application/json"; "Accept" = "application/json, text/event-stream" } `
  -Body '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}' `
  -UseBasicParsing

$response.Content | Select-String '"name":"get_clinical_trials"'
```

---

## 4. Verify Deployment

```powershell
# Health check
Invoke-WebRequest -Uri "https://<YOUR_CONTAINER_APP>.<REGION>.azurecontainerapps.io/health" -UseBasicParsing | Select-Object StatusCode, Content

# View logs
az containerapp logs show -n market-intel-mcp-server -g <YOUR_RESOURCE_GROUP> --tail 50
```

Expected health response:
```json
{"status": "healthy", "service": "market-intelligence-mcp"}
```

---

## 5. Connect to Microsoft Foundry Agent

1. Go to your Foundry project: [https://ai.azure.com/nextgen](https://ai.azure.com/nextgen)
2. Select **Build → Create agent**
3. Under **Tools**, select **+ Add → Custom → Model Context Protocol → Create**
4. Fill in:

   | Field | Value |
   |---|---|
   | **Name** | `market_intelligence` |
   | **Type** | `sse` (Server-Sent Events over HTTP) |
   | **URL** | `https://<YOUR_CONTAINER_APP>.<REGION>.azurecontainerapps.io/mcp` |
   | **Description** | `Queries open-source medical data sources (ClinicalTrials.gov, PubMed, OpenFDA, Open Targets, CMS, DailyMed) to build a therapeutic area market intelligence report.` |
   | **Authentication** | None (or add Entra auth later) |

5. Select **Connect**

---

## 6. Available MCP Tools

| Tool | Description |
|---|---|
| `check_data_availability` | Pre-flight probe: auto-resolves config from indication + drug names, then tests each data source. Returns `resolved_config` to pass directly into `run_pipeline`. Run this first. |
| `run_pipeline` | Full 3-stage pipeline: collect → analyze → build prompt. Accepts `resolved_config` from `check_data_availability`, or inline `indication` + optional parameters. No config file needed on Azure. |
| `run_collectors` | Run specific collectors in isolation. Same parameters as `run_pipeline`. |
| `get_pipeline_status` | Report the most recent collector run statuses from local output files. |
| `load_segmentation_summary` | Extract the Executive Summary from the configured segmentation report. |
| `build_prompt` | Regenerate the AI prompt from an existing analysis JSON file. |
| `list_configs` | List available `market_config*.yaml` files (local development only). |
| `create_config` | Generate and save a `market_config_{slug}.yaml` from an indication name (local dev / one-time setup). |

---

## 7. Recommended Workflow (Azure / Agent-Driven)

No config files are needed on Azure — ephemeral container storage is wiped on restart. The agent provides therapy area knowledge inline.

### Step 1 — Pre-flight check

Call `check_data_availability` with the indication and known drug names. The server auto-resolves gene targets (via Open Targets), ICD-10 codes, MeSH terms, and search terms.

```json
check_data_availability(
  indication = "lung cancer",
  drugs = {
    "approved": [
      {"name": "osimertinib", "brand": ["Tagrisso"]},
      {"name": "pembrolizumab", "brand": ["Keytruda"]}
    ],
    "pipeline": [
      {"name": "amivantamab", "sponsor": "Johnson & Johnson"}
    ]
  }
)
```

Returns:
- `overall_available` — whether any sources have data
- `available_collectors` / `unavailable_collectors` — per-source status
- `suggestions` — why a source is unavailable and how to fix it
- `config` — **full resolved config to pass directly into `run_pipeline`**

### Step 2 — Run the pipeline

Pass the `config` from Step 1 directly as `resolved_config`:

```json
run_pipeline(
  resolved_config = <config from check_data_availability result>
)
```

### Minimal call (no pre-flight — indication only)

```json
run_pipeline(indication = "lung cancer")
run_pipeline(indication = "obesity")
```

### Full inline call (agent provides all parameters)

```json
run_pipeline(
  indication = "lung cancer",
  drugs = {
    "approved": [
      {"name": "osimertinib", "brand": ["Tagrisso"]},
      {"name": "pembrolizumab", "brand": ["Keytruda"]}
    ],
    "pipeline": [
      {"name": "amivantamab", "sponsor": "Johnson & Johnson"}
    ]
  },
  targets = [
    {"gene_symbol": "EGFR", "ensembl_id": "ENSG00000146648"},
    {"gene_symbol": "KRAS", "ensembl_id": "ENSG00000133703"}
  ],
  search_terms = {
    "pubmed": ["non-small cell lung cancer immunotherapy", "EGFR inhibitor NSCLC"],
    "clinical_trials": ["lung cancer", "NSCLC"]
  },
  icd10_codes = ["C34"],
  mesh_terms = ["Lung Neoplasms", "Carcinoma, Non-Small-Cell Lung"]
)
```

### Local development (with config file)

```json
run_pipeline(
  indication = "obesity",
  config_path = "market_config.yaml"
)
```

---

## 8. Scaling

- **Min replicas**: 0 — scales to zero when idle (no cost)
- **Max replicas**: 5
- Cold start on first request after idle period (~10–15 seconds)

To disable scale-to-zero (always warm):

```powershell
az containerapp update -n market-intel-mcp-server -g <YOUR_RESOURCE_GROUP> --min-replicas 1
```

---

## 9. Troubleshooting

### Container not starting

```powershell
az containerapp logs show -n market-intel-mcp-server -g <YOUR_RESOURCE_GROUP> --tail 100
az containerapp revision list -n market-intel-mcp-server -g <YOUR_RESOURCE_GROUP> -o table
```

### ACR pull failure

The ACR password is stored as a secret in the Container App. If it expires or rotates:

```powershell
$creds = az acr credential show --name <YOUR_ACR_NAME> | ConvertFrom-Json
$password = $creds.passwords[0].value

az containerapp registry set `
  --name market-intel-mcp-server `
  --resource-group <YOUR_RESOURCE_GROUP> `
  --server <YOUR_ACR_NAME>.azurecr.io `
  --username $creds.username `
  --password $password
```

### WSL Azure CLI: "AADSTS700082: refresh token expired"

```bash
az logout || true
az account clear || true
rm -rf ~/.azure
az login --use-device-code \
  --scope https://management.azure.com//.default https://containerregistry.azure.net//.default
```
