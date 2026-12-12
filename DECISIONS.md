# Architecture & Design Decisions

## 1. Synchronous SQLAlchemy Sessions
- **Decision:** Use synchronous SQLAlchemy 2.x (`Session`) with `psycopg` (v3) and standard `def` FastAPI routes for database-backed endpoints.
- **Why:** FastAPI runs `def` routes in a threadpool automatically, avoiding event-loop blocking while keeping SQLAlchemy transactions, row locking (`SELECT ... FOR UPDATE` in later slices), and Alembic migrations straightforward.
- **Alternatives considered:** Async SQLAlchemy (`AsyncSession` + `asyncpg`).
- **Tradeoff:** Slightly lower theoretical connection concurrency under extreme load, which is acceptable for a workflow-approval app.

## 2. Dedicated PostgreSQL Test Database (`approval_agent_test`) on Port `5436`
- **Decision:** Run local dev and tests against PostgreSQL 16 in Docker on host port `5436` (`approval_agent` and `approval_agent_test`) rather than SQLite.
- **Why:** Project 2 relies on PostgreSQL `JSONB`, `CHECK` constraints, partial/composite `UNIQUE` constraints (`uq_runs_requester_idempotency_key`, `approvals.run_id`, `executions.execution_key`), and row-level locking in later slices. Port `5436` avoids colliding with native Postgres (`5432`) and other local Docker containers (`5434`, `5435`).
- **Alternatives considered:** SQLite for tests.
- **Tradeoff:** Running backend tests requires the Docker Postgres container (or a Postgres service in CI).

## 3. Standard JSON Error Envelope
- **Decision:** Return all API errors as `{"error": {"code": "...", "message": "...", "details": ...}}` via global exception handlers in `app/core/errors.py`.
- **Why:** Clients get one predictable error format, and internal stack traces are never leaked.
- **Alternatives considered:** FastAPI's default `{"detail": ...}` payload.
- **Tradeoff:** Small custom handler layer to maintain.

## 4. Argon2id Password Hashing, Short-Lived JWTs & Rotating `httpOnly` Refresh Cookies
- **Decision:** Hash passwords with Argon2id (`pwdlib[argon2]`), issue short-lived HS256 JWT access tokens (`30` min) held in frontend memory, and pair them with a rotating `httpOnly` `refresh_token` cookie stored as a SHA-256 hash in `refresh_tokens`.
- **Why:** Keeps long-lived refresh credentials out of JavaScript (`localStorage`) to reduce XSS exposure while surviving page reloads via `/api/v1/auth/refresh`.
- **Alternatives considered:** Storing JWTs in `localStorage` or omitting refresh tokens.
- **Tradeoff:** Requires a `refresh_tokens` table and explicit cookie `SameSite`/`Secure` configuration for cross-origin deploys.

## 5. `users.email` Lowercase Constraint & Three Workflow Roles
- **Decision:** Normalize `users.email` to lowercase with `CHECK (email = lower(email))` and enforce `role IN ('requester', 'reviewer', 'admin')` via a `CHECK` constraint, with public registration always assigning `requester`.
- **Why:** Prevents case-variant duplicate accounts and ensures elevated roles (`reviewer`, `admin`) can only be granted by seed/admin actions, never via self-registration.
- **Alternatives considered:** PostgreSQL `citext` extension or application-only validation.
- **Tradeoff:** Standard `VARCHAR` + `CHECK` works across all Postgres providers without extensions.

## 6. Database Constraints & Indexes for Workflow Integrity
- **Decision:** Enforce core workflow safety invariants directly in PostgreSQL (`UNIQUE (requester_id, idempotency_key)` on `runs`, `UNIQUE (run_id)` on `approvals`, `UNIQUE (run_id)` and `UNIQUE (execution_key)` on `executions`) and index `(requester_id, created_at)`, `(state, created_at)`, `tool_calls(run_id, created_at)`, `approvals(reviewer_id)`, and `audit_log(run_id, created_at)` / `(event, created_at)`.
- **Why:** Database unique constraints prevent duplicate runs, double approvals, and double executions even under concurrent requests. Indexes match the exact list, queue, and timeline queries used by the API.
- **Alternatives considered:** Enforcing uniqueness only in Python memory or indexing only primary keys.
- **Tradeoff:** Slightly higher write cost per insert, in exchange for strict race-condition safety and fast filtered reads.

## 7. Append-Only `audit_log` Without `updated_at`
- **Decision:** `audit_log` stores `id`, `run_id`, `actor_type`, `actor_id`, `event`, `details`, and `created_at` with no `updated_at` column and no update/delete service paths.
- **Why:** Audit records are immutable historical facts; omitting `updated_at` reflects that rows are never modified after insertion.
- **Alternatives considered:** Adding `updated_at` on `audit_log` via the shared mixin.
- **Tradeoff:** Slightly different column set from the mutable workflow tables, clearly documenting immutability.