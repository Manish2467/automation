"""Claude backup provider + OpenAI->Claude fallback (offline, fake clients)."""

import pytest

from core.fallback import AllProvidersFailed, FallbackFactChecker, FallbackResearcher, Provider
from core.pipeline import Pipeline, default_fact_checker, default_researcher
from core.project_service import ProjectService
from database.models import Stage, StepStatus
from fact_checker.claude_fact_checker import ClaudeFactChecker
from fact_checker.openai_fact_checker import OpenAIFactChecker, build_prompt
from research.claude_researcher import ClaudeResearcher, extract_claude_research
from research.openai_researcher import OpenAIResearcher
from tests.fakes import (FakeClaudeClient, FakeClient, draft, fake_claude_search_response,
                         fake_search_response)


class Boom(Exception):
    pass


class RateLimitError(Exception):  # same class name as the SDKs' error
    pass


# ---------- Claude researcher ----------
def test_claude_extract_sources_citations_and_page_age():
    r = extract_claude_research([fake_claude_search_response()], "topic", "claude-opus-5-5")
    assert [(s.id, s.url, s.cited) for s in r.sources] == [
        ("S1", "https://www.britannica.com/octopus", True),
        ("S2", "https://consulted.example.org/a", False),
    ]
    assert r.sources[0].date_hint == "March 3, 2024"
    assert r.search_queries == ["octopus hearts"]
    assert r.model == "Claude claude-opus-5-5"


def test_claude_search_error_object_is_ignored():
    resp = fake_claude_search_response()
    resp["content"][1]["content"] = {"type": "web_search_tool_result_error", "error_code": "unavailable"}
    resp["content"][2]["citations"] = []
    assert extract_claude_research([resp], "t", "m").sources == []


def test_claude_researcher_request_and_pause_turn_continuation():
    client = FakeClaudeClient(create_results=[
        fake_claude_search_response(stop_reason="pause_turn", text="Part one. "),
        fake_claude_search_response(text="Part two."),
    ])
    r = ClaudeResearcher(client=client, model="claude-opus-5-5").research("Topic here", "Topic")
    calls = client.beta.messages.calls
    assert len(calls) == 2
    first = calls[0][1]
    assert first["model"] == "claude-opus-5-5"
    assert first["tools"][0]["type"] == "web_search_20260209"
    assert first["fallbacks"] == "default"
    assert calls[1][1]["messages"][-1]["role"] == "assistant"  # paused turn sent back
    assert r.text == "Part one. Part two."


def test_claude_refusal_raises():
    resp = fake_claude_search_response(stop_reason="refusal")
    client = FakeClaudeClient(create_results=[resp])
    with pytest.raises(RuntimeError, match="declined"):
        ClaudeResearcher(client=client).research("Topic here", "Topic")


def test_claude_fact_checker_structured_output():
    from research.models import ResearchResult, Source
    research = ResearchResult(topic="t", text="x", sources=[
        Source(id="S1", url="https://a.org", title="A", cited=True, date_hint="2024-01-01")])
    client = FakeClaudeClient(parse_result=draft("Verified", support=("S1",)))
    rep = ClaudeFactChecker(client=client, model="claude-opus-5-5").check(research, "Topic")
    kind, kwargs = client.beta.messages.calls[0]
    assert kind == "parse" and kwargs["output_format"].__name__ == "FactCheckDraft"
    assert rep.overall_verdict == "Verified" and rep.model == "Claude claude-opus-5-5"
    assert "search engine page date: 2024-01-01" in build_prompt(research, "Topic")


def test_missing_anthropic_key_message():
    from config.settings import MissingApiKeyError
    with pytest.raises(MissingApiKeyError, match="ANTHROPIC_API_KEY"):
        ClaudeResearcher().research("Topic here", "Topic")


# ---------- fallback wrapper ----------
class Fixed:
    def __init__(self, value=None, error=None):
        self.value, self.error, self.calls = value, error, 0

    def research(self, *a):
        self.calls += 1
        if self.error:
            raise self.error
        return self.value


def test_first_provider_success_skips_backup():
    a, b = Fixed("A"), Fixed("B")
    fb = FallbackResearcher([Provider("OpenAI", "K1", a), Provider("Claude", "K2", b)])
    assert fb.research("t", "Topic") == "A"
    assert b.calls == 0 and fb.used == "OpenAI" and fb.describe() == "via OpenAI"


def test_falls_back_and_explains_why():
    fb = FallbackResearcher([Provider("OpenAI", "OPENAI_API_KEY", Fixed(error=RateLimitError("429"))),
                             Provider("Claude", "ANTHROPIC_API_KEY", Fixed("B"))])
    assert fb.research("t", "Topic") == "B"
    assert fb.used == "Claude"
    assert "via Claude" in fb.describe() and "OpenAI failed" in fb.describe()
    assert "OpenAI rate limit" in fb.describe()


def test_all_fail_raises_with_both_reasons():
    fb = FallbackResearcher([Provider("OpenAI", "K", Fixed(error=Boom("x"))),
                             Provider("Claude", "K", Fixed(error=Boom("y")))])
    with pytest.raises(AllProvidersFailed) as e:
        fb.research("t", "Topic")
    assert "OpenAI" in str(e.value) and "Claude" in str(e.value)


