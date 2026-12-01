"""Backup research provider: Claude with Anthropic's server-side web search tool.

As with OpenAI, every source URL comes from the API's own search results
(web_search_tool_result blocks and web_search_result_location citations),
never from text the model wrote.
"""

from __future__ import annotations

from typing import Any

from config import settings
from research.models import ResearchResult
from research.openai_researcher import RESEARCH_INSTRUCTIONS
from research.sources import SourceCollector

WEB_SEARCH_TOOL = {"type": "web_search_20260209", "name": "web_search", "max_uses": 8}
# Opt-in: if Claude's safety filter declines, the API retries on a fallback model.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_CONTINUATIONS = 3  # long searches can pause; we resume them a few times


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def check_not_refused(response: Any) -> None:
    if _get(response, "stop_reason") == "refusal":
        details = _get(response, "stop_details")
        why = _get(details, "explanation") if details else None
        raise RuntimeError(f"Claude declined this request{': ' + why if why else '.'}")


def extract_claude_research(responses: list[Any], topic: str, model: str) -> ResearchResult:
    """Build a ResearchResult from one or more Claude responses. Pure function."""
    text_parts: list[str] = []
    collector = SourceCollector()
    queries: list[str] = []

    for response in responses:
        for block in _get(response, "content", []) or []:
            btype = _get(block, "type")
            if btype == "server_tool_use" and _get(block, "name") == "web_search":
                q = (_get(block, "input") or {}).get("query")
                if q:
                    queries.append(q)
            elif btype == "web_search_tool_result":
                results = _get(block, "content")
                if isinstance(results, list):  # an error is a single object, not a list
                    for r in results:
                        collector.add_consulted(_get(r, "url"), _get(r, "title", ""),
                                                _get(r, "page_age") or "")
            elif btype == "text":
                text_parts.append(_get(block, "text", ""))
                for c in _get(block, "citations", None) or []:
                    if _get(c, "type") == "web_search_result_location":
                        collector.add_cited(_get(c, "url"), _get(c, "title", ""))

    text = "".join(text_parts).strip()
    if not text:
        raise RuntimeError("Claude returned no research text.")
    return ResearchResult(
        topic=topic,
        text=text,
        sources=collector.sources(),
        model=f"Claude {model}",
        search_queries=list(dict.fromkeys(queries)),
    )


class ClaudeResearcher:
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

    def research(self, topic: str, input_type: str, notes: str | None = None) -> ResearchResult:
        user_input = f"Input type: {input_type}\nUser input:\n\"\"\"\n{topic}\n\"\"\""
        if notes:
            user_input += f"\n\nCreator notes (not facts, ignore for verification): {notes}"
        messages: list[dict] = [{"role": "user", "content": user_input}]
        responses = []
        for _ in range(MAX_CONTINUATIONS + 1):
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=RESEARCH_INSTRUCTIONS,
                messages=messages,
                tools=[WEB_SEARCH_TOOL],
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
            check_not_refused(response)
            responses.append(response)
            if _get(response, "stop_reason") != "pause_turn":
                break
            # Search still running on the server: send the paused turn back to continue.
            messages.append({"role": "assistant", "content": _get(response, "content")})
        return extract_claude_research(responses, topic, self.model)
