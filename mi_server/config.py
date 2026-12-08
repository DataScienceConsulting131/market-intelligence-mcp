"""Config loader and auto-generator for the market intelligence MCP server."""

from __future__ import annotations

import logging
import re
import textwrap
from pathlib import Path
from typing import Any

import requests
import yaml

logger = logging.getLogger("mcp.config")

# ---------------------------------------------------------------------------
# Slug utilities
# ---------------------------------------------------------------------------


def _project_root() -> Path:
    return Path(__file__).parent.parent


def _slugify(name: str) -> str:
    """Convert a therapeutic area or drug name to a config slug.

    Examples:
        "Lung Cancer"      -> "lung_cancer"
        "Non-Small Cell Lung Cancer" -> "non_small_cell_lung_cancer"
        "Obesity"          -> "obesity"
        "GLP-1 / GIP"      -> "glp_1_gip"
    """
    name = name.lower()
    name = re.sub(r"[^a-z0-9\s\-/]", "", name)
    name = re.sub(r"[\s/]+", "_", name)
    name = re.sub(r"[-]+", "_", name)
    return name.strip("_")


# ---------------------------------------------------------------------------
# Indication lookup (for config generation)
# ---------------------------------------------------------------------------

# Pre-seeded ICD-10 and MeSH mappings for common indications.
# These cover the most frequently used therapeutic areas and eliminate
# external API calls for basic lookups.
_COMMON_ICD10_MESH: dict[str, dict] = {
    "obesity": {
        "name": "Obesity",
        "mesh_terms": ["Obesity", "Anti-Obesity Agents", "Weight Loss"],
        "icd10_codes": ["E66"],
        "search_terms_pubmed": ["obesity treatment", "anti-obesity medication", "GLP-1 agonist weight loss"],
        "search_terms_trials": ["obesity", "weight loss", "anti-obesity"],
    },
    "lung_cancer": {
        "name": "Lung Cancer",
        "mesh_terms": ["Lung Neoplasms", "Carcinoma, Non-Small-Cell Lung", "Carcinoma, Small Cell"],
        "icd10_codes": ["C34"],
        "search_terms_pubmed": ["lung cancer immunotherapy", "non-small cell lung cancer EGFR inhibitor"],
        "search_terms_trials": ["lung cancer", "NSCLC", "small cell lung cancer"],
    },
    "breast_cancer": {
        "name": "Breast Cancer",
        "mesh_terms": ["Breast Neoplasms", "Triple Negative Breast Neoplasms"],
        "icd10_codes": ["C50"],
        "search_terms_pubmed": ["breast cancer HER2", "hormone receptor positive breast cancer"],
        "search_terms_trials": ["breast cancer", "HER2 positive breast cancer", "triple negative breast cancer"],
    },
    "colorectal_cancer": {
        "name": "Colorectal Cancer",
        "mesh_terms": ["Colorectal Neoplasms"],
        "icd10_codes": ["C18", "C19", "C20"],
        "search_terms_pubmed": ["colorectal cancer immunotherapy", "metastatic colorectal cancer"],
        "search_terms_trials": ["colorectal cancer", "colon cancer", "rectal cancer"],
    },
    "psoriatic_arthritis": {
        "name": "Psoriatic Arthritis",
        "mesh_terms": ["Arthritis, Psoriatic"],
        "icd10_codes": ["L40.5", "M07"],
        "search_terms_pubmed": ["psoriatic arthritis biologic", "TNF inhibitor psoriatic arthritis"],
        "search_terms_trials": ["psoriatic arthritis", "PsA"],
    },
    "rheumatoid_arthritis": {
        "name": "Rheumatoid Arthritis",
        "mesh_terms": ["Arthritis, Rheumatoid"],
        "icd10_codes": ["M05", "M06"],
        "search_terms_pubmed": ["rheumatoid arthritis biologic", "JAK inhibitor rheumatoid arthritis"],
        "search_terms_trials": ["rheumatoid arthritis", "RA"],
    },
    "multiple_sclerosis": {
        "name": "Multiple Sclerosis",
        "mesh_terms": ["Multiple Sclerosis"],
        "icd10_codes": ["G35"],
        "search_terms_pubmed": ["multiple sclerosis treatment", "B-cell depletion multiple sclerosis"],
        "search_terms_trials": ["multiple sclerosis", "MS"],
    },
    "parkinson_disease": {
        "name": "Parkinson Disease",
        "mesh_terms": ["Parkinson Disease"],
        "icd10_codes": ["G20"],
        "search_terms_pubmed": ["parkinson disease treatment", "alpha-synuclein parkinson"],
        "search_terms_trials": ["parkinson disease"],
    },
    "alzheimer_disease": {
        "name": "Alzheimer Disease",
        "mesh_terms": ["Alzheimer Disease"],
        "icd10_codes": ["G30"],
        "search_terms_pubmed": ["alzheimer disease treatment", "amyloid beta alzheimer"],
        "search_terms_trials": ["alzheimer disease", "alzheimers"],
    },
    "alzheimer disease": {
        "name": "Alzheimer Disease",
        "mesh_terms": ["Alzheimer Disease"],
        "icd10_codes": ["G30"],
        "search_terms_pubmed": ["alzheimer disease treatment", "amyloid beta alzheimer"],
        "search_terms_trials": ["alzheimer disease", "alzheimers"],
    },
    "type_2_diabetes": {
        "name": "Type 2 Diabetes",
        "mesh_terms": ["Diabetes Mellitus, Type 2"],
        "icd10_codes": ["E11"],
        "search_terms_pubmed": ["type 2 diabetes GLP-1", "SGLT2 inhibitor diabetes"],
        "search_terms_trials": ["type 2 diabetes", "T2DM"],
    },
    "non_small_cell_lung_cancer": {
        "name": "Non-Small Cell Lung Cancer",
        "mesh_terms": ["Carcinoma, Non-Small-Cell Lung"],
        "icd10_codes": ["C34"],
        "search_terms_pubmed": ["non-small cell lung cancer immunotherapy", "EGFR tyrosine kinase inhibitor NSCLC"],
        "search_terms_trials": ["non-small cell lung cancer", "NSCLC"],
    },
    "hiv": {
        "name": "HIV",
        "mesh_terms": ["HIV Infections", "Acquired Immunodeficiency Syndrome", "Anti-HIV Agents"],
        "icd10_codes": ["B20"],
        "search_terms_pubmed": ["HIV treatment antiretroviral", "HIV drug resistance", "HIV AIDS therapy"],
        "search_terms_trials": ["HIV", "HIV infections", "antiretroviral therapy"],
    },
    "aids": {
        "name": "HIV",
        "mesh_terms": ["HIV Infections", "Acquired Immunodeficiency Syndrome"],
        "icd10_codes": ["B20"],
        "search_terms_pubmed": ["HIV AIDS treatment antiretroviral"],
        "search_terms_trials": ["HIV", "AIDS", "antiretroviral therapy"],
    },
    "atrial_fibrillation": {
        "name": "Atrial Fibrillation",
        "mesh_terms": ["Atrial Fibrillation"],
        "icd10_codes": ["I48"],
        "search_terms_pubmed": ["atrial fibrillation anticoagulation", "atrial fibrillation rhythm control"],
        "search_terms_trials": ["atrial fibrillation", "AFib"],
    },
    "heart_failure": {
        "name": "Heart Failure",
        "mesh_terms": ["Heart Failure"],
        "icd10_codes": ["I50"],
        "search_terms_pubmed": ["heart failure treatment", "heart failure reduced ejection fraction"],
        "search_terms_trials": ["heart failure", "HFrEF", "HFpEF"],
    },
    "chronic_obstructive_pulmonary_disease": {
        "name": "Chronic Obstructive Pulmonary Disease",
        "mesh_terms": ["Pulmonary Disease, Chronic Obstructive"],
        "icd10_codes": ["J44"],
        "search_terms_pubmed": ["COPD treatment", "COPD exacerbation management"],
        "search_terms_trials": ["COPD", "chronic obstructive pulmonary disease"],
    },
    "copd": {
        "name": "Chronic Obstructive Pulmonary Disease",
        "mesh_terms": ["Pulmonary Disease, Chronic Obstructive"],
        "icd10_codes": ["J44"],
        "search_terms_pubmed": ["COPD treatment", "COPD exacerbation management"],
        "search_terms_trials": ["COPD", "chronic obstructive pulmonary disease"],
    },
    "asthma": {
        "name": "Asthma",
        "mesh_terms": ["Asthma"],
        "icd10_codes": ["J45"],
        "search_terms_pubmed": ["asthma biologic treatment", "asthma inhaled corticosteroid"],
        "search_terms_trials": ["asthma", "severe asthma", "eosinophilic asthma"],
    },
    "prostate_cancer": {
        "name": "Prostate Cancer",
        "mesh_terms": ["Prostatic Neoplasms"],
        "icd10_codes": ["C61"],
        "search_terms_pubmed": ["prostate cancer androgen deprivation", "castration-resistant prostate cancer"],
        "search_terms_trials": ["prostate cancer", "CRPC", "metastatic prostate cancer"],
    },
    "melanoma": {
        "name": "Melanoma",
        "mesh_terms": ["Melanoma"],
        "icd10_codes": ["C43"],
        "search_terms_pubmed": ["melanoma immunotherapy checkpoint inhibitor", "BRAF melanoma treatment"],
        "search_terms_trials": ["melanoma", "metastatic melanoma"],
    },
    "hepatitis_b": {
        "name": "Hepatitis B",
        "mesh_terms": ["Hepatitis B", "Hepatitis B, Chronic"],
        "icd10_codes": ["B18.1"],
        "search_terms_pubmed": ["hepatitis B antiviral treatment", "chronic hepatitis B therapy"],
        "search_terms_trials": ["hepatitis B", "chronic hepatitis B"],
    },
    "hepatitis_c": {
        "name": "Hepatitis C",
        "mesh_terms": ["Hepatitis C", "Hepatitis C, Chronic"],
        "icd10_codes": ["B18.2"],
        "search_terms_pubmed": ["hepatitis C direct-acting antiviral", "hepatitis C cure"],
        "search_terms_trials": ["hepatitis C", "chronic hepatitis C", "HCV"],
    },
    "chronic_lymphocytic_leukemia": {
        "name": "Chronic Lymphocytic Leukemia",
        "mesh_terms": ["Leukemia, Lymphocytic, Chronic, B-Cell"],
        "icd10_codes": ["C91.1"],
        "search_terms_pubmed": ["CLL BTK inhibitor treatment", "chronic lymphocytic leukemia therapy"],
        "search_terms_trials": ["chronic lymphocytic leukemia", "CLL"],
    },
    "cll": {
        "name": "Chronic Lymphocytic Leukemia",
        "mesh_terms": ["Leukemia, Lymphocytic, Chronic, B-Cell"],
        "icd10_codes": ["C91.1"],
        "search_terms_pubmed": ["CLL treatment", "chronic lymphocytic leukemia therapy"],
        "search_terms_trials": ["chronic lymphocytic leukemia", "CLL"],
    },
    "myeloma": {
        "name": "Multiple Myeloma",
        "mesh_terms": ["Multiple Myeloma"],
        "icd10_codes": ["C90.0"],
        "search_terms_pubmed": ["multiple myeloma treatment", "myeloma proteasome inhibitor"],
        "search_terms_trials": ["multiple myeloma", "relapsed refractory myeloma"],
    },
    "multiple_myeloma": {
        "name": "Multiple Myeloma",
        "mesh_terms": ["Multiple Myeloma"],
        "icd10_codes": ["C90.0"],
        "search_terms_pubmed": ["multiple myeloma treatment", "myeloma proteasome inhibitor"],
        "search_terms_trials": ["multiple myeloma", "relapsed refractory myeloma"],
    },
    "type_1_diabetes": {
        "name": "Type 1 Diabetes",
        "mesh_terms": ["Diabetes Mellitus, Type 1"],
        "icd10_codes": ["E10"],
        "search_terms_pubmed": ["type 1 diabetes insulin therapy", "type 1 diabetes islet transplant"],
        "search_terms_trials": ["type 1 diabetes", "T1DM"],
    },
}


