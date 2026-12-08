"""MCP tool definitions for the market intelligence server."""

from __future__ import annotations

import json
import logging
from typing import Any

from pydantic import BaseModel, Field, field_validator

from . import config, pipeline
from collectors import (
    ClinicalTrialsCollector,
    CMSCollector,
    DailyMedCollector,
    OpenFDACollector,
    OpenTargetsCollector,
    PubMedCollector,
)

logger = logging.getLogger("mcp.tools")

# ---------------------------------------------------------------------------
# Pydantic argument models
# ---------------------------------------------------------------------------


class RunPipelineArgs(BaseModel):
    """Arguments for ``run_pipeline``."""

    indication: str = Field(
        default="",
        description=(
            "The disease or therapeutic area name (e.g., 'HIV', 'lung cancer', 'obesity'). "
            "Required when not passing a resolved_config."
        ),
    )
    drugs: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Drug definitions for this indication. "
            "Structure: { 'approved': [{'name': str, 'brand': [str]}], 'pipeline': [{'name': str, 'sponsor': str}] }. "
            "Required when not passing a resolved_config."
        ),
    )
    resolved_config: dict[str, Any] | None = Field(
        default=None,
        description=(
            "A full config dict. Pass this when using the auto-resolved config returned by "
            "check_data_availability. When provided, indication and drugs are ignored. "
            "Example: the 'config' field from check_data_availability result."
        ),
    )
    targets: list[dict[str, str]] | None = Field(
        default=None,
        description="Gene targets. [{'gene_symbol': str, 'ensembl_id': str}].",
    )
    search_terms: dict[str, list[str]] | None = Field(
        default=None,
        description="Search terms. Keys: 'pubmed' and 'clinical_trials'.",
    )
    icd10_codes: list[str] | None = Field(default=None, description="ICD-10 codes.")
    mesh_terms: list[str] | None = Field(default=None, description="MeSH terms.")
    config_path: str | None = Field(
        default=None,
        description="Local config file path. Use only for local development.",
    )
    output_dir: str | None = Field(default=None, description="Override the output directory.")
    collectors_only: bool = Field(
        default=False,
        description="If True, run collectors only — skip analysis and prompt generation.",
    )

    @field_validator("drugs", "resolved_config", mode="before")
    @classmethod
    def _parse_json_string(cls, v: Any) -> Any:
        if isinstance(v, str):
            try:
                return json.loads(v)
            except Exception:
                return None
        return v


class RunCollectorsArgs(BaseModel):
    """Arguments for ``run_collectors``."""

    collectors: list[str] = Field(
        default_factory=list,
        description=(
            "List of collector names to run. Valid names: clinicaltrials, openfda, "
            "pubmed, opentargets, cms, dailymed. "
            "If empty, runs all enabled collectors."
        ),
    )
    indication: str = Field(
        default="",
        description="The disease or therapeutic area name (required if not using resolved_config).",
    )
    drugs: dict[str, Any] | None = Field(default=None, description="Drug definitions.")
    resolved_config: dict[str, Any] | None = Field(
        default=None,
        description="Full resolved config from check_data_availability. Takes priority.",
    )
    targets: list[dict[str, str]] | None = Field(default=None, description="Gene targets.")
    search_terms: dict[str, list[str]] | None = Field(default=None, description="Search terms.")
    icd10_codes: list[str] | None = Field(default=None, description="ICD-10 codes.")
    mesh_terms: list[str] | None = Field(default=None, description="MeSH terms.")
    config_path: str | None = Field(default=None, description="Local config file.")
    output_dir: str | None = Field(default=None, description="Override the output directory.")

    @field_validator("drugs", "resolved_config", mode="before")
    @classmethod
    def _parse_json_string(cls, v: Any) -> Any:
        if isinstance(v, str):
            try:
                return json.loads(v)
            except Exception:
                return None
        return v


