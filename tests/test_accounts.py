"""Tests for the database, Google login and progress history. Google itself is replaced by a stand-in."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

import auth
import db
import graph
import main
from test_api import FakeLLM, answer, right_choice, start


class FakeGoogle:
    """Stands in for Google: pretends the person approved and returns their identity."""

    def __init__(self, sub="g-1", email="ada@example.com", name="Ada"):
        self.info = {"sub": sub, "email": email, "name": name, "picture": "http://pic"}

    async def authorize_redirect(self, request, redirect_uri):
        from starlette.responses import RedirectResponse

        return RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?redirect_uri={redirect_uri}")

    async def authorize_access_token(self, request):
        return {"userinfo": self.info}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret")
    monkeypatch.setenv("BASE_URL", "https://coach.example.com")
    main._graph = graph.build_graph(llm=FakeLLM())
    yield TestClient(main.app, follow_redirects=False)
    main._graph = None
    main.app.dependency_overrides.clear()


def sign_in(client, monkeypatch, **who):
    monkeypatch.setattr(auth, "_google", lambda: FakeGoogle(**who))
    res = client.get("/api/auth/callback")
    assert res.status_code == 307 and res.headers["location"] == "https://coach.example.com/"


def play(client, n=2):
    """Play a short all-MCQ interview, answering the first question right and the rest wrong."""
    data = start(client, max_questions=n, format="mcq", mode="easy")
    sid = data["session_id"]
    for i in range(n):
        q = data["question"]
        choice = right_choice(q) if i == 0 else (right_choice(q) + 1) % 4
        data = answer(client, sid, choice=choice).json()
    assert data["status"] == "finished"
    return sid, data


# --- Login -------------------------------------------------------------------
def test_me_when_logged_out(client):
    body = client.get("/api/me").json()
    assert body == {"auth_enabled": True, "user": None}


def test_login_is_off_when_google_is_not_configured(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID")
    assert client.get("/api/me").json()["auth_enabled"] is False
    assert client.get("/api/auth/login").status_code == 503


def test_login_redirects_to_google_with_our_callback_address(client, monkeypatch):
    monkeypatch.setattr(auth, "_google", lambda: FakeGoogle())
    res = client.get("/api/auth/login")
    assert res.status_code in (302, 307)
    assert "redirect_uri=https://coach.example.com/api/auth/callback" in res.headers["location"]


def test_callback_creates_user_and_logs_in(client, monkeypatch):
    sign_in(client, monkeypatch)
    assert client.get("/api/me").json()["user"]["email"] == "ada@example.com"
    with db.get_engine().connect() as c:
        assert c.execute(select(db.User.email)).scalars().all() == ["ada@example.com"]


def test_logging_in_twice_does_not_duplicate_the_user(client, monkeypatch):
    sign_in(client, monkeypatch, name="Ada")
    sign_in(client, monkeypatch, name="Ada Lovelace")
    with db.get_engine().connect() as c:
        assert c.execute(select(db.User.name)).scalars().all() == ["Ada Lovelace"]


def test_failed_google_login_returns_to_the_site(client, monkeypatch):
    class Broken(FakeGoogle):
        async def authorize_access_token(self, request):
            raise RuntimeError("state mismatch")

    monkeypatch.setattr(auth, "_google", lambda: Broken())
    res = client.get("/api/auth/callback")
    assert res.headers["location"] == "https://coach.example.com/?login=failed"
    assert client.get("/api/me").json()["user"] is None


def test_logout(client, monkeypatch):
    sign_in(client, monkeypatch)
    client.post("/api/auth/logout")
    assert client.get("/api/me").json()["user"] is None


# --- History -----------------------------------------------------------------
def test_history_requires_login(client):
    assert client.get("/api/history").status_code == 401
    assert client.delete("/api/history").status_code == 401


def test_guest_interview_is_not_saved(client):
    _, data = play(client)
    assert data["saved"] is False
    with db.get_engine().connect() as c:
        assert c.execute(select(db.Interview.id)).all() == []


def test_signed_in_interview_is_saved_with_its_answers(client, monkeypatch):
    sign_in(client, monkeypatch)
    sid, data = play(client, n=2)
    assert data["saved"] is True
    hist = client.get("/api/history").json()
    assert len(hist["interviews"]) == 1
    row = hist["interviews"][0]
    assert (row["id"], row["correct"], row["total"], row["score"]) == (sid, 1, 2, 5.0)
    assert hist["summary"]["interviews"] == 1 and hist["summary"]["accuracy"] == 50

    detail = client.get(f"/api/history/{sid}").json()
    assert [a["correct"] for a in detail["answers"]] == [True, False]
    assert detail["answers"][0]["options"] and "Overall score" in detail["report"]


def test_quitting_before_answering_saves_nothing(client, monkeypatch):
    sign_in(client, monkeypatch)
    sid = start(client, max_questions=3)["session_id"]
    assert answer(client, sid, "quit").json()["saved"] is False
    assert client.get("/api/history").json()["interviews"] == []


def test_topic_summary_is_weakest_first(client, monkeypatch):
    sign_in(client, monkeypatch)
    play(client, n=2)  # topic1 answered right (10), topic0 wrong (0) with the fake model
    topics = client.get("/api/history").json()["summary"]["topics"]
    assert [t["average"] for t in topics] == sorted(t["average"] for t in topics)
    assert topics[0]["average"] == 0


def test_people_only_see_their_own_history(client, monkeypatch):
    sign_in(client, monkeypatch, sub="g-1", email="ada@example.com")
    sid, _ = play(client)
    client.post("/api/auth/logout")
    sign_in(client, monkeypatch, sub="g-2", email="bob@example.com")
    assert client.get("/api/history").json()["interviews"] == []
    assert client.get(f"/api/history/{sid}").status_code == 404


def test_delete_history_removes_interviews_and_answers(client, monkeypatch):
    sign_in(client, monkeypatch)
    play(client)
    assert client.delete("/api/history").json() == {"ok": True}
    assert client.get("/api/history").json()["interviews"] == []
    with db.get_engine().connect() as c:
        assert c.execute(select(db.Answer.id)).all() == []


def test_saving_the_same_interview_twice_does_not_duplicate(client, monkeypatch):
    sign_in(client, monkeypatch)
    sid, _ = play(client)
    values = main.get_graph().get_state(main.cfg(sid)).values
    with Session(db.get_engine()) as session:
        user = session.scalar(select(db.User))
        assert db.save_interview(session, user.id, sid, values) is None
