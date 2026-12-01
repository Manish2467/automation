"""Free providers: Groq/Gemini chat AI + Tavily/Wikipedia search (offline fakes)."""

from types import SimpleNamespace

import pytest

from config.settings import MissingApiKeyError
from core.fallback import FallbackResearcher, Provider
from fact_checker.chat_fact_checker import ChatFactChecker
from llm.chat import GEMINI, GROQ, ChatLLM, extract_json
from research.search_researcher import SearchPlan, SearchThenWriteResearcher
from research.web_search import FallbackSearch, SearchHit, TavilySearch, WikipediaSearch
from tests.fakes import draft


# ---------- fakes ----------
class FakeChatCompletions:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        text = self.replies.pop(0)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


def fake_chat_client(*replies):
    return SimpleNamespace(chat=SimpleNamespace(completions=FakeChatCompletions(replies)))


class FakeResp:
    def __init__(self, status=200, data=None):
        self.status_code, self._data = status, data or {}

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, **kw):
        self.calls.append(("POST", url, kw))
        return self.responses.pop(0)

    def get(self, url, **kw):
        self.calls.append(("GET", url, kw))
        return self.responses.pop(0)


class FakeSearch:
    name = "FakeSearch"

    def __init__(self, hits):
        self.hits, self.queries = hits, []

    def search(self, query, news=False):
        self.queries.append((query, news))
        return self.hits


HITS = [
    SearchHit("https://www.make-it-in-germany.com/blocked", "Make it in Germany", "Blocked amount is ...",
              "2026-01-05"),
    SearchHit("https://www.auswaertiges-amt.de/visa", "Federal Foreign Office", "Students must prove ..."),
]


# ---------- JSON handling ----------
@pytest.mark.parametrize("text", ['{"queries": ["a"]}', 'Sure!\n```json\n{"queries": ["a"]}\n```',
                                  'Here: {"queries": ["a"]} done'])
def test_extract_json(text):
    assert SearchPlan.model_validate_json(extract_json(text)).queries == ["a"]


def test_complete_json_retries_once_then_succeeds():
    client = fake_chat_client("not json at all", '{"queries": ["x", "y"]}')
    llm = ChatLLM(GROQ, client=client, model="m")
    assert llm.complete_json("sys", "user", SearchPlan).queries == ["x", "y"]
    calls = client.chat.completions.calls
    assert len(calls) == 2 and "not valid" in calls[1]["messages"][1]["content"]
    assert "JSON Schema" in calls[0]["messages"][0]["content"]


def test_complete_json_gives_up_after_retry():
    llm = ChatLLM(GROQ, client=fake_chat_client("nope", "still nope"), model="m")
    with pytest.raises(RuntimeError, match="Groq did not return valid JSON"):
        llm.complete_json("sys", "user", SearchPlan)


