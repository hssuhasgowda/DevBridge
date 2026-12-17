"""Reflection checks for the document ingestion tables.

Shared by the ordinary schema test (schema built from the models in the test
database) and the opt-in migration-chain test (schema built by Alembic), so
both prove the same contract.
"""

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Integer,
    String,
    Text,
    Uuid,
    inspect,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection

DOCUMENT_TABLES = ("documents", "document_versions", "document_chunks")

DOCUMENT_SEQUENCES = {"documents_id_seq", "document_versions_id_seq"}

DOCUMENT_RELATIONS = {
    ("public", "table", "documents"),
    ("public", "table", "document_versions"),
    ("public", "table", "document_chunks"),
    ("public", "sequence", "documents_id_seq"),
    ("public", "sequence", "document_versions_id_seq"),
    ("public", "index", "documents_pkey"),
    ("public", "index", "uq_documents_project_source_key"),
    ("public", "index", "document_versions_pkey"),
    ("public", "index", "uq_document_versions_document_version"),
    ("public", "index", "ix_document_versions_document_content"),
    ("public", "index", "ix_document_versions_document_file"),
    ("public", "index", "ix_document_versions_status_updated"),
    ("public", "index", "document_chunks_pkey"),
    ("public", "index", "uq_document_chunks_document_hash_occurrence"),
    ("public", "index", "ix_document_chunks_document_index"),
    ("public", "index", "ix_document_chunks_pending"),
}

# column -> (type, nullable, default kind)
SOFT_DELETE_COLUMNS = {
    "is_deleted": (Boolean, False, "false"),
    "deleted_at": (DateTime, True, None),
    "deleted_by": ((String, 150), True, None),
}
TIMESTAMPS = {
    "created_at": (DateTime, False, "timestamp"),
    "updated_at": (DateTime, False, "timestamp"),
}

EXPECTED_COLUMNS = {
    "documents": {
        "id": (BigInteger, False, "identity"),
        "project_id": (BigInteger, False, None),
        "source_name": ((String, 255), False, None),
        "source_key": ((String, 255), False, None),
        "last_version_number": (Integer, False, "zero"),
        **TIMESTAMPS,
        **SOFT_DELETE_COLUMNS,
    },
    "document_versions": {
        "id": (BigInteger, False, "identity"),
        "document_id": (BigInteger, False, None),
        "version_number": (Integer, False, None),
        "file_sha256": ((String, 64), False, None),
        "content_sha256": ((String, 64), False, None),
        "status": ((String, 20), False, "pending"),
        "error_code": ((String, 64), True, None),
        "page_count": (Integer, False, None),
        "extracted_char_count": (Integer, False, None),
        "chunk_count": (Integer, False, None),
        "embedding_model": ((String, 200), False, None),
        "embedding_dimension": (Integer, False, None),
        "extraction_metadata": (JSONB, False, None),
        **TIMESTAMPS,
        "completed_at": (DateTime, True, None),
    },
    "document_chunks": {
        "id": (Uuid, False, None),
        "document_id": (BigInteger, False, None),
        "document_version_id": (BigInteger, False, None),
        "content_hash": ((String, 64), False, None),
        "occurrence": (Integer, False, None),
        "chunk_index": (Integer, False, None),
        "text": (Text, False, None),
        "token_count": (Integer, False, None),
        "page_start": (Integer, False, None),
        "page_end": (Integer, False, None),
        "heading": ((String, 500), True, None),
        "embedding_model": ((String, 200), False, None),
        "vector_state": ((String, 20), False, "pending"),
        **TIMESTAMPS,
    },
}

EXPECTED_PRIMARY_KEYS = {
    "documents": "documents_pkey",
    "document_versions": "document_versions_pkey",
    "document_chunks": "document_chunks_pkey",
}

EXPECTED_UNIQUE_CONSTRAINTS = {
    "documents": set(),
    "document_versions": {
        (
            "uq_document_versions_document_version",
            ("document_id", "version_number"),
        ),
    },
    "document_chunks": {
        (
            "uq_document_chunks_document_hash_occurrence",
            ("document_id", "content_hash", "occurrence"),
        ),
    },
}

EXPECTED_CHECKS = {
    "documents": {
        "chk_documents_soft_delete",
        "chk_documents_last_version_number",
        "chk_documents_source_not_empty",
    },
    "document_versions": {
        "chk_document_versions_version_number",
        "chk_document_versions_file_sha256",
        "chk_document_versions_content_sha256",
        "chk_document_versions_status",
        "chk_document_versions_failed_error",
        "chk_document_versions_completed_at",
        "chk_document_versions_counts",
    },
    "document_chunks": {
        "chk_document_chunks_content_hash",
        "chk_document_chunks_counts",
        "chk_document_chunks_pages",
        "chk_document_chunks_vector_state",
        "chk_document_chunks_text_not_empty",
    },
}

