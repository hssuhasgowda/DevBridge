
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


def _int_env(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def _float_env(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


# Evidence chunks sent to the model when ASK_MAX_EVIDENCE_CHUNKS is not set.
# A small local model (Ollama) cited unrelated extra chunks in the tested
# cases, so it starts at 1; Anthropic keeps 8. An explicit value always wins.
DEFAULT_EVIDENCE_CHUNKS = 8
DEFAULT_OLLAMA_EVIDENCE_CHUNKS = 1


def _evidence_chunks(provider: str) -> int:
    default = (
        DEFAULT_OLLAMA_EVIDENCE_CHUNKS
        if provider == "ollama"
        else DEFAULT_EVIDENCE_CHUNKS
    )
    return _int_env("ASK_MAX_EVIDENCE_CHUNKS", default)


class Settings:
    DB_HOST: str = os.getenv("DB_HOST", "localhost")
    DB_PORT: int = int(os.getenv("DB_PORT", "5432"))
    DB_NAME: str = os.getenv("DB_NAME", "devbridge_db")
    DB_USER: str = os.getenv("DB_USER", "postgres")
    DB_PASSWORD: str = os.getenv("DB_PASSWORD", "")

    DEFAULT_PROJECT_NAME: str = "DevBridge Default Project"

    # Document ingestion limits. Upload size is enforced while streaming.
    INGEST_MAX_FILE_BYTES: int = _int_env(
        "INGEST_MAX_FILE_BYTES", 20 * 1024 * 1024
    )
    INGEST_MAX_PAGES: int = _int_env("INGEST_MAX_PAGES", 500)
    INGEST_MAX_EXTRACTED_CHARS: int = _int_env(
        "INGEST_MAX_EXTRACTED_CHARS", 5_000_000
    )
    INGEST_MAX_PROCESSING_SECONDS: int = _int_env(
        "INGEST_MAX_PROCESSING_SECONDS", 60
    )

    # Embedding model, used for tokenisation now and embeddings later. A local
    # directory path is accepted for offline deployments.
    EMBEDDING_MODEL_NAME: str = os.getenv(
        "EMBEDDING_MODEL_NAME", "BAAI/bge-small-en-v1.5"
    )
    EMBEDDING_DIMENSION: int = _int_env("EMBEDDING_DIMENSION", 384)
    EMBEDDING_MAX_SEQUENCE_LENGTH: int = _int_env(
        "EMBEDDING_MAX_SEQUENCE_LENGTH", 512
    )

    # Chunk sizes in model tokens (starting values, not universal constants).
    CHUNK_TARGET_TOKENS: int = _int_env("CHUNK_TARGET_TOKENS", 350)
    CHUNK_MAX_TOKENS: int = _int_env("CHUNK_MAX_TOKENS", 450)
    CHUNK_OVERLAP_TOKENS: int = _int_env("CHUNK_OVERLAP_TOKENS", 50)

    # Embedding generation. The model loads on first use unless preloading
    # is enabled (EMBEDDING_PRELOAD=1 loads it at application start).
    EMBEDDING_BATCH_SIZE: int = _int_env("EMBEDDING_BATCH_SIZE", 32)
    EMBEDDING_PRELOAD: int = _int_env("EMBEDDING_PRELOAD", 0)

    # Qdrant. A server URL wins; otherwise Qdrant's embedded local mode
    # stores data under QDRANT_PATH (one process only).
    QDRANT_URL: str = os.getenv("QDRANT_URL", "")
    QDRANT_PATH: str = os.getenv("QDRANT_PATH", "qdrant_data")
    QDRANT_COLLECTION: str = os.getenv(
        "QDRANT_COLLECTION", "devbridge_document_chunks"
    )

    # Concurrent ingestions allowed in this process, and how long a
    # "processing" version may go without finishing before another request
    # may take it over.
    INGEST_MAX_CONCURRENT: int = _int_env("INGEST_MAX_CONCURRENT", 2)
    INGEST_LEASE_SECONDS: int = _int_env("INGEST_LEASE_SECONDS", 900)

    # Qdrant HNSW graph (full-precision vectors, no quantisation). The
    # graph is fixed when a collection is created; the search-time value
    # applies per query.
    QDRANT_HNSW_M: int = _int_env("QDRANT_HNSW_M", 16)
    QDRANT_HNSW_EF_CONSTRUCT: int = _int_env("QDRANT_HNSW_EF_CONSTRUCT", 128)
    QDRANT_HNSW_EF: int = _int_env("QDRANT_HNSW_EF", 128)

    # Hybrid retrieval (Milestone 3B).
    EMBEDDING_QUERY_INSTRUCTION: str = os.getenv(
        "EMBEDDING_QUERY_INSTRUCTION",
        "Represent this sentence for searching relevant passages: ",
    )
    RERANKER_MODEL_NAME: str = os.getenv(
        "RERANKER_MODEL_NAME", "cross-encoder/ms-marco-MiniLM-L-6-v2"
    )
    RERANKER_BATCH_SIZE: int = _int_env("RERANKER_BATCH_SIZE", 16)
    SEARCH_DENSE_LIMIT: int = _int_env("SEARCH_DENSE_LIMIT", 50)
    SEARCH_SPARSE_LIMIT: int = _int_env("SEARCH_SPARSE_LIMIT", 50)
    SEARCH_EXACT_LIMIT: int = _int_env("SEARCH_EXACT_LIMIT", 20)
    SEARCH_RERANK_CANDIDATES: int = _int_env("SEARCH_RERANK_CANDIDATES", 30)
    SEARCH_DEFAULT_LIMIT: int = _int_env("SEARCH_DEFAULT_LIMIT", 10)
    SEARCH_MAX_LIMIT: int = _int_env("SEARCH_MAX_LIMIT", 50)
    SEARCH_RRF_K: int = _int_env("SEARCH_RRF_K", 60)
    SEARCH_EXACT_WEIGHT: float = _float_env("SEARCH_EXACT_WEIGHT", 2.0)
    SEARCH_TIMEOUT_SECONDS: float = _float_env("SEARCH_TIMEOUT_SECONDS", 10.0)
    SEARCH_MAX_CONCURRENT: int = _int_env("SEARCH_MAX_CONCURRENT", 4)

    # LLM answer generation (Milestone 4). The API key is read from the
    # process environment by the provider only; it is not a Settings field.
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "anthropic")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "claude-haiku-4-5-20251001")
    # 0 means: use the known context window of LLM_MODEL.
    LLM_CONTEXT_WINDOW: int = _int_env("LLM_CONTEXT_WINDOW", 0)
    LLM_MAX_OUTPUT_TOKENS: int = _int_env("LLM_MAX_OUTPUT_TOKENS", 1024)
    LLM_TEMPERATURE: float = _float_env("LLM_TEMPERATURE", 0.0)
    LLM_TIMEOUT_SECONDS: float = _float_env("LLM_TIMEOUT_SECONDS", 30.0)
    LLM_MAX_RETRIES: int = _int_env("LLM_MAX_RETRIES", 1)
    # Fraction of the context window held back as headroom for token
    # estimation error. It is a buffer, not a guarantee: see README.
    LLM_SAFETY_MARGIN: float = _float_env("LLM_SAFETY_MARGIN", 0.10)
    # Ask the provider to count the exact prompt before generating (one
    # extra, unbilled but rate-limited API call per request).
    LLM_TOKEN_PREFLIGHT: bool = os.getenv("LLM_TOKEN_PREFLIGHT", "0") == "1"

    # Ollama (LLM_PROVIDER=ollama). No API key is involved. OLLAMA_NUM_CTX is
    # the context window sent with every request and the window DevBridge
    # budgets against when LLM_CONTEXT_WINDOW is 0.
    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    OLLAMA_NUM_CTX: int = _int_env("OLLAMA_NUM_CTX", 8192)

    ASK_EVIDENCE_TOKEN_BUDGET: int = _int_env("ASK_EVIDENCE_TOKEN_BUDGET", 6000)
    ASK_HISTORY_TOKEN_BUDGET: int = _int_env("ASK_HISTORY_TOKEN_BUDGET", 1500)
    ASK_MAX_EVIDENCE_CHUNKS: int = _evidence_chunks(LLM_PROVIDER)
    ASK_RETRIEVAL_LIMIT: int = _int_env("ASK_RETRIEVAL_LIMIT", 12)
    ASK_MIN_RERANK_SCORE: float = _float_env("ASK_MIN_RERANK_SCORE", -4.0)
    ASK_RECENT_MESSAGES: int = _int_env("ASK_RECENT_MESSAGES", 6)
    ASK_RELEVANT_OLDER_MESSAGES: int = _int_env("ASK_RELEVANT_OLDER_MESSAGES", 2)
    ASK_SUMMARY_TRIGGER_MESSAGES: int = _int_env("ASK_SUMMARY_TRIGGER_MESSAGES", 8)
    ASK_SUMMARY_MAX_TOKENS: int = _int_env("ASK_SUMMARY_MAX_TOKENS", 300)
    ASK_MAX_CONVERSATION_MESSAGES: int = _int_env("ASK_MAX_CONVERSATION_MESSAGES", 200)
    ASK_MAX_QUESTION_CHARS: int = _int_env("ASK_MAX_QUESTION_CHARS", 2000)
    ASK_MAX_CONCURRENT: int = _int_env("ASK_MAX_CONCURRENT", 4)


settings = Settings()
