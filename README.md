# DevBridge

**Engineering Knowledge & Task Reuse Assistant**

DevBridge is a focused engineering knowledge management and retrieval application designed to help development teams capture implementation knowledge, discover similar historical tasks, and reuse proven engineering solutions.

The goal is to reduce repeated investigation and make existing engineering knowledge easier to discover and apply.

## Current Development Status

**Phase:** Backend Foundation (Milestones 2 to 4 implemented) plus the React frontend MVP

Implemented:
- FastAPI backend
- PostgreSQL database integration
- SQLAlchemy ORM
- Knowledge CRUD operations
- Soft-delete support
- Repository and service layers
- Unit of Work transaction ownership
- Alembic migrations, including default-project seeding
- API routers and shared dependencies
- Pydantic request and response validation
- Automated API, service, repository, Unit of Work, safety, integration and migration-chain tests
- Document ingestion (Milestone 3A): PDF upload and validation, extraction, chunking, local BGE-small embeddings, incremental comparison, Qdrant storage and PostgreSQL/Qdrant reconciliation (see "Document ingestion")
- Hybrid retrieval (`POST /search`) and grounded answers (`POST /ask`); see "Hybrid retrieval" and "Grounded answers"
- React frontend (`frontend/`, commit `58bddad7418ab35bd76bcbe3444e2e7d662adc72`): six pages integrated with the backend API; see "Frontend"
- Ruff linting and a GitHub Actions workflow (`.github/workflows/ci.yml`) covering the backend only

**Test status (backend verified locally and in GitHub Actions; frontend verified locally only):**

The existing `StarletteDeprecationWarning` from `fastapi/testclient.py` (Starlette
prefers `httpx2` over `httpx`) appears in each run and is not a test failure.
Collection (`pytest --collect-only`) reports 930 tests: 927 ordinary, 2
integration (`-m integration`) and 1 migration (`-m migration`), with no overlap
and no collection errors.

| Category | Command | Database | Latest executed result | Status after the final safety changes |
|---|---|---|---|---|
| Ordinary | `python -m pytest` | `devbridge_test_db` | **927 passed, 0 failed, 0 skipped**, 3 deselected (Milestones 3A, 3B and 4 included) | Verified |
| Integration | `python -m pytest -m integration -v` | `devbridge_integration_test_db` | 2 passed, 0 failed, 0 skipped (2026-12-17, database at `8d937c4a16b1`) | Verified after the loopback, process-only and PostgreSQL-variable safety changes |
| Migration chain | `python -m pytest -m migration -v` | `devbridge_migration_test_db` | 1 passed, 0 failed, 0 skipped (2026-12-17, head `e7b1c5d93a42`) | Verified, including the conversation tables |

The three categories run as separate pytest invocations, never as one combined
run. The integration and migration runs need their process environment variables
(see below).

- **Latest migration run (2026-12-17):** reset to base from `c4a9e2b7d315`, then
  `base → head → base → head`; the migration database finished at revision
  `e7b1c5d93a42` with the conversation tables present and empty.
- **Latest integration run (2026-12-17):** both tests passed against the
  provisioned integration database (revision `8d937c4a16b1`, which holds only
  `projects` and `implementation_records`, the tables these tests use). The commit
  test's record was soft-deleted by its cleanup, and the rollback test left
  nothing behind.
- **Targeted database-free tests:** `test_database_safety.py`,
  `test_migration_safety.py` and `test_environment_loading.py` passed (324 tests).
- **Lint and static checks:** `ruff check .` was clean, the AST syntax check of
  47 files passed, and `pip check` reports no broken requirements.
- **Backend CI:** the GitHub Actions workflow (`.github/workflows/ci.yml`) has run
  successfully with all four jobs passing (lint, ordinary database tests,
  real-commit integration tests, destructive migration-chain test): run
  50038198835 for commit `e65373a` and run 51742945582 for commit `58bddad`.
  The `DEVBRIDGE_CI_DB_PASSWORD` secret exists (confirmed by the repository
  owner); its rotation has not been confirmed.
- **Frontend checks:** `npm run build`, `npm run typecheck` and `npm run lint`
  passed locally (Node 26.15.0). The workflow has **no frontend job**, so none of
  these checks ran in CI, and the frontend has no automated tests.
- **Not verified in a browser session:** interactive flows (dialogs, form
  submission, drag and drop), a real PDF upload through the UI, and a successful
  `/ask` answer with citations. No real LLM answer has been produced through the
  frontend.

## Technology Stack

| Area | Technology |
|---|---|
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Database driver | Psycopg |
| Validation | Pydantic |
| Migrations | Alembic |
| Configuration | python-dotenv |
| API server | Uvicorn |
| Testing | Pytest |
| API testing | HTTPX |
| Embeddings | Sentence Transformers (BAAI/bge-small-en-v1.5, local) |
| Vector database | Qdrant (qdrant-client) |
| PDF extraction | pypdf |
| Linting | Ruff |
| CI | GitHub Actions (backend jobs only) |
| Frontend | React 19, TypeScript 6, Vite 8 |
| Frontend styling and UI | Tailwind CSS 4, Lucide React, Recharts |
| Frontend data and routing | Axios, React Router 7 |

## Project Structure

```text
DevBridge/
│
├── .github/
│   ├── copilot-instructions.md
│   ├── scripts/
│   │   └── assert_no_skips.py
│   └── workflows/
│       └── ci.yml
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── dependencies.py
│   │   │   └── routes/
│   │   │       ├── health.py
│   │   │       └── knowledge.py
│   │   ├── core/
│   │   │   ├── actors.py
│   │   │   ├── config.py
│   │   │   ├── database.py
│   │   │   ├── database_base.py
│   │   │   ├── database_config.py
│   │   │   └── unit_of_work.py
│   │   ├── models/
│   │   ├── repositories/
│   │   ├── schemas/
│   │   ├── services/
│   │   └── main.py
│   │
│   ├── tests/
│   │   ├── conftest.py
│   │   ├── database_safety.py
│   │   ├── integration_support.py
│   │   ├── test_ci_report_checker.py
│   │   ├── test_database_bootstrap.py
│   │   ├── test_database_safety.py
│   │   ├── test_dependencies.py
│   │   ├── test_environment_loading.py
│   │   ├── test_integration_support.py
│   │   ├── test_knowledge_api.py
│   │   ├── test_knowledge_integration.py
│   │   ├── test_knowledge_repository.py
│   │   ├── test_knowledge_service.py
│   │   ├── test_migration_chain.py
│   │   ├── test_migration_safety.py
│   │   └── test_unit_of_work.py
│   │
│   ├── verify_orm.py
│   └── verify_schema.py
│
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── api/          # Axios client and one module per backend area
│   │   ├── components/   # layout, common, assistant, documents, knowledge, search, dashboard
│   │   ├── context/      # toast and session providers
│   │   ├── hooks/
│   │   ├── pages/        # Overview, Assistant, Search, Documents, Knowledge, Conversations
│   │   ├── types/        # TypeScript mirrors of the backend schemas
│   │   └── utils/
│   ├── .env.example      # VITE_API_BASE_URL and VITE_PROXY_TARGET (commented)
│   ├── package.json
│   └── vite.config.ts
│
├── migrations/
│   ├── env.py
│   └── versions/
│
├── .env.example
├── .gitignore
├── alembic.ini
├── pyproject.toml
├── requirements.txt
├── requirements-dev.txt
├── CLAUDE.md
└── README.md
```

