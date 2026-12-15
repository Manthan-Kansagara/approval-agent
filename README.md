# Human-Approved Workflow Agent

[![CI](https://github.com/Manthan-Kansagara/approval-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Manthan-Kansagara/approval-agent/actions/workflows/ci.yml)

An AI-assisted operations workflow service that triages incoming customer requests, gathers read-only context from allowlisted tools, and pauses for human approval before executing any side-effect action. Every state transition, tool call, reviewer decision, and execution is persisted in PostgreSQL with full audit logging and idempotency guarantees. The agent is deliberately constrained by an explicit state machine and strict server-side limits rather than free-roaming autonomy.

## Live Demo

- **Frontend (Vercel):** https://approval-agent.vercel.app
- **Backend API & Docs (Render):** https://approval-agent.onrender.com/docs (health check: `https://approval-agent.onrender.com/api/v1/health`)
- **Note on free-tier hosting:** Free-tier backend containers spin down after inactivity, so the first request after an idle period can take 30–60 seconds to wake up. Phase 2 upgrades (LangGraph `PostgresSaver`, MCP client bridge, Langfuse tracing) live on the `phase2` branch and are deployed live in the unified [AI Ops Copilot](https://github.com/Manthan-Kansagara/ai-ops-copilot) platform.

## Key Features

- **Constrained Workflow State Machine:** 11 explicit states (`received -> classified -> gathering -> proposed -> awaiting_approval -> approved | rejected -> executing -> completed | failed | needs_manual_review`) enforced in one transition table, persisted before and after every step so incomplete runs resume cleanly after restarts.
- **Bounded Read-Only Gathering:** The model chooses only from allowlisted read-only tools (`lookup_customer`, `search_knowledge_base`, `check_order_status`), capped at `MAX_TOOL_CALLS_PER_RUN=4`. Unknown tools or bad arguments are logged as `denied` and blocked.
- **Human-in-the-Loop Approval Gate:** All side-effect actions (`send_reply_draft`, `create_ticket`, simulated `issue_credit`) pause at `awaiting_approval` until a `reviewer` or `admin` approves, edits and approves (with re-validation), or rejects. Self-approval is blocked, and simulated credits (`issue_credit`) above `$100` require an `admin`.
- **Two-Layer Idempotency & Race-Condition Safety:** Run creation requires `Idempotency-Key` (`UNIQUE (requester_id, idempotency_key)`). Execution uses `SELECT ... FOR UPDATE` row locking plus unique constraints on `approvals.run_id`, `executions.run_id`, and `executions.execution_key` alongside a synchronous frontend `useRef` lock to prevent duplicate side effects on double-clicks or concurrent requests.
- **Resilient Retries & Fallbacks:** Transient tool errors retry with exponential backoff before moving to `failed` (with manual `POST /runs/{id}/retry`); LLM failures route safely to `needs_manual_review` instead of crashing.
- **Prompt Injection Defenses & Append-Only Audit Log:** Untrusted request text and tool outputs are delimiter-wrapped, schema-validated with Pydantic, and constrained by policy caps. Every step appends an immutable row to `audit_log`.

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript (`strict: true`), Vite, React Router, TanStack Query, Tailwind CSS v4 |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.x, Alembic |
| Database | PostgreSQL 16 (Docker locally; Neon in production) |
| Auth & Security | Argon2id (`pwdlib`), HS256 JWT (in-memory), rotating `httpOnly` refresh cookies, RBAC, sliding-window rate limits, security headers |
| LLM Provider | OpenAI-compatible HTTP client (`Groq` default, swappable via `app/llm/`) |
| Testing & Quality | Pytest + HTTPX (`105 passed, 1 skipped` live test), Vitest + React Testing Library (`8 passed`), Ruff, Mypy strict, ESLint, Prettier |
| CI & Deployment | GitHub Actions (`backend` + `frontend`), Docker (`backend/Dockerfile`), Render, Vercel SPA (`frontend/vercel.json`) |

## Architecture Overview

```mermaid
flowchart LR
    UI["React + Vite Frontend"] -->|HTTPS + Bearer JWT + Idempotency-Key| API["FastAPI API (/api/v1)"]
    API --> AUTH["Auth & RBAC (requester / reviewer / admin)"]
    API --> WF["Workflow Orchestrator & State Machine"]
    WF --> LLM["LLMClient (Classify / Gather / Propose)"]
    WF --> TOOLS["Allowlisted Tool Registry (Mock Data)"]
    WF --> DB["PostgreSQL (runs, tool_calls, approvals, executions, audit_log)"]
    UI -.->|Polls during active states| API
```

For the full component diagram, state transition diagram, ER diagram, and folder guide, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Running Locally

### Prerequisites

- Docker Desktop (for PostgreSQL 16)
- Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)
- Node.js 22+ and `npm`

### 1. Start PostgreSQL and configure environment

```powershell
git clone https://github.com/Manthan-Kansagara/approval-agent.git
cd approval-agent
Copy-Item .env.example .env
# Optional: set LLM_API_KEY in .env (Groq) to run real LLM triage locally
docker compose up -d --wait
```

### 2. Run database migrations, seed demo accounts, and start the backend

```powershell
cd backend
uv sync
uv run alembic upgrade head
uv run python -m scripts.seed
uv run uvicorn app.main:app --reload --port 8000
```

Backend API runs at `http://localhost:8000` (interactive Swagger docs at `http://localhost:8000/docs`).

### 3. Start the frontend

In a second terminal:

```powershell
cd frontend
Copy-Item .env.example .env
npm ci
npm run dev
```

Open `http://localhost:5173`.

## Demo Credentials (Fake Seed Data)

| Role | Email | Password | Capabilities |
|---|---|---|---|
| `admin` | `admin@example.com` | `AdminDemoPassword123!` | Submit runs, review queue, approve credits > `$100`, global audit log |
| `reviewer` | `reviewer@example.com` | `ReviewerDemoPassword123!` | Submit runs, review queue, approve/edit/reject runs (<= `$100` credit), retry |
| `requester` | `priya@example.com` | `UserDemoPassword123!` | Submit requests (`CUST-101` / `ORD-5001`), inspect own runs & timelines |
| `requester` | `sam@example.com` | `UserDemoPassword123!` | Second requester account to verify ownership isolation & cross-user approval |

## Environment Variables

| Variable | Description | Default / Example |
|---|---|---|
| `APP_ENV` | Runtime environment (`development`, `test`, `production`) | `development` |
| `DEBUG` | Enable debug mode (must be `false` in production) | `true` |
| `DATABASE_URL` | PostgreSQL SQLAlchemy connection URL | `postgresql+psycopg://postgres:postgres@localhost:5436/approval_agent` |
| `TEST_DATABASE_URL` | Separate test database URL | `postgresql+psycopg://postgres:postgres@localhost:5436/approval_agent_test` |
| `JWT_SECRET` | HS256 signing secret (32+ random chars in production) | `dev-only-insecure-secret-...` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Short-lived JWT TTL | `30` |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `httpOnly` refresh cookie TTL | `7` |
| `LLM_PROVIDER` | Configured LLM backend name | `groq` |
| `LLM_MODEL` | Model identifier used for triage & proposals | `openai/gpt-oss-20b` |
| `LLM_BASE_URL` | OpenAI-compatible base endpoint | `https://api.groq.com/openai/v1` |
| `LLM_API_KEY` | Provider API key (keep secret, set only in `.env`) | `""` |
| `MAX_TOOL_CALLS_PER_RUN` | Cap on read-only tool calls per workflow run | `4` |
| `CREDIT_APPROVAL_ADMIN_THRESHOLD` | Credit amount above which `admin` approval is required | `100.00` |
| `MAX_CREDIT_AMOUNT` | Hard cap on any proposed or edited `issue_credit` amount | `500.00` |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins | `http://localhost:5173,http://127.0.0.1:5173` |
| `VITE_API_BASE_URL` | Frontend API origin in production (`frontend/.env`) | Empty in dev (Vite proxy) |

## Running Tests & Quality Checks

### Backend

```powershell
cd backend
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy app
uv run --no-sync pytest -v
uv run --with pip-audit pip-audit
```

### Frontend

```powershell
cd frontend
npm run lint
npm run format:check
npm run typecheck
npm test
npm run build
npm audit --audit-level=moderate
```

## API Overview (`/api/v1`)

| Method & Path | Role | Purpose |
|---|---|---|
| `GET /api/v1/health` | Public | Database connectivity and service status check |
| `POST /api/v1/auth/register` | Public | Register a `requester` account |
| `POST /api/v1/auth/login` | Public | Issue JWT access token + `httpOnly` refresh cookie |
| `POST /api/v1/auth/refresh` | Cookie | Rotate refresh cookie and issue a fresh access token |
| `POST /api/v1/auth/logout` | Cookie | Revoke active refresh token and clear cookie |
| `GET /api/v1/auth/me` | Authenticated | Current user profile |
| `POST /api/v1/runs` | Authenticated | Create a run idempotently (`Idempotency-Key` required) and start pre-approval triage |
| `GET /api/v1/runs` | Authenticated | List own runs (`requester`) or all runs (`reviewer` / `admin`) |
| `GET /api/v1/runs/{id}` | Owner / Reviewer | Full run timeline, tool calls, human decision, and execution record |
| `POST /api/v1/runs/{id}/approve` | Reviewer / Admin | Approve or edit-and-approve an awaiting run, triggering one-time execution |
| `POST /api/v1/runs/{id}/reject` | Reviewer / Admin | Reject an awaiting run with optional comment |
| `POST /api/v1/runs/{id}/retry` | Reviewer / Admin | Retry a `failed` run from pre-approval gathering or execution |
| `GET /api/v1/runs/{id}/audit` | Owner / Reviewer | Chronological `audit_log` events for one run |
| `GET /api/v1/audit` | Admin | Filterable global append-only audit log |

Full OpenAPI interactive documentation is available at `/docs` when running the backend locally.

## Design Decisions & Tradeoffs

See [DECISIONS.md](DECISIONS.md) for the full log of architectural choices, alternatives considered, and tradeoffs (including synchronous SQLAlchemy with `SELECT ... FOR UPDATE`, prompt hardening, two-layer idempotency, and `BackgroundTasks` + conditional polling vs WebSockets/queues).

## Known Limitations & Next Improvements

- **Mocked side effects only:** All customer records, orders, knowledge base articles, tickets, reply drafts, and credits operate strictly on safe in-memory mock data (`app/tools/mock_data.py`).
- **In-process background execution & rate limiting:** Workflow execution runs in FastAPI `BackgroundTasks` (with DB-backed startup recovery) and rate limiting runs in memory; multi-instance horizontal scaling would require a distributed store/queue.
- **Planned Phase 2 enhancements:**
  - Redis-backed rate limiting and distributed execution locking
  - Langfuse observability & token/cost tracing
  - Optional LangGraph refactor branch for graph-level checkpoint comparison
  - Small MCP server exposing selected read-only lookup tools