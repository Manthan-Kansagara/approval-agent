# Architecture — Human-Approved Workflow Agent

## 1. Component & Request Flow Diagram

```mermaid
flowchart LR
    U["Requester / Reviewer / Admin Browser"] -->|"HTTPS + JWT + Idempotency-Key"| FE["React SPA (Vite + TanStack Query)"]
    FE -->|"/api/v1/*"| MW["FastAPI Middleware (Body Limit, Security Headers, CORS, Request ID)"]
    MW --> API["API Routers (auth, runs, audit, health)"]
    API --> WF["Workflow Service (Orchestrator)"]
    API --> APP["Approval & Execution Services"]
    WF --> SM["State Machine (ALLOWED_TRANSITIONS)"]
    WF --> LLM["LLMClient (Groq OpenAI-Compatible)"]
    WF --> REG["ToolRegistry (Read-Only & Action Allowlist)"]
    APP --> SM
    APP --> REG
    WF --> DB[("PostgreSQL 16")]
    APP --> DB
```

### Typical End-to-End Request Flow

1. **Submit (`POST /api/v1/runs`):** Requester submits `input_text` with `Idempotency-Key`. API inserts a `runs` row (`received`) and schedules background execution (`classify -> gather -> propose -> awaiting_approval`).
2. **Pre-approval triage (`BackgroundTasks`):**
   - **Classify:** Calls `LLMClient` with delimiter-protected input -> validates `ClassificationOutput` -> saves state `classified`.
   - **Gather:** Calls `LLMClient` to select read-only tools (max 4 calls), executes allowlisted tools (`lookup_customer`, `search_knowledge_base`, `check_order_status`), saves `tool_calls` rows -> saves state `gathering`.
   - **Propose:** Calls `LLMClient` using gathered evidence -> validates action allowlist and spending caps -> saves `proposed_action` -> transitions to `awaiting_approval` and stops.
3. **Human Review (`POST /api/v1/runs/{id}/approve` or `/reject`):**
   - Frontend polls `GET /api/v1/runs/{id}` every 1.5s while active and stops at `awaiting_approval`.
   - Reviewer or Admin approves (optionally editing `action_type`/`arguments`, re-validated by `ToolRegistry`) or rejects. Self-approval is rejected (`403`).
4. **Execution:** Backend acquires `SELECT ... FOR UPDATE` on the `runs` row, creates an immutable `execution_key`, inserts into `executions` (enforced `UNIQUE (run_id)` & `UNIQUE (execution_key)`), runs the mock side-effect handler once, writes `audit_log`, and transitions `approved -> executing -> completed`.

## 2. Workflow State Machine

Every transition passes through `app/services/state_machine.py` (`ALLOWED_TRANSITIONS`). Illegal skips or outgoing transitions from terminal states raise `409 INVALID_STATE_TRANSITION`.

```mermaid
stateDiagram-v2
    [*] --> received: "POST /runs (Idempotency-Key)"
    received --> classified: "Classification valid"
    classified --> gathering: "Plan read-only tools"
    gathering --> proposed: "Proposal validated"
    proposed --> awaiting_approval: "Pause for human"

    awaiting_approval --> approved: "Reviewer/Admin approves"
    awaiting_approval --> rejected: "Reviewer/Admin rejects"
    approved --> executing: "Acquire lock & execution_key"
    executing --> completed: "Mock side-effect succeeded"

    received --> failed: "Unexpected failure"
    classified --> failed: "Unexpected failure"
    gathering --> failed: "Tool retries exhausted"
    proposed --> failed: "Policy / system error"
    awaiting_approval --> failed: "Approval state error"
    approved --> failed: "Execution failure"
    executing --> failed: "Execution error"

    received --> needs_manual_review: "LLM unavailable / invalid output"
    classified --> needs_manual_review: "LLM unavailable / invalid output"
    gathering --> needs_manual_review: "LLM unavailable / invalid output"
    proposed --> needs_manual_review: "LLM unavailable / invalid output"

    failed --> received: "Reviewer retry (pre-approval)"
    failed --> approved: "Reviewer retry (post-approval)"

    completed --> [*]
    rejected --> [*]
    needs_manual_review --> [*]
```

## 3. Data Model (ER Diagram)

```mermaid
erDiagram
    users ||--o{ refresh_tokens : holds
    users ||--o{ runs : submits
    users ||--o{ approvals : decides
    runs ||--o{ tool_calls : records
    runs ||--o| approvals : has_at_most_one
    runs ||--o| executions : executes_at_most_once
    runs ||--o{ audit_log : appends

    users {
        uuid id PK
        string email UK
        string full_name
        string password_hash
        string role
        boolean is_active
    }
    runs {
        uuid id PK
        uuid requester_id FK
        text input_text
        string state
        jsonb classification
        jsonb gathered_context
        jsonb proposed_action
        jsonb final_action
        string idempotency_key
        text failure_reason
        datetime completed_at
    }
    tool_calls {
        uuid id PK
        uuid run_id FK
        string tool_name
        jsonb input
        jsonb output
        string status
        int attempt
    }
    approvals {
        uuid id PK
        uuid run_id FK_UK
        uuid reviewer_id FK
        string decision
        text comment
        jsonb edited_action
    }
    executions {
        uuid id PK
        uuid run_id FK_UK
        string action_type
        jsonb payload
        string execution_key UK
        string status
        jsonb result
    }
    audit_log {
        uuid id PK
        uuid run_id FK
        string actor_type
        uuid actor_id
        string event
        jsonb details
        datetime created_at
    }
```

## 4. Repository Folder Guide

| Path | Responsibility |
|---|---|
| `backend/app/api/` | Thin FastAPI routers (`auth`, `runs`, `audit`, `health`) and `Depends` guards (`deps.py`). |
| `backend/app/core/` | Pydantic settings & fail-fast checks, JWT/Argon2 helpers, JSON logging, rate limits, security headers, global error envelope. |
| `backend/app/db/` | SQLAlchemy engine/session setup (`session.py`) and declarative base (`base.py`). |
| `backend/app/models/` | SQLAlchemy 2.x ORM models (`User`, `RefreshToken`, `Run`, `ToolCall`, `Approval`, `Execution`, `AuditLog`). |
| `backend/app/schemas/` | Request/response and structured LLM output Pydantic schemas. |
| `backend/app/services/` | Business rules: state machine, classification, gathering, proposal, workflow runner, approvals, idempotent execution, audit recording. |
| `backend/app/tools/` | Read-only and side-effect allowlist (`ToolRegistry`), mock customer/order/KB dataset, and execution handlers. |
| `backend/app/llm/` | Provider-agnostic `LLMClient` interface, OpenAI-compatible client with retries/timeout, and versioned prompt files (`prompts/`). |
| `backend/migrations/` | Alembic database schema migrations (`alembic upgrade head`). |
| `backend/tests/` | Pytest suite against isolated PostgreSQL test DB (`approval_agent_test`). |
| `frontend/src/` | React SPA (`api/`, `components/`, `hooks/`, `pages/`, `lib/`, `tests/`). |