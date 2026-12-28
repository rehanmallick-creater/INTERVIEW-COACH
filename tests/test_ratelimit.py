import pytest
from fastapi.testclient import TestClient

import graph
import main
import ratelimit
from test_api import FakeLLM, answer, start


@pytest.fixture
def client():
    main._graph = graph.build_graph(llm=FakeLLM())
    yield TestClient(main.app)
    main._graph = None


# --- The limiter itself (time is passed in, so no waiting) ---------------------
def test_window_allows_up_to_the_limit_then_says_how_long_to_wait():
    w = ratelimit.SlidingWindow()
    assert [w.check("ip", 3, 60, now=t) for t in (0, 1, 2)] == [0, 0, 0]
    assert w.check("ip", 3, 60, now=10) == 50  # the first hit (at 0) leaves the window at 60


def test_window_frees_up_after_the_window_passes():
    w = ratelimit.SlidingWindow()
    for t in (0, 1, 2):
        w.check("ip", 3, 60, now=t)
    assert w.check("ip", 3, 60, now=61) == 0


def test_window_keeps_keys_separate():
    w = ratelimit.SlidingWindow()
    assert w.check("a", 1, 60, now=0) == 0
    assert w.check("a", 1, 60, now=1) > 0
    assert w.check("b", 1, 60, now=1) == 0


# --- On the API ---------------------------------------------------------------
def test_starting_too_many_interviews_returns_429_with_retry_after(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_STARTS_PER_HOUR", "2")
    start(client)
    start(client)
    res = client.post("/api/sessions", json={"role": "Developer", "experience": "fresher"})
    assert res.status_code == 429
    assert "try again" in res.json()["detail"].lower()
    assert int(res.headers["retry-after"]) > 0


def test_each_visitor_has_their_own_limit(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_STARTS_PER_HOUR", "1")
    body = {"role": "Developer", "experience": "fresher"}
    assert client.post("/api/sessions", json=body, headers={"X-Forwarded-For": "1.1.1.1, 10.0.0.2"}).status_code == 200
    assert client.post("/api/sessions", json=body, headers={"X-Forwarded-For": "1.1.1.1, 10.0.0.2"}).status_code == 429
    assert client.post("/api/sessions", json=body, headers={"X-Forwarded-For": "2.2.2.2, 10.0.0.2"}).status_code == 200


def test_daily_cap_applies_to_the_whole_site(client, monkeypatch):
    monkeypatch.setenv("DAILY_INTERVIEW_CAP", "2")
    body = {"role": "Developer", "experience": "fresher"}
    for ip in ("1.1.1.1", "2.2.2.2"):
        assert client.post("/api/sessions", json=body, headers={"X-Forwarded-For": ip}).status_code == 200
    res = client.post("/api/sessions", json=body, headers={"X-Forwarded-For": "3.3.3.3"})
    assert res.status_code == 429 and "limit" in res.json()["detail"].lower()


def test_answers_are_limited_per_minute(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ANSWERS_PER_MINUTE", "2")
    sid = start(client, max_questions=5, format="written")["session_id"]
    assert answer(client, sid, "good answer").status_code == 200
    assert answer(client, sid, "good answer").status_code == 200
    assert answer(client, sid, "good answer").status_code == 429


def test_bad_setting_falls_back_to_the_default(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_STARTS_PER_HOUR", "lots")
    assert start(client)["status"] == "question"


def test_ai_failure_returns_a_friendly_message_without_internal_details(client, monkeypatch):
    class Broken:
        def with_structured_output(self, schema):
            raise RuntimeError("secret internal detail gsk_123")

    main._graph = graph.build_graph(llm=Broken())
    res = client.post("/api/sessions", json={"role": "Developer", "experience": "fresher"})
    assert res.status_code == 502
    assert "gsk_" not in res.text and "internal" not in res.text