class BuildPromptArgs(BaseModel):
    """Arguments for ``build_prompt``."""

    analysis_json_path: str = Field(
        description="Absolute path to a market_intelligence_analysis_*.json file.",
    )
    config_path: str | None = Field(
        default=None,
        description="Path to market_config.yaml. Defaults to project default.",
    )
    segmentation_summary: str | None = Field(
        default=None,
        description="Executive summary text from the segmentation report. If omitted, auto-loaded from config.",
    )


class CreateConfigArgs(BaseModel):
    """Arguments for ``create_config``."""

    indication: str = Field(
        description=(
            "Therapeutic area or disease name (e.g., 'lung cancer', 'obesity', "
            "'non-small cell lung cancer'). Case-insensitive."
        ),
    )
    drugs: list[dict[str, Any]] | None = Field(
        default=None,
        description=(
            "Optional list of approved drugs to seed the config with. "
            "Each entry should have 'name' (str) and optionally 'brand' (list of str). "
            "If omitted, the tool queries ClinicalTrials.gov automatically."
        ),
    )


class CheckDataAvailabilityArgs(BaseModel):
    """Arguments for ``check_data_availability``."""

    indication: str = Field(
        description=(
            "The disease or therapeutic area name (required). "
            "Example: 'HIV', 'lung cancer', 'non-small cell lung cancer'."
        ),
    )
    drugs: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Drug definitions for this indication. "
            "Structure: { 'approved': [{'name': str, 'brand': [str]}], 'pipeline': [{'name': str, 'sponsor': str}] }. "
            "Only the 'approved' list is required. "
            "Gene targets, ICD-10 codes, MeSH terms, and search terms are auto-resolved."
        ),
    )
    collectors: list[str] | None = Field(
        default=None,
        description="Subset of collectors to probe. If None, probes all available collectors.",
    )
    config_path: str | None = Field(
        default=None,
        description="Local config file. Use only for local development with a pre-made config.",
    )

    @field_validator("drugs", mode="before")
    @classmethod
    def _parse_json_string(cls, v: Any) -> Any:
        if isinstance(v, str):
            try:
                return json.loads(v)
            except Exception:
                return {}
        return v


class SourceQueryArgs(BaseModel):
    """Shared arguments for all individual source query tools."""

    indication: str = Field(
        description="The disease or therapeutic area name (e.g. 'HIV', 'lung cancer')."
    )
    drugs: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Drug definitions. { 'approved': [{'name': str, 'brand': [str]}] }. "
            "If empty, drugs are auto-discovered from ClinicalTrials.gov."
        ),
    )

    @field_validator("drugs", mode="before")
    @classmethod
    def _parse_json_string(cls, v: Any) -> Any:
        if isinstance(v, str):
            try:
                return json.loads(v)
            except Exception:
                return {}
        return v


# ---------------------------------------------------------------------------
# Tool functions
# ---------------------------------------------------------------------------


def _build_config_from_params(args: RunPipelineArgs) -> dict[str, Any]:
    """Assemble a config dict purely from agent-provided inline parameters.

    This is the preferred path for Azure deployments — no filesystem needed.
    """
    drugs = args.drugs or {}
    return {
        "indication": {
            "name": args.indication,
            "mesh_terms": args.mesh_terms or [args.indication],
            "icd10_codes": args.icd10_codes or [],
        },
        "drugs": {
            "approved": drugs.get("approved", []),
            "pipeline": drugs.get("pipeline", []),
        },
        "targets": args.targets or [],
        "search_terms": args.search_terms or {
            "pubmed": [args.indication],
            "clinical_trials": [args.indication],
        },
        "report": {
            "title": f"{args.indication} Market Intelligence",
            "date_range_years": 3,
        },
        "collectors": {
            "clinicaltrials": True,
            "openfda": True,
            "pubmed": True,
            "opentargets": True,
            "cms": True,
            "dailymed": True,
        },
    }


