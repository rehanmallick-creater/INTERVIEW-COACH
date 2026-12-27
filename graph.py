"""Interview Coach - LangGraph core.

Flow:
    START -> ask_question -> get_answer (interrupt) -> evaluate -> route
                 ^                                                  |
                 |------------------ more questions ----------------|
                                                                    |
                                         done / user quits -> final_report -> END

Key LangGraph features used:
    * Typed state with reducers (transcript accumulates)
    * Human-in-the-loop via interrupt() + Command(resume=...)
    * Checkpointing (MemorySaver) so each session resumes by thread_id
    * Conditional edges (continue vs. finish)
    * Modes: easy / medium / hard stay fixed; "adaptive" moves difficulty with past scores
    * Two question types: multiple choice (graded in code) and written (graded by the LLM)

Install:  uv pip install langgraph langchain langchain-groq python-dotenv pydantic
.env:     GROQ_API_KEY=...   and   MODEL="openai/gpt-oss-120b"
"""
from __future__ import annotations

# --- standard library ---
import json
import operator
import os
import random
import re
from typing import Annotated, Literal, TypedDict

# --- third-party ---
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, Field, model_validator

# Copy the values from the .env file into os.environ (variables already set in the shell win).
load_dotenv()

QUIT_WORDS = {"quit", "exit", "stop", "end"}
MAX_ATTEMPTS = 3  # tries at structured output before falling back to plain JSON


# ----------------------------------------------------------------------------
# State
# ----------------------------------------------------------------------------
class InterviewState(TypedDict, total=False):
    # config (set once)
    role: str
    experience: str  # e.g. "fresher", "2 years", "senior"
    max_questions: int
    mode: Literal["easy", "medium", "hard", "adaptive"]
    format: Literal["mcq", "written", "mixed"]

    # live progress
    question_num: int
    current_question: str
    current_topic: str
    qtype: Literal["mcq", "written"]
    current_options: list[str]  # multiple choice only
    correct_index: int  # multiple choice only: the answer key stays on the server
    current_explanation: str  # multiple choice only
    difficulty: Literal["easy", "medium", "hard"]
    pending_answer: str
    pending_choice: int | None
    ended_early: bool

    # accumulated data
    transcript: Annotated[list[dict], operator.add]
    topic_scores: dict[str, list[int]]

    # output
    report: str


# ----------------------------------------------------------------------------
# Structured LLM outputs
# ----------------------------------------------------------------------------
class NextQuestion(BaseModel):
    """A written (open-ended) question."""

    question: str = Field(description="One interview question, self-contained.")
    topic: str = Field(description="Short topic label, 1-3 words, e.g. 'SQL joins'.")


_LETTER_PREFIX = re.compile(r"^\s*[A-Da-d]\s*[\).:\-]\s+")  # "A) ", "b. ", "C: ", "D - "


class McqQuestion(BaseModel):
    question: str = Field(description="One multiple choice question, self-contained.")
    topic: str = Field(description="Short topic label, 1-3 words, e.g. 'SQL joins'.")
    options: list[str] = Field(description="Exactly four distinct answer options, without letters like 'A)'.")
    correct_index: int = Field(description="Index (0 to 3) of the single correct option in `options`.")
    explanation: str = Field(description="1-2 sentences on why the correct option is right.")

    @model_validator(mode="after")
    def _check(self):
        self.options = [_LETTER_PREFIX.sub("", o).strip() for o in self.options]
        if len(self.options) != 4 or not all(self.options) or len({o.lower() for o in self.options}) != 4:
            raise ValueError("a multiple choice question needs exactly four distinct, non-empty options")
        if not 0 <= self.correct_index < 4:
            raise ValueError("correct_index must be between 0 and 3")
        return self


class Evaluation(BaseModel):
    score: int = Field(ge=1, le=10, description="Score from 1 (poor) to 10 (excellent).")
    strengths: str = Field(description="What the candidate did well, 1-2 sentences.")
    improvements: str = Field(description="What was missing or wrong, 1-3 sentences.")
    model_answer_hint: str = Field(description="Key points a strong answer would cover.")


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
def get_llm():
    """Groq-hosted model. Reads MODEL (e.g. 'openai/gpt-oss-120b') and GROQ_API_KEY from the environment."""
    if not os.getenv("GROQ_API_KEY"):
        raise RuntimeError("GROQ_API_KEY is not set. Add it to your .env file.")

    return init_chat_model(
        os.getenv("MODEL", "openai/gpt-oss-120b"),
        model_provider="groq",  # needed: without it "openai/..." is mistaken for an OpenAI model
        temperature=0.4,
    )


def message_text(msg) -> str:
    """Plain text of an LLM reply (some providers return a list of content blocks)."""
    body = getattr(msg, "content", str(msg))
    if isinstance(body, list):
        body = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in body)
    return body