## Prerequisites

- Python 3.14.6 (current development environment)
- PostgreSQL 18
- Node.js 20.19 or later, or 22.12 or later (Vite 8 requirement; the frontend was built with 26.15.0). Needed for `frontend/` only.
- Git
- Visual Studio Code (recommended)

## Local Setup

### 1. Clone the repository

```powershell
git clone https://github.com/hssuhasgowda/DevBridge.git
cd DevBridge
```

### 2. Create a virtual environment

```powershell
python -m venv .venv
```

### 3. Activate the virtual environment

```powershell
.\.venv\Scripts\Activate.ps1
```

### 4. Install dependencies

```powershell
python -m pip install -r requirements-dev.txt
```

### 5. Configure environment variables

Copy `.env.example` to `.env`.

Update the database connection settings in `.env` using your local PostgreSQL credentials.

Never commit `.env` or expose database credentials.


### 6. Create and configure the PostgreSQL database

Create a local PostgreSQL database named:

```sql
CREATE DATABASE devbridge_db;
```

Ensure the database connection settings in `.env` match your local PostgreSQL configuration.

### 7. Apply database migrations

DevBridge uses Alembic to manage database schema changes.

Run the following command from the project root:

```powershell
python -m alembic upgrade head
```

This applies all pending migrations and creates the required database tables.

To check the current migration version:

```powershell
python -m alembic current
```

The migration chain creates the configured default project with a
database-generated identity. The seed is idempotent and does not rely on a
particular project ID. The application resolves the default project using
`DEFAULT_PROJECT_NAME`. That project must exist and must not be soft-deleted;
the application does not silently select another project or recreate a missing
one.

#### Existing manually created databases

The initial migration creates the schema and is intended for a fresh database.
For a database whose schema was created manually, do not run `upgrade head`
until its schema has been compared with revision `62bf70955f2d`. Back up the
database, verify the connection target and equivalence of tables, columns,
identities, constraints and foreign keys, then have an operator explicitly
baseline it with `python -m alembic stamp 62bf70955f2d`. Only after that
verification should the new seed migration be applied with
`python -m alembic upgrade head`. Never stamp or upgrade an existing database
automatically.

Existing projects and knowledge foreign keys remain unchanged.

If the configured default project is soft-deleted, knowledge creation will
fail. Since project names are unique even for soft-deleted rows, the same name
cannot be inserted again while that row exists. An authorized administrator
must restore the existing project or rename the soft-deleted row before
re-seeding the configured project. The application never restores, renames, or
recreates projects automatically.

## Running the Backend

From the project root:

```powershell
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8001
```

Backend API:

```text
http://127.0.0.1:8001
```

Interactive API documentation:

```text
http://127.0.0.1:8001/docs
```

Health endpoint:

```text
http://127.0.0.1:8001/health
```

## Running Tests

Install development dependencies (includes pinned Ruff, pytest and HTTPX):

```powershell
python -m pip install -r requirements-dev.txt
```

Lint (configuration lives in `pyproject.toml`; `ruff format` is not enforced yet):

```powershell
python -m ruff check .
```

### Test categories

Pytest uses `--strict-markers` and, by default, excludes the `integration` and
`migration` markers, so a plain `python -m pytest` never runs them.

| Category | Command | Database | Required environment (process only) |
|---|---|---|---|
| Database-free safety tests | `python -m pytest backend/tests/test_database_safety.py backend/tests/test_migration_safety.py` | none | none |
| Ordinary database-backed tests (default run) | `python -m pytest` | `devbridge_test_db` (schema created and dropped by fixtures) | none; the integration and migration variables must not be set |
| Real-commit integration tests | `python -m pytest -m integration -v` | `devbridge_integration_test_db` | `DEVBRIDGE_INTEGRATION_TEST_DATABASE_URL`, `DEVBRIDGE_INTEGRATION_TEST_DB_HOST=localhost`, optionally `DEVBRIDGE_REQUIRE_INTEGRATION_TESTS=1` |
| Destructive migration-chain test | `python -m pytest -m migration -v` | `devbridge_migration_test_db` | `DEVBRIDGE_MIGRATION_TEST_DATABASE_URL`, `DEVBRIDGE_MIGRATION_TEST_DB_HOST=localhost`, and the three flags `DEVBRIDGE_RUN_MIGRATION_TESTS=1`, `DEVBRIDGE_REQUIRE_MIGRATION_TESTS=1`, `DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS=1` |

**Isolation precautions:** each category has its own dedicated database and its
own validator (exact database name, `postgresql+psycopg`, no URL query
parameters, permitted host). None of them can target `devbridge_db`. The
authorisation variables are honoured only from the process environment, never
from `.env`. Run one category at a time, and pin `DB_HOST`, `DB_PORT` and
`DB_NAME` in the same shell so the application configuration can never point at
the development database. Results and commands above were verified locally;
the backend jobs also passed in GitHub Actions (see "Continuous integration").

Check installed dependency compatibility:

```powershell
python -m pip check
```

Automated tests use a dedicated PostgreSQL test database:

```text
devbridge_test_db
```

The test fixtures require the database host to match `DEVBRIDGE_TEST_DB_HOST`
(default `localhost`) **and** to be a loopback host (`localhost`, `127.0.0.1` or
`::1`). Both the database name and the host are validated before schema creation
and cleanup, and the live `SELECT current_database()` of the very connection that
runs `create_all` or `drop_all` must be `devbridge_test_db`. Setting
`DEVBRIDGE_TEST_DB_HOST` and the other test-target variables in `.env` has no
effect: they are read from the process environment only. The same loopback rule
applies to the migration test target. Before any test engine or schema operation,
a guard refuses to proceed if any of `PGHOSTADDR`, `PGSERVICE`, `PGSERVICEFILE`,
`PGSYSCONFDIR`, `PGOPTIONS` or `PGHOST` is present in the process environment
(even empty), because they can redirect a connection despite a validated URL.

Do not configure the test suite to use the development or production database.

### Real-commit integration tests

The separately marked integration tests use an existing, dedicated
`devbridge_integration_test_db`. The test suite never creates databases,
creates or drops schemas, or runs migrations for this target, so provision it
independently first. **Required state:**

