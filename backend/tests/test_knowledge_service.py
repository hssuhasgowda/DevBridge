
from datetime import UTC, datetime
from types import SimpleNamespace, TracebackType
from unittest.mock import Mock, create_autospec

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from backend.app.core.config import settings
from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.models import ImplementationRecord, Project
from backend.app.repositories.knowledge_repository import KnowledgeRepository
from backend.app.repositories.project_repository import ProjectRepository
from backend.app.schemas.knowledge_schema import (
    CreateKnowledgeRequest,
    KnowledgeResponse,
    UpdateKnowledgeRequest,
)
from backend.app.services.exceptions import DefaultProjectNotFoundError
from backend.app.services.knowledge_service import (
    KnowledgeNotFoundError,
    KnowledgeService,
)


class RecordingTransaction:
    def __init__(self):
        self.entered = False
        self.exception: BaseException | None = None

    def __enter__(self):
        self.entered = True
        return self

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool:
        self.exception = exception
        return False


def create_service(repository):
    uow = Mock()
    uow.knowledge = repository
    uow.projects = create_autospec(ProjectRepository, instance=True)
    uow.projects.get_active_id_by_name.return_value = 42
    uow.transaction.return_value = RecordingTransaction()
    return KnowledgeService(uow), uow


def create_mock_record(**overrides):
    """Create a mock implementation record with ORM-like attributes."""

    record_data = {
        "id": 1,
        "title": "Invoice duplicate validation",
        "technology": "Python",
        "module": "Invoice Processing",
        "problem": "Duplicate invoices were being submitted",
        "solution": "Added duplicate invoice validation",
    }

    record_data.update(overrides)

    return SimpleNamespace(**record_data)


def test_create_knowledge():
    repository = create_autospec(KnowledgeRepository)
    service, uow = create_service(repository)

    request = CreateKnowledgeRequest(
        title="Invoice duplicate validation",
        technology="Python",
        module="Invoice Processing",
        problem="Duplicate invoices were being submitted",
        solution="Added duplicate invoice validation",
    )

    repository.add.return_value = create_mock_record()

    result = service.create_knowledge(request)

    assert isinstance(result, KnowledgeResponse)
    assert result.id == 1
    assert result.title == request.title

    expected_data = request.model_dump()
    expected_data["project_id"] = 42

    uow.projects.get_active_id_by_name.assert_called_once_with(
        settings.DEFAULT_PROJECT_NAME
    )
    repository.add.assert_called_once_with(expected_data)
    uow.transaction.assert_called_once()


def test_create_resolves_project_by_configured_name():
    repository = create_autospec(KnowledgeRepository)
    service, uow = create_service(repository)
    uow.projects.get_active_id_by_name.return_value = 17
    request = CreateKnowledgeRequest(
        title="Invoice duplicate validation",
        technology="Python",
        module="Invoice Processing",
        problem="Duplicate invoices were being submitted",
        solution="Added duplicate invoice validation",
    )
    repository.add.return_value = create_mock_record()

    service.create_knowledge(request)

    data = repository.add.call_args.args[0]
    assert data["project_id"] == 17
    uow.projects.get_active_id_by_name.assert_called_once_with(
        settings.DEFAULT_PROJECT_NAME
    )
    repository.add.assert_called_once()


def test_create_resolves_active_default_project(db_session, test_project):
    service = KnowledgeService(
        SqlAlchemyUnitOfWork(db_session),
    )
    request = CreateKnowledgeRequest(
        title="Invoice duplicate validation",
        technology="Python",
        module="Invoice Processing",
        problem="Duplicate invoices were being submitted",
        solution="Added duplicate invoice validation",
    )

    response = service.create_knowledge(request)

    record = db_session.get(ImplementationRecord, response.id)
    assert record is not None
    assert record.project_id == test_project.id


