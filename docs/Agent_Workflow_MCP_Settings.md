# Agent Workflow and MCP Settings — Market Intelligence

## Table of Contents

1. [System Architecture](#1-system-architecture)
2. [MCP Server Configuration](#2-mcp-server-configuration)
3. [Agent Workflow](#3-agent-workflow)
4. [MCP Tools Reference](#4-mcp-tools-reference)
5. [Auto-Resolution Engine](#5-auto-resolution-engine)
6. [Data Sources](#6-data-sources)
7. [Deployment Modes](#7-deployment-modes)
8. [Example Conversations](#8-example-conversations)
9. [Troubleshooting](#9-troubleshooting)

---

## 1. System Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                   Microsoft Foundry Agent                   │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  Instructions (this document)                        │   │
│  │  - Ask for indication + approved drug names         │   │
│  │  - check_data_availability → show results            │   │
│  │  - run_pipeline(resolved_config) → return prompt    │   │
│  └───────────────────────┬─────────────────────────────┘   │
└──────────────────────────┼──────────────────────────────────┘
                           │ MCP (SSE/HTTP)
                           ▼
┌──────────────────────────────────────────────────────────────┐
│  Azure Container Apps                                         │
│  ┌────────────────────────────────────────────────────────┐  │
│  │  Market Intelligence MCP Server                         │  │
│  │  (FastMCP, HTTP transport, stateless)                   │  │
│  │                                                        │  │
│  │  ┌──────────────┐  ┌──────────────┐  ┌───────────────┐  │  │
│  │  │   Tools     │  │   Config    │  │   Pipeline   │  │  │
│  │  │  (tools.py) │  │  (config.py)│  │ (pipeline.py)│  │  │
│  │  └──────┬───────┘  └──────┬───────┘  └───────┬───────┘  │  │
│  └─────────┼─────────────────┼──────────────────┼──────────┘  │
└────────────┼─────────────────┼──────────────────┼─────────────┘
              │                 │                  │
              ▼                 ▼                  ▼
┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐
│ External APIs     │  │ Pre-seeded Data  │  │ In-Memory        │
│ (read-only)      │  │ (ICD-10, MeSH,   │  │ Aggregation      │
│                  │  │  search terms)   │  │ (no disk writes) │
│ - ClinicalTrials │  │                  │  │                  │
│ - PubMed         │  └──────────────────┘  └──────────────────┘
│ - OpenFDA        │
│ - Open Targets   │
│ - CMS            │
│ - DailyMed       │
└──────────────────┘
```

**Key design principle:** The MCP server is stateless and ephemeral. No raw data files are written to disk. All parameters are passed inline. The agent never needs to manage files or paths.

---

## 2. MCP Server Configuration

### Remote MCP Server (Foundry / Azure)

| Setting | Value |
|---|---|
| **Name** | `market_intelligence` |
| **Server URL** | `https://<YOUR_CONTAINER_APP>.<REGION>.azurecontainerapps.io/mcp` |
| **Transport** | SSE (Server-Sent Events) over HTTP |
| **Authentication** | None |
| **Health endpoint** | `https://<YOUR_CONTAINER_APP>.<REGION>.azurecontainerapps.io/health` |

### Local Development (Cursor IDE / stdio)

```json
// mcp_config.json — place in market_intelligence/ root
{
  "mcpServers": {
    "market_intelligence": {
      "command": "python",
      "args": ["mcp_server.py"],
      "cwd": "/absolute/path/to/market_intelligence"
    }
  }
}
```

The local server uses stdio transport. When `MCP_TRANSPORT=http` is set, it switches to HTTP/SSE mode for Azure deployment.

---

## 3. Agent Workflow

### The Two-Step Pattern

The entire agent workflow is reduced to two steps. The server handles all complexity internally.

```
┌─────────────────────────────────────────────────────────────┐
│  STEP 1: check_data_availability                            │
│                                                             │
│  Agent provides:                                            │
│    indication       = "non-small cell lung cancer"         │
│    drugs.approved[] = [{"name": "pembrolizumab"},           │
│                        {"name": "nivolumab"}]              │
│                                                             │
│  Server auto-resolves:                                      │
│    targets       ← Open Targets disease-target associations │
│    ensembl_ids  ← Open Targets (correct IDs, not symbols)  │
│    icd10_codes  ← Pre-seeded lookup by indication slug     │
│    mesh_terms   ← Pre-seeded lookup by indication slug     │
│    search_terms ← Auto-generated from indication name       │
│                                                             │
│  Returns:                                                  │
│    - availability results per source                        │
│    - full resolved_config (pass directly to run_pipeline)  │
│    - warnings and suggestions                              │
└────────────────────┬────────────────────────────────────────┘
                     │
                     │ show results → user confirms
                     ▼
┌─────────────────────────────────────────────────────────────┐
│  STEP 2: run_pipeline(resolved_config=config)               │
│                                                             │
│  Agent provides:                                            │
│    resolved_config = result["config"]  ← from Step 1        │
│                                                             │
│  Server runs:                                               │
│    Stage 1: Collect (all available sources, in-memory)       │
│    Stage 2: Analyze (aggregate and structure data)          │
│    Stage 3: Prompt (build AI narrative Markdown)           │
│                                                             │
│  Returns:                                                  │
│    - analysis JSON (aggregated data)                        │
│    - prompt (AI narrative — main output)                   │
│    - collector_statuses (per-source success/failure)        │
└─────────────────────────────────────────────────────────────┘
```

### What the Agent Needs from the User

Only two pieces of information are required:

1. **indication** — the disease or therapeutic area
   - Examples: `"HIV"`, `"non-small cell lung cancer"`, `"obesity"`, `"Alzheimer disease"`

2. **drugs.approved** — list of generic approved drug names
   - Examples: `[{"name": "pembrolizumab"}]`, `[{"name": "dolutegravir", "brand": ["Tivicay"]}]`
   - Brand names are optional
   - If the user doesn't provide drugs, the agent can use domain knowledge to suggest common drugs for that indication

### What the Server Auto-Resolution Handles

Everything else is resolved automatically:

| Field | Resolution source | Notes |
|---|---|---|
| `ensembl_ids` | Open Targets Platform | Correct Ensembl IDs (not unstable gene symbols) |
| `icd10_codes` | Pre-seeded lookup table | Covers 12 common indications; returns `UNDETERMINED` for unknown |
| `mesh_terms` | Pre-seeded lookup table | Medical subject headings for PubMed search |
| `search_terms.pubmed` | Pre-seeded + indication name | Optimized search strings |
| `search_terms.clinical_trials` | Pre-seeded + indication name | ClinicalTrials.gov query terms |
| `targets` | Open Targets Platform | Top associated gene targets ranked by score |

---

## 4. MCP Tools Reference

### check_data_availability

**When to use:** Step 1 — always run this first before `run_pipeline`.

```python
check_data_availability(
    indication="non-small cell lung cancer",
    drugs={
        "approved": [
            {"name": "pembrolizumab", "brand": ["Keytruda"]},
            {"name": "nivolumab", "brand": ["Opdivo"]}
        ]
    },
    collectors=None,  # probes all 6 sources; or ["clinicaltrials", "pubmed", ...]
    config_path=None   # local dev only — not used on Azure
)
```

**Returns:**

```python
{
  "indication": "Non-Small Cell Lung Cancer",
  "overall_available": True,
  "config": { ... },       # ← pass this to run_pipeline
  "available_collectors": [
    {"collector": "clinicaltrials", "available": True, "message": "..."},
    {"collector": "pubmed", "available": True, "message": "..."},
    {"collector": "openfda", "available": True, "message": "..."},
    {"collector": "opentargets", "available": True, "message": "..."},
    {"collector": "dailymed", "available": True, "message": "..."}
  ],
  "unavailable_collectors": [
    {"collector": "cms", "available": False, "message": "..."}
  ],
  "error_collectors": [],
  "warnings": [],          # e.g., Open Targets API warnings
  "suggestions": [
    "[cms] CMS Medicare Part D only covers outpatient drugs..."
  ],
  "summary": "5 of 6 sources available for 'Non-Small Cell Lung Cancer'.",
  "message": "Availability check complete for 'Non-Small Cell Lung Cancer': 5/6 sources available."
}
```

**Decision rule:** If `overall_available` is `False` or fewer than 3 sources are available, inform the user and ask if they want to proceed anyway.

---

### run_pipeline

**When to use:** Step 2 — after user confirms the availability check results.

**Simplest form (using resolved_config from Step 1):**

```python
run_pipeline(resolved_config=availability_result["config"])
```

**Full parameter form (without using resolved_config):**

```python
run_pipeline(
    indication="non-small cell lung cancer",
    drugs={
        "approved": [{"name": "pembrolizumab"}, {"name": "nivolumab"}],
        "pipeline": [{"name": "sunvozertinib", "sponsor": "Dizal"}]
    },
    targets=[
        {"gene_symbol": "EGFR", "ensembl_id": "ENSG00000146648"},
        {"gene_symbol": "PD-L1", "ensembl_id": "ENSG00000188389"}
    ],
    search_terms={
        "pubmed": ["NSCLC immunotherapy", "EGFR inhibitor resistance"],
        "clinical_trials": ["non-small cell lung cancer", "NSCLC"]
    },
    icd10_codes=["C34"],
    mesh_terms=["Carcinoma, Non-Small-Cell Lung"],
    collectors_only=False,  # True = stop after Stage 1 (collectors)
    config_path=None,       # local dev only
    output_dir=None         # ignored on Azure
)
```

**Returns:**

```python
{
  "stage": "full",         # or "collectors" if collectors_only=True
  "indication": "Non-Small Cell Lung Cancer",
  "analysis": {
    # Aggregated data from all collectors
    "clinicaltrials": { ... },
    "pubmed": { ... },
    "openfda": { ... },
    "opentargets": { ... },
    "dailymed": { ... }
  },
  "prompt": "## Market Intelligence Report: Non-Small Cell Lung Cancer...\n\n[Full AI narrative prompt]",
  "collector_statuses": {
    "clinicaltrials": "success",
    "pubmed": "success",
    "openfda": "success",
    "opentargets": "success",
    "cms": "unavailable",
    "dailymed": "success"
  }
}
```

**Three stages:**

1. **Collect** — queries all enabled sources in-memory (no disk writes)
2. **Analyze** — aggregates raw data into structured analysis dict
3. **Prompt** — builds the AI narrative Markdown using the prompt template

---

### run_collectors

**When to use:** Optional — to re-run specific sources without going through the full pipeline.

```python
run_collectors(
    resolved_config=availability_result["config"],
    collectors=["clinicaltrials", "pubmed"],  # subset; None = all
    config_path=None,
    output_dir=None
)
```

---

### load_segmentation_summary

**When to use:** Optional — to cross-reference results with an existing segmentation report.

```python
load_segmentation_summary(config_path=None)  # reads from market_config.yaml
```

Returns the `## Executive Summary` section of the configured segmentation report as raw text, which is then injected into the AI narrative prompt.

---

## 5. Auto-Resolution Engine

The auto-resolution engine eliminates the need for the agent to manually assemble complex configurations.

### Resolution Flow

```
indication + drugs.approved
        │
        ▼
┌─────────────────────────────────────────────────────────────┐
│  resolve_config_from_indication_and_drugs()                  │
│  (config.py)                                                │
│                                                             │
│  1. Slugify indication → match against _COMMON_ICD10_MESH  │
│                                                             │
│  2. Pre-seeded data (if known indication):                 │
│     - ICD-10 codes from lookup                             │
│     - MeSH terms from lookup                               │
│     - Search terms from lookup                             │
│                                                             │
│  3. Open Targets API call:                                 │
│     a. Search for disease EFO ID                           │
│     b. Query associated targets ranked by score            │
│     c. Return top 10 targets with Ensembl IDs              │
│                                                             │
│  4. Assemble full config dict                             │
└─────────────────────────────────────────────────────────────┘
```

### Pre-Seeded Indications

The following 12 indications have pre-seeded ICD-10 codes, MeSH terms, and search terms:

| Indication | ICD-10 | MeSH Terms |
|---|---|---|
| Obesity | E66 | Obesity, Anti-Obesity Agents, Weight Loss |
| Lung Cancer | C34 | Lung Neoplasms, Carcinoma, Non-Small-Cell Lung, Carcinoma, Small Cell |
| Breast Cancer | C50 | Breast Neoplasms, Triple Negative Breast Neoplasms |
| Colorectal Cancer | C18-C20 | Colorectal Neoplasms |
| Psoriatic Arthritis | L40.5, M07 | Arthritis, Psoriatic |
| Rheumatoid Arthritis | M05, M06 | Arthritis, Rheumatoid |
| Multiple Sclerosis | G35 | Multiple Sclerosis |
| Parkinson Disease | G20 | Parkinson Disease |
| Alzheimer Disease | G30 | Alzheimer Disease |
| Type 2 Diabetes | E11 | Diabetes Mellitus, Type 2 |
| Non-Small Cell Lung Cancer | C34 | Carcinoma, Non-Small-Cell Lung |

For unknown indications, the server falls back to using the indication name as the search term and returns `UNDETERMINED` for the ICD-10 code.

### Open Targets Target Resolution

Gene targets are resolved via the Open Targets GraphQL API:

```graphql
query DiseaseTargets($disease: String!) {
  disease(efoId: $disease) {
    associatedTargets(page: {index: 0, size: 50}) {
      rows {
        target { id approvedSymbol approvedName }
        score
      }
    }
  }
}
```

Targets are returned with:
- `ensembl_id` — stable Ensembl gene ID (not a gene symbol)
- `gene_symbol` — human-readable symbol (for display only)
- `score` — disease-target association strength

The agent should **never** hard-code Ensembl IDs. Always use those returned by `check_data_availability`.

---

## 6. Data Sources

### ClinicalTrials.gov

- **What:** Global clinical trial registry covering all phases and intervention types
- **API:** `https://clinicaltrials.gov/api/v2/studies`
- **Parameters used:** `query.cond` (condition), `pageSize`, `filter.advanced`
- **Coverage:** Global — no US bias
- **Expected availability:** Almost always available for any named indication
- **Common gaps:** Very rare diseases may return no trials

### PubMed / NCBI

- **What:** Biomedical literature database
- **Search method:** MeSH terms and keyword search strings
- **Coverage:** Global scientific literature
- **Expected availability:** Almost always available
- **Common gaps:** Very recent drugs or very rare conditions may have limited publications

### OpenFDA FAERS

- **What:** FDA Adverse Event Reporting System — post-market safety data
- **API:** `https://api.fda.gov/drug/ufldc.json`
- **Coverage:** US FDA-approved drugs only
- **Expected availability:** Available for any FDA-approved drug
- **Common gaps:** Non-US drugs, generic drugs with no NDA, drugs approved before 2004 (limited FAERS data)
- **Note:** FAERS reports are voluntary — underreporting is expected

### Open Targets Platform

- **What:** Disease-target associations with evidence scores
- **API:** `https://api.platform.opentargets.org/api/v4/graphql`
- **Coverage:** Curated disease-target associations from multiple sources
- **Expected availability:** Available for any indication with an EFO ID
- **Common gaps:** Very rare diseases, novel targets not yet in the database
- **Important:** Requires correct EFO IDs — the server resolves these automatically

### CMS Medicare Part D

- **What:** US outpatient drug spending and utilization
- **API:** `https://data.cms.gov/developer/api` (public API)
- **Coverage:** US Medicare Part D outpatient drugs only
- **Expected availability:** Available for drugs commonly prescribed to Medicare beneficiaries
- **Common gaps:**
  - Hospital-administered drugs (e.g., oncology infusions)
  - Drugs primarily used in younger populations
  - Non-US drugs
  - Generic drugs with no distinct Part D spending record
- **Note:** This is an expected gap for oncology, HIV, and many specialty drugs

### DailyMed

- **What:** US FDA-structured drug labels
- **API:** `https://dailymed.nlm.nih.gov/dailymed/services`
- **Coverage:** US FDA-registered drug labels only
- **Expected availability:** Available for any FDA-approved drug
- **Common gaps:** Non-US drugs, drugs without a US label

---

## 7. Deployment Modes

### Azure Container Apps (Production)

The server runs as an ephemeral stateless container with `MCP_TRANSPORT=http`.

```
MCP_TRANSPORT=http
PORT=80
HOST=0.0.0.0
```

No filesystem access. All parameters passed inline. Raw data not persisted.

### Local Development (Cursor IDE)

The server runs with stdio transport, configured via `mcp_config.json`.

```
MCP_TRANSPORT=stdio  (default)
```

Local mode can optionally read from `market_config.yaml` files on disk. Output can be written to the local `output/` directory.

### Local Development (Manual)

```bash
cd market_intelligence
python mcp_server.py
# or with explicit transport:
MCP_TRANSPORT=stdio python mcp_server.py
```

---

## 8. Example Conversations

### Example 1: Obesity / GLP-1 Agonists

```
User: I'd like a market intelligence report for obesity

Assistant: Great choice. Here's what I've put together for Obesity:

- Indication: Obesity
- Approved drugs: semaglutide, liraglutide, tirzepatide
  (I'm including the main GLP-1 / GIP agonists — let me know if you'd adjust the list)

Running the data availability check now...

✅ ClinicalTrials.gov: trials found
✅ PubMed: publications found
✅ OpenFDA: FAERS reports available
✅ Open Targets: targets found (GLP1R, GIPR, GCGR, etc.)
✅ DailyMed: labels found
⚠️ CMS: may be partially available (weight-loss drugs have variable Medicare coverage)

5 of 6 sources available. Ready to run the full pipeline?

User: Yes please

Assistant: Running the full pipeline...

---

## Market Intelligence Report: Obesity

### Executive Summary
[Key findings from clinical trials, publications, adverse events, and target data]

### Generated AI Narrative Prompt
## Market Intelligence Report: Obesity

### Disease Overview
Obesity (E66) is a chronic, relapsing disease characterized by excessive adiposity...
[Full prompt]

### Data Coverage
| Source | Status | Notes |
|---|---|---|
| ClinicalTrials.gov | ✅ Available | X trials |
| PubMed | ✅ Available | X publications |
| OpenFDA | ✅ Available | X FAERS reports |
| Open Targets | ✅ Available | X targets |
| DailyMed | ✅ Available | X labels |
| CMS Medicare Part D | ⚠️ Partial | Weight-loss drugs have variable Part D coverage |

---
```

### Example 2: HIV

```
User: What does the market landscape for HIV look like?

Assistant: I'll put together a comprehensive HIV market intelligence report. Based on the disease area, here's what I'm working with:

- Indication: HIV (Human Immunodeficiency Virus Infection)
- Approved drugs: bictegravir, dolutegravir, tenofovir, rilpivirine, cabotegravir

Running the availability check...

✅ ClinicalTrials.gov: trials found
✅ PubMed: publications found
✅ OpenFDA: FAERS reports available
✅ Open Targets: targets found (CCR5, CD4, etc.)
✅ DailyMed: labels found
⚠️ CMS: unavailable (many HIV drugs are dispensed through ADAP and other programs rather than Medicare Part D)

5 of 6 sources available. Ready to proceed?

User: Yes

Assistant: [Pipeline runs]

---

## Market Intelligence Report: HIV

### Executive Summary
[Key findings]
### Generated AI Narrative Prompt
[Full prompt]
### Data Coverage
[Table]
---
```

---

## 9. Troubleshooting

### MCP connection fails

**Symptom:** Foundry agent reports it cannot connect to the MCP server.

**Diagnosis:**
1. Check health endpoint: `https://<YOUR_CONTAINER_APP>.<REGION>.azurecontainerapps.io/health`
2. Should return: `{"status": "healthy", "service": "market-intelligence-mcp"}`

**If health check fails:** The Azure container may have scaled down or crashed. Restart the container and verify the `MCP_TRANSPORT=http` environment variable is set.

---

### Fewer than 3 sources available

**Symptom:** `check_data_availability` returns `overall_available: False` or fewer than 3 `available_collectors`.

**Common causes:**
- The drug is not FDA-approved → OpenFDA, DailyMed, CMS all unavailable (expected)
- The indication is very rare → Open Targets may have no targets
- Network timeout → transient failure on one or more APIs

**Action:** Inform the user, show which sources are available and which are not, and ask if they want to proceed.

---

### Open Targets returns no targets

**Symptom:** Open Targets collector shows `available: False` or returns an empty target list.

**Common causes:**
- The indication name doesn't match an EFO ID in Open Targets
- The disease is too rare to have curated associations
- Open Targets API returned an error

**Action:** The agent should note this in the output and suggest proceeding without Open Targets data, or trying a more specific disease name.

---

### CMS is always unavailable for oncology drugs

**Symptom:** CMS is unavailable for lung cancer, breast cancer, etc.

**Explanation:** This is expected behavior. CMS Medicare Part D covers outpatient drug spending. Hospital-administered oncology drugs ( infusions, injectable biologics) are covered under Medicare Part B, not Part D. The `suggestions` field in the `check_data_availability` result explains this.

---

### run_pipeline returns sparse or empty data

**Action:**
1. Run `check_data_availability` first to confirm which sources have data
2. Check `collector_statuses` in the pipeline result — any source showing `error` instead of `success` should be investigated
3. For better Open Targets results, ensure the indication name is specific (e.g., "non-small cell lung cancer" rather than "lung cancer")
4. For better PubMed results, consider whether the search terms are appropriate — the server auto-generates these, but domain knowledge can improve them

---

### Agent skips the confirmation step

**Symptom:** The agent calls `run_pipeline` without showing availability results or asking for confirmation.

**Fix:** Review the Instructions in Foundry — specifically Step 3 (ask for confirmation before running the pipeline). The instruction `Do not proceed without explicit user confirmation` must be present and the agent must be following it.

---

## Appendix: MCP Tools Quick Reference

| Tool | Required params | Optional params | Returns |
|---|---|---|---|
| `check_data_availability` | `indication`, `drugs` | `collectors`, `config_path` | Availability + resolved config |
| `run_pipeline` | none (use `resolved_config`) | `indication`, `drugs`, `resolved_config`, `collectors_only`, etc. | Analysis + AI prompt |
| `run_collectors` | `collectors` or `resolved_config` | same as above | Collector status summaries |
| `load_segmentation_summary` | none | `config_path` | Segmentation report executive summary |
| `build_prompt` | `analysis_json_path` | `config_path`, `segmentation_summary` | Regenerated prompt text |
| `list_configs` | none | none | Available config files |
| `get_pipeline_status` | none | none | Last run status summary |