- Database `devbridge_integration_test_db` on a loopback host.
- Schema created by Alembic at head revision `8d937c4a16b1` (tables `projects`
  and `implementation_records`, including the `uq_projects_name` unique
  constraint on `projects(name)`).
- Exactly one active project named `DevBridge Default Project` (seeded by the
  `8d937c4a16b1` migration). The tests fail, never create or restore it, if it
  is missing.

To provision it (manual, operator-run; no test or CI step does this locally):
create the empty database (`CREATE DATABASE devbridge_integration_test_db;`),
then apply the migrations to that database only. **The Alembic CLI has no
database-name guard**: `migrations/env.py` takes its target from `DB_HOST`,
`DB_PORT` and `DB_NAME`, which default to your `.env` / `devbridge_db`. Always
pin them in the same shell invocation, and check the live target first:

```powershell
$env:DB_HOST = "localhost"; $env:DB_PORT = "5432"
$env:DB_NAME = "devbridge_integration_test_db"
python -m alembic upgrade head
```

Afterwards verify read-only that `alembic_version` is `8d937c4a16b1`, the
unique constraint and default project exist, and `implementation_records` is
empty.

**Authorization comes from the process environment only.**
`DEVBRIDGE_INTEGRATION_TEST_DATABASE_URL`, `DEVBRIDGE_INTEGRATION_TEST_DB_HOST`
and `DEVBRIDGE_REQUIRE_INTEGRATION_TESTS` are skipped by the `.env` loader just
like the migration flags, so values in `.env` are ignored (with a name-only
warning) and cannot configure or require these tests. Set them in the shell or
CI job.

**Target validation** (before any connection): the URL must name exactly
`devbridge_integration_test_db`, use `postgresql+psycopg`, contain no query
parameters, and its host must equal `DEVBRIDGE_INTEGRATION_TEST_DB_HOST` **and**
be a loopback host (`localhost`, `127.0.0.1` or `::1`). Two matching
user-supplied values alone are not accepted, so a remote integration host is
deliberately unsupported. GitHub Actions reaches its service container on
`localhost`, so CI is unaffected. The engine registers a SQLAlchemy `connect`
listener at creation, before any connection exists. It runs
`SELECT current_database()` on **every newly created physical connection**
(including reconnects after a pool invalidation) and requires
`devbridge_integration_test_db`; on a mismatch it closes the connection and
raises before a session can use it. Pooled connections are reused without
re-checking, since a PostgreSQL connection cannot change database, so there is
no per-query or per-session overhead. Error messages never include connection
details. The fixture also runs one initial identity check and disposes the
engine on any failure. The check verifies the database name, not the server's
identity. The URL host is never rewritten. Keep credentials in environment
configuration and do not print or commit the URL.

Run only the real-commit tests with:

```powershell
python -m pytest -m integration backend/tests/test_knowledge_integration.py -v
```

They perform genuine commits and verify results using independent sessions.
The rollback test first verifies that `uq_projects_name` exists (failing before
any write if it does not), requires the resulting `IntegrityError` to be that
unique violation (SQLSTATE `23505`), and checks that the default-project count
is unchanged and the knowledge record is absent. Cleanup soft-deletes only the
record created by the test and verifies the soft delete. Its outcome is one of:
soft-deleted (nothing reported), record not found (reported as unexpected, not
as a leak), record still active, or cleanup raised (both reported with the
record id as possibly leaked). A reported problem fails an otherwise passing
test, or is added as a note to the original failure without replacing it.
Repeated runs leave soft-deleted integration-test records in the database. Under
the default pytest configuration the integration tests are deselected. When they
are explicitly selected (`-m integration`) but the required configuration is
absent, they are skipped without connecting, unless
`DEVBRIDGE_REQUIRE_INTEGRATION_TESTS=1` is set in the process environment, in
which case they fail instead. CI sets this variable so that missing
configuration cannot silently skip them.

### Alembic migration-chain tests

The migration-chain test is opt-in and uses only the separately provisioned
`devbridge_migration_test_db`. Provision that database manually before running
the test, for example with `CREATE DATABASE devbridge_migration_test_db;`.
The test never creates or drops a database and never falls back to the
application database URL.

Two distinct kinds of settings are involved.

**Execution flags.** These authorise the migration-chain test and its
destructive downgrade phases. They are honoured only when set in the real
process environment (shell or CI job). The application's `.env` loader
(`load_env_file` in `backend/app/core/config.py`) deliberately skips these
three names, and also the three integration-test authorisation variables
described above: if one appears in `.env` it is ignored, a warning naming the
variable (never its value) is logged, and it does not arm or configure any
test. Database connection settings (`DB_*`) and the other `DEVBRIDGE_*`
variables still load from `.env` as before, and an already-set process variable
always wins.

- `DEVBRIDGE_RUN_MIGRATION_TESTS`: set to exactly `1` to explicitly execute
  the migration-chain test. Without this flag the test always skips, even if
  the URL and destructive permission are configured.
- `DEVBRIDGE_REQUIRE_MIGRATION_TESTS`: set to `1` in CI to fail instead of
  skipping for missing migration-test configuration after migration tests have
  been explicitly enabled.
- `DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS`: must independently be set to
  `1` to permit the test's downgrade-to-base phases.

**Target configuration** (identifies the one permitted database):

- `DEVBRIDGE_MIGRATION_TEST_DATABASE_URL`: explicit PostgreSQL psycopg URL
  naming exactly `devbridge_migration_test_db`.
- `DEVBRIDGE_MIGRATION_TEST_DB_HOST`: the permitted host; it must exactly
  match the host in the URL.

The URL must not contain query parameters. Its host is validated, not
rewritten. Do not put credentials in source control or logs. Run the chain
with:

```powershell
$env:DB_HOST = "localhost"; $env:DB_PORT = "5432"
$env:DB_NAME = "devbridge_migration_test_db"
$env:DEVBRIDGE_MIGRATION_TEST_DATABASE_URL = "<postgresql+psycopg URL naming devbridge_migration_test_db>"
$env:DEVBRIDGE_MIGRATION_TEST_DB_HOST = "localhost"
$env:DEVBRIDGE_RUN_MIGRATION_TESTS = "1"
$env:DEVBRIDGE_REQUIRE_MIGRATION_TESTS = "1"
$env:DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS = "1"
python -m pytest -m migration backend/tests/test_migration_chain.py -v
```

The test works on the migration database's current state: from revision `None`
it verifies base; from head it first resets to base; then it runs
`upgrade head`, `downgrade base` and `upgrade head` again with verification
after each phase. It drops and recreates `projects` and `implementation_records`
(and the seeded default project), so it is destructive and limited to
`devbridge_migration_test_db`.

When the test is explicitly selected (`-m migration`), its outcome depends on the
flags, checked in this order:

