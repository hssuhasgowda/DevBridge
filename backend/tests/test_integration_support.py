from unittest.mock import MagicMock, Mock

import pytest

from backend.app.services.knowledge_service import KnowledgeNotFoundError
from backend.tests import integration_support
from backend.tests.integration_support import (
    DELETED,
    FAILED,
    INTEGRATION_CLEANUP_ACTOR,
    NOT_FOUND,
    NOTHING_TO_CLEAN,
    STILL_ACTIVE,
    UNEXPECTED_ACTOR,
    cleanup_integration_record,
)


def make_factory(record):
    """Return a session factory whose sessions return ``record`` on scalar()."""

    session = MagicMock()
    session.__enter__.return_value = session
    session.__exit__.return_value = False
    session.scalar.return_value = record
    return Mock(return_value=session), session


def deleted_record(deleted_by=INTEGRATION_CLEANUP_ACTOR, is_deleted=True):
    record = Mock()
    record.is_deleted = is_deleted
    record.deleted_by = deleted_by
    return record


@pytest.fixture
def service(monkeypatch):
    service_class = Mock()
    monkeypatch.setattr(integration_support, "KnowledgeService", service_class)
    monkeypatch.setattr(integration_support, "SqlAlchemyUnitOfWork", Mock())
    return service_class.return_value


def test_no_record_means_nothing_to_clean_up(service):
    factory, _ = make_factory(None)

    result = cleanup_integration_record(factory, None)

    assert result.status == NOTHING_TO_CLEAN
    assert result.message is None and not result.may_have_leaked
    factory.assert_not_called()
    service.delete_knowledge.assert_not_called()


def test_successful_cleanup_deletes_only_the_given_record_and_verifies(service):
    factory, _ = make_factory(deleted_record())

    result = cleanup_integration_record(factory, 42)

    assert result.status == DELETED
    assert result.message is None and not result.may_have_leaked
    service.delete_knowledge.assert_called_once_with(
        42,
        deleted_by=INTEGRATION_CLEANUP_ACTOR,
    )


def test_record_not_found_during_cleanup_is_not_reported_as_leaked(service):
    service.delete_knowledge.side_effect = KnowledgeNotFoundError("gone")
    factory, _ = make_factory(None)

    result = cleanup_integration_record(factory, 11)

    assert result.status == NOT_FOUND
    assert not result.may_have_leaked
    assert "id=11" in result.message and "did not leak" in result.message
    assert "leaked into" not in result.message


def test_cleanup_exception_is_reported_not_raised(service):
    service.delete_knowledge.side_effect = RuntimeError("password=secret")
    factory, _ = make_factory(deleted_record())

    result = cleanup_integration_record(factory, 42)

    assert result.status == FAILED and result.may_have_leaked
    assert "id=42" in result.message
    assert "devbridge_integration_test_db" in result.message
    assert "RuntimeError" in result.message
    assert "secret" not in result.message


def test_verification_exception_is_reported_not_raised(service):
    factory, session = make_factory(None)
    session.scalar.side_effect = RuntimeError("password=secret")

    result = cleanup_integration_record(factory, 13)

    assert result.status == FAILED and result.may_have_leaked
    assert "id=13" in result.message and "secret" not in result.message


def test_record_still_active_after_cleanup_is_reported_as_leaked(service):
    factory, _ = make_factory(deleted_record(is_deleted=False))

    result = cleanup_integration_record(factory, 7)

    assert result.status == STILL_ACTIVE and result.may_have_leaked
    assert "id=7" in result.message and "still active" in result.message


def test_record_with_unexpected_actor_is_reported_but_not_as_leaked(service):
    factory, _ = make_factory(deleted_record(deleted_by="another-actor"))

    result = cleanup_integration_record(factory, 9)

    assert result.status == UNEXPECTED_ACTOR and not result.may_have_leaked
    assert "id=9" in result.message and "did not leak" in result.message


def test_missing_record_when_verifying_is_not_reported_as_leaked(service):
    factory, _ = make_factory(None)

    result = cleanup_integration_record(factory, 5)

    assert result.status == NOT_FOUND and not result.may_have_leaked
    assert "id=5" in result.message and "did not leak" in result.message


def test_cleanup_exception_text_is_never_exposed(service):
    service.delete_knowledge.side_effect = RuntimeError("password=secret")
    factory, _ = make_factory(deleted_record())

    result = cleanup_integration_record(factory, 42)

    assert "id=42" in result.message
    assert "RuntimeError" in result.message
    assert "secret" not in result.message
