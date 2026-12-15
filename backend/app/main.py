"""Nexus AI FastAPI application entrypoint."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agents.checkpointer import create_checkpointer_manager
from app.api.router import api_router
from app.cache.redis_client import create_redis_client
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.db.session import dispose_db_engine, init_db_engine
from app.llm.gateway import LLMGateway
from app.memory.retrieval import MemoryRetriever
from app.observability.langsmith import configure_langsmith
from app.rag.vector_store import ChromaVectorStore
from app.tools.bootstrap import build_default_tool_registry
from app.workers.tasks import dispatch_memory_extraction

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)
    configure_langsmith(cfg)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        init_db_engine(cfg)
        app.state.settings = cfg
        app.state.redis = create_redis_client(cfg)
        app.state.llm_gateway = LLMGateway(cfg)
        app.state.vector_store = ChromaVectorStore(cfg)
        app.state.tool_registry = build_default_tool_registry(cfg, app.state.vector_store)
        app.state.document_task_dispatcher = None
        app.state.memory_retriever = MemoryRetriever()
        app.state.post_turn_hook = dispatch_memory_extraction

        checkpointer_manager = create_checkpointer_manager(cfg)
        app.state.checkpointer_manager = checkpointer_manager
        try:
            app.state.checkpointer = await checkpointer_manager.start()
        except Exception as exc:
            logger.warning(
                "PostgreSQL checkpointer unavailable at startup (%s); running without checkpoint persistence.",
                type(exc).__name__,
            )
            app.state.checkpointer = None

        logger.info("Nexus AI backend started (env=%s)", cfg.app_env)
        try:
            yield
        finally:
            await checkpointer_manager.stop()
            await app.state.llm_gateway.close()
            await app.state.redis.close()
            await dispose_db_engine()
            logger.info("Nexus AI backend shut down cleanly.")

    app = FastAPI(
        title=cfg.app_name,
        version="0.1.0",
        docs_url="/docs" if cfg.app_env != "production" else None,
        redoc_url="/redoc" if cfg.app_env != "production" else None,
        lifespan=lifespan,
    )

    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=cfg.api_v1_prefix)

    @app.get("/", include_in_schema=False)
    async def root() -> dict[str, str]:
        return {"service": cfg.app_name, "status": "running", "api": cfg.api_v1_prefix}

    return app


app = create_app()
