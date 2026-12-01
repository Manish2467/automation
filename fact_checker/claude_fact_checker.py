"""Backup fact-checker: Claude with structured outputs (same form as OpenAI's)."""

from __future__ import annotations

from typing import Any

from config import settings
from fact_checker.models import FactCheckDraft, FactCheckReport, finalise
from fact_checker.openai_fact_checker import FACT_CHECK_INSTRUCTIONS, build_prompt
from research.claude_researcher import FALLBACK_BETA, check_not_refused
from research.models import ResearchResult


class ClaudeFactChecker:
    provider_name = "Claude"
    key_env = "ANTHROPIC_API_KEY"

    def __init__(self, client: Any | None = None, model: str | None = None):
        self.model = model or settings.claude_model()
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            api_key = settings.require_key("ANTHROPIC_API_KEY")  # check the key before the import
            import anthropic

            self._client = anthropic.Anthropic(api_key=api_key, timeout=300, max_retries=2)
        return self._client

    def check(self, research: ResearchResult, input_type: str) -> FactCheckReport:
        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=16000,
            system=FACT_CHECK_INSTRUCTIONS,
            messages=[{"role": "user", "content": build_prompt(research, input_type)}],
            output_format=FactCheckDraft,
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
        check_not_refused(response)
        draft = getattr(response, "parsed_output", None)
        if draft is None:
            raise RuntimeError("Claude did not return a fact-check in the expected format.")
        return finalise(draft, research, model=f"Claude {self.model}")
