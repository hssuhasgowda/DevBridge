import os
from unittest.mock import MagicMock, Mock

import pytest
from sqlalchemy import URL, event
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import QueuePool

from backend.tests.database_safety import (
    INTEGRATION_TEST_DATABASE_NAME,
    MIGRATION_TEST_DATABASE_NAME,
    TEST_DATABASE_HOST,
    TEST_DATABASE_NAME,
    UNSAFE_POSTGRES_ENV_VARS,
    build_integration_test_database_url,
    build_test_database_url,
    create_integration_test_engine,
    create_migration_test_engine,
    create_test_schema,
    drop_test_schema,
    ensure_integration_test_database_target,
    ensure_integration_test_url,
    ensure_integration_tests_may_skip,
    ensure_live_integration_test_database,
    ensure_live_test_database,
    ensure_new_integration_connection,
    ensure_no_postgres_routing_environment,
    ensure_projects_name_unique_constraint,
    ensure_test_database_target,
    ensure_unique_violation,
    verify_integration_engine,
)


@pytest.fixture(autouse=True)
def clean_postgres_environment(monkeypatch):
    """Keep every test independent of the developer's libpq variables."""

    for name in UNSAFE_POSTGRES_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def test_test_database_url_preserves_configured_host_and_changes_only_name(
    monkeypatch,
):
    configured_host = "configured-test-db.internal"
    configured_url = URL.create(
        drivername="postgresql+psycopg",
        username="test-user",
        password="test-password",
        host=configured_host,
        port=5432,
        database="configured-database",
    )

    test_url = build_test_database_url(configured_url)

    assert test_url.database == TEST_DATABASE_NAME
    assert test_url.host == configured_url.host
    assert test_url.port == configured_url.port
    assert test_url.username == configured_url.username
    assert test_url.password == configured_url.password
    monkeypatch.setattr(
        "backend.tests.database_safety.TEST_DATABASE_HOST",
        configured_host,
    )
    # A matching but non-loopback host is rejected: the URL helper preserves
    # the configured host, and the guard decides whether it is safe.
    with pytest.raises(RuntimeError, match="loopback"):
        ensure_test_database_target(test_url.database, test_url.host)


def test_guard_accepts_dedicated_test_database_and_configured_host(monkeypatch):
    # Control the expected host explicitly; never depend on the developer's
    # exported DEVBRIDGE_TEST_DB_HOST.
    monkeypatch.setattr(
        "backend.tests.database_safety.TEST_DATABASE_HOST",
        "localhost",
    )

    ensure_test_database_target(TEST_DATABASE_NAME, "localhost")

    with pytest.raises(RuntimeError, match="devbridge_test_db"):
        ensure_test_database_target("devbridge_db", "localhost")


def test_guard_rejects_mismatched_configured_database_host(monkeypatch):
    monkeypatch.setattr(
        "backend.tests.database_safety.TEST_DATABASE_HOST",
        "localhost",
    )

    with pytest.raises(RuntimeError, match="DEVBRIDGE_TEST_DB_HOST"):
        ensure_test_database_target(
            TEST_DATABASE_NAME,
            "db-configured-remote.internal",
        )


def test_guard_rejects_missing_database_name():
    with pytest.raises(RuntimeError, match="devbridge_test_db"):
        ensure_test_database_target(None, TEST_DATABASE_HOST)


def test_guard_rejects_missing_host():
    with pytest.raises(RuntimeError, match="DEVBRIDGE_TEST_DB_HOST"):
        ensure_test_database_target(TEST_DATABASE_NAME, None)


def test_guard_rejects_unconfigured_remote_host(monkeypatch):
    monkeypatch.setattr(
        "backend.tests.database_safety.TEST_DATABASE_HOST",
        "localhost",
    )
    with pytest.raises(RuntimeError, match="DEVBRIDGE_TEST_DB_HOST"):
        ensure_test_database_target(
            TEST_DATABASE_NAME,
            "unexpected.remote.example",
        )


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "::1"])
def test_ordinary_guard_accepts_loopback_hosts(monkeypatch, host):
    monkeypatch.setattr(
        "backend.tests.database_safety.TEST_DATABASE_HOST",
        host,
    )

    ensure_test_database_target(TEST_DATABASE_NAME, host)


