
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.database_base import Base  # noqa: F401  (re-exported)
from backend.app.core.database_config import build_database_url

DATABASE_URL = build_database_url()


# Create the database engine.
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
)


# Create a factory for database sessions.
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


# FastAPI owns the request-scoped session lifecycle. The Unit of Work owns
# transaction completion; closing a session also releases any read transaction.
def get_db() -> Generator[Session]:
    db: Session = SessionLocal()

    try:
        yield db
    finally:
        db.close()
