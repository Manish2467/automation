"""The 'manager' layer: what the dashboard calls to do things.

The dashboard never touches the database directly. In later phases this is
where research -> fact-check -> script -> audio -> video will be chained.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from config import settings
from database.models import Project, ProjectStatus, Stage, StepStatus
from database.repository import ProjectRepository

MIN_TOPIC_LENGTH = 5
MAX_TOPIC_LENGTH = 2000
MAX_NOTES_LENGTH = 2000


class ValidationError(ValueError):
    """Raised when user input is not acceptable. Message is shown to the user."""


class ProjectService:
    def __init__(self, repository: ProjectRepository | None = None):
        self.repo = repository or ProjectRepository()

    # ---------- submission ----------
    def submit_topic(
        self,
        topic: str,
        input_type: str = settings.INPUT_TYPES[0],
        duration_seconds: int = 60,
        notes: str | None = None,
    ) -> Project:
        topic = (topic or "").strip()
        notes = (notes or "").strip() or None

        if len(topic) < MIN_TOPIC_LENGTH:
            raise ValidationError(
                f"Please enter a topic of at least {MIN_TOPIC_LENGTH} characters."
            )
        if len(topic) > MAX_TOPIC_LENGTH:
            raise ValidationError(f"Topic is too long (max {MAX_TOPIC_LENGTH} characters).")
        if notes and len(notes) > MAX_NOTES_LENGTH:
            raise ValidationError(f"Notes are too long (max {MAX_NOTES_LENGTH} characters).")
        if input_type not in settings.INPUT_TYPES:
            raise ValidationError(f"Unknown input type: {input_type}")
        if duration_seconds not in settings.VIDEO_DURATIONS:
            raise ValidationError(
                f"Duration must be one of {settings.VIDEO_DURATIONS} seconds."
            )

        project = self.repo.create_project(topic, input_type, duration_seconds, notes)
        self._create_folders(project.id)
        self.repo.update_step(project.id, Stage.SUBMITTED, StepStatus.COMPLETED, "Saved")
        return self.repo.get_project(project.id)  # type: ignore[return-value]

    # ---------- reading ----------
    def get_project(self, project_id: int) -> Project | None:
        return self.repo.get_project(project_id)

    def list_projects(self, limit: int = 100) -> list[Project]:
        return self.repo.list_projects(limit)

    def get_research_report(self, project_id: int) -> dict | None:
        return self.repo.get_research_report(project_id)

    # ---------- approval rules ----------
    @staticmethod
    def can_publish(project: Project) -> tuple[bool, str]:
        """Publishing is only allowed once every earlier stage has completed
        and the project is awaiting your approval. Returns (allowed, reason)."""
        if project.status == ProjectStatus.BLOCKED:
            return False, "Blocked: the fact-check did not support this claim."
        before_publish = [s for s in project.steps if s.stage not in (Stage.REVIEW, Stage.PUBLISH)]
        unfinished = [s.stage.label for s in before_publish if s.status != StepStatus.COMPLETED]
        if unfinished:
            return False, "Not ready yet. Waiting for: " + ", ".join(unfinished) + "."
        if project.status != ProjectStatus.AWAITING_APPROVAL:
            return False, f"Project status is '{project.status.value}'."
        return True, "Ready for your approval."

    # ---------- files ----------
    @staticmethod
    def project_folder(project_id: int) -> Path:
        return settings.projects_dir() / f"project_{project_id}"

    def _create_folders(self, project_id: int) -> None:
        base = self.project_folder(project_id)
        for sub in settings.PROJECT_SUBFOLDERS:
            (base / sub).mkdir(parents=True, exist_ok=True)

    def delete_project(self, project_id: int) -> bool:
        deleted = self.repo.delete_project(project_id)
        folder = self.project_folder(project_id)
        if folder.exists():
            shutil.rmtree(folder)
        return deleted
