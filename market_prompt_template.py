"""
AI Narrative Prompt Template for Market Intelligence Reports.

Follows the same pattern as the profiling workflow's prompt_template.py
but tailored for market intelligence output sections.
"""

from __future__ import annotations

import json
from datetime import datetime


def create_market_intelligence_prompt(
    analysis: dict,
    segmentation_summary: str | None = None,
    analysis_date: str | None = None,
) -> str:
    """Build the full prompt for the AI narrative generation.

    Parameters
    ----------
    analysis : dict
        Output of ``analyze_market_data.analyze()``.
    segmentation_summary : str, optional
        Executive summary from the companion segmentation report.
        If provided the prompt will instruct the LLM to cross-reference.
    analysis_date : str, optional
        Override date stamp (defaults to today).
    """
    if analysis_date is None:
        analysis_date = datetime.now().strftime("%B %d, %Y")

    indication = analysis.get("indication", "Unknown")
    report_title = analysis.get("report_title", "Market Intelligence Report")

    competitive = _format_competitive(analysis.get("competitive_landscape", {}))
    safety = _format_safety(analysis.get("safety_benchmarking", {}))
    literature = _format_literature(analysis.get("literature_trends", {}))
    targets = _format_targets(analysis.get("target_validation", {}))
    payer = _format_payer(analysis.get("payer_market_access", {}))
    labels = _format_labels(analysis.get("treatment_labels", {}))
    sources = _format_sources(analysis.get("data_sources_summary", []))

    seg_block = ""
    if segmentation_summary:
        seg_block = f"""
### Companion Segmentation Summary (for cross-referencing)

{segmentation_summary}
"""

    prompt = f"""# TASK: Generate a Market Intelligence Companion Report

## YOUR ROLE

You are a **Senior Market Access & Competitive Intelligence Analyst** at a
leading pharmaceutical consulting firm. You produce market intelligence
deliverables that accompany patient/HCP segmentation analyses. Your reports
are read by pharmaceutical executives, medical affairs teams, and commercial
strategy leaders.

Your reports must:
- Ground every claim in the data provided below
- Include specific numbers, counts, and percentages
- Highlight competitive dynamics and strategic implications
- Be suitable for an investment committee or brand team presentation
- Cross-reference segmentation findings where provided

---

## INPUT DATA

### Indication: {indication}

{competitive}

{safety}

{literature}

{targets}

{payer}

{labels}

{seg_block}

### Data Sources
{sources}

---

## REQUIRED OUTPUT FORMAT

Generate the full report in Markdown. Do NOT wrap in a code block.

# {report_title}

## Executive Summary

Write 3-5 sentences summarising the key market findings. Include:
- Total clinical trials identified and their phase distribution
- Safety landscape highlights across approved therapies
- Publication activity volume and trends
- Key competitive dynamics

---

## 1. Indication Overview

Summarise the disease area using Open Targets data (target validation scores,
disease associations) and any relevant literature context. Include a table of
target-disease association scores if available.

---

## 2. Treatment Landscape

### 2.1 Approved Therapies

For each approved drug, synthesise information from DailyMed labels and CMS
spending data into a summary table:

| Drug | Brand(s) | Key Indication | Boxed Warning | Dosing Summary | Medicare Spend |
|------|----------|----------------|---------------|----------------|----------------|

### 2.2 Pipeline

From ClinicalTrials.gov data, summarise the clinical development pipeline:

| Drug | Sponsor | Phase | Active Trials | Status |
|------|---------|-------|---------------|--------|

### 2.3 Competitive Positioning Matrix

Present the trial landscape by phase and sponsor. Call out which sponsors
dominate and where white-space opportunities exist.

---

## 3. Safety Benchmarking

Using FDA FAERS data, build a comparison table of the most common adverse events
across approved therapies:

| Adverse Event | Drug_1 (rate) | Drug_2 (rate) | Drug_3 (rate) |
|---------------|---------------|---------------|---------------|

Discuss class-wide signals vs drug-specific signals. Note any boxed warnings.

---

## 4. Payer & Market Access Context

Using CMS Medicare Part D data, present:
- Total spending by drug
- Cost per claim
- Beneficiary counts
- Year-over-year trends if available

Discuss implications for formulary access and patient affordability.

---

## 5. Literature & Scientific Trends

Using PubMed data, present:
- Total publications and year-over-year trend
- Top authors / key opinion leaders (KOLs) table
- Recent notable publications

| Author | Publications | Affiliation (if known) |
|--------|-------------|----------------------|

---

## 6. Cross-Reference: Segmentation Implications

**Only include this section if a segmentation summary was provided.**

Map market intelligence findings back to the patient/HCP segments:
- Which segments are most affected by safety profiles?
- Which segments align with specific payer channels?
- How does the pipeline affect segment-specific strategies?

Create a table:

| Segment | Key Market Finding | Strategic Implication |
|---------|-------------------|----------------------|

---

## 7. Data Sources & Methodology

List every data source queried, the date of collection, and any limitations.

| Source | Status | Date Collected | Notes |
|--------|--------|----------------|-------|

---

*Report generated: {analysis_date}*

---

=== END OF REPORT FORMAT ===

IMPORTANT: Your output should END at "*Report generated: {analysis_date}*" followed by "---".
Do NOT include any self-check or instruction text in your output.

BEFORE SUBMITTING, internally verify (but do not output):
- All numbers match the input data exactly
- Tables are properly formatted Markdown
- No placeholder text like "[value]" remains
- Cross-reference section is only present if segmentation summary was provided
- Each section cites the data source it draws from
"""
    return prompt