# name -> (constrained columns, referred table)
EXPECTED_FOREIGN_KEYS = {
    "documents": {"fk_documents_project": (["project_id"], "projects")},
    "document_versions": {
        "fk_document_versions_document": (["document_id"], "documents"),
    },
    "document_chunks": {
        "fk_document_chunks_document": (["document_id"], "documents"),
        "fk_document_chunks_version": (
            ["document_version_id"],
            "document_versions",
        ),
    },
}

# Reflected indexes: unique constraints appear here, primary keys do not.
EXPECTED_INDEXES = {
    "documents": {"uq_documents_project_source_key": ["project_id", "source_key"]},
    "document_versions": {
        "uq_document_versions_document_version": [
            "document_id",
            "version_number",
        ],
        "ix_document_versions_document_content": [
            "document_id",
            "content_sha256",
        ],
        "ix_document_versions_document_file": ["document_id", "file_sha256"],
        "ix_document_versions_status_updated": ["status", "updated_at"],
    },
    "document_chunks": {
        "uq_document_chunks_document_hash_occurrence": [
            "document_id",
            "content_hash",
            "occurrence",
        ],
        "ix_document_chunks_document_index": ["document_id", "chunk_index"],
        "ix_document_chunks_pending": ["document_id"],
    },
}


def _type_matches(actual, expected) -> bool:
    if isinstance(expected, tuple):
        return isinstance(actual, String) and actual.length == expected[1]
    if expected is DateTime:
        return isinstance(actual, DateTime) and actual.timezone
    if expected is Integer:
        return isinstance(actual, Integer) and not isinstance(
            actual, BigInteger
        )
    return isinstance(actual, expected)


def _default_matches(column, kind) -> bool:
    default = column["default"]
    if kind == "identity":
        identity = column.get("identity")
        return (
            identity is not None
            and identity.get("always") is True
            and identity.get("start") == 1
            and identity.get("increment") == 1
        )
    if kind == "timestamp":
        return "CURRENT_TIMESTAMP" in str(default).upper()
    if kind == "false":
        return str(default).strip().lower() in {"false", "false::boolean"}
    if kind == "zero":
        return str(default).strip("'") .startswith("0")
    if kind == "pending":
        return "pending" in str(default)
    return default is None


def verify_document_tables(connection: Connection) -> None:
    """Assert that the three document tables match the expected contract."""

    inspector = inspect(connection)
    for table in DOCUMENT_TABLES:
        columns = {
            column["name"]: column
            for column in inspector.get_columns(table, schema="public")
        }
        expected = EXPECTED_COLUMNS[table]
        assert set(columns) == set(expected), f"Unexpected columns in {table}."
        for name, (column_type, nullable, default) in expected.items():
            column = columns[name]
            assert _type_matches(column["type"], column_type), (
                f"Unexpected type for {table}.{name}."
            )
            assert column["nullable"] is nullable, (
                f"Unexpected nullability for {table}.{name}."
            )
            assert _default_matches(column, default), (
                f"Unexpected default for {table}.{name}."
            )

        primary_key = inspector.get_pk_constraint(table, schema="public")
        assert primary_key["name"] == EXPECTED_PRIMARY_KEYS[table]
        assert primary_key["constrained_columns"] == ["id"]

        unique = {
            (constraint["name"], tuple(constraint["column_names"]))
            for constraint in inspector.get_unique_constraints(
                table, schema="public"
            )
        }
        assert unique == EXPECTED_UNIQUE_CONSTRAINTS[table]

        checks = {
            check["name"]
            for check in inspector.get_check_constraints(
                table, schema="public"
            )
        }
        assert checks == EXPECTED_CHECKS[table]

        foreign_keys = {
            foreign_key["name"]: foreign_key
            for foreign_key in inspector.get_foreign_keys(
                table, schema="public"
            )
        }
        assert set(foreign_keys) == set(EXPECTED_FOREIGN_KEYS[table])
        for name, (constrained, referred) in EXPECTED_FOREIGN_KEYS[
            table
        ].items():
            foreign_key = foreign_keys[name]
            assert foreign_key["constrained_columns"] == constrained
            assert foreign_key["referred_table"] == referred
            assert foreign_key["referred_columns"] == ["id"]
            assert foreign_key["options"].get("ondelete") == "RESTRICT"

        indexes = {
            index["name"]: index
            for index in inspector.get_indexes(table, schema="public")
        }
        assert {
            name: index["column_names"] for name, index in indexes.items()
        } == EXPECTED_INDEXES[table]

    _verify_partial_indexes(inspector)


def _verify_partial_indexes(inspector) -> None:
    documents = {
        index["name"]: index
        for index in inspector.get_indexes("documents", schema="public")
    }
    active_unique = documents["uq_documents_project_source_key"]
    assert active_unique["unique"] is True
    predicate = "".join(
        str(
            active_unique.get("dialect_options", {}).get("postgresql_where")
        ).lower().split()
    )
    assert "is_deleted" in predicate

    chunks = {
        index["name"]: index
        for index in inspector.get_indexes("document_chunks", schema="public")
    }
    pending = chunks["ix_document_chunks_pending"]
    assert "pending" in str(
        pending.get("dialect_options", {}).get("postgresql_where")
    )