def test_ordinary_guard_rejects_matching_non_loopback_host(monkeypatch):
    monkeypatch.setattr(
        "backend.tests.database_safety.TEST_DATABASE_HOST",
        "ci-postgres.internal",
    )

    with pytest.raises(RuntimeError, match="loopback"):
        ensure_test_database_target(
            TEST_DATABASE_NAME,
            "ci-postgres.internal",
        )


def test_non_test_database_is_rejected_before_create_all():
    engine = Mock()
    engine.url.database = TEST_DATABASE_NAME
    engine.url.host = "unexpected.remote.example"
    metadata = Mock()

    with pytest.raises(RuntimeError, match="DEVBRIDGE_TEST_DB_HOST"):
        create_test_schema(engine, metadata)

    metadata.create_all.assert_not_called()


def test_non_test_database_is_rejected_before_drop_all():
    engine = Mock()
    engine.url.database = "devbridge_migration_test_db"
    engine.url.host = TEST_DATABASE_HOST
    metadata = Mock()

    with pytest.raises(RuntimeError, match="devbridge_test_db"):
        drop_test_schema(engine, metadata)

    metadata.drop_all.assert_not_called()


def make_schema_engine(
    actual_database,
    host="localhost",
    database=TEST_DATABASE_NAME,
):
    """Mock engine whose begin() yields a connection reporting ``actual_database``."""

    connection = make_live_connection(actual_database, url_database=database)
    engine = MagicMock()
    engine.url.database = database
    engine.url.host = host
    engine.begin.return_value.__enter__.return_value = connection
    engine.begin.return_value.__exit__.return_value = False
    connection.engine = engine
    return engine, connection


def test_live_test_database_identity_is_accepted():
    _, connection = make_schema_engine(TEST_DATABASE_NAME)

    ensure_live_test_database(connection)

    connection.execute.assert_called_once()


@pytest.mark.parametrize(
    "actual_database",
    [
        "devbridge_db",
        "devbridge_integration_test_db",
        "devbridge_migration_test_db",
        "unrelated_database",
        None,
    ],
)
def test_live_test_database_identity_mismatch_is_rejected(actual_database):
    _, connection = make_schema_engine(actual_database)

    with pytest.raises(RuntimeError, match="does not match"):
        ensure_live_test_database(connection)


def test_live_test_database_url_mismatch_is_rejected():
    _, connection = make_schema_engine(
        TEST_DATABASE_NAME,
        database="devbridge_db",
    )

    with pytest.raises(RuntimeError, match="does not match"):
        ensure_live_test_database(connection)


def test_live_test_database_error_is_sanitized():
    _, connection = make_schema_engine(TEST_DATABASE_NAME)
    connection.execute.side_effect = SQLAlchemyError("password=secret-password")

    with pytest.raises(RuntimeError, match="SQLAlchemyError") as raised:
        ensure_live_test_database(connection)

    assert "secret-password" not in str(raised.value)


@pytest.mark.parametrize(
    ("operation", "method"),
    [(create_test_schema, "create_all"), (drop_test_schema, "drop_all")],
)
def test_identity_is_verified_before_schema_operation_on_same_connection(
    monkeypatch,
    operation,
    method,
):
    monkeypatch.setattr(
        "backend.tests.database_safety.TEST_DATABASE_HOST",
        "localhost",
    )
    engine, connection = make_schema_engine(TEST_DATABASE_NAME)
    metadata = Mock()
    sequence = Mock()
    sequence.attach_mock(connection.execute, "identity_check")
    sequence.attach_mock(getattr(metadata, method), method)

    operation(engine, metadata)

    assert [
        call[0]
        for call in sequence.mock_calls
        if call[0] in {"identity_check", method}
    ] == ["identity_check", method]
    getattr(metadata, method).assert_called_once_with(bind=connection)


