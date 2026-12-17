import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    String,
    Text,
    inspect,
    text,
)
from sqlalchemy.engine import Connection

from backend.app.core.config import settings
from backend.tests.database_safety import (
    build_migration_test_database_url,
    create_migration_test_engine,
    ensure_migration_destructive_permission,
    ensure_migration_test_url,
    require_migration_test_execution,
    run_validated_migration_downgrade,
    validate_migration_object_inventory,
)
from backend.tests.document_schema_verification import (
    DOCUMENT_RELATIONS,
    DOCUMENT_SEQUENCES,
    DOCUMENT_TABLES,
    verify_document_tables,
)

pytestmark = pytest.mark.migration

ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = ROOT / "alembic.ini"
HEAD_REVISION = "e7b1c5d93a42"
# The previous head, recognised only as a starting state: a migration
# database left at this revision by an earlier run is reset to base.
PREVIOUS_HEAD_REVISION = "8d937c4a16b1"
PREVIOUS_HEAD_TABLES = {
    "alembic_version",
    "projects",
    "implementation_records",
}
DOCUMENT_HEAD_REVISION = "c4a9e2b7d315"
CONVERSATION_TABLES = {"conversations", "conversation_messages"}
CONVERSATION_SEQUENCES = {"conversation_messages_id_seq"}
CONVERSATION_RELATIONS = {
    ("public", "table", "conversations"),
    ("public", "table", "conversation_messages"),
    ("public", "sequence", "conversation_messages_id_seq"),
    ("public", "index", "conversations_pkey"),
    ("public", "index", "ix_conversations_project_id"),
    ("public", "index", "conversation_messages_pkey"),
    ("public", "index", "uq_conversation_messages_sequence"),
}
EXPECTED_TABLES = (
    PREVIOUS_HEAD_TABLES | set(DOCUMENT_TABLES) | CONVERSATION_TABLES
)
BASE_RELATIONS = {
    ("public", "table", "alembic_version"),
    ("public", "index", "alembic_version_pkc"),
}
PREVIOUS_HEAD_RELATIONS = BASE_RELATIONS | {
    ("public", "table", "projects"),
    ("public", "table", "implementation_records"),
    ("public", "sequence", "projects_id_seq"),
    ("public", "sequence", "implementation_records_id_seq"),
    ("public", "index", "projects_pkey"),
    ("public", "index", "uq_projects_name"),
    ("public", "index", "implementation_records_pkey"),
}
DOCUMENT_HEAD_RELATIONS = PREVIOUS_HEAD_RELATIONS | DOCUMENT_RELATIONS
HEAD_RELATIONS = DOCUMENT_HEAD_RELATIONS | CONVERSATION_RELATIONS


def _column_type_matches(actual, expected) -> bool:
    if expected is BigInteger:
        return isinstance(actual, BigInteger)
    if expected is Text:
        return isinstance(actual, Text)
    if expected is Boolean:
        return isinstance(actual, Boolean)
    if expected is DateTime:
        return isinstance(actual, DateTime) and actual.timezone
    if isinstance(expected, tuple) and expected[0] is String:
        return isinstance(actual, String) and actual.length == expected[1]
    return False


def _verify_columns(connection: Connection) -> None:
    inspector = inspect(connection)
    expected = {
        "projects": {
            "id": (BigInteger, False, "identity"),
            "name": ((String, 150), False, None),
            "description": (Text, True, None),
            "created_at": (DateTime, False, "timestamp"),
            "updated_at": (DateTime, False, "timestamp"),
            "is_deleted": (Boolean, False, "false"),
            "deleted_at": (DateTime, True, None),
            "deleted_by": ((String, 150), True, None),
        },
        "implementation_records": {
            "id": (BigInteger, False, "identity"),
            "project_id": (BigInteger, False, None),
            "title": ((String, 150), False, None),
            "technology": ((String, 50), False, None),
            "module": ((String, 100), False, None),
            "problem": (Text, False, None),
            "solution": (Text, False, None),
            "created_at": (DateTime, False, "timestamp"),
            "updated_at": (DateTime, False, "timestamp"),
            "is_deleted": (Boolean, False, "false"),
            "deleted_at": (DateTime, True, None),
            "deleted_by": ((String, 150), True, None),
        },
    }

    for table_name, columns in expected.items():
        actual_columns = {
            column["name"]: column
            for column in inspector.get_columns(table_name, schema="public")
        }
        assert set(actual_columns) == set(columns), (
            f"Unexpected columns in {table_name}."
        )
        for column_name, (expected_type, nullable, default) in columns.items():
            column = actual_columns[column_name]
            assert _column_type_matches(column["type"], expected_type), (
                f"Unexpected type for {table_name}.{column_name}."
            )
            assert column["nullable"] is nullable, (
                f"Unexpected nullability for {table_name}.{column_name}."
            )
            if default == "identity":
                identity = column.get("identity")
                assert identity is not None and identity.get("always") is True
                assert identity.get("start") == 1
                assert identity.get("increment") == 1
            elif default == "timestamp":
                assert "CURRENT_TIMESTAMP" in str(
                    column["default"]
                ).upper()
            elif default == "false":
                assert str(column["default"]).strip().lower() in {
                    "false",
                    "false::boolean",
                }
            else:
                assert column["default"] is None


