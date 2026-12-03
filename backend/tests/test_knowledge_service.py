
from types import SimpleNamespace
from unittest.mock import create_autospec

import pytest

from backend.app.core.config import settings
from backend.app.repositories.knowledge_repository import KnowledgeRepository
from backend.app.schemas.knowledge_schema import (
    CreateKnowledgeRequest,
    UpdateKnowledgeRequest,
    KnowledgeResponse,
)
from backend.app.services.knowledge_service import (
    KnowledgeService,
    KnowledgeNotFoundError,
)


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
    service = KnowledgeService(repository)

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
    expected_data["project_id"] = settings.DEFAULT_PROJECT_ID

    repository.add.assert_called_once_with(expected_data)


def test_get_all_knowledge():
    repository = create_autospec(KnowledgeRepository)
    service = KnowledgeService(repository)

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
    service = KnowledgeService(repository)

    repository.get_by_id.return_value = create_mock_record()

    result = service.get_knowledge_by_id(1)

    assert isinstance(result, KnowledgeResponse)
    assert result.id == 1
    assert result.title == "Invoice duplicate validation"

    repository.get_by_id.assert_called_once_with(1)


def test_get_non_existing_knowledge():
    repository = create_autospec(KnowledgeRepository)
    service = KnowledgeService(repository)

    repository.get_by_id.return_value = None

    with pytest.raises(KnowledgeNotFoundError, match="999"):
        service.get_knowledge_by_id(999)

    repository.get_by_id.assert_called_once_with(999)


def test_update_knowledge():
    repository = create_autospec(KnowledgeRepository)
    service = KnowledgeService(repository)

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


def test_update_non_existing_knowledge():
    repository = create_autospec(KnowledgeRepository)
    service = KnowledgeService(repository)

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


def test_delete_knowledge():
    repository = create_autospec(KnowledgeRepository)
    service = KnowledgeService(repository)

    repository.soft_delete.return_value = True

    result = service.delete_knowledge(1, "test-user")

    assert result is None

    repository.soft_delete.assert_called_once_with(
        1,
        "test-user",
    )


def test_delete_non_existing_knowledge():
    repository = create_autospec(KnowledgeRepository)
    service = KnowledgeService(repository)

    repository.soft_delete.return_value = False

    with pytest.raises(KnowledgeNotFoundError, match="999"):
        service.delete_knowledge(999, "test-user")

    repository.soft_delete.assert_called_once_with(
        999,
        "test-user",
    )