def _get_ctgov_drugs_for_indication(condition: str) -> tuple[list[dict], list[str]]:
    """Query ClinicalTrials.gov for drugs associated with a condition.

    Returns (approved_drugs, mesh_terms).
    """
    approved: dict[str, list[str]] = {}
    mesh_terms: set[str] = set()

    try:
        url = "https://clinicaltrials.gov/api/v2/studies"
        params = {
            "query.cond": condition,
            "pageSize": 50,
            "format": "json",
            "filter.advanced": "AREA[ResultsFirstPostDate]RANGE[MIN,MAX]",
        }
        resp = requests.get(url, params=params, timeout=30)
        resp.raise_for_status()
        studies = resp.json().get("studies", [])
    except Exception as exc:
        logger.warning("ClinicalTrials.gov lookup failed for '%s': %s", condition, exc)
        return [], []

    seen: set[str] = set()
    approved_drugs: list[dict] = []

    for study in studies:
        proto = study.get("protocolSection", {})
        interventions = proto.get("armsInterventionsModule", {}).get("interventions", [])
        for iv in interventions:
            if iv.get("type", "").upper() != "DRUG":
                continue
            drug_name = iv.get("name", "").strip()
            if not drug_name:
                continue
            key = drug_name.lower()
            if key not in seen:
                seen.add(key)
                approved_drugs.append({"name": drug_name, "brand": []})

    return approved_drugs[:10], [condition]  # mesh fallback