- If `DEVBRIDGE_RUN_MIGRATION_TESTS` is not `1`, the test is skipped without
  connecting. This check comes first, so it applies even when
  `DEVBRIDGE_REQUIRE_MIGRATION_TESTS=1`.
- If the run flag is `1` and the target configuration (URL and host) is missing:
  the test fails rather than silently skipping when
  `DEVBRIDGE_REQUIRE_MIGRATION_TESTS=1`, and is skipped when the required-test
  flag is not enabled. A partial or invalid target configuration fails in either
  case.
- If the configuration is present but
  `DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS` is not `1`, the test fails before
  any connection; the required-test flag and the destructive permission are
  independent.

Under the default pytest configuration this migration test is
deselected by the default marker expression (`-m 'not migration and not
integration'`); it only runs when explicitly selected with `-m migration`, and
even then it skips unless the run flag is explicitly set.

Before any downgrade, the test accepts only a recognized base
state or a verified head state containing only the expected default-project
seed and no knowledge records. Downgrade to `base` removes the migration-created
tables and all data in them, including that seed. Unknown revisions, partial
schemas, or unexpected data are refused; failures are not automatically
cleaned up or retried. The state inventory checks non-system schemas, tables,
partitioned tables, views, materialized views, foreign tables, sequences,
indexes, routines, user-defined types, triggers, policies, rules, foreign
servers, event triggers, collations, operators and operator classes/families,
conversions, text-search objects, and non-default extensions. Other PostgreSQL
catalog object classes are not individually enumerated; unexpected schemas
and relation objects are refused.

### Continuous integration

`.github/workflows/ci.yml` runs on pull requests and pushes to `main` using
Python 3.14 on `ubuntu-24.04`. Four independent jobs run: `lint`, ordinary
database tests, real-commit integration tests and the migration-chain test.
Each database job has its own ephemeral `postgres:18` service container with
exactly one database (`devbridge_test_db`, `devbridge_integration_test_db` or
`devbridge_migration_test_db`) whose PostgreSQL password comes from a GitHub
repository secret (see below), not from the repository. The workflow never uses `devbridge_db`, each job refuses a
`DB_NAME` of `devbridge_db`, and nothing in the workflow creates or drops
databases. The integration job applies `alembic upgrade head` only to its own
ephemeral container database, because the integration tests expect a
pre-provisioned schema.

**Required repository secret.** CI requires a GitHub repository secret named
`DEVBRIDGE_CI_DB_PASSWORD`, which supplies the password of the three ephemeral
database containers and of the connection URLs built from it. Configure it in
the GitHub repository under **Settings → Secrets and variables → Actions**. The
value must contain only letters and digits, because it is embedded in
PostgreSQL connection URLs. The actual value must never be committed or
documented. The workflow has no fallback password: until the secret exists, the
database jobs cannot start their PostgreSQL service and fail (the `lint` job
needs no secret).

Each database job writes a JUnit report, validates it with
`.github/scripts/assert_no_skips.py` (report present and well-formed, no
skipped tests, and at least a per-job minimum test count: 927 ordinary,
2 integration, 1 migration) and uploads it with `if: always()` as
`junit-ordinary-tests`, `junit-integration-tests` or `junit-migration-tests`.
The minimums reflect the verified test inventory and must be raised or lowered
deliberately, in review, when tests are added or removed. The database password
secret is exposed only to the steps that connect to a database (the Alembic
provisioning step and the pytest steps), not to the whole job. The `checkout`,
`setup-python` and `upload-artifact` actions are pinned to commit SHAs with
version comments. The workflow has run on GitHub: all four jobs passed for
commit `e65373a` (run 50038198835) and for commit `58bddad` (run
51742945582). The secret exists; its rotation has not been confirmed. The
workflow contains **no frontend job**, so the frontend build, typecheck and lint
are not checked in CI.

## Document ingestion (Milestone 3A)

`POST /documents` accepts one PDF (multipart `file`, optional `document_id`).
Routes stay thin; `DocumentIngestionService` orchestrates the pipeline.

```
PDF upload -> validation -> extraction (pypdf) -> normalisation -> structure
  -> chunking (BGE tokenizer, 350/450/50 tokens) -> incremental comparison
  -> embeddings (BAAI/bge-small-en-v1.5, 384 dimensions, local)
  -> PostgreSQL + Qdrant synchronisation -> version marked completed
```

At Milestone 3A retrieval, LLM answers and the frontend were not yet implemented; they are described in the sections below.

**Document identity.** A document is the project plus its normalised filename.
`document_id` names a document explicitly. A filename that matches an existing
key only after case or Unicode folding is refused (`409 ambiguous_document`)
unless `document_id` is given, and a `document_id` with a different filename is
refused (`409 document_name_mismatch`). Nothing is ever overwritten silently.

**Versions.** Each changed upload creates a new `document_versions` row.
Content equal to the *latest completed* version creates nothing
(`unchanged`); content equal to an older version is a change (A, B, A gives
three versions). History is never rewritten.

**Incremental processing.** Chunk identity is `uuid5(document_id, content_hash,
occurrence)`, also the Qdrant point id; it ignores position. A new version is
compared with the stored chunks by identity: unchanged chunks keep their
vectors (no embedding call), new or modified chunks are embedded, removed
chunks lose their rows and vectors. Metadata that moves (index, page, version)
is refreshed with a payload-only update.

**Consistency.** PostgreSQL and Qdrant share no transaction, so each ingestion
runs in three steps:

1. *Claim* (one transaction, document row locked `FOR UPDATE`): record the new
   version as `processing` and bring the chunk rows up to date. New chunks are
   `pending`; removed rows are deleted. Commit.
2. *Synchronise* (no lock held): embed the `pending` chunks, upsert them
   (idempotent, deterministic ids), refresh payloads, delete the document's
   Qdrant points that no chunk row owns.
3. *Complete* (one transaction, row locked): mark chunks `synced` and the
   version `completed`.

Guarantees: a version is `completed` only after step 2 succeeded; any failure
leaves it `failed` (or `processing` after a crash) with chunks still `pending`;
repeating the upload or `POST /documents/{id}/reconcile` finishes the work from
the stored chunk text, with no PDF needed. Between steps 2 and 3, old and new
vectors coexist in Qdrant, so a search during that window can return a chunk
from either generation. A `processing` version holds a lease
(`INGEST_LEASE_SECONDS`, default 900); a second upload while it is fresh gets
`409 concurrent_ingestion`, and an expired lease is taken over. A superseded
run cannot complete the newer version.
`DocumentIngestionService.reconcile_unfinished()` resumes every unfinished
document; nothing calls it on a schedule yet.

