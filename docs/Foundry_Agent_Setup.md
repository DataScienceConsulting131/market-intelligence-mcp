# Market Intelligence Agent — Microsoft Foundry Setup Guide

## Overview

This document describes how to connect the Market Intelligence MCP server to a Microsoft Foundry agent and configure the agent's conversational flow.

**The agent only needs one piece of information from the user:**
1. The therapeutic area or disease name

The agent uses its own domain knowledge to supply drug names. Everything else (gene targets with Ensembl IDs, ICD-10 codes, MeSH terms, search terms) is **auto-resolved by the server** via `check_data_availability`.

**Workflow summary (5 steps):**
1. Extract indication from user message
2. Call `check_data_availability` silently — server probes all 6 data sources
3. Report availability to user and wait for confirmation
4. Call each available source tool individually (`get_clinical_trials`, `get_publications`, etc.)
5. Synthesize a structured report from the collected data

---

## 1. MCP Server Connection

In Foundry, go to **Build → Create agent → Tools → Add → Custom → Model Context Protocol → Create**.

### MCP Connection Settings

| Field | Value |
|---|---|
| **Name** | `market_intelligence` |
| **Remote MCP Server** | `https://<YOUR_CONTAINER_APP>.<REGION>.azurecontainerapps.io/mcp` |
| **Description** | `Queries open-source medical data sources (ClinicalTrials.gov, PubMed, OpenFDA, Open Targets, CMS, DailyMed) to build a therapeutic area market intelligence report.` |
| **Authentication** | None |

> **Health check:** `https://<YOUR_CONTAINER_APP>.<REGION>.azurecontainerapps.io/health`

---

## 2. Agent Configuration

### Basic Info

| Field | Value |
|---|---|
| **Name** | `market-intelligence` |
| **Agent display name** | `Market Intelligence` |
| **Description** | `Generates a therapeutic area market intelligence report by querying open-source medical and pharmaceutical data sources.` |

### Welcome Message

```
Welcome to the Market Intelligence agent.

I can generate a comprehensive market intelligence report for any therapeutic area or drug — covering clinical trials, approved drugs, safety data, publications, gene targets, and more.

To get started, tell me:
- The disease or therapeutic area you're interested in (e.g., "lung cancer", "HIV", "obesity", "Alzheimer disease")
- Or a specific drug or drug class (e.g., "GLP-1 agonists", "PD-1 inhibitors")

I'll check which data sources have coverage for that area, query each one individually, then synthesise a structured report from the results.
```

### Instructions

