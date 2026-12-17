
import logging
from datetime import UTC, datetime
from unittest.mock import Mock

from backend.app.api.routes.knowledge import (
    delete_knowledge as delete_knowledge_route,
)
from backend.app.core.actors import SYSTEM_ACTOR_ID
from backend.app.core.config import settings
from backend.app.main import app
from backend.app.models.implementation_record import ImplementationRecord


def create_knowledge_payload():
    """Return a valid knowledge creation request."""

    return {
        "title": "Invoice duplicate validation",
        "technology": "Python",
        "module": "Invoice Processing",
        "problem": "Duplicate invoices were being submitted",
        "solution": "Added duplicate invoice validation",
    }


def test_api_routes_preserve_paths_and_methods():
    routes = {
        (path, method.upper())
        for path, path_item in app.openapi()["paths"].items()
        for method in path_item
        if method != "parameters"
    }

    assert routes == {
        ("/health", "GET"),
        ("/knowledge", "POST"),
        ("/knowledge", "GET"),
        ("/knowledge/{knowledge_id}", "GET"),
        ("/knowledge/{knowledge_id}", "PUT"),
        ("/knowledge/{knowledge_id}", "DELETE"),
        ("/documents", "POST"),
        ("/documents/{document_id}/reconcile", "POST"),
        ("/search", "POST"),
        ("/ask", "POST"),
        ("/conversations/{conversation_id}", "GET"),
        ("/conversations/{conversation_id}", "DELETE"),
    }


def test_missing_default_project_returns_structured_error(
    client,
    monkeypatch,
    caplog,
):
    caplog.set_level(logging.ERROR, logger="backend.app.main")
    monkeypatch.setattr(
        settings,
        "DEFAULT_PROJECT_NAME",
        "Missing configured project",
    )

    response = client.post(
        "/knowledge",
        json=create_knowledge_payload(),
    )

    assert response.status_code == 500
    assert response.json() == {
        "detail": {
            "code": "default_project_not_found",
            "message": "The configured default project is unavailable.",
        }
    }
    logger_records = [
        record
        for record in caplog.records
        if record.name == "backend.app.main"
    ]
    error_records = [
        record
        for record in logger_records
        if record.levelno == logging.ERROR
    ]
    assert error_records
    log_record = error_records[0]
    assert log_record.levelno == logging.ERROR
    assert (
        "Default project resolution failed. Restore an active project "
        "matching DEFAULT_PROJECT_NAME before creating knowledge."
    ) in log_record.getMessage()
    logged_messages = " ".join(
        record.getMessage() for record in logger_records
    ).lower()
    assert "password" not in logged_messages
    assert "postgresql" not in logged_messages
    assert "traceback" not in logged_messages


def test_soft_deleted_default_project_returns_structured_error(
    client,
    db_session,
    test_project,
):
    test_project.is_deleted = True
    test_project.deleted_at = datetime.now(UTC)
    test_project.deleted_by = "test-user"
    db_session.flush()
    db_session.commit()

    response = client.post(
        "/knowledge",
        json=create_knowledge_payload(),
    )

    assert response.status_code == 500
    assert response.json() == {
        "detail": {
            "code": "default_project_not_found",
            "message": "The configured default project is unavailable.",
        }
    }


def test_health_check(client):
    response = client.get("/health")

    assert response.status_code == 200

    assert response.json() == {
        "status": "healthy",
        "application": "DevBridge",
    }


def test_create_knowledge(client):
    payload = create_knowledge_payload()

    response = client.post("/knowledge", json=payload)

    assert response.status_code == 201

    result = response.json()

    assert result["id"] is not None
    assert result["title"] == payload["title"]
    assert result["technology"] == payload["technology"]


def test_get_all_knowledge(client):
    payload = create_knowledge_payload()

    create_response = client.post("/knowledge", json=payload)

    assert create_response.status_code == 201

    response = client.get("/knowledge")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["title"] == payload["title"]


def test_get_knowledge_by_id(client):
    payload = create_knowledge_payload()

    create_response = client.post("/knowledge", json=payload)

    knowledge_id = create_response.json()["id"]

    response = client.get(f"/knowledge/{knowledge_id}")

    assert response.status_code == 200
    assert response.json()["id"] == knowledge_id


def test_get_non_existing_knowledge(client):
    response = client.get("/knowledge/999999")

    assert response.status_code == 404


def test_create_knowledge_with_invalid_data(client):
    payload = create_knowledge_payload()
    payload["title"] = "Bad"

    response = client.post("/knowledge", json=payload)

    assert response.status_code == 422


def test_update_knowledge(client):
    payload = create_knowledge_payload()

    create_response = client.post("/knowledge", json=payload)

    knowledge_id = create_response.json()["id"]

    updated_payload = {
        **payload,
        "title": "Updated invoice duplicate validation",
        "solution": "Added improved duplicate invoice validation",
    }

    response = client.put(
        f"/knowledge/{knowledge_id}",
        json=updated_payload,
    )

    assert response.status_code == 200
    assert response.json()["id"] == knowledge_id
    assert response.json()["title"] == updated_payload["title"]
    assert response.json()["solution"] == updated_payload["solution"]


def test_read_write_read_uses_request_scoped_sessions(client):
    payload = create_knowledge_payload()
    create_response = client.post("/knowledge", json=payload)
    knowledge_id = create_response.json()["id"]

    list_response = client.get("/knowledge")
    assert list_response.status_code == 200
    assert any(
        record["id"] == knowledge_id for record in list_response.json()
    )

    updated_payload = {
        **payload,
        "title": "Updated after a read request",
        "solution": "The subsequent read sees the committed update.",
    }
    update_response = client.put(
        f"/knowledge/{knowledge_id}",
        json=updated_payload,
    )
    assert update_response.status_code == 200
    assert update_response.json()["title"] == updated_payload["title"]

    get_response = client.get(f"/knowledge/{knowledge_id}")
    assert get_response.status_code == 200
    assert get_response.json()["title"] == updated_payload["title"]


def test_update_non_existing_knowledge(client):
    payload = create_knowledge_payload()

    response = client.put(
        "/knowledge/999999",
        json=payload,
    )

    assert response.status_code == 404


def test_delete_knowledge(client, db_session):
    payload = create_knowledge_payload()

    create_response = client.post("/knowledge", json=payload)

    knowledge_id = create_response.json()["id"]

    response = client.delete(f"/knowledge/{knowledge_id}")

    assert response.status_code == 204
    record = db_session.get(ImplementationRecord, knowledge_id)
    assert record is not None
    assert record.is_deleted is True
    assert record.deleted_at is not None
    assert record.deleted_by == SYSTEM_ACTOR_ID

    get_response = client.get(f"/knowledge/{knowledge_id}")

    assert get_response.status_code == 404


def test_delete_route_passes_system_actor():
    service = Mock()

    result = delete_knowledge_route(knowledge_id=42, service=service)

    assert result is None
    service.delete_knowledge.assert_called_once_with(
        42,
        deleted_by=SYSTEM_ACTOR_ID,
    )


def test_delete_non_existing_knowledge(client):
    response = client.delete("/knowledge/999999")

    assert response.status_code == 404