def test_state_resets_between_runs():
    a = Fixed(error=Boom("x"))
    fb = FallbackResearcher([Provider("OpenAI", "K", a), Provider("Claude", "K", Fixed("B"))])
    fb.research("t", "Topic")
    a.error = None
    a.value = "A"
    fb.research("t", "Topic")
    assert fb.used == "OpenAI" and fb.failures == []


# ---------- pipeline with real fallback wiring ----------
def make_fallback_pipeline(openai_error=None, claude_ok=True, check_openai_error=None):
    researcher = FallbackResearcher([
        Provider("OpenAI", "OPENAI_API_KEY", OpenAIResearcher(
            client=FakeClient(create_result=fake_search_response(), error=openai_error))),
        Provider("Claude", "ANTHROPIC_API_KEY", ClaudeResearcher(client=FakeClaudeClient(
            create_results=[fake_claude_search_response()], error=None if claude_ok else Boom("down")))),
    ])
    checker = FallbackFactChecker([
        Provider("OpenAI", "OPENAI_API_KEY", OpenAIFactChecker(
            client=FakeClient(parse_result=draft(), error=check_openai_error))),
        Provider("Claude", "ANTHROPIC_API_KEY", ClaudeFactChecker(
            client=FakeClaudeClient(parse_result=draft()))),
    ])
    service = ProjectService()
    return service, Pipeline(service, researcher, checker)


def test_openai_down_claude_does_research_and_fact_check():
    service, pipe = make_fallback_pipeline(openai_error=RateLimitError("429"),
                                           check_openai_error=RateLimitError("429"))
    pid = service.submit_topic("Octopuses have three hearts").id
    out = pipe.run_research(pid)
    assert out.ok
    steps = {s.stage: s for s in service.get_project(pid).steps}
    assert "via Claude" in steps[Stage.RESEARCH].message
    assert "OpenAI failed" in steps[Stage.RESEARCH].message
    assert "via Claude" in steps[Stage.FACT_CHECK].message
    rep = service.get_research_report(pid)
    assert rep["research"]["model"].startswith("Claude")
    assert rep["fact_check"]["model"].startswith("Claude")


def test_mixed_openai_research_claude_fact_check():
    service, pipe = make_fallback_pipeline(check_openai_error=Boom("bad"))
    pid = service.submit_topic("Octopuses have three hearts").id
    assert pipe.run_research(pid).ok
    rep = service.get_research_report(pid)
    assert rep["research"]["model"].startswith("OpenAI")
    assert rep["fact_check"]["model"].startswith("Claude")


def test_both_down_marks_step_failed_with_both_reasons():
    service, pipe = make_fallback_pipeline(openai_error=Boom("x"), claude_ok=False)
    pid = service.submit_topic("Octopuses have three hearts").id
    out = pipe.run_research(pid)
    assert not out.ok
    steps = {s.stage: s for s in service.get_project(pid).steps}
    assert steps[Stage.RESEARCH].status == StepStatus.FAILED
    assert "Every AI provider failed" in steps[Stage.RESEARCH].message
    assert "Claude" in steps[Stage.RESEARCH].message


def test_no_keys_message_lists_the_free_keys():
    service = ProjectService()
    pid = service.submit_topic("Some topic").id
    out = Pipeline(service).run_research(pid)
    assert "No AI provider is set up" in out.message
    assert "GROQ_API_KEY" in out.message and "GEMINI_API_KEY" in out.message


def test_default_order_is_free_first():
    assert [p.name for p in default_researcher().providers] == ["Groq", "Gemini", "OpenAI", "Claude"]
    assert [p.name for p in default_fact_checker().providers] == ["Groq", "Gemini", "OpenAI", "Claude"]


def test_provider_order_can_be_changed(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_ORDER", "gemini, claude, nonsense")
    assert [p.name for p in default_researcher().providers] == ["Gemini", "Claude"]


# ---------- error wording ----------
def test_no_credits_is_reported_as_billing_not_rate_limit():
    from core.errors import friendly_error
    msg = friendly_error(RateLimitError("Error code: 429 - You have no credits remaining."), "OpenAI")
    assert msg.startswith("OpenAI account has no credits left")
    assert "rate limit" in friendly_error(RateLimitError("Too many requests"), "OpenAI")


def test_single_provider_error_names_the_provider():
    service = ProjectService()
    researcher = OpenAIResearcher(client=FakeClient(
        create_result=None, error=RateLimitError("You have no credits remaining")))
    pid = service.submit_topic("Some topic").id
    out = Pipeline(service, researcher, OpenAIFactChecker(client=FakeClient())).run_research(pid)
    assert out.message.startswith("OpenAI account has no credits left")


def test_live_test_never_holds_key_in_a_variable():
    import inspect
    from tests import test_live
    src = inspect.getsource(test_live)
    assert "key," not in src and "REAL_OPENAI_KEY," not in src


def test_missing_package_message_tells_user_what_to_run():
    from core.errors import friendly_error
    msg = friendly_error(ModuleNotFoundError("No module named 'anthropic'", name="anthropic"), "Claude")
    assert "'anthropic' Python package is not installed" in msg
    assert "pip install -r requirements.txt" in msg


def test_missing_key_is_reported_before_package_is_imported(monkeypatch):
    import builtins
    from config.settings import MissingApiKeyError
    real_import = builtins.__import__

    def no_anthropic(name, *a, **k):
        if name == "anthropic":
            raise ModuleNotFoundError("No module named 'anthropic'", name="anthropic")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_anthropic)
    with pytest.raises(MissingApiKeyError):
        ClaudeResearcher().research("Topic here", "Topic")