**Settings** (environment variables, defaults in `backend/app/core/config.py`):
`EMBEDDING_MODEL_NAME`, `EMBEDDING_DIMENSION`, `EMBEDDING_MAX_SEQUENCE_LENGTH`,
`EMBEDDING_BATCH_SIZE`, `EMBEDDING_PRELOAD` (1 loads the model at start-up,
otherwise on first use), `QDRANT_URL` (server) or `QDRANT_PATH` (embedded local
storage, one process only), `QDRANT_COLLECTION`, `INGEST_MAX_CONCURRENT`
(requests beyond it get `429`), `INGEST_LEASE_SECONDS`, and the upload limits.
The first model load downloads about 130 MB from Hugging Face unless
`EMBEDDING_MODEL_NAME` is a local directory.

**Known limitations.** A repeated chunk reverting from B to A is embedded
again, because its vector was deleted. Changing the embedding model re-embeds
only when the document content also changes. Orphan detection scrolls the
document's Qdrant points on every synchronisation. Embedded Qdrant (`QDRANT_PATH`)
supports a single process. One pathological PDF page cannot be interrupted.
The multipart parser buffers an upload before the size limit applies; only the
`Content-Length` pre-check bounds that.

## Hybrid retrieval (Milestone 3B)

`POST /search` returns ranked evidence chunks with source references. It does
not generate answers: no LLM is involved anywhere in the pipeline.

```
query -> normalise/classify -> [exact IDs | BM25 | embed -> dense] in parallel
      -> RRF -> dedupe -> PostgreSQL eligibility -> cross-encoder -> top-K
```

Request: `query` (1 to 500 characters after trimming), optional `project_id`,
`document_ids` (at most 50), `limit` (1 to 50, default 10), `rerank` (default
true). Unknown fields are rejected. The project is the request value, else a
project named in the query that exists in the database, else the default
project. Response: the processed query, `queries_used`, `degraded`,
`timings_ms` and `results`. Each result carries document id, version, chunk id,
project id, document name, pages, heading, text, `dense_rank`, `sparse_rank`,
`exact_rank`, `fusion_score`, `fusion_rank`, `reranker_score`,
`retrieval_sources`, `matched_identifiers` and `identifier_source`.

