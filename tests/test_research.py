import pytest

from research.openai_researcher import OpenAIResearcher, extract_research
from tests.fakes import FakeClient, fake_search_response


def test_extract_uses_only_api_provided_urls_and_dedupes():
    r = extract_research(fake_search_response(), "topic", "m")
    urls = [s.url for s in r.sources]
    # nhm appears as citation AND consulted (with utm) -> listed once, as cited
    assert urls == [
        "https://www.nhm.ac.uk/octopus?utm_source=openai",
        "https://ocean.si.edu/octopus",
        "https://consulted-only.example.org/page",
    ]
    assert [s.id for s in r.sources] == ["S1", "S2", "S3"]
    assert [s.cited for s in r.sources] == [True, True, False]
    assert r.sources[0].title == "Natural History Museum"
    assert r.search_queries == ["octopus three hearts"]
    assert "three hearts" in r.text


def test_urls_typed_in_text_are_not_treated_as_sources():
    resp = fake_search_response(text="See https://made-up.example.com for proof.", with_sources=False)
    r = extract_research(resp, "topic", "m")
    assert r.sources == []


def test_empty_text_raises():
    with pytest.raises(RuntimeError):
        extract_research({"output": []}, "topic", "m")


def test_researcher_sends_web_search_tool():
    client = FakeClient(create_result=fake_search_response())
    r = OpenAIResearcher(client=client, model="test-model").research("Topic here", "Topic", "fun")
    kind, kwargs = client.responses.calls[0]
    assert kind == "create"
    assert kwargs["model"] == "test-model"
    assert kwargs["tools"][0]["type"] == "web_search"
    assert "web_search_call.action.sources" in kwargs["include"]
    assert "Topic here" in kwargs["input"]
    assert r.model == "OpenAI test-model" and len(r.sources) == 3


def test_missing_key_gives_friendly_error():
    from config.settings import MissingApiKeyError
    with pytest.raises(MissingApiKeyError, match="OPENAI_API_KEY"):
        OpenAIResearcher().research("Topic here", "Topic")
