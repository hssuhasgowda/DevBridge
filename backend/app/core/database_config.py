from sqlalchemy import URL

from backend.app.core.config import settings


def build_database_url() -> URL:
    """Build the configured application database URL without an engine."""

    if not settings.DB_PASSWORD:
        raise RuntimeError("DB_PASSWORD is missing from the .env file")

    return URL.create(
        drivername="postgresql+psycopg",
        username=settings.DB_USER,
        password=settings.DB_PASSWORD,
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        database=settings.DB_NAME,
    )
