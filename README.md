# Nexus AI

A production-inspired conversational AI platform with agentic capabilities, persistent conversations, document RAG, and long-term user memory.

## Architecture Overview (P0)

Nexus AI uses a **modular monolith** architecture with LiteLLM running as a dedicated LLM gateway service:

- **Backend**: FastAPI (Python 3.12, async SQLAlchemy 2.x, Alembic)
- **LLM Gateway**: LiteLLM Proxy (OpenAI-compatible API, Groq provider, internal aliases `nexus-chat`, `nexus-fast`, `nexus-reasoning`)
- **Agent Orchestration**: LangGraph with PostgreSQL-backed checkpoints
- **Database**: PostgreSQL (source of truth for users, conversations, messages, documents, user memories, and LangGraph checkpoints)
- **Cache & Broker**: Redis + Celery
- **Vector Store & RAG**: ChromaDB + LangChain
- **Web Search**: Tavily
- **Observability**: LangSmith
- **Frontend**: Next.js + TypeScript

## Quick Start (Milestone 1 Foundation)

1. Copy `.env.example` to `.env` and fill in your API keys and secrets.
2. Backend local setup:
   ```bash
   cd backend
   uv venv .venv --python 3.12
   uv pip install --python .venv/bin/python -r requirements-dev.txt
   .venv/bin/alembic upgrade head
   .venv/bin/uvicorn app.main:app --reload --port 8000
   ```
3. Run tests:
   ```bash
   cd backend
   .venv/bin/pytest -v
   ```
