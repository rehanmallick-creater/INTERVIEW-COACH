"""Tests for the Interview Coach.

No real LLM or API key is needed: a fake model stands in for Groq, so these run
quickly and for free in CI.
"""
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

import graph
import main


RIGHT = "Right answer"


class FakeLLM:
    """Mimics the things graph.py asks of an LLM."""

    def __init__(self):
        self.asked = 0

    def with_structured_output(self, schema):
        def respond(prompt):
            if schema is graph.McqQuestion:
                self.asked += 1
                return graph.McqQuestion(
                    question=f"MCQ {self.asked}?",
                    topic=f"topic{self.asked % 2}",
                    options=[RIGHT, "Wrong 1", "Wrong 2", "Wrong 3"],
                    correct_index=0,
                    explanation="Because it is.",
                )
            if schema is graph.NextQuestion:
                self.asked += 1
                return graph.NextQuestion(question=f"Question {self.asked}?", topic=f"topic{self.asked % 2}")
            # Evaluation: answers containing "good" score high, everything else low.
            score = 9 if "good" in str(prompt) else 3
            return graph.Evaluation(score=score, strengths="s", improvements="i", model_answer_hint="h")

        return RunnableLambda(respond)

    def invoke(self, prompt):
        return AIMessage(content="## Overall Verdict\nLooks fine.")


@pytest.fixture
def client():
    main._graph = graph.build_graph(llm=FakeLLM())
    yield TestClient(main.app)
    main._graph = None


def start(client, max_questions=3, **extra):
    body = {"role": "Developer", "experience": "fresher", "max_questions": max_questions, **extra}
    res = client.post("/api/sessions", json=body)
    assert res.status_code == 200, res.text
    return res.json()


def answer(client, session_id, text="", choice=None):
    return client.post(f"/api/sessions/{session_id}/answer", json={"answer": text, "choice": choice})


def right_choice(question):
    return question["options"].index(RIGHT)


# --- API behaviour -----------------------------------------------------------
def test_health(client):
    assert client.get("/api/health").json() == {"ok": True}


def test_start_returns_first_question(client):
    data = start(client, mode="medium")
    assert data["status"] == "question"
    assert data["question"]["number"] == 1
    assert data["question"]["difficulty"] == "medium"


def test_question_payload_never_contains_the_answer_key(client):
    q = start(client, format="mcq")["question"]
    assert q["qtype"] == "mcq" and len(q["options"]) == 4
    assert "correct_index" not in q and "explanation" not in q


def test_correct_mcq_answer_scores_ten(client):
    data = start(client, format="mcq")
    fb = answer(client, data["session_id"], choice=right_choice(data["question"])).json()["feedback"]
    assert fb["correct"] is True and fb["score"] == 10
    assert fb["options"][fb["correct_index"]] == RIGHT
    assert fb["hint"] == "Because it is."


def test_wrong_mcq_answer_scores_zero(client):
    data = start(client, format="mcq")
    wrong = (right_choice(data["question"]) + 1) % 4
    fb = answer(client, data["session_id"], choice=wrong).json()["feedback"]
    assert fb["correct"] is False and fb["score"] == 0 and fb["chosen"] == wrong


def test_skipped_mcq_counts_as_wrong(client):
    sid = start(client, format="mcq")["session_id"]
    assert answer(client, sid).json()["feedback"]["correct"] is False


def test_written_answer_is_graded_by_the_llm(client):
    data = start(client, format="written")
    assert data["question"]["qtype"] == "written" and data["question"]["options"] == []
    fb = answer(client, data["session_id"], "good answer").json()["feedback"]
    assert fb["score"] == 9 and fb["correct"] is True


def test_mixed_format_alternates_types(client):
    data = start(client, max_questions=3, format="mixed")
    types = [data["question"]["qtype"]]
    for _ in range(2):
        data = answer(client, data["session_id"], "good answer", choice=0).json()
        types.append(data["question"]["qtype"] if data["status"] == "question" else None)
    assert types[:2] == ["mcq", "written"]


def test_full_interview_finishes_with_report(client):
    sid = start(client, max_questions=2, format="written")["session_id"]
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
    sid = start(client, max_questions=1, format="written")["session_id"]
    answer(client, sid, "good answer")
    assert answer(client, sid, "again").status_code == 409


def test_invalid_request_is_rejected(client):
    assert client.post("/api/sessions", json={"role": "x", "max_questions": 99}).status_code == 422
    assert client.post("/api/sessions", json={"role": "Dev", "mode": "insane"}).status_code == 422


# --- Modes -------------------------------------------------------------------
def test_fixed_mode_never_changes_difficulty(client):
    data = start(client, max_questions=4, mode="easy", format="written")
    for _ in range(3):
        assert data["question"]["difficulty"] == "easy"
        data = answer(client, data["session_id"], "good answer").json()


def test_hard_mode_starts_hard(client):
    assert start(client, mode="hard")["question"]["difficulty"] == "hard"


def test_adaptive_mode_rises_after_two_strong_answers(client):
    data = start(client, max_questions=4, mode="adaptive", format="written")
    answer(client, data["session_id"], "good answer")
    data = answer(client, data["session_id"], "good answer").json()
    assert data["question"]["difficulty"] == "hard"


# --- Helpers -----------------------------------------------------------------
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


def test_pick_type():
    assert graph.pick_type("mcq", 2) == "mcq"
    assert graph.pick_type("written", 1) == "written"
    assert [graph.pick_type("mixed", n) for n in (1, 2, 3)] == ["mcq", "written", "mcq"]


def test_mcq_model_cleans_letter_prefixes_and_rejects_bad_options():
    q = graph.McqQuestion(question="q", topic="t", options=["A) one", "B. two", "C: three", "D - four"], correct_index=1, explanation="e")
    assert q.options == ["one", "two", "three", "four"]
    with pytest.raises(ValueError):
        graph.McqQuestion(question="q", topic="t", options=["a", "a", "b", "c"], correct_index=0, explanation="e")
    with pytest.raises(ValueError):
        graph.McqQuestion(question="q", topic="t", options=["a", "b", "c", "d"], correct_index=4, explanation="e")
