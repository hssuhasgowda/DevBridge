
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.app.core.config import settings


# Validate required database configuration.
if not settings.DB_PASSWORD:
    raise RuntimeError("DB_PASSWORD is missing from the .env file")


# Build the PostgreSQL connection URL.
DATABASE_URL = URL.create(
    drivername="postgresql+psycopg",
    username=settings.DB_USER,
    password=settings.DB_PASSWORD,
    host=settings.DB_HOST,
    port=settings.DB_PORT,
    database=settings.DB_NAME,
)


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


# Base class for SQLAlchemy ORM models.
class Base(DeclarativeBase):
    pass


# FastAPI database session dependency.
def get_db():
    db: Session = SessionLocal()

    try:
        yield db
    finally:
        db.close()
