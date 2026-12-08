"""
Open Targets Platform collector using the GraphQL API.
Queries disease-target associations, evidence scores, and approved drug counts.
"""

import logging
import textwrap

import requests

from .base_collector import BaseCollector

logger = logging.getLogger(__name__)

GRAPHQL_URL = "https://api.platform.opentargets.org/api/v4/graphql"


class OpenTargetsCollector(BaseCollector):
    name = "opentargets"

    def collect(self) -> dict:
        targets = self.config.get("targets", [])
        indication = self._get_indication_name()

        target_results: list[dict] = []
        for target in targets:
            ensembl_id = target.get("ensembl_id", "")
            gene_symbol = target.get("gene_symbol", "")
            if not ensembl_id:
                continue

            target_info = self._query_target(ensembl_id)
            associations = self._query_disease_associations(ensembl_id)
            known_drugs = self._query_known_drugs(ensembl_id)

            target_results.append({
                "gene_symbol": gene_symbol,
                "ensembl_id": ensembl_id,
                "target_info": target_info,
                "disease_associations": associations,
                "known_drugs": known_drugs,
            })

        return {
            "indication": indication,
            "targets_analyzed": len(target_results),
            "target_profiles": target_results,
        }

    # ------------------------------------------------------------------

    def _graphql_query(self, query: str, variables: dict) -> dict:
        resp = requests.post(
            GRAPHQL_URL,
            json={"query": query, "variables": variables},
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json().get("data")
        # Open Targets returns {"data": null} for invalid Ensembl IDs
        return data if data is not None else {}

    def _query_target(self, ensembl_id: str) -> dict:
        query = textwrap.dedent("""
        query TargetInfo($ensemblId: String!) {
          target(ensemblId: $ensemblId) {
            id
            approvedSymbol
            approvedName
            biotype
            functionDescriptions
          }
        }
        """).strip()
        try:
            data = self._graphql_query(query, {"ensemblId": ensembl_id})
            return data.get("target", {})
        except Exception as exc:
            logger.warning("Target query failed for %s: %s", ensembl_id, exc)
            return {}

    def _query_disease_associations(self, ensembl_id: str) -> list[dict]:
        query = textwrap.dedent("""
        query Associations($ensemblId: String!) {
          target(ensemblId: $ensemblId) {
            associatedDiseases(page: {index: 0, size: 25}) {
              count
              rows {
                disease {
                  id
                  name
                }
                score
                datatypeScores {
                  componentId: id
                  score
                }
              }
            }
          }
        }
        """).strip()
        try:
            data = self._graphql_query(query, {"ensemblId": ensembl_id})
            target_data = data.get("target", {})
            assoc_data = target_data.get("associatedDiseases", {})
            rows = assoc_data.get("rows", [])

            return [
                {
                    "disease_id": row["disease"]["id"],
                    "disease_name": row["disease"]["name"],
                    "overall_score": row.get("score", 0),
                    "datatype_scores": {
                        ds["componentId"]: ds["score"]
                        for ds in row.get("datatypeScores", [])
                    },
                }
                for row in rows
            ]
        except Exception as exc:
            logger.warning("Association query failed for %s: %s", ensembl_id, exc)
            return []

    def _query_known_drugs(self, ensembl_id: str) -> dict:
        query = textwrap.dedent("""
        query DrugCandidates($ensemblId: String!) {
          target(ensemblId: $ensemblId) {
            drugAndClinicalCandidates {
              count
              rows {
                drug {
                  id
                  name
                  drugType
                }
                diseases {
                  disease {
                    id
                    name
                  }
                }
                maxClinicalStage
              }
            }
          }
        }
        """).strip()
        try:
            data = self._graphql_query(query, {"ensemblId": ensembl_id})
            kd = data.get("target", {}).get("drugAndClinicalCandidates", {})

            drugs_by_phase: dict[str, list[str]] = {}
            drug_names: set[str] = set()
            disease_names: set[str] = set()
            for row in kd.get("rows", []):
                drug = row.get("drug") or {}
                name = drug.get("name", "Unknown")
                phase = row.get("maxClinicalStage", "Unknown")
                drug_names.add(name)
                drugs_by_phase.setdefault(phase, [])
                if name not in drugs_by_phase[phase]:
                    drugs_by_phase[phase].append(name)
                for d in row.get("diseases") or []:
                    dis = d.get("disease") if d else None
                    if dis and dis.get("name"):
                        disease_names.add(dis["name"])

            return {
                "unique_drugs": len(drug_names),
                "unique_diseases": len(disease_names),
                "total_evidence": kd.get("count", 0),
                "drugs_by_phase": {
                    p: names for p, names in sorted(drugs_by_phase.items(), reverse=True)
                },
                "sample_drugs": list(drug_names)[:20],
            }
        except Exception as exc:
            logger.warning("Known drugs query failed for %s: %s", ensembl_id, exc)
            return {}

    def probe(self) -> dict:
        """Check if Open Targets Platform has data for configured targets."""
        targets = self.config.get("targets", [])
        if not targets:
            return {"available": False, "message": "No targets configured", "sample": None}

        target = targets[0]
        ensembl_id = target.get("ensembl_id", "")
        gene_symbol = target.get("gene_symbol", "")
        if not ensembl_id:
            return {"available": False, "message": f"No Ensembl ID for {gene_symbol}", "sample": None}

        try:
            data = self._graphql_query(
                "query TargetInfo($ensemblId: String!) { target(ensemblId: $ensemblId) { id approvedSymbol } }",
                {"ensemblId": ensembl_id},
            )
            t = data.get("target")
            if t:
                return {
                    "available": True,
                    "message": f"Open Targets has data for {gene_symbol} ({ensembl_id})",
                    "sample": {"gene_symbol": gene_symbol, "ensembl_id": ensembl_id},
                }
            return {"available": False, "message": f"No Open Targets entry for {gene_symbol}", "sample": None}
        except Exception as exc:
            return {"available": False, "message": f"API error: {exc}", "sample": None}
