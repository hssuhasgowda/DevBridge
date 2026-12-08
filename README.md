# DevBridge

**Engineering Knowledge & Task Reuse Assistant**

DevBridge is a focused engineering knowledge management and retrieval application designed to help development teams capture implementation knowledge, discover similar historical tasks, and reuse proven engineering solutions.

The goal is to reduce repeated investigation and make existing engineering knowledge easier to discover and apply.

## Current Development Status

**Phase:** Backend Foundation, with Milestone 2 hardening in progress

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
- Ruff linting and a GitHub Actions workflow (`.github/workflows/ci.yml`)

**Test status (locally verified in part; GitHub Actions not yet verified):**

The existing `StarletteDeprecationWarning` from `fastapi/testclient.py` (Starlette
prefers `httpx2` over `httpx`) appears in each run and is not a test failure.
Collection (`pytest --collect-only`) reports 401 tests: 398 ordinary, 2
integration (`-m integration`) and 1 migration (`-m migration`), with no overlap
and no collection errors.

| Category | Command | Database | Latest executed result | Status after the final safety changes |
|---|---|---|---|---|
| Ordinary | `python -m pytest` | `devbridge_test_db` | **398 passed, 0 failed, 0 skipped**, 3 deselected, exit code 0 | Verified |
| Integration | `python -m pytest -m integration -v` | `devbridge_integration_test_db` | 2 passed, 0 failed, 0 skipped (earlier run) | **Not re-run** after the loopback, process-only and PostgreSQL-variable safety changes |
| Migration chain | `python -m pytest -m migration -v` | `devbridge_migration_test_db` | 1 passed, 0 failed, 0 skipped (earlier run) | **Not re-run** after those safety changes |

The three categories run as separate pytest invocations, never as one combined
run. The integration and migration runs need their process environment variables
(see below); they were not set in the session that produced the 398-test
result, so those two suites were not executed again.

- **Earlier migration run:** completed the initial reset to base, then
  `base → head → base → head`; the migration database finished at revision
  `8d937c4a16b1` with one active default project and zero implementation records.
- **Earlier integration run:** both tests passed against the provisioned
  integration database (revision `8d937c4a16b1`). The commit test's record was
  soft-deleted by its cleanup, and the rollback test left nothing behind.
- **Targeted database-free tests:** `test_database_safety.py`,
  `test_migration_safety.py` and `test_environment_loading.py` passed (324 tests).
- **Lint and static checks:** `ruff check .` was clean, the AST syntax check of
  47 files passed, and `pip check` reports no broken requirements.
- **Not verified:** the GitHub Actions workflow (`.github/workflows/ci.yml`) has
  **not** been run on GitHub, so there is no CI result. Its job isolation,
  artifact uploads and report minimums (398 / 2 / 1) are untested, and the
  `DEVBRIDGE_CI_DB_PASSWORD` secret's existence and rotation have not been
  confirmed. The work is therefore **not** declared complete.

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
| Linting | Ruff |
| CI | GitHub Actions |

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
GitHub Actions has not run.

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
skipped tests, and at least a per-job minimum test count: 398 ordinary,
2 integration, 1 migration) and uploads it with `if: always()` as
`junit-ordinary-tests`, `junit-integration-tests` or `junit-migration-tests`.
The minimums reflect the verified test inventory and must be raised or lowered
deliberately, in review, when tests are added or removed. The database password
secret is exposed only to the steps that connect to a database (the Alembic
provisioning step and the pytest steps), not to the whole job. The `checkout`,
`setup-python` and `upload-artifact` actions are pinned to commit SHAs with
version comments. The workflow has not run on GitHub yet, and the secret's
existence and rotation have not been confirmed.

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
2. Document ingestion and processing.
3. Engineering knowledge search and question answering using RAG.
4. Similar historical task discovery.
5. Reusable implementation and component recommendations.
6. Source citations and provenance tracking.

## Future Technology Considerations

The following technologies are planned for evaluation and are not yet implemented:

- Vector database: Qdrant
- Embeddings: Sentence Transformers or another suitable embedding provider
- LLM integration: To be selected
- Frontend: React and TypeScript
- Hybrid retrieval: Vector and keyword search

## Project Repository

GitHub: https://github.com/hssuhasgowda/DevBridge

---

**DevBridge — Capture knowledge. Discover solutions. Reuse engineering work.**