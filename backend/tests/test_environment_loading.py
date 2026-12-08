import logging
import os

import pytest

from backend.app.core.config import (
    POSTGRES_ROUTING_ENV_VARS,
    PROCESS_ONLY_ENV_VARS,
    load_env_file,
)


def write_env(tmp_path, text):
    path = tmp_path / ".env"
    path.write_text(text, encoding="utf-8")
    return path


def isolate_environment(monkeypatch, names):
    """Register names with monkeypatch, then remove them.

    If a regression makes the loader insert one of these names, pytest
    teardown still restores the original environment.
    """

    for name in names:
        monkeypatch.setenv(name, "placeholder")
        monkeypatch.delenv(name)


def test_process_only_variables_cover_every_test_target_and_authorisation():
    assert {
        "DEVBRIDGE_TEST_DB_HOST",
        "DEVBRIDGE_RUN_MIGRATION_TESTS",
        "DEVBRIDGE_REQUIRE_MIGRATION_TESTS",
        "DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS",
        "DEVBRIDGE_MIGRATION_TEST_DATABASE_URL",
        "DEVBRIDGE_MIGRATION_TEST_DB_HOST",
        "DEVBRIDGE_INTEGRATION_TEST_DATABASE_URL",
        "DEVBRIDGE_INTEGRATION_TEST_DB_HOST",
        "DEVBRIDGE_REQUIRE_INTEGRATION_TESTS",
    } == PROCESS_ONLY_ENV_VARS


def test_database_settings_from_env_file_are_still_loaded(tmp_path):
    environ = {}
    path = write_env(
        tmp_path,
        "DB_HOST=db.internal\nDB_PORT=5433\nDB_NAME=example\n"
        "DB_USER=app\nDB_PASSWORD=placeholder\n",
    )

    load_env_file(path, environ)

    assert environ == {
        "DB_HOST": "db.internal",
        "DB_PORT": "5433",
        "DB_NAME": "example",
        "DB_USER": "app",
        "DB_PASSWORD": "placeholder",
    }


@pytest.mark.parametrize("flag", sorted(PROCESS_ONLY_ENV_VARS))
def test_migration_flags_in_env_file_are_not_loaded(tmp_path, flag):
    environ = {}
    path = write_env(tmp_path, f"{flag}=1\nDB_NAME=example\n")

    load_env_file(path, environ)

    assert flag not in environ
    assert environ["DB_NAME"] == "example"


def test_migration_flags_set_in_process_environment_are_preserved(tmp_path):
    environ = {
        "DEVBRIDGE_RUN_MIGRATION_TESTS": "1",
        "DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS": "1",
    }
    path = write_env(
        tmp_path,
        "DEVBRIDGE_RUN_MIGRATION_TESTS=0\n"
        "DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS=0\n",
    )

    load_env_file(path, environ)

    assert environ["DEVBRIDGE_RUN_MIGRATION_TESTS"] == "1"
    assert environ["DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS"] == "1"


def test_existing_process_variables_win_over_env_file(tmp_path):
    environ = {"DB_NAME": "from_process"}
    path = write_env(tmp_path, "DB_NAME=from_file\n")

    load_env_file(path, environ)

    assert environ["DB_NAME"] == "from_process"


TEST_TARGET_VARIABLES = (
    "DEVBRIDGE_TEST_DB_HOST",
    "DEVBRIDGE_INTEGRATION_TEST_DATABASE_URL",
    "DEVBRIDGE_INTEGRATION_TEST_DB_HOST",
    "DEVBRIDGE_MIGRATION_TEST_DATABASE_URL",
    "DEVBRIDGE_MIGRATION_TEST_DB_HOST",
)


@pytest.mark.parametrize("variable", TEST_TARGET_VARIABLES)
def test_test_target_variable_in_env_file_is_not_loaded(tmp_path, variable):
    environ = {}
    path = write_env(tmp_path, f"{variable}=from-env-file\nDB_NAME=example\n")

    load_env_file(path, environ)

    assert variable not in environ
    assert environ == {"DB_NAME": "example"}