@pytest.mark.parametrize(
    ("operation", "method"),
    [(create_test_schema, "create_all"), (drop_test_schema, "drop_all")],
)
@pytest.mark.parametrize(
    "actual_database",
    ["devbridge_db", "devbridge_migration_test_db", "devbridge_integration_test_db"],
)
def test_wrong_live_database_aborts_schema_operation(
    monkeypatch,
    operation,
    method,
    actual_database,
):
    monkeypatch.setattr(
        "backend.tests.database_safety.TEST_DATABASE_HOST",
        "localhost",
    )
    engine, _ = make_schema_engine(actual_database)
    metadata = Mock()

    with pytest.raises(RuntimeError, match="does not match"):
        operation(engine, metadata)

    getattr(metadata, method).assert_not_called()


@pytest.mark.parametrize(
    ("operation", "method"),
    [(create_test_schema, "create_all"), (drop_test_schema, "drop_all")],
)
def test_remote_host_aborts_schema_operation_before_any_connection(
    monkeypatch,
    operation,
    method,
):
    monkeypatch.setattr(
        "backend.tests.database_safety.TEST_DATABASE_HOST",
        "ci-postgres.internal",
    )
    engine, _ = make_schema_engine(
        TEST_DATABASE_NAME,
        host="ci-postgres.internal",
    )
    metadata = Mock()

    with pytest.raises(RuntimeError, match="loopback"):
        operation(engine, metadata)

    engine.begin.assert_not_called()
    getattr(metadata, method).assert_not_called()


@pytest.mark.parametrize(
    ("operation", "method"),
    [(create_test_schema, "create_all"), (drop_test_schema, "drop_all")],
)
def test_wrong_url_database_aborts_schema_operation_before_any_connection(
    monkeypatch,
    operation,
    method,
):
    monkeypatch.setattr(
        "backend.tests.database_safety.TEST_DATABASE_HOST",
        "localhost",
    )
    engine, _ = make_schema_engine(
        TEST_DATABASE_NAME,
        database="devbridge_db",
    )
    metadata = Mock()

    with pytest.raises(RuntimeError, match="devbridge_test_db"):
        operation(engine, metadata)

    engine.begin.assert_not_called()
    getattr(metadata, method).assert_not_called()


ENVIRONMENT_VALUES = ["secret-routing-value", ""]
INTEGRATION_ENGINE_URL = URL.create(
    drivername="postgresql+psycopg",
    username="user",
    password="password",
    host="localhost",
    port=5432,
    database=INTEGRATION_TEST_DATABASE_NAME,
)
MIGRATION_ENGINE_URL = URL.create(
    drivername="postgresql+psycopg",
    username="user",
    password="password",
    host="localhost",
    port=5432,
    database=MIGRATION_TEST_DATABASE_NAME,
)


def test_unsafe_postgres_environment_variable_list_is_exact():
    assert set(UNSAFE_POSTGRES_ENV_VARS) == {
        "PGHOSTADDR",
        "PGSERVICE",
        "PGSERVICEFILE",
        "PGSYSCONFDIR",
        "PGOPTIONS",
        "PGHOST",
    }


def test_clean_postgres_environment_is_accepted():
    ensure_no_postgres_routing_environment()


@pytest.mark.parametrize("value", ENVIRONMENT_VALUES)
@pytest.mark.parametrize("variable", UNSAFE_POSTGRES_ENV_VARS)
def test_unsafe_postgres_variable_is_rejected_by_name_only(
    monkeypatch,
    variable,
    value,
):
    monkeypatch.setenv(variable, value)

    with pytest.raises(RuntimeError, match=variable) as raised:
        ensure_no_postgres_routing_environment()

    if value:
        assert value not in str(raised.value)
    assert os.environ[variable] == value


def test_every_present_unsafe_variable_is_named(monkeypatch):
    monkeypatch.setenv("PGHOST", "secret-routing-value")
    monkeypatch.setenv("PGOPTIONS", "")

    with pytest.raises(RuntimeError) as raised:
        ensure_no_postgres_routing_environment()

    assert "PGHOST" in str(raised.value)
    assert "PGOPTIONS" in str(raised.value)
    assert "secret-routing-value" not in str(raised.value)


def test_environment_check_does_not_modify_the_given_mapping():
    environ = {"PGSERVICE": "", "UNRELATED": "kept"}
    before = dict(environ)

    with pytest.raises(RuntimeError, match="PGSERVICE"):
        ensure_no_postgres_routing_environment(environ)

    assert environ == before


