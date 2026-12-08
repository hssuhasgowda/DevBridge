import os
from importlib import import_module
from unittest.mock import Mock

import pytest
from sqlalchemy import URL
from sqlalchemy.exc import SQLAlchemyError

from backend.tests.database_safety import (
    MIGRATION_TEST_DATABASE_NAME,
    UNSAFE_POSTGRES_ENV_VARS,
    build_migration_test_database_url,
    create_migration_test_engine,
    ensure_live_migration_test_database,
    ensure_migration_destructive_permission,
    ensure_migration_test_url,
    require_migration_test_execution,
    run_validated_migration_downgrade,
    validate_migration_object_inventory,
)


@pytest.fixture(autouse=True)
def clean_postgres_environment(monkeypatch):
    """Keep every test independent of the developer's libpq variables."""

    for name in UNSAFE_POSTGRES_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


VALID_URL = (
    "postgresql+psycopg://migration-user:secret-password@localhost:5432/"
    "devbridge_migration_test_db"
)


def test_valid_migration_url_preserves_configured_host_and_database():
    url = build_migration_test_database_url(
        VALID_URL,
        "localhost",
        required=False,
    )

    assert url is not None
    assert url.database == MIGRATION_TEST_DATABASE_NAME
    assert url.host == "localhost"
    assert not url.query


@pytest.mark.parametrize(
    "database_name",
    [
        "devbridge_db",
        "devbridge_test_db",
        "devbridge_integration_test_db",
        "another_database",
    ],
)
def test_migration_url_rejects_non_migration_databases(database_name):
    url = URL.create(
        "postgresql+psycopg",
        username="user",
        password="secret-password",
        host="localhost",
        database=database_name,
    )

    with pytest.raises(RuntimeError, match="database name") as raised:
        ensure_migration_test_url(url, "localhost")

    assert "secret-password" not in str(raised.value)


def test_migration_url_rejects_unexpected_host():
    url = URL.create(
        "postgresql+psycopg",
        username="user",
        password="secret-password",
        host="remote.internal",
        database=MIGRATION_TEST_DATABASE_NAME,
    )

    with pytest.raises(RuntimeError, match="DB_HOST") as raised:
        ensure_migration_test_url(url, "localhost")

    assert "secret-password" not in str(raised.value)


@pytest.mark.parametrize(
    ("parameter", "value"),
    [
        ("dbname", "devbridge_db"),
        ("host", "remote.internal"),
        ("hostaddr", "192.0.2.20"),
        ("service", "development"),
    ],
)
def test_migration_url_rejects_query_overrides_without_exposing_credentials(
    parameter,
    value,
):
    configured_url = (
        "postgresql+psycopg://user:secret-password@localhost:5432/"
        f"devbridge_migration_test_db?{parameter}={value}"
    )

    with pytest.raises(RuntimeError, match="query parameters") as raised:
        build_migration_test_database_url(
            configured_url,
            "localhost",
            required=False,
        )

    assert "secret-password" not in str(raised.value)


def test_missing_optional_configuration_skips():
    assert (
        build_migration_test_database_url(
            None,
            None,
            required=False,
        )
        is None
    )


def test_missing_required_configuration_fails_safely():
    with pytest.raises(RuntimeError, match="required"):
        build_migration_test_database_url(
            None,
            None,
            required=True,
        )


def test_partial_configuration_fails_without_exposing_url():
    with pytest.raises(RuntimeError, match="Both") as raised:
        build_migration_test_database_url(
            VALID_URL,
            None,
            required=False,
        )

    assert "secret-password" not in str(raised.value)


def test_malformed_url_fails_without_echoing_input():
    malformed_url = "secret-password is not a URL"

    with pytest.raises(RuntimeError, match="invalid") as raised:
        build_migration_test_database_url(
            malformed_url,
            "localhost",
            required=False,
        )

    assert malformed_url not in str(raised.value)


def test_invalid_port_url_fails_without_exposing_credentials():
    malformed_url = (
        "postgresql+psycopg://user:secret-password@localhost:notaport/"
        "devbridge_migration_test_db"
    )

    with pytest.raises(RuntimeError, match="invalid") as raised:
        build_migration_test_database_url(
            malformed_url,
            "localhost",
            required=False,
        )

    assert "secret-password" not in str(raised.value)
    assert malformed_url not in str(raised.value)


def test_invalid_target_is_rejected_before_engine_creation(monkeypatch):
    engine_factory = Mock()
    monkeypatch.setattr(
        "backend.tests.database_safety.create_engine",
        engine_factory,
    )
    wrong_database_url = URL.create(
        "postgresql+psycopg",
        host="localhost",
        database="devbridge_db",
    )

    with pytest.raises(RuntimeError, match="database name"):
        create_migration_test_engine(wrong_database_url, "localhost")

    engine_factory.assert_not_called()


