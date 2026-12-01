import sqlite3

import pytest

from config import settings
from database import db
from database.models import STAGE_ORDER, ProjectStatus, Stage, StepStatus
from database.repository import ProjectRepository


def test_database_file_and_tables_are_created():
    conn = db.connect()
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"projects", "workflow_steps"} <= tables
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    conn.close()
    assert settings.database_path().exists()


def test_create_and_get_project_with_all_stages():
    repo = ProjectRepository()
    p = repo.create_project("Octopuses have three hearts", "Topic", 60, "fun tone")
    assert p.id == 1
    assert p.status == ProjectStatus.DRAFT
    assert [s.stage for s in p.steps] == STAGE_ORDER
    assert all(s.status == StepStatus.PENDING for s in p.steps)
    assert p.progress == 0
    assert p.current_stage == Stage.SUBMITTED


def test_update_step_and_status():
    repo = ProjectRepository()
    p = repo.create_project("Some topic here", "Topic", 30)
    repo.update_step(p.id, Stage.SUBMITTED, StepStatus.COMPLETED, "ok")
    repo.update_status(p.id, ProjectStatus.IN_PROGRESS)
    p = repo.get_project(p.id)
    assert p.steps[0].status == StepStatus.COMPLETED
    assert p.steps[0].message == "ok"
    assert p.status == ProjectStatus.IN_PROGRESS
    assert p.current_stage == Stage.RESEARCH
    assert p.progress == pytest.approx(1 / len(STAGE_ORDER))


def test_update_unknown_project_raises():
    repo = ProjectRepository()
    with pytest.raises(ValueError):
        repo.update_step(999, Stage.SUBMITTED, StepStatus.COMPLETED)
    with pytest.raises(ValueError):
        repo.update_status(999, ProjectStatus.FAILED)


def test_list_is_newest_first_and_delete_cascades():
    repo = ProjectRepository()
    a = repo.create_project("First topic", "Topic", 30)
    b = repo.create_project("Second topic", "Headline", 90)
    assert [p.id for p in repo.list_projects()] == [b.id, a.id]
    assert repo.delete_project(a.id) is True
    assert repo.get_project(a.id) is None
    assert repo.delete_project(a.id) is False
    conn = db.connect()
    left = conn.execute("SELECT COUNT(*) FROM workflow_steps WHERE project_id=?", (a.id,))
    assert left.fetchone()[0] == 0
    conn.close()


def test_database_rejects_invalid_duration():
    repo = ProjectRepository()
    with pytest.raises(sqlite3.IntegrityError):
        repo.create_project("Bad duration", "Topic", 45)


def test_data_persists_across_connections():
    ProjectRepository().create_project("Persistent topic", "Topic", 60)
    assert len(ProjectRepository().list_projects()) == 1
