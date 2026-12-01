import pytest

from config import settings
from core.project_service import ProjectService, ValidationError
from database.models import ProjectStatus, Stage, StepStatus


@pytest.fixture
def service():
    return ProjectService()


def test_submit_topic_saves_project_and_creates_folders(service):
    p = service.submit_topic("  Octopuses have three hearts  ", "Something I heard", 90, "")
    assert p.topic == "Octopuses have three hearts"  # whitespace trimmed
    assert p.notes is None
    assert p.duration_seconds == 90
    assert p.steps[0].stage == Stage.SUBMITTED
    assert p.steps[0].status == StepStatus.COMPLETED
    folder = service.project_folder(p.id)
    for sub in settings.PROJECT_SUBFOLDERS:
        assert (folder / sub).is_dir()


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"topic": ""}, "at least"),
        ({"topic": "abc"}, "at least"),
        ({"topic": "x" * 2001}, "too long"),
        ({"topic": "Valid topic", "duration_seconds": 45}, "Duration"),
        ({"topic": "Valid topic", "input_type": "Rumour"}, "input type"),
        ({"topic": "Valid topic", "notes": "n" * 2001}, "Notes"),
    ],
)
def test_submit_topic_validation(service, kwargs, message):
    with pytest.raises(ValidationError, match=message):
        service.submit_topic(**kwargs)
    assert service.list_projects() == []


def test_new_project_cannot_be_published(service):
    p = service.submit_topic("A brand new topic")
    allowed, reason = service.can_publish(p)
    assert allowed is False
    assert "Research" in reason


def test_publish_requires_all_stages_and_approval_status(service):
    p = service.submit_topic("A finished topic")
    for stage in [Stage.RESEARCH, Stage.FACT_CHECK, Stage.SCRIPT, Stage.AUDIO,
                  Stage.VIDEO, Stage.METADATA]:
        service.repo.update_step(p.id, stage, StepStatus.COMPLETED)
    p = service.get_project(p.id)
    assert service.can_publish(p)[0] is False  # still draft, not awaiting approval
    service.repo.update_status(p.id, ProjectStatus.AWAITING_APPROVAL)
    assert service.can_publish(service.get_project(p.id))[0] is True


def test_blocked_project_cannot_be_published(service):
    p = service.submit_topic("A false claim")
    service.repo.update_status(p.id, ProjectStatus.BLOCKED)
    allowed, reason = service.can_publish(service.get_project(p.id))
    assert allowed is False and "Blocked" in reason


def test_delete_removes_record_and_folder(service):
    p = service.submit_topic("Delete me please")
    folder = service.project_folder(p.id)
    assert service.delete_project(p.id) is True
    assert not folder.exists()
    assert service.get_project(p.id) is None
