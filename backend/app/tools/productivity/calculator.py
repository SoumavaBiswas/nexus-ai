"""Safe AST-based arithmetic calculator (NEVER uses unrestricted Python eval)."""

from __future__ import annotations

import ast
import math
import operator
from collections.abc import Callable

from pydantic import BaseModel, Field

from app.tools.schemas import ToolContext, ToolDefinition, ToolOutput

MAX_EXPRESSION_LENGTH = 256
MAX_AST_NODES = 80
MAX_EXPONENT = 1000
MAX_MAGNITUDE = 1e100

_BINARY_OPS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_UNARY_OPS: dict[type[ast.unaryop], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_ALLOWED_FUNCS: dict[str, Callable[..., float]] = {
    "abs": abs,
    "round": round,
    "sqrt": math.sqrt,
    "log": math.log,
    "log10": math.log10,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "floor": math.floor,
    "ceil": math.ceil,
    "min": min,
    "max": max,
}

_ALLOWED_CONSTANTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
}


class CalculatorInput(BaseModel):
    expression: str = Field(
        ...,
        min_length=1,
        max_length=MAX_EXPRESSION_LENGTH,
        description="Mathematical expression to evaluate (e.g. '(12.5 * 4) + sqrt(81)').",
    )


class SafeCalculationError(ValueError):
    """Raised when an expression is unsafe or mathematically invalid."""


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)

    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise SafeCalculationError("Only numeric constants are allowed.")
        return float(node.value)

    if isinstance(node, ast.Name):
        if node.id in _ALLOWED_CONSTANTS:
            return _ALLOWED_CONSTANTS[node.id]
        raise SafeCalculationError(f"Unknown identifier '{node.id}'.")

    if isinstance(node, ast.UnaryOp):
        op_fn = _UNARY_OPS.get(type(node.op))
        if op_fn is None:
            raise SafeCalculationError("Unsupported unary operator.")
        return op_fn(_eval_node(node.operand))

    if isinstance(node, ast.BinOp):
        op_fn = _BINARY_OPS.get(type(node.op))
        if op_fn is None:
            raise SafeCalculationError("Unsupported binary operator.")
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
            raise SafeCalculationError("Division by zero is not allowed.")
        if isinstance(node.op, ast.Pow):
            if abs(right) > MAX_EXPONENT:
                raise SafeCalculationError(f"Exponent exceeds safe bound ({MAX_EXPONENT}).")
            if left == 0 and right < 0:
                raise SafeCalculationError("Zero cannot be raised to a negative power.")
            if left < 0 and not right.is_integer():
                raise SafeCalculationError("Negative base with fractional exponent is unsupported.")
        result = op_fn(left, right)
        if not math.isfinite(result) or abs(result) > MAX_MAGNITUDE:
            raise SafeCalculationError("Result exceeds safe numeric bounds.")
        return float(result)

    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_FUNCS:
            raise SafeCalculationError("Unsupported function call.")
        if node.keywords:
            raise SafeCalculationError("Keyword arguments are not supported.")
        args = [_eval_node(arg) for arg in node.args]
        try:
            result = float(_ALLOWED_FUNCS[node.func.id](*args))
        except (ValueError, TypeError, OverflowError) as exc:
            raise SafeCalculationError(f"Math domain error: {exc}") from exc
        if not math.isfinite(result) or abs(result) > MAX_MAGNITUDE:
            raise SafeCalculationError("Result exceeds safe numeric bounds.")
        return result

    raise SafeCalculationError(f"Disallowed expression syntax: {type(node).__name__}.")


def safe_calculate(expression: str) -> float:
    """Safely parse and evaluate an arithmetic expression via Python AST."""
    cleaned = expression.strip()
    if not cleaned:
        raise SafeCalculationError("Expression cannot be empty.")
    if len(cleaned) > MAX_EXPRESSION_LENGTH:
        raise SafeCalculationError("Expression exceeds maximum allowed length.")

    # Convenience: allow caret ^? No — reject ambiguity or keep standard Python **; keep strict AST!
    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError as exc:
        raise SafeCalculationError("Invalid mathematical expression syntax.") from exc

    node_count = sum(1 for _ in ast.walk(tree))
    if node_count > MAX_AST_NODES:
        raise SafeCalculationError("Expression is too complex.")

    return _eval_node(tree)


def _format_number(value: float) -> str:
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return f"{value:.12g}"


async def _handle_calculator(params: BaseModel, _ctx: ToolContext) -> ToolOutput:
    assert isinstance(params, CalculatorInput)
    try:
        result = safe_calculate(params.expression)
        formatted = _format_number(result)
        return ToolOutput(
            status="success",
            output=f"{params.expression} = {formatted}",
            summary=f"Calculated {formatted}",
            untrusted=False,
        )
    except SafeCalculationError as exc:
        return ToolOutput(
            status="error",
            error=str(exc),
            summary=f"Calculation error: {exc}",
            untrusted=False,
        )


def build_calculator_tool(timeout_seconds: float = 5.0) -> ToolDefinition:
    return ToolDefinition(
        name="calculator",
        description=(
            "Safely evaluate arithmetic and mathematical expressions "
            "(supports +, -, *, /, //, %, **, parentheses, sqrt, abs, round, log, sin, cos, tan, pi, e)."
        ),
        input_schema=CalculatorInput,
        handler=_handle_calculator,
        timeout_seconds=timeout_seconds,
        required_permissions=frozenset({"tools:read"}),
        untrusted_output=False,
    )