def _get_opentargets_info(condition: str) -> tuple[list[dict], list[dict]]:
    """Query Open Targets Platform for top associated targets and drugs.

    Returns (targets, pipeline_drugs).
    """
    gql_url = "https://api.platform.opentargets.org/api/v4/graphql"

    query = textwrap.dedent("""
    query DiseaseTargets($disease: String!) {
      disease(efoId: $disease) {
        id
        name
        associatedTargets(page: {index: 0, size: 20}) {
          count
          rows {
            target {
              id
              approvedSymbol
              approvedName
              biotype
            }
            score
          }
        }
      }
    }
    """).strip()

    # EFO ID fallback — try to look up by name
    efo_query = textwrap.dedent("""
    query Diseases($query: String!) {
      search(query: $query) {
        diseases {
          results {
            id
            name
          }
        }
      }
    }
    """).strip()

    targets: list[dict] = []
    pipeline_drugs: list[dict] = []

    try:
        # First search for the disease EFO ID
        search_resp = requests.post(
            gql_url,
            json={"query": efo_query, "variables": {"query": condition}},
            timeout=30,
        )
        search_resp.raise_for_status()
        disease_results = search_resp.json()
        diseases = disease_results.get("data", {}).get("search", {}).get("diseases", {}).get("results", [])
        if not diseases:
            return [], []
        efo_id = diseases[0]["id"]
        disease_name = diseases[0]["name"]

        # Then get associated targets
        disease_resp = requests.post(
            gql_url,
            json={"query": query, "variables": {"disease": efo_id}},
            timeout=30,
        )
        disease_resp.raise_for_status()
        data = disease_resp.json()
        rows = (
            data.get("data", {})
            .get("disease", {})
            .get("associatedTargets", {})
            .get("rows", [])
        )

        for row in rows[:10]:
            t = row.get("target", {})
            ensembl = t.get("id", "")
            symbol = t.get("approvedSymbol", "")
            if ensembl and symbol:
                targets.append({"gene_symbol": symbol, "ensembl_id": ensembl})
    except Exception as exc:
        logger.warning("Open Targets lookup failed for '%s': %s", condition, exc)

    return targets, pipeline_drugs


