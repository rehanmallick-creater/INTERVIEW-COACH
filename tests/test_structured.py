"""Tests for structured_call: retry, plain-JSON fallback, and clear failure."""
import pytest
from langchain_core.messages import AIMessage

import graph


class StubRunnable:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def invoke(self, prompt):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class StubLLM:
    def __init__(self, structured_outcomes, plain_text=""):
        self.runnable = StubRunnable(structured_outcomes)
        self.plain_text = plain_text

    def with_structured_output(self, schema):
        return self.runnable

    def invoke(self, prompt):
        return AIMessage(content=self.plain_text)


TOOL_FAIL = Exception("Error code: 400 - tool_use_failed")


def test_retries_after_a_tool_call_failure():
    good = graph.NextQuestion(question="What is a join?", topic="sql")
    llm = StubLLM([TOOL_FAIL, good])
    result = graph.structured_call(llm, graph.NextQuestion, "ask something")
    assert result == good
    assert llm.runnable.calls == 2


def test_falls_back_to_plain_json_when_tool_calls_keep_failing():
    llm = StubLLM(
        [TOOL_FAIL] * graph.MAX_ATTEMPTS,
        plain_text='Sure! Here you go:\n```json\n{"question": "What is an index?", "topic": "sql"}\n```',
    )
    result = graph.structured_call(llm, graph.NextQuestion, "ask something")
    assert result.question == "What is an index?"
    assert result.topic == "sql"
    assert llm.runnable.calls == graph.MAX_ATTEMPTS


def test_raises_a_clear_error_when_nothing_works():
    llm = StubLLM([TOOL_FAIL] * graph.MAX_ATTEMPTS, plain_text="I cannot do that, sorry.")
    with pytest.raises(RuntimeError, match="valid structured output"):
        graph.structured_call(llm, graph.NextQuestion, "ask something")


def test_invalid_json_in_fallback_is_rejected():
    llm = StubLLM([TOOL_FAIL] * graph.MAX_ATTEMPTS, plain_text='{"question": "only half"}')
    with pytest.raises(RuntimeError):
        graph.structured_call(llm, graph.NextQuestion, "ask something")
