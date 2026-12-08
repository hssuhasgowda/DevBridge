
from datetime import UTC, datetime

import pytest

from backend.app.core.config import settings
from backend.app.repositories.knowledge_repository import KnowledgeRepository
from backend.app.repositories.project_repository import ProjectRepository


def test_add_knowledge(db_session, test_project, monkeypatch):
    repository = KnowledgeRepository(db_session)
    monkeypatch.setattr(
        db_session,
        "commit",
        lambda: pytest.fail("Repository must not commit"),
    )
    monkeypatch.setattr(
        db_session,
        "rollback",
        lambda: pytest.fail("Repository must not roll back"),
    )

    knowledge_data = {
        "project_id": test_project.id,
        "title": "Invoice duplicate validation",
        "technology": "Python",
        "module": "Invoice Processing",
        "problem": "Duplicate invoices were being submitted",
        "solution": "Added duplicate invoice validation",
    }

    result = repository.add(knowledge_data)

    assert result.id is not None
    assert result.project_id == test_project.id
    assert result.title == "Invoice duplicate validation"
    assert result.technology == "Python"


def test_update_and_soft_delete_do_not_manage_transactions(
    db_session,
    test_project,
    monkeypatch,
):
    repository = KnowledgeRepository(db_session)
    monkeypatch.setattr(
        db_session,
        "commit",
        lambda: pytest.fail("Repository must not commit"),
    )
    monkeypatch.setattr(
        db_session,
        "rollback",
        lambda: pytest.fail("Repository must not roll back"),
    )
    record = repository.add(
        {
            "project_id": test_project.id,
            "title": "Invoice duplicate validation",
            "technology": "Python",
            "module": "Invoice Processing",
            "problem": "Duplicate invoices were being submitted",
            "solution": "Added duplicate invoice validation",
        }
    )

    updated = repository.update(
        record.id,
        {"title": "Updated invoice validation"},
    )
    deleted = repository.soft_delete(record.id, "test-user")

    assert updated is record
    assert updated.title == "Updated invoice validation"
    assert deleted is True


def test_get_active_project_id_by_name(db_session, test_project):
    repository = ProjectRepository(db_session)

    assert repository.get_active_id_by_name(
        settings.DEFAULT_PROJECT_NAME
    ) == test_project.id


def test_get_active_project_id_by_name_excludes_soft_deleted_project(
    db_session,
    test_project,
):
    repository = ProjectRepository(db_session)
    test_project.is_deleted = True
    test_project.deleted_at = datetime.now(UTC)
    test_project.deleted_by = "test-user"
    db_session.flush()

    assert repository.get_active_id_by_name(test_project.name) is None


def test_get_knowledge_by_id(db_session, test_project):
    repository = KnowledgeRepository(db_session)

    knowledge_data = {
        "project_id": test_project.id,
        "title": "Invoice duplicate validation",
        "technology": "Python",
        "module": "Invoice Processing",
        "problem": "Duplicate invoices were being submitted",
        "solution": "Added duplicate invoice validation",
    }

    created_record = repository.add(knowledge_data)

    result = repository.get_by_id(created_record.id)

    assert result is not None
    assert result.id == created_record.id
    assert result.title == created_record.title


def test_get_non_existing_knowledge(db_session):
    repository = KnowledgeRepository(db_session)

    result = repository.get_by_id(999999)

    assert result is None


def test_soft_delete_knowledge(db_session, test_project):
    repository = KnowledgeRepository(db_session)

    knowledge_data = {
        "project_id": test_project.id,
        "title": "Invoice duplicate validation",
        "technology": "Python",
        "module": "Invoice Processing",
        "problem": "Duplicate invoices were being submitted",
        "solution": "Added duplicate invoice validation",
    }

    created_record = repository.add(knowledge_data)

    result = repository.soft_delete(
        created_record.id,
        "test-user",
    )

    assert result is True
    assert created_record.is_deleted is True
    assert created_record.deleted_at is not None
    assert created_record.deleted_by == "test-user"
    assert repository.get_by_id(created_record.id) is None


def test_get_all_excludes_deleted_records(db_session, test_project):
    repository = KnowledgeRepository(db_session)

    knowledge_data = {
        "project_id": test_project.id,
        "title": "Invoice duplicate validation",
        "technology": "Python",
        "module": "Invoice Processing",
        "problem": "Duplicate invoices were being submitted",
        "solution": "Added duplicate invoice validation",
    }

    created_record = repository.add(knowledge_data)

    repository.soft_delete(created_record.id, "test-user")

    result = repository.get_all()

    assert all(record.id != created_record.id for record in result)