def test_required_and_destructive_permissions_are_independent():
    url = build_migration_test_database_url(
        VALID_URL,
        "localhost",
        required=True,
    )
    assert url is not None

    with pytest.raises(RuntimeError, match="ALLOW_MIGRATION_DESTRUCTIVE_TESTS"):
        ensure_migration_destructive_permission(None)

    ensure_migration_destructive_permission("1")


def test_migration_chain_skips_without_explicit_execution_flag(monkeypatch):
    monkeypatch.delenv("DEVBRIDGE_RUN_MIGRATION_TESTS", raising=False)
    monkeypatch.setenv("DEVBRIDGE_MIGRATION_TEST_DATABASE_URL", VALID_URL)
    monkeypatch.setenv("DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS", "1")

    with pytest.raises(pytest.skip.Exception):
        require_migration_test_execution(
            os.environ.get("DEVBRIDGE_RUN_MIGRATION_TESTS")
        )


def test_actual_migration_test_stops_at_execution_gate(monkeypatch):
    monkeypatch.delenv("DEVBRIDGE_RUN_MIGRATION_TESTS", raising=False)
    monkeypatch.setenv("DEVBRIDGE_MIGRATION_TEST_DATABASE_URL", VALID_URL)
    monkeypatch.setenv("DEVBRIDGE_MIGRATION_TEST_DB_HOST", "localhost")
    monkeypatch.setenv("DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS", "1")
    migration_chain = import_module(
        "backend.tests.test_migration_chain"
    )
    build_url = Mock()
    create_engine = Mock()
    monkeypatch.setattr(
        migration_chain,
        "build_migration_test_database_url",
        build_url,
    )
    monkeypatch.setattr(
        migration_chain,
        "create_migration_test_engine",
        create_engine,
    )

    with pytest.raises(pytest.skip.Exception):
        migration_chain.test_migration_chain_upgrade_downgrade_reupgrade()

    build_url.assert_not_called()
    create_engine.assert_not_called()


def test_execution_flag_allows_required_configuration_validation():
    require_migration_test_execution("1")

    with pytest.raises(RuntimeError, match="required"):
        build_migration_test_database_url(
            None,
            None,
            required=True,
        )


def test_missing_destructive_permission_prevents_downgrade():
    operation = Mock()
    database_url = build_migration_test_database_url(
        VALID_URL,
        "localhost",
        required=True,
    )
    assert database_url is not None

    with pytest.raises(RuntimeError, match="ALLOW_MIGRATION_DESTRUCTIVE_TESTS"):
        run_validated_migration_downgrade(
            operation,
            database_url,
            "localhost",
            None,
            Mock(),
        )

    operation.assert_not_called()


def test_invalid_target_prevents_downgrade():
    operation = Mock()
    invalid_url = URL.create(
        "postgresql+psycopg",
        username="user",
        password="secret-password",
        host="wrong-host",
        database=MIGRATION_TEST_DATABASE_NAME,
    )

    with pytest.raises(RuntimeError, match="database host"):
        run_validated_migration_downgrade(
            operation,
            invalid_url,
            "localhost",
            "1",
            Mock(),
        )

    operation.assert_not_called()


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "::1"])
def test_migration_url_accepts_loopback_hosts(host):
    url = URL.create(
        "postgresql+psycopg",
        username="user",
        host=host,
        port=5432,
        database=MIGRATION_TEST_DATABASE_NAME,
    )

    ensure_migration_test_url(url, host)


@pytest.mark.parametrize(
    "host",
    ["remote.internal", "10.0.0.5", "ci-postgres.internal"],
)
def test_migration_url_rejects_matching_non_loopback_host(host):
    url = URL.create(
        "postgresql+psycopg",
        username="user",
        host=host,
        database=MIGRATION_TEST_DATABASE_NAME,
    )

    with pytest.raises(RuntimeError, match="loopback"):
        ensure_migration_test_url(url, host)


def test_matching_remote_migration_host_is_rejected_without_exposing_url():
    configured_url = (
        "postgresql+psycopg://user:secret-password@remote.internal:5432/"
        "devbridge_migration_test_db"
    )

    with pytest.raises(RuntimeError, match="loopback") as raised:
        build_migration_test_database_url(
            configured_url,
            "remote.internal",
            required=True,
        )

    assert "secret-password" not in str(raised.value)


def test_matching_remote_host_prevents_engine_creation_and_downgrade(
    monkeypatch,
):
    engine_factory = Mock()
    monkeypatch.setattr(
        "backend.tests.database_safety.create_engine",
        engine_factory,
    )
    operation = Mock()
    url = URL.create(
        "postgresql+psycopg",
        username="user",
        host="remote.internal",
        database=MIGRATION_TEST_DATABASE_NAME,
    )

    with pytest.raises(RuntimeError, match="loopback"):
        create_migration_test_engine(url, "remote.internal")
    with pytest.raises(RuntimeError, match="loopback"):
        run_validated_migration_downgrade(
            operation,
            url,
            "remote.internal",
            "1",
            Mock(),
        )

    engine_factory.assert_not_called()
    operation.assert_not_called()


