"""REAL OpenAI test - costs a few cents. Skipped unless you opt in:

    RUN_LIVE_TESTS=1 python -m pytest tests/test_openai_live.py -s
"""

import os

import pytest

from tests.conftest import REAL_OPENAI_KEY

pytestmark = pytest.mark.skipif(
    not (REAL_OPENAI_KEY and os.getenv("RUN_LIVE_TESTS") == "1"),
    reason="live test: needs OPENAI_API_KEY and RUN_LIVE_TESTS=1",
)


def test_real_research_and_fact_check(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", REAL_OPENAI_KEY)
    from core.pipeline import Pipeline
    from core.project_service import ProjectService

    service = ProjectService()
    pid = service.submit_topic("Octopuses have three hearts", "Something I heard", 30).id
    outcome = Pipeline(service).run_research(pid)
    print("\nOutcome:", outcome.message)
    report = service.get_research_report(pid)
    assert report is not None, outcome.message
    sources = report["research"]["sources"]
    print(f"{len(sources)} sources:")
    for s in sources:
        print(f"  {s['id']} {s['published_date']:>10}  {s['url']}")
    for c in report["fact_check"]["claims"]:
        print(f"  [{c['verdict']} / {c['confidence']}] {c['claim']}")
    assert sources, "web search returned no sources"
    assert all(s["url"].startswith("http") for s in sources)
    # Well-established fact: should not be judged False.
    assert report["overall_verdict"] != "False"
