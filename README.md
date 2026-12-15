# Nexus AI — P0 Conversational AI Platform

Nexus AI is a production-inspired, provider-independent conversational AI platform featuring LangGraph agent orchestration, LiteLLM model routing, Server-Sent Events (SSE) streaming, document RAG with citations, and structured persistent user memory.

---

## Architecture Overview

Nexus AI follows a **modular monolith** architecture with **LiteLLM Proxy** deployed as a dedicated gateway service:

```text
┌───────────────────┐        SSE / REST        ┌──────────────────────────────────┐
│  Next.js Frontend │ ───────────────────────▶ │      FastAPI Modular Monolith    │
│   (Port 3000)     │ ◀─────────────────────── │           (Port 8000)            │
└───────────────────┘                          │  - JWT Auth & User Isolation     │
                                               │  - LangGraph Single-Agent Graph  │
                                               │  - Tool Registry & Prompt Guard  │
                                               │  - Memory Manager & Retrieval    │
                                               └───────┬──────┬──────┬──────┬─────┘
                                                       │      │      │      │
                         ┌─────────────────────────────┘      │      │      └───────────────────┐
                         ▼                                    ▼      ▼                          ▼
                ┌─────────────────┐                  ┌──────────┐  ┌──────────┐      ┌─────────────────────┐
                │  LiteLLM Proxy  │                  │PostgreSQL│  │  Redis   │      │      ChromaDB       │
                │  (OpenAI API)   │                  │  Source  │  │  Cache & │      │  User-Isolated RAG  │
                │  nexus-chat /   │                  │ of Truth │  │  Celery  │      │     Embeddings      │
                │  nexus-fast /   │                  │ + LG     │  │  Broker  │      └──────────▲──────────┘
                │ nexus-reasoning │                  │Checkpts  │  └────┬─────┘                 │
                └────────┬────────┘                  └────▲─────┘       │                       │
                         │                                │             ▼                       │
                         ▼                                │      ┌────────────────┐             │
                 ┌──────────────┐                         └──────│ Celery Worker  │─────────────┘
                 │ Groq (via    │                                │ - Doc Ingest   │
                 │ Gateway Only)│                                │ - Memory Extr. │
                 └──────────────┘                                └────────────────┘
```

### Core Components

| Component | Technology | Responsibility |
|---|---|---|
| Frontend | Next.js 15, TypeScript, Tailwind CSS | Responsive ChatGPT-like UI, SSE streaming, Markdown/code highlighting, citations, document & memory controls |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2.x (async) | Auth, REST APIs, SSE streaming, LangGraph orchestration, tool registry |
| LLM Gateway | LiteLLM Proxy (`gateway/config.yaml`) | Provider abstraction (Groq), aliases (`nexus-chat`, `nexus-fast`, `nexus-reasoning`), retries, fallbacks, restricted virtual key |
| Agent Engine | LangGraph + `langgraph-checkpoint-postgres` | Single-agent typed state graph with PostgreSQL checkpoint persistence |
| Database | PostgreSQL 16 + Alembic | Source of truth for users, conversations, messages, documents, user memories, and LangGraph checkpoints |
| Cache / Jobs | Redis 7 + Celery | Rate limiting, caching, async document ingestion & post-conversation memory extraction |
| Vector Store | ChromaDB + LangChain text splitters | Document chunk embeddings with strict per-user metadata filtering |
| Web Search | Tavily | Live web lookup with preserved titles, URLs, and inline citations |
| Observability | LangSmith | Opt-in tracing for LLM calls, LangGraph execution, tools, and latency |

---

## Quick Start (Docker Compose)

### 1. Configure Environment Variables

Copy `.env.example` to `.env` at the repository root and set your secrets and API keys:

```bash
cp .env.example .env
```

Required variables to customize in `.env`:

