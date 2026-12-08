"""
PubMed / NCBI E-utilities collector.
Searches for recent publications, extracts trends, top authors, and
key themes from abstracts.
"""

import logging
import time
from collections import Counter
from datetime import datetime, timedelta
from xml.etree import ElementTree

import requests

from .base_collector import BaseCollector

logger = logging.getLogger(__name__)

EUTILS_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
SEARCH_URL = f"{EUTILS_BASE}/esearch.fcgi"
FETCH_URL = f"{EUTILS_BASE}/efetch.fcgi"
MAX_FETCH = 200


class PubMedCollector(BaseCollector):
    name = "pubmed"

    def collect(self) -> dict:
        search_terms = self.config.get("search_terms", {}).get(
            "pubmed", [self._get_indication_name()]
        )
        years = self._get_date_range_years()
        min_date = (datetime.now() - timedelta(days=365 * years)).strftime("%Y/%m/%d")
        max_date = datetime.now().strftime("%Y/%m/%d")

        all_articles: list[dict] = []
        publication_by_year: Counter = Counter()

        for term in search_terms:
            ids = self._search(term, min_date, max_date)
            logger.info("PubMed search '%s': %d results", term, len(ids))
            articles = self._fetch_details(ids[:MAX_FETCH])
            all_articles.extend(articles)

        seen_pmids: set[str] = set()
        unique_articles: list[dict] = []
        for a in all_articles:
            if a["pmid"] not in seen_pmids:
                seen_pmids.add(a["pmid"])
                unique_articles.append(a)
                if a.get("year"):
                    publication_by_year[a["year"]] += 1

        author_counter: Counter = Counter()
        for a in unique_articles:
            for auth in a.get("authors", []):
                author_counter[auth] += 1

        top_authors = [
            {"author": name, "publication_count": cnt}
            for name, cnt in author_counter.most_common(20)
        ]

        year_trend = [
            {"year": y, "count": c}
            for y, c in sorted(publication_by_year.items())
        ]

        return {
            "search_terms": search_terms,
            "date_range": {"min": min_date, "max": max_date},
            "total_unique_articles": len(unique_articles),
            "publication_trend_by_year": year_trend,
            "top_authors": top_authors,
            "recent_articles": [
                {
                    "pmid": a["pmid"],
                    "title": a["title"],
                    "journal": a.get("journal", ""),
                    "year": a.get("year", ""),
                    "authors": a.get("authors", [])[:5],
                }
                for a in sorted(
                    unique_articles,
                    key=lambda x: x.get("year", "0"),
                    reverse=True,
                )[:30]
            ],
        }

    # ------------------------------------------------------------------

    def _search(self, term: str, min_date: str, max_date: str) -> list[str]:
        params = {
            "db": "pubmed",
            "term": term,
            "retmax": 500,
            "datetype": "pdat",
            "mindate": min_date,
            "maxdate": max_date,
            "retmode": "json",
            "sort": "relevance",
        }
        try:
            resp = requests.get(SEARCH_URL, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()
            return data.get("esearchresult", {}).get("idlist", [])
        except Exception as exc:
            logger.warning("PubMed search failed for '%s': %s", term, exc)
            return []

    def _fetch_details(self, pmids: list[str]) -> list[dict]:
        if not pmids:
            return []

        articles: list[dict] = []
        batch_size = 50
        for i in range(0, len(pmids), batch_size):
            batch = pmids[i : i + batch_size]
            params = {
                "db": "pubmed",
                "id": ",".join(batch),
                "retmode": "xml",
            }
            try:
                resp = requests.get(FETCH_URL, params=params, timeout=60)
                resp.raise_for_status()
                root = ElementTree.fromstring(resp.content)
                for article_elem in root.findall(".//PubmedArticle"):
                    articles.append(self._parse_article(article_elem))
            except Exception as exc:
                logger.warning("PubMed fetch batch %d failed: %s", i // batch_size, exc)
                # Continue with next batch rather than aborting the whole collect
                continue

            time.sleep(0.4)

        return articles

    @staticmethod
    def _parse_article(elem) -> dict:
        medline = elem.find("MedlineCitation")
        pmid = medline.findtext("PMID", default="")
        article = medline.find("Article")

        title = article.findtext("ArticleTitle", default="") if article is not None else ""
        journal_elem = article.find("Journal") if article is not None else None
        journal = journal_elem.findtext("Title", default="") if journal_elem is not None else ""

        pub_date = journal_elem.find("JournalIssue/PubDate") if journal_elem is not None else None
        year = pub_date.findtext("Year", default="") if pub_date is not None else ""
        if not year and pub_date is not None:
            medline_date = pub_date.findtext("MedlineDate", default="")
            if medline_date:
                year = medline_date[:4]

        authors: list[str] = []
        author_list = article.find("AuthorList") if article is not None else None
        if author_list is not None:
            for au in author_list.findall("Author"):
                last = au.findtext("LastName", default="")
                fore = au.findtext("ForeName", default="")
                if last:
                    authors.append(f"{last} {fore}".strip())

        abstract_elem = article.find("Abstract") if article is not None else None
        abstract = ""
        if abstract_elem is not None:
            parts = abstract_elem.findall("AbstractText")
            abstract = " ".join(p.text or "" for p in parts if p.text)

        return {
            "pmid": pmid,
            "title": title,
            "journal": journal,
            "year": year,
            "authors": authors,
            "abstract_snippet": abstract[:500] if abstract else "",
        }

    def probe(self) -> dict:
        """Check if PubMed has publications for configured search terms.

        Uses the same date range as collect() so the probe count matches what
        the actual query will return.
        """
        search_terms = self.config.get("search_terms", {}).get(
            "pubmed", [self._get_indication_name()]
        )
        if not search_terms:
            return {"available": False, "message": "No search terms configured", "sample": None}

        years = self._get_date_range_years()
        min_date = (datetime.now() - timedelta(days=365 * years)).strftime("%Y/%m/%d")
        max_date = datetime.now().strftime("%Y/%m/%d")

        term = search_terms[0]
        try:
            resp = requests.get(
                SEARCH_URL,
                params={
                    "db": "pubmed",
                    "term": term,
                    "retmax": 1,
                    "retmode": "json",
                    "datetype": "pdat",
                    "mindate": min_date,
                    "maxdate": max_date,
                },
                timeout=20,
            )
            resp.raise_for_status()
            data = resp.json()
            count = int(data.get("esearchresult", {}).get("count", 0))
            if count > 0:
                ids = data.get("esearchresult", {}).get("idlist", [])
                return {
                    "available": True,
                    "message": f"PubMed has {count:,} publications for '{term}' (last {years} years)",
                    "sample": {"pmid": ids[0] if ids else None, "total_count": count},
                }
            return {"available": False, "message": f"No publications found for '{term}' in the last {years} years", "sample": None}
        except Exception as exc:
            return {"available": False, "message": f"API error: {exc}", "sample": None}
