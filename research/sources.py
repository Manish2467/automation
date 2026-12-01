"""Collects source URLs from search results (shared by every research provider)."""

from __future__ import annotations

from urllib.parse import urlsplit, urlunsplit

from research.models import Source


def normalise_url(url: str) -> str:
    """Strip tracking bits so the same page is not listed twice."""
    parts = urlsplit(url.strip())
    query = "&".join(p for p in parts.query.split("&") if p and not p.lower().startswith("utm_"))
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip("/") or "/", query, ""))


class SourceCollector:
    """Cited sources first, then pages that were only consulted. Assigns S1, S2…"""

    def __init__(self) -> None:
        self._cited: dict[str, Source] = {}
        self._consulted: dict[str, Source] = {}

    def add_cited(self, url: str, title: str = "") -> None:
        if not url:
            return
        key = normalise_url(url)
        if key in self._cited:
            return
        hint = self._consulted[key].date_hint if key in self._consulted else ""
        self._cited[key] = Source(id="", url=url, title=title or url, cited=True, date_hint=hint)

    def add_consulted(self, url: str, title: str = "", date_hint: str = "") -> None:
        if not url:
            return
        key = normalise_url(url)
        if key in self._cited:
            if date_hint and not self._cited[key].date_hint:
                self._cited[key].date_hint = date_hint
            return
        self._consulted.setdefault(
            key, Source(id="", url=url, title=title or url, cited=False, date_hint=date_hint)
        )

    def sources(self) -> list[Source]:
        result = list(self._cited.values()) + [
            s for k, s in self._consulted.items() if k not in self._cited
        ]
        for i, src in enumerate(result, start=1):
            src.id = f"S{i}"
        return result