def test_default_project_name_wins_over_lower_id_active_project(db_session):
    unrelated_project = Project(
        name="Unrelated Active Project",
        description="Created first to have a lower generated identity",
    )
    db_session.add(unrelated_project)
    db_session.flush()

    configured_project = Project(
        name=settings.DEFAULT_PROJECT_NAME,
        description="Configured default project",
    )
    db_session.add(configured_project)
    db_session.flush()

    assert unrelated_project.id < configured_project.id
    db_session.commit()

    service = KnowledgeService(
        SqlAlchemyUnitOfWork(db_session),
    )
    request = CreateKnowledgeRequest(
        title="Invoice duplicate validation",
        technology="Python",
        module="Invoice Processing",
        problem="Duplicate invoices were being submitted",
        solution="Added duplicate invoice validation",
    )

    response = service.create_knowledge(request)
    record = db_session.get(ImplementationRecord, response.id)

    assert record is not None
    assert record.project_id == configured_project.id
    assert record.project_id != unrelated_project.id


def test_missing_configured_default_project_raises(
    db_session,
    monkeypatch,
):
    monkeypatch.setattr(
        settings,
        "DEFAULT_PROJECT_NAME",
        "Missing configured project",
    )
    service = KnowledgeService(
        SqlAlchemyUnitOfWork(db_session),
    )
    request = CreateKnowledgeRequest(
        title="Invoice duplicate validation",
        technology="Python",
        module="Invoice Processing",
        problem="Duplicate invoices were being submitted",
        solution="Added duplicate invoice validation",
    )

    with pytest.raises(DefaultProjectNotFoundError):
        service.create_knowledge(request)

    record_count_after = db_session.scalar(
        select(func.count()).select_from(ImplementationRecord)
    )
    assert record_count_after == 0


def test_settings_no_longer_expose_default_project_id():
    assert not hasattr(settings, "DEFAULT_PROJECT_ID")


def test_soft_deleted_default_project_is_rejected(
    db_session,
    test_project,
    monkeypatch,
):
    monkeypatch.setattr(
        settings,
        "DEFAULT_PROJECT_NAME",
        test_project.name,
    )
    test_project.is_deleted = True
    test_project.deleted_at = datetime.now(UTC)
    test_project.deleted_by = "test-user"
    db_session.flush()
    db_session.commit()
    service = KnowledgeService(
        SqlAlchemyUnitOfWork(db_session),
    )
    request = CreateKnowledgeRequest(
        title="Invoice duplicate validation",
        technology="Python",
        module="Invoice Processing",
        problem="Duplicate invoices were being submitted",
        solution="Added duplicate invoice validation",
    )

    with pytest.raises(DefaultProjectNotFoundError):
        service.create_knowledge(request)


def test_unrelated_active_project_is_not_a_fallback(
    db_session,
    test_project,
    monkeypatch,
):
    monkeypatch.setattr(
        settings,
        "DEFAULT_PROJECT_NAME",
        "Different configured project",
    )
    service = KnowledgeService(
        SqlAlchemyUnitOfWork(db_session),
    )
    request = CreateKnowledgeRequest(
        title="Invoice duplicate validation",
        technology="Python",
        module="Invoice Processing",
        problem="Duplicate invoices were being submitted",
        solution="Added duplicate invoice validation",
    )

    with pytest.raises(DefaultProjectNotFoundError):
        service.create_knowledge(request)


def test_get_all_knowledge():
    repository = create_autospec(KnowledgeRepository)
    service, _ = create_service(repository)

    repository.get_all.return_value = [
        create_mock_record(),
        create_mock_record(
            id=2,
            title="Customer notification retry",
        ),
    ]

    result = service.get_all_knowledge()

    assert len(result) == 2
    assert all(isinstance(record, KnowledgeResponse) for record in result)
    assert result[0].id == 1
    assert result[1].id == 2

    repository.get_all.assert_called_once()


def test_get_knowledge_by_id():
    repository = create_autospec(KnowledgeRepository)
    service, _ = create_service(repository)

    repository.get_by_id.return_value = create_mock_record()

    result = service.get_knowledge_by_id(1)

    assert isinstance(result, KnowledgeResponse)
    assert result.id == 1
    assert result.title == "Invoice duplicate validation"

    repository.get_by_id.assert_called_once_with(1)


