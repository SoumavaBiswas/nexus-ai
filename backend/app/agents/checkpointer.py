"""PostgreSQL-backed LangGraph checkpoint persistence using AsyncPostgresSaver."""

from __future__ import annotations

import logging
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.core.config import Settings

logger = logging.getLogger(__name__)


class PostgresCheckpointerManager:
    """Manages the psycopg async pool and AsyncPostgresSaver lifecycle."""

    def __init__(self, conninfo: str) -> None:
        self._conninfo = conninfo
        self._pool: AsyncConnectionPool[Any] | None = None
        self._saver: AsyncPostgresSaver | None = None

    async def start(self) -> AsyncPostgresSaver:
        """Open connection pool and idempotently create LangGraph checkpoint tables."""
        if self._saver is not None:
            return self._saver

        self._pool = AsyncConnectionPool(
            conninfo=self._conninfo,
            max_size=10,
            open=False,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        )
        await self._pool.open()
        self._saver = AsyncPostgresSaver(self._pool)
        await self._saver.setup()
        logger.info("PostgreSQL LangGraph checkpointer initialized.")
        return self._saver

    @property
    def saver(self) -> BaseCheckpointSaver[Any] | None:
        return self._saver

    async def stop(self) -> None:
        """Close the underlying psycopg connection pool."""
        if self._pool is not None:
            await self._pool.close()
            self._pool = None
            self._saver = None
            logger.info("PostgreSQL LangGraph checkpointer closed.")


def build_thread_id(user_id: str, conversation_id: str) -> str:
    """Namespace checkpoint thread IDs by user_id to guarantee strict isolation."""
    return f"user:{user_id}:conv:{conversation_id}"


def create_checkpointer_manager(settings: Settings) -> PostgresCheckpointerManager:
    return PostgresCheckpointerManager(settings.checkpoint_database_url)
