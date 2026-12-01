"""Fact-checking with OpenAI structured outputs.

The model only sees the research text and a numbered source list, and must
answer in the exact FactCheckDraft format. It refers to sources by ID only;
the real URLs are attached afterwards from the research data.
"""

from __future__ import annotations

from typing import Any, Protocol

from config import settings
from fact_checker.models import FactCheckDraft, FactCheckReport, finalise
from research.models import ResearchResult

FACT_CHECK_INSTRUCTIONS = """\
You are a strict, neutral fact-checker. You receive a user's input, a research report
and a numbered list of sources that the web search really returned.

Rules:
- Never assume the user's input is true.
- Judge each claim ONLY on the research report and the listed sources. Do not use memory.
- Cite sources ONLY by their IDs (e.g. "S2"). Never write URLs. Never invent IDs.
- Put evidence that supports a claim in supporting_evidence and evidence against it in
  contradicting_evidence. Leave a list empty if there is none.
- Verdicts:
  Verified              = strong, consistent support from credible sources.
  Partially verified    = the core is supported but details are wrong, exaggerated or missing.
  Unverified            = the claim circulates but no credible source confirms it.
  False                 = credible sources contradict it.
  Insufficient evidence = not enough information to decide.
- Confidence: High / Medium / Low, based on source quality, number and agreement.
- source_dates: for each source ID, give the publication date only if the research report or the
  source's "search engine page date" states it,
  in YYYY-MM-DD, YYYY-MM or YYYY format. Otherwise "unknown". Never guess a date.
"""


class FactChecker(Protocol):
    def check(self, research: ResearchResult, input_type: str) -> FactCheckReport: ...


def build_prompt(research: ResearchResult, input_type: str) -> str:
    if research.sources:
        source_lines = "\n".join(
            f"{s.id}: {s.title} ({'cited in report' if s.cited else 'consulted'})"
            + (f" [search engine page date: {s.date_hint}]" if s.date_hint else "")
            + f" - {s.url}"
            for s in research.sources
        )
    else:
        source_lines = "(no sources were returned by the web search)"
    return (
        f"USER INPUT ({input_type}):\n\"\"\"\n{research.topic}\n\"\"\"\n\n"
        f"RESEARCH REPORT:\n\"\"\"\n{research.text}\n\"\"\"\n\n"
        f"SOURCES:\n{source_lines}\n"
    )


class OpenAIFactChecker:
    provider_name = "OpenAI"
    key_env = "OPENAI_API_KEY"

    def __init__(self, client: Any | None = None, model: str | None = None):
        self.model = model or settings.openai_model()
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            api_key = settings.require_key("OPENAI_API_KEY")  # check the key before the import
            from openai import OpenAI

            self._client = OpenAI(api_key=api_key, timeout=180, max_retries=2)
        return self._client

    def check(self, research: ResearchResult, input_type: str) -> FactCheckReport:
        response = self.client.responses.parse(
            model=self.model,
            instructions=FACT_CHECK_INSTRUCTIONS,
            input=build_prompt(research, input_type),
            text_format=FactCheckDraft,
        )
        draft = response.output_parsed
        if draft is None:
            raise RuntimeError("OpenAI did not return a fact-check in the expected format.")
        return finalise(draft, research, model=f"OpenAI {self.model}")
