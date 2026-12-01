"""REAL API tests - cost a few cents each. Skipped unless you opt in:

    RUN_LIVE_TESTS=1 python -m pytest tests/test_live.py -s

Each provider is tested on its own (no fallback), so you can see which works.
"""

import os

import pytest

from tests.conftest import REAL_ANTHROPIC_KEY, REAL_OPENAI_KEY

LIVE = os.getenv("RUN_LIVE_TESTS") == "1"


def _run(monkeypatch, env_name, key, researcher_cls, checker_cls):
    monkeypatch.setenv(env_name, key)
    from core.pipeline import Pipeline
    from core.project_service import ProjectService

    service = ProjectService()
    pid = service.submit_topic("Octopuses have three hearts", "Something I heard", 30).id
    outcome = Pipeline(service, researcher_cls(), checker_cls()).run_research(pid)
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


@pytest.mark.skipif(not (LIVE and REAL_OPENAI_KEY), reason="needs OPENAI_API_KEY + RUN_LIVE_TESTS=1")
def test_openai_live(monkeypatch):
    from fact_checker.openai_fact_checker import OpenAIFactChecker
    from research.openai_researcher import OpenAIResearcher
    _run(monkeypatch, "OPENAI_API_KEY", REAL_OPENAI_KEY, OpenAIResearcher, OpenAIFactChecker)


@pytest.mark.skipif(not (LIVE and REAL_ANTHROPIC_KEY),
                    reason="needs ANTHROPIC_API_KEY + RUN_LIVE_TESTS=1")
def test_claude_live(monkeypatch):
    from fact_checker.claude_fact_checker import ClaudeFactChecker
    from research.claude_researcher import ClaudeResearcher
    _run(monkeypatch, "ANTHROPIC_API_KEY", REAL_ANTHROPIC_KEY, ClaudeResearcher, ClaudeFactChecker)
