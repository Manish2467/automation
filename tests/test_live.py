"""REAL API tests - cost a few cents each. Skipped unless you opt in:

    RUN_LIVE_TESTS=1 python -m pytest tests/test_live.py -s

Each provider is tested on its own (no fallback), so you can see which works.
"""

import os

import pytest

from tests import conftest

LIVE = os.getenv("RUN_LIVE_TESTS") == "1"
HAS_OPENAI = bool(conftest.REAL_OPENAI_KEY)
HAS_ANTHROPIC = bool(conftest.REAL_ANTHROPIC_KEY)
HAS_GROQ = bool(conftest.REAL_GROQ_KEY)
HAS_GEMINI = bool(conftest.REAL_GEMINI_KEY)


def _run(monkeypatch, env_name, researcher_factory, checker_factory):
    # Read the key straight into the environment. It is never stored in a variable or
    # passed as an argument, so pytest can't print it in a failure report.
    monkeypatch.setenv(env_name, getattr(conftest, "REAL_" + env_name.replace("_API_KEY", "_KEY")))
    if conftest.REAL_TAVILY_KEY:  # free search for Groq/Gemini (Wikipedia used otherwise)
        monkeypatch.setenv("TAVILY_API_KEY", conftest.REAL_TAVILY_KEY)
    from core.pipeline import Pipeline
    from core.project_service import ProjectService

    service = ProjectService()
    pid = service.submit_topic("Octopuses have three hearts", "Something I heard", 30).id
    outcome = Pipeline(service, researcher_factory(), checker_factory()).run_research(pid)
    print("\nOutcome:", outcome.message)
    report = service.get_research_report(pid)
    assert report is not None, outcome.message
    sources = report["research"]["sources"]
    print(f"Model: {report['research']['model']} / {report['fact_check']['model']}")
    print(f"{len(sources)} sources:")
    for s in sources:
        print(f"  {s['id']} {s['published_date']:>10}  {s['url']}")
    for c in report["fact_check"]["claims"]:
        print(f"  [{c['verdict']} / {c['confidence']}] {c['claim']}")
    for w in report["fact_check"]["warnings"]:
        print("  safety:", w)
    assert sources, "web search returned no sources"
    assert all(s["url"].startswith("http") for s in sources)
    assert report["overall_verdict"] != "False"  # well-established fact


@pytest.mark.skipif(not (LIVE and HAS_OPENAI), reason="needs OPENAI_API_KEY + RUN_LIVE_TESTS=1")
def test_openai_live(monkeypatch):
    from fact_checker.openai_fact_checker import OpenAIFactChecker
    from research.openai_researcher import OpenAIResearcher
    _run(monkeypatch, "OPENAI_API_KEY", OpenAIResearcher, OpenAIFactChecker)


@pytest.mark.skipif(not (LIVE and HAS_ANTHROPIC),
                    reason="needs ANTHROPIC_API_KEY + RUN_LIVE_TESTS=1")
def test_claude_live(monkeypatch):
    from fact_checker.claude_fact_checker import ClaudeFactChecker
    from research.claude_researcher import ClaudeResearcher
    _run(monkeypatch, "ANTHROPIC_API_KEY", ClaudeResearcher, ClaudeFactChecker)


@pytest.mark.skipif(not (LIVE and HAS_GROQ), reason="needs GROQ_API_KEY + RUN_LIVE_TESTS=1")
def test_groq_live(monkeypatch):
    from fact_checker.chat_fact_checker import ChatFactChecker
    from llm.chat import GROQ, ChatLLM
    from research.search_researcher import SearchThenWriteResearcher
    _run(monkeypatch, "GROQ_API_KEY", lambda: SearchThenWriteResearcher(ChatLLM(GROQ)),
         lambda: ChatFactChecker(ChatLLM(GROQ)))


@pytest.mark.skipif(not (LIVE and HAS_GEMINI), reason="needs GEMINI_API_KEY + RUN_LIVE_TESTS=1")
def test_gemini_live(monkeypatch):
    from fact_checker.chat_fact_checker import ChatFactChecker
    from llm.chat import GEMINI, ChatLLM
    from research.search_researcher import SearchThenWriteResearcher
    _run(monkeypatch, "GEMINI_API_KEY", lambda: SearchThenWriteResearcher(ChatLLM(GEMINI)),
         lambda: ChatFactChecker(ChatLLM(GEMINI)))