def test_get_non_existing_knowledge():
    repository = create_autospec(KnowledgeRepository)
    service, _ = create_service(repository)

    repository.get_by_id.return_value = None

    with pytest.raises(KnowledgeNotFoundError, match="999"):
        service.get_knowledge_by_id(999)

    repository.get_by_id.assert_called_once_with(999)


def test_update_knowledge():
    repository = create_autospec(KnowledgeRepository)
    service, uow = create_service(repository)

    request = UpdateKnowledgeRequest(
        title="Updated invoice validation",
        technology="Python",
        module="Invoice Processing",
        problem="Duplicate invoices were being submitted",
        solution="Added improved duplicate invoice validation",
    )

    repository.update.return_value = create_mock_record(
        title=request.title,
        solution=request.solution,
    )

    result = service.update_knowledge(1, request)

    assert isinstance(result, KnowledgeResponse)
    assert result.title == request.title
    assert result.solution == request.solution

    repository.update.assert_called_once_with(
        1,
        request.model_dump(),
    )
    uow.transaction.assert_called_once()


def test_update_non_existing_knowledge():
    repository = create_autospec(KnowledgeRepository)
    service, uow = create_service(repository)

    repository.update.return_value = None

    request = UpdateKnowledgeRequest(
        title="Updated invoice validation",
        technology="Python",
        module="Invoice Processing",
        problem="Duplicate invoices were being submitted",
        solution="Added improved duplicate invoice validation",
    )

    with pytest.raises(KnowledgeNotFoundError, match="999"):
        service.update_knowledge(999, request)

    uow.transaction.assert_called_once()


def test_delete_knowledge():
    repository = create_autospec(KnowledgeRepository)
    service, uow = create_service(repository)

    repository.soft_delete.return_value = True

    result = service.delete_knowledge(1, "test-user")

    assert result is None

    repository.soft_delete.assert_called_once_with(
        1,
        "test-user",
    )
    uow.transaction.assert_called_once()


def test_delete_non_existing_knowledge():
    repository = create_autospec(KnowledgeRepository)
    service, uow = create_service(repository)

    repository.soft_delete.return_value = False

    with pytest.raises(KnowledgeNotFoundError, match="999"):
        service.delete_knowledge(999, "test-user")

    repository.soft_delete.assert_called_once_with(
        999,
        "test-user",
    )
    uow.transaction.assert_called_once()


def test_create_propagates_repository_failure_to_transaction_boundary():
    repository = create_autospec(KnowledgeRepository)
    service, uow = create_service(repository)
    failure = RuntimeError("write failed")
    repository.add.side_effect = failure
    request = CreateKnowledgeRequest(
        title="Invoice duplicate validation",
        technology="Python",
        module="Invoice Processing",
        problem="Duplicate invoices were being submitted",
        solution="Added duplicate invoice validation",
    )

    with pytest.raises(RuntimeError, match="write failed") as raised:
        service.create_knowledge(request)

    uow.transaction.assert_called_once()
    transaction = uow.transaction.return_value
    assert transaction.entered
    assert transaction.exception is failure
    assert raised.value is failure


def test_foreign_key_failure_rolls_back_partial_write(db_session, monkeypatch):
    uow = SqlAlchemyUnitOfWork(db_session)
    service = KnowledgeService(uow)
    monkeypatch.setattr(
        uow.projects,
        "get_active_id_by_name",
        lambda *_: 999999,
    )
    request = CreateKnowledgeRequest(
        title="Invoice duplicate validation",
        technology="Python",
        module="Invoice Processing",
        problem="Duplicate invoices were being submitted",
        solution="Added duplicate invoice validation",
    )

    with pytest.raises(IntegrityError):
        service.create_knowledge(request)

    record_count = db_session.scalar(
        select(func.count()).select_from(ImplementationRecord)
    )
    assert record_count == 0
