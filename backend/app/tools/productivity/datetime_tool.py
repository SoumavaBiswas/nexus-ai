"""Timezone-aware current date and time tool."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field

from app.tools.schemas import ToolContext, ToolDefinition, ToolOutput


class DateTimeInput(BaseModel):
    timezone: str = Field(
        default="UTC",
        max_length=64,
        description="IANA timezone name (e.g. 'UTC', 'America/New_York', 'Asia/Kolkata', 'Europe/London').",
    )


async def _handle_datetime(params: BaseModel, _ctx: ToolContext) -> ToolOutput:
    assert isinstance(params, DateTimeInput)
    tz_name = (params.timezone or "UTC").strip()
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ToolOutput(
            status="error",
            error=f"Unknown timezone '{tz_name}'. Use a valid IANA timezone like 'UTC' or 'America/New_York'.",
            summary=f"Invalid timezone '{tz_name}'.",
            untrusted=False,
        )

    now_utc = datetime.now(UTC)
    now_local = now_utc.astimezone(tz)
    output = (
        f"Timezone: {tz_name}\n"
        f"ISO 8601: {now_local.isoformat()}\n"
        f"Date: {now_local.strftime('%A, %B %d, %Y')}\n"
        f"Time: {now_local.strftime('%H:%M:%S %Z (UTC%z)')}\n"
        f"UTC ISO 8601: {now_utc.isoformat()}"
    )
    return ToolOutput(
        status="success",
        output=output,
        summary=f"{now_local.strftime('%Y-%m-%d %H:%M %Z')}",
        untrusted=False,
    )


def build_datetime_tool(timeout_seconds: float = 5.0) -> ToolDefinition:
    return ToolDefinition(
        name="datetime",
        description="Get the current date, time, day of week, and UTC offset for a given IANA timezone.",
        input_schema=DateTimeInput,
        handler=_handle_datetime,
        timeout_seconds=timeout_seconds,
        required_permissions=frozenset({"tools:read"}),
        untrusted_output=False,
    )
