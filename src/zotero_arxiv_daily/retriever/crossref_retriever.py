"""Daily journal articles newly registered with Crossref on the previous UTC day."""
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import requests
from loguru import logger
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from ..protocol import Paper
from .base import BaseRetriever, register_retriever
from .chemrxiv_retriever import ChemrxivRetriever


@register_retriever("crossref")
class JournalRetriever(BaseRetriever):
    def _retrieve_raw_papers(self):
        day = (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()
        records = {}
        with requests.Session() as session:
            retry = Retry(total=3, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504))
            session.mount("https://", HTTPAdapter(max_retries=retry))
            session.headers.update(ChemrxivRetriever.request_headers)
            journals = list(self.retriever_config.get("journal_watchlist", []))
            journals.extend(self.retriever_config.get("issns", []))
            for issn in dict.fromkeys(journals):
                url = f"https://api.crossref.org/journals/{quote(str(issn), safe='-')}/works"
                params = {"filter": f"type:journal-article,from-created-date:{day},until-created-date:{day}",
                          "rows": 100, "cursor": "*"}
                try:
                    while True:
                        response = session.get(url, params=params, timeout=30)
                        response.raise_for_status()
                        page = response.json()["message"]
                        for item in page["items"]:
                            if item.get("DOI"):
                                records[item["DOI"].lower()] = item
                        if len(page["items"]) < params["rows"] or not page.get("next-cursor"):
                            break
                        params["cursor"] = page["next-cursor"]
                except requests.RequestException as exc:
                    logger.warning(f"Crossref journal {issn} unavailable: {exc}")
        return list(records.values())

    def convert_to_paper(self, raw_paper):
        titles = raw_paper.get("title") or []
        title = ChemrxivRetriever._clean_text(titles[0]) if titles else ""
        if not title:
            return None
        authors = [ChemrxivRetriever._author_name(a) for a in raw_paper.get("author", [])]
        return Paper(source=self.name, title=title, authors=[a for a in authors if a],
                     abstract=ChemrxivRetriever._clean_text(raw_paper.get("abstract")),
                     url="https://doi.org/" + raw_paper["DOI"])
