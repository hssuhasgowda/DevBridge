
import os

from dotenv import load_dotenv
from pathlib import Path


# Locate the project root and load its .env file.
PROJECT_ROOT = Path(__file__).resolve().parents[3]

load_dotenv(PROJECT_ROOT / ".env")


class Settings:
    DB_HOST: str = os.getenv("DB_HOST", "localhost")
    DB_PORT: int = int(os.getenv("DB_PORT", "5432"))
    DB_NAME: str = os.getenv("DB_NAME", "devbridge_db")
    DB_USER: str = os.getenv("DB_USER", "postgres")
    DB_PASSWORD: str = os.getenv("DB_PASSWORD", "")

    DEFAULT_PROJECT_ID: int = int(
        os.getenv("DEFAULT_PROJECT_ID", "1")
    )


settings = Settings()
