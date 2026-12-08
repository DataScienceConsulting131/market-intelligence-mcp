"""Thin wrappers around the existing market intelligence pipeline modules.

These functions call into the existing market_intelligence.py,
analyze_market_data.py, and market_prompt_template.py modules without
duplicating business logic.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime
from pathlib import Path

# Ensure the market_intelligence package is on the path
_PACKAGE_ROOT = Path(__file__).parent.parent
if str(_PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_ROOT))

from analyze_market_data import analyze
from market_prompt_template import create_market_intelligence_prompt

from collectors import (
    ClinicalTrialsCollector,
    CMSCollector,
    DailyMedCollector,
    OpenFDACollector,
    OpenTargetsCollector,
    PubMedCollector,
)

logger = logging.getLogger("mcp.pipeline")

COLLECTOR_MAP = {
    "clinicaltrials": ClinicalTrialsCollector,
    "openfda": OpenFDACollector,
    "pubmed": PubMedCollector,
    "opentargets": OpenTargetsCollector,
    "cms": CMSCollector,
    "dailymed": DailyMedCollector,
}


def probe_all(config: dict, collector_names: list[str] | None = None) -> dict[str, dict]:
    """Run lightweight availability probes on all (or specific) data sources.

    Parameters
    ----------
    config : dict
        Parsed market_config.yaml contents.
    collector_names : list[str], optional
        Subset of collectors to probe. If None, probes all enabled collectors.

    Returns
    -------
    dict[str, dict]
        Mapping of collector name to its probe result dict.
        Each probe result contains: available (bool), message (str), sample (any).
    """
    results: dict[str, dict] = {}
    names = collector_names if collector_names else list(COLLECTOR_MAP.keys())

    for name in names:
        if name not in COLLECTOR_MAP:
            results[name] = {"available": False, "message": f"Unknown collector: {name}", "sample": None}
            continue

        collector = COLLECTOR_MAP[name](config=config, output_dir=None, save_raw=False)
        try:
            results[name] = collector.probe()
        except Exception as exc:
            results[name] = {"available": False, "message": f"Probe error: {exc}", "sample": None}

    return results


def run_all_collectors(
    config: dict,
    output_dir: Path | None = None,
    save_raw: bool = True,
) -> dict[str, dict]:
    """Run every enabled collector and return a dict of {name: result}.

    Parameters
    ----------
    config : dict
        Parsed market_config.yaml contents.
    output_dir : Path, optional
        Directory for raw JSON output (passed to each collector).
        Required when ``save_raw`` is True; ignored otherwise.
    save_raw : bool
        If True, each collector persists its raw result to ``output_dir``.
        If False, data stays in memory only (recommended for ephemeral /
        cloud deployments). Defaults to True.

    Returns
    -------
    dict[str, dict]
        Mapping of collector name to its result dict (including ``_meta``).
    """
    toggles = config.get("collectors", {})
    results: dict[str, dict] = {}

    for name, cls in COLLECTOR_MAP.items():
        enabled = toggles.get(name, True)
        if not enabled:
            logger.info("Collector [%s] disabled — skipping", name)
            continue

        collector = cls(config=config, output_dir=output_dir, save_raw=save_raw)
        results[name] = collector.run()

    return results


def run_specific_collectors(
    config: dict,
    output_dir: Path | None,
    collector_names: list[str],
    save_raw: bool = True,
) -> dict[str, dict]:
    """Run one or more named collectors.

    Parameters
    ----------
    config : dict
        Parsed market_config.yaml contents.
    output_dir : Path, optional
        Directory for raw JSON output. Required when ``save_raw`` is True.
    collector_names : list[str]
        List of collector keys to run
        (``clinicaltrials``, ``openfda``, ``pubmed``, ``opentargets``, ``cms``, ``dailymed``).
    save_raw : bool
        If True, each collector persists its raw result to ``output_dir``.
        If False, data stays in memory only. Defaults to True.

    Returns
    -------
    dict[str, dict]
        Mapping of collector name to result dict.

    Raises
    ------
    ValueError
        If a name in ``collector_names`` is not a valid collector key.
    """
    results: dict[str, dict] = {}
    for name in collector_names:
        if name not in COLLECTOR_MAP:
            raise ValueError(f"Unknown collector: {name}. Valid: {list(COLLECTOR_MAP.keys())}")
        cls = COLLECTOR_MAP[name]
        collector = cls(config=config, output_dir=output_dir, save_raw=save_raw)
        results[name] = collector.run()
    return results


def run_analysis(collector_results: dict[str, dict], config: dict) -> dict:
    """Run the analysis layer on collector outputs.

    Parameters
    ----------
    collector_results : dict[str, dict]
        Output of ``run_all_collectors`` or ``run_specific_collectors``.
    config : dict
        Parsed market_config.yaml contents.

    Returns
    -------
    dict
        Structured analysis dict — the same format returned by
        ``analyze_market_data.analyze()``.
    """
    return analyze(collector_results, config)


def build_market_prompt(
    analysis: dict,
    config: dict,
    segmentation_summary: str | None = None,
) -> str:
    """Build the AI narrative prompt from an analysis dict.

    Parameters
    ----------
    analysis : dict
        Output of ``run_analysis``.
    config : dict
        Parsed market_config.yaml contents (used here only to extract the
        ``segmentation_report`` path if ``segmentation_summary`` is not provided).
    segmentation_summary : str, optional
        Pre-extracted executive summary from the segmentation report.
        If not provided, the path in ``config.segmentation_report`` will be
        loaded by ``market_prompt_template``.

    Returns
    -------
    str
        The full Markdown prompt string.
    """
    return create_market_intelligence_prompt(
        analysis=analysis,
        segmentation_summary=segmentation_summary,
    )


def save_analysis(analysis: dict, output_dir: Path) -> Path:
    """Persist the analysis JSON to disk.

    Parameters
    ----------
    analysis : dict
        Output of ``run_analysis``.
    output_dir : Path
        Directory to write the file into.

    Returns
    -------
    Path
        Absolute path to the saved file.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = output_dir / f"market_intelligence_analysis_{ts}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(analysis, f, indent=2, default=str)
    logger.info("Analysis saved to %s", path)
    return path


