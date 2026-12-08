"""
Market Intelligence Module — Orchestrator

Entry point that:
1. Loads the therapy context config (market_config.yaml)
2. Runs enabled data collectors in sequence
3. Aggregates results through the analysis layer
4. Generates an AI narrative prompt (and optionally calls Azure OpenAI)
5. Saves all outputs
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

import yaml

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

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("market_intelligence")

COLLECTOR_MAP = {
    "clinicaltrials": ClinicalTrialsCollector,
    "openfda": OpenFDACollector,
    "pubmed": PubMedCollector,
    "opentargets": OpenTargetsCollector,
    "cms": CMSCollector,
    "dailymed": DailyMedCollector,
}


def load_config(config_path: str | Path) -> dict:
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Config not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def run_collectors(config: dict, output_dir: Path) -> dict[str, dict]:
    """Run each enabled collector and return results keyed by name."""
    toggles = config.get("collectors", {})
    results: dict[str, dict] = {}

    for name, cls in COLLECTOR_MAP.items():
        enabled = toggles.get(name, True)
        if not enabled:
            logger.info("Collector [%s] disabled — skipping", name)
            continue

        collector = cls(config=config, output_dir=output_dir)
        results[name] = collector.run()

    return results


def load_segmentation_summary(config: dict) -> str | None:
    """If config points to a segmentation report, extract the Executive Summary."""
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
    return text[idx_start : idx_end].strip()


def save_prompt(prompt: str, output_dir: Path) -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = output_dir / f"market_intelligence_prompt_{ts}.md"
    path.write_text(prompt, encoding="utf-8")
    logger.info("Prompt saved to %s", path)
    return path


def save_analysis(analysis: dict, output_dir: Path) -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = output_dir / f"market_intelligence_analysis_{ts}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(analysis, f, indent=2, default=str)
    logger.info("Analysis saved to %s", path)
    return path


def main():
    parser = argparse.ArgumentParser(
        description="Market Intelligence Module — collects open-source data and generates a companion report prompt."
    )
    parser.add_argument(
        "--config",
        default="market_config.yaml",
        help="Path to market_config.yaml (default: market_config.yaml)",
    )
    parser.add_argument(
        "--output-dir",
        default="output",
        help="Output directory for raw data, analysis, and prompt (default: output)",
    )
    parser.add_argument(
        "--collectors-only",
        action="store_true",
        help="Run collectors and save raw data, skip analysis/prompt generation",
    )
    parser.add_argument(
        "--skip-collectors",
        action="store_true",
        help="Skip collectors and use existing raw data (expects analysis JSON)",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    output_dir = Path(args.output_dir)
    raw_data_dir = output_dir / "raw_data"
    raw_data_dir.mkdir(parents=True, exist_ok=True)

    indication = config.get("indication", {}).get("name", "Unknown")
    logger.info("=" * 70)
    logger.info("Market Intelligence Module")
    logger.info("Indication: %s", indication)
    logger.info("=" * 70)

    # Step 1: Collect
    if not args.skip_collectors:
        logger.info("STEP 1: Running data collectors")
        collector_results = run_collectors(config, raw_data_dir)
    else:
        logger.info("STEP 1: Skipped (--skip-collectors)")
        collector_results = {}

    if args.collectors_only:
        logger.info("Done (--collectors-only). Raw data in %s", raw_data_dir)
        return

    # Step 2: Analyze
    logger.info("STEP 2: Running analysis layer")
    analysis = analyze(collector_results, config)
    analysis_path = save_analysis(analysis, output_dir)

    # Step 3: Generate prompt
    logger.info("STEP 3: Generating AI narrative prompt")
    seg_summary = load_segmentation_summary(config)
    prompt = create_market_intelligence_prompt(
        analysis=analysis,
        segmentation_summary=seg_summary,
    )
    prompt_path = save_prompt(prompt, output_dir)

    # Summary
    logger.info("=" * 70)
    logger.info("COMPLETE")
    logger.info("  Analysis: %s", analysis_path)
    logger.info("  Prompt:   %s", prompt_path)
    logger.info("  Raw data: %s", raw_data_dir)
    logger.info("")
    logger.info("Next step: Feed the prompt file to your Azure OpenAI endpoint")
    logger.info("  (or any LLM) to generate the final Market Intelligence Report.")
    logger.info("=" * 70)


if __name__ == "__main__":
    main()
