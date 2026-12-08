import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend.app.core.config import settings
from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.models import ImplementationRecord, Project


def knowledge_data(project_id: int, title: str) -> dict[str, object]:
    return {
        "project_id": project_id,
        "title": title,
        "technology": "Python",
        "module": "Transaction tests",
        "problem": "A test validates transaction ownership behavior.",
        "solution": "The Unit of Work controls commit and rollback.",
    }


def test_repositories_share_the_exact_session(db_session):
    uow = SqlAlchemyUnitOfWork(db_session)

    assert uow.knowledge.db is db_session
    assert uow.projects.db is db_session


def test_successful_uow_transaction_commits(db_session, test_project):
    uow = SqlAlchemyUnitOfWork(db_session)
    title = "Unit of Work commits successfully"

    with uow.transaction():
        record = uow.knowledge.add(
            knowledge_data(test_project.id, title)
        )
        record_id = record.id

    assert not db_session.in_transaction()
    persisted_record = db_session.get(ImplementationRecord, record_id)
    assert persisted_record is not None
    assert persisted_record.title == title


def test_uow_exception_rolls_back_changes(db_session, test_project):
    uow = SqlAlchemyUnitOfWork(db_session)
    title = "Unit of Work rolls back failure"

    with pytest.raises(ValueError, match="abort operation"), uow.transaction():
        uow.knowledge.add(knowledge_data(test_project.id, title))
        raise ValueError("abort operation")

    assert not db_session.in_transaction()
    record = db_session.scalar(
        select(ImplementationRecord).where(
            ImplementationRecord.title == title
        )
    )
    assert record is None


def test_failed_multi_repository_operation_rolls_back_all_changes(
    db_session,
    test_project,
):
    uow = SqlAlchemyUnitOfWork(db_session)
    title = "Multi-repository transaction rollback"

    with pytest.raises(IntegrityError), uow.transaction():
        uow.knowledge.add(knowledge_data(test_project.id, title))
        uow.projects.add(settings.DEFAULT_PROJECT_NAME)

    assert not db_session.in_transaction()
    record = db_session.scalar(
        select(ImplementationRecord).where(
            ImplementationRecord.title == title
        )
    )
    assert record is None
    assert db_session.scalar(
        select(Project.id).where(Project.id == test_project.id)
    ) == test_project.id


def test_uow_rejects_transaction_when_session_is_already_active(
    db_session,
    test_project,
):
    uow = SqlAlchemyUnitOfWork(db_session)
    db_session.get(Project, test_project.id)

    with (
        pytest.raises(RuntimeError, match="already has an active transaction"),
        uow.transaction(),
    ):
        pytest.fail("Nested transaction body must not run")

    db_session.rollback()


def test_repositories_do_not_commit_or_roll_back(
    db_session,
    test_project,
    monkeypatch,
):
    uow = SqlAlchemyUnitOfWork(db_session)
    repository_session = uow.session
    monkeypatch.setattr(
        repository_session,
        "commit",
        lambda: pytest.fail("Repositories must not commit"),
    )
    monkeypatch.setattr(
        repository_session,
        "rollback",
        lambda: pytest.fail("Repositories must not roll back"),
    )

    uow.knowledge.add(
        knowledge_data(test_project.id, "Repository remains neutral")
    )
    uow.projects.get_active_id_by_name(settings.DEFAULT_PROJECT_NAME)
    uow.projects.add("Project repository remains neutral")