@pytest.mark.parametrize("value", ENVIRONMENT_VALUES)
@pytest.mark.parametrize("variable", UNSAFE_POSTGRES_ENV_VARS)
@pytest.mark.parametrize(
    ("operation", "method"),
    [(create_test_schema, "create_all"), (drop_test_schema, "drop_all")],
)
def test_unsafe_postgres_variable_blocks_ordinary_schema_operations(
    monkeypatch,
    operation,
    method,
    variable,
    value,
):
    monkeypatch.setattr(
        "backend.tests.database_safety.TEST_DATABASE_HOST",
        "localhost",
    )
    monkeypatch.setenv(variable, value)
    engine, _ = make_schema_engine(TEST_DATABASE_NAME)
    metadata = Mock()

    with pytest.raises(RuntimeError, match=variable) as raised:
        operation(engine, metadata)

    if value:
        assert value not in str(raised.value)
    engine.begin.assert_not_called()
    getattr(metadata, method).assert_not_called()


@pytest.mark.parametrize("value", ENVIRONMENT_VALUES)
@pytest.mark.parametrize("variable", UNSAFE_POSTGRES_ENV_VARS)
def test_unsafe_postgres_variable_blocks_integration_engine_creation(
    monkeypatch,
    variable,
    value,
):
    engine_factory = Mock()
    listener_registration = Mock()
    monkeypatch.setattr(
        "backend.tests.database_safety.create_engine",
        engine_factory,
    )
    monkeypatch.setattr(
        "backend.tests.database_safety.event.listen",
        listener_registration,
    )
    monkeypatch.setenv(variable, value)

    with pytest.raises(RuntimeError, match=variable) as raised:
        create_integration_test_engine(INTEGRATION_ENGINE_URL, "localhost")

    if value:
        assert value not in str(raised.value)
    engine_factory.assert_not_called()
    listener_registration.assert_not_called()


@pytest.mark.parametrize("value", ENVIRONMENT_VALUES)
@pytest.mark.parametrize("variable", UNSAFE_POSTGRES_ENV_VARS)
def test_unsafe_postgres_variable_blocks_migration_engine_creation(
    monkeypatch,
    variable,
    value,
):
    engine_factory = Mock()
    monkeypatch.setattr(
        "backend.tests.database_safety.create_engine",
        engine_factory,
    )
    monkeypatch.setenv(variable, value)

    with pytest.raises(RuntimeError, match=variable) as raised:
        create_migration_test_engine(MIGRATION_ENGINE_URL, "localhost")

    if value:
        assert value not in str(raised.value)
    engine_factory.assert_not_called()


def test_engines_are_still_created_when_environment_is_clean(monkeypatch):
    engine_factory = Mock()
    listener_registration = Mock()
    monkeypatch.setattr(
        "backend.tests.database_safety.create_engine",
        engine_factory,
    )
    monkeypatch.setattr(
        "backend.tests.database_safety.event.listen",
        listener_registration,
    )

    migration_engine = create_migration_test_engine(
        MIGRATION_ENGINE_URL,
        "localhost",
    )
    integration_engine = create_integration_test_engine(
        INTEGRATION_ENGINE_URL,
        "localhost",
    )

    assert migration_engine is engine_factory.return_value
    assert integration_engine is engine_factory.return_value
    assert engine_factory.call_count == 2
    listener_registration.assert_called_once_with(
        engine_factory.return_value,
        "connect",
        ensure_new_integration_connection,
    )


def test_integration_url_requires_exact_database_and_permitted_host():
    url = build_integration_test_database_url(
        "postgresql+psycopg://user:password@localhost:5432/"
        "devbridge_integration_test_db",
        "localhost",
    )

    assert url.database == INTEGRATION_TEST_DATABASE_NAME
    assert url.host == "localhost"
    assert not url.query
    assert url.username == "user"
    assert url.password == "password"


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "::1"])
def test_integration_database_accepts_loopback_hosts(host):
    url = URL.create(
        drivername="postgresql+psycopg",
        username="user",
        password="password",
        host=host,
        port=5432,
        database=INTEGRATION_TEST_DATABASE_NAME,
    )

    ensure_integration_test_url(url, host)


