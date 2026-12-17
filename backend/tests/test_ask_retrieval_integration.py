"""/ask over the real hybrid retrieval service, ingestion and PostgreSQL."""

import pytest

from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.services.answering.answer_service import (
    AnswerService,
    AskRequest,
)
from backend.app.services.answering.errors import ProjectNotFoundError
from backend.app.services.document_ingestion_service import (
    DocumentIngestionService,
    IngestionGate,
)
from backend.app.services.ingestion.filenames import sanitise_filename
from backend.app.services.llm.tokens import ApproxTokenCounter
from backend.app.services.retrieval.catalog import DatabaseSearchCatalog
from backend.app.services.retrieval.hybrid_search import HybridSearchService
from backend.tests.answering_support import (
    FakeLLM,
    make_answer_config,
    make_llm_config,
)
from backend.tests.ingestion_support import (
    FakeEmbedder,
    make_client_and_store,
    make_prepared,
)
from backend.tests.test_search_database import TICKET_BLOCKS


@pytest.fixture
def stack(db_session, test_project):
    project_id = test_project.id
    db_session.rollback()
    _, store = make_client_and_store()
    embedder = FakeEmbedder()
    outcome = DocumentIngestionService(
        SqlAlchemyUnitOfWork(db_session), embedder, store, gate=IngestionGate(2)
    ).ingest_prepared(
        sanitise_filename("incident-notes.pdf"),
        make_prepared(TICKET_BLOCKS),
        project_id=project_id,
    )
    db_session.rollback()
    search = HybridSearchService(
        embedder=embedder,
        index=store,
        catalog=DatabaseSearchCatalog(SqlAlchemyUnitOfWork(db_session)),
    )
    llm = FakeLLM("ERSL-1045 covers the nightly export failure [S1].")

    def service():
        return AnswerService(
            uow=SqlAlchemyUnitOfWork(db_session),
            search=search,
            provider=lambda: llm,
            counter=ApproxTokenCounter(),
            llm_config=make_llm_config(),
            config=make_answer_config(),
        )

    return service(), llm, project_id, outcome.document_id


def test_answer_cites_real_ingested_chunk_with_metadata(stack):
    service, llm, project_id, document_id = stack
    result = service.ask(
        AskRequest("What is ticket ERSL-1045?", project_id=project_id, rerank=False)
    )
    assert result.status == "answered"
    citation = result.citations[0]
    assert citation.document_id == document_id
    assert citation.document_name == "incident-notes.pdf"
    assert citation.heading == "Incident notes"
    assert citation.matched_identifiers == ("ERSL-1045",)
    assert "exact" in citation.retrieval_sources
    assert "nightly export failure" in llm.requests[0].user


def test_unknown_project_is_rejected_before_any_model_call(stack):
    service, llm, project_id, _ = stack
    with pytest.raises(ProjectNotFoundError):
        service.ask(
            AskRequest(
                "What is ticket ERSL-1045?",
                project_id=project_id + 999,
                rerank=False,
            )
        )
    assert llm.requests == []