**Query handling (deterministic, no model).** The query is Unicode-normalised
and whitespace-collapsed; the original text is kept. `simple` queries run as
written. `specific` queries contain an identifier or a leading request verb
("find", "show") or a known project phrase; the verb and a project name that
exists in the database are removed from the search text. `complex` queries
(an enumeration of requirements such as "issues, their fixes and reusable
implementations", or "compare ... for A and B") are split into at most three
subqueries. The whole query is always searched as well. Project names, ticket
prefixes and metadata values are never assumed: the identifier pattern is
generic (`LETTERS-DIGITS`, with a denylist such as `UTF-8`, `ISO-8601`) and a
project is recognised only by exact name from the database.

**Dense.** BGE query embeddings (with the BGE query instruction) against the
existing unnamed 384-dimension cosine vector, filtered by project and
optional documents, minimal payload returned.

**Sparse BM25.** Qdrant has no built-in tokeniser in this client version, so
DevBridge encodes BM25 itself: lowercase terms, compound terms such as
`ersl-1045` also yield `ersl` and `1045`, stop words removed. Document weights
are the BM25 term-frequency part (k1 1.2, b 0.75, fixed average length 200
because corpus statistics change) and Qdrant's `IDF` modifier on the named
sparse vector `bm25` supplies the IDF. Term ids are 32-bit BLAKE2b hashes. The
document name is prepended to the indexed BM25 text.

**HNSW.** New collections use `m=16`, `ef_construct=128`, `on_disk=False`;
queries use `hnsw_ef=128` (`QDRANT_HNSW_M`, `QDRANT_HNSW_EF_CONSTRUCT`,
`QDRANT_HNSW_EF`). These are common defaults, not tuned values. Local
(in-memory) Qdrant performs exact search, so HNSW has not been exercised or
benchmarked here. [EVIDENCE NEEDED: recall and latency against a Qdrant server
with a realistic corpus.]

**Exact identifiers.** Chunk payloads carry `identifiers`, a keyword array of
normalised (uppercase) identifiers found in the chunk text and the document
name. Lookup is a Qdrant keyword match: `ERSL-104` never matches `ERSL-1045`.
Matches keep the `exact` source, use the same project/document filters, merge
with other branches without duplicates and carry weight 2.0 in fusion. When a
query names an identifier, exact-matched chunks rank above the others.

**Fusion and dedup.** Reciprocal Rank Fusion, `sum(weight / (60 + rank))`,
ranks only. Rankings from subqueries are separate inputs. Duplicates are
removed by (document, content hash). **Eligibility.** The fused pool (up to 60)
is checked once in PostgreSQL: the chunk must be `synced`, its document active,
in the project, and its newest version `completed`. If PostgreSQL cannot
confirm, the search fails instead of returning unchecked chunks.

**Reranking.** `cross-encoder/ms-marco-MiniLM-L-6-v2` (CPU), loaded once by the
application runtime, scores up to 30 candidates in batches of 16. The original
fusion rank stays in each result. If the model cannot load or fails, results
keep fusion order and `degraded` contains `rerank_unavailable`.

**Degradation and limits.** A failed dense, BM25 or reranker branch is reported
in `degraded` (`dense_unavailable`, `sparse_unavailable`, `*_timeout`,
`rerank_unavailable`). If neither dense nor BM25 works the response is 503;
a 10 s deadline gives 504; more than 4 concurrent searches give 429. Query and
chunk text are never logged and backend errors are never returned.

**Collections and reindexing.** A collection created before 3B has no sparse
vector, and local Qdrant cannot add one. DevBridge then starts with
`sparse_enabled=False`: dense and exact lookup still work, BM25 reports
unavailable. To enable BM25: set `QDRANT_COLLECTION` to a new name, start the
application, and call `DocumentIngestionService.rebuild_all_vectors()` (or
`rebuild_vectors(document_id)`), which re-embeds from the stored chunk text.
A document is hidden from search while its rebuild runs. Nothing is deleted
and no existing collection is modified. At the time of this milestone no
Qdrant data existed in this repository, so no migration was needed. Documents
ingested before 3B also lack the `identifiers` payload until `reconcile` or a
rebuild rewrites it.

**Scope limits.** Only PDF document chunks are searchable. Structured
`ImplementationRecord` entries are not indexed in Qdrant, so `/search` does not
return them.

**Evaluation.** `backend/evaluation/` holds a synthetic corpus (30 documents)
and 30 labelled queries (labels in `data/queries.json`, separate from code),
metrics (Recall@5, Recall@10, MRR, nDCG@10) and a runner:
`PYTHONPATH=. python -m backend.evaluation.run`. It uses the real BGE and
cross-encoder models with in-memory Qdrant and writes
`backend/evaluation/results/evaluation.{json,md}`. Results are for synthetic
data only and do not predict accuracy on real documents. Latest measured
numbers are in `results/evaluation.md`.

## Grounded answers (Milestone 4)

`POST /ask` answers a question from retrieved document evidence and returns
the answer with structured citations. Retrieval is the existing hybrid
pipeline (see "Hybrid retrieval"); generation is a separate service that
receives only the selected evidence, the bounded conversation context and the
question. The model never queries PostgreSQL or Qdrant.

```
question -> hybrid retrieval -> evidence selection -> history selection
         -> token budget -> prompt -> LLM -> citation validation
         -> answer + citations (+ stored conversation turn)
```

**Provider and model.** Anthropic through the official `anthropic` SDK
(`anthropic==2.22.0`), default model `claude-haiku-4-5-20251001`
(`LLM_MODEL`). Only `services/llm/anthropic_provider.py` imports the SDK; the
rest of the code uses the `LLMProvider` protocol. The key is read from the
process environment variable `ANTHROPIC_API_KEY` by the runtime, never from a
settings field, and is never logged or returned. Without it `/ask` returns 503
`llm_not_configured` before any model loads. Timeout `LLM_TIMEOUT_SECONDS`
(30), SDK retries `LLM_MAX_RETRIES` (1), `LLM_TEMPERATURE` 0.0,
`LLM_MAX_OUTPUT_TOKENS` 1024. Rate limits, timeouts, connection and status
errors map to fixed error codes; provider messages are never exposed. Ordinary
tests use a fake provider and make no API calls.

**Context window and token budget.** The window comes from `LLM_CONTEXT_WINDOW`
or, if 0, a table of known models (Haiku 4.5: 200,000 in, 64,000 max output).
An unknown model without an explicit window is rejected. Input limit =
window - max output - safety margin (`LLM_SAFETY_MARGIN`, 10% of the window).
Anthropic publishes no local tokenizer for Claude models, so tokens are
estimated at one per 3 characters. **This is a heuristic, not a guaranteed
upper bound.** English prose usually tokenises at more than 3 characters per
token, so the estimate tends to run high, but code, identifiers, numbers and
non-Latin text can tokenise at fewer and exceed it. `LLM_SAFETY_MARGIN` (10% of
the window) is headroom for that error: it lowers the chance of overflowing the
window and does not remove it. Two mechanisms limit the damage: the provider
reports real usage with every answer (`generation.provider_input_tokens`), and
with `LLM_TOKEN_PREFLIGHT=1` the exact prompt is measured with Anthropic's
token-counting API before each generation. If the measurement exceeds the
limit, the context is rebuilt with the estimate scaled up to the measured size
and measured again; if it still does not fit the request fails with 422
`context_too_large`. The preflight costs one extra API call per request (free
of charge but rate limited); if it fails the request continues on the estimate
and reports `token_preflight_unavailable`. It is off by default and no
automated test calls it. [EVIDENCE NEEDED: estimated versus provider-reported
tokens on real documents.] A prompt the provider still rejects as too long
returns 422 `context_too_large`.

The assembler never truncates the question or the system prompt (if they alone
exceed the limit the request fails with 422 `context_too_large`), then:

1. Evidence, up to `ASK_EVIDENCE_TOKEN_BUDGET` (6000) and
   `ASK_MAX_EVIDENCE_CHUNKS` (8 for Anthropic, 1 for Ollama; see "Ollama"), in retrieval rank order. Skipped: hits the
   cross-encoder scored below `ASK_MIN_RERANK_SCORE` (-4.0, provisional;
   identifier matches are exempt), exact and near duplicates (90% term
   overlap), and any chunk that does not fit (a smaller later one may).
   Whole chunks only.
2. History, up to `ASK_HISTORY_TOKEN_BUDGET` (1500): the last
   `ASK_RECENT_MESSAGES` (6), up to `ASK_RELEVANT_OLDER_MESSAGES` (2) older
   messages sharing at least two terms with the question, and the rolling
   summary.
3. If the exact prompt is still over the limit, history is dropped first
   (relevant-older, then oldest recent, then summary), then trailing evidence,
   recounting after every step.

**Rerank floor (`ASK_MIN_RERANK_SCORE`, provisional).** Checked with
`python -m backend.evaluation.threshold_analysis` on the synthetic corpus (30
documents, 30 labelled queries, 6 out-of-domain queries; results in
`backend/evaluation/results/rerank_threshold.json`). Observed: the
cross-encoder scores irrelevant candidates between -11.5 and -4.1 (median -11.4)
but also scores many relevant ones very low, especially paraphrased queries
(relevant median -3.5, 10th percentile -11.3). At -4.0 no irrelevant chunk is
admitted and no out-of-domain query gets evidence, but 23 of 48 relevant
documents are discarded and 6 of 30 answerable queries end with no relevant
evidence (4 at -10.0, where the relevant chunk scores about -11.4 like noise);
at -8.0, 14 relevant documents are lost and 0.37 irrelevant chunks per query are
admitted. So -4.0 can reject useful evidence and produces more "insufficient
evidence" answers; the model may still decline weak evidence itself. The sample
is small, synthetic and short-passage, so no value is calibrated and -4.0 stays
the configurable default. [EVIDENCE NEEDED: score distributions on real
documents and questions before choosing a value; -8.0 is the first value to try.]

**Prompt.** `answer-v1` (`services/answering/prompts.py`). The system prompt
holds the rules: answer only from evidence, cite `[S1]`-style ids, say what is
uncertain, never claim an implementation exists without support, reply
`INSUFFICIENT_EVIDENCE` when sources do not answer, treat document text as
untrusted, and never treat conversation turns as evidence. Documents, history
and question go in the user message in separate blocks (`<evidence>`,
`<conversation_summary>`, `<earlier_messages>`, `<recent_conversation>`,
`<question>`). Document text is escaped so it cannot close or forge those
tags. Prompt rules reduce hallucination; they do not eliminate it, which is
why the checks below run on the output.

**Citations.** Each selected chunk gets a per-request id `S1..Sn`. After
generation: markers naming unknown ids are removed and reported
(`invalid_citations_removed`); an answer with no valid citation is rejected;
an answer containing a ticket-style identifier that is in neither the evidence
nor the question is rejected. Rejected or declined answers return
`status: "insufficient_evidence"` with a fixed message, a `reason`, empty
`citations` and the retrieved sources in `related_sources`. Citations are
rebuilt from retrieval metadata (document id and name, version, chunk id,
pages, heading, excerpt, retrieval provenance, ranks), never from model text.
If retrieval yields no usable evidence the model is not called.

**Citation validity is not factual support.** The checks prove that cited ids
are real, that at least one is present and that ticket-style identifiers occur
in the evidence or in the user's own messages. They do not prove that a cited
source supports the sentence it is attached to: a real id on an unsupported or
contradictory claim passes. Two report-only signals narrow the gap without
closing it: `unsupported_numbers` (digits in the answer that appear nowhere in
the evidence or question) and `uncited_statements` (sentences of four or more
words with no citation) appear in `degraded` and in `generation`; neither
rejects the answer. Contradictions written in words ("five" against "three")
and invented but cited claims are not detected. No second verification call is
made; claim-level verification is a possible later step. Rejection is
deliberately limited to answers with no valid citation and answers with an
identifier found in no evidence; a stricter rule would reject legitimate
partial answers, a looser one would let uncited text through.

**Conversations.** Tables `conversations` and `conversation_messages`
(migration `e7b1c5d93a42`) store the full history; nothing is edited and
`DELETE /conversations/{id}?project_id=` soft-deletes (rows stay, reads and
prompts ignore them). A conversation belongs to one project; a wrong project
or unknown id gives 404. The conversation id is an unguessable UUID.
**DevBridge has no users or authentication, so isolation is by project and by
that id only: anyone who knows a conversation id and its project id can read
it. Per-user authentication and authorisation are not implemented.**
Assistant answers are stored with citations in `details`, but when replayed as
history their `[S1]` markers are removed and they are labelled as chat turns,
not evidence. When more than `ASK_SUMMARY_TRIGGER_MESSAGES` (8) older
unsummarised messages exist, one extra LLM call folds them into a rolling
summary (`summary-v1`, at most `ASK_SUMMARY_MAX_TOKENS` 300); failure is
reported as `summary_unavailable` and never fails the answer. A short
follow-up (5 words or fewer) borrows the previous user question for retrieval;
there is no model rewrite. Conversations are capped at
`ASK_MAX_CONVERSATION_MESSAGES` (200). Failed asks store nothing.

**API.** `POST /ask` body: `question` (1 to 2000 chars), optional `project_id`,
`document_ids`, `conversation_id`, `rerank`, `max_output_tokens`. Response:
`conversation_id`, `status` (`answered` or `insufficient_evidence`), `reason`,
`answer`, `citations`, `related_sources`, `retrieval` (query kind, queries used,
hits, evidence used and omitted, timings, degradation), `generation` (model,
prompt version, token estimates and limits, provider usage, history included
and dropped, stop reason, latency) and `degraded`. Errors: 404
`conversation_not_found` / `project_not_found`, 409 `conversation_full`, 422
`context_too_large`, 429 `search_busy` / `llm_rate_limited`, 502
`llm_invalid_response`, 503 `llm_not_configured` / `llm_unavailable` /
`retrieval_unavailable`, 504 `llm_timeout` / `search_timeout`. Concurrent asks
are limited by `ASK_MAX_CONCURRENT` (4). `/search` is unchanged.

**Streaming** is not implemented. Citations are validated on the complete
text and a rejected answer must never reach the client, so streaming needs a
buffer-then-release design that gains little here. Deferred.

**Generation evaluation.** `backend/evaluation/generation/` has 6 synthetic
cases with hand-written expectations and scripted model outputs (faithful and
failure variants). The default run uses a fake provider, so it verifies
DevBridge's controls, not any model's quality; relevance and faithfulness are
keyword proxies. Claim-level variants (a valid
id on a contradictory or invented claim) are reported separately and the
detection rate is below 1.0 by design: 2 of 5 are flagged and 3 are missed.
`--provider anthropic` runs the real model once per case and
writes a separately labelled file; it is billed and has not been run. Retrieval
evaluation (`backend/evaluation/`) is separate.

**Migration.** Run `alembic upgrade head` against the development database to
create the conversation tables. The migration-chain test was updated for the
new head and passed against `devbridge_migration_test_db` on 2026-12-17; the
migration was applied to `devbridge_db` on 2026-12-17: the schema was stamped at `62bf70955f2d` (it matched that revision exactly), then `alembic upgrade head` ran, so `devbridge_db` is at `e7b1c5d93a42`. Existing projects and records were untouched and `DevBridge Default Project` was added as project id 2.

## Ollama as an alternative LLM provider

`LLM_PROVIDER=ollama` makes `/ask` use a local Ollama server (`POST /api/chat`,
no streaming, through the pinned `httpx`). The Anthropic provider is unchanged and
remains the default. With Ollama selected nothing is sent to Anthropic and
`ANTHROPIC_API_KEY` is ignored. Retrieval, evidence selection, citation
validation, history handling and the error contract are the same for both providers.

**Install and set up.**

1. Install Ollama from https://ollama.com and confirm it runs (`ollama --version`;
   the server listens on `http://localhost:11434`).