def test_integration_database_rejects_matching_non_loopback_host():
    ci_host = "ci-postgres.internal"

    with pytest.raises(RuntimeError, match="loopback") as raised:
        build_integration_test_database_url(
            "postgresql+psycopg://user:secret-password@ci-postgres.internal:5432/"
            "devbridge_integration_test_db",
            ci_host,
        )

    assert "secret-password" not in str(raised.value)


def make_live_connection(
    database_name,
    url_database=INTEGRATION_TEST_DATABASE_NAME,
):
    connection = Mock()
    connection.engine.url.database = url_database
    connection.execute.return_value.scalar_one.return_value = database_name
    return connection


def make_engine(connection):
    engine = MagicMock()
    engine.connect.return_value.__enter__.return_value = connection
    engine.connect.return_value.__exit__.return_value = False
    return engine


def test_live_integration_identity_accepts_exact_database():
    ensure_live_integration_test_database(
        make_live_connection(INTEGRATION_TEST_DATABASE_NAME)
    )


@pytest.mark.parametrize(
    "actual_database",
    ["devbridge_db", "devbridge_test_db", "devbridge_migration_test_db", None],
)
def test_live_integration_identity_rejects_wrong_database(actual_database):
    with pytest.raises(RuntimeError, match="does not match"):
        ensure_live_integration_test_database(
            make_live_connection(actual_database)
        )


def test_live_integration_identity_rejects_url_mismatch():
    with pytest.raises(RuntimeError, match="does not match"):
        ensure_live_integration_test_database(
            make_live_connection(
                INTEGRATION_TEST_DATABASE_NAME,
                url_database="devbridge_db",
            )
        )


def test_live_integration_identity_error_is_sanitized():
    connection = Mock()
    connection.engine.url.database = INTEGRATION_TEST_DATABASE_NAME
    connection.execute.side_effect = SQLAlchemyError("password=secret-password")

    with pytest.raises(RuntimeError, match="SQLAlchemyError") as raised:
        ensure_live_integration_test_database(connection)

    assert "secret-password" not in str(raised.value)


def test_verify_integration_engine_accepts_exact_database_without_dispose():
    engine = make_engine(make_live_connection(INTEGRATION_TEST_DATABASE_NAME))

    verify_integration_engine(engine)

    engine.dispose.assert_not_called()


def test_verify_integration_engine_disposes_on_identity_mismatch():
    engine = make_engine(make_live_connection("devbridge_db"))

    with pytest.raises(RuntimeError, match="does not match"):
        verify_integration_engine(engine)

    engine.dispose.assert_called_once_with()


def test_verify_integration_engine_disposes_and_sanitizes_connect_failure():
    engine = Mock()
    engine.connect.side_effect = SQLAlchemyError("password=secret-password")

    with pytest.raises(RuntimeError, match="SQLAlchemyError") as raised:
        verify_integration_engine(engine)

    assert "secret-password" not in str(raised.value)
    engine.dispose.assert_called_once_with()


def test_projects_unique_constraint_is_accepted_when_present():
    inspector = Mock()
    inspector.get_unique_constraints.return_value = [
        {"name": "uq_projects_name", "column_names": ["name"]}
    ]

    ensure_projects_name_unique_constraint(inspector)

    inspector.get_unique_constraints.assert_called_once_with("projects")


@pytest.mark.parametrize(
    "constraints",
    [
        [],
        [{"name": "other_name", "column_names": ["name"]}],
        [{"name": "uq_projects_name", "column_names": ["description"]}],
        [{"name": "uq_projects_name", "column_names": ["name", "id"]}],
    ],
)
def test_missing_projects_unique_constraint_fails_before_any_write(constraints):
    inspector = Mock()
    inspector.get_unique_constraints.return_value = constraints

    with pytest.raises(RuntimeError, match="uq_projects_name"):
        ensure_projects_name_unique_constraint(inspector)


def make_database_error(sqlstate, constraint_name):
    original = Mock()
    original.sqlstate = sqlstate
    original.diag.constraint_name = constraint_name
    error = Mock()
    error.orig = original
    return error


def test_expected_unique_violation_is_accepted():
    ensure_unique_violation(
        make_database_error("23505", "uq_projects_name"),
        "uq_projects_name",
    )


