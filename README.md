# Market Intelligence MCP

An MCP (Model Context Protocol) server that lets AI agents gather **therapeutic-area market intelligence** from public medical and pharmaceutical APIs — without wiring six different data sources by hand.

Give it an indication (for example `obesity` or `lung cancer`) and optional drug names. It resolves the rest, checks which sources have data, and returns structured findings or a ready-to-use narrative prompt.

---

## What it is

A **FastMCP** server that wraps six open data sources behind one tool interface. Agents (Cursor, Microsoft Foundry, or any MCP client) can:

- Probe which sources can answer for a given disease and drug set
- Pull trials, literature, safety, targets, spending, and labels in a consistent shape
- Run an end-to-end pipeline that produces analysis plus a Markdown narrative prompt

It runs **locally** over stdio (Cursor IDE) or **hosted** over HTTP/SSE (for example Azure Container Apps).

---

## What it can do

| Capability | Details |
|---|---|
| **Pre-flight availability check** | See which of the 6 sources have data before spending time on full collection |
| **Auto-config resolution** | From indication + drug names, fill in gene targets (Ensembl IDs), ICD-10, MeSH, and search terms |
| **Full pipeline** | Collect → analyze → build a narrative prompt in one call |
| **Per-source queries** | Call ClinicalTrials.gov, PubMed, OpenFDA, Open Targets, CMS, or DailyMed individually |
| **Local or remote** | stdio for IDE use; `MCP_TRANSPORT=http` for cloud agents |

**Typical agent flow**

1. `check_data_availability(indication="lung cancer", drugs=...)` → resolved config + which sources work  
2. Either `run_pipeline(resolved_config=...)` **or** call per-source tools and let the agent synthesize a report  

---

## Data sources

| Source | Content | Coverage |
|--------|---------|----------|
| ClinicalTrials.gov | Trials, phases, sponsors | Global |
| PubMed | Publications and trends | Global literature |
| OpenFDA FAERS | Adverse event reports | US FDA-approved drugs |
| Open Targets | Disease–gene target associations | Curated (EFO diseases) |
| CMS Medicare Part D | Outpatient drug spending | US Medicare Part D |
| DailyMed | Drug labels | US FDA labels |

OpenFDA, CMS, and DailyMed are US-focused. CMS often has no data for hospital-administered or specialty drugs.

---

## Quick start (local)

```bash
pip install -r requirements_mcp.txt
python mcp_server.py
```

Default transport is **stdio** (for Cursor / local MCP clients).

### Cursor MCP settings

Point Cursor at this folder (use an absolute path):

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

A copy of this config lives in `mcp_config.json`.

### Example config

`market_config.yaml` is a sample therapy-area config (obesity / GLP-1). For cloud use you usually pass `indication` and drugs inline — no local file required.

---

## MCP tools

| Tool | Purpose |
|------|---------|
| `check_data_availability` | Pre-flight probe + auto-resolved config (start here) |
| `run_pipeline` | Full collect → analyze → narrative prompt |
| `run_collectors` | Run selected collectors only |
| `get_clinical_trials` | ClinicalTrials.gov |
| `get_publications` | PubMed |
| `get_adverse_events` | OpenFDA FAERS |
| `get_gene_targets` | Open Targets |
| `get_drug_spending` | CMS Medicare Part D |
| `get_drug_labels` | DailyMed |
| `build_prompt` | Rebuild prompt from saved analysis (local) |
| `load_segmentation_summary` | Load a segmentation report summary (local) |
| `list_configs` / `create_config` | Manage YAML configs (local) |
| `get_pipeline_status` | Last run status (local) |

---

## Project structure

```
market_intelligence/
├── mcp_server.py              # FastMCP entry (stdio / HTTP)
├── mcp_config.json            # Cursor MCP config example
├── market_config.yaml         # Example indication + drugs config
├── market_intelligence.py     # CLI pipeline orchestration
├── analyze_market_data.py     # Analysis aggregation
├── market_prompt_template.py  # Narrative prompt template
├── requirements_mcp.txt       # MCP server dependencies
├── requirements.txt           # Core / CLI dependencies
│
├── mi_server/
│   ├── tools.py               # MCP tool implementations
│   ├── config.py              # Config load + auto-resolution
│   └── pipeline.py            # Collectors, probe, analyze, prompt
│
├── collectors/                # One module per data source
└── docs/
    ├── Project_Showcase.md
    ├── Agent_Workflow_MCP_Settings.md
    ├── Foundry_Agent_Setup.md
    └── Deployment.md
```

---

## Deployment

For HTTP/SSE (cloud agents), set:

```bash
MCP_TRANSPORT=http
PORT=80   # optional; default 80
```

See `docs/Deployment.md` for Azure Container Apps setup (placeholders only — no real subscription or hostnames).

---

## More documentation

| Topic | File |
|-------|------|
| Project overview / showcase | `docs/Project_Showcase.md` |
| Agent workflow & tool details | `docs/Agent_Workflow_MCP_Settings.md` |
| Microsoft Foundry agent setup | `docs/Foundry_Agent_Setup.md` |
| Azure deployment | `docs/Deployment.md` |
