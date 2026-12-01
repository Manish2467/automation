from fact_checker.models import finalise
from fact_checker.openai_fact_checker import OpenAIFactChecker, build_prompt
from research.models import ResearchResult, Source
from tests.fakes import FakeClient, draft


def research(n_sources=2) -> ResearchResult:
    return ResearchResult(
        topic="Octopuses have three hearts",
        text="Research text",
        sources=[Source(id=f"S{i}", url=f"https://site{i}.org", title=f"Site {i}", cited=True)
                 for i in range(1, n_sources + 1)],
    )


def test_verified_claim_passes():
    rep = finalise(draft("Verified", support=("S1",)), research())
    assert rep.overall_verdict == "Verified"
    assert rep.overall_confidence == "High"
    assert rep.can_proceed is True
    assert rep.warnings == []


def test_unknown_source_ids_are_removed_and_verdict_downgraded():
    rep = finalise(draft("Verified", support=("S9",)), research())
    claim = rep.claims[0]
    assert claim.supporting_evidence == []
    assert claim.verdict == "Insufficient evidence"
    assert claim.confidence == "Low"
    assert rep.can_proceed is False
    assert any("S9" in w for w in rep.warnings)


def test_mixed_valid_and_invalid_ids_keeps_valid_only():
    rep = finalise(draft("Verified", support=("S1", "S7")), research())
    assert rep.claims[0].supporting_evidence[0].source_ids == ["S1"]
    assert rep.overall_verdict == "Verified"


def test_false_without_contradicting_source_is_not_called_false():
    rep = finalise(draft("False", support=(), contra=()), research())
    assert rep.overall_verdict == "Insufficient evidence"


def test_false_claim_blocks():
    rep = finalise(draft("False", support=(), contra=("S2",)), research())
    assert rep.overall_verdict == "False"
    assert rep.can_proceed is False


def test_partially_verified_can_proceed():
    rep = finalise(draft("Partially verified", support=("S1",)), research())
    assert rep.can_proceed is True


def test_overall_is_worst_claim_and_lowest_confidence():
    d = draft("Verified", support=("S1",))
    second = d.claims[0].model_copy(deep=True)
    second.claim = "Their blood is blue"
    second.verdict = "Unverified"
    second.confidence = "Medium"
    d.claims.append(second)
    rep = finalise(d, research())
    assert rep.overall_verdict == "Unverified"
    assert rep.overall_confidence == "Medium"
    assert rep.can_proceed is False


def test_no_claims_is_insufficient():
    d = draft()
    d.claims = []
    rep = finalise(d, research())
    assert rep.overall_verdict == "Insufficient evidence" and not rep.can_proceed


def test_dates_validated_and_applied_to_sources():
    r = research(3)
    finalise(draft(dates={"S1": "2024-05-02", "S2": "last year", "S9": "2020"}), r)
    assert [s.published_date for s in r.sources] == ["2024-05-02", "unknown", "unknown"]


def test_prompt_lists_source_ids_and_handles_no_sources():
    assert "S1: Site 1" in build_prompt(research(), "Topic")
    assert "no sources" in build_prompt(research(0), "Topic")


def test_fact_checker_uses_structured_output():
    client = FakeClient(parse_result=draft("Verified", support=("S1",)))
    rep = OpenAIFactChecker(client=client, model="m").check(research(), "Topic")
    kind, kwargs = client.responses.calls[0]
    assert kind == "parse" and kwargs["text_format"].__name__ == "FactCheckDraft"
    assert rep.overall_verdict == "Verified" and rep.model == "OpenAI m"