@pytest.mark.parametrize(
    ("sqlstate", "constraint_name"),
    [
        ("23503", "uq_projects_name"),
        ("23505", "some_other_unique"),
        ("23502", None),
        (None, None),
    ],
)
def test_unrelated_integrity_error_is_not_accepted(sqlstate, constraint_name):
    with pytest.raises(AssertionError, match="uq_projects_name"):
        ensure_unique_violation(
            make_database_error(sqlstate, constraint_name),
            "uq_projects_name",
        )


VALID_INTEGRATION_URL = (
    "postgresql+psycopg://user:password@localhost:5432/"
    "devbridge_integration_test_db"
)


def start_configured_fixture(monkeypatch, engine):
    from backend.tests import conftest

    monkeypatch.setenv(
        "DEVBRIDGE_INTEGRATION_TEST_DATABASE_URL",
        VALID_INTEGRATION_URL,
    )
    monkeypatch.setenv("DEVBRIDGE_INTEGRATION_TEST_DB_HOST", "localhost")
    monkeypatch.setattr(
        conftest,
        "create_integration_test_engine",
        Mock(return_value=engine),
    )
    return conftest.integration_session_factory.__wrapped__()


def test_integration_fixture_refuses_wrong_live_database(monkeypatch):
    engine = make_engine(make_live_connection("devbridge_test_db"))
    fixture_generator = start_configured_fixture(monkeypatch, engine)

    with pytest.raises(RuntimeError, match="does not match"):
        next(fixture_generator)

    engine.dispose.assert_called_once_with()


def test_integration_fixture_yields_session_factory_for_correct_database(
    monkeypatch,
):
    engine = make_engine(make_live_connection(INTEGRATION_TEST_DATABASE_NAME))
    fixture_generator = start_configured_fixture(monkeypatch, engine)

    open_session = next(fixture_generator)

    assert callable(open_session)
    fixture_generator.close()
    engine.dispose.assert_called_once_with()


@pytest.mark.parametrize(
    ("database_name", "database_host", "permitted_host"),
    [
        (None, "localhost", "localhost"),
        ("devbridge_db", "localhost", "localhost"),
        (INTEGRATION_TEST_DATABASE_NAME, None, "localhost"),
        (INTEGRATION_TEST_DATABASE_NAME, "remote.internal", "localhost"),
        (INTEGRATION_TEST_DATABASE_NAME, "localhost", None),
    ],
)
def test_integration_target_guard_rejects_unverified_targets(
    database_name,
    database_host,
    permitted_host,
):
    with pytest.raises(RuntimeError):
        ensure_integration_test_database_target(
            database_name,
            database_host,
            permitted_host,
        )


def test_integration_engine_is_not_created_for_mismatched_host(monkeypatch):
    engine_factory = Mock()
    monkeypatch.setattr(
        "backend.tests.database_safety.create_engine",
        engine_factory,
    )
    url = URL.create(
        drivername="postgresql+psycopg",
        host="unexpected.remote.example",
        database=INTEGRATION_TEST_DATABASE_NAME,
    )

    with pytest.raises(RuntimeError, match="DB_HOST"):
        create_integration_test_engine(url, "localhost")

    engine_factory.assert_not_called()


def test_integration_url_rejects_wrong_database_before_engine_creation(
    monkeypatch,
):
    engine_factory = Mock()
    monkeypatch.setattr(
        "backend.tests.database_safety.create_engine",
        engine_factory,
    )
    with pytest.raises(RuntimeError, match="devbridge_integration_test_db"):
        build_integration_test_database_url(
            "postgresql+psycopg://user:password@localhost:5432/devbridge_db",
            "localhost",
        )

    engine_factory.assert_not_called()


