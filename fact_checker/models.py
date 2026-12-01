"""The fact-check report format, plus the safety rules applied to it.

The AI fills in `FactCheckDraft`. Then `finalise()` - plain Python, no AI -
removes anything that points to a source that does not exist, downgrades
verdicts that lack real supporting evidence, and works out the overall verdict
and whether the project may continue.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from research.models import ResearchResult

VerdictLiteral = Literal[
    "Verified", "Partially verified", "Unverified", "False", "Insufficient evidence"
]
ConfidenceLiteral = Literal["High", "Medium", "Low"]

# Worst first. The overall verdict is the worst verdict among the claims.
VERDICT_RANK: dict[str, int] = {
    "False": 0,
    "Unverified": 1,
    "Insufficient evidence": 2,
    "Partially verified": 3,
    "Verified": 4,
}
CONFIDENCE_RANK: dict[str, int] = {"Low": 0, "Medium": 1, "High": 2}

# Only these overall verdicts allow the workflow to continue.
PASSING_VERDICTS = {"Verified", "Partially verified"}

_DATE_RE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")


# ---------- what the AI fills in ----------
class Evidence(BaseModel):
    summary: str = Field(description="One or two sentences describing what the source says.")
    source_ids: list[str] = Field(description="IDs like 'S1' from the source list. Nothing else.")


class ClaimCheck(BaseModel):
    claim: str = Field(description="The claim, stated neutrally.")
    supporting_evidence: list[Evidence]
    contradicting_evidence: list[Evidence]
    verdict: VerdictLiteral
    confidence: ConfidenceLiteral
    reasoning: str = Field(description="Why this verdict and confidence, in 1-3 sentences.")


class SourceDate(BaseModel):
    source_id: str
    published_date: str = Field(
        description="YYYY-MM-DD, YYYY-MM or YYYY if the research states it, otherwise 'unknown'."
    )


class FactCheckDraft(BaseModel):
    original_claim: str = Field(description="The user's input, restated as the claim being tested.")
    claims: list[ClaimCheck]
    source_dates: list[SourceDate]
    summary: str = Field(description="2-4 sentence plain-English summary of the findings.")


# ---------- final report (after safety rules) ----------
class FactCheckReport(BaseModel):
    original_claim: str
    claims: list[ClaimCheck]
    summary: str
    overall_verdict: VerdictLiteral
    overall_confidence: ConfidenceLiteral
    can_proceed: bool
    warnings: list[str] = []
    model: str = ""


def finalise(draft: FactCheckDraft, research: ResearchResult, model: str = "") -> FactCheckReport:
    """Apply the non-negotiable rules. Also writes publication dates onto research.sources."""
    valid_ids = {s.id for s in research.sources}
    warnings: list[str] = []

    def clean(evidence: list[Evidence], claim: str) -> list[Evidence]:
        kept = []
        for ev in evidence:
            good = [sid for sid in ev.source_ids if sid in valid_ids]
            bad = [sid for sid in ev.source_ids if sid not in valid_ids]
            if bad:
                warnings.append(
                    f"Removed reference(s) to unknown source {', '.join(bad)} in claim '{claim[:60]}'."
                )
            if good:
                kept.append(Evidence(summary=ev.summary, source_ids=good))
            else:
                warnings.append(f"Dropped evidence with no valid source in claim '{claim[:60]}'.")
        return kept

    claims: list[ClaimCheck] = []
    for c in draft.claims:
        c = c.model_copy(deep=True)
        c.supporting_evidence = clean(c.supporting_evidence, c.claim)
        c.contradicting_evidence = clean(c.contradicting_evidence, c.claim)
        if c.verdict in PASSING_VERDICTS and not c.supporting_evidence:
            warnings.append(
                f"'{c.claim[:60]}' was marked {c.verdict} without a real supporting source; "
                "downgraded to Insufficient evidence."
            )
            c.verdict = "Insufficient evidence"
            c.confidence = "Low"
        if c.verdict == "False" and not c.contradicting_evidence:
            warnings.append(
                f"'{c.claim[:60]}' was marked False without a contradicting source; "
                "changed to Insufficient evidence."
            )
            c.verdict = "Insufficient evidence"
            c.confidence = "Low"
        claims.append(c)

    if not claims:
        warnings.append("No claims could be checked.")
        overall_verdict, overall_conf = "Insufficient evidence", "Low"
    else:
        overall_verdict = min((c.verdict for c in claims), key=VERDICT_RANK.__getitem__)
        overall_conf = min((c.confidence for c in claims), key=CONFIDENCE_RANK.__getitem__)

    if not research.sources:
        warnings.append("The web search returned no sources.")

    dates = {d.source_id: d.published_date.strip() for d in draft.source_dates}
    for src in research.sources:
        value = dates.get(src.id, "unknown")
        src.published_date = value if _DATE_RE.match(value) else "unknown"

    return FactCheckReport(
        original_claim=draft.original_claim,
        claims=claims,
        summary=draft.summary,
        overall_verdict=overall_verdict,
        overall_confidence=overall_conf,
        can_proceed=overall_verdict in PASSING_VERDICTS,
        warnings=warnings,
        model=model,
    )