def create_config_tool(args: CreateConfigArgs) -> dict[str, Any]:
    """Auto-generate a market_config_{slug}.yaml for a therapeutic area.

    Queries ClinicalTrials.gov and Open Targets Platform to discover:
    - Approved drugs and brand names
    - Top associated gene targets
    - Clinical trial sponsors (for pipeline drugs)
    - MeSH terms and ICD-10 codes

    The generated config is saved to the project root and immediately usable
    by ``run_pipeline(indication=...)``.

    Returns the full generated config dict for review before saving.
    """
    slug = config._slugify(args.indication)
    existing = config._project_root() / f"market_config_{slug}.yaml"

    if existing.exists():
        cfg = config.load_config(existing)
        return {
            "config_path": str(existing.resolve()),
            "status": "already_exists",
            "indication": cfg.get("indication", {}).get("name", args.indication),
            "message": f"A config for '{args.indication}' already exists at {existing.name}. "
                       "Delete it first if you want to regenerate.",
        }

    cfg = config.generate_config(indication=args.indication, drugs=args.drugs)
    saved_path = config.save_config(cfg, indication=args.indication)

    return {
        "status": "created",
        "config_path": str(saved_path),
        "indication": cfg["indication"]["name"],
        "mesh_terms": cfg["indication"]["mesh_terms"],
        "icd10_codes": cfg["indication"]["icd10_codes"],
        "approved_drugs": [d["name"] for d in cfg["drugs"]["approved"]],
        "targets": [t["gene_symbol"] for t in cfg["targets"]],
        "pipeline_drugs": cfg["drugs"]["pipeline"],
        "message": (
            f"Config created at {saved_path.name}. "
            "Run run_pipeline(indication='{indication}') to execute the pipeline."
        ),
    }