def save_prompt(prompt: str, output_dir: Path) -> Path:
    """Persist the prompt Markdown to disk.

    Parameters
    ----------
    prompt : str
        Output of ``build_market_prompt``.
    output_dir : Path
        Directory to write the file into.

    Returns
    -------
    Path
        Absolute path to the saved file.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = output_dir / f"market_intelligence_prompt_{ts}.md"
    path.write_text(prompt, encoding="utf-8")
    logger.info("Prompt saved to %s", path)
    return path


def load_segmentation_summary(config: dict) -> str | None:
    """Load the Executive Summary from the segmentation report in config.

    Parameters
    ----------
    config : dict
        Parsed market_config.yaml contents.

    Returns
    -------
    str or None
        The extracted ``## Executive Summary`` section, or None if not found.
    """
    seg_path = config.get("segmentation_report")
    if not seg_path:
        return None
    path = Path(seg_path)
    if not path.exists():
        logger.warning("Segmentation report not found: %s", path)
        return None

    text = path.read_text(encoding="utf-8")
    marker_start = "## Executive Summary"
    marker_end = "\n---"
    idx_start = text.find(marker_start)
    if idx_start == -1:
        return text[:2000]
    idx_end = text.find(marker_end, idx_start + len(marker_start))
    if idx_end == -1:
        return text[idx_start : idx_start + 2000]
    return text[idx_start:idx_end].strip()


def get_pipeline_status(output_dir: Path) -> dict:
    """Inspect output/raw_data/ and report the most recent run's files and statuses.

    Parameters
    ----------
    output_dir : Path
        The ``output/`` directory (parent of ``raw_data/``).

    Returns
    -------
    dict
        Summary of the most recent raw data files and their collector statuses.
    """
    raw_dir = output_dir / "raw_data"
    if not raw_dir.exists():
        return {"status": "no_runs", "message": "No raw_data directory found."}

    collector_files: dict[str, list[str]] = {}
    for json_file in sorted(raw_dir.glob("*.json")):
        stem = json_file.stem
        # File pattern is: {collector_name}_{timestamp}
        parts = stem.rsplit("_", 1)
        if len(parts) == 2:
            collector = parts[0]
        else:
            collector = stem
        collector_files.setdefault(collector, []).append(json_file.name)

    latest_files: dict[str, str] = {}
    for collector, files in collector_files.items():
        latest = sorted(files, reverse=True)[0]
        latest_files[collector] = latest

    # Read statuses from the most recent files
    statuses: dict[str, dict] = {}
    for collector, fname in latest_files.items():
        try:
            data = json.loads((raw_dir / fname).read_text(encoding="utf-8"))
            meta = data.get("_meta", {})
            statuses[collector] = {
                "status": meta.get("status", "unknown"),
                "collected_at": meta.get("collected_at", ""),
                "error": meta.get("error"),
                "latest_file": fname,
            }
        except Exception:
            statuses[collector] = {
                "status": "unknown",
                "collected_at": "",
                "error": "Could not read file",
                "latest_file": fname,
            }

    return {
        "output_dir": str(output_dir.resolve()),
        "raw_data_dir": str(raw_dir.resolve()),
        "latest_files": latest_files,
        "collector_statuses": statuses,
    }
