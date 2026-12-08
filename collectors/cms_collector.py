"""
CMS Medicare Part D Drug Spending collector.
Uses the CMS data.cms.gov SODA API to query Medicare Part D spending
and utilization data for configured drugs.
"""

import logging
import time

import requests

from .base_collector import BaseCollector

logger = logging.getLogger(__name__)

# CMS Medicare Part D Spending by Drug — public SODA API
# Dataset: Medicare Part D Spending by Drug
# https://data.cms.gov/summary-statistics-on-use-and-payments/
SPENDING_API = "https://data.cms.gov/data-api/v1/dataset/f8184e52-e08c-4ca0-8dce-8e9e0a13c58e/data"
SPENDING_API_ALT = "https://data.cms.gov/data-api/v1/dataset/77e8c5fe-24d1-4767-84d4-6dab7d43dbb3/data"


class CMSCollector(BaseCollector):
    name = "cms"

    def collect(self) -> dict:
        drug_spending: dict[str, list[dict]] = {}

        for drug in self._get_approved_drugs():
            generic = drug["name"]
            brands = drug.get("brand", [])
            search_names = [generic] + brands

            records = self._search_spending(search_names)
            if records:
                drug_spending[generic] = records
                logger.info(
                    "CMS: found %d spending records for %s", len(records), generic
                )
            else:
                logger.info("CMS: no spending records found for %s", generic)
            time.sleep(0.3)

        summary = self._build_summary(drug_spending)

        return {
            "drug_spending_records": drug_spending,
            "spending_summary": summary,
        }

    # ------------------------------------------------------------------

    def _search_spending(self, names: list[str]) -> list[dict]:
        all_records: list[dict] = []

        filter_keys_brand = [
            "filter[Brnd_Name]",
            "keyword",
        ]
        filter_keys_generic = [
            "filter[Gnrc_Name]",
        ]

        for name in names:
            for api_url in [SPENDING_API, SPENDING_API_ALT]:
                for fk in filter_keys_brand:
                    try:
                        params = {fk: name, "size": 50}
                        resp = requests.get(api_url, params=params, timeout=30)
                        if resp.status_code == 200:
                            data = resp.json()
                            if isinstance(data, list) and data:
                                all_records.extend(data)
                                logger.info("CMS hit via %s=%s on %s: %d records", fk, name, api_url[:60], len(data))
                                break
                    except Exception as exc:
                        logger.debug("CMS query %s=%s failed: %s", fk, name, exc)
                else:
                    for fk in filter_keys_generic:
                        try:
                            params = {fk: name, "size": 50}
                            resp = requests.get(api_url, params=params, timeout=30)
                            if resp.status_code == 200:
                                data = resp.json()
                                if isinstance(data, list) and data:
                                    all_records.extend(data)
                                    logger.info("CMS hit via %s=%s: %d records", fk, name, len(data))
                                    break
                        except Exception as exc:
                            logger.debug("CMS query %s=%s failed: %s", fk, name, exc)

        seen: set[str] = set()
        unique: list[dict] = []
        for r in all_records:
            key = f"{r.get('Brnd_Name','')}-{r.get('Gnrc_Name','')}-{r.get('Tot_Spndng','')}"
            if key not in seen:
                seen.add(key)
                unique.append(r)
        return unique

    def _build_summary(self, drug_spending: dict[str, list[dict]]) -> list[dict]:
        summary: list[dict] = []

        for generic, records in drug_spending.items():
            total_spending = 0.0
            total_claims = 0
            total_beneficiaries = 0
            years_seen: set[str] = set()

            for r in records:
                try:
                    spending = float(
                        str(r.get("Tot_Spndng", r.get("total_spending", 0)))
                        .replace(",", "").replace("$", "")
                    )
                    total_spending += spending
                except (ValueError, TypeError):
                    pass

                try:
                    claims = int(
                        str(r.get("Tot_Clms", r.get("total_claim_count", 0)))
                        .replace(",", "")
                    )
                    total_claims += claims
                except (ValueError, TypeError):
                    pass

                try:
                    benes = int(
                        str(r.get("Tot_Benes", r.get("total_beneficiaries", 0)))
                        .replace(",", "")
                    )
                    total_beneficiaries += benes
                except (ValueError, TypeError):
                    pass

                year = r.get("Yr", r.get("year", ""))
                if year:
                    years_seen.add(str(year))

            avg_cost_per_claim = (
                round(total_spending / total_claims, 2) if total_claims else 0
            )

            summary.append({
                "drug": generic,
                "total_spending": round(total_spending, 2),
                "total_claims": total_claims,
                "total_beneficiaries": total_beneficiaries,
                "avg_cost_per_claim": avg_cost_per_claim,
                "years_covered": sorted(years_seen),
                "record_count": len(records),
            })

        return summary

    def probe(self) -> dict:
        """Check if CMS Medicare Part D data is available for configured drugs.

        Tries up to the first 3 drugs — returns available if any one matches.
        """
        drugs = self._get_approved_drugs()
        if not drugs:
            return {"available": False, "message": "No approved drugs configured", "sample": None}

        for drug in drugs[:3]:
            generic = drug["name"]
            brands = drug.get("brand", [])
            for name in [generic] + brands:
                try:
                    resp = requests.get(
                        SPENDING_API,
                        params={"filter[Gnrc_Name]": name, "size": 1},
                        timeout=20,
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        if isinstance(data, list) and len(data) > 0:
                            return {
                                "available": True,
                                "message": f"CMS Medicare Part D has spending data for {generic}",
                                "sample": {"drug": generic, "total_spending": data[0].get("Tot_Spndng", "N/A")},
                            }
                except Exception:
                    continue

        return {
            "available": False,
            "message": "No CMS Medicare Part D data found — drugs may be hospital-administered or non-US",
            "sample": None,
        }