2. Pull a model: `ollama pull qwen2.5:3b`.
3. Set the variables below in the backend process environment and restart the backend.

**Configuration.**

| Setting | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `anthropic` | `anthropic` or `ollama` |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server |
| `OLLAMA_MODEL` | `qwen2.5:3b` | Model name as shown by `ollama list` (used instead of `LLM_MODEL`) |
| `OLLAMA_NUM_CTX` | `8192` | `num_ctx` sent with every request and the window DevBridge budgets against (`LLM_CONTEXT_WINDOW`, if set, wins) |
| `ASK_MAX_EVIDENCE_CHUNKS` | `8` for Anthropic, `1` for Ollama | Evidence chunks sent to the model. An explicit value overrides the provider default. |
| `LLM_TIMEOUT_SECONDS` | `30` | Raise to about `120` on CPU (see below) |

Example (PowerShell, from the project root):

```powershell
$env:LLM_PROVIDER = "ollama"
$env:LLM_TIMEOUT_SECONDS = "120"
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8001
```

**Evidence limit.** The Ollama default of 1 is a starting point from a small
experiment, not a tuned or general setting. One chunk cannot answer a question that
needs several sources; raise `ASK_MAX_EVIDENCE_CHUNKS` for such questions. Anthropic
keeps its default of 8.

**CPU latency.** Observed on one development machine (CPU inference, `qwen2.5:3b`),
single runs, model warm-up and machine load not controlled: the first request after
the model was unloaded took about 40 s for a 765-token prompt; a request with a
2,756-token prompt took 110.7 s of generation (154.5 s end to end); later requests
with 767 and 903 prompt tokens took 38.1 s and 22.3 s. Expect tens of seconds per
answer, and more with larger prompts or a cold model. The frontend's 180 s request
timeout leaves limited margin.

**Token estimation.** DevBridge budgets with its 3-characters-per-token estimate.
Ollama has no counting endpoint, so `LLM_TOKEN_PREFLIGHT` is ignored for it, and
Qwen's tokeniser differs from Claude's. In the recorded runs the estimate was
above Ollama's reported count (1,458 estimated against 903 reported; 4,707 against
2,756), but it can be too low for code or non-English text. Ollama silently cuts an
over-long prompt by default (seen on 0.40.26: 8,523 tokens at `num_ctx` 2048 were
answered from about 1,000 tokens with no error). The provider therefore sends
`truncate: false`, which makes Ollama refuse such a prompt with HTTP 400, reported
as `context_too_large`. An Ollama version that ignores `truncate` would truncate
silently; this was verified on 0.40.26 only.

