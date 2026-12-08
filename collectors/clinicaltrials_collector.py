"""
ClinicalTrials.gov collector using the v2 public API.
Fetches active/recruiting trials for the configured indication and drugs.
"""

import logging
import time
from collections import Counter
from urllib.parse import quote

import requests

from .base_collector import BaseCollector

logger = logging.getLogger(__name__)

API_BASE = "https://clinicaltrials.gov/api/v2/studies"
PAGE_SIZE = 100
MAX_PAGES = 10


class ClinicalTrialsCollector(BaseCollector):
    name = "clinicaltrials"

    def collect(self) -> dict:
        search_terms = self.config.get("search_terms", {}).get(
            "clinical_trials", [self._get_indication_name()]
        )
        query = " OR ".join(search_terms)

        trials = self._fetch_trials(query)

        by_phase = Counter()
        by_status = Counter()
        by_sponsor = Counter()
        drug_mentions: dict[str, list[dict]] = {}

        for t in trials:
            proto = t.get("protocolSection", {})
            ident = proto.get("identificationModule", {})
            status_mod = proto.get("statusModule", {})
            design = proto.get("designModule", {})
            sponsor_mod = proto.get("sponsorCollaboratorsModule", {})

            nct_id = ident.get("nctId", "")
            title = ident.get("briefTitle", "")
            overall_status = status_mod.get("overallStatus", "UNKNOWN")
            phases = design.get("phases", ["NOT_APPLICABLE"])
            lead_sponsor = sponsor_mod.get("leadSponsor", {}).get("name", "Unknown")

            phase_str = ", ".join(phases) if phases else "Not Applicable"
            by_phase[phase_str] += 1
            by_status[overall_status] += 1
            by_sponsor[lead_sponsor] += 1

            title_lower = title.lower()
            for drug_name in self._get_all_drug_names():
                if drug_name.lower() in title_lower:
                    drug_mentions.setdefault(drug_name.lower(), []).append(
                        {
                            "nct_id": nct_id,
                            "title": title,
                            "phase": phase_str,
                            "status": overall_status,
                            "sponsor": lead_sponsor,
                        }
                    )

        top_sponsors = [
            {"sponsor": s, "trial_count": c}
            for s, c in by_sponsor.most_common(15)
        ]

        return {
            "query": query,
            "total_trials": len(trials),
            "by_phase": dict(by_phase),
            "by_status": dict(by_status),
            "top_sponsors": top_sponsors,
            "drug_specific_trials": {
                k: {"count": len(v), "trials": v[:10]}
                for k, v in drug_mentions.items()
            },
            "sample_trials": [
                self._summarise_trial(t) for t in trials[:20]
            ],
        }

    # ------------------------------------------------------------------

    def _fetch_trials(self, query: str) -> list[dict]:
        all_studies: list[dict] = []
        next_token: str | None = None

        for page in range(MAX_PAGES):
            params: dict = {
                "query.cond": query,
                "pageSize": PAGE_SIZE,
                "format": "json",
            }
            if next_token:
                params["pageToken"] = next_token

            resp = requests.get(API_BASE, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()

            studies = data.get("studies", [])
            all_studies.extend(studies)
            next_token = data.get("nextPageToken")

            logger.info(
                "ClinicalTrials page %d: fetched %d studies (total %d)",
                page + 1,
                len(studies),
                len(all_studies),
            )

            if not next_token or not studies:
                break
            time.sleep(0.3)

        return all_studies

    def probe(self) -> dict:
        """Check if ClinicalTrials.gov has any trials for the configured search terms.

        Uses a simple condition search without date filters (probing for existence, not recency).
        Note: CT.gov v2 API does not return a total count — availability is determined by
        whether at least one study is returned.
        """
        search_terms = self.config.get("search_terms", {}).get(
            "clinical_trials", [self._get_indication_name()]
        )
        if not search_terms:
            return {"available": False, "message": "No clinical_trials search terms configured", "sample": None}

        # Try each term individually — take the first that returns results
        for term in search_terms:
            try:
                resp = requests.get(
                    API_BASE,
                    params={"query.cond": term, "pageSize": 1, "format": "json"},
                    timeout=20,
                )
                resp.raise_for_status()
                data = resp.json()
                studies = data.get("studies", [])
                if studies:
                    nct = (
                        studies[0]
                        .get("protocolSection", {})
                        .get("identificationModule", {})
                        .get("nctId", "unknown")
                    )
                    return {
                        "available": True,
                        "message": f"ClinicalTrials.gov has trials for '{term}' (first: {nct})",
                        "sample": {"nct_id": nct},
                    }
            except Exception as exc:
                return {"available": False, "message": f"API error: {exc}", "sample": None}

        return {
            "available": False,
            "message": f"No trials found for any of: {search_terms}",
            "sample": None,
        }

    @staticmethod
    def _summarise_trial(t: dict) -> dict:
        proto = t.get("protocolSection", {})
        ident = proto.get("identificationModule", {})
        status_mod = proto.get("statusModule", {})
        design = proto.get("designModule", {})
        sponsor_mod = proto.get("sponsorCollaboratorsModule", {})
        enrollment = design.get("enrollmentInfo", {})

        return {
            "nct_id": ident.get("nctId", ""),
            "title": ident.get("briefTitle", ""),
            "status": status_mod.get("overallStatus", ""),
            "phase": ", ".join(design.get("phases", [])),
            "sponsor": sponsor_mod.get("leadSponsor", {}).get("name", ""),
            "enrollment": enrollment.get("count"),
            "start_date": status_mod.get("startDateStruct", {}).get("date", ""),
        }