def test_real_client_uses_provider_base_url(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    assert "api.groq.com" in str(ChatLLM(GROQ).client.base_url)
    assert "generativelanguage.googleapis.com" in str(ChatLLM(GEMINI).client.base_url)


def test_missing_free_key_message():
    with pytest.raises(MissingApiKeyError, match="GROQ_API_KEY"):
        ChatLLM(GROQ).complete("s", "u")


# ---------- search providers ----------
def test_tavily_request_and_parsing(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    session = FakeSession(FakeResp(200, {"results": [
        {"url": "https://a.org", "title": "A", "content": "x" * 2000, "published_date": "2026-02-01"},
        {"title": "no url"},
    ]}))
    hits = TavilySearch(session=session).search("blocked account", news=True)
    _, url, kw = session.calls[0]
    assert url == "https://api.tavily.com/search"
    assert kw["headers"]["Authorization"] == "Bearer tvly-test"
    assert kw["json"]["topic"] == "news"
    assert len(hits) == 1 and hits[0].published_date == "2026-02-01" and len(hits[0].content) == 700


def test_tavily_bad_key(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "bad")
    with pytest.raises(RuntimeError, match="TAVILY_API_KEY"):
        TavilySearch(session=FakeSession(FakeResp(401))).search("q")


def test_wikipedia_search_two_step():
    session = FakeSession(
        FakeResp(200, {"query": {"search": [{"pageid": 2}, {"pageid": 1}]}}),
        FakeResp(200, {"query": {"pages": {
            "1": {"title": "Octopus", "fullurl": "https://en.wikipedia.org/wiki/Octopus", "extract": "Eight arms"},
            "2": {"title": "Heart", "fullurl": "https://en.wikipedia.org/wiki/Heart", "extract": "Organ"},
        }}}),
    )
    hits = WikipediaSearch(session=session).search("octopus hearts")
    assert [h.url for h in hits] == ["https://en.wikipedia.org/wiki/Heart",
                                     "https://en.wikipedia.org/wiki/Octopus"]
    assert "AIContentFactory" in session.calls[0][2]["headers"]["User-Agent"]


def test_fallback_search_uses_wikipedia_without_tavily_key():
    wiki = FakeSearch(HITS)
    fs = FallbackSearch([TavilySearch(session=FakeSession()), wiki])
    assert fs.search("q") == HITS
    assert fs.used == "FakeSearch" and "TAVILY_API_KEY" in fs.notes[0]


# ---------- search-then-write researcher ----------
def test_researcher_numbers_real_hits_and_ignores_urls_written_by_ai():
    search = FakeSearch(HITS)
    client = fake_chat_client(
        '{"queries": ["germany blocked account amount 2026", "student visa funds"]}',
        "The amount is set yearly [S1]. See https://invented.example.com [S9].",
    )
    r = SearchThenWriteResearcher(ChatLLM(GROQ, client=client, model="gpt-oss"),
                                  FallbackSearch([search])).research("I heard blocked amount...", "Topic")
    assert [s.url for s in r.sources] == [h.url for h in HITS]  # only real search results
    assert [s.id for s in r.sources] == ["S1", "S2"]
    assert [s.cited for s in r.sources] == [True, False]
    assert r.sources[0].date_hint == "2026-01-05"
    assert r.model == "Groq gpt-oss + FakeSearch"
    assert search.queries[0] == ("I heard blocked amount...", False)
    assert ("I heard blocked amount...", True) in search.queries  # news search for dates
    prompt = client.chat.completions.calls[1]["messages"][1]["content"]
    assert "[S1] Make it in Germany (published 2026-01-05)" in prompt


def test_researcher_no_results_raises():
    client = fake_chat_client('{"queries": ["q"]}')
    with pytest.raises(RuntimeError, match="no results"):
        SearchThenWriteResearcher(ChatLLM(GROQ, client=client, model="m"),
                                  FallbackSearch([FakeSearch([])])).research("topic here", "Topic")


def test_chat_fact_checker_applies_safety_rules():
    from research.models import ResearchResult, Source
    research = ResearchResult(topic="t", text="x",
                              sources=[Source(id="S1", url="https://a.org", title="A", cited=True)])
    client = fake_chat_client(draft("Verified", support=("S7",)).model_dump_json())
    rep = ChatFactChecker(ChatLLM(GEMINI, client=client, model="flash")).check(research, "Topic")
    assert rep.overall_verdict == "Insufficient evidence"  # S7 doesn't exist -> downgraded
    assert rep.model == "Gemini flash"


# ---------- fallback skipping ----------
class NoKey:
    def research(self, *a):
        raise MissingApiKeyError("GROQ_API_KEY is not set.")


class Works:
    def research(self, *a):
        return "ok"


def test_providers_without_keys_are_skipped_quietly():
    fb = FallbackResearcher([Provider("Groq", "GROQ_API_KEY", NoKey()),
                             Provider("Gemini", "GEMINI_API_KEY", Works())])
    assert fb.research("t", "Topic") == "ok"
    assert fb.skipped == ["Groq"] and fb.failures == []
    assert fb.describe() == "via Gemini"


def test_gemini_bad_key_400_is_explained():
    from core.errors import friendly_error

    class BadRequestError(Exception):
        body = [{"error": {"code": 400, "message": "Please pass a valid API key"}}]

    msg = friendly_error(BadRequestError("Error code: 400"), "Gemini", "GEMINI_API_KEY")
    assert msg == "Gemini rejected the API key. Check GEMINI_API_KEY is correct."