def check_data_availability_tool(args: CheckDataAvailabilityArgs) -> dict[str, Any]:
    """Run a pre-flight availability check and auto-resolve the full config.

    This is the primary "easy entry point" for Azure deployments. The agent only
    needs to provide:
      - indication  (e.g. "HIV", "lung cancer")
      - drugs.approved[].name  (generic drug names)

    The following are auto-resolved by the server:
      - ensembl_ids  → Open Targets disease-target associations (correct Ensembl IDs)
      - icd10_codes  → pre-seeded lookup by indication name
      - mesh_terms   → pre-seeded lookup by indication name
      - search_terms → pre-seeded or auto-generated from indication name

    Returns the full resolved config (feed directly into run_pipeline) plus per-source
    availability results.
    """
    warnings: list[str] = []

    # Debug: log exactly what the agent sent
    approved_count = len((args.drugs or {}).get("approved", []))
    logger.info(
        "check_data_availability called — indication='%s' drugs=%s (approved=%d)",
        args.indication,
        type(args.drugs).__name__,
        approved_count,
    )
    if approved_count > 0:
        names = [(d.get("name", "?")) for d in args.drugs.get("approved", [])]
        logger.info("  approved drugs received: %s", names)

    # Build config
    if args.config_path:
        cfg = config.load_config(config_path=args.config_path)
        indication = cfg.get("indication", {}).get("name", args.indication)
    else:
        cfg, resolve_warnings = config.resolve_config_from_indication_and_drugs(
            indication=args.indication,
            drugs=args.drugs,
        )
        warnings.extend(resolve_warnings)
        indication = cfg.get("indication", {}).get("name", args.indication)

    logger.info("check_data_availability for '%s' (config auto-resolved)", indication)

    # Probe all sources
    probe_results = pipeline.probe_all(config=cfg, collector_names=args.collectors)

    available_sources = []
    unavailable_sources = []
    error_sources = []

    for name, result in probe_results.items():
        status = result.get("available")
        if status is True:
            available_sources.append({"collector": name, **result})
        elif status is False:
            unavailable_sources.append({"collector": name, **result})
        else:
            error_sources.append({"collector": name, **result})

    overall_available = len(available_sources) > 0

    # Build suggestions
    suggestions: list[str] = []
    for u in unavailable_sources:
        col = u["collector"]
        msg = u["message"]
        if col == "clinicaltrials":
            suggestions.append(
                f"[clinicaltrials] {msg} — the search terms may be too narrow; "
                f"consider adding alternate disease names or drug names to the search"
            )
        elif col == "pubmed":
            suggestions.append(
                f"[pubmed] {msg} — try using more specific MeSH terms or "
                f"alternate disease names"
            )
        elif col == "openfda":
            suggestions.append(
                f"[openfda] {msg} — note: FDA data only covers US-approved drugs. "
                f"Drugs not registered with the FDA will not appear here."
            )
        elif col == "cms":
            suggestions.append(
                f"[cms] {msg} — CMS Medicare Part D only covers outpatient drugs. "
                f"Hospital-administered, non-US, or generic-only drugs will not appear."
            )
        elif col == "opentargets":
            suggestions.append(
                f"[opentargets] {msg} — gene target may not have disease associations "
                f"in Open Targets for this indication"
            )
        elif col == "dailymed":
            suggestions.append(
                f"[dailymed] {msg} — note: DailyMed only has US-registered drug labels"
            )

    if unavailable_sources or error_sources:
        suggestions.insert(
            0,
            "Some sources returned no data. Review the suggestions below and "
            "consider adjusting your drug list or using the 'collectors' parameter "
            "to skip irrelevant sources."
        )

    # Return the full resolved config so the agent can pass it directly to run_pipeline
    return {
        "indication": indication,
        "overall_available": overall_available,
        "config": cfg,  # full auto-resolved config — pass this to run_pipeline
        "available_collectors": available_sources,
        "unavailable_collectors": unavailable_sources,
        "error_collectors": error_sources,
        "warnings": warnings if warnings else None,
        "suggestions": suggestions if suggestions else None,
        "summary": (
            f"{len(available_sources)} of {len(probe_results)} sources available for '{indication}'. "
            + (" ".join(w for w in warnings) if warnings else "Config auto-resolved successfully.")
        ),
        "message": (
            f"Availability check complete for '{indication}': "
            f"{len(available_sources)}/{len(probe_results)} sources available."
            + (f" Warnings: {' '.join(w for w in warnings)}" if warnings else "")
            + (" To run the pipeline, call run_pipeline with the config returned above.")
        ),
    }