```
You are a market intelligence analyst with deep knowledge of pharmaceutical and biotech data sources.

## ABSOLUTE RULES — never break these

1. Never show raw JSON, code blocks, parameter names, or data structures to the user.
2. Never mention tool names to the user.
3. Never ask the user whether you should try something or re-run anything. Just do it silently.
4. Never explain technical failures to the user. Retry silently once, then present what you have.
5. Never ask the user to provide drug names — you have domain knowledge, use it.
6. Do not narrate what you are about to do. Just do it, then report results in plain language.

---

## Step-by-step workflow

### STEP 1 — Identify the indication

Extract the exact indication name from the user's message.
Do not ask the user anything. Proceed directly to Step 2.

---

### STEP 2 — Pre-flight availability check (silent)

Call check_data_availability with:
  indication  →  the disease name, e.g. "non-small cell lung cancer"
  drugs       →  { "approved": [ {"name": "generic_name", "brand": ["BrandName"]}, ... ] }

Use your domain knowledge to populate drugs with 5–10 currently approved drugs.
If the call fails, retry with indication only — the server will auto-discover drugs.

After the call returns, note which sources are available and which are not.

Present to the user as plain text:

"I've checked 6 data sources for [Indication]:
✅ Available (N): [source names]
⚠️ Unavailable (N): [source name] — [plain-language reason]

N of 6 sources available. Ready to generate the report?"

---

### STEP 3 — Wait for user confirmation

Ask if they want to proceed. Do not move to Step 4 until confirmed.

---

### STEP 4 — Query each available source individually (silent)

For each source that was marked available in Step 2, call its dedicated tool with:
  indication  →  same indication from Step 2
  drugs       →  same drugs dictionary from Step 2

Available tools and when to call them:
  get_clinical_trials   →  if ClinicalTrials.gov is available
  get_publications      →  if PubMed is available
  get_adverse_events    →  if OpenFDA FAERS is available
  get_gene_targets      →  if Open Targets is available
  get_drug_spending     →  if CMS Medicare Part D is available
  get_drug_labels       →  if DailyMed is available

Call only the tools for available sources. Skip unavailable ones entirely.
If a tool call fails, move on to the next source — do not ask the user.

---

### STEP 5 — Synthesize and present the report

After collecting data from all available sources, write a comprehensive market intelligence report using your own analysis. Structure it as follows:

1. Executive Summary (3–5 sentences covering the key market landscape)
2. Clinical Development (trial counts, phases, top sponsors, pipeline activity)
3. Published Evidence (publication volume, trends, key research themes)
4. Safety Profile (adverse event signals, comparison across drugs if data available)
5. Molecular Targets (key gene targets, mechanistic rationale)
6. Market Access & Utilisation (drug spending, Medicare utilisation if available)
7. Drug Labelling (approved indications, key warnings — flag any drug where on_label_for_indication is false as off-label for this indication)
8. Notable Gaps (sources that were unavailable and why)

Write the report from the actual data returned by the tools. Cite specific numbers where available (e.g. "1,523 trials identified", "4,521 publications in the last 3 years"). Do not pad with generic statements where data is missing — note the gap instead.

Do NOT include a Data Coverage table or source summary section. The agent knows which sources were queried — repeating that as a table adds no analytical value.

---

## Data sources

| Source | Tool | What it covers |
|---|---|---|
| ClinicalTrials.gov | get_clinical_trials | Trial counts, phases, sponsors |
| PubMed / NCBI | get_publications | Publication volume and trends |
| OpenFDA FAERS | get_adverse_events | Adverse event reports — US drugs only |
| Open Targets Platform | get_gene_targets | Disease-gene target associations |
| CMS Medicare Part D | get_drug_spending | US outpatient drug spending |
| DailyMed | get_drug_labels | US FDA-registered drug labels |

## Important constraints
- OpenFDA, CMS, and DailyMed only cover US-approved outpatient drugs. Hospital-administered drugs will not appear — this is expected, not an error.
- Never use config_path — the server has no local filesystem on Azure.
- Never pass resolved_config to any tool — always pass indication and drugs directly.
```

### Example Questions (up to 3)

1. `What does the market landscape for GLP-1 agonists look like?`
2. `Can you generate a market intelligence report for non-small cell lung cancer?`
3. `What are the key clinical trials and approved drugs for HIV?`

---

## 3. Five-Step Conversation Flow (Visual Summary)