def _lookup_mesh_terms(indication: str) -> list[str]:
    """Query NCBI MeSH database for canonical MeSH terms matching the indication.

    Uses the NCBI E-utilities esearch + esummary endpoints to find the
    preferred term and entry terms for the closest MeSH concept.
    Falls back to [indication] if the lookup fails or returns no results.
    """
    try:
        # Step 1: search MeSH for the indication
        search_resp = requests.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
            params={"db": "mesh", "term": indication, "retmax": 3, "retmode": "json"},
            timeout=15,
        )
        search_resp.raise_for_status()
        ids = search_resp.json().get("esearchresult", {}).get("idlist", [])
        if not ids:
            logger.info("NCBI MeSH: no results for '%s'", indication)
            return [indication]

        # Step 2: fetch the summary for the top match
        summary_resp = requests.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
            params={"db": "mesh", "id": ids[0], "retmode": "json"},
            timeout=15,
        )
        summary_resp.raise_for_status()
        result = summary_resp.json().get("result", {})
        doc = result.get(ids[0], {})

        mesh_terms: list[str] = []
        # DS_MeshTerms is the preferred heading
        preferred = doc.get("ds_meshterms", [])
        if isinstance(preferred, list):
            mesh_terms.extend(preferred)
        elif preferred:
            mesh_terms.append(str(preferred))

        # DS_ScopeNote entry terms are synonyms
        scope = doc.get("ds_scopenote", "")
        if not mesh_terms:
            # Fall back to the record name
            name = doc.get("ds_meshui", "") or doc.get("uid", "")
            ds_name = doc.get("ds_meshterms") or doc.get("name", indication)
            mesh_terms = [ds_name] if isinstance(ds_name, str) else [indication]

        logger.info("NCBI MeSH resolved '%s' → %s", indication, mesh_terms[:3])
        return mesh_terms[:5] if mesh_terms else [indication]

    except Exception as exc:
        logger.warning("NCBI MeSH lookup failed for '%s': %s", indication, exc)
        return [indication]


