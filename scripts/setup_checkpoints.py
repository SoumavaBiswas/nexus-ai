#!/usr/bin/env python3
"""Initialize LangGraph PostgreSQL checkpoint tables idempotently.

Run alongside `alembic upgrade head`:
    cd backend && .venv/bin/python ../scripts/setup_checkpoints.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents.checkpointer import create_checkpointer_manager  # noqa: E402
from app.core.config import get_settings  # noqa: E402


async def main() -> None:
    settings = get_settings()
    manager = create_checkpointer_manager(settings)
    await manager.start()
    await manager.stop()
    print("LangGraph PostgreSQL checkpoint tables verified successfully.")


if __name__ == "__main__":
    asyncio.run(main())
