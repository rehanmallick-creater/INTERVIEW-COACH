"""Database layer: SQLAlchemy models and sessions.

DATABASE_URL decides which SQL database is used:
    sqlite:///./interview_coach.db                      (default: a local file, great for development and tests)
    postgresql+psycopg://user:pass@db:5432/coach        (production: the Postgres container)
The same code runs on both, because SQLAlchemy writes the right SQL for each.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    func,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    google_sub: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # Google's stable id for the person
    email: Mapped[str] = mapped_column(String(320))
    name: Mapped[str] = mapped_column(String(200), default="")
    picture: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    interviews: Mapped[list["Interview"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Interview(Base):
    __tablename__ = "interviews"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # the LangGraph session id
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(100))
    experience: Mapped[str] = mapped_column(String(50))
    mode: Mapped[str] = mapped_column(String(20))
    format: Mapped[str] = mapped_column(String(20))
    score: Mapped[float] = mapped_column(Float)  # average of the answer scores, 0-10
    correct: Mapped[int] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)
    report: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    user: Mapped[User] = relationship(back_populates="interviews")
    answers: Mapped[list["Answer"]] = relationship(
        back_populates="interview", cascade="all, delete-orphan", order_by="Answer.number"
    )


class Answer(Base):
    __tablename__ = "answers"

    id: Mapped[int] = mapped_column(primary_key=True)
    interview_id: Mapped[str] = mapped_column(ForeignKey("interviews.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    qtype: Mapped[str] = mapped_column(String(20))
    topic: Mapped[str] = mapped_column(String(100), index=True)
    difficulty: Mapped[str] = mapped_column(String(20))
    question: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(JSON, default=list)
    correct_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chosen: Mapped[int | None] = mapped_column(Integer, nullable=True)
    answer: Mapped[str] = mapped_column(Text, default="")
    score: Mapped[int] = mapped_column(Integer)
    correct: Mapped[bool] = mapped_column(Boolean)
    strengths: Mapped[str] = mapped_column(Text, default="")
    improvements: Mapped[str] = mapped_column(Text, default="")
    hint: Mapped[str] = mapped_column(Text, default="")

    interview: Mapped[Interview] = relationship(back_populates="answers")


# --- Engine -------------------------------------------------------------------
_engine = None
_SessionLocal = None


def get_engine():
    """Create the engine on first use, and the tables if they do not exist yet."""
    global _engine, _SessionLocal
    if _engine is None:
        url = os.getenv("DATABASE_URL", "sqlite:///./interview_coach.db")
        kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {"pool_pre_ping": True}
        _engine = create_engine(url, **kwargs)
        _SessionLocal = sessionmaker(_engine, expire_on_commit=False)
        Base.metadata.create_all(_engine)
    return _engine


def set_engine(engine) -> None:
    """Use a given engine (tests pass an in-memory SQLite one)."""
    global _engine, _SessionLocal
    _engine = engine
    _SessionLocal = sessionmaker(engine, expire_on_commit=False)
    Base.metadata.create_all(engine)


def get_db():
    """FastAPI dependency: one database session per request, always closed afterwards."""
    get_engine()
    db = _SessionLocal()
    try:
        yield db
    finally:
        db.close()


# --- Queries ------------------------------------------------------------------
def upsert_user(db: Session, sub: str, email: str, name: str, picture: str) -> User:
    """Find the user by Google id, or create them. Name and picture are refreshed on every login."""
    user = db.scalar(select(User).where(User.google_sub == sub))
    if user is None:
        user = User(google_sub=sub, email=email)
        db.add(user)
    user.email, user.name, user.picture = email, name or "", picture or ""
    db.commit()
    return user


def save_interview(db: Session, user_id: int, session_id: str, values: dict) -> Interview | None:
    """Store a finished interview and its answers. Does nothing if no question was answered
    or if this interview was already saved (a retried request must not create duplicates)."""
    transcript = values.get("transcript", [])
    if not transcript or db.get(Interview, session_id) is not None:
        return None
    interview = Interview(
        id=session_id,
        user_id=user_id,
        role=values["role"],
        experience=values["experience"],
        mode=values.get("mode", "adaptive"),
        format=values.get("format", "mixed"),
        score=sum(t["score"] for t in transcript) / len(transcript),
        correct=sum(1 for t in transcript if t["correct"]),
        total=len(transcript),
        report=values.get("report", ""),
        answers=[
            Answer(
                number=t["number"],
                qtype=t["qtype"],
                topic=t["topic"],
                difficulty=t["difficulty"],
                question=t["question"],
                options=t.get("options") or [],
                correct_index=t.get("correct_index"),
                chosen=t.get("chosen"),
                answer=t.get("answer", ""),
                score=t["score"],
                correct=t["correct"],
                strengths=t.get("strengths", ""),
                improvements=t.get("improvements", ""),
                hint=t.get("hint", ""),
            )
            for t in transcript
        ],
    )
    db.add(interview)
    db.commit()
    return interview


def history_summary(db: Session, user_id: int) -> dict:
    """Numbers for the Progress page, computed with SQL aggregates (COUNT, AVG, GROUP BY)."""
    totals = db.execute(
        select(func.count(Interview.id), func.avg(Interview.score), func.sum(Interview.correct), func.sum(Interview.total))
        .where(Interview.user_id == user_id)
    ).one()
    topics = db.execute(
        select(Answer.topic, func.avg(Answer.score), func.count(Answer.id))
        .join(Interview, Answer.interview_id == Interview.id)
        .where(Interview.user_id == user_id)
        .group_by(Answer.topic)
        .order_by(func.avg(Answer.score))
        .limit(10)
    ).all()
    interviews, avg, correct, total = totals
    return {
        "interviews": interviews or 0,
        "average_score": round(float(avg), 1) if avg is not None else 0,
        "accuracy": round(100 * (correct or 0) / total) if total else 0,
        "topics": [{"topic": t, "average": round(float(a), 1), "answers": n} for t, a, n in topics],
    }


def list_interviews(db: Session, user_id: int, limit: int = 50) -> list[Interview]:
    return list(
        db.scalars(
            select(Interview).where(Interview.user_id == user_id).order_by(Interview.created_at.desc()).limit(limit)
        )
    )
