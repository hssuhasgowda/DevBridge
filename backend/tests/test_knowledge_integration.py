from uuid import uuid4

import pytest
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.models import ImplementationRecord, Project
from backend.app.schemas.knowledge_schema import CreateKnowledgeRequest
from backend.app.services.knowledge_service import KnowledgeService
from backend.tests.database_safety import (
    PROJECTS_NAME_CONSTRAINT,
    ensure_projects_name_unique_constraint,
    ensure_unique_violation,
)
from backend.tests.integration_support import cleanup_integration_record

pytestmark = pytest.mark.integration


def create_request(unique_suffix: str) -> CreateKnowledgeRequest:
    return CreateKnowledgeRequest(
        title=f"Integration commit {unique_suffix}",
        technology="Python",
        module="Integration tests",
        problem="Verify transaction behavior using a real database commit.",
        solution="Use an independent session to verify committed state.",
    )


def require_active_default_project(session_factory) -> int:
    with session_factory() as session:
        project_id = SqlAlchemyUnitOfWork(
            session
        ).projects.get_active_id_by_name(settings.DEFAULT_PROJECT_NAME)

    if project_id is None:
        pytest.fail(
            "Integration database is missing an active project named by "
            "DEFAULT_PROJECT_NAME. Provision the expected project before "
            "running these tests; tests will not create or restore it."
        )
    return project_id


def count_default_projects(session_factory) -> int:
    with session_factory() as session:
        return session.scalar(
            select(func.count())
            .select_from(Project)
            .where(Project.name == settings.DEFAULT_PROJECT_NAME)
        )


def test_successful_service_operation_is_visible_after_real_commit(
    integration_session_factory,
):
    project_id = require_active_default_project(integration_session_factory)
    writing_session: Session = integration_session_factory()
    service = KnowledgeService(SqlAlchemyUnitOfWork(writing_session))
    request = create_request(uuid4().hex)
    record_id = None

    try:
        response = service.create_knowledge(request)
        record_id = response.id
        writing_session.close()

        with integration_session_factory() as verification_session:
            record = verification_session.scalar(
                select(ImplementationRecord).where(
                    ImplementationRecord.id == record_id,
                    ImplementationRecord.is_deleted.is_(False),
                )
            )
            assert record is not None
            assert record.project_id == project_id
            assert record.title == request.title
    except BaseException as error:
        writing_session.close()
        result = cleanup_integration_record(
            integration_session_factory,
            record_id,
        )
        if result.message:
            error.add_note(result.message)
        raise

    writing_session.close()
    result = cleanup_integration_record(integration_session_factory, record_id)
    if result.message:
        pytest.fail(result.message, pytrace=False)


def test_failed_multi_repository_operation_is_not_committed(
    integration_session_factory,
):
    project_id = require_active_default_project(integration_session_factory)

    # Fail before any write if the schema lacks the constraint this test uses.
    with integration_session_factory() as schema_session:
        ensure_projects_name_unique_constraint(
            inspect(schema_session.connection())
        )
    projects_before = count_default_projects(integration_session_factory)
    title = f"Integration rollback {uuid4().hex}"

    writing_session: Session = integration_session_factory()
    uow = SqlAlchemyUnitOfWork(writing_session)

    try:
        with pytest.raises(IntegrityError) as raised, uow.transaction():
            uow.knowledge.add(
                {
                    "project_id": project_id,
                    "title": title,
                    "technology": "Python",
                    "module": "Integration tests",
                    "problem": "Verify rollback across repositories.",
                    "solution": "A later repository write fails.",
                }
            )
            uow.projects.add(settings.DEFAULT_PROJECT_NAME)
    finally:
        writing_session.close()

    ensure_unique_violation(raised.value, PROJECTS_NAME_CONSTRAINT)
    assert count_default_projects(integration_session_factory) == projects_before

    with integration_session_factory() as verification_session:
        record = verification_session.scalar(
            select(ImplementationRecord).where(
                ImplementationRecord.title == title,
            )
        )
        assert record is None
