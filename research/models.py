"""Data produced by the research step."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Protocol


@dataclass
class Source:
    """A web page returned by the search engine (never typed by the AI)."""

    id: str  # "S1", "S2", ...
    url: str
    title: str
    cited: bool  # True = quoted in the research text, False = only consulted
    published_date: str = "unknown"  # filled in by the fact-checker if stated
    date_hint: str = ""  # page age reported by the search engine, if any


@dataclass
class ResearchResult:
    topic: str
    text: str  # research write-up with [S1]-style references
    sources: list[Source] = field(default_factory=list)
    model: str = ""
    search_queries: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ResearchResult":
        data = dict(data)
        data["sources"] = [Source(**s) for s in data.get("sources", [])]
        return cls(**data)


class Researcher(Protocol):
    """Anything with this method can be used as the research service."""

    def research(self, topic: str, input_type: str, notes: str | None = None) -> ResearchResult: ...
