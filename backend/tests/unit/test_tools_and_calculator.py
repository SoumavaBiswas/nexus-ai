"""Unit tests for ToolRegistry, safe AST calculator, datetime, web search, and code interpreter."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest
from pydantic import BaseModel

from app.tools.productivity.calculator import (
    SafeCalculationError,
    build_calculator_tool,
    safe_calculate,
)
from app.tools.productivity.code_interpreter import build_code_interpreter_tool
from app.tools.productivity.datetime_tool import build_datetime_tool
from app.tools.registry import ToolRegistry
from app.tools.retrieval.web_search import build_web_search_tool
from app.tools.schemas import ToolContext, ToolDefinition, ToolOutput


def test_calculator_valid_expressions() -> None:
    assert safe_calculate("2 + 3 * 4") == 14.0
    assert safe_calculate("(10 - 2) / 4") == 2.0
    assert safe_calculate("sqrt(81) + 2**3") == 17.0
    assert round(safe_calculate("pi * 2"), 4) == 6.2832


@pytest.mark.parametrize(
    "bad_expr",
    [
        "__import__('os').system('echo pwned')",
        "open('/etc/passwd').read()",
        "lambda x: x + 1",
        "10 / 0",
        "9 ** 99999",
        "[x for x in range(10)]",
        "unknown_var + 1",
        "",
    ],
)
def test_calculator_rejects_unsafe_or_invalid_inputs(bad_expr: str) -> None:
    with pytest.raises(SafeCalculationError):
        safe_calculate(bad_expr)


@pytest.mark.asyncio
async def test_tool_registry_executes_calculator_and_datetime() -> None:
    registry = ToolRegistry()
    registry.register(build_calculator_tool())
    registry.register(build_datetime_tool())
    registry.register(build_code_interpreter_tool(enabled=False))

    # Disabled code interpreter must NOT be registered
    assert "python_code_interpreter" not in registry.list_names()
    assert "calculator" in registry.list_names()
    assert "datetime" in registry.list_names()

    calc_res = await registry.execute(
        "calculator",
        {"expression": "(15 * 4) + 2"},
        user_id="u1",
        conversation_id="c1",
    )
    assert calc_res["status"] == "success"
    assert "62" in calc_res["output"]

    dt_res = await registry.execute(
        "datetime",
        {"timezone": "Asia/Kolkata"},
        user_id="u1",
        conversation_id="c1",
    )
    assert dt_res["status"] == "success"
    assert "Asia/Kolkata" in dt_res["output"]

    bad_tz = await registry.execute(
        "datetime",
        {"timezone": "Mars/Olympus"},
        user_id="u1",
        conversation_id="c1",
    )
    assert bad_tz["status"] == "error"


@pytest.mark.asyncio
async def test_tool_registry_enforces_permissions_validation_and_timeout() -> None:
    class SlowInput(BaseModel):
        delay: float

    async def slow_handler(params: BaseModel, _ctx: ToolContext) -> ToolOutput:
        assert isinstance(params, SlowInput)
        await asyncio.sleep(params.delay)
        return ToolOutput(status="success", output="done")

    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="slow_tool",
            description="Test timeout tool",
            input_schema=SlowInput,
            handler=slow_handler,
            timeout_seconds=0.05,
            required_permissions=frozenset({"tools:special"}),
        )
    )

    # Permission denied
    perm_res = await registry.execute(
        "slow_tool",
        {"delay": 0.01},
        user_id="u1",
        conversation_id="c1",
        permissions=frozenset({"tools:read"}),
    )
    assert perm_res["status"] == "error"
    assert "permission" in perm_res["error"].lower()

    # Schema validation error
    val_res = await registry.execute(
        "slow_tool",
        {"delay": "not-a-number"},
        user_id="u1",
        conversation_id="c1",
        permissions=frozenset({"tools:special"}),
    )
    assert val_res["status"] == "error"

    # Timeout enforced
    timeout_res = await registry.execute(
        "slow_tool",
        {"delay": 1.0},
        user_id="u1",
        conversation_id="c1",
        permissions=frozenset({"tools:special"}),
    )
    assert timeout_res["status"] == "error"
    assert "timed out" in timeout_res["error"].lower()


@pytest.mark.asyncio
async def test_web_search_tool_preserves_citations_and_handles_failure() -> None:
    fake_tavily = MagicMock()
    fake_tavily.search.return_value = {
        "results": [
            {
                "title": "FastAPI Documentation",
                "url": "https://fastapi.tiangolo.com/",
                "content": "FastAPI is a modern, fast web framework for building APIs with Python.",
            }
        ]
    }
    registry = ToolRegistry()
    registry.register(build_web_search_tool("fake-key", client_override=fake_tavily))

    res = await registry.execute(
        "web_search",
        {"query": "FastAPI framework"},
        user_id="u1",
        conversation_id="c1",
    )
    assert res["status"] == "success"
    assert res["untrusted"] is True
    assert len(res["citations"]) == 1
    assert res["citations"][0]["title"] == "FastAPI Documentation"
    assert res["citations"][0]["url"] == "https://fastapi.tiangolo.com/"

    # Failure handling
    fake_tavily.search.side_effect = RuntimeError("Network down")
    err_res = await registry.execute(
        "web_search",
        {"query": "FastAPI framework"},
        user_id="u1",
        conversation_id="c1",
    )
    assert err_res["status"] == "error"
