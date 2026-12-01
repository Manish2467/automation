import json

import pytest

from core.pipeline import Pipeline
from core.project_service import ProjectService
from database.models import ProjectStatus, Stage, StepStatus
from fact_checker.openai_fact_checker import OpenAIFactChecker
from research.openai_researcher import OpenAIResearcher
from tests.fakes import FakeClient, draft, fake_search_response


def make_pipeline(verdict="Verified", support=("S1",), contra=(), research_error=None,
                  check_error=None):
    service = ProjectService()
    researcher = OpenAIResearcher(
        client=FakeClient(create_result=fake_search_response(), error=research_error), model="m")
    checker = OpenAIFactChecker(
        client=FakeClient(parse_result=draft(verdict, support, contra), error=check_error), model="m")
    return service, Pipeline(service, researcher, checker)


def steps(service, pid):
    p = service.get_project(pid)
    return {s.stage: s for s in p.steps}, p


def test_verified_topic_completes_both_steps_and_saves_report():
    service, pipe = make_pipeline()
    pid = service.submit_topic("Octopuses have three hearts").id
    out = pipe.run_research(pid)
    assert out.ok
    st, p = steps(service, pid)
    assert st[Stage.RESEARCH].status == StepStatus.COMPLETED
    assert st[Stage.RESEARCH].message == "3 sources found"
    assert st[Stage.FACT_CHECK].status == StepStatus.COMPLETED
    assert p.status == ProjectStatus.IN_PROGRESS
    rep = service.get_research_report(pid)
    assert rep["overall_verdict"] == "Verified" and rep["can_proceed"]
    assert rep["research"]["sources"][0]["id"] == "S1"
    folder = service.project_folder(pid) / "research"
    assert json.loads((folder / "fact_check.json").read_text())["overall_verdict"] == "Verified"
    assert (folder / "research.json").exists()


@pytest.mark.parametrize("verdict, contra", [("False", ("S2",)), ("Unverified", ()),
                                             ("Insufficient evidence", ())])
def test_failing_verdicts_block_project(verdict, contra):
    service, pipe = make_pipeline(verdict=verdict, support=(), contra=contra)
    pid = service.submit_topic("A dubious claim").id
    out = pipe.run_research(pid)
    assert not out.ok and "stopped" in out.message
    st, p = steps(service, pid)
    assert st[Stage.FACT_CHECK].status == StepStatus.BLOCKED
    assert p.status == ProjectStatus.BLOCKED
    assert service.can_publish(p)[0] is False


def test_research_error_is_recorded_not_raised():
    service, pipe = make_pipeline(research_error=ConnectionError("network down"))
    pid = service.submit_topic("Some topic").id
    out = pipe.run_research(pid)
    assert not out.ok and "network down" in out.message
    st, p = steps(service, pid)
    assert st[Stage.RESEARCH].status == StepStatus.FAILED
    assert st[Stage.FACT_CHECK].status == StepStatus.PENDING
    assert p.status == ProjectStatus.FAILED
    assert service.get_research_report(pid) is None


def test_fact_check_error_is_recorded():
    service, pipe = make_pipeline(check_error=RuntimeError("bad format"))
    pid = service.submit_topic("Some topic").id
    out = pipe.run_research(pid)
    st, p = steps(service, pid)
    assert st[Stage.RESEARCH].status == StepStatus.COMPLETED
    assert st[Stage.FACT_CHECK].status == StepStatus.FAILED
    assert "bad format" in st[Stage.FACT_CHECK].message


def test_missing_key_message_reaches_the_step():
    service = ProjectService()
    pid = service.submit_topic("Some topic").id
    out = Pipeline(service).run_research(pid)  # real classes, no key set
    assert "OPENAI_API_KEY is not set" in out.message
    st, _ = steps(service, pid)
    assert "OPENAI_API_KEY" in st[Stage.RESEARCH].message


def test_rerun_replaces_report_and_unblocks():
    service, pipe = make_pipeline(verdict="False", support=(), contra=("S2",))
    pid = service.submit_topic("Some topic").id
    pipe.run_research(pid)
    _, pipe2 = make_pipeline(verdict="Verified")
    pipe2.service = service
    pipe2.repo = service.repo
    assert pipe2.run_research(pid).ok
    assert service.get_research_report(pid)["overall_verdict"] == "Verified"
    assert service.get_project(pid).status == ProjectStatus.IN_PROGRESS


def test_delete_project_removes_report():
    service, pipe = make_pipeline()
    pid = service.submit_topic("Some topic").id
    pipe.run_research(pid)
    service.delete_project(pid)
    assert service.get_research_report(pid) is None


def test_upgrade_from_schema_v1_keeps_projects(tmp_path):
    import sqlite3
    from database import db
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(db._MIGRATIONS[1])
    conn.execute("INSERT INTO projects (topic, input_type, duration_seconds) VALUES ('old', 'Topic', 60)")
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()
    conn = db.connect(path)
    assert conn.execute("SELECT topic FROM projects").fetchone()[0] == "old"
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
    conn.execute("SELECT * FROM research_reports").fetchall()
    conn.close()
