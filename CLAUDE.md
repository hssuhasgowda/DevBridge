# CLAUDE.md — DevBridge Project Instructions

## 1. Project Overview

DevBridge is an Engineering Knowledge & Task Reuse Assistant.

Its purpose is to help engineering teams:
- Capture structured engineering implementation knowledge.
- Search and retrieve existing engineering solutions.
- Find similar historical tasks.
- Identify reusable components and implementation approaches.
- Provide evidence-based answers with source citations.

DevBridge is being developed as a focused MVP, not as a generic chatbot.

## 2. Current Development Status

The project has the backend foundation (Milestones 2 to 4) and a React frontend MVP in `frontend/`.

Implemented:
- FastAPI backend.
- PostgreSQL database integration.
- SQLAlchemy ORM.
- Knowledge CRUD APIs.
- Repository and service layers.
- Unit of Work transaction ownership (repositories never commit or roll back).
- API routers and shared dependencies.
- Soft-delete support with a temporary system actor (`system:devbridge`).
- Pydantic validation.
- Alembic migrations (initial schema, default-project seed, document ingestion tables).
- Milestone 3A document ingestion: document, version and chunk models; migration `c4a9e2b7d315` (migration-chain test passed against `devbridge_migration_test_db` on 2026-12-09: base -> head -> base -> head; later also passed in CI); PDF validation (signature within the first 1,024 bytes), pypdf extraction behind a replaceable interface, normalisation, hashing, token-budgeted chunking; local `BAAI/bge-small-en-v1.5` embeddings (Sentence Transformers, 384 dimensions); identity-based incremental comparison; one shared Qdrant collection (cosine, deterministic point ids); claim/synchronise/complete consistency protocol with lease, retry and `reconcile`; `POST /documents` and `POST /documents/{id}/reconcile`. Details in README ("Document ingestion"). Milestone 3B hybrid retrieval: `POST /search` (query classification and decomposition, exact identifier lookup, dense BGE, BM25 sparse vector, RRF, PostgreSQL eligibility, cross-encoder reranking, degradation reporting, per-stage timings); a collection created before 3B lacks the sparse vector and needs a new `QDRANT_COLLECTION` plus `rebuild_vectors` (README, "Hybrid retrieval"); `backend/evaluation/` holds a synthetic evaluation. HNSW is configured but not exercised (local Qdrant is exact search). Milestone 4 grounded answers: `POST /ask` (Anthropic SDK, default `claude-haiku-4-5-20251001`, key only from `ANTHROPIC_API_KEY` in the process environment), evidence and history token budgeting, versioned prompt, citation validation and insufficient-evidence fallback, project-scoped PostgreSQL conversations with rolling summary (migration `e7b1c5d93a42`, migration-tested and applied to `devbridge_db` on 2026-12-17), `backend/evaluation/generation/`. No streaming, no per-user authentication (isolation is by project and conversation id), no real-model run has been made. See README ("Grounded answers"). The real model has been exercised once outside the test suite; ordinary tests use fakes and in-memory Qdrant.
- React frontend in `frontend/` (commit `58bddad7418ab35bd76bcbe3444e2e7d662adc72`): six pages (Overview, AI Assistant, Search, Documents, Knowledge Base, Conversations) integrated with the real API through one Axios client; Vite, React 19, TypeScript 6, Tailwind 4, React Router 7, Lucide, Recharts. Development uses a Vite `/api` proxy because the backend has no CORS. Documents and conversations are session-only in the UI because the backend has no list endpoints. No streaming and no authentication. No frontend automated tests. Build, typecheck and lint passed locally; interactive flows, real PDF upload through the UI and a successful `/ask` answer were not tested. See README ("Frontend").
- Optional Ollama LLM provider (`LLM_PROVIDER=ollama`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OLLAMA_NUM_CTX`; `backend/app/services/llm/ollama_provider.py`): chat API over `httpx`, no key, Anthropic path unchanged and still the default. `ASK_MAX_EVIDENCE_CHUNKS` defaults to 8 for Anthropic and 1 for Ollama (explicit value wins). Token counts are estimates (no counting endpoint; preflight disabled); the provider sends `truncate: false` so Ollama refuses an over-long prompt instead of silently cutting it (verified on Ollama 0.40.26 only). Citation validation checks ids only, not whether a source supports a sentence: a 3B model attached irrelevant sources in manual runs. Mocked-HTTP tests only in the suite; manual runs against local `qwen2.5:3b` (one machine, one question, uncontrolled timings) are not evidence of general answer quality. See README ("Ollama").
- Ruff linting (`pyproject.toml`) and a GitHub Actions workflow with isolated jobs (backend only; no frontend job).
- Automated tests: ordinary database-backed, opt-in integration and opt-in migration-chain.

Test status (backend verified locally and in GitHub Actions; frontend verified locally only):
- Collection: 930 tests, 927 ordinary, 2 integration (`-m integration`), 1 migration
  (`-m migration`), no overlap, no collection errors.
- Ordinary suite: `python -m pytest` against `devbridge_test_db` gave **927 passed, 0 failed,
  0 skipped, 3 deselected**, exit code 0, after the final safety changes (verified).
- Integration tests: 2 passed, 0 failed, 0 skipped against `devbridge_integration_test_db`
  on 2026-12-17, after the loopback, process-only and PostgreSQL-variable safety changes
  (database at `8d937c4a16b1`, intentionally not migrated further; the tests use only
  `projects` and `implementation_records`). Both live-identity checks passed and the test
  record was soft-deleted by cleanup.
- Migration test: 1 passed, 0 failed, 0 skipped against `devbridge_migration_test_db` on
  2026-12-17 (`base -> head -> base -> head`, finishing at `e7b1c5d93a42`, including the
  conversation tables), after the safety changes. Also passed in CI (see below).
- Targeted database-free tests (`test_database_safety.py`, `test_migration_safety.py`,
  `test_environment_loading.py`): 324 passed. `ruff check .`, an AST syntax check of 47 files
  and `pip check` were clean. The existing Starlette/httpx `StarletteDeprecationWarning`
  appears in runs and is not a failure.
- CI (GitHub Actions, backend only): all four jobs (lint, ordinary database tests,
  integration tests, destructive migration-chain test) passed in run 50038198835 for commit
  `e65373a` and in run 51742945582 for commit `58bddad`. The
  `DEVBRIDGE_CI_DB_PASSWORD` secret exists; its rotation is unconfirmed. The workflow has NO
  frontend job: never imply that the frontend build, typecheck or lint ran in CI.
- Frontend (local only): `npm run build`, `npm run typecheck` and `npm run lint` passed with
  Node 26.15.0. Not tested: interactive flows, real PDF upload through the UI, a successful
  `/ask` answer, any real LLM output. There are no frontend automated tests.
- CI prerequisite: the workflow needs a GitHub repository secret named
  `DEVBRIDGE_CI_DB_PASSWORD` (Settings -> Secrets and variables -> Actions), containing only
  letters and digits because it is embedded in PostgreSQL connection URLs. It is exposed only
  to the Alembic and pytest steps. Never commit or document its value. There is no fallback
  password; without the secret the database jobs cannot start.

Test commands: `python -m pytest` runs ordinary tests only (`integration` and
`migration` are excluded by default). `python -m pytest -m integration` needs
`DEVBRIDGE_INTEGRATION_TEST_DATABASE_URL` and `DEVBRIDGE_INTEGRATION_TEST_DB_HOST` and
`DEVBRIDGE_REQUIRE_INTEGRATION_TESTS=1` makes missing configuration fail. It may only
target `devbridge_integration_test_db` on a loopback host (`localhost`, `127.0.0.1` or
`::1`); a connect-time check runs `SELECT current_database()` on every newly created
physical connection (including pool reconnects) and rejects any other database before it
is used. The
integration database must already exist at Alembic head `8d937c4a16b1` with the
`uq_projects_name` constraint and one active `DevBridge Default Project`; the tests never
create it. `python -m pytest -m migration` needs the three execution flags
(`DEVBRIDGE_RUN_MIGRATION_TESTS`, `DEVBRIDGE_REQUIRE_MIGRATION_TESTS`,
`DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS`) plus the separate target variables
`DEVBRIDGE_MIGRATION_TEST_DATABASE_URL` and `DEVBRIDGE_MIGRATION_TEST_DB_HOST`, and may
only target `devbridge_migration_test_db`. The three migration flags and the three
integration variables are honoured only from the real process environment:
`load_env_file` in `backend/app/core/config.py` ignores them (with a name-only warning)
if they appear in `.env`, so `.env` can never arm migration tests or configure
integration tests.

Isolation precautions: each category has its own dedicated database and validator, none
can target `devbridge_db`, and the authorisation variables come only from the process
environment. Run one category at a time and pin `DB_HOST`, `DB_PORT` and `DB_NAME` in the
same shell. The Alembic CLI has no database-name guard (`migrations/env.py` uses `DB_*`,
defaulting to `.env` / `devbridge_db`), so any manual `alembic` run must pin `DB_NAME` to
the intended database and verify the live target first. The migration test is destructive
(it drops and recreates the schema and seed) and is limited to `devbridge_migration_test_db`.

Planned:
- RAG-based engineering knowledge Q&A.
- Similar historical task discovery.
- Frontend CI job and frontend automated tests.

Do not describe planned functionality as already implemented.

## 3. Technology Stack

- Python 3.14
- FastAPI
- PostgreSQL 18
- SQLAlchemy
- Psycopg
- Alembic
- Pydantic
- Uvicorn
- Pytest
- HTTPX
- Ruff (linting)
- GitHub Actions (CI)
- Sentence Transformers, Qdrant, pypdf (ingestion)
- Frontend (`frontend/`): React 19, TypeScript 6, Vite 8, Tailwind CSS 4, Axios, React Router 7, Lucide React, Recharts, ESLint 10 with typescript-eslint

Qdrant (qdrant-client), Sentence Transformers (BAAI/bge-small-en-v1.5), pypdf and python-multipart are implemented for ingestion. The Anthropic SDK is used for `/ask`; the React and TypeScript frontend is implemented in `frontend/`.

## 4. Architecture Principles

DevBridge follows a modular monolith architecture.

Maintain separation of responsibilities:

- API: HTTP endpoints and request handling.
- Schemas: Request and response validation.
- Services: Business logic and orchestration.
- Repositories: Database access.
- Models: SQLAlchemy ORM entities.
- Core: Configuration and shared infrastructure.

Follow the existing project structure and conventions before introducing new abstractions.

Do not introduce microservices or unnecessary infrastructure.

### Repository layout

- `backend/app/`: FastAPI application (api, schemas, services, repositories, models, core).
- `backend/tests/`, `backend/evaluation/`: tests and evaluation harnesses.
- `migrations/`: Alembic.
- `frontend/`: React single-page application (own `package.json`, own `.gitignore`).
- `.github/workflows/ci.yml`: backend jobs only.

### Frontend architecture

- `frontend/src/api/`: one central Axios instance (`client.ts`, `ApiError` parsing the three backend error shapes) and one module per backend area. Components never call Axios directly.
- `frontend/src/types/api.ts` mirrors the Pydantic schemas; update it when a schema changes.
- `frontend/src/pages/`: route components (code-split). `components/`: presentational pieces grouped by feature. `context/`: toasts and session state (uploads, conversations, chat). `hooks/`, `utils/`: shared helpers.
- The backend has no CORS. Development calls `/api/*`, and the Vite proxy (`VITE_PROXY_TARGET`, default `http://localhost:8000`) forwards it. Production builds need `VITE_API_BASE_URL` plus backend CORS or a same-origin proxy; neither exists yet.
- Documents and conversations are listed from `sessionStorage` because the backend has no list endpoints. Do not present these lists as server state.
- Never put secrets or API keys in frontend code or `VITE_*` variables. The LLM key stays in the backend process environment.
- Commands (from `frontend/`): `npm install`, `npm run dev`, `npm run build`, `npm run typecheck`, `npm run lint`.

## 5. Database Guidelines

- PostgreSQL is the primary database.
- SQLAlchemy is used for ORM operations.
- Alembic manages database schema migrations.
- Preserve existing foreign keys, constraints and relationships.
- Follow the existing soft-delete approach.
- Do not physically delete records unless explicitly required.
- Never modify or drop databases as part of routine development.

Important databases:
- `devbridge_db`: Development database.
- `devbridge_test_db`: Automated test database.
- `devbridge_migration_test_db`: Isolated migration testing database.

Never run destructive migration or database commands against an existing database without explicit approval.

Do not change `.env` or expose database credentials.

## 6. Coding Standards

- Prefer clear, readable and maintainable Python.
- Use type hints where appropriate.
- Follow existing naming conventions.
- Keep business logic out of API route handlers.
- Keep database access inside repository classes.
- Use Pydantic schemas for API validation.
- Handle exceptions consistently.
- Avoid unnecessary dependencies.
- Add comments only when they clarify non-obvious logic.

Do not refactor unrelated code while implementing a feature.

## 7. Testing Requirements

- Use pytest.
- Add tests for new business logic and API behaviour.
- Include success cases, validation failures and error cases.
- Preserve existing test coverage.
- Run relevant tests after making changes.
- Run the full test suite before declaring a task complete.

Never silently remove or weaken existing tests to make a change pass.

## 8. Security and Data Protection

- Never expose secrets, credentials or tokens.
- Never commit `.env`.
- Never include employer or client confidential information.
- Validate and sanitise external input.
- Consider database access boundaries when implementing retrieval.
- Never index secrets or configuration values as engineering knowledge.

## 9. Scope Control

The current MVP focuses on:

1. Structured engineering knowledge capture.
2. Document ingestion and processing.
3. RAG-based knowledge retrieval.
4. Similar historical task discovery.
5. Evidence-based recommendations.

Avoid implementing the following unless explicitly requested:

- Jira or Azure DevOps integrations.
- GitHub or GitLab integrations.
- Kafka or RabbitMQ.
- Redis.
- Kubernetes.
- Microservices.
- Autonomous code modifications.
- Complex multi-agent workflows.

Do not expand the scope without discussing the architectural impact first.

## 10. Working Instructions for Claude Code

Before modifying code:

1. Inspect the relevant existing implementation.
2. Understand how the affected modules interact.
3. Identify dependencies and potential side effects.
4. Explain the proposed changes.
5. Wait for approval when the task requires significant changes.

When implementing an approved task:

1. Make focused changes.
2. Preserve existing architecture and conventions.
3. Add or update tests.
4. Explain which files changed and why.
5. Report commands executed and their results.
6. Clearly identify anything not tested.

Do not claim tests passed unless they were actually executed successfully.

## 11. First Session Requirement

For the initial session, perform a READ-ONLY architecture and codebase review.

Do not modify, create, delete or reformat any project files.

Analyse:
- Existing project structure.
- Backend architecture.
- API, service and repository layers.
- Database models and relationships.
- Alembic migration setup.
- Existing automated tests.
- Security considerations.
- Architectural risks and technical debt.

Provide:
- A summary of the current architecture.
- Strengths of the implementation.
- Identified issues and risks.
- Missing pieces for the planned MVP.
- Recommended next development milestone.

Do not implement any recommendations during this initial review.