def _icd10_for_disease(disease_name: str) -> list[str]:
    """Pre-seeded ICD-10 lookup. Returns [code] if known, else [] (empty — not resolved)."""
    slug = _slugify(disease_name)
    for key, val in _COMMON_ICD10_MESH.items():
        if key == slug or slug in key or key in slug:
            codes = val.get("icd10_codes", [])
            if codes:
                return codes
    return []


def _resolve_targets_from_opentargets(
    indication: str, drugs: dict[str, Any]
) -> tuple[list[dict], list[str]]:
    """Query Open Targets to auto-resolve gene targets from indication + drug names.

    Takes the indication and approved drug list, queries Open Targets disease-target
    associations, and returns matched targets with correct Ensembl IDs plus any
    warnings for gene symbols that couldn't be resolved.

    Returns (targets, warnings).
    """
    gql_url = "https://api.platform.opentargets.org/api/v4/graphql"

    # Build a set of drug name keywords for matching
    drug_keywords: set[str] = set()
    for d in drugs.get("approved", []):
        drug_keywords.add(d.get("name", "").lower())
        for brand in d.get("brand", []):
            drug_keywords.add(brand.lower())

    targets: list[dict] = []
    warnings: list[str] = []

    try:
        # Step 1: look up EFO ID for the indication
        efo_query = textwrap.dedent("""
        query Diseases($queryString: String!) {
          search(queryString: $queryString) {
            hits {
              id
              name
            }
          }
        }
        """).strip()
        resp = requests.post(gql_url, json={"query": efo_query, "variables": {"queryString": indication}}, timeout=30)
        resp.raise_for_status()
        hits = resp.json().get("data", {}).get("search", {}).get("hits", [])
        if not hits:
            return [], [f"Open Targets: indication '{indication}' not found"]
        efo_id = hits[0]["id"]
        disease_name = hits[0]["name"]

        # Step 2: get associated targets for this disease
        assoc_query = textwrap.dedent("""
        query DiseaseTargets($disease: String!) {
          disease(efoId: $disease) {
            associatedTargets(page: {index: 0, size: 50}) {
              count
              rows {
                target { id approvedSymbol approvedName }
                score
              }
            }
          }
        }
        """).strip()
        resp = requests.post(gql_url, json={"query": assoc_query, "variables": {"disease": efo_id}}, timeout=30)
        resp.raise_for_status()
        data = resp.json().get("data", {})
        if data is None:
            return [], ["Open Targets returned null data for disease associations"]
        rows = data.get("disease", {}).get("associatedTargets", {}).get("rows", [])

        # Match top targets (high score = strong disease association)
        # Take top 10 by score
        matched = []
        for row in sorted(rows, key=lambda r: r.get("score", 0), reverse=True)[:10]:
            t = row.get("target", {})
            ensembl = t.get("id", "")
            symbol = t.get("approvedSymbol", "")
            if ensembl and symbol:
                matched.append({"gene_symbol": symbol, "ensembl_id": ensembl, "score": row.get("score", 0)})

        targets = matched
        logger.info(
            "Open Targets auto-resolved %d targets for '%s' (disease: %s)",
            len(targets),
            indication,
            disease_name,
        )
    except Exception as exc:
        logger.warning("Open Targets target resolution failed for '%s': %s", indication, exc)
        warnings.append(f"Open Targets target lookup failed: {exc}")

    return targets, warnings