def structured_call(llm, schema, prompt: str):
    """Get a `schema` object from the LLM, tolerating models that sometimes skip the tool call.

    1. Normal structured output (tool calling), retried a few times. Some models, e.g. on Groq,
       now and then answer in plain text and the API rejects it with 'tool_use_failed'.
    2. Fallback: ask for plain JSON and validate it ourselves.
    """
    runnable = llm.with_structured_output(schema)
    last_error = None
    for _ in range(MAX_ATTEMPTS):
        try:
            result = runnable.invoke(prompt)
            if result is not None:
                return result
        except Exception as e:  # provider 400s, validation errors, ...
            last_error = e

    json_prompt = (
        f"{prompt}\n\nReply with ONLY a JSON object and no other text, matching this JSON schema:\n"
        f"{json.dumps(schema.model_json_schema())}"
    )
    try:
        text = message_text(llm.invoke(json_prompt))
        match = re.search(r"\{.*\}", text, re.DOTALL)
        return schema.model_validate_json(match.group(0))
    except Exception as e:
        raise RuntimeError(f"The model did not return valid structured output: {last_error or e}") from e


def average(scores: list[int]) -> float:
    """Mean of a list of scores, or 0.0 for an empty list."""
    return sum(scores) / len(scores) if scores else 0.0


def weakest_topics(topic_scores: dict[str, list[int]], n: int = 2) -> list[str]:
    """Up to n topics whose average score is below 7, weakest first."""
    ranked = sorted(topic_scores.items(), key=lambda kv: average(kv[1]))
    return [t for t, s in ranked if average(s) < 7][:n]


def pick_type(fmt: str, number: int) -> str:
    """Which kind of question comes next. 'mixed' alternates: multiple choice, written, multiple choice, ..."""
    if fmt == "mcq":
        return "mcq"
    if fmt == "written":
        return "written"
    return "mcq" if number % 2 == 1 else "written"


def next_difficulty(transcript: list[dict], current: str) -> str:
    """Move up if the last two answers were strong, down if they were weak."""
    recent = [t["score"] for t in transcript[-2:]]
    if len(recent) < 2:
        return current
    avg = sum(recent) / len(recent)
    levels = ["easy", "medium", "hard"]
    i = levels.index(current)
    if avg >= 8:
        i = min(i + 1, 2)
    elif avg <= 4:
        i = max(i - 1, 0)
    return levels[i]


