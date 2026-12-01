"""Runs the workflow steps in order and records progress in the database.

Phase 2: research -> fact-check. Later phases add script, audio, video...
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from config import settings
from core.errors import friendly_error
from core.fallback import FallbackFactChecker, FallbackResearcher, Provider
from core.project_service import ProjectService
from database.models import ProjectStatus, Stage, StepStatus
from fact_checker.models import FactCheckReport
from fact_checker.chat_fact_checker import ChatFactChecker
from fact_checker.claude_fact_checker import ClaudeFactChecker
from fact_checker.openai_fact_checker import FactChecker, OpenAIFactChecker
from research.claude_researcher import ClaudeResearcher
from llm.chat import GEMINI, GROQ, ChatLLM
from research.models import Researcher, ResearchResult
from research.openai_researcher import OpenAIResearcher
from research.search_researcher import SearchThenWriteResearcher

log = logging.getLogger(__name__)


@dataclass
class ResearchOutcome:
    ok: bool
    message: str
    research: ResearchResult | None = None
    report: FactCheckReport | None = None


def _build(kind: str) -> list[Provider]:
    """Providers in the configured order (default: groq, gemini, openai, claude)."""
    providers = []
    for name in settings.ai_provider_order():
        key = settings.AI_PROVIDERS[name]
        if name in ("groq", "gemini"):
            llm = ChatLLM(GROQ if name == "groq" else GEMINI)
            impl = SearchThenWriteResearcher(llm) if kind == "research" else ChatFactChecker(llm)
            label = llm.provider_name
        elif name == "openai":
            impl = OpenAIResearcher() if kind == "research" else OpenAIFactChecker()
            label = "OpenAI"
        else:
            impl = ClaudeResearcher() if kind == "research" else ClaudeFactChecker()
            label = "Claude"
        providers.append(Provider(label, key, impl))
    return providers


def default_researcher() -> FallbackResearcher:
    return FallbackResearcher(_build("research"))


def default_fact_checker() -> FallbackFactChecker:
    return FallbackFactChecker(_build("fact_check"))


def _with_note(message: str, impl: object) -> str:
    """Add 'via Claude — OpenAI failed: …' when a fallback wrapper was used."""
    note = impl.describe() if hasattr(impl, "describe") else ""
    return f"{message} ({note})" if note else message


def _error_message(exc: Exception, impl: object) -> str:
    return friendly_error(exc, getattr(impl, "provider_name", ""), getattr(impl, "key_env", ""))


class Pipeline:
    def __init__(
        self,
        service: ProjectService | None = None,
        researcher: Researcher | None = None,
        fact_checker: FactChecker | None = None,
    ):
        self.service = service or ProjectService()
        self.repo = self.service.repo
        self.researcher = researcher or default_researcher()
        self.fact_checker = fact_checker or default_fact_checker()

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
            msg = _error_message(exc, self.researcher)
            self.repo.update_step(project_id, Stage.RESEARCH, StepStatus.FAILED, msg)
            self.repo.update_status(project_id, ProjectStatus.FAILED)
            return ResearchOutcome(False, msg)
        self.repo.update_step(
            project_id, Stage.RESEARCH, StepStatus.COMPLETED,
            _with_note(f"{len(research.sources)} sources found", self.researcher),
        )

        # --- step 2: fact-check ---
        self.repo.update_step(project_id, Stage.FACT_CHECK, StepStatus.RUNNING, "Checking claims…")
        try:
            report = self.fact_checker.check(research, project.input_type)
        except Exception as exc:  # noqa: BLE001
            log.exception("Fact-check failed for project %s", project_id)
            msg = _error_message(exc, self.fact_checker)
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

        verdict_msg = _with_note(
            f"{report.overall_verdict} ({report.overall_confidence} confidence)", self.fact_checker
        )
        if report.can_proceed:
            self.repo.update_step(project_id, Stage.FACT_CHECK, StepStatus.COMPLETED, verdict_msg)
            self.repo.update_status(project_id, ProjectStatus.IN_PROGRESS)
            return ResearchOutcome(True, verdict_msg, research, report)

        self.repo.update_step(project_id, Stage.FACT_CHECK, StepStatus.BLOCKED,
                              verdict_msg + " — workflow stopped")
        self.repo.update_status(project_id, ProjectStatus.BLOCKED)
        return ResearchOutcome(False, verdict_msg + " — workflow stopped", research, report)
