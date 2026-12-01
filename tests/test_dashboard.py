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