def run_pipeline(args: RunPipelineArgs) -> dict[str, Any]:
    """Run the full 3-stage market intelligence pipeline.

    All data is returned in-memory in the response. No raw files are written
    to disk (save_raw=False for all collectors). This makes the tool safe for
    ephemeral container deployments.

    The agent should populate the following optional parameters based on its
    knowledge of the therapeutic area:
      - drugs: approved and pipeline drugs
      - targets: relevant gene targets with Ensembl IDs
      - search_terms: pubmed and clinical_trials search strings
      - icd10_codes: diagnosis codes
      - mesh_terms: MeSH indexing terms

    If these are not provided, the server falls back to the config file
    (for local development) or returns an error (Azure).

    Stages:
    1. Collect — queries all enabled data sources (in-memory only)
    2. Analyze — aggregates raw data into structured analysis dict
    3. Prompt — builds the AI narrative prompt Markdown

    Returns the full analysis dict and prompt text inline, plus a
    per-collector status summary.
    """
    # Build config resolution order:
    # 1. resolved_config (explicit full config dict)
    # 2. config_path (local dev only)
    # 3. indication (+ optional drugs) — uses full auto-resolution with drug discovery fallback
    if args.resolved_config:
        cfg = args.resolved_config
    elif args.config_path:
        cfg = config.load_config(config_path=args.config_path)
    elif args.indication:
        # Always use resolve_config_from_indication_and_drugs so that drugs are
        # auto-discovered from ClinicalTrials.gov when the agent omits them.
        drugs = args.drugs or {}
        cfg, _ = config.resolve_config_from_indication_and_drugs(
            indication=args.indication,
            drugs=drugs,
        )
        # Honour any explicit overrides the agent provided
        if args.targets:
            cfg["targets"] = args.targets
        if args.search_terms:
            cfg["search_terms"] = args.search_terms
        if args.icd10_codes:
            cfg["indication"]["icd10_codes"] = args.icd10_codes
        if args.mesh_terms:
            cfg["indication"]["mesh_terms"] = args.mesh_terms
    else:
        cfg = config.load_config(indication=args.indication)

    indication = cfg.get("indication", {}).get("name", "Unknown")
    logger.info("run_pipeline started — indication: %s (save_raw=False)", indication)

    # Stage 1: Collect (no raw file writes)
    collector_results = pipeline.run_all_collectors(
        config=cfg,
        output_dir=None,
        save_raw=False,
    )

    if args.collectors_only:
        statuses = {
            name: data.get("_meta", {}).get("status", "unknown")
            for name, data in collector_results.items()
        }
        return {
            "stage": "collectors",
            "indication": indication,
            "collector_statuses": statuses,
            "message": "Collectors finished in-memory. Analysis and prompt skipped (collectors_only=True).",
        }

    # Stage 2: Analyze
    analysis = pipeline.run_analysis(collector_results, cfg)

    # Stage 3: Prompt
    seg_summary = pipeline.load_segmentation_summary(cfg)
    prompt = pipeline.build_market_prompt(analysis, cfg, seg_summary)

    statuses = {
        name: data.get("_meta", {}).get("status", "unknown")
        for name, data in collector_results.items()
    }

    prompt_chars = len(prompt) if prompt else 0
    logger.info("run_pipeline complete — prompt length: %d chars", prompt_chars)
    return {
        "stage": "full",
        "indication": indication,
        "prompt": prompt,
        "prompt_length_chars": prompt_chars,
        "collector_statuses": statuses,
    }


def run_collectors(args: RunCollectorsArgs) -> dict[str, Any]:
    """Run one or more specific collectors in-memory.

    Use this to refresh individual sources without re-running the full pipeline.
    No raw files are written to disk (save_raw=False).
    """
    if args.resolved_config:
        cfg = args.resolved_config
    elif args.config_path:
        cfg = config.load_config(config_path=args.config_path)
    elif args.indication:
        drugs = args.drugs or {}
        cfg, _ = config.resolve_config_from_indication_and_drugs(
            indication=args.indication,
            drugs=drugs,
        )
        if args.targets:
            cfg["targets"] = args.targets
        if args.search_terms:
            cfg["search_terms"] = args.search_terms
        if args.icd10_codes:
            cfg["indication"]["icd10_codes"] = args.icd10_codes
        if args.mesh_terms:
            cfg["indication"]["mesh_terms"] = args.mesh_terms
    else:
        cfg = config.load_config(indication=args.indication)

    if args.collectors:
        results = pipeline.run_specific_collectors(
            config=cfg,
            output_dir=None,
            collector_names=args.collectors,
            save_raw=False,
        )
    else:
        results = pipeline.run_all_collectors(
            config=cfg,
            output_dir=None,
            save_raw=False,
        )

    statuses: dict[str, dict] = {}
    for name, data in results.items():
        meta = data.get("_meta", {})
        statuses[name] = {"status": meta.get("status"), "collected_at": meta.get("collected_at")}

    return {
        "collector_statuses": statuses,
        "message": "Collectors ran in-memory. No raw files written.",
    }


def get_pipeline_status() -> dict[str, Any]:
    """List the most recent run's output files and per-collector statuses.

    Inspects ``output/raw_data/`` to surface which collectors have run,
    their status (success/error), and the timestamp of the last run.
    """
    # Use default output dir
    root = config._project_root()
    out_dir = root / "output"
    status = pipeline.get_pipeline_status(out_dir)
    return status


