"""FastAPI backend for the Interview Coach.

Run:  uvicorn main:app --reload --port 8000
"""
import logging
import os
import uuid
from typing import Literal

from dotenv import load_dotenv

load_dotenv()

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from langgraph.types import Command
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

import auth
import ratelimit
from db import Interview, User, get_db, history_summary, list_interviews, save_interview
from graph import build_graph, initial_state

log = logging.getLogger("coach")

app = FastAPI(title="Interview Coach API")
# The signed cookie that remembers who is logged in. It only holds the user id, and is signed with SECRET_KEY.
app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SECRET_KEY", "dev-only-change-me"),
    https_only=os.getenv("COOKIE_SECURE", "false").lower() == "true",
    same_site="lax",
    max_age=14 * 24 * 3600,
)
app.include_router(auth.router)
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


@app.post("/api/sessions", dependencies=[Depends(ratelimit.limit_starts)])
def start_session(req: StartRequest):
    graph = get_graph()
    session_id = uuid.uuid4().hex
    try:
        result = graph.invoke(
            initial_state(req.role.strip(), req.experience.strip(), req.max_questions, req.mode, req.format),
            cfg(session_id),
        )
    except Exception:
        log.exception("LLM call failed")  # the details stay in the server log
        raise HTTPException(502, "The AI service didn't respond. Please try again in a moment.")
    return shape(session_id, result)


@app.post("/api/sessions/{session_id}/answer", dependencies=[Depends(ratelimit.limit_answers)])
def answer(
    session_id: str,
    req: AnswerRequest,
    user: User | None = Depends(auth.current_user),
    db: Session = Depends(get_db),
):
    graph = get_graph()
    snapshot = graph.get_state(cfg(session_id))
    if not snapshot.values:
        raise HTTPException(404, "Session not found")
    if not snapshot.next:
        raise HTTPException(409, "Interview already finished")

    before = len(snapshot.values.get("transcript", []))
    try:
        result = graph.invoke(Command(resume={"answer": req.answer, "choice": req.choice}), cfg(session_id))
    except Exception:
        log.exception("LLM call failed")  # the details stay in the server log
        raise HTTPException(502, "The AI service didn't respond. Please try again in a moment.")

    transcript = result.get("transcript", [])
    feedback = transcript[-1] if len(transcript) > before else None
    reply = shape(session_id, result, feedback)

    if reply["status"] == "finished":
        # Signed-in players get the interview saved to the database. Guests just see the results.
        reply["saved"] = False
        if user is not None:
            try:
                values = graph.get_state(cfg(session_id)).values
                reply["saved"] = save_interview(db, user.id, session_id, values) is not None
            except Exception:
                db.rollback()  # never lose the results screen because the database had a problem
    return reply


# --- Progress history (signed-in users only) -------------------------------------
def interview_row(i: Interview) -> dict:
    return {
        "id": i.id,
        "role": i.role,
        "experience": i.experience,
        "mode": i.mode,
        "format": i.format,
        "score": round(i.score, 1),
        "correct": i.correct,
        "total": i.total,
        "date": i.created_at.isoformat(),
    }


@app.get("/api/history")
def history(user: User = Depends(auth.require_user), db: Session = Depends(get_db)):
    return {
        "summary": history_summary(db, user.id),
        "interviews": [interview_row(i) for i in list_interviews(db, user.id)],
    }


@app.get("/api/history/{interview_id}")
def history_detail(interview_id: str, user: User = Depends(auth.require_user), db: Session = Depends(get_db)):
    interview = db.get(Interview, interview_id)
    if interview is None or interview.user_id != user.id:  # other people's interviews look like they do not exist
        raise HTTPException(404, "Interview not found")
    return {
        **interview_row(interview),
        "report": interview.report,
        "answers": [
            {c.name: getattr(a, c.name) for c in a.__table__.columns if c.name not in ("id", "interview_id")}
            for a in interview.answers
        ],
    }


@app.delete("/api/history")
def delete_history(user: User = Depends(auth.require_user), db: Session = Depends(get_db)):
    for interview in list_interviews(db, user.id, limit=100000):
        db.delete(interview)  # the ORM also deletes each interview's answers
    db.commit()
    return {"ok": True}