| Variable | Description |
|---|---|
| `JWT_SECRET_KEY` | Random secret (>= 32 chars) used to sign JWT tokens (`openssl rand -hex 32`) |
| `POSTGRES_PASSWORD` | Strong password for PostgreSQL |
| `LITELLM_MASTER_KEY` | Master key used **only** by LiteLLM Proxy and `litellm-init` |
| `LITELLM_SALT_KEY` | Salt key for LiteLLM Proxy credential encryption |
| `LITELLM_VIRTUAL_KEY` | Restricted application virtual key used by Backend & Celery (scoped to `nexus-*` aliases only) |
| `GROQ_API_KEY` | Groq API key (passed **only** to LiteLLM Proxy) |
| `TAVILY_API_KEY` | Tavily API key for web search tool |
| `LANGSMITH_TRACING` | Set `true` to enable LangSmith tracing (`false` by default) |
| `LANGSMITH_API_KEY` | LangSmith API key (when tracing is enabled) |
| `LANGSMITH_PROJECT` | LangSmith project name (default: `nexus-ai-development`) |

> **Security Note:** Never commit `.env` or `backend/.env`. Provider API keys (`GROQ_API_KEY`) and `LITELLM_MASTER_KEY` are never exposed to the frontend or the FastAPI backend.

### 2. Start the Full Stack

```bash
docker compose up -d --build
```

#### Service Ports & Endpoints

| Service | Host Port | Internal Docker Port / Endpoint | Exposure |
|---|---|---|---|
| **Frontend (Next.js)** | `3000` (`http://localhost:3000`) | `frontend:3000` | Public on localhost |
| **Backend (FastAPI)** | `8000` (`http://localhost:8000`) | `backend:8000` (`/docs` for OpenAPI) | Public on localhost |
| **LiteLLM Proxy** | *(not exposed)* | `litellm:4000` | Internal `nexus-network` only |
| **PostgreSQL 16** | *(not exposed)* | `postgres:5432` | Internal `nexus-network` only |
| **Redis 7** | *(not exposed)* | `redis:6379` | Internal `nexus-network` only |
| **ChromaDB** | *(not exposed)* | `chromadb:8000` | Internal `nexus-network` only |
| **Celery Worker** | *(none — queue consumer)* | Connects to `redis:6379` | Internal `nexus-network` only |
| **LangSmith (Observability)** | **No local port** (Cloud SaaS) | `https://api.smith.langchain.com` (HTTPS / `443`) | External cloud service |
| **Groq / Tavily** | **No local port** (Cloud APIs) | Outbound HTTPS (`443`) | External cloud services |

### 3. Database & Checkpoint Migrations

`scripts/backend-entrypoint.sh` automatically runs Alembic migrations and initializes LangGraph PostgreSQL checkpoint tables on container startup. To run them manually:

```bash
# Run Alembic schema migrations
docker compose exec backend alembic upgrade head

# Verify/create LangGraph PostgreSQL checkpoint tables
docker compose exec backend python /scripts/setup_checkpoints.py
```

---

## Local Development (Without Full Docker)

### Backend

```bash
cd backend
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -r requirements-dev.txt
cp .env.example .env  # configure local Postgres/Redis/LiteLLM URLs

# Run Alembic migrations and LangGraph checkpoint setup
.venv/bin/alembic upgrade head
.venv/bin/python ../scripts/setup_checkpoints.py

# Start FastAPI server
.venv/bin/uvicorn app.main:app --reload --port 8000

# In a separate terminal, start the Celery worker
.venv/bin/celery -A app.workers.celery_app worker --loglevel=info
```

### Frontend

```bash
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

---

## API Overview

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/v1/auth/register` | Register a new user account |
| `POST` | `/api/v1/auth/login` | Authenticate and obtain JWT access token |
| `GET` | `/api/v1/auth/me` | Fetch current authenticated user profile |
| `GET` | `/api/v1/models` | List approved internal model aliases |
| `POST` | `/api/v1/chat/stream` | Stream conversational agent response via SSE |
| `GET` | `/api/v1/conversations` | List authenticated user's conversations |
| `POST` | `/api/v1/conversations` | Create a conversation |
| `GET` | `/api/v1/conversations/{id}` | Get conversation details and ordered messages |
| `PATCH` | `/api/v1/conversations/{id}` | Rename or update conversation model alias |
| `DELETE` | `/api/v1/conversations/{id}` | Delete a conversation |
| `POST` | `/api/v1/documents/upload` | Upload PDF, DOCX, or TXT for async RAG ingestion |
| `GET` | `/api/v1/documents` | List user's uploaded documents & processing status |
| `GET` | `/api/v1/documents/{id}` | Get single document status & metadata |
| `DELETE` | `/api/v1/documents/{id}` | Delete document, stored file, and vector embeddings |
| `GET` | `/api/v1/memories` | List extracted persistent user memories |
| `PATCH` | `/api/v1/memories/{id}` | Edit/correct a user memory |
| `DELETE` | `/api/v1/memories/{id}` | Delete a user memory |
| `GET` | `/api/v1/health` | Service health check (PostgreSQL, Redis, LiteLLM) |

