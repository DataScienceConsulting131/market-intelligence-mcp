"""
Analysis layer for the Market Intelligence module.
Aggregates raw collector outputs into structured analysis tables
suitable for the AI narrative prompt.
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import datetime

logger = logging.getLogger(__name__)


def analyze(collector_results: dict[str, dict], config: dict) -> dict:
    """Aggregate all collector outputs into a single analysis dict.

    Parameters
    ----------
    collector_results : dict
        Mapping of collector name -> raw result dict from ``collector.run()``.
    config : dict
        The market_config.yaml contents.

    Returns
    -------
    dict
        Structured analysis with the following top-level keys:
        - indication_overview
        - competitive_landscape
        - safety_benchmarking
        - payer_market_access
        - literature_trends
        - target_validation
        - treatment_labels
    """

    analysis: dict = {
        "indication": config.get("indication", {}).get("name", "Unknown"),
        "report_title": config.get("report", {}).get("title", "Market Intelligence Report"),
        "generated_at": datetime.now().isoformat(),
    }

    ct = collector_results.get("clinicaltrials", {})
    fda = collector_results.get("openfda", {})
    pm = collector_results.get("pubmed", {})
    ot = collector_results.get("opentargets", {})
    cms = collector_results.get("cms", {})
    dm = collector_results.get("dailymed", {})

    analysis["competitive_landscape"] = _analyze_competitive(ct, config)
    analysis["safety_benchmarking"] = _analyze_safety(fda)
    analysis["literature_trends"] = _analyze_literature(pm)
    analysis["target_validation"] = _analyze_targets(ot)
    analysis["payer_market_access"] = _analyze_payer(cms)
    analysis["treatment_labels"] = _analyze_labels(dm)
    analysis["data_sources_summary"] = _data_sources_summary(collector_results)

    return analysis


# ======================================================================
# Section analysers
# ======================================================================


def _analyze_competitive(ct: dict, config: dict) -> dict:
    if _is_error(ct):
        return {"status": "unavailable", "reason": ct.get("_meta", {}).get("error", "")}

    by_phase = ct.get("by_phase", {})
    by_status = ct.get("by_status", {})
    top_sponsors = ct.get("top_sponsors", [])
    drug_trials = ct.get("drug_specific_trials", {})
    total = ct.get("total_trials", 0)

    phase_order = [
        "PHASE1", "PHASE2", "PHASE3", "PHASE4",
        "EARLY_PHASE1", "NOT_APPLICABLE",
    ]
    phase_summary = []
    for raw_phase, count in sorted(by_phase.items()):
        phase_summary.append({"phase": raw_phase, "count": count})

    approved_drugs = config.get("drugs", {}).get("approved", [])
    pipeline_drugs = config.get("drugs", {}).get("pipeline", [])

    competitor_matrix: list[dict] = []
    for drug in approved_drugs:
        name_lower = drug["name"].lower()
        trial_info = drug_trials.get(name_lower, {})
        competitor_matrix.append({
            "drug": drug["name"],
            "brands": drug.get("brand", []),
            "type": "approved",
            "active_trials": trial_info.get("count", 0),
        })
    for drug in pipeline_drugs:
        name_lower = drug["name"].lower()
        trial_info = drug_trials.get(name_lower, {})
        competitor_matrix.append({
            "drug": drug["name"],
            "sponsor": drug.get("sponsor", ""),
            "type": "pipeline",
            "active_trials": trial_info.get("count", 0),
        })

    return {
        "total_trials": total,
        "by_phase": phase_summary,
        "by_status": dict(by_status),
        "top_sponsors": top_sponsors[:10],
        "competitor_matrix": competitor_matrix,
        "sample_trials": ct.get("sample_trials", [])[:10],
    }


def _analyze_safety(fda: dict) -> dict:
    if _is_error(fda):
        return {"status": "unavailable", "reason": fda.get("_meta", {}).get("error", "")}

    profiles = fda.get("drug_safety_profiles", {})
    comparison = fda.get("comparison_table", [])

    drug_summaries: list[dict] = []
    for drug_name, profile in profiles.items():
        top_events = profile.get("top_adverse_events", [])[:10]
        drug_summaries.append({
            "drug": drug_name,
            "brands": profile.get("brands", []),
            "total_reports": profile.get("total_reports", 0),
            "top_adverse_events": [
                {"event": e["term"], "count": e["count"]}
                for e in top_events
            ],
        })

    return {
        "drug_summaries": drug_summaries,
        "comparison_table": comparison,
    }


def _analyze_literature(pm: dict) -> dict:
    if _is_error(pm):
        return {"status": "unavailable", "reason": pm.get("_meta", {}).get("error", "")}

    return {
        "total_articles": pm.get("total_unique_articles", 0),
        "search_terms": pm.get("search_terms", []),
        "publication_trend": pm.get("publication_trend_by_year", []),
        "top_authors": pm.get("top_authors", [])[:15],
        "recent_articles": pm.get("recent_articles", [])[:15],
    }


def _analyze_targets(ot: dict) -> dict:
    if _is_error(ot):
        return {"status": "unavailable", "reason": ot.get("_meta", {}).get("error", "")}

    profiles = ot.get("target_profiles", [])
    summaries: list[dict] = []

    for tp in profiles:
        info = tp.get("target_info", {})
        assoc = tp.get("disease_associations", [])
        drugs = tp.get("known_drugs", {})

        top_diseases = [
            {
                "disease": a["disease_name"],
                "score": round(a["overall_score"], 3),
            }
            for a in sorted(assoc, key=lambda x: x["overall_score"], reverse=True)[:10]
        ]

        summaries.append({
            "gene_symbol": tp.get("gene_symbol", ""),
            "approved_name": info.get("approvedName", ""),
            "function": (info.get("functionDescriptions") or [""])[0][:500],
            "top_disease_associations": top_diseases,
            "unique_drugs": drugs.get("unique_drugs", 0),
            "unique_diseases": drugs.get("unique_diseases", 0),
            "drugs_by_phase": drugs.get("drugs_by_phase", {}),
        })

    return {
        "targets_analyzed": len(summaries),
        "target_summaries": summaries,
    }


def _analyze_payer(cms: dict) -> dict:
    if _is_error(cms):
        return {"status": "unavailable", "reason": cms.get("_meta", {}).get("error", "")}

    return {
        "spending_summary": cms.get("spending_summary", []),
    }


def _analyze_labels(dm: dict) -> dict:
    if _is_error(dm):
        return {"status": "unavailable", "reason": dm.get("_meta", {}).get("error", "")}

    labels = dm.get("drug_labels", {})
    summaries: list[dict] = []

    for generic, label in labels.items():
        sections = label.get("sections", {})
        summaries.append({
            "drug": generic,
            "label_title": label.get("label_title", ""),
            "has_boxed_warning": "boxed_warning" in sections,
            "indications_snippet": (sections.get("indications_and_usage", ""))[:500],
            "warnings_snippet": (
                sections.get("boxed_warning", "")
                or sections.get("warnings_and_precautions", "")
                or sections.get("warnings", "")
            )[:500],
            "dosing_snippet": (sections.get("dosage_and_administration", ""))[:500],
            "contraindications_snippet": (sections.get("contraindications", ""))[:300],
            "adverse_reactions_snippet": (sections.get("adverse_reactions", ""))[:500],
            "sections_found": label.get("sections_found", []),
        })

    return {
        "drugs_found": dm.get("drugs_found", []),
        "drugs_missing": dm.get("drugs_missing", []),
        "label_summaries": summaries,
    }


# ======================================================================
# Helpers
# ======================================================================


def _data_sources_summary(results: dict[str, dict]) -> list[dict]:
    summary = []
    for name, data in results.items():
        meta = data.get("_meta", {})
        summary.append({
            "source": name,
            "status": meta.get("status", "unknown"),
            "collected_at": meta.get("collected_at", ""),
            "error": meta.get("error"),
        })
    return summary


def _is_error(data: dict) -> bool:
    return data.get("_meta", {}).get("status") == "error"