@pytest.mark.parametrize(
    ("parameter", "value"),
    [
        ("dbname", "devbridge_db"),
        ("host", "unexpected.internal"),
        ("hostaddr", "192.0.2.10"),
        ("service", "development"),
    ],
)
def test_integration_url_rejects_query_parameters_without_exposing_credentials(
    parameter: str,
    value: str,
    monkeypatch,
):
    engine_factory = Mock()
    monkeypatch.setattr(
        "backend.tests.database_safety.create_engine",
        engine_factory,
    )
    configured_url = (
        "postgresql+psycopg://user:secret-password@localhost:5432/"
        f"devbridge_integration_test_db?{parameter}={value}"
    )

    with pytest.raises(RuntimeError, match="query parameters") as raised:
        build_integration_test_database_url(configured_url, "localhost")

    assert "secret-password" not in str(raised.value)
    direct_url = URL.create(
        drivername="postgresql+psycopg",
        username="user",
        password="secret-password",
        host="localhost",
        port=5432,
        database=INTEGRATION_TEST_DATABASE_NAME,
        query={parameter: value},
    )
    with pytest.raises(RuntimeError, match="query parameters"):
        create_integration_test_engine(direct_url, "localhost")
    engine_factory.assert_not_called()


def test_integration_fixture_skips_when_unconfigured_and_not_required(
    monkeypatch,
):
    run_integration_fixture_without_configuration(monkeypatch, require=None)


def test_integration_fixture_fails_when_unconfigured_and_required(
    monkeypatch,
):
    with pytest.raises(pytest.fail.Exception, match="required"):
        run_integration_fixture_without_configuration(
            monkeypatch,
            require="1",
        )


def run_integration_fixture_without_configuration(monkeypatch, require):
    """Drive the real fixture function without any database configuration."""

    from backend.tests import conftest

    monkeypatch.delenv(
        "DEVBRIDGE_INTEGRATION_TEST_DATABASE_URL",
        raising=False,
    )
    monkeypatch.delenv("DEVBRIDGE_INTEGRATION_TEST_DB_HOST", raising=False)
    if require is None:
        monkeypatch.delenv(
            "DEVBRIDGE_REQUIRE_INTEGRATION_TESTS",
            raising=False,
        )
    else:
        monkeypatch.setenv("DEVBRIDGE_REQUIRE_INTEGRATION_TESTS", require)
    engine_factory = Mock()
    monkeypatch.setattr(
        conftest,
        "create_integration_test_engine",
        engine_factory,
    )

    fixture_generator = conftest.integration_session_factory.__wrapped__()
    try:
        with pytest.raises(pytest.skip.Exception):
            next(fixture_generator)
    finally:
        engine_factory.assert_not_called()


def test_missing_integration_configuration_is_safe():
    assert build_integration_test_database_url(None, None) is None


def make_dbapi_connection(database_name):
    connection = MagicMock()
    cursor = connection.cursor.return_value
    cursor.fetchone.return_value = (database_name,)
    return connection


def test_connect_listener_accepts_the_integration_database():
    connection = make_dbapi_connection(INTEGRATION_TEST_DATABASE_NAME)

    ensure_new_integration_connection(connection, None)

    connection.cursor.return_value.execute.assert_called_once_with(
        "SELECT current_database()"
    )
    connection.cursor.return_value.close.assert_called_once_with()
    connection.rollback.assert_called_once_with()
    connection.close.assert_not_called()


@pytest.mark.parametrize(
    "actual_database",
    [
        "devbridge_db",
        "devbridge_test_db",
        "devbridge_migration_test_db",
        "unrelated_database",
        None,
    ],
)
def test_connect_listener_rejects_other_databases_and_closes_connection(
    actual_database,
):
    connection = make_dbapi_connection(actual_database)

    with pytest.raises(RuntimeError, match="other than the required"):
        ensure_new_integration_connection(connection, None)

    connection.close.assert_called_once_with()


def test_connect_listener_rejects_empty_result():
    connection = make_dbapi_connection(INTEGRATION_TEST_DATABASE_NAME)
    connection.cursor.return_value.fetchone.return_value = None

    with pytest.raises(RuntimeError):
        ensure_new_integration_connection(connection, None)

    connection.close.assert_called_once_with()


def test_connect_listener_sanitizes_connection_errors():
    connection = make_dbapi_connection(INTEGRATION_TEST_DATABASE_NAME)
    connection.cursor.return_value.execute.side_effect = Exception(
        "host=db.internal password=secret-password"
    )

    with pytest.raises(RuntimeError, match="Exception") as raised:
        ensure_new_integration_connection(connection, None)

    assert "secret-password" not in str(raised.value)
    assert "db.internal" not in str(raised.value)
    assert raised.value.__cause__ is None
    connection.close.assert_called_once_with()