def _verify_constraints_and_indexes(connection: Connection) -> None:
    inspector = inspect(connection)

    expected_primary_keys = {
        "projects": ("projects_pkey", ["id"]),
        "implementation_records": (
            "implementation_records_pkey",
            ["id"],
        ),
    }
    for table_name, (name, columns) in expected_primary_keys.items():
        primary_key = inspector.get_pk_constraint(table_name, schema="public")
        assert primary_key["name"] == name
        assert primary_key["constrained_columns"] == columns

    unique_constraints = inspector.get_unique_constraints(
        "projects",
        schema="public",
    )
    assert {
        (constraint["name"], tuple(constraint["column_names"]))
        for constraint in unique_constraints
    } == {("uq_projects_name", ("name",))}

    expected_checks = {
        "projects": {"chk_projects_soft_delete"},
        "implementation_records": {
            "chk_implementation_records_soft_delete"
        },
    }
    for table_name, expected_names in expected_checks.items():
        checks = inspector.get_check_constraints(table_name, schema="public")
        assert {check["name"] for check in checks} == expected_names
        for check in checks:
            expression = "".join(
                str(check["sqltext"]).lower().split()
            )
            assert "is_deleted=false" in expression
            assert "deleted_at" in expression
            assert "deleted_by" in expression

    foreign_keys = inspector.get_foreign_keys(
        "implementation_records",
        schema="public",
    )
    assert len(foreign_keys) == 1
    foreign_key = foreign_keys[0]
    assert foreign_key["name"] == "fk_implementation_records_project"
    assert foreign_key["constrained_columns"] == ["project_id"]
    assert foreign_key["referred_table"] == "projects"
    assert foreign_key["referred_columns"] == ["id"]
    foreign_key_options = foreign_key["options"]
    assert foreign_key_options.get("ondelete") == "RESTRICT"
    assert foreign_key_options.get("onupdate") in (None, "NO ACTION")
    assert foreign_key_options.get("deferrable") in (None, False)
    assert foreign_key_options.get("initially") is None

    expected_indexes = {
        "projects": {
            "uq_projects_name": ["name"],
        },
        "implementation_records": {},
    }
    for table_name, expected_index_columns in expected_indexes.items():
        indexes = inspector.get_indexes(table_name, schema="public")
        assert {
            index["name"]: index["column_names"] for index in indexes
        } == expected_index_columns


def _verify_conversation_tables(connection: Connection) -> None:
    inspector = inspect(connection)
    columns = {
        "conversations": {
            "id", "project_id", "summary", "summarised_through",
            "created_at", "updated_at", "is_deleted", "deleted_at",
        },
        "conversation_messages": {
            "id", "conversation_id", "sequence", "role", "content",
            "details", "created_at",
        },
    }  # fmt: skip
    for table_name, names in columns.items():
        actual = {
            column["name"]
            for column in inspector.get_columns(table_name, schema="public")
        }
        assert actual == names, f"Unexpected columns in {table_name}."
    checks = {
        "conversations": {
            "ck_conversations_soft_delete_state",
            "ck_conversations_summarised_through",
        },
        "conversation_messages": {
            "ck_conversation_messages_role",
            "ck_conversation_messages_sequence",
        },
    }
    for table_name, names in checks.items():
        actual = {
            check["name"]
            for check in inspector.get_check_constraints(
                table_name, schema="public"
            )
        }
        assert actual == names, f"Unexpected checks on {table_name}."
    foreign_keys = {
        (table, fk["name"], fk["referred_table"], fk["options"].get("ondelete"))
        for table in columns
        for fk in inspector.get_foreign_keys(table, schema="public")
    }
    assert foreign_keys == {
        ("conversations", "fk_conversations_project", "projects", "RESTRICT"),
        (
            "conversation_messages",
            "fk_conversation_messages_conversation",
            "conversations",
            "RESTRICT",
        ),
    }
    unique = {
        (constraint["name"], tuple(constraint["column_names"]))
        for constraint in inspector.get_unique_constraints(
            "conversation_messages", schema="public"
        )
    }
    assert unique == {
        ("uq_conversation_messages_sequence", ("conversation_id", "sequence"))
    }


