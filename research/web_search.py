"""Free web search providers. Our code runs the search, so every URL is real.

- Tavily: free plan, 1,000 searches/month, no credit card (TAVILY_API_KEY).
- Wikipedia: free, no key. Good for well-known facts, weak for recent news.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Protocol

import requests

from config import settings

log = logging.getLogger(__name__)

# Wikimedia asks API clients to send a descriptive User-Agent.
USER_AGENT = "AIContentFactory/0.1 (open-source educational project; python-requests)"
MAX_SNIPPET_CHARS = 700  # keep prompts small for free-tier token limits


@dataclass
class SearchHit:
    url: str
    title: str
    content: str
    published_date: str = ""  # only if the search engine reports one


class WebSearch(Protocol):
    name: str

    def search(self, query: str, news: bool = False) -> list[SearchHit]: ...


class TavilySearch:
    name = "Tavily"
    URL = "https://api.tavily.com/search"

    def __init__(self, session: Any | None = None, max_results: int = 5):
        self.session = session or requests.Session()
        self.max_results = max_results

    def search(self, query: str, news: bool = False) -> list[SearchHit]:
        key = settings.require_key("TAVILY_API_KEY")
        body = {"query": query, "search_depth": "basic", "max_results": self.max_results,
                "topic": "news" if news else "general"}
        resp = self.session.post(self.URL, json=body, timeout=30,
                                 headers={"Authorization": f"Bearer {key}"})
        if resp.status_code in (401, 403):
            raise RuntimeError("Tavily rejected the API key. Check TAVILY_API_KEY.")
        if resp.status_code == 429 or resp.status_code == 432:
            raise RuntimeError("Tavily free monthly limit reached (or too many requests).")
        resp.raise_for_status()
        return [
            SearchHit(url=r["url"], title=r.get("title") or r["url"],
                      content=(r.get("content") or "")[:MAX_SNIPPET_CHARS],
                      published_date=r.get("published_date") or "")
            for r in resp.json().get("results", []) if r.get("url")
        ]


class WikipediaSearch:
    name = "Wikipedia"
    API = "https://en.wikipedia.org/w/api.php"

    def __init__(self, session: Any | None = None, max_results: int = 3):
        self.session = session or requests.Session()
        self.max_results = max_results

    def _get(self, params: dict) -> dict:
        resp = self.session.get(self.API, params={**params, "format": "json"}, timeout=30,
                                headers={"User-Agent": USER_AGENT})
        if resp.status_code == 429:
            raise RuntimeError("Wikipedia is rate-limiting this network. Try again later.")
        resp.raise_for_status()
        return resp.json()

    def search(self, query: str, news: bool = False) -> list[SearchHit]:
        found = self._get({"action": "query", "list": "search", "srsearch": query,
                           "srlimit": self.max_results})
        ids = [str(r["pageid"]) for r in found.get("query", {}).get("search", [])]
        if not ids:
            return []
        pages = self._get({"action": "query", "prop": "extracts|info", "exintro": 1,
                           "explaintext": 1, "inprop": "url", "pageids": "|".join(ids)})
        page_map = pages.get("query", {}).get("pages", {})
        hits = []
        for pid in ids:  # keep search-rank order
            p = page_map.get(pid)
            if p and p.get("fullurl"):
                hits.append(SearchHit(url=p["fullurl"], title=f"{p.get('title', '')} — Wikipedia",
                                      content=(p.get("extract") or "")[:MAX_SNIPPET_CHARS]))
        return hits


class FallbackSearch:
    """Use the first search provider that works; remember which one."""

    def __init__(self, providers: list[Any] | None = None):
        self.providers = providers if providers is not None else [TavilySearch(), WikipediaSearch()]
        self.used: str | None = None
        self.notes: list[str] = []

    def search(self, query: str, news: bool = False) -> list[SearchHit]:
        errors = []
        for p in self.providers:
            try:
                hits = p.search(query, news=news)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{p.name}: {exc}")
                continue
            self.used = p.name
            if errors:
                self.notes.extend(errors)
            return hits
        raise RuntimeError("All web search providers failed. " + " | ".join(errors))