# ======================================================================
# Section formatters — turn analysis dicts into readable prompt sections
# ======================================================================


def _format_competitive(data: dict) -> str:
    if data.get("status") == "unavailable":
        return "### Competitive Landscape (ClinicalTrials.gov)\n\nData unavailable.\n"

    lines = ["### Competitive Landscape (ClinicalTrials.gov)\n"]
    lines.append(f"**Total trials found**: {data.get('total_trials', 0)}\n")

    lines.append("**Trials by phase**:\n")
    for p in data.get("by_phase", []):
        lines.append(f"- {p['phase']}: {p['count']}")

    lines.append("\n**Trial status distribution**:")
    for status, count in data.get("by_status", {}).items():
        lines.append(f"- {status}: {count}")

    lines.append("\n**Top sponsors**:")
    for s in data.get("top_sponsors", []):
        lines.append(f"- {s['sponsor']}: {s['trial_count']} trials")

    lines.append("\n**Competitor matrix**:")
    lines.append("| Drug | Type | Brands/Sponsor | Active Trials |")
    lines.append("|------|------|----------------|---------------|")
    for c in data.get("competitor_matrix", []):
        extra = ", ".join(c.get("brands", [])) or c.get("sponsor", "")
        lines.append(f"| {c['drug']} | {c['type']} | {extra} | {c['active_trials']} |")

    return "\n".join(lines) + "\n"


def _format_safety(data: dict) -> str:
    if data.get("status") == "unavailable":
        return "### Safety Benchmarking (FDA FAERS)\n\nData unavailable.\n"

    lines = ["### Safety Benchmarking (FDA FAERS)\n"]

    for ds in data.get("drug_summaries", []):
        lines.append(f"**{ds['drug']}** ({', '.join(ds.get('brands', []))})")
        lines.append(f"- Total adverse event reports: {ds['total_reports']:,}")
        lines.append("- Top adverse events:")
        for ae in ds.get("top_adverse_events", []):
            lines.append(f"  - {ae['event']}: {ae['count']:,}")
        lines.append("")

    comp = data.get("comparison_table", [])
    if comp:
        drugs = [k.replace("_rate_pct", "") for k in comp[0].keys() if k.endswith("_rate_pct")]
        header = "| Adverse Event | " + " | ".join(f"{d} (%)" for d in drugs) + " |"
        sep = "|" + "|".join(["---"] * (1 + len(drugs))) + "|"
        lines.append("**Cross-drug comparison (% of reports)**:")
        lines.append(header)
        lines.append(sep)
        for row in comp:
            vals = " | ".join(str(row.get(f"{d}_rate_pct", 0)) for d in drugs)
            lines.append(f"| {row['adverse_event']} | {vals} |")

    return "\n".join(lines) + "\n"


def _format_literature(data: dict) -> str:
    if data.get("status") == "unavailable":
        return "### Literature Trends (PubMed)\n\nData unavailable.\n"

    lines = ["### Literature Trends (PubMed)\n"]
    lines.append(f"**Total unique articles**: {data.get('total_articles', 0)}")
    lines.append(f"**Search terms**: {', '.join(data.get('search_terms', []))}\n")

    trend = data.get("publication_trend", [])
    if trend:
        lines.append("**Publication trend by year**:")
        for t in trend:
            lines.append(f"- {t['year']}: {t['count']} articles")

    authors = data.get("top_authors", [])
    if authors:
        lines.append("\n**Top authors (KOLs)**:")
        lines.append("| Author | Publications |")
        lines.append("|--------|-------------|")
        for a in authors[:15]:
            lines.append(f"| {a['author']} | {a['publication_count']} |")

    recent = data.get("recent_articles", [])
    if recent:
        lines.append("\n**Recent notable articles**:")
        for r in recent[:10]:
            auth_str = ", ".join(r.get("authors", [])[:3])
            lines.append(f"- [{r.get('year','')}] {r['title']} — {r.get('journal','')} ({auth_str})")

    return "\n".join(lines) + "\n"