@pytest.mark.parametrize("variable", TEST_TARGET_VARIABLES)
def test_test_target_variable_from_process_environment_is_preserved(
    tmp_path,
    variable,
):
    environ = {variable: "from-process"}
    path = write_env(tmp_path, f"{variable}=from-env-file\n")

    load_env_file(path, environ)

    assert environ[variable] == "from-process"


def test_every_test_target_variable_is_process_only():
    assert set(TEST_TARGET_VARIABLES) <= PROCESS_ONLY_ENV_VARS


def test_unrelated_devbridge_variables_still_load_from_env_file(tmp_path):
    environ = {}
    path = write_env(tmp_path, "DEVBRIDGE_UNRELATED_SETTING=value\n")

    load_env_file(path, environ)

    assert environ == {"DEVBRIDGE_UNRELATED_SETTING": "value"}


NAME_FORMS = {
    "upper": str.upper,
    "lower": str.lower,
    "mixed": str.title,
}
ROUTING_VARIABLES = (
    "PGHOSTADDR",
    "PGHOST",
    "PGPORT",
    "PGDATABASE",
    "PGSERVICE",
    "PGSERVICEFILE",
)


def protected_names(environ):
    return {key for key in environ if key.upper() in PROCESS_ONLY_ENV_VARS}


@pytest.mark.parametrize("form", sorted(NAME_FORMS))
@pytest.mark.parametrize("variable", sorted(PROCESS_ONLY_ENV_VARS))
def test_process_only_variable_in_any_case_is_not_loaded(
    tmp_path,
    variable,
    form,
):
    name = NAME_FORMS[form](variable)
    if form == "mixed":
        assert name not in {variable, variable.lower()}
    environ = {}
    path = write_env(tmp_path, f"{name}=from-env-file\nDB_NAME=example\n")

    load_env_file(path, environ)

    assert protected_names(environ) == set()
    assert environ == {"DB_NAME": "example"}


@pytest.mark.parametrize("form", sorted(NAME_FORMS))
def test_case_variants_never_reach_the_real_environment(
    tmp_path,
    monkeypatch,
    form,
):
    variable = "DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS"
    isolate_environment(
        monkeypatch,
        {variable, variable.lower(), variable.title()},
    )
    path = write_env(tmp_path, f"{NAME_FORMS[form](variable)}=1\n")

    load_env_file(path)

    assert not any(key.upper() == variable for key in os.environ)


@pytest.mark.parametrize("form", sorted(NAME_FORMS))
@pytest.mark.parametrize("variable", ROUTING_VARIABLES)
def test_postgres_routing_variable_in_env_file_is_ignored(
    tmp_path,
    variable,
    form,
):
    environ = {}
    path = write_env(
        tmp_path,
        f"{NAME_FORMS[form](variable)}=203.0.113.9\nDB_NAME=example\n",
    )

    load_env_file(path, environ)

    assert not {
        key for key in environ if key.upper() in POSTGRES_ROUTING_ENV_VARS
    }
    assert environ == {"DB_NAME": "example"}


@pytest.mark.parametrize("form", sorted(NAME_FORMS))
@pytest.mark.parametrize("variable", ROUTING_VARIABLES)
def test_process_postgres_routing_values_are_left_unchanged(
    tmp_path,
    variable,
    form,
):
    environ = {variable: "from-process"}
    path = write_env(
        tmp_path,
        f"{NAME_FORMS[form](variable)}=from-env-file\n",
    )

    load_env_file(path, environ)

    assert environ == {variable: "from-process"}


def test_every_listed_routing_variable_is_blocked():
    assert set(ROUTING_VARIABLES) <= POSTGRES_ROUTING_ENV_VARS


def test_ignored_routing_variable_is_logged_by_name_only(tmp_path, caplog):
    path = write_env(tmp_path, "PGHOSTADDR=203.0.113.9\n")

    with caplog.at_level(logging.WARNING):
        load_env_file(path, {})

    assert "PGHOSTADDR" in caplog.text
    assert "203.0.113.9" not in caplog.text


def test_db_settings_still_load_alongside_blocked_routing_variables(tmp_path):
    environ = {}
    path = write_env(tmp_path, "PGHOST=203.0.113.9\nDB_HOST=db.internal\n")

    load_env_file(path, environ)

    assert environ == {"DB_HOST": "db.internal"}


