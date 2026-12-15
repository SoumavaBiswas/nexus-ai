#!/usr/bin/env sh
set -eu

echo "[nexus-backend] Running Alembic database migrations..."
alembic upgrade head

echo "[nexus-backend] Verifying LangGraph PostgreSQL checkpoint tables..."
python -c "
import asyncio
from app.agents.checkpointer import create_checkpointer_manager
from app.core.config import get_settings

async def setup():
    mgr = create_checkpointer_manager(get_settings())
    await mgr.start()
    await mgr.stop()

asyncio.run(setup())
"

echo "[nexus-backend] Starting Uvicorn ASGI server..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
