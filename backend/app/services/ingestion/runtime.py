import logging
import os
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from qdrant_client import QdrantClient

from backend.app.core.config import settings
from backend.app.core.ingestion_config import (
    ChunkingConfig,
    EmbeddingModelConfig,
    UploadLimits,
)
from backend.app.core.llm_config import LLMConfig
from backend.app.services.document_ingestion_service import IngestionGate
from backend.app.services.ingestion.chunker import Chunker
from backend.app.services.ingestion.embedding import (
    Embedder,
    SentenceTransformerEmbedder,
)
from backend.app.services.ingestion.pdf_extractor import PypdfExtractor
from backend.app.services.ingestion.preparation import (
    PreparedDocument,
    prepare_document,
)
from backend.app.services.ingestion.tokens import HuggingFaceTokenCounter
from backend.app.services.ingestion.upload import ValidatedUpload
from backend.app.services.ingestion.vector_store import (
    QdrantVectorStore,
    VectorStore,
)
from backend.app.services.llm.anthropic_provider import AnthropicProvider
from backend.app.services.llm.errors import LLMNotConfiguredError
from backend.app.services.llm.ollama_provider import OllamaProvider
from backend.app.services.llm.provider import LLMProvider
from backend.app.services.llm.tokens import ApproxTokenCounter, TokenCounter
from backend.app.services.retrieval.errors import SearchBusyError
from backend.app.services.retrieval.reranker import (
    CrossEncoderReranker,
    Reranker,
)

logger = logging.getLogger(__name__)

RERANKER_RETRY_SECONDS = 60.0


@dataclass(frozen=True)
class IngestionComponents:
    """The long-lived, shared parts of the ingestion pipeline."""

    embedder: Embedder
    store: VectorStore
    prepare: Callable[[ValidatedUpload], PreparedDocument]
    limits: UploadLimits
    gate: IngestionGate


class IngestionRuntime:
    """Owns the embedding model and Qdrant client for the application.

    The application lifespan creates one runtime and closes it on shutdown.
    The model, tokenizer and client load once, on the first ingestion, or
    at start-up when ``EMBEDDING_PRELOAD=1``; they are never reloaded per
    request.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._components: IngestionComponents | None = None
        self._client: QdrantClient | None = None
        self._executor: ThreadPoolExecutor | None = None
        self._search_gate: IngestionGate | None = None
        self._reranker: Reranker | None = None
        self._reranker_failed_at: float | None = None
        self._ask_gate: IngestionGate | None = None
        self._llm: LLMProvider | None = None
        self._token_counter: TokenCounter = ApproxTokenCounter()

    def token_counter(self) -> TokenCounter:
        return self._token_counter

    def ask_gate(self) -> IngestionGate:
        with self._lock:
            if self._ask_gate is None:
                self._ask_gate = IngestionGate(
                    settings.ASK_MAX_CONCURRENT, SearchBusyError
                )
            return self._ask_gate

    def llm_provider(self) -> LLMProvider | None:
        """The configured LLM provider, or None when it is not configured.

        The key comes only from the process environment and is passed to the
        provider client; it is never logged or returned.
        """

        with self._lock:
            if self._llm is not None:
                return self._llm
            try:
                config = LLMConfig()
            except ValueError:
                logger.error("Invalid LLM configuration; /ask is disabled.")
                return None
            if config.provider == "ollama":
                # Local server, no key. Nothing is sent to Anthropic.
                try:
                    self._llm = OllamaProvider(
                        base_url=settings.OLLAMA_BASE_URL,
                        model=config.model,
                        num_ctx=config.context_window,
                        timeout_seconds=config.timeout_seconds,
                    )
                except (LLMNotConfiguredError, ValueError):
                    logger.error("Invalid Ollama configuration; /ask is disabled.")
                    return None
                return self._llm
            if config.provider != "anthropic":
                logger.error("Unsupported LLM provider configured.")
                return None
            api_key = os.environ.get("ANTHROPIC_API_KEY", "")
            if not api_key:
                logger.warning("ANTHROPIC_API_KEY is not set; /ask is disabled.")
                return None
            self._llm = AnthropicProvider(
                api_key=api_key,
                model=config.model,
                timeout_seconds=config.timeout_seconds,
                max_retries=config.max_retries,
            )
            return self._llm

    def search_executor(self) -> ThreadPoolExecutor:
        with self._lock:
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=settings.SEARCH_MAX_CONCURRENT * 3,
                    thread_name_prefix="search",
                )
            return self._executor

    def search_gate(self) -> IngestionGate:
        with self._lock:
            if self._search_gate is None:
                self._search_gate = IngestionGate(
                    settings.SEARCH_MAX_CONCURRENT, SearchBusyError
                )
            return self._search_gate

    def reranker(self) -> Reranker | None:
        """The shared cross-encoder, loaded on first use.

        A failed load is not retried for ``RERANKER_RETRY_SECONDS``, so a
        broken model costs one attempt a minute, not one per search.
        """

        with self._lock:
            if self._reranker is not None:
                return self._reranker
            failed_at = self._reranker_failed_at
            if (
                failed_at is not None
                and time.monotonic() - failed_at < RERANKER_RETRY_SECONDS
            ):
                return None
            try:
                reranker = CrossEncoderReranker(
                    settings.RERANKER_MODEL_NAME,
                    batch_size=settings.RERANKER_BATCH_SIZE,
                )
            except Exception as error:
                logger.error(
                    "Reranker could not be loaded (%s).", type(error).__name__
                )
                self._reranker_failed_at = time.monotonic()
                return None
            self._reranker = reranker
            self._reranker_failed_at = None
            return reranker

    def components(self) -> IngestionComponents:
        with self._lock:
            if self._components is None:
                self._components = self._build()
            return self._components

    def close(self) -> None:
        with self._lock:
            if self._client is not None:
                self._client.close()
            self._client = None
            self._components = None
            self._reranker = None
            self._llm = None
            executor, self._executor = self._executor, None
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)

    def _build(self) -> IngestionComponents:
        model = EmbeddingModelConfig()
        chunking = ChunkingConfig()
        limits = UploadLimits()

        counter = HuggingFaceTokenCounter.from_pretrained(model.model_name)
        chunker = Chunker(counter, chunking, model)
        extractor = PypdfExtractor()
        embedder = SentenceTransformerEmbedder(
            model, batch_size=settings.EMBEDDING_BATCH_SIZE
        )

        client = (
            QdrantClient(url=settings.QDRANT_URL)
            if settings.QDRANT_URL
            else QdrantClient(path=settings.QDRANT_PATH)
        )
        store = QdrantVectorStore(
            client,
            settings.QDRANT_COLLECTION,
            model.dimension,
            hnsw_m=settings.QDRANT_HNSW_M,
            hnsw_ef_construct=settings.QDRANT_HNSW_EF_CONSTRUCT,
            hnsw_ef=settings.QDRANT_HNSW_EF,
        )
        try:
            store.ensure_collection()
        except Exception:
            client.close()
            raise
        self._client = client

        def prepare(upload: ValidatedUpload) -> PreparedDocument:
            return prepare_document(
                upload, extractor, chunker, limits, chunking, model
            )

        logger.info("Ingestion components loaded.")
        return IngestionComponents(
            embedder=embedder,
            store=store,
            prepare=prepare,
            limits=limits,
            gate=IngestionGate(settings.INGEST_MAX_CONCURRENT),
        )