def _verify_head_schema(
    connection: Connection,
    *,
    with_documents: bool = True,
    with_conversations: bool = True,
) -> None:
    inspector = inspect(connection)
    expected_relations = set(PREVIOUS_HEAD_RELATIONS)
    expected_tables = set(PREVIOUS_HEAD_TABLES)
    if with_documents:
        expected_relations |= DOCUMENT_RELATIONS
        expected_tables |= set(DOCUMENT_TABLES)
    if with_conversations:
        expected_relations |= CONVERSATION_RELATIONS
        expected_tables |= CONVERSATION_TABLES
    _verify_database_object_inventory(connection, expected_relations)
    tables = set(inspector.get_table_names(schema="public"))
    assert tables == expected_tables, (
        "Migration schema contains unexpected or missing tables."
    )
    assert inspector.get_view_names(schema="public") == []
    expected_sequences = {
        "projects_id_seq",
        "implementation_records_id_seq",
    }
    if with_documents:
        expected_sequences |= DOCUMENT_SEQUENCES
    if with_conversations:
        expected_sequences |= CONVERSATION_SEQUENCES
    assert set(inspector.get_sequence_names(schema="public")) == (
        expected_sequences
    )

    _verify_columns(connection)
    _verify_constraints_and_indexes(connection)

    projects = connection.execute(
        text("SELECT name, is_deleted FROM public.projects")
    ).all()
    assert len(projects) == 1
    assert projects[0].name == settings.DEFAULT_PROJECT_NAME
    assert projects[0].is_deleted is False

    record_count = connection.execute(
        text("SELECT count(*) FROM public.implementation_records")
    ).scalar_one()
    assert record_count == 0

    if with_documents:
        verify_document_tables(connection)
        for table in DOCUMENT_TABLES:
            row_count = connection.execute(
                text(f"SELECT count(*) FROM public.{table}")  # noqa: S608
            ).scalar_one()
            assert row_count == 0, f"Unexpected rows in {table}."

    if with_conversations:
        _verify_conversation_tables(connection)
        for table in sorted(CONVERSATION_TABLES):
            row_count = connection.execute(
                text(f"SELECT count(*) FROM public.{table}")  # noqa: S608
            ).scalar_one()
            assert row_count == 0, f"Unexpected rows in {table}."


def _verify_base_state(connection: Connection) -> None:
    inspector = inspect(connection)
    _verify_database_object_inventory(
        connection,
        BASE_RELATIONS
        if "alembic_version" in inspector.get_table_names(schema="public")
        else set(),
    )
    tables = set(inspector.get_table_names(schema="public"))
    assert tables in (set(), {"alembic_version"}), (
        "Migration database is not in the recognized base schema state."
    )
    assert inspector.get_view_names(schema="public") == []
    assert inspector.get_sequence_names(schema="public") == []
    revision = MigrationContext.configure(connection).get_current_revision()
    assert revision is None
    if "alembic_version" in tables:
        version_rows = connection.execute(
            text("SELECT version_num FROM public.alembic_version")
        ).all()
        assert version_rows == []


def _verify_head_state(connection: Connection) -> None:
    revision = MigrationContext.configure(connection).get_current_revision()
    assert revision == HEAD_REVISION
    _verify_head_schema(connection)


def _verify_previous_head_state(connection: Connection) -> None:
    revision = MigrationContext.configure(connection).get_current_revision()
    assert revision == PREVIOUS_HEAD_REVISION
    _verify_head_schema(
        connection, with_documents=False, with_conversations=False
    )


def _verify_document_head_state(connection: Connection) -> None:
    revision = MigrationContext.configure(connection).get_current_revision()
    assert revision == DOCUMENT_HEAD_REVISION
    _verify_head_schema(connection, with_conversations=False)


