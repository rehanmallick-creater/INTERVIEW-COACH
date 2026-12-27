"""FastAPI backend for the Interview Coach.

Run:  uvicorn main:app --reload --port 8000
"""
import uuid
from typing import Literal

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from langgraph.types import Command
from pydantic import BaseModel, Field

from graph import build_graph, initial_state

app = FastAPI(title="Interview Coach API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_graph = None


def get_graph():
    """Build lazily so the server starts even before an API key is configured."""
    global _graph
    if _graph is None:
        try:
            _graph = build_graph()
        except Exception as e:  # missing key, bad MODEL string, etc.
            raise HTTPException(500, f"Could not initialise the LLM: {e}")
    return _graph


def cfg(session_id: str) -> dict:
    return {"configurable": {"thread_id": session_id}}


class StartRequest(BaseModel):
    role: str = Field(min_length=2, max_length=100)
    experience: str = Field(default="fresher", max_length=50)
    max_questions: int = Field(default=5, ge=1, le=15)
    mode: Literal["easy", "medium", "hard", "adaptive"] = "adaptive"
    format: Literal["mcq", "written", "mixed"] = "mixed"


class AnswerRequest(BaseModel):
    answer: str = Field(default="", max_length=5000)  # written answer, or "quit"
    choice: int | None = Field(default=None, ge=0, le=3)  # picked option of a multiple choice question


def shape(session_id: str, result: dict, feedback: dict | None = None) -> dict:
    interrupts = result.get("__interrupt__")
    if interrupts:
        return {
            "session_id": session_id,
            "status": "question",
            "question": interrupts[0].value,
            "feedback": feedback,
        }
    return {
        "session_id": session_id,
        "status": "finished",
        "report": result.get("report", ""),
        "transcript": result.get("transcript", []),
        "topic_scores": result.get("topic_scores", {}),
        "feedback": feedback,
    }


@app.get("/api/health")
def health():
    return {"ok": True}


@app.post("/api/sessions")
def start_session(req: StartRequest):
    graph = get_graph()
    session_id = uuid.uuid4().hex
    try:
        result = graph.invoke(
            initial_state(req.role.strip(), req.experience.strip(), req.max_questions, req.mode, req.format),
            cfg(session_id),
        )
    except Exception as e:
        raise HTTPException(502, f"LLM call failed: {e}")
    return shape(session_id, result)


@app.post("/api/sessions/{session_id}/answer")
def answer(session_id: str, req: AnswerRequest):
    graph = get_graph()
    snapshot = graph.get_state(cfg(session_id))
    if not snapshot.values:
        raise HTTPException(404, "Session not found")
    if not snapshot.next:
        raise HTTPException(409, "Interview already finished")

    before = len(snapshot.values.get("transcript", []))
    try:
        result = graph.invoke(Command(resume={"answer": req.answer, "choice": req.choice}), cfg(session_id))
    except Exception as e:
        raise HTTPException(502, f"LLM call failed: {e}")

    transcript = result.get("transcript", [])
    feedback = transcript[-1] if len(transcript) > before else None
    return shape(session_id, result, feedback)
