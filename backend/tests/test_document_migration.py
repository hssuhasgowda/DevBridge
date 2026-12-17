import importlib.util
import io
import re
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from backend.app.core.database_base import Base
from backend.app.models import Document, DocumentChunk, DocumentVersion

MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "migrations"
    / "versions"
    / "c4a9e2b7d315_create_document_ingestion_tables.py"
)
TABLES = (Document, DocumentVersion, DocumentChunk)


def load_migration():
    spec = importlib.util.spec_from_file_location("doc_migration", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_offline(direction: str) -> str:
    buffer = io.StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql",
        opts={"as_sql": True, "output_buffer": buffer},
    )
    migration = load_migration()
    with Operations.context(context):
        getattr(migration, direction)()
    return buffer.getvalue()


def normalise(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip().rstrip(";").strip()


def table_definition(statement: str) -> tuple[str, frozenset[str]]:
    """Return the table name and its set of column and constraint lines."""

    statement = normalise(statement)
    match = re.match(r"CREATE TABLE (\w+) \((.*)\)$", statement)
    assert match, statement
    parts, depth, current = [], 0, ""
    for character in match.group(2):
        depth += character == "("
        depth -= character == ")"
        if character == "," and depth == 0:
            parts.append(current.strip())
            current = ""
        else:
            current += character
    parts.append(current.strip())
    return match.group(1), frozenset(parts)


def split_statements(sql: str) -> list[str]:
    return [part for part in (s.strip() for s in sql.split(";\n")) if part]


def model_ddl() -> tuple[dict, set[str]]:
    dialect = postgresql.dialect()
    tables, indexes = {}, set()
    for model in TABLES:
        table = model.__table__
        name, definition = table_definition(
            str(CreateTable(table).compile(dialect=dialect))
        )
        tables[name] = definition
        for index in table.indexes:
            indexes.add(normalise(str(CreateIndex(index).compile(dialect=dialect))))
    return tables, indexes


def test_upgrade_creates_exactly_the_model_tables_and_indexes():
    statements = [
        s for s in split_statements(run_offline("upgrade")) if not s.startswith("--")
    ]
    migration_tables = dict(
        table_definition(s)
        for s in statements
        if normalise(s).startswith("CREATE TABLE")
    )
    migration_indexes = {
        normalise(s) for s in statements if re.match(r"\s*CREATE (UNIQUE )?INDEX", s)
    }

    model_tables, model_indexes = model_ddl()

    assert migration_tables.keys() == model_tables.keys()
    for name, definition in model_tables.items():
        assert migration_tables[name] == definition, name
    assert migration_indexes == model_indexes


def test_downgrade_drops_children_before_parents():
    sql = run_offline("downgrade")
    order = re.findall(r"DROP TABLE (\w+)", sql)

    assert order == ["document_chunks", "document_versions", "documents"]


def test_migration_is_chained_after_the_previous_head():
    migration = load_migration()

    assert migration.revision == "c4a9e2b7d315"
    assert migration.down_revision == "8d937c4a16b1"


def test_model_metadata_registers_the_document_tables():
    assert {"documents", "document_versions", "document_chunks"} <= set(
        Base.metadata.tables
    )