INTEGRATION_ENV_FILE = (
    "DEVBRIDGE_INTEGRATION_TEST_DATABASE_URL="
    "postgresql+psycopg://user:password@localhost:5432/"
    "devbridge_integration_test_db\n"
    "DEVBRIDGE_INTEGRATION_TEST_DB_HOST=localhost\n"
    "DEVBRIDGE_REQUIRE_INTEGRATION_TESTS=1\n"
)
INTEGRATION_VARIABLES = (
    "DEVBRIDGE_INTEGRATION_TEST_DATABASE_URL",
    "DEVBRIDGE_INTEGRATION_TEST_DB_HOST",
    "DEVBRIDGE_REQUIRE_INTEGRATION_TESTS",
)


def test_integration_configuration_in_env_file_is_not_loaded(tmp_path):
    environ = {"DB_NAME": "kept"}
    path = write_env(tmp_path, INTEGRATION_ENV_FILE + "DB_HOST=db.internal\n")

    load_env_file(path, environ)

    assert not set(INTEGRATION_VARIABLES) & set(environ)
    assert environ == {"DB_NAME": "kept", "DB_HOST": "db.internal"}


def test_integration_configuration_from_process_environment_is_preserved(
    tmp_path,
):
    environ = {
        "DEVBRIDGE_INTEGRATION_TEST_DB_HOST": "127.0.0.1",
        "DEVBRIDGE_REQUIRE_INTEGRATION_TESTS": "1",
    }
    path = write_env(tmp_path, INTEGRATION_ENV_FILE)

    load_env_file(path, environ)

    assert environ["DEVBRIDGE_INTEGRATION_TEST_DB_HOST"] == "127.0.0.1"
    assert environ["DEVBRIDGE_REQUIRE_INTEGRATION_TESTS"] == "1"
    assert "DEVBRIDGE_INTEGRATION_TEST_DATABASE_URL" not in environ


def test_integration_fixture_skips_when_configured_only_through_env_file(
    tmp_path,
    monkeypatch,
):
    from unittest.mock import Mock

    from backend.tests import conftest

    for name in INTEGRATION_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    load_env_file(write_env(tmp_path, INTEGRATION_ENV_FILE))
    engine_factory = Mock()
    monkeypatch.setattr(
        conftest,
        "create_integration_test_engine",
        engine_factory,
    )

    with pytest.raises(pytest.skip.Exception):
        next(conftest.integration_session_factory.__wrapped__())

    engine_factory.assert_not_called()


def test_integration_fixture_fails_when_process_requires_but_config_is_only_in_env_file(
    tmp_path,
    monkeypatch,
):
    from backend.tests import conftest

    for name in INTEGRATION_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DEVBRIDGE_REQUIRE_INTEGRATION_TESTS", "1")
    load_env_file(write_env(tmp_path, INTEGRATION_ENV_FILE))

    with pytest.raises(pytest.fail.Exception, match="required"):
        next(conftest.integration_session_factory.__wrapped__())


def test_missing_env_file_is_ignored(tmp_path):
    environ = {}

    load_env_file(tmp_path / "absent.env", environ)

    assert environ == {}


def test_ignored_flag_is_logged_by_name_only(tmp_path, caplog):
    path = write_env(
        tmp_path,
        "DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS=secret-looking-value\n",
    )

    with caplog.at_level(logging.WARNING):
        load_env_file(path, {})

    assert "DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS" in caplog.text
    assert "secret-looking-value" not in caplog.text


def test_loading_uses_real_environment_by_default(tmp_path, monkeypatch):
    # Every protected name, plus the probe, is registered before loading so
    # that teardown restores the environment even if an assertion fails.
    isolate_environment(
        monkeypatch,
        [*sorted(PROCESS_ONLY_ENV_VARS), "DEVBRIDGE_ENV_LOADER_PROBE"],
    )
    path = write_env(
        tmp_path,
        "DEVBRIDGE_RUN_MIGRATION_TESTS=1\nDEVBRIDGE_ENV_LOADER_PROBE=ok\n",
    )

    load_env_file(path)

    assert "DEVBRIDGE_RUN_MIGRATION_TESTS" not in os.environ
    assert os.environ["DEVBRIDGE_ENV_LOADER_PROBE"] == "ok"
