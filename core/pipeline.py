"""Runs the workflow steps in order and records progress in the database.

Phase 2: research -> fact-check. Later phases add script, audio, video...
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from config.settings import MissingApiKeyError
from core.project_service import ProjectService
from database.models import ProjectStatus, Stage, StepStatus
from fact_checker.models import FactCheckReport
from fact_checker.openai_fact_checker import FactChecker, OpenAIFactChecker
from research.models import Researcher, ResearchResult
from research.openai_researcher import OpenAIResearcher

log = logging.getLogger(__name__)


@dataclass
class ResearchOutcome:
    ok: bool
    message: str
    research: ResearchResult | None = None
    report: FactCheckReport | None = None


def friendly_error(exc: Exception) -> str:
    """Turn technical errors into something a non-programmer can act on."""
    if isinstance(exc, MissingApiKeyError):
        return str(exc)
    name = type(exc).__name__
    hints = {
        "AuthenticationError": "OpenAI rejected the API key. Check OPENAI_API_KEY is correct.",
        "PermissionDeniedError": "Your OpenAI account is not allowed to use this model or tool.",
        "RateLimitError": "OpenAI rate limit or billing quota reached. Wait a bit or check billing.",
        "NotFoundError": "The OpenAI model was not found. Check OPENAI_MODEL in your .env.",
        "APIConnectionError": "Could not reach OpenAI. Check your internet connection.",
        "APITimeoutError": "OpenAI took too long to answer. Try again.",
        "BadRequestError": "OpenAI rejected the request",
    }
    hint = hints.get(name)
    detail = str(exc).strip()
    if hint and name == "BadRequestError":
        return f"{hint}: {detail[:300]}"
    return hint or f"{name}: {detail[:300]}"


class Pipeline:
    def __init__(
        self,
        service: ProjectService | None = None,
        researcher: Researcher | None = None,
        fact_checker: FactChecker | None = None,
    ):
        self.service = service or ProjectService()
        self.repo = self.service.repo
        self.researcher = researcher or OpenAIResearcher()
        self.fact_checker = fact_checker or OpenAIFactChecker()

    def run_research(self, project_id: int) -> ResearchOutcome:
        project = self.service.get_project(project_id)
        if project is None:
            raise ValueError(f"Project {project_id} not found")

        self.repo.update_status(project_id, ProjectStatus.IN_PROGRESS)
        self.repo.update_step(project_id, Stage.FACT_CHECK, StepStatus.PENDING)

        # --- step 1: research ---
        self.repo.update_step(project_id, Stage.RESEARCH, StepStatus.RUNNING, "Searching the web…")
        try:
            research = self.researcher.research(project.topic, project.input_type, project.notes)
        except Exception as exc:  # noqa: BLE001 - every failure must be recorded
            log.exception("Research failed for project %s", project_id)
            msg = friendly_error(exc)
            self.repo.update_step(project_id, Stage.RESEARCH, StepStatus.FAILED, msg)
            self.repo.update_status(project_id, ProjectStatus.FAILED)
            return ResearchOutcome(False, msg)
        self.repo.update_step(
            project_id, Stage.RESEARCH, StepStatus.COMPLETED,
            f"{len(research.sources)} sources found",
        )

        # --- step 2: fact-check ---
        self.repo.update_step(project_id, Stage.FACT_CHECK, StepStatus.RUNNING, "Checking claims…")
        try:
            report = self.fact_checker.check(research, project.input_type)
        except Exception as exc:  # noqa: BLE001
            log.exception("Fact-check failed for project %s", project_id)
            msg = friendly_error(exc)
            self.repo.update_step(project_id, Stage.FACT_CHECK, StepStatus.FAILED, msg)
            self.repo.update_status(project_id, ProjectStatus.FAILED)
            return ResearchOutcome(False, msg, research=research)

        # --- save ---
        self.repo.save_research_report(
            project_id,
            research=research.to_dict(),
            fact_check=report.model_dump(),
            overall_verdict=report.overall_verdict,
            overall_confidence=report.overall_confidence,
            can_proceed=report.can_proceed,
        )
        folder = self.service.project_folder(project_id) / "research"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "research.json").write_text(json.dumps(research.to_dict(), indent=2))
        (folder / "fact_check.json").write_text(report.model_dump_json(indent=2))

        verdict_msg = f"{report.overall_verdict} ({report.overall_confidence} confidence)"
        if report.can_proceed:
            self.repo.update_step(project_id, Stage.FACT_CHECK, StepStatus.COMPLETED, verdict_msg)
            self.repo.update_status(project_id, ProjectStatus.IN_PROGRESS)
            return ResearchOutcome(True, verdict_msg, research, report)

        self.repo.update_step(project_id, Stage.FACT_CHECK, StepStatus.BLOCKED,
                              verdict_msg + " — workflow stopped")
        self.repo.update_status(project_id, ProjectStatus.BLOCKED)
        return ResearchOutcome(False, verdict_msg + " — workflow stopped", research, report)
