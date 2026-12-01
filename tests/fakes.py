"""Fake OpenAI objects for offline tests. They do NOT prove the real API works."""

from __future__ import annotations

from types import SimpleNamespace

from fact_checker.models import ClaimCheck, Evidence, FactCheckDraft, SourceDate


def fake_search_response(text="Octopuses have three hearts [S1].", with_sources=True) -> dict:
    """Shaped like a Responses API result with a web_search_call and a cited message."""
    output = [
        {
            "type": "web_search_call",
            "action": {
                "type": "search",
                "query": "octopus three hearts",
                "sources": [
                    {"type": "url", "url": "https://www.nhm.ac.uk/octopus?utm_source=openai"},
                    {"type": "url", "url": "https://consulted-only.example.org/page"},
                ] if with_sources else [],
            },
        },
        {
            "type": "message",
            "content": [{
                "type": "output_text",
                "text": text,
                "annotations": [
                    {"type": "url_citation", "url": "https://www.nhm.ac.uk/octopus?utm_source=openai",
                     "title": "Natural History Museum", "start_index": 0, "end_index": 5},
                    {"type": "url_citation", "url": "https://ocean.si.edu/octopus",
                     "title": "Smithsonian Ocean", "start_index": 0, "end_index": 5},
                ] if with_sources else [],
            }],
        },
    ]
    return {"output": output}


def draft(verdict="Verified", support=("S1",), contra=(), dates=None) -> FactCheckDraft:
    return FactCheckDraft(
        original_claim="Octopuses have three hearts",
        claims=[ClaimCheck(
            claim="Octopuses have three hearts",
            supporting_evidence=[Evidence(summary="Museum says three hearts.", source_ids=list(support))]
            if support else [],
            contradicting_evidence=[Evidence(summary="Says otherwise.", source_ids=list(contra))]
            if contra else [],
            verdict=verdict,
            confidence="High",
            reasoning="Multiple credible sources agree.",
        )],
        source_dates=[SourceDate(source_id=k, published_date=v) for k, v in (dates or {}).items()],
        summary="Octopuses do have three hearts.",
    )


class FakeResponses:
    def __init__(self, create_result=None, parse_result=None, error=None):
        self.create_result = create_result
        self.parse_result = parse_result
        self.error = error
        self.calls: list[tuple[str, dict]] = []

    def create(self, **kwargs):
        self.calls.append(("create", kwargs))
        if self.error:
            raise self.error
        return self.create_result

    def parse(self, **kwargs):
        self.calls.append(("parse", kwargs))
        if self.error:
            raise self.error
        return SimpleNamespace(output_parsed=self.parse_result)


class FakeClient:
    def __init__(self, **kwargs):
        self.responses = FakeResponses(**kwargs)


# ---------------- Claude (Anthropic) fakes ----------------
def fake_claude_search_response(stop_reason="end_turn", text="Octopuses have three hearts.") -> dict:
    """Shaped like a Messages API result using the web_search server tool."""
    return {
        "stop_reason": stop_reason,
        "content": [
            {"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search",
             "input": {"query": "octopus hearts"}},
            {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
                {"type": "web_search_result", "url": "https://www.britannica.com/octopus",
                 "title": "Octopus | Britannica", "page_age": "March 3, 2024", "encrypted_content": "x"},
                {"type": "web_search_result", "url": "https://consulted.example.org/a",
                 "title": "Consulted page", "page_age": None, "encrypted_content": "x"},
            ]},
            {"type": "text", "text": text, "citations": [
                {"type": "web_search_result_location", "url": "https://www.britannica.com/octopus",
                 "title": "Octopus | Britannica", "cited_text": "three hearts", "encrypted_index": "x"},
            ]},
        ],
    }


class FakeClaudeMessages:
    def __init__(self, create_results=None, parse_result=None, error=None, stop_reason="end_turn"):
        self.create_results = list(create_results or [])
        self.parse_result = parse_result
        self.error = error
        self.stop_reason = stop_reason
        self.calls: list[tuple[str, dict]] = []

    def create(self, **kwargs):
        self.calls.append(("create", {**kwargs, "messages": list(kwargs["messages"])}))
        if self.error:
            raise self.error
        return self.create_results.pop(0)

    def parse(self, **kwargs):
        self.calls.append(("parse", kwargs))
        if self.error:
            raise self.error
        return SimpleNamespace(parsed_output=self.parse_result, stop_reason=self.stop_reason,
                               stop_details=None)


class FakeClaudeClient:
    def __init__(self, **kwargs):
        self.beta = SimpleNamespace(messages=FakeClaudeMessages(**kwargs))
