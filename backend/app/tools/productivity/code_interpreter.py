"""Python Code Interpreter tool placeholder (intentionally disabled in P0).

Per P0 security requirements (Section 8.5):
- Arbitrary code execution inside FastAPI or Celery worker processes is strictly prohibited.
- Because a dedicated isolated sandbox container/microVM is out of scope for P0, this tool
  remains disabled by default and never executes user-supplied code.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.tools.schemas import ToolContext, ToolDefinition, ToolOutput


class CodeInterpreterInput(BaseModel):
    code: str = Field(..., min_length=1, max_length=8000)


async def _handle_disabled_code_interpreter(_params: BaseModel, _ctx: ToolContext) -> ToolOutput:
    return ToolOutput(
        status="error",
        error="Python code execution is disabled because no isolated sandbox is configured.",
        summary="Code interpreter disabled.",
        untrusted=False,
    )


def build_code_interpreter_tool(enabled: bool = False) -> ToolDefinition:
    # Always force disabled in P0 until a genuine isolated sandbox is integrated.
    return ToolDefinition(
        name="python_code_interpreter",
        description="Execute Python code in an isolated sandbox (disabled in P0).",
        input_schema=CodeInterpreterInput,
        handler=_handle_disabled_code_interpreter,
        timeout_seconds=10.0,
        required_permissions=frozenset({"tools:sandbox_execute"}),
        untrusted_output=True,
        enabled=False if not enabled else False,
    )
