
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

# Import models to register their tables with Base.metadata.
import backend.app.models  # noqa: F401
from backend.app.core.database_base import Base

# Access the Alembic configuration.
config = context.config


# Configure logging.
if config.config_file_name is not None:
    fileConfig(
        config.config_file_name,
        disable_existing_loggers=False,
    )


# Provide SQLAlchemy metadata for migration autogeneration.
target_metadata = Base.metadata


def _configured_database_url():
    from backend.app.core.database_config import build_database_url

    return build_database_url()


def run_migrations_offline() -> None:
    """Run migrations without creating a database connection."""

    url = _configured_database_url().render_as_string(
        hide_password=False
    )

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations using a live database connection."""

    injected_connection = config.attributes.get("connection")
    if injected_connection is not None:
        context.configure(
            connection=injected_connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()
        return

    connectable = create_engine(
        _configured_database_url(),
        poolclass=pool.NullPool,
    )
    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
            )

            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