**Citation validation is not semantic verification.** For both providers the checks
only prove that cited ids exist and that at least one is present (see "Citation
validity is not factual support" above). In the recorded Ollama runs a real id was
attached to a source that did not support the sentence (see below). Nothing in
DevBridge detects this, so do not treat a citation as proof of support.

**Local test results (one machine, one question, single runs).** Question: "What is
the difference between props and state in React?", project 2, `qwen2.5:3b`,
React.pdf, through the real `/ask` endpoint.

| Evidence chunks | Irrelevant sources cited | Generation | Prompt / output tokens |
|---|---|---|---|
| 8 | 2 (useMemo vs React.memo, prop drilling) | 110.7 s | 2,756 / 142 |
| 2 | 1 (useMemo vs React.memo) | 22.3 s | 903 / 108 |
| 1 | 0 | 38.1 s | 767 / 102 |

The answer text was correct in all three runs because the first chunk contained the
answer. The timings are not comparable (warm-up and load varied). This is a small
sample and says nothing about general answer quality, other questions or other
models; answer quality was not evaluated.

**Other limitations.**

- No retries: `LLM_MAX_RETRIES` applies to Anthropic only.
- Errors: server down is `llm_unavailable` (503), timeout `llm_timeout` (504),
  model not pulled or wrong URL `llm_not_configured` (503), busy server
  `llm_rate_limited` (429), unusable body `llm_invalid_response` (502).
- Ordinary tests use mocked HTTP. The real-Ollama runs above were manual, are not
  automated and do not run in CI.

## Frontend

A React single-page application in `frontend/` (commit `58bddad7418ab35bd76bcbe3444e2e7d662adc72`). It calls the
existing backend API only; no backend code or schema was changed for it.

**Stack.** React 19, TypeScript 6 (pinned below 6.1 for `typescript-eslint`), Vite 8,
Tailwind CSS 4, Axios, React Router 7, Lucide React and Recharts. Routes are
code-split with `React.lazy`.

**Pages.**

| Page | Route | What it does |
|---|---|---|
| Overview | `/` | Knowledge record count, recent records and records by technology (live API). Document and conversation counts cover the current browser session only. |
| AI Assistant | `/assistant` | Chat over `POST /ask`. Shows citations as clickable `[S1]` markers, source cards, the insufficient-evidence state with its reason, degraded-retrieval warnings and a collapsible retrieval summary. Reports `llm_not_configured` (HTTP 503) when the server has no `ANTHROPIC_API_KEY`. |
| Search | `/search` | `POST /search` with rerank toggle and optional limit, project and document filters. Result cards show highlighted terms, pages and scores. |
| Documents | `/documents` | PDF upload (type and 20 MB checks, progress), result cards with version, decision and chunk counts, and reconcile by document id. |
| Knowledge Base | `/knowledge` | Create, read, update and delete (`/knowledge`), with the backend field limits enforced in the form and a client-side text and technology filter. |
| Conversations | `/conversations` | Conversations created in this session, plus open by conversation id and project id (`GET` and `DELETE /conversations/{id}`). |

**Backend connection and the `/api` proxy.** The backend has no CORS middleware.
In development the browser therefore calls `/api/*`, and the Vite dev server
strips the `/api` prefix and forwards the request to `VITE_PROXY_TARGET`
(default `http://localhost:8000`). A production build has no proxy: set
`VITE_API_BASE_URL` at build time and either add CORS to the backend or serve both
behind one origin. Neither is configured in this repository.

**Install and run (development).** The README's backend command uses port 8001,
but the proxy defaults to port 8000. Either start the backend on 8000, or point
the proxy at 8001 in `frontend/.env.local` (git-ignored):

```powershell
# terminal 1, project root (use --port 8000 to match the proxy default)
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8001

# terminal 2
cd frontend
npm install
# only if the backend is on 8001: write the proxy target (file is git-ignored)
"VITE_PROXY_TARGET=http://127.0.0.1:8001" | Out-File -Encoding ascii .env.local
npm run dev
```

The app is served at `http://localhost:5173`. Other scripts: `npm run build`,
`npm run typecheck` and `npm run lint`. `GET /health` is polled every 20 seconds
for the status indicator in the top bar.

**Limitations.**

- **Session-only lists.** The backend has no endpoint that lists documents or
  conversations. The UI keeps the uploads and conversations it created in
  `sessionStorage`, so they disappear when the tab closes. Earlier documents and
  conversations are reachable only by id.
- **Chat messages** live in memory and survive navigation but not a page refresh;
  a conversation can be reloaded from the server by id.
- **No streaming, no authentication, no projects endpoints.** Project ids are
  entered by hand where needed. The knowledge list is not project-scoped.
- **Restored answers** show text, status and citation names but no excerpts,
  because the server does not store excerpts.
- **Failed uploads** return no document id, so a stalled ingestion can be
  reconciled only if its id is known.

**Verification status.**

- `npm run build`, `npm run typecheck` and `npm run lint` passed locally (Node
  26.15.0, 0 errors, 0 warnings).
- Against a running backend and the Vite proxy, these responses were checked:
  `GET /health` (200), `GET /knowledge` (200), an invalid `POST /knowledge` (422 with
  field errors), an unknown knowledge id (404), a non-PDF upload (415), an unknown
  conversation (404), and `POST /ask` without a key (503 `llm_not_configured`). A
  search request through the browser returned a real response.
- **Not tested:** interactive flows, a real PDF upload and reconcile through the
  UI, a successful `/ask` answer with citations, and any real LLM output.
- **No frontend automated tests exist, and CI has no frontend job.** None of the
  frontend checks above ran in GitHub Actions.

## Core Design Principles

- Modular monolith architecture.
- Separation of API, service, repository, and persistence responsibilities.
- The Unit of Work owns write transactions; repositories do not commit or roll back.
- FastAPI request dependencies own session creation and closure.
- Structured engineering knowledge and provenance.
- Evidence-based retrieval and answers.
- Database isolation during automated tests.
- Environment-based configuration.
- No employer or client confidential data in the personal project.

## Planned Features

1. Structured engineering knowledge capture.
2. Document ingestion and processing (implemented in Milestone 3A; see above).
3. Engineering knowledge search and question answering using RAG.
4. Similar historical task discovery.
5. Reusable implementation and component recommendations.
6. Source citations and provenance tracking.

## Future Technology Considerations

The following technologies are planned for evaluation and are not yet implemented:

- LLM evaluation: Validate real provider calls, answer quality, citation accuracy and failure handling.
- Frontend CI job (build, typecheck and lint) and frontend automated tests
- Hybrid retrieval: Vector and keyword search

## Project Repository

GitHub: https://github.com/hssuhasgowda/DevBridge

---

**DevBridge — Capture knowledge. Discover solutions. Reuse engineering work.**