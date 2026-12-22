"""Tests for the Interview Prep Coach.

No real LLM or API key is needed: a fake model stands in for Groq, so these run
quickly and for free in CI.
"""
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

import graph
import main


class FakeLLM:
    """Mimics the two things graph.py asks of an LLM."""

    def __init__(self):
        self.asked = 0

    def with_structured_output(self, schema):
        def respond(prompt):
            if schema is graph.NextQuestion:
                self.asked += 1
                return graph.NextQuestion(
                    question=f"Question {self.asked}?", topic=f"topic{self.asked % 2}"
                )
            # Evaluation: answers containing "good" score high, everything else low.
            score = 9 if "good" in str(prompt) else 3
            return graph.Evaluation(
                score=score, strengths="s", improvements="i", model_answer_hint="h"
            )

        return RunnableLambda(respond)

    def invoke(self, prompt):
        return AIMessage(content="## Overall Verdict\nLooks fine.")


@pytest.fixture
def client():
    main._graph = graph.build_graph(llm=FakeLLM())
    yield TestClient(main.app)
    main._graph = None


def start(client, max_questions=3):
    res = client.post(
        "/api/sessions",
        json={"role": "Developer", "experience": "fresher", "max_questions": max_questions},
    )
    assert res.status_code == 200, res.text
    return res.json()


def answer(client, session_id, text):
    return client.post(f"/api/sessions/{session_id}/answer", json={"answer": text})


# --- API behaviour -----------------------------------------------------------
def test_health(client):
    assert client.get("/api/health").json() == {"ok": True}


def test_start_returns_first_question(client):
    data = start(client)
    assert data["status"] == "question"
    assert data["question"]["number"] == 1
    assert data["question"]["difficulty"] == "medium"


def test_answer_returns_feedback_and_next_question(client):
    sid = start(client)["session_id"]
    data = answer(client, sid, "good answer").json()
    assert data["feedback"]["score"] == 9
    assert data["question"]["number"] == 2


def test_full_interview_finishes_with_report(client):
    sid = start(client, max_questions=2)["session_id"]
    answer(client, sid, "good answer")
    data = answer(client, sid, "good answer").json()
    assert data["status"] == "finished"
    assert "Overall score" in data["report"]
    assert len(data["transcript"]) == 2


def test_quit_ends_interview_early(client):
    sid = start(client, max_questions=5)["session_id"]
    data = answer(client, sid, "quit").json()
    assert data["status"] == "finished"


def test_unknown_session_is_404(client):
    assert answer(client, "does-not-exist", "hello").status_code == 404


def test_answering_finished_interview_is_409(client):
    sid = start(client, max_questions=1)["session_id"]
    answer(client, sid, "good answer")
    assert answer(client, sid, "again").status_code == 409


def test_invalid_request_is_rejected(client):
    res = client.post("/api/sessions", json={"role": "x", "max_questions": 99})
    assert res.status_code == 422


# --- Adaptive logic ----------------------------------------------------------
def test_difficulty_rises_after_two_strong_answers(client):
    sid = start(client, max_questions=4)["session_id"]
    answer(client, sid, "good answer")
    data = answer(client, sid, "good answer").json()
    assert data["question"]["difficulty"] == "hard"


def test_next_difficulty_rules():
    strong = [{"score": 9}, {"score": 9}]
    weak = [{"score": 2}, {"score": 3}]
    assert graph.next_difficulty(strong, "medium") == "hard"
    assert graph.next_difficulty(strong, "hard") == "hard"  # capped
    assert graph.next_difficulty(weak, "medium") == "easy"
    assert graph.next_difficulty(weak, "easy") == "easy"  # floored
    assert graph.next_difficulty([{"score": 9}], "medium") == "medium"  # too little data


def test_weakest_topics_only_returns_scores_below_seven():
    scores = {"sql": [3, 4], "python": [9], "docker": [6]}
    assert graph.weakest_topics(scores) == ["sql", "docker"]
    assert graph.weakest_topics({"python": [9]}) == []