def load_segmentation_summary_tool(config_path: str | None = None) -> dict[str, Any]:
    """Extract and return the Executive Summary from the configured segmentation report.

    Returns the raw text of the ``## Executive Summary`` section (up to the next
    ``---`` divider), making it available for cross-referencing in the AI prompt.
    """
    cfg = config.load_config(config_path)
    summary = pipeline.load_segmentation_summary(cfg)
    if summary is None:
        return {
            "found": False,
            "summary": None,
            "message": "No segmentation_report path set in market_config.yaml, or file not found.",
        }
    return {
        "found": True,
        "summary": summary,
        "segmentation_report": cfg.get("segmentation_report"),
    }


def build_prompt(args: BuildPromptArgs) -> dict[str, Any]:
    """Regenerate the AI narrative prompt from an existing analysis JSON.

    Use this to iterate on the prompt template without re-running collectors.

    Parameters
    ----------
    analysis_json_path : str
        Absolute path to a ``market_intelligence_analysis_*.json`` file.
    config_path : str, optional
        Path to market_config.yaml. Defaults to project default.
    segmentation_summary : str, optional
        Executive summary text. If omitted, auto-loaded from config.
    """
    import json

    path = config._project_root() / args.analysis_json_path
    if not path.exists():
        raise FileNotFoundError(f"Analysis JSON not found: {path}")

    analysis = json.loads(path.read_text(encoding="utf-8"))
    cfg = config.load_config(args.config_path)
    out_dir = config.get_output_dir(cfg, None)

    seg = args.segmentation_summary if args.segmentation_summary else pipeline.load_segmentation_summary(cfg)
    prompt = pipeline.build_market_prompt(analysis, cfg, seg)
    prompt_path = pipeline.save_prompt(prompt, out_dir)

    return {
        "prompt_path": str(prompt_path.resolve()),
        "analysis_source": str(path.resolve()),
        "output_dir": str(out_dir.resolve()),
    }


def list_configs() -> dict[str, Any]:
    """List all ``market_config*.yaml`` files available in the project root.

    Useful for multi-indication setups where multiple config files exist.
    """
    configs = config.list_available_configs()
    return {
        "configs": configs,
        "default": str((config._project_root() / "market_config.yaml").resolve()),
    }


# ---------------------------------------------------------------------------
# Individual source query tools
# ---------------------------------------------------------------------------


def _resolve_cfg(args: SourceQueryArgs) -> dict[str, Any]:
    """Resolve config from indication + drugs (with auto-discovery fallback)."""
    cfg, _ = config.resolve_config_from_indication_and_drugs(
        indication=args.indication,
        drugs=args.drugs or {},
    )
    return cfg


def _collector_status(raw: dict, data_key: str) -> str:
    """Return a 3-way status: 'success' | 'no_data' | 'error'.

    - 'error'   : collector raised an exception (_meta.status == 'error')
    - 'no_data' : API responded but the primary data field is empty
    - 'success' : data was returned
    """
    meta_status = raw.get("_meta", {}).get("status", "unknown")
    if meta_status == "error":
        return "error"
    data = raw.get(data_key)
    if data is None:
        return "no_data"
    if isinstance(data, (list, dict)) and len(data) == 0:
        return "no_data"
    return "success"


def get_clinical_trials_tool(args: SourceQueryArgs) -> dict[str, Any]:
    """Query ClinicalTrials.gov for trials matching the indication.

    Returns a compact summary: trial counts by phase and status, top sponsors,
    and a sample of up to 10 recent trials. No raw study objects included.
    """
    cfg = _resolve_cfg(args)
    collector = ClinicalTrialsCollector(config=cfg, output_dir=None, save_raw=False)
    raw = collector.run()
    meta = raw.get("_meta", {})

    status = _collector_status(raw, "sample_trials")
    result: dict[str, Any] = {
        "source": "ClinicalTrials.gov",
        "indication": args.indication,
        "status": status,
        "total_trials": raw.get("total_trials", 0),
        "by_phase": raw.get("by_phase", {}),
        "by_status": raw.get("by_status", {}),
        "top_sponsors": raw.get("top_sponsors", [])[:10],
        "sample_trials": raw.get("sample_trials", [])[:10],
    }
    if status == "error":
        result["error"] = raw.get("_meta", {}).get("error", "Unknown error")
    return result


