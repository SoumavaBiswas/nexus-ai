"""Unit tests for LangGraph classification parsing, conditional routing, and thread isolation."""

from __future__ import annotations

from app.agents.checkpointer import build_thread_id
from app.agents.graph import route_after_classification
from app.agents.nodes.classify_request import is_trivial_direct_chat, parse_classification_json


def test_parse_classification_valid_json() -> None:
    raw = '{"intent": "calculation", "requires_tools": true, "tool_calls": [{"name": "calculator", "arguments": {"expression": "2 + 2"}}]}'
    decision = parse_classification_json(raw, {"calculator", "datetime"}, max_tool_calls=3)
    assert decision.intent == "calculation"
    assert decision.requires_tools is True
    assert len(decision.tool_calls) == 1
    assert decision.tool_calls[0].name == "calculator"


def test_parse_classification_fenced_and_filters_unknown_tools() -> None:
    raw = """```json
    {
      "intent": "multi_tool",
      "requires_tools": true,
      "tool_calls": [
        {"name": "shell_exec", "arguments": {"cmd": "rm -rf /"}},
        {"name": "calculator", "arguments": {"expression": "5 * 6"}},
        {"name": "datetime", "arguments": {"timezone": "UTC"}}
      ]
    }
    ```"""
    decision = parse_classification_json(raw, {"calculator", "datetime"}, max_tool_calls=1)
    assert decision.requires_tools is True
    assert len(decision.tool_calls) == 1
    assert decision.tool_calls[0].name == "calculator"


def test_parse_classification_malformed_output_falls_back_safely() -> None:
    decision = parse_classification_json("not json at all!!!", {"calculator"}, max_tool_calls=3)
    assert decision.intent == "chat"
    assert decision.requires_tools is False
    assert decision.tool_calls == []


def test_route_after_classification_logic() -> None:
    assert (
        route_after_classification(
            {
                "requires_tools": True,
                "planned_tool_calls": [{"name": "calculator", "arguments": {}}],
                "tool_call_count": 0,
                "max_tool_calls": 5,
            }
        )
        == "execute_tools"
    )
    assert (
        route_after_classification(
            {
                "requires_tools": False,
                "planned_tool_calls": [],
                "tool_call_count": 0,
                "max_tool_calls": 5,
            }
        )
        == "generate_response"
    )
    # Enforces max_tool_calls limit
    assert (
        route_after_classification(
            {
                "requires_tools": True,
                "planned_tool_calls": [{"name": "calculator", "arguments": {}}],
                "tool_call_count": 5,
                "max_tool_calls": 5,
            }
        )
        == "generate_response"
    )


def test_checkpoint_thread_id_isolates_users() -> None:
    t1 = build_thread_id("user-1", "conv-1")
    t2 = build_thread_id("user-2", "conv-1")
    assert t1 != t2
    assert "user-1" in t1
    assert "conv-1" in t1


def test_trivial_direct_chat_fast_path() -> None:
    assert is_trivial_direct_chat("hey", []) is True
    assert is_trivial_direct_chat("Hello!", []) is True
    assert is_trivial_direct_chat("Thanks!", []) is True
    assert is_trivial_direct_chat("hey", ["doc-1"]) is False
    assert is_trivial_direct_chat("What is 2 + 2?", []) is False