def _run_migration_phase(
    operation,
    target: str,
    config: Config,
    connection: Connection,
    phase: str,
) -> None:
    config.attributes["connection"] = connection
    try:
        operation(config, target)
    except Exception as error:
        pytest.fail(
            f"Migration phase {phase} failed with "
            f"{type(error).__name__}; inspect the migration-test database "
            "state before retrying.",
            pytrace=False,
        )


def _required_flag_enabled(value: str | None) -> bool:
    return value == "1"


def _read_database_object_inventory(
    connection: Connection,
) -> tuple[set[str], set[tuple[str, str, str]], set[tuple[str, str, str]]]:
    inspector = inspect(connection)
    schemas = set(inspector.get_schema_names())
    relation_rows = connection.execute(
        text(
            """
            SELECT namespace.nspname,
                   CASE relation.relkind
                       WHEN 'r' THEN 'table'
                       WHEN 'p' THEN 'partitioned_table'
                       WHEN 'S' THEN 'sequence'
                       WHEN 'v' THEN 'view'
                       WHEN 'm' THEN 'materialized_view'
                       WHEN 'f' THEN 'foreign_table'
                       WHEN 'i' THEN 'index'
                       WHEN 'I' THEN 'partitioned_index'
                   END,
                   relation.relname
            FROM pg_catalog.pg_class AS relation
            JOIN pg_catalog.pg_namespace AS namespace
              ON namespace.oid = relation.relnamespace
            WHERE relation.relkind IN ('r', 'p', 'S', 'v', 'm', 'f', 'i', 'I')
              AND namespace.nspname NOT IN ('pg_catalog', 'information_schema')
              AND namespace.nspname !~ '^pg_toast(_[0-9]+|_temp_[0-9]+)?$'
              AND namespace.nspname !~ '^pg_temp_[0-9]+$'
            """
        )
    ).all()
    relation_objects = {
        (row[0], row[1], row[2])
        for row in relation_rows
    }
    other_rows = connection.execute(
        text(
            """
            SELECT namespace.nspname, 'routine', proc.proname
            FROM pg_catalog.pg_proc AS proc
            JOIN pg_catalog.pg_namespace AS namespace
              ON namespace.oid = proc.pronamespace
            WHERE namespace.nspname NOT IN ('pg_catalog', 'information_schema')
              AND namespace.nspname !~ '^pg_toast(_[0-9]+|_temp_[0-9]+)?$'
              AND namespace.nspname !~ '^pg_temp_[0-9]+$'
            UNION ALL
            SELECT namespace.nspname, 'type', pg_type_row.typname
            FROM pg_catalog.pg_type AS pg_type_row
            JOIN pg_catalog.pg_namespace AS namespace
              ON namespace.oid = pg_type_row.typnamespace
            WHERE (
                    (
                        pg_type_row.typtype <> 'c'
                        AND pg_type_row.typelem = 0
                    )
                    OR (
                        pg_type_row.typtype = 'c'
                        AND EXISTS (
                            SELECT 1
                            FROM pg_catalog.pg_class AS composite_relation
                            WHERE composite_relation.oid = pg_type_row.typrelid
                              AND composite_relation.relkind = 'c'
                        )
                    )
                  )
              AND namespace.nspname NOT IN ('pg_catalog', 'information_schema')
              AND namespace.nspname !~ '^pg_toast(_[0-9]+|_temp_[0-9]+)?$'
              AND namespace.nspname !~ '^pg_temp_[0-9]+$'
            UNION ALL
            SELECT namespace.nspname, 'trigger', trg.tgname
            FROM pg_catalog.pg_trigger AS trg
            JOIN pg_catalog.pg_class AS relation
              ON relation.oid = trg.tgrelid
            JOIN pg_catalog.pg_namespace AS namespace
              ON namespace.oid = relation.relnamespace
            WHERE NOT trg.tgisinternal
              AND namespace.nspname NOT IN ('pg_catalog', 'information_schema')
              AND namespace.nspname !~ '^pg_toast(_[0-9]+|_temp_[0-9]+)?$'
              AND namespace.nspname !~ '^pg_temp_[0-9]+$'
            UNION ALL
            SELECT namespace.nspname, 'policy', policy_row.polname
            FROM pg_catalog.pg_policy AS policy_row
            JOIN pg_catalog.pg_class AS relation
              ON relation.oid = policy_row.polrelid
            JOIN pg_catalog.pg_namespace AS namespace
              ON namespace.oid = relation.relnamespace
            WHERE namespace.nspname NOT IN ('pg_catalog', 'information_schema')
              AND namespace.nspname !~ '^pg_toast(_[0-9]+|_temp_[0-9]+)?$'
              AND namespace.nspname !~ '^pg_temp_[0-9]+$'
            UNION ALL
            SELECT namespace.nspname, 'rule', rewrite_rule.rulename
            FROM pg_catalog.pg_rewrite AS rewrite_rule
            JOIN pg_catalog.pg_class AS relation
              ON relation.oid = rewrite_rule.ev_class
            JOIN pg_catalog.pg_namespace AS namespace
              ON namespace.oid = relation.relnamespace
            WHERE rewrite_rule.rulename <> '_RETURN'
              AND namespace.nspname NOT IN ('pg_catalog', 'information_schema')
              AND namespace.nspname !~ '^pg_toast(_[0-9]+|_temp_[0-9]+)?$'
              AND namespace.nspname !~ '^pg_temp_[0-9]+$'
            UNION ALL
            SELECT namespace.nspname, 'collation', collation_row.collname
            FROM pg_catalog.pg_collation AS collation_row
            JOIN pg_catalog.pg_namespace AS namespace
              ON namespace.oid = collation_row.collnamespace
            WHERE namespace.nspname NOT IN ('pg_catalog', 'information_schema')
            UNION ALL
            SELECT namespace.nspname, 'operator', operator_row.oprname
            FROM pg_catalog.pg_operator AS operator_row
            JOIN pg_catalog.pg_namespace AS namespace
              ON namespace.oid = operator_row.oprnamespace
            WHERE namespace.nspname NOT IN ('pg_catalog', 'information_schema')
            UNION ALL
            SELECT namespace.nspname, 'operator_class', operator_class.opcname
            FROM pg_catalog.pg_opclass AS operator_class
            JOIN pg_catalog.pg_namespace AS namespace
              ON namespace.oid = operator_class.opcnamespace
            WHERE namespace.nspname NOT IN ('pg_catalog', 'information_schema')
            UNION ALL
            SELECT namespace.nspname, 'operator_family', operator_family.opfname
            FROM pg_catalog.pg_opfamily AS operator_family
            JOIN pg_catalog.pg_namespace AS namespace
              ON namespace.oid = operator_family.opfnamespace
            WHERE namespace.nspname NOT IN ('pg_catalog', 'information_schema')
            UNION ALL
            SELECT namespace.nspname, 'conversion', conversion.conname
            FROM pg_catalog.pg_conversion AS conversion
            JOIN pg_catalog.pg_namespace AS namespace
              ON namespace.oid = conversion.connamespace
            WHERE namespace.nspname NOT IN ('pg_catalog', 'information_schema')
            UNION ALL
            SELECT namespace.nspname, 'text_search_config', ts_config.cfgname
            FROM pg_catalog.pg_ts_config AS ts_config
            JOIN pg_catalog.pg_namespace AS namespace
              ON namespace.oid = ts_config.cfgnamespace
            WHERE namespace.nspname NOT IN ('pg_catalog', 'information_schema')
            UNION ALL
            SELECT namespace.nspname, 'text_search_dictionary', dictionary.dictname
            FROM pg_catalog.pg_ts_dict AS dictionary
            JOIN pg_catalog.pg_namespace AS namespace
              ON namespace.oid = dictionary.dictnamespace
            WHERE namespace.nspname NOT IN ('pg_catalog', 'information_schema')
            UNION ALL
            SELECT namespace.nspname, 'text_search_parser', parser.prsname
            FROM pg_catalog.pg_ts_parser AS parser
            JOIN pg_catalog.pg_namespace AS namespace
              ON namespace.oid = parser.prsnamespace
            WHERE namespace.nspname NOT IN ('pg_catalog', 'information_schema')
            UNION ALL
            SELECT namespace.nspname, 'text_search_template', template.tmplname
            FROM pg_catalog.pg_ts_template AS template
            JOIN pg_catalog.pg_namespace AS namespace
              ON namespace.oid = template.tmplnamespace
            WHERE namespace.nspname NOT IN ('pg_catalog', 'information_schema')
            UNION ALL
            SELECT ''::text, 'foreign_server', server_row.srvname
            FROM pg_catalog.pg_foreign_server AS server_row
            UNION ALL
            SELECT ''::text, 'event_trigger', event_trigger_row.evtname
            FROM pg_catalog.pg_event_trigger AS event_trigger_row
            UNION ALL
            SELECT ''::text, 'extension', installed_extension.extname
            FROM pg_catalog.pg_extension AS installed_extension
            WHERE installed_extension.extname <> 'plpgsql'
            """
        )
    ).all()
    other_objects = {
        (row[0], row[1], row[2])
        for row in other_rows
    }
    return schemas, relation_objects, other_objects


