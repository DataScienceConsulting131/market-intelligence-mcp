"""
DailyMed / Drug Labels collector.
Fetches structured drug label information (indications, warnings,
dosing, contraindications) for approved drugs via the DailyMed REST API.
"""

import logging
import time
from xml.etree import ElementTree

import requests

from .base_collector import BaseCollector

logger = logging.getLogger(__name__)

SEARCH_URL = "https://dailymed.nlm.nih.gov/dailymed/services/v2/spls.json"
SPL_URL = "https://dailymed.nlm.nih.gov/dailymed/services/v2/spls/{setid}.xml"


class DailyMedCollector(BaseCollector):
    name = "dailymed"

    def collect(self) -> dict:
        drug_labels: dict[str, dict] = {}

        for drug in self._get_approved_drugs():
            generic = drug["name"]
            brands = drug.get("brand", [])
            search_names = brands + [generic]

            label = self._fetch_label(search_names, generic)
            if label:
                drug_labels[generic] = label
            time.sleep(0.5)

        return {
            "drug_labels": drug_labels,
            "drugs_found": list(drug_labels.keys()),
            "drugs_missing": [
                d["name"]
                for d in self._get_approved_drugs()
                if d["name"] not in drug_labels
            ],
        }

    # ------------------------------------------------------------------

    def _fetch_label(self, search_names: list[str], generic: str) -> dict | None:
        setid = self._find_setid(search_names)
        if not setid:
            logger.warning("DailyMed: no label found for %s", generic)
            return None

        try:
            resp = requests.get(
                SPL_URL.format(setid=setid), timeout=30
            )
            resp.raise_for_status()
            return self._parse_spl_xml(resp.content, generic)
        except Exception as exc:
            logger.warning("DailyMed XML fetch failed for %s: %s", generic, exc)
            return None

    def _find_setid(self, search_names: list[str]) -> str | None:
        for name in search_names:
            try:
                params = {"drug_name": name, "pagesize": 5}
                resp = requests.get(SEARCH_URL, params=params, timeout=20)
                if resp.status_code != 200:
                    continue
                data = resp.json()
                results = data.get("data", [])
                if results:
                    return results[0].get("setid", "")
            except Exception as exc:
                logger.debug("DailyMed search failed for %s: %s", name, exc)
                continue
        return None

    def _parse_spl_xml(self, xml_bytes: bytes, generic: str) -> dict:
        """Extract key label sections from SPL XML."""
        ns = {"hl7": "urn:hl7-org:v3"}
        try:
            root = ElementTree.fromstring(xml_bytes)
        except ElementTree.ParseError as exc:
            logger.warning("XML parse error for %s: %s", generic, exc)
            return {"drug": generic, "parse_error": str(exc)}

        sections: dict[str, str] = {}
        section_codes = {
            "34067-9": "indications_and_usage",
            "34071-1": "warnings",
            "43685-7": "warnings_and_precautions",
            "34068-7": "dosage_and_administration",
            "34070-3": "contraindications",
            "34084-4": "adverse_reactions",
            "42232-9": "boxed_warning",
            "34073-7": "drug_interactions",
        }

        for component in root.iter(f"{{{ns['hl7']}}}component"):
            section = component.find(f"{{{ns['hl7']}}}section")
            if section is None:
                continue
            code_elem = section.find(f"{{{ns['hl7']}}}code")
            if code_elem is None:
                continue
            code = code_elem.get("code", "")
            if code in section_codes:
                text_parts = []
                for text_elem in section.iter(f"{{{ns['hl7']}}}paragraph"):
                    text = "".join(text_elem.itertext()).strip()
                    if text:
                        text_parts.append(text)
                if not text_parts:
                    for text_elem in section.iter(f"{{{ns['hl7']}}}text"):
                        text = "".join(text_elem.itertext()).strip()
                        if text:
                            text_parts.append(text)
                content = " ".join(text_parts)[:2000]
                sections[section_codes[code]] = content

        title_elem = root.find(f".//{{{ns['hl7']}}}title")
        title = "".join(title_elem.itertext()).strip() if title_elem is not None else generic

        return {
            "drug": generic,
            "label_title": title,
            "sections": sections,
            "sections_found": list(sections.keys()),
        }

    def probe(self) -> dict:
        """Check if DailyMed has a drug label for configured drugs.

        Tries up to the first 3 drugs — returns available if any one matches.
        """
        drugs = self._get_approved_drugs()
        if not drugs:
            return {"available": False, "message": "No approved drugs configured", "sample": None}

        for drug in drugs[:3]:
            generic = drug["name"]
            brands = drug.get("brand", [])
            for search_name in (brands + [generic])[:3]:
                try:
                    params = {"drug_name": search_name, "pagesize": 3}
                    resp = requests.get(SEARCH_URL, params=params, timeout=20)
                    if resp.status_code != 200:
                        continue
                    results = resp.json().get("data", [])
                    if results:
                        first = results[0]
                        return {
                            "available": True,
                            "message": f"DailyMed has {len(results)} label(s) for '{search_name}'",
                            "sample": {
                                "drug": generic,
                                "setid": first.get("setid", ""),
                                "name": first.get("title", generic),
                            },
                        }
                except Exception:
                    continue

        return {"available": False, "message": "No DailyMed labels found — drugs may not be US-registered", "sample": None}
