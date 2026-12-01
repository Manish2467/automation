"""Drives the real Streamlit dashboard in a headless test runner."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from core.project_service import ProjectService

APP = str(Path(__file__).resolve().parent.parent / "dashboard" / "app.py")


def run_app() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    return at


def test_dashboard_loads_with_empty_history():
    at = run_app()
    assert at.title[0].value == "New video"
    assert any("No projects yet" in c.value for c in at.sidebar.caption)


def test_submitting_topic_creates_project_and_opens_it():
    at = run_app()
    at.text_area(key="topic_input").input("Octopuses have three hearts")
    at.radio(key="duration").set_value(30)
    at.button[0]  # sanity: buttons rendered
    at.get("form_submit_button")[0].click().run()
    assert not at.exception, at.exception

    assert at.title[0].value == "Project #1"
    projects = ProjectService().list_projects()
    assert len(projects) == 1 and projects[0].duration_seconds == 30
    # Approve button is present but disabled because nothing is generated yet.
    approve = at.button(key="approve_publish")
    assert approve.disabled is True
    # Project shows in sidebar history.
    assert at.sidebar.button(key="open_1") is not None


def test_empty_topic_shows_error_and_saves_nothing():
    at = run_app()
    at.get("form_submit_button")[0].click().run()
    assert at.error and "at least" in at.error[0].value
    assert ProjectService().list_projects() == []


def test_open_from_history_and_delete():
    ProjectService().submit_topic("Existing project topic")
    at = run_app()
    at.sidebar.button(key="open_1").click().run()
    assert at.title[0].value == "Project #1"
    at.button(key="delete_project").click().run()
    assert at.title[0].value == "New video"
    assert ProjectService().list_projects() == []


# ---------------- Phase 2: research tab (fake OpenAI) ----------------
import core.pipeline as pipeline_module  # noqa: E402
from fact_checker.openai_fact_checker import OpenAIFactChecker  # noqa: E402
from research.openai_researcher import OpenAIResearcher  # noqa: E402
from tests.fakes import FakeClient, draft, fake_search_response  # noqa: E402


def use_fake_openai(monkeypatch, verdict="Verified", support=("S1",), contra=()):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    monkeypatch.setattr(pipeline_module, "OpenAIResearcher",
                        lambda: OpenAIResearcher(client=FakeClient(create_result=fake_search_response())))
    monkeypatch.setattr(pipeline_module, "OpenAIFactChecker",
                        lambda: OpenAIFactChecker(client=FakeClient(
                            parse_result=draft(verdict, support, contra))))


def all_text(at) -> str:
    parts = [e.value for e in at.markdown] + [e.value for e in at.success] + \
            [e.value for e in at.error] + [e.value for e in at.warning] + [e.value for e in at.info]
    return "\n".join(str(p) for p in parts)


def test_submit_runs_research_and_shows_verified_report(monkeypatch):
    use_fake_openai(monkeypatch)
    at = run_app()
    at.text_area(key="topic_input").input("Octopuses have three hearts")
    at.get("form_submit_button")[0].click().run()
    assert not at.exception, at.exception
    text = all_text(at)
    assert "Overall verdict: Verified" in text
    assert "https://www.nhm.ac.uk/octopus" in text  # real source link shown in evidence
    assert at.button(key="run_research").label == "🔁 Re-run research"
    assert len(at.dataframe) == 1


def test_false_claim_shows_blocked_banner(monkeypatch):
    use_fake_openai(monkeypatch, verdict="False", support=(), contra=("S2",))
    at = run_app()
    at.text_area(key="topic_input").input("The moon is made of cheese")
    at.get("form_submit_button")[0].click().run()
    assert not at.exception, at.exception
    assert "Workflow stopped" in all_text(at)
    assert at.button(key="approve_publish").disabled is True


def test_without_key_project_is_saved_and_research_button_disabled():
    at = run_app()
    at.text_area(key="topic_input").input("Octopuses have three hearts")
    at.get("form_submit_button")[0].click().run()
    assert not at.exception, at.exception
    assert at.title[0].value == "Project #1"
    assert "OPENAI_API_KEY is not set" in all_text(at)
    assert at.button(key="run_research").disabled is True
