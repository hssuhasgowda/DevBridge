
import logging
import os
from collections.abc import MutableMapping
from pathlib import Path

from dotenv import dotenv_values

logger = logging.getLogger(__name__)

# Locate the project root and load its .env file.
PROJECT_ROOT = Path(__file__).resolve().parents[3]

# Flags that arm migration-chain tests (including their destructive downgrade
# phases) and every test-database target setting. They are authorization or
# safety configuration, not application configuration, so they are honoured
# only when set explicitly in the real process environment and never when they
# come from a .env file.
PROCESS_ONLY_ENV_VARS = frozenset(
    {
        "DEVBRIDGE_TEST_DB_HOST",
        "DEVBRIDGE_RUN_MIGRATION_TESTS",
        "DEVBRIDGE_REQUIRE_MIGRATION_TESTS",
        "DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS",
        "DEVBRIDGE_MIGRATION_TEST_DATABASE_URL",
        "DEVBRIDGE_MIGRATION_TEST_DB_HOST",
        "DEVBRIDGE_INTEGRATION_TEST_DATABASE_URL",
        "DEVBRIDGE_INTEGRATION_TEST_DB_HOST",
        "DEVBRIDGE_REQUIRE_INTEGRATION_TESTS",
    }
)


# PostgreSQL/libpq variables that can redirect a connection (for example
# PGHOSTADDR overrides the resolved address even when the URL host is
# localhost). They are honoured only from the real process environment and
# never from a .env file.
POSTGRES_ROUTING_ENV_VARS = frozenset(
    {
        "PGHOSTADDR",
        "PGHOST",
        "PGPORT",
        "PGDATABASE",
        "PGSERVICE",
        "PGSERVICEFILE",
    }
)


def load_env_file(
    path: Path,
    environ: MutableMapping[str, str] | None = None,
) -> None:
    """Load a .env file like ``load_dotenv`` (existing variables win).

    Variables in ``PROCESS_ONLY_ENV_VARS`` and ``POSTGRES_ROUTING_ENV_VARS`` are
    skipped. Names are compared in upper case, because Windows environment
    variable names are case-insensitive and a lower- or mixed-case name in
    ``.env`` would otherwise reach ``os.environ`` under the protected name.
    Only names are logged, never values, and values already present in the
    target are never overwritten or removed.
    """

    target = os.environ if environ is None else environ
    for key, value in dotenv_values(path).items():
        if value is None:
            continue
        normalized_key = key.upper()
        if normalized_key in PROCESS_ONLY_ENV_VARS:
            logger.warning(
                "Ignoring %s from the .env file; set it in the process "
                "environment to authorise this operation.",
                key,
            )
            continue
        if normalized_key in POSTGRES_ROUTING_ENV_VARS:
            logger.warning(
                "Ignoring %s from the .env file; PostgreSQL connection "
                "routing must come from the process environment.",
                key,
            )
            continue
        if key in target:
            continue
        target[key] = value


load_env_file(PROJECT_ROOT / ".env")


class Settings:
    DB_HOST: str = os.getenv("DB_HOST", "localhost")
    DB_PORT: int = int(os.getenv("DB_PORT", "5432"))
    DB_NAME: str = os.getenv("DB_NAME", "devbridge_db")
    DB_USER: str = os.getenv("DB_USER", "postgres")
    DB_PASSWORD: str = os.getenv("DB_PASSWORD", "")

    DEFAULT_PROJECT_NAME: str = "DevBridge Default Project"


settings = Settings()