def _verify_database_object_inventory(
    connection: Connection,
    expected_relations: set[tuple[str, str, str]],
) -> None:
    schemas, relations, other_objects = _read_database_object_inventory(
        connection
    )
    validate_migration_object_inventory(
        schemas,
        relations,
        other_objects,
        expected_relations,
    )


def _run_downgrade(
    config: Config,
    connection: Connection,
    database_url,
    permitted_host: str | None,
    destructive_permission: str | None,
    phase: str,
) -> None:
    run_validated_migration_downgrade(
        _run_migration_phase,
        database_url,
        permitted_host,
        destructive_permission,
        connection,
        command.downgrade,
        "base",
        config,
        connection,
        phase,
    )


def test_migration_chain_upgrade_downgrade_reupgrade():
    require_migration_test_execution(
        os.environ.get("DEVBRIDGE_RUN_MIGRATION_TESTS")
    )

    required = _required_flag_enabled(
        os.environ.get("DEVBRIDGE_REQUIRE_MIGRATION_TESTS")
    )
    database_url = build_migration_test_database_url(
        os.environ.get("DEVBRIDGE_MIGRATION_TEST_DATABASE_URL"),
        os.environ.get("DEVBRIDGE_MIGRATION_TEST_DB_HOST"),
        required=required,
    )
    if database_url is None:
        pytest.skip(
            "Migration-test database is not configured; no connection "
            "was attempted."
        )

    ensure_migration_destructive_permission(
        os.environ.get("DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS")
    )
    permitted_host = os.environ.get("DEVBRIDGE_MIGRATION_TEST_DB_HOST")
    ensure_migration_test_url(database_url, permitted_host)

    engine = create_migration_test_engine(database_url, permitted_host)
    config = Config(str(ALEMBIC_INI))
    try:
        ensure_migration_test_url(database_url, permitted_host)
        try:
            connection = engine.connect()
        except Exception as error:
            pytest.fail(
                "Could not connect to the validated migration-test target "
                f"({type(error).__name__}); verify its availability and "
                "provisioning.",
                pytrace=False,
            )

        with connection:
            revision = MigrationContext.configure(
                connection
            ).get_current_revision()

            if revision is None:
                _verify_base_state(connection)
                connection.commit()
            elif revision in (
                HEAD_REVISION,
                DOCUMENT_HEAD_REVISION,
                PREVIOUS_HEAD_REVISION,
            ):
                if revision == HEAD_REVISION:
                    _verify_head_state(connection)
                elif revision == DOCUMENT_HEAD_REVISION:
                    _verify_document_head_state(connection)
                else:
                    _verify_previous_head_state(connection)
                connection.commit()
                _run_downgrade(
                    config,
                    connection,
                    database_url,
                    permitted_host,
                    os.environ.get(
                        "DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS"
                    ),
                    "initial-safe-reset-to-base",
                )
                _verify_base_state(connection)
                connection.commit()
            else:
                pytest.fail(
                    "Migration database has an unrecognized Alembic "
                    "revision; no migration was attempted."
                )

            _run_migration_phase(
                command.upgrade,
                "head",
                config,
                connection,
                "upgrade-to-head",
            )
            ensure_migration_test_url(database_url, permitted_host)
            _verify_head_state(connection)
            connection.commit()
            _run_downgrade(
                config,
                connection,
                database_url,
                permitted_host,
                os.environ.get(
                    "DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS"
                ),
                "downgrade-to-base",
            )
            _verify_base_state(connection)
            connection.commit()

            _run_migration_phase(
                command.upgrade,
                "head",
                config,
                connection,
                "re-upgrade-to-head",
            )
            _verify_head_state(connection)
            connection.commit()
    finally:
        engine.dispose()