### SSE Event Types (`/api/v1/chat/stream`)

- `message_start` — conversation ID, user message ID, model alias, title
- `tool_start` — tool execution started (`call_id`, `tool_name`, `arguments`)
- `tool_result` — tool execution completed (`call_id`, `tool_name`, `status`, `summary`, `duration_ms`)
- `citation` — source metadata (`index`, `source_type`, `title`, `url` or `filename`/`page_number`, `snippet`)
- `text_delta` — streamed assistant text chunk
- `completion` — persisted assistant message summary
- `error` — structured error code and safe user-facing message

---

## Testing & Code Quality

### Backend Tests (Unit, Integration, Failure Scenarios)

```bash
cd backend
.venv/bin/ruff check app tests
.venv/bin/pytest -v
```

### Frontend Verification

```bash
cd frontend
npm run typecheck
npm run lint
npm run build
```

---

## Observability (LangSmith)

LangSmith is **not** a local container and does **not** listen on a local port. By default, it is a managed cloud service accessed over HTTPS (port `443`):

- **Trace ingestion endpoint**: `https://api.smith.langchain.com` (`LANGSMITH_ENDPOINT`)
- **Web dashboard (view traces)**: https://smith.langchain.com

To enable tracing, set these variables in `.env` and restart `backend` and `celery-worker`:

```env
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=your_langsmith_api_key
LANGSMITH_PROJECT=nexus-ai-development
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
```

When `LANGSMITH_TRACING=false` (the default) or `LANGSMITH_API_KEY` is unset, tracing is safely disabled and does not block local development. If you run a **self-hosted** LangSmith instance, override `LANGSMITH_ENDPOINT` with your self-hosted API URL and port.

---

## Security Highlights

- **Password & Session Security**: Argon2id password hashing (`pwdlib[argon2]`) + signed HS256 JWT tokens (`PyJWT`).
- **Strict User Isolation**: Every repository query, LangGraph checkpoint thread ID (`user:<id>:conv:<id>`), and ChromaDB vector query (`where={"user_id": ...}`) enforces the authenticated user's identity from the verified JWT.
- **LiteLLM Virtual Key Separation**: `GROQ_API_KEY` and `LITELLM_MASTER_KEY` stay strictly inside the gateway boundary; the backend uses only a restricted virtual key (`LITELLM_VIRTUAL_KEY`).
- **Prompt Injection Defense**: Retrieved web results and document chunks are fenced inside `<untrusted_tool_output>` / `<untrusted_document_chunk>` tags with closing-tag escaping and explicit system prompt instructions to treat them as data only.
- **Safe Tool Execution**: Calculator uses a strict bounded Python AST evaluator (never `eval`). Python Code Interpreter is **intentionally disabled in P0** because no isolated execution sandbox is provisioned.
- **Secret Redaction**: Structured log filter automatically redacts Bearer tokens and API key prefixes (`sk-`, `gsk_`, `tvly-`, `lsv2_`).

---

## Known Limitations & Deferred Features (Beyond P0)

- **Python Code Interpreter**: Disabled by default in P0 until a dedicated isolated sandbox (microVM / rootless ephemeral container) is deployed.
- **Local ONNX Embeddings**: Default local RAG embeddings (`all-MiniLM-L6-v2` via ChromaDB ONNX, ~79 MB) are pre-cached inside `backend/Dockerfile` at image build time for instant ingestion; switch `EMBEDDING_PROVIDER=litellm` to use a remote embedding model through LiteLLM.
- **Deferred to P1+**: Multi-agent orchestration, MCP client/server integrations, SQL agents, image generation, email/calendar integrations, human-in-the-loop approval workflows, and multi-region production hardening.
