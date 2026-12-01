"""Web research using OpenAI's Responses API with the built-in web_search tool.

Every source URL in the result comes from the API's own search data
(url_citation annotations and web_search_call sources) - never from text the
model wrote - so citations cannot be invented.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit, urlunsplit

from config import settings
from research.models import ResearchResult, Source

RESEARCH_INSTRUCTIONS = """\
You are a careful research assistant for a fact-checked news/explainer video channel.

The user gives you a topic, headline, news story or something they heard.
NEVER assume what the user wrote is true. Treat every factual statement in it as a claim to test.

Do this:
1. List the specific factual claims contained in, or implied by, the user's input.
   If the input is just a topic (not a claim), list the 3-6 key facts a short video would state.
2. Search the web for each claim. Prefer credible sources: official bodies, peer-reviewed
   research, reputable news organisations, encyclopedias, primary documents.
   Look for evidence that CONTRADICTS the claim as well as evidence that supports it.
3. Write a research report. For each claim:
   - what the evidence says, for and against;
   - cite the web pages you used;
   - state each source's publication date ONLY if the page shows it; otherwise say "date not shown".
4. Note anything that is disputed, outdated or that you could not find evidence for.

Rules:
- Only state things supported by pages you actually found. Do not use memory as evidence.
- If you cannot find good evidence, say so plainly.
- Be concise and factual. No script writing.
"""


def _normalise_url(url: str) -> str:
    """Strip tracking bits so the same page is not listed twice."""
    parts = urlsplit(url.strip())
    query = "&".join(
        p for p in parts.query.split("&") if p and not p.lower().startswith("utm_")
    )
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip("/") or "/", query, ""))


def _get(obj: Any, name: str, default: Any = None) -> Any:
    """Read a field from an SDK object or a plain dict."""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def extract_research(response: Any, topic: str, model: str) -> ResearchResult:
    """Turn a Responses API result into a ResearchResult. Pure function (tested offline)."""
    text_parts: list[str] = []
    cited: dict[str, Source] = {}
    consulted: dict[str, tuple[str, str]] = {}  # norm url -> (url, title)
    queries: list[str] = []

    for item in _get(response, "output", []) or []:
        item_type = _get(item, "type")
        if item_type == "web_search_call":
            action = _get(item, "action")
            if action is not None:
                q = _get(action, "query")
                if q:
                    queries.append(q)
                for q in _get(action, "queries", None) or []:
                    queries.append(q)
                for src in _get(action, "sources", None) or []:
                    url = _get(src, "url")
                    if url:
                        consulted.setdefault(_normalise_url(url), (url, ""))
        elif item_type == "message":
            for content in _get(item, "content", []) or []:
                if _get(content, "type") != "output_text":
                    continue
                text_parts.append(_get(content, "text", ""))
                for ann in _get(content, "annotations", []) or []:
                    if _get(ann, "type") != "url_citation":
                        continue
                    url = _get(ann, "url")
                    if not url:
                        continue
                    key = _normalise_url(url)
                    if key not in cited:
                        cited[key] = Source(id="", url=url, title=_get(ann, "title", "") or url, cited=True)

    sources: list[Source] = list(cited.values())
    for key, (url, title) in consulted.items():
        if key not in cited:
            sources.append(Source(id="", url=url, title=title or url, cited=False))
    for i, src in enumerate(sources, start=1):
        src.id = f"S{i}"

    text = "\n".join(t for t in text_parts if t).strip()
    if not text:
        raise RuntimeError("OpenAI returned no research text.")

    return ResearchResult(
        topic=topic,
        text=text,
        sources=sources,
        model=model,
        search_queries=list(dict.fromkeys(queries)),
    )


class OpenAIResearcher:
    def __init__(self, client: Any | None = None, model: str | None = None):
        self.model = model or settings.openai_model()
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            from openai import OpenAI

            self._client = OpenAI(
                api_key=settings.require_key("OPENAI_API_KEY"), timeout=240, max_retries=2
            )
        return self._client

    def research(self, topic: str, input_type: str, notes: str | None = None) -> ResearchResult:
        user_input = f"Input type: {input_type}\nUser input:\n\"\"\"\n{topic}\n\"\"\""
        if notes:
            user_input += f"\n\nCreator notes (not facts, ignore for verification): {notes}"
        response = self.client.responses.create(
            model=self.model,
            instructions=RESEARCH_INSTRUCTIONS,
            input=user_input,
            tools=[{"type": "web_search", "search_context_size": "medium"}],
            tool_choice="auto",  # no sources found => verdict capped at Insufficient evidence
            include=["web_search_call.action.sources"],
        )
        return extract_research(response, topic, self.model)