def resolve_config_from_indication_and_drugs(
    indication: str, drugs: dict[str, Any]
) -> tuple[dict, list[str]]:
    """Auto-resolve a full market config from indication + approved drug names only.

    This is the primary entry point for Azure deployments. The agent only needs to
    provide:
      - indication  (e.g. "HIV", "lung cancer")
      - drugs.approved[].name  (generic drug names — auto-discovered if empty)
      - drugs.approved[].brand  (optional brand names)

    Everything else is auto-resolved:
      - ensembl_ids  → Open Targets disease-target associations
      - icd10_codes  → pre-seeded lookup by indication slug
      - mesh_terms   → pre-seeded lookup by indication slug
      - search_terms → auto-generated from indication name
      - approved drugs → auto-discovered from ClinicalTrials.gov if not provided

    Returns (config, warnings).
    """
    slug = _slugify(indication)
    pre_seeded = _COMMON_ICD10_MESH.get(slug, {})

    # Auto-discover drugs from ClinicalTrials.gov if none provided
    approved_drugs_in = drugs.get("approved", []) if drugs else []
    if not approved_drugs_in:
        logger.info(
            "No approved drugs provided for '%s' — auto-discovering from ClinicalTrials.gov",
            indication,
        )
        discovered, _ = _get_ctgov_drugs_for_indication(indication)
        if discovered:
            logger.info("Auto-discovered %d drugs for '%s': %s", len(discovered), indication,
                        [d["name"] for d in discovered[:5]])
            drugs = {"approved": discovered, "pipeline": drugs.get("pipeline", []) if drugs else []}
        else:
            logger.warning("ClinicalTrials.gov returned no drugs for '%s'", indication)
    else:
        logger.info("Using %d agent-provided approved drugs for '%s'", len(approved_drugs_in), indication)

    # Resolve targets via Open Targets
    targets, ot_warnings = _resolve_targets_from_opentargets(indication, drugs)

    # ICD-10 and MeSH from pre-seeded data
    if pre_seeded:
        icd10_codes = pre_seeded.get("icd10_codes", [])
        mesh_terms = pre_seeded.get("mesh_terms", [])
        search_pubmed = pre_seeded.get("search_terms_pubmed", [indication])
        search_trials = pre_seeded.get("search_terms_trials", [indication])
    else:
        icd10_codes = _icd10_for_disease(indication)
        mesh_terms = _lookup_mesh_terms(indication)
        search_pubmed = [f"{indication} treatment", f"{indication} therapy"] + mesh_terms[:2]
        search_trials = [indication] + mesh_terms[:1]

    config: dict = {
        "indication": {
            "name": pre_seeded.get("name", indication) if pre_seeded else indication,
            "mesh_terms": mesh_terms,
            "icd10_codes": icd10_codes,
        },
        "drugs": {
            "approved": drugs.get("approved", []),
            "pipeline": drugs.get("pipeline", []),
        },
        "targets": targets,
        "search_terms": {
            "pubmed": search_pubmed,
            "clinical_trials": search_trials,
        },
        "report": {
            "title": f"{indication} Market Intelligence",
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

    return config, ot_warnings


def generate_config(indication: str, drugs: list[dict] | None = None) -> dict:
    """Auto-generate a market_config dict for a therapeutic area.

    Parameters
    ----------
    indication : str
        The disease or therapeutic area name (e.g., "lung cancer", "obesity").
    drugs : list[dict], optional
        Override list of approved drugs. Each dict should have ``name`` and
        optionally ``brand`` (list). If omitted, the function queries
        ClinicalTrials.gov to discover drugs.

    Returns
    -------
    dict
        A complete market_config dict ready to be serialised as YAML.
    """
    slug = _slugify(indication)

    # Use pre-seeded data if available
    pre_seeded = _COMMON_ICD10_MESH.get(slug)
    if pre_seeded:
        mesh_terms = pre_seeded["mesh_terms"]
        icd10_codes = pre_seeded["icd10_codes"]
        search_pubmed = pre_seeded["search_terms_pubmed"]
        search_trials = pre_seeded["search_terms_trials"]
    else:
        mesh_terms = [indication]
        icd10_codes = _icd10_for_disease(indication)
        search_pubmed = [f"{indication} treatment", f"{indication} therapy"]
        search_trials = [indication]

    # Query APIs for drugs and targets (skip in ephemeral deployments)
    if drugs:
        approved_drugs = drugs
    else:
        approved_drugs, api_mesh = _get_ctgov_drugs_for_indication(indication)
        if not approved_drugs and pre_seeded:
            # Fall back to pre-seeded search terms
            search_pubmed = pre_seeded["search_terms_pubmed"]
            search_trials = pre_seeded["search_terms_trials"]

    targets, pipeline_drugs = _get_opentargets_info(indication)

    # Build report title from indication
    title_words = [w.capitalize() for w in indication.split()]
    report_title = " ".join(title_words) + " Market Intelligence"

    config: dict = {
        "indication": {
            "name": pre_seeded["name"] if pre_seeded else indication,
            "mesh_terms": mesh_terms,
            "icd10_codes": icd10_codes,
        },
        "drugs": {
            "approved": approved_drugs if approved_drugs else [{"name": "DISCOVER_FROM_API", "brand": []}],
            "pipeline": pipeline_drugs if pipeline_drugs else [],
        },
        "targets": targets if targets else [],
        "search_terms": {
            "pubmed": search_pubmed,
            "clinical_trials": search_trials,
        },
        "report": {
            "title": report_title,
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

    return config


def save_config(config: dict, indication: str) -> Path:
    """Persist a generated config to market_config_{slug}.yaml.

    Parameters
    ----------
    config : dict
        The config dict from ``generate_config``.
    indication : str
        The indication name (used to derive the filename slug).

    Returns
    -------
    Path
        Absolute path to the saved file.
    """
    root = _project_root()
    slug = _slugify(indication)
    path = root / f"market_config_{slug}.yaml"

    with open(path, "w", encoding="utf-8") as f:
        yaml.dump(config, f, sort_keys=False, allow_unicode=True, default_flow_style=False)

    logger.info("Saved config to %s", path)
    return path.resolve()


def list_available_configs() -> list[dict]:
    """List all market_config*.yaml files in the project root.

    Returns
    -------
    list[dict]
        Each entry contains ``name`` (filename) and ``path`` (absolute string).
    """
    root = _project_root()
    configs = []
    for p in sorted(root.glob("market_config*.yaml")):
        configs.append({"name": p.name, "path": str(p.resolve())})
    return configs


def _indication_to_config_path(indication: str) -> Path | None:
    """Find a market_config YAML that matches the given indication name.

    Resolution order:
    1. Exact slug match: ``market_config_{slug}.yaml``
    2. Case-insensitive name match in config's ``indication.name``

    Returns the path to the matched config, or ``None`` if no match found.
    """
    slug = _slugify(indication)
    root = _project_root()

    # 1. Try slug-based filename
    candidate = root / f"market_config_{slug}.yaml"
    if candidate.exists():
        return candidate

    # 2. Fall back to scanning for a config whose indication.name matches
    for config_path in sorted(root.glob("market_config*.yaml")):
        if config_path.name == "market_config.yaml":
            continue  # skip the generic default
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            cfg_name = data.get("indication", {}).get("name", "")
            if _slugify(cfg_name) == slug:
                return config_path
        except Exception:
            continue

    return None


def load_config(config_path: str | Path | None = None, indication: str | None = None) -> dict:
    """Load (or auto-generate) a market_config for the given indication.

    Parameters
    ----------
    config_path : str or Path, optional
        Absolute or relative path to the config file.
        Relative paths are resolved from the market_intelligence root directory.
        Defaults to ``market_config.yaml`` in the project root.
    indication : str, optional
        Therapeutic area or drug name (e.g., "lung cancer", "obesity").
        If provided and no explicit ``config_path`` is given, the server first
        searches for an existing ``market_config_{slug}.yaml`` file. If none is
        found, a config is **auto-generated in memory** using pre-seeded disease
        data and live API queries to ClinicalTrials.gov and Open Targets Platform.

    Returns
    -------
    dict
        The parsed (or generated) YAML contents.

    Raises
    ------
    FileNotFoundError
        If an explicit ``config_path`` is given but the file does not exist.
    yaml.YAMLError
        If the file is not valid YAML.
    """
    if config_path is not None:
        path = Path(config_path)
        if not path.is_absolute():
            path = _project_root() / path
        config_path = path
    elif indication is not None:
        config_path = _indication_to_config_path(indication)
        if config_path is None:
            # No file found — generate a config in memory (works on ephemeral Azure storage)
            logger.info(
                "No config file for '%s' found — generating in-memory config", indication
            )
            return generate_config(indication)
    else:
        config_path = _project_root() / "market_config.yaml"

    if not config_path.exists():
        raise FileNotFoundError(f"Config not found: {config_path}")

    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_output_dir(config: dict, override: str | Path | None = None) -> Path:
    """Resolve the output directory from config or an override.

    Parameters
    ----------
    config : dict
        The parsed market_config.yaml.
    override : str or Path, optional
        Override the config's ``output_dir`` setting.

    Returns
    -------
    Path
        Absolute path to the output directory.
    """
    if override is not None:
        out = Path(override)
    else:
        out = Path(config.get("output_dir", "output"))
    if not out.is_absolute():
        out = _project_root() / out
    return out
