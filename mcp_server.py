"""FastMCP entry point for the Market Intelligence MCP server.

Supports two transports:
  - stdio  : local development / Cursor IDE integration (default)
  - http   : Azure Container Apps deployment

Set the environment variable MCP_TRANSPORT=http to switch to HTTP mode.
When HTTP mode is active, the server listens on PORT (default 80) and
exposes the SSE endpoint at /mcp/.

For Azure Container Apps: set MCP_TRANSPORT=http in the container
environment variables. The CONTAINER_APP_URL output from azd deploy
will be the base URL for the Foundry agent connection.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

_PACKAGE_ROOT = Path(__file__).parent
if str(_PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_ROOT))

from mi_server import tools
from mi_server.tools import (
    RunPipelineArgs,
    RunCollectorsArgs,
    BuildPromptArgs,
    CreateConfigArgs,
    CheckDataAvailabilityArgs,
    SourceQueryArgs,
)

try:
    from fastmcp import FastMCP
except ImportError:
    raise ImportError(
        "fastmcp is not installed. Run: pip install -r requirements_mcp.txt"
    )

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("mcp.server")

mcp = FastMCP("Market Intelligence")


@mcp.tool()
def check_data_availability(
    indication: str,
    drugs: dict | None = None,
    collectors: list[str] | None = None,
    config_path: str | None = None,
) -> dict:
    """Pre-flight check + auto-config resolution.

    This is the primary entry point for Azure. The agent only needs to provide:
      - indication  (e.g. "HIV", "lung cancer")
      - drugs.approved[].name  (generic drug names)

    The server auto-resolves:
      - ensembl_ids  → Open Targets disease-target associations
      - icd10_codes  → pre-seeded lookup
      - mesh_terms   → pre-seeded lookup
      - search_terms → pre-seeded / auto-generated

    Returns the full resolved config (pass directly to run_pipeline) plus
    per-source availability results.

    Args:
        indication: The disease or therapeutic area (required).
        drugs: { 'approved': [{'name': str, 'brand': [str]}], 'pipeline': [...] }.
        collectors: Subset to probe. If None, probes all.
        config_path: Local dev only.

    Returns:
        Full result including 'config' (to pass to run_pipeline),
        'available_collectors', 'warnings', and 'suggestions'.
    """
    args = CheckDataAvailabilityArgs(
        indication=indication,
        drugs=drugs or {},
        collectors=collectors,
        config_path=config_path,
    )
    return tools.check_data_availability_tool(args)


@mcp.tool()
def create_config(
    indication: str,
    drugs: list[dict] | None = None,
) -> dict:
    """Auto-generate a market_config_{slug}.yaml for a therapeutic area.

    Run this first for any new indication (e.g., 'lung cancer', 'obesity').
    It queries ClinicalTrials.gov and Open Targets Platform to discover
    approved drugs, gene targets, MeSH terms, and ICD-10 codes automatically.

    Args:
        indication: The disease or therapeutic area name.
            E.g., 'lung cancer', 'non-small cell lung cancer', 'obesity'.
        drugs: Optional list of approved drugs to seed the config with.
            Each entry should have 'name' (str) and optionally 'brand' (list).
            If omitted, drugs are auto-discovered from ClinicalTrials.gov.

    Returns:
        Dict with status, config path, and a summary of auto-populated fields.
        The config is saved to market_config_{slug}.yaml in the project root.
    """
    args = CreateConfigArgs(indication=indication, drugs=drugs)
    return tools.create_config_tool(args)


@mcp.tool()
def get_clinical_trials(indication: str, drugs: dict | None = None) -> dict:
    """Query ClinicalTrials.gov for trials matching the indication.

    Returns trial counts by phase and status, top sponsors, and a sample
    of up to 10 recent trials.

    Args:
        indication: The disease or therapeutic area (e.g. 'HIV', 'lung cancer').
        drugs: { 'approved': [{'name': str, 'brand': [str]}] }. Auto-discovered if empty.
    """
    args = SourceQueryArgs(indication=indication, drugs=drugs or {})
    return tools.get_clinical_trials_tool(args)


@mcp.tool()
def get_publications(indication: str, drugs: dict | None = None) -> dict:
    """Query PubMed for biomedical publications on the indication.

    Returns total article count, publication trend by year, top authors,
    and up to 10 recent article titles.

    Args:
        indication: The disease or therapeutic area.
        drugs: Drug definitions (optional — not used for PubMed search but included for config resolution).
    """
    args = SourceQueryArgs(indication=indication, drugs=drugs or {})
    return tools.get_publications_tool(args)


@mcp.tool()
def get_adverse_events(indication: str, drugs: dict | None = None) -> dict:
    """Query OpenFDA FAERS for adverse event reports.

    Returns per-drug adverse event counts and top reported reactions.
    Only covers US FDA-approved drugs.

    Args:
        indication: The disease or therapeutic area.
        drugs: { 'approved': [{'name': str, 'brand': [str]}] }. Auto-discovered if empty.
    """
    args = SourceQueryArgs(indication=indication, drugs=drugs or {})
    return tools.get_adverse_events_tool(args)


@mcp.tool()
def get_gene_targets(indication: str, drugs: dict | None = None) -> dict:
    """Query Open Targets Platform for disease-gene target associations.

    Returns top associated targets with evidence scores and known drug
    candidate counts per clinical stage.

    Args:
        indication: The disease or therapeutic area.
        drugs: Drug definitions (used for config resolution).
    """
    args = SourceQueryArgs(indication=indication, drugs=drugs or {})
    return tools.get_gene_targets_tool(args)


@mcp.tool()
def get_drug_spending(indication: str, drugs: dict | None = None) -> dict:
    """Query CMS Medicare Part D for US drug spending and utilisation data.

    Returns spending totals and claim counts per drug.
    Only covers outpatient drugs reimbursed under Medicare Part D.

    Args:
        indication: The disease or therapeutic area.
        drugs: { 'approved': [{'name': str, 'brand': [str]}] }. Auto-discovered if empty.
    """
    args = SourceQueryArgs(indication=indication, drugs=drugs or {})
    return tools.get_drug_spending_tool(args)


@mcp.tool()
def get_drug_labels(indication: str, drugs: dict | None = None) -> dict:
    """Query DailyMed for US FDA-registered drug label information.

    Returns structured label data: approved indications, key warnings,
    dosing, and contraindications for each drug.

    Args:
        indication: The disease or therapeutic area.
        drugs: { 'approved': [{'name': str, 'brand': [str]}] }. Auto-discovered if empty.
    """
    args = SourceQueryArgs(indication=indication, drugs=drugs or {})
    return tools.get_drug_labels_tool(args)


@mcp.tool()
def run_pipeline(
    indication: str | None = None,
    drugs: dict | None = None,
    resolved_config: dict | None = None,
    targets: list[dict] | None = None,
    search_terms: dict | None = None,
    icd10_codes: list[str] | None = None,
    mesh_terms: list[str] | None = None,
    config_path: str | None = None,
    output_dir: str | None = None,
    collectors_only: bool = False,
) -> dict:
    """Run the full 3-stage market intelligence pipeline.

    All data is returned in-memory. No raw files are written to disk.
    Safe for ephemeral container deployments (save_raw=False).

    Simplest usage after check_data_availability:
        run_pipeline(resolved_config=result["config"])

    Args:
        indication: The disease or therapeutic area. Required if not passing resolved_config.
        drugs: Drug definitions. { 'approved': [...], 'pipeline': [...] }.
        resolved_config: A full config dict from check_data_availability. Takes priority.
        targets: Gene targets. [{'gene_symbol': str, 'ensembl_id': str}].
        search_terms: {'pubmed': [...], 'clinical_trials': [...]}.
        icd10_codes: ICD-10 codes.
        mesh_terms: MeSH terms.
        config_path: Local config file. For local development only.
        output_dir: Ignored in cloud mode.
        collectors_only: If True, stop after collectors.

    Returns:
        Dict with stage, indication, analysis, prompt, and per-collector statuses.
    """
    args = RunPipelineArgs(
        indication=indication or "",
        drugs=drugs,
        resolved_config=resolved_config,
        targets=targets,
        search_terms=search_terms,
        icd10_codes=icd10_codes,
        mesh_terms=mesh_terms,
        config_path=config_path,
        output_dir=output_dir,
        collectors_only=collectors_only,
    )
    return tools.run_pipeline(args)


@mcp.tool()
def run_collectors(
    indication: str | None = None,
    collectors: list[str] | None = None,
    drugs: dict | None = None,
    resolved_config: dict | None = None,
    targets: list[dict] | None = None,
    search_terms: dict | None = None,
    icd10_codes: list[str] | None = None,
    mesh_terms: list[str] | None = None,
    config_path: str | None = None,
    output_dir: str | None = None,
) -> dict:
    """Run one or more specific data collectors in-memory.

    Use this to refresh individual sources without re-running the full pipeline.
    No raw files are written (save_raw=False).

    Args:
        indication: The disease or therapeutic area. Required if not passing resolved_config.
        collectors: List of collector names to run.
            Valid: clinicaltrials, openfda, pubmed, opentargets, cms, dailymed.
        drugs: Drug definitions. { 'approved': [...], 'pipeline': [...] }.
        resolved_config: Full config from check_data_availability. Takes priority.
        targets: Gene targets.
        search_terms: {'pubmed': [...], 'clinical_trials': [...]}.
        icd10_codes: ICD-10 codes.
        mesh_terms: MeSH terms.
        config_path: Local config file.
        output_dir: Ignored in cloud mode.

    Returns:
        Dict containing per-collector status summaries.
    """
    args = RunCollectorsArgs(
        indication=indication or "",
        collectors=collectors or [],
        drugs=drugs,
        resolved_config=resolved_config,
        targets=targets,
        search_terms=search_terms,
        icd10_codes=icd10_codes,
        mesh_terms=mesh_terms,
        config_path=config_path,
        output_dir=output_dir,
    )
    return tools.run_collectors(args)


@mcp.tool()
def get_pipeline_status() -> dict:
    """Report the most recent pipeline run's collector statuses.

    In cloud mode (no local filesystem), returns a status summary
    based on the last-known state if collectors have been run this session.
    """
    return tools.get_pipeline_status()


@mcp.tool()
def load_segmentation_summary(config_path: str | None = None) -> dict:
    """Extract the Executive Summary from the configured segmentation report.

    The segmentation report path is read from ``segmentation_report`` in
    market_config.yaml.

    Args:
        config_path: Path to market_config.yaml. Defaults to project default.

    Returns:
        Dict with ``found`` (bool), ``summary`` (str or None), and source file path.
    """
    return tools.load_segmentation_summary_tool(config_path=config_path)


@mcp.tool()
def build_prompt(
    analysis_json_path: str,
    config_path: str | None = None,
    segmentation_summary: str | None = None,
) -> dict:
    """Regenerate the AI narrative prompt from an existing analysis JSON.

    Use this to iterate on the prompt template or adjust the segmentation summary
    without re-running collectors.

    Args:
        analysis_json_path: Absolute path to a market_intelligence_analysis JSON file.
        config_path: Path to market_config.yaml. Defaults to project default.
        segmentation_summary: Executive summary text. If omitted, auto-loaded from config.

    Returns:
        Dict containing the generated prompt text.
    """
    args = BuildPromptArgs(
        analysis_json_path=analysis_json_path,
        config_path=config_path,
        segmentation_summary=segmentation_summary,
    )
    return tools.build_prompt(args)


@mcp.tool()
def list_configs() -> dict:
    """List all ``market_config*.yaml`` files available in the project root.

    Useful for multi-indication setups.
    """
    return tools.list_configs()


def _run_http() -> None:
    """Run the server in HTTP/SSE mode for Azure Container Apps."""
    import uvicorn
    from fastmcp.server.http import create_streamable_http_app
    from starlette.routing import Route
    from starlette.responses import JSONResponse

    port = int(os.environ.get("PORT", "80"))
    host = os.environ.get("HOST", "0.0.0.0")
    logger.info("Starting Market Intelligence MCP server in HTTP mode on %s:%s", host, port)

    async def health(request):
        return JSONResponse({"status": "healthy", "service": "market-intelligence-mcp"})

    app = create_streamable_http_app(
        mcp,
        streamable_http_path="/mcp",
        stateless_http=True,
        routes=[Route("/health", health)],
    )
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    transport = os.environ.get("MCP_TRANSPORT", "stdio").lower()
    logger.info("MCP_TRANSPORT=%s", transport)

    if transport == "http":
        _run_http()
    else:
        logger.info("Starting Market Intelligence MCP server in stdio mode")
        mcp.run()
