"""Research for chat AIs without built-in web search (Groq, Gemini — free tiers).

1. The AI suggests a few search queries (it never supplies URLs).
2. OUR code searches the web (Tavily, or Wikipedia) and numbers the results S1, S2…
3. The AI writes the research report using only those numbered results.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from llm.chat import ChatLLM
from research.models import ResearchResult
from research.openai_researcher import RESEARCH_INSTRUCTIONS
from research.sources import SourceCollector
from research.web_search import FallbackSearch, SearchHit

MAX_QUERIES = 3
MAX_SOURCES = 10


class SearchPlan(BaseModel):
    queries: list[str] = Field(description="2-3 short, neutral web search queries.")


QUERY_INSTRUCTIONS = """\
You plan web searches for a fact-checker. Never assume the user's input is true.
Write 2-3 short, neutral search queries that would find credible evidence FOR and AGAINST
the claims in the input (e.g. include an official/government or scientific angle)."""

WRITE_INSTRUCTIONS = RESEARCH_INSTRUCTIONS + """
You cannot browse. You are given numbered search results (S1, S2, ...). Use ONLY them.
Cite them inline like [S1] or [S2, S3]. Never write URLs. Never cite numbers not in the list.
If a result shows a date, mention it. If the results are not enough, say so plainly."""


class SearchThenWriteResearcher:
    def __init__(self, llm: ChatLLM, search: FallbackSearch | None = None):
        self.llm = llm
        self.search_provider = search or FallbackSearch()
        self.provider_name = llm.provider_name
        self.key_env = llm.key_env

    def _queries(self, topic: str, input_type: str) -> list[str]:
        plan = self.llm.complete_json(QUERY_INSTRUCTIONS,
                                      f"Input type: {input_type}\nInput: {topic}", SearchPlan)
        queries = [q.strip() for q in plan.queries if q.strip()][:MAX_QUERIES]
        return list(dict.fromkeys([topic.strip()[:200]] + queries))

    def research(self, topic: str, input_type: str, notes: str | None = None) -> ResearchResult:
        queries = self._queries(topic, input_type)

        collector = SourceCollector()
        snippets: dict[str, SearchHit] = {}
        for i, q in enumerate(queries):
            # The first query also asks for news results, which carry publication dates.
            for news in ((False, True) if i == 0 else (False,)):
                try:
                    hits = self.search_provider.search(q, news=news)
                except RuntimeError:
                    if news:
                        continue  # news search is a bonus; ignore its failure
                    raise
                for h in hits:
                    collector.add_consulted(h.url, h.title, h.published_date)
                    snippets.setdefault(h.url, h)

        sources = collector.sources()[:MAX_SOURCES]
        if not sources:
            raise RuntimeError("The web search returned no results for this topic.")

        listing = "\n\n".join(
            f"[{s.id}] {s.title}"
            + (f" (published {s.date_hint})" if s.date_hint else "")
            + f"\n{snippets[s.url].content if s.url in snippets else ''}"
            for s in sources
        )
        user = f"Input type: {input_type}\nUser input:\n\"\"\"\n{topic}\n\"\"\"\n\nSEARCH RESULTS:\n{listing}"
        text = self.llm.complete(WRITE_INSTRUCTIONS, user)

        cited_ids = set(re.findall(r"S\d+", text))
        for s in sources:
            s.cited = s.id in cited_ids

        engine = self.search_provider.used or "web search"
        return ResearchResult(
            topic=topic, text=text.strip(), sources=sources,
            model=f"{self.llm.provider_name} {self.llm.model} + {engine}",
            search_queries=queries,
        )