# ----------------------------------------------------------------------------
# Graph
# ----------------------------------------------------------------------------
def build_graph(llm=None, checkpointer=None):
    """Create the interview graph. Pass your own llm or checkpointer to override the defaults (handy in tests)."""
    llm = llm or get_llm()

    def ask_question(state: InterviewState) -> dict:
        """Ask the LLM for the next question, favouring topics the candidate is weak in."""
        asked = [t["question"] for t in state.get("transcript", [])]
        weak = weakest_topics(state.get("topic_scores", {}))
        difficulty = state.get("difficulty", "medium")

        focus = (
            f"The candidate is weak in: {', '.join(weak)}. Prefer one of these topics."
            if weak
            else "Cover a topic not yet asked about."
        )
        number = state.get("question_num", 0) + 1
        qtype = pick_type(state.get("format", "mixed"), number)
        style = (
            "Ask ONE multiple choice question with exactly four options and one correct answer."
            if qtype == "mcq"
            else "Ask ONE open question that can be answered in a few sentences."
        )
        prompt = (
            f"You are a senior interviewer hiring for a {state['role']} "
            f"(candidate level: {state['experience']}).\n"
            f"{style} Difficulty: {difficulty}.\n{focus}\n"
            f"Questions already asked (do not repeat): {asked or 'none'}.\n"
            "Mix technical and practical questions appropriately for the role."
        )

        if qtype == "mcq":
            q: McqQuestion = structured_call(llm, McqQuestion, prompt)
            # Models like to put the right answer first, so shuffle and track where it went.
            order = list(range(4))
            random.shuffle(order)
            return {
                "current_question": q.question,
                "current_topic": q.topic,
                "qtype": "mcq",
                "current_options": [q.options[i] for i in order],
                "correct_index": order.index(q.correct_index),
                "current_explanation": q.explanation,
                "difficulty": difficulty,
                "question_num": number,
            }

        w: NextQuestion = structured_call(llm, NextQuestion, prompt)
        return {
            "current_question": w.question,
            "current_topic": w.topic,
            "qtype": "written",
            "current_options": [],
            "difficulty": difficulty,
            "question_num": number,
        }

    def get_answer(state: InterviewState) -> dict:
        """Pause the graph and wait for the candidate's answer."""
        # Pauses the graph. Resumes with Command(resume={"answer": "...", "choice": 2}).
        # The payload below is what the browser sees. It never includes the answer key.
        reply = interrupt(
            {
                "question": state["current_question"],
                "topic": state["current_topic"],
                "difficulty": state["difficulty"],
                "qtype": state["qtype"],
                "options": state.get("current_options", []),
                "number": state["question_num"],
                "total": state["max_questions"],
            }
        )
        if isinstance(reply, str):
            reply = {"answer": reply}
        return {"pending_answer": reply.get("answer") or "", "pending_choice": reply.get("choice")}

    def evaluate(state: InterviewState) -> dict:
        """Score the answer, or stop early if the candidate quit."""
        answer = state["pending_answer"].strip()
        if answer.lower() in QUIT_WORDS:
            return {"ended_early": True, "question_num": state["question_num"] - 1}

        qtype = state["qtype"]
        entry = {
            "number": state["question_num"],
            "qtype": qtype,
            "topic": state["current_topic"],
            "difficulty": state["difficulty"],
            "question": state["current_question"],
            "options": state.get("current_options", []),
            "answer": answer,
        }

        if qtype == "mcq":
            # Multiple choice is graded in plain code: no LLM call, so it is instant and always fair.
            chosen = state.get("pending_choice")
            correct = chosen == state["correct_index"]
            entry.update(
                score=10 if correct else 0,
                correct=correct,
                correct_index=state["correct_index"],
                chosen=chosen,
                strengths="",
                improvements="",
                hint=state["current_explanation"],
            )
        else:
            ev: Evaluation = structured_call(
                llm,
                Evaluation,
                f"Role: {state['role']} ({state['experience']}).\n"
                f"Question ({state['difficulty']}): {state['current_question']}\n"
                f"Candidate answer: {answer or '(no answer)'}\n\n"
                "Evaluate strictly but constructively.",
            )
            entry.update(
                score=ev.score,
                correct=ev.score >= 7,
                correct_index=None,
                chosen=None,
                strengths=ev.strengths,
                improvements=ev.improvements,
                hint=ev.model_answer_hint,
            )

        topic = state["current_topic"]
        scores = {k: list(v) for k, v in state.get("topic_scores", {}).items()}
        scores.setdefault(topic, []).append(entry["score"])

        history = state.get("transcript", []) + [entry]
        # Fixed modes keep their level. Only "adaptive" moves it up or down.
        if state.get("mode", "adaptive") == "adaptive":
            difficulty = next_difficulty(history, state["difficulty"])
        else:
            difficulty = state["difficulty"]
        return {"transcript": [entry], "topic_scores": scores, "difficulty": difficulty}

    def route(state: InterviewState) -> Literal["ask_question", "final_report"]:
        """Go to the final report when the interview is over, otherwise ask another question."""
        if state.get("ended_early") or state["question_num"] >= state["max_questions"]:
            return "final_report"
        return "ask_question"

    def final_report(state: InterviewState) -> dict:
        """Build the markdown report: overall score, scores by topic, and an LLM-written study plan."""
        transcript = state.get("transcript", [])
        if not transcript:
            return {"report": "No answers were recorded, so there is nothing to report yet."}

        overall = average([t["score"] for t in transcript])
        by_topic = {t: round(average(s), 1) for t, s in state.get("topic_scores", {}).items()}
        summary_input = "\n".join(
            f"Q{t['number']} [{t['topic']}, {t['difficulty']}, {t['qtype']}] score {t['score']}/10 - {t['improvements'] or t['hint']}"
            for t in transcript
        )
        msg = llm.invoke(
            f"Write a concise interview performance report for a {state['role']} candidate "
            f"({state['experience']}). Overall average: {overall:.1f}/10. "
            f"Scores by topic: {by_topic}.\nPer-question notes:\n{summary_input}\n\n"
            "Format in markdown with sections: Overall Verdict, Strengths, Weak Areas, "
            "and a 5-item Study Plan (specific, actionable)."
        )
        body = message_text(msg)
        header = f"**Overall score: {overall:.1f}/10** across {len(transcript)} question(s)\n\n"
        return {"report": header + body}

    g = StateGraph(InterviewState)
    g.add_node("ask_question", ask_question)
    g.add_node("get_answer", get_answer)
    g.add_node("evaluate", evaluate)
    g.add_node("final_report", final_report)

    g.add_edge(START, "ask_question")
    g.add_edge("ask_question", "get_answer")
    g.add_edge("get_answer", "evaluate")
    g.add_conditional_edges("evaluate", route, ["ask_question", "final_report"])
    g.add_edge("final_report", END)

    return g.compile(checkpointer=checkpointer or MemorySaver())


def initial_state(
    role: str, experience: str, max_questions: int = 5, mode: str = "adaptive", fmt: str = "mixed"
) -> InterviewState:
    """Starting state for a new interview session."""
    return {
        "role": role,
        "experience": experience,
        "max_questions": max_questions,
        "mode": mode,
        "format": fmt,
        "question_num": 0,
        "difficulty": mode if mode in ("easy", "medium", "hard") else "medium",
        "transcript": [],
        "topic_scores": {},
        "ended_early": False,
    }
