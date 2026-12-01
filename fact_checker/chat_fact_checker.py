"""Fact-checker for OpenAI-compatible chat AIs (Groq, Gemini — free tiers).

Same form (FactCheckDraft), same prompt and same safety rules as the others.
The JSON reply is validated by pydantic; one automatic retry if it's malformed.
"""

from __future__ import annotations

from fact_checker.models import FactCheckDraft, FactCheckReport, finalise
from fact_checker.openai_fact_checker import FACT_CHECK_INSTRUCTIONS, build_prompt
from llm.chat import ChatLLM
from research.models import ResearchResult


class ChatFactChecker:
    def __init__(self, llm: ChatLLM):
        self.llm = llm
        self.provider_name = llm.provider_name
        self.key_env = llm.key_env

    def check(self, research: ResearchResult, input_type: str) -> FactCheckReport:
        draft = self.llm.complete_json(FACT_CHECK_INSTRUCTIONS, build_prompt(research, input_type),
                                       FactCheckDraft)
        return finalise(draft, research, model=f"{self.llm.provider_name} {self.llm.model}")