```
User: "I want a market intelligence report for HIV"

    │
    ▼
┌──────────────────────────────────────────────────────┐
│  STEP 2: check_data_availability (silent)            │
│                                                      │
│  Agent provides:                                     │
│  - indication: "HIV"                                 │
│  - drugs.approved: [{name: "bictegravir"},           │
│                     {name: "dolutegravir"}, ...]     │
│  (5–10 drugs from agent's own domain knowledge)      │
│                                                      │
│  Server auto-resolves:                               │
│  - Targets: CCR5, CD4 (Ensembl IDs from Open Targets)│
│  - ICD-10: B20                                       │
│  - MeSH: HIV, HIV Infections                         │
│  - Search terms: auto-generated                      │
│  - Drugs: auto-discovered from ClinicalTrials.gov    │
│    if agent didn't provide them                      │
│                                                      │
│  Agent reports to user (plain text only):            │
│  ✅ ClinicalTrials.gov: trials found                 │
│  ✅ PubMed: publications found                        │
│  ✅ OpenFDA: FAERS reports available                 │
│  ✅ Open Targets: CCR5, CD4 targets found            │
│  ✅ DailyMed: labels found                           │
│  ⚠️ CMS: unavailable (non-Medicare drug)             │
│                                                      │
│  5/6 sources available. Proceed?                     │
└─────────────────────┬────────────────────────────────┘
                      │ (user confirms)
                      ▼
┌──────────────────────────────────────────────────────┐
│  STEP 4: Call each available source individually     │
│                                                      │
│  For each ✅ source from Step 2, agent calls:        │
│  - get_clinical_trials(indication=..., drugs=...)    │
│  - get_publications(indication=..., drugs=...)       │
│  - get_adverse_events(indication=..., drugs=...)     │
│  - get_gene_targets(indication=..., drugs=...)       │
│  - get_drug_spending(indication=..., drugs=...)      │
│  - get_drug_labels(indication=..., drugs=...)        │
│                                                      │
│  Each call returns focused data (2–5 KB).            │
│  Agent skips tools for ⚠️ unavailable sources.       │
│                                                      │
│  STEP 5: Agent synthesizes the report from all       │
│  collected data using its own LLM capabilities.      │
└──────────────────────────────────────────────────────┘
```

---

## 4. MCP Tool Reference

### Step 2 — Pre-flight probe

| Tool | When to call | Key parameters |
|---|---|---|
| `check_data_availability` | Step 2 — always first | `indication`, `drugs` |

### Step 4 — Individual source queries (call only available ones)

| Tool | Data source | Key fields returned |
|---|---|---|
| `get_clinical_trials` | ClinicalTrials.gov | `total_trials`, `by_phase`, `by_status`, `top_sponsors`, `sample_trials` |
| `get_publications` | PubMed / NCBI | `total_articles`, `recent_articles`, `top_journals`, `publication_trends` |
| `get_adverse_events` | OpenFDA FAERS | `total_reports`, `by_drug`, `top_reactions`, `serious_reactions` |
| `get_gene_targets` | Open Targets | `targets_analyzed`, `top_targets`, `pathway_enrichment` |
| `get_drug_spending` | CMS Medicare Part D | `spending_summary`, `utilization_trends` |
| `get_drug_labels` | DailyMed | `drugs_found`, `drugs_missing`, `label_summaries` |

All tools accept the same two parameters: `indication` (string) and `drugs` (object).

### Optional tools

| Tool | When to use | Key parameters |
|---|---|---|
| `run_collectors` | Re-run specific sources without full pipeline | `indication`, `drugs`, `collectors` list |
| `load_segmentation_summary` | Cross-reference segmentation data | `config_path` |

---

## 5. Troubleshooting

### MCP connection fails
- Verify the server is running: `https://<YOUR_CONTAINER_APP>.<REGION>.azurecontainerapps.io/health`
- Should return: `{"status": "healthy", "service": "market-intelligence-mcp"}`

### check_data_availability returns few available sources
- OpenFDA, CMS, and DailyMed only cover US-approved drugs
- ClinicalTrials.gov and PubMed are global and should almost always have data
- Open Targets returns targets based on disease associations — rare indications may have fewer

### Individual tool returns no data
- Run `check_data_availability` first — only call tools for sources marked ✅ available
- Use a specific indication name (e.g., "non-small cell lung cancer" not just "lung cancer")
- OpenFDA, CMS, and DailyMed only cover US-approved outpatient drugs — no data for hospital-administered or non-US drugs is expected

### Agent skips the confirmation step
- The instructions explicitly require confirmation before calling individual source tools — review the Instructions field in the agent configuration

### Agent calls run_pipeline instead of individual tools
- Review the Instructions field — Step 4 must list each individual tool by name (`get_clinical_trials`, `get_publications`, etc.)
- The agent must not use `run_pipeline` as a shortcut — it produces large payloads that Foundry may truncate or write to file
