"""
Base collector abstract class.
All data source collectors inherit from this and implement collect().
"""

from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
import json
import logging

logger = logging.getLogger(__name__)


class BaseCollector(ABC):
    """Abstract base for all market intelligence data collectors."""

    name: str = "base"

    def __init__(self, config: dict, output_dir: Path | None = None, save_raw: bool = True):
        self.config = config
        self.output_dir = output_dir or Path("output/raw_data")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.collected_at: str | None = None
        self.save_raw = save_raw

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def run(self) -> dict:
        """Execute collection, optionally persist raw data, return structured result."""
        logger.info("Collector [%s] starting", self.name)
        try:
            result = self.collect()
            self.collected_at = datetime.now().isoformat()
            result["_meta"] = {
                "collector": self.name,
                "collected_at": self.collected_at,
                "status": "success",
            }
            if self.save_raw:
                self._save_raw(result)
            logger.info("Collector [%s] finished successfully (save_raw=%s)", self.name, self.save_raw)
            return result
        except Exception as exc:
            logger.error("Collector [%s] failed: %s", self.name, exc, exc_info=True)
            return {
                "_meta": {
                    "collector": self.name,
                    "collected_at": datetime.now().isoformat(),
                    "status": "error",
                    "error": str(exc),
                }
            }

    @abstractmethod
    def collect(self) -> dict:
        """Query the data source and return a structured dict.

        Subclasses must implement this.  The returned dict should contain
        source-specific keys with lists/dicts of data, **without** the
        ``_meta`` key (that is added by :meth:`run`).
        """
        ...

    # ------------------------------------------------------------------
    # Helpers available to subclasses
    # ------------------------------------------------------------------

    def _save_raw(self, data: dict) -> Path:
        """Persist the raw result as JSON for reproducibility."""
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.output_dir / f"{self.name}_{ts}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)
        logger.info("Raw data saved to %s", path)
        return path

    def _get_approved_drugs(self) -> list[dict]:
        return self.config.get("drugs", {}).get("approved", [])

    def _get_pipeline_drugs(self) -> list[dict]:
        return self.config.get("drugs", {}).get("pipeline", [])

    def _get_all_drug_names(self) -> list[str]:
        """Flat list of generic + brand names for all approved drugs."""
        names: list[str] = []
        for drug in self._get_approved_drugs():
            names.append(drug["name"])
            names.extend(drug.get("brand", []))
        for drug in self._get_pipeline_drugs():
            names.append(drug["name"])
        return names

    def _get_indication_name(self) -> str:
        return self.config.get("indication", {}).get("name", "")

    def _get_mesh_terms(self) -> list[str]:
        return self.config.get("indication", {}).get("mesh_terms", [])

    def _get_date_range_years(self) -> int:
        return self.config.get("report", {}).get("date_range_years", 3)

    def probe(self) -> dict:
        """Lightweight availability check — single API call, no iteration.

        Returns a dict with:
          - available (bool)
          - message (str) — human-readable summary
          - sample (any) — a small representative data point if available

        Override in subclasses for source-specific probing.
        """
        return {
            "available": True,
            "message": f"{self.name}: no probe implemented — assuming available",
            "sample": None,
        }
