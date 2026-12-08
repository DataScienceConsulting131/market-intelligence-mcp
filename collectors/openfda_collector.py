"""
OpenFDA FAERS (FDA Adverse Event Reporting System) collector.
Queries adverse event reports for each approved drug and builds a
safety signal comparison table.
"""

import logging
import time

import requests

from .base_collector import BaseCollector

logger = logging.getLogger(__name__)

API_BASE = "https://api.fda.gov/drug/event.json"

COMMON_ADVERSE_EVENTS = [
    "NAUSEA",
    "VOMITING",
    "DIARRHOEA",
    "DIARRHEA",
    "HEADACHE",
    "CONSTIPATION",
    "ABDOMINAL PAIN",
    "FATIGUE",
    "DIZZINESS",
    "PANCREATITIS",
    "INJECTION SITE REACTION",
    "DECREASED APPETITE",
    "DYSPEPSIA",
    "THYROID NEOPLASM",
    "CHOLELITHIASIS",
    "ACUTE KIDNEY INJURY",
    "ILEUS",
    "HYPOGLYCAEMIA",
    "HYPOGLYCEMIA",
]


class OpenFDACollector(BaseCollector):
    name = "openfda"

    def collect(self) -> dict:
        drug_safety: dict[str, dict] = {}

        for drug in self._get_approved_drugs():
            generic = drug["name"]
            brands = drug.get("brand", [])
            all_names = [generic] + brands

            logger.info("Querying FAERS for %s (%s)", generic, ", ".join(brands))

            total_reports = self._get_total_reports(all_names)
            top_events = self._get_top_events(all_names, limit=25)
            targeted_rates = self._get_targeted_event_rates(
                all_names, total_reports
            )

            drug_safety[generic] = {
                "brands": brands,
                "total_reports": total_reports,
                "top_adverse_events": top_events,
                "targeted_event_rates": targeted_rates,
            }
            time.sleep(0.5)

        comparison = self._build_comparison_table(drug_safety)

        return {
            "drug_safety_profiles": drug_safety,
            "comparison_table": comparison,
        }

    # ------------------------------------------------------------------

    def _build_search_term(self, names: list[str]) -> str:
        clauses = []
        for n in names:
            escaped = n.replace('"', '\\"')
            clauses.append(f'patient.drug.medicinalproduct:"{escaped}"')
        return "+".join(clauses) if len(clauses) == 1 else "(" + "+".join(clauses) + ")"

    def _or_search(self, names: list[str]) -> str:
        """Build an OR search across generic + brand names.

        Uses spaces (not +) because ``requests`` URL-encodes params
        automatically — literal ``+`` would be double-encoded.
        """
        clauses = [f'patient.drug.medicinalproduct:"{n}"' for n in names]
        return " OR ".join(clauses)

    def _get_total_reports(self, names: list[str]) -> int:
        search = self._or_search(names)
        params = {"search": search, "limit": 1}
        try:
            resp = requests.get(API_BASE, params=params, timeout=30)
            if resp.status_code == 404:
                return 0
            resp.raise_for_status()
            data = resp.json()
            return data.get("meta", {}).get("results", {}).get("total", 0)
        except Exception as exc:
            logger.warning("Total reports query failed for %s: %s", names[0], exc)
            return 0

    def _get_top_events(self, names: list[str], limit: int = 25) -> list[dict]:
        search = self._or_search(names)
        params = {
            "search": search,
            "count": "patient.reaction.reactionmeddrapt.exact",
            "limit": limit,
        }
        try:
            resp = requests.get(API_BASE, params=params, timeout=30)
            if resp.status_code == 404:
                return []
            resp.raise_for_status()
            return resp.json().get("results", [])
        except Exception as exc:
            logger.warning("Top events query failed for %s: %s", names[0], exc)
            return []

    def _get_targeted_event_rates(
        self, names: list[str], total: int
    ) -> dict[str, dict]:
        rates: dict[str, dict] = {}
        if total == 0:
            return rates

        search = self._or_search(names)
        params = {
            "search": search,
            "count": "patient.reaction.reactionmeddrapt.exact",
            "limit": 100,
        }
        try:
            resp = requests.get(API_BASE, params=params, timeout=30)
            if resp.status_code == 404:
                return rates
            resp.raise_for_status()
            results = resp.json().get("results", [])
        except Exception as exc:
            logger.warning("Targeted events query failed: %s", exc)
            return rates

        event_map = {r["term"].upper(): r["count"] for r in results}

        for ae in COMMON_ADVERSE_EVENTS:
            count = event_map.get(ae, 0)
            if count > 0:
                rates[ae] = {
                    "count": count,
                    "rate_pct": round(count / total * 100, 2),
                }
        return rates

    def _build_comparison_table(self, drug_safety: dict) -> list[dict]:
        all_events: set[str] = set()
        for profile in drug_safety.values():
            all_events.update(profile.get("targeted_event_rates", {}).keys())

        table: list[dict] = []
        for event in sorted(all_events):
            row: dict = {"adverse_event": event}
            for drug_name, profile in drug_safety.items():
                rate_info = profile.get("targeted_event_rates", {}).get(event, {})
                row[f"{drug_name}_rate_pct"] = rate_info.get("rate_pct", 0)
                row[f"{drug_name}_count"] = rate_info.get("count", 0)
            table.append(row)
        return table

    def probe(self) -> dict:
        """Check if OpenFDA FAERS has adverse event reports for configured drugs.

        Tries up to the first 3 drugs — returns available if any one matches.
        """
        drugs = self._get_approved_drugs()
        if not drugs:
            return {"available": False, "message": "No approved drugs configured", "sample": None}

        for drug in drugs[:3]:
            generic = drug["name"]
            brands = drug.get("brand", [])
            names = [generic] + brands
            search = " OR ".join(f'patient.drug.medicinalproduct:"{n}"' for n in names)
            try:
                resp = requests.get(
                    API_BASE,
                    params={"search": search, "limit": 1},
                    timeout=20,
                )
                if resp.status_code == 404 or resp.status_code >= 500:
                    continue
                resp.raise_for_status()
                total = resp.json().get("meta", {}).get("results", {}).get("total", 0)
                if total > 0:
                    return {
                        "available": True,
                        "message": f"FAERS has {total:,} adverse event reports for {generic}",
                        "sample": {"drug": generic, "total_reports": total},
                    }
            except Exception:
                continue

        first_name = drugs[0]["name"]
        return {
            "available": False,
            "message": f"No FAERS reports found for checked drugs — may not be US-approved or not in FAERS",
            "sample": None,
        }
