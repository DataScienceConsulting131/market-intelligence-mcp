# Market Intelligence MCP

---

## Project Overview

### Purpose of the project

Build an **MCP (Model Context Protocol) server** that lets AI agents gather **therapeutic-area market intelligence** from public medical and pharmaceutical APIs in one place.

The project wraps six open data sources behind a consistent tool interface so agents can:

- Check which sources have data for a given disease and drug set
- Pull structured facts (trials, publications, safety, targets, spending, labels)
- Run an end-to-end pipeline that produces analysis and a ready-to-use narrative prompt

It supports both **local use** (Cursor IDE, stdio) and **hosted deployment** (Azure Container Apps, HTTP/SSE) for agents such as Microsoft Foundry.

### Problem being solved

Market intelligence for a therapy area usually means working across **many separate APIs**, each with different query rules, identifiers, and response shapes. Analysts and agents must also assemble supporting metadata by hand—**ICD-10 codes**, **MeSH terms**, **Ensembl gene IDs**, and **search strings**—before queries return useful results.

Without a unified layer, this leads to:

- Repeated manual setup for every new indication or drug list
- Large, inconsistent raw API payloads that are hard for LLMs to use
- No clear view of which sources actually have data before running expensive calls

### Expected outcome

When an agent (or user via an agent) provides an **indication** and optional **drug names**, the system should deliver:

1. **A resolved configuration** — targets, codes, and search terms filled in automatically where possible  
2. **Source-level availability** — which of the six APIs can answer for that scenario, with plain reasons when one cannot  
3. **Structured market data** — aggregated trial, literature, safety, target, spending, and label information  
4. **A market intelligence narrative** — either a synthesized report (per-source workflow) or a Markdown prompt from the full pipeline, suitable for further analysis or presentation  

The outcome is faster, more consistent therapeutic-area research: **one MCP connection** instead of six ad hoc integrations, with less configuration work for the agent and clearer limits on US-only or partial data sources.

---

## What It Does

- Accepts an **indication** and optional **approved drug names**
- **Auto-resolves** gene targets (Open Targets), ICD-10, MeSH, and search terms
- **Probes** each source before full collection (`check_data_availability`)
- Returns either a **full pipeline** (collect → analyze → narrative prompt) or **per-source** results via dedicated tools

---

## Architecture

```
MCP Client (Cursor / Foundry)
        │  stdio or HTTP/SSE
        ▼
mcp_server.py  →  mi_server/tools.py
              →  mi_server/config.py      (auto-resolution)
              →  mi_server/pipeline.py   (collectors, analyze, prompt)
        │
        ▼
collectors/  →  ClinicalTrials.gov, PubMed, OpenFDA, Open Targets, CMS, DailyMed
```

**3-stage pipeline** (when using `run_pipeline`):

1. **Collect** — query enabled sources in memory  
2. **Analyze** — aggregate via `analyze_market_data.py`  
3. **Prompt** — build Markdown narrative via `market_prompt_template.py`

---

## Workflows

### Pipeline mode (2 steps)

1. `check_data_availability` — probe sources, return `config`  
2. `run_pipeline(resolved_config=...)` — collect, analyze, prompt  

### Per-source mode

1. `check_data_availability` — see which sources have data  
2. Call individual tools for each available source (`get_clinical_trials`, `get_publications`, etc.)  
3. Client agent synthesizes the final report  

---

## Data Sources

| Source | Content | Coverage |
|--------|---------|----------|
| ClinicalTrials.gov | Trials, phases, sponsors | Global |
| PubMed | Publications, trends | Global literature |
| OpenFDA FAERS | Adverse events | US FDA-approved drugs |
| Open Targets | Disease–target associations | Curated (EFO diseases) |
| CMS Medicare Part D | Outpatient spending | US Medicare Part D |
| DailyMed | Drug labels | US FDA labels |

OpenFDA, CMS, and DailyMed are US-focused; CMS often has no data for hospital-administered or specialty drugs.

---

## MCP Tools

| Tool | Purpose |
|------|---------|
| `check_data_availability` | Pre-flight probe + resolved config |
| `run_pipeline` | Full collect → analyze → prompt |
| `run_collectors` | Run selected collectors only |
| `get_clinical_trials` | ClinicalTrials.gov data |
| `get_publications` | PubMed data |
| `get_adverse_events` | OpenFDA FAERS data |
| `get_gene_targets` | Open Targets data |
| `get_drug_spending` | CMS Part D data |
| `get_drug_labels` | DailyMed data |
| `build_prompt` | Regenerate prompt from saved analysis (local) |
| `load_segmentation_summary` | Load segmentation report summary |
| `list_configs` | List config YAML files (local) |
| `create_config` | Generate config from indication (local) |
| `get_pipeline_status` | Last run status (local) |

---

## Auto-Resolution

From `indication` + `drugs.approved`, `mi_server/config.py` builds the full config:

- **ICD-10 / MeSH / search terms** — pre-seeded for 12 common indications; fallback uses indication name  
- **Gene targets** — Open Targets GraphQL (EFO disease + top targets with Ensembl IDs)  

Agents should use Ensembl IDs from `check_data_availability`, not hard-coded symbols.

---

## Project Structure

```
market-intelligence-mcp/
└── market_intelligence/
    ├── mcp_server.py              # FastMCP entry (stdio / HTTP)
    ├── mcp_config.json            # Cursor MCP config example
    ├── market_config.yaml         # Example indication + drugs config
    ├── market_intelligence.py     # CLI pipeline orchestration
    ├── analyze_market_data.py     # Analysis aggregation
    ├── market_prompt_template.py  # Narrative prompt template
    ├── requirements_mcp.txt
    │
    ├── mi_server/
    │   ├── tools.py               # MCP tool implementations
    │   ├── config.py              # Config load + auto-resolution
    │   └── pipeline.py            # Collectors, probe, analyze, prompt
    │
    ├── collectors/
    │   ├── base_collector.py
    │   ├── clinicaltrials_collector.py
    │   ├── pubmed_collector.py
    │   ├── openfda_collector.py
    │   ├── opentargets_collector.py
    │   ├── cms_collector.py
    │   └── dailymed_collector.py
    │
    └── docs/
        ├── Project_Showcase.md
        ├── Agent_Workflow_MCP_Settings.md
        ├── Foundry_Agent_Setup.md
        └── Deployment.md
```

---

## Tech Stack

- **Python** + **FastMCP**
- **Transport:** stdio (local) · HTTP/SSE (Azure Container Apps)
- **Hosting:** Azure Container Apps (optional; see `Deployment.md`)

---

## Quick Start (Local)

```bash
cd market_intelligence
pip install -r requirements_mcp.txt
python mcp_server.py
```

Cursor MCP settings example:

```json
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

Set `MCP_TRANSPORT=http` for HTTP mode (Azure). Default is stdio.

---

## More Documentation

| Topic | File |
|-------|------|
| Agent workflow & tool details | `Agent_Workflow_MCP_Settings.md` |
| Microsoft Foundry agent setup | `Foundry_Agent_Setup.md` |
| Azure deployment | `Deployment.md` |
| Quick reference | `../README.md` (project root of this package) |