def test_loopback_migration_target_still_requires_exact_database_name():
    url = URL.create(
        "postgresql+psycopg",
        username="user",
        host="127.0.0.1",
        database="devbridge_db",
    )

    with pytest.raises(RuntimeError, match="database name"):
        ensure_migration_test_url(url, "127.0.0.1")


def test_live_migration_database_accepts_expected_database():
    connection = Mock()
    connection.engine.url.database = MIGRATION_TEST_DATABASE_NAME
    connection.execute.return_value.scalar_one.return_value = (
        MIGRATION_TEST_DATABASE_NAME
    )

    ensure_live_migration_test_database(connection)

    connection.execute.assert_called_once()


def test_live_migration_database_rejects_unexpected_database():
    connection = Mock()
    connection.engine.url.database = MIGRATION_TEST_DATABASE_NAME
    connection.execute.return_value.scalar_one.return_value = "devbridge_db"

    with pytest.raises(RuntimeError, match="connected database"):
        ensure_live_migration_test_database(connection)


def test_live_migration_database_rejects_url_database_mismatch():
    connection = Mock()
    connection.engine.url.database = "devbridge_test_db"
    connection.execute.return_value.scalar_one.return_value = (
        MIGRATION_TEST_DATABASE_NAME
    )

    with pytest.raises(RuntimeError, match="connected database"):
        ensure_live_migration_test_database(connection)


def test_live_migration_database_error_is_sanitized():
    connection = Mock()
    connection.engine.url.database = MIGRATION_TEST_DATABASE_NAME
    connection.execute.side_effect = SQLAlchemyError(
        "connection failed for secret-password"
    )

    with pytest.raises(RuntimeError) as raised:
        ensure_live_migration_test_database(connection)

    assert "secret-password" not in str(raised.value)


def test_failed_live_database_validation_prevents_downgrade():
    operation = Mock()
    connection = Mock()
    connection.engine.url.database = MIGRATION_TEST_DATABASE_NAME
    connection.execute.return_value.scalar_one.return_value = "devbridge_db"
    database_url = build_migration_test_database_url(
        VALID_URL,
        "localhost",
        required=True,
    )
    assert database_url is not None

    with pytest.raises(RuntimeError, match="connected database"):
        run_validated_migration_downgrade(
            operation,
            database_url,
            "localhost",
            "1",
            connection,
        )

    operation.assert_not_called()


def test_schema_inventory_accepts_postgres_system_schemas_and_expected_head():
    expected_relations = {
        ("public", "table", "projects"),
        ("public", "index", "projects_pkey"),
    }

    validate_migration_object_inventory(
        {
            "public",
            "pg_catalog",
            "information_schema",
            "pg_toast",
            "pg_toast_16384",
            "pg_temp_7",
            "pg_toast_temp_7",
        },
        expected_relations
        | {("pg_catalog", "table", "pg_class")},
        {("pg_catalog", "routine", "current_database")},
        expected_relations,
    )


def test_schema_inventory_rejects_unexpected_non_system_schema():
    with pytest.raises(RuntimeError, match="non-system schemas"):
        validate_migration_object_inventory(
            {"public", "engineering"},
            (),
            (),
            set(),
        )


def test_schema_inventory_does_not_treat_similarly_named_schema_as_system():
    with pytest.raises(RuntimeError, match="non-system schemas"):
        validate_migration_object_inventory(
            {"public", "pg_toast_workspace"},
            (),
            (),
            set(),
        )


@pytest.mark.parametrize(
    "relation",
    [
        ("public", "materialized_view", "cached_results"),
        ("public", "foreign_table", "remote_records"),
        ("public", "view", "extra_view"),
        ("public", "table", "unexpected_table"),
    ],
)
def test_schema_inventory_rejects_unexpected_relations(relation):
    with pytest.raises(RuntimeError, match="relations"):
        validate_migration_object_inventory(
            {"public"},
            {relation},
            (),
            set(),
        )


@pytest.mark.parametrize(
    "object_kind",
    [
        "routine",
        "type",
        "trigger",
        "policy",
        "rule",
        "foreign_server",
        "event_trigger",
        "extension",
        "collation",
        "operator",
        "operator_class",
        "operator_family",
        "conversion",
        "text_search_config",
        "text_search_dictionary",
        "text_search_parser",
        "text_search_template",
    ],
)
def test_schema_inventory_rejects_other_user_defined_objects(object_kind):
    with pytest.raises(RuntimeError, match="user-defined objects"):
        validate_migration_object_inventory(
            {"public"},
            (),
            {("public", object_kind, "unexpected_object")},
            set(),
        )


@pytest.mark.parametrize("value", [None, "", "true", "yes", "0"])
def test_destructive_permission_requires_exact_opt_in(value):
    with pytest.raises(RuntimeError, match="ALLOW_MIGRATION_DESTRUCTIVE_TESTS"):
        ensure_migration_destructive_permission(value)