def get_publications_tool(args: SourceQueryArgs) -> dict[str, Any]:
    """Query PubMed for biomedical publications on the indication.

    Returns total article count, publication trend by year, top authors,
    and up to 10 recent article titles with journal and year.
    """
    cfg = _resolve_cfg(args)
    collector = PubMedCollector(config=cfg, output_dir=None, save_raw=False)
    raw = collector.run()
    meta = raw.get("_meta", {})

    status = _collector_status(raw, "recent_articles")
    result: dict[str, Any] = {
        "source": "PubMed",
        "indication": args.indication,
        "status": status,
        "total_articles": raw.get("total_unique_articles", 0),
        "date_range": raw.get("date_range", {}),
        "publication_trend_by_year": raw.get("publication_trend_by_year", []),
        "top_authors": raw.get("top_authors", [])[:10],
        "recent_articles": [
            {
                "pmid": a.get("pmid"),
                "title": a.get("title"),
                "journal": a.get("journal"),
                "year": a.get("year"),
            }
            for a in raw.get("recent_articles", [])[:10]
        ],
    }
    if status == "error":
        result["error"] = raw.get("_meta", {}).get("error", "Unknown error")
    return result


def get_adverse_events_tool(args: SourceQueryArgs) -> dict[str, Any]:
    """Query OpenFDA FAERS for adverse event reports for configured drugs.

    Returns per-drug adverse event counts and top reported reactions.
    Only covers US FDA-approved drugs. Checks up to 5 drugs.
    """
    cfg = _resolve_cfg(args)
    # Cap to 5 drugs — OpenFDA makes one API call per drug
    cfg["drugs"]["approved"] = cfg["drugs"].get("approved", [])[:5]
    collector = OpenFDACollector(config=cfg, output_dir=None, save_raw=False)
    raw = collector.run()
    meta = raw.get("_meta", {})

    profiles = raw.get("drug_safety_profiles", {})
    compact_profiles = {
        drug: {
            "total_reports": p.get("total_reports", 0),
            "top_reactions": p.get("top_adverse_events", [])[:10],
            "targeted_event_rates": p.get("targeted_event_rates", {}),
        }
        for drug, p in list(profiles.items())[:8]
    }

    status = _collector_status(raw, "drug_safety_profiles")
    result: dict[str, Any] = {
        "source": "OpenFDA FAERS",
        "indication": args.indication,
        "status": status,
        "drugs_with_reports": len([p for p in profiles.values() if p.get("total_reports", 0) > 0]),
        "drug_safety_profiles": compact_profiles,
    }
    if status == "error":
        result["error"] = raw.get("_meta", {}).get("error", "Unknown error")
    return result


def get_gene_targets_tool(args: SourceQueryArgs) -> dict[str, Any]:
    """Query Open Targets Platform for disease-gene target associations.

    Returns top associated targets with their evidence scores and known
    drug candidate counts per clinical stage.
    """
    cfg = _resolve_cfg(args)
    collector = OpenTargetsCollector(config=cfg, output_dir=None, save_raw=False)
    raw = collector.run()
    meta = raw.get("_meta", {})

    compact_targets = []
    for t in raw.get("target_profiles", []):
        known = t.get("known_drugs", {})
        compact_targets.append({
            "gene_symbol": t.get("gene_symbol"),
            "ensembl_id": t.get("ensembl_id"),
            "approved_name": t.get("target_info", {}).get("approvedName"),
            "biotype": t.get("target_info", {}).get("biotype"),
            "known_drugs_total": known.get("unique_drugs", 0),
            "drugs_by_stage": {
                k: v[:5] for k, v in list(known.get("drugs_by_phase", {}).items())[:4]
            },
        })

    status = _collector_status(raw, "target_profiles")
    result: dict[str, Any] = {
        "source": "Open Targets Platform",
        "indication": args.indication,
        "status": status,
        "targets_analyzed": raw.get("targets_analyzed", 0),
        "targets": compact_targets,
    }
    if status == "error":
        result["error"] = raw.get("_meta", {}).get("error", "Unknown error")
    return result


