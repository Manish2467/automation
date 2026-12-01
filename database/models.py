"""Plain data definitions used across the app."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Stage(str, Enum):
    """The steps every project moves through, in order."""

    SUBMITTED = "submitted"
    RESEARCH = "research"
    FACT_CHECK = "fact_check"
    SCRIPT = "script"
    AUDIO = "audio"
    VIDEO = "video"
    METADATA = "metadata"
    REVIEW = "review"
    PUBLISH = "publish"

    @property
    def label(self) -> str:
        return STAGE_LABELS[self]


STAGE_LABELS: dict[Stage, str] = {
    Stage.SUBMITTED: "Topic submitted",
    Stage.RESEARCH: "Research",
    Stage.FACT_CHECK: "Fact-check",
    Stage.SCRIPT: "Script",
    Stage.AUDIO: "Voiceover (MP3)",
    Stage.VIDEO: "Video",
    Stage.METADATA: "Title & hashtags",
    Stage.REVIEW: "Your approval",
    Stage.PUBLISH: "Publish",
}

STAGE_ORDER: list[Stage] = list(Stage)


class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"  # e.g. fact-check said the claim is false
    SKIPPED = "skipped"


class ProjectStatus(str, Enum):
    DRAFT = "draft"
    IN_PROGRESS = "in_progress"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    PUBLISHED = "published"
    BLOCKED = "blocked"
    FAILED = "failed"


@dataclass
class WorkflowStep:
    stage: Stage
    status: StepStatus
    message: str | None = None
    updated_at: str | None = None


@dataclass
class Project:
    id: int
    topic: str
    input_type: str
    duration_seconds: int
    notes: str | None
    status: ProjectStatus
    created_at: str
    updated_at: str
    steps: list[WorkflowStep] = field(default_factory=list)

    @property
    def progress(self) -> float:
        """Fraction (0.0 - 1.0) of stages that are completed."""
        if not self.steps:
            return 0.0
        done = sum(1 for s in self.steps if s.status == StepStatus.COMPLETED)
        return done / len(self.steps)

    @property
    def current_stage(self) -> Stage | None:
        """First stage that is not finished yet (None if all done)."""
        for step in self.steps:
            if step.status not in (StepStatus.COMPLETED, StepStatus.SKIPPED):
                return step.stage
        return None