def _format_targets(data: dict) -> str:
    if data.get("status") == "unavailable":
        return "### Target Validation (Open Targets)\n\nData unavailable.\n"

    lines = ["### Target Validation (Open Targets)\n"]

    for ts in data.get("target_summaries", []):
        lines.append(f"**{ts['gene_symbol']}** — {ts.get('approved_name', '')}")
        func = ts.get("function", "")
        if func:
            lines.append(f"- Function: {func[:300]}")
        lines.append(f"- Unique drugs targeting: {ts.get('unique_drugs', 0)}")
        lines.append(f"- Unique diseases associated: {ts.get('unique_diseases', 0)}")

        top_dis = ts.get("top_disease_associations", [])
        if top_dis:
            lines.append("\n| Disease | Association Score |")
            lines.append("|---------|------------------|")
            for d in top_dis:
                lines.append(f"| {d['disease']} | {d['score']} |")

        dbp = ts.get("drugs_by_phase", {})
        if dbp:
            lines.append("\n**Drugs by development phase**:")
            for phase, names in sorted(dbp.items(), reverse=True):
                lines.append(f"- Phase {phase}: {', '.join(names[:10])}")
        lines.append("")

    return "\n".join(lines) + "\n"


def _format_payer(data: dict) -> str:
    if data.get("status") == "unavailable":
        return "### Payer & Market Access (CMS Medicare Part D)\n\nData unavailable.\n"

    lines = ["### Payer & Market Access (CMS Medicare Part D)\n"]

    summary = data.get("spending_summary", [])
    if summary:
        lines.append("| Drug | Total Spending | Total Claims | Beneficiaries | Avg Cost/Claim | Years |")
        lines.append("|------|---------------|-------------|---------------|----------------|-------|")
        for s in summary:
            spending = f"${s['total_spending']:,.0f}" if s['total_spending'] else "N/A"
            claims = f"{s['total_claims']:,}" if s['total_claims'] else "N/A"
            benes = f"{s['total_beneficiaries']:,}" if s['total_beneficiaries'] else "N/A"
            avg = f"${s['avg_cost_per_claim']:,.2f}" if s['avg_cost_per_claim'] else "N/A"
            years = ", ".join(s.get("years_covered", []))
            lines.append(f"| {s['drug']} | {spending} | {claims} | {benes} | {avg} | {years} |")
    else:
        lines.append("No Medicare Part D spending data found for configured drugs.")

    return "\n".join(lines) + "\n"


def _format_labels(data: dict) -> str:
    if data.get("status") == "unavailable":
        return "### Treatment Labels (DailyMed)\n\nData unavailable.\n"

    lines = ["### Treatment Labels (DailyMed)\n"]

    for ls in data.get("label_summaries", []):
        lines.append(f"**{ls['drug']}** — {ls.get('label_title', '')}")
        if ls.get("has_boxed_warning"):
            lines.append("- **BOXED WARNING PRESENT**")
        ind = ls.get("indications_snippet", "")
        if ind:
            lines.append(f"- Indications: {ind[:300]}")
        warn = ls.get("warnings_snippet", "")
        if warn:
            lines.append(f"- Warnings: {warn[:300]}")
        dose = ls.get("dosing_snippet", "")
        if dose:
            lines.append(f"- Dosing: {dose[:300]}")
        contra = ls.get("contraindications_snippet", "")
        if contra:
            lines.append(f"- Contraindications: {contra[:200]}")
        lines.append("")

    missing = data.get("drugs_missing", [])
    if missing:
        lines.append(f"*Labels not found for: {', '.join(missing)}*")

    return "\n".join(lines) + "\n"


def _format_sources(sources: list[dict]) -> str:
    lines = ["| Source | Status | Collected At |", "|--------|--------|-------------|"]
    for s in sources:
        lines.append(f"| {s['source']} | {s['status']} | {s.get('collected_at', '')} |")
    return "\n".join(lines)
