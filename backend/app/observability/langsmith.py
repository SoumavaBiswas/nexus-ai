"""LangSmith observability configuration.

Tracing is strictly opt-in via environment variables and never blocks local
development when disabled or unconfigured.
"""

from __future__ import annotations

import logging
import os

from app.core.config import Settings

logger = logging.getLogger(__name__)


def configure_langsmith(settings: Settings) -> bool:
    """Apply LangSmith tracing environment variables safely.

    Returns True if tracing is active, False otherwise.
    """
    if not settings.langsmith_tracing:
        os.environ["LANGSMITH_TRACING"] = "false"
        os.environ["LANGCHAIN_TRACING_V2"] = "false"
        logger.info("LangSmith tracing is disabled.")
        return False

    if not settings.langsmith_api_key or settings.langsmith_api_key.startswith("your_"):
        os.environ["LANGSMITH_TRACING"] = "false"
        os.environ["LANGCHAIN_TRACING_V2"] = "false"
        logger.warning(
            "LANGSMITH_TRACING=true but LANGSMITH_API_KEY is not configured; disabling tracing."
        )
        return False

    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
    os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
    os.environ["LANGSMITH_ENDPOINT"] = settings.langsmith_endpoint
    logger.info(
        "LangSmith tracing enabled (project=%s, endpoint=%s).",
        settings.langsmith_project,
        settings.langsmith_endpoint,
    )
    return True