def test_connect_listener_failure_to_close_does_not_hide_the_error():
    connection = make_dbapi_connection("devbridge_db")
    connection.close.side_effect = Exception("close failed")

    with pytest.raises(RuntimeError, match="other than the required"):
        ensure_new_integration_connection(connection, None)


def test_listener_is_registered_before_any_connection_is_requested(
    monkeypatch,
):
    calls = Mock()
    engine = calls.engine
    calls.create_engine.return_value = engine
    monkeypatch.setattr(
        "backend.tests.database_safety.create_engine",
        calls.create_engine,
    )
    monkeypatch.setattr(
        "backend.tests.database_safety.event.listen",
        calls.listen,
    )
    url = URL.create(
        drivername="postgresql+psycopg",
        username="user",
        password="password",
        host="localhost",
        port=5432,
        database=INTEGRATION_TEST_DATABASE_NAME,
    )

    returned = create_integration_test_engine(url, "localhost")

    assert returned is engine
    names = [call[0] for call in calls.mock_calls]
    assert names[:2] == ["create_engine", "listen"]
    calls.listen.assert_called_once_with(
        engine,
        "connect",
        ensure_new_integration_connection,
    )
    engine.connect.assert_not_called()
    engine.raw_connection.assert_not_called()


def test_real_engine_has_listener_registered_without_connecting():
    url = URL.create(
        drivername="postgresql+psycopg",
        username="user",
        password="password",
        host="localhost",
        port=5432,
        database=INTEGRATION_TEST_DATABASE_NAME,
    )

    engine = create_integration_test_engine(url, "localhost")
    try:
        assert event.contains(
            engine,
            "connect",
            ensure_new_integration_connection,
        )
        assert engine.pool.checkedout() == 0
    finally:
        engine.dispose()


def test_pool_verifies_each_new_physical_connection_only_once():
    first = make_dbapi_connection(INTEGRATION_TEST_DATABASE_NAME)
    second = make_dbapi_connection(INTEGRATION_TEST_DATABASE_NAME)
    pending = [first, second]
    pool = QueuePool(lambda: pending.pop(0), pool_size=1, max_overflow=0)
    event.listen(pool, "connect", ensure_new_integration_connection)

    checked_out = pool.connect()
    checked_out.close()
    reused = pool.connect()
    assert first.cursor.return_value.execute.call_count == 1
    assert second.cursor.return_value.execute.call_count == 0

    reused.invalidate()
    replacement = pool.connect()

    assert second.cursor.return_value.execute.call_count == 1
    replacement.close()
    pool.dispose()


def test_pool_reconnect_to_wrong_database_is_refused_before_use():
    good = make_dbapi_connection(INTEGRATION_TEST_DATABASE_NAME)
    wrong = make_dbapi_connection("devbridge_db")
    pending = [good, wrong]
    pool = QueuePool(lambda: pending.pop(0), pool_size=1, max_overflow=0)
    event.listen(pool, "connect", ensure_new_integration_connection)

    first = pool.connect()
    first.invalidate()

    with pytest.raises(RuntimeError, match="other than the required"):
        pool.connect()

    wrong.close.assert_called()


@pytest.mark.parametrize("value", [None, "", "0", "true"])
def test_integration_skip_is_permitted_unless_required(value):
    ensure_integration_tests_may_skip(value)


def test_required_integration_tests_fail_instead_of_skipping():
    with pytest.raises(pytest.fail.Exception, match="required"):
        ensure_integration_tests_may_skip("1")


def test_incomplete_integration_configuration_fails_without_exposing_url():
    configured_url = (
        "postgresql+psycopg://user:secret-password@localhost:5432/"
        "devbridge_integration_test_db"
    )

    with pytest.raises(RuntimeError, match="Both") as raised:
        build_integration_test_database_url(configured_url, None)

    assert "secret-password" not in str(raised.value)


def test_integration_url_rejects_wrong_host():
    with pytest.raises(RuntimeError, match="DB_HOST") as raised:
        build_integration_test_database_url(
            "postgresql+psycopg://user:secret-password@remote.internal:5432/"
            "devbridge_integration_test_db",
            "localhost",
        )

    assert "secret-password" not in str(raised.value)