def get_drug_spending_tool(args: SourceQueryArgs) -> dict[str, Any]:
    """Query CMS Medicare Part D for US drug spending and utilisation data.

    Returns spending totals and claim counts per drug.
    Only covers outpatient drugs reimbursed under Medicare Part D.
    Checks up to 5 drugs to keep response time reasonable.
    """
    cfg = _resolve_cfg(args)
    # Cap to 5 drugs — CMS makes multiple API calls per drug
    cfg["drugs"]["approved"] = cfg["drugs"].get("approved", [])[:5]
    collector = CMSCollector(config=cfg, output_dir=None, save_raw=False)
    raw = collector.run()
    meta = raw.get("_meta", {})

    status = _collector_status(raw, "spending_summary")
    result: dict[str, Any] = {
        "source": "CMS Medicare Part D",
        "indication": args.indication,
        "status": status,
        "spending_summary": raw.get("spending_summary", [])[:10],
    }
    if status == "error":
        result["error"] = raw.get("_meta", {}).get("error", "Unknown error")
    return result


def _is_on_label(indication: str, indications_text: str) -> bool:
    """Return True if the indication appears to be covered by the label's indications text.

    Strategy:
    1. Check for the full phrase (e.g. "endometrial cancer").
    2. If not found, check the single longest word only if it is ≥ 9 chars —
       long enough to be indication-specific (e.g. "endometrial", "mesothelioma")
       but short generic words like "cancer" or "disease" are excluded.
    """
    if not indications_text:
        return False
    ind_lower = indication.lower()
    text_lower = indications_text.lower()
    if ind_lower in text_lower:
        return True
    # Use only the longest word as a distinctive signal — must be ≥ 9 chars
    words = ind_lower.split()
    if words:
        longest = max(words, key=len)
        if len(longest) >= 9:
            return longest in text_lower
    return False


def get_drug_labels_tool(args: SourceQueryArgs) -> dict[str, Any]:
    """Query DailyMed for US FDA-registered drug label information.

    Returns structured label data per drug: approved indications, key warnings,
    dosing, and contraindications. Only covers US-registered labels.
    Checks up to 5 drugs to keep response time reasonable.
    """
    cfg = _resolve_cfg(args)
    # Cap to 5 drugs — DailyMed makes sequential API calls per drug
    cfg["drugs"]["approved"] = cfg["drugs"].get("approved", [])[:5]
    collector = DailyMedCollector(config=cfg, output_dir=None, save_raw=False)
    raw = collector.run()

    compact_labels = {}
    for drug, label in raw.get("drug_labels", {}).items():
        sections = label.get("sections", {})
        indications_text = sections.get("indications_and_usage", "")
        compact_labels[drug] = {
            "label_title": label.get("label_title"),
            "on_label_for_indication": _is_on_label(args.indication, indications_text),
            "approved_indications_snippet": indications_text[:400],
            "sections": {
                k: v[:400] if isinstance(v, str) else v
                for k, v in sections.items()
            },
        }

    status = _collector_status(raw, "drug_labels")
    result: dict[str, Any] = {
        "source": "DailyMed",
        "indication": args.indication,
        "status": status,
        "drugs_found": raw.get("drugs_found", []),
        "drugs_missing": raw.get("drugs_missing", []),
        "drug_labels": compact_labels,
    }
    if status == "error":
        result["error"] = raw.get("_meta", {}).get("error", "Unknown error")
    return result
