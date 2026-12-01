"""Try AI providers in order (OpenAI first, then Claude) until one succeeds."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

from core.errors import friendly_error
from fact_checker.models import FactCheckReport
from research.models import ResearchResult

log = logging.getLogger(__name__)


@dataclass
class Provider:
    name: str  # shown to the user, e.g. "OpenAI"
    key_env: str  # e.g. "OPENAI_API_KEY"
    impl: Any  # an object with .research(...) or .check(...)


class AllProvidersFailed(RuntimeError):
    pass


@dataclass
class _FallbackBase:
    providers: list[Provider]
    used: str | None = None  # name of the provider that succeeded last time
    failures: list[str] = field(default_factory=list)  # "OpenAI: <reason>"

    def _run(self, call: Callable[[Any], Any]) -> Any:
        self.used, self.failures = None, []
        for p in self.providers:
            try:
                result = call(p.impl)
            except Exception as exc:  # noqa: BLE001 - any failure means "try the next one"
                log.warning("%s failed: %s", p.name, exc)
                self.failures.append(f"{p.name}: {friendly_error(exc, p.name, p.key_env)}")
                continue
            self.used = p.name
            return result
        raise AllProvidersFailed(" | ".join(self.failures))

    def describe(self) -> str:
        """e.g. 'via Claude — OpenAI failed: rate limit…'"""
        if not self.used:
            return ""
        note = f"via {self.used}"
        if self.failures:
            note += " — " + "; ".join(f.replace(": ", " failed: ", 1) for f in self.failures)
        return note


class FallbackResearcher(_FallbackBase):
    def research(self, topic: str, input_type: str, notes: str | None = None) -> ResearchResult:
        return self._run(lambda impl: impl.research(topic, input_type, notes))


class FallbackFactChecker(_FallbackBase):
    def check(self, research: ResearchResult, input_type: str) -> FactCheckReport:
        return self._run(lambda impl: impl.check(research, input_type))
