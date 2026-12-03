
def create_knowledge_payload():
    """Return a valid knowledge creation request."""

    return {
        "title": "Invoice duplicate validation",
        "technology": "Python",
        "module": "Invoice Processing",
        "problem": "Duplicate invoices were being submitted",
        "solution": "Added duplicate invoice validation",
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


def test_update_non_existing_knowledge(client):
    payload = create_knowledge_payload()

    response = client.put(
        "/knowledge/999999",
        json=payload,
    )

    assert response.status_code == 404


def test_delete_knowledge(client):
    payload = create_knowledge_payload()

    create_response = client.post("/knowledge", json=payload)

    knowledge_id = create_response.json()["id"]

    response = client.delete(f"/knowledge/{knowledge_id}")

    assert response.status_code == 204

    get_response = client.get(f"/knowledge/{knowledge_id}")

    assert get_response.status_code == 404


def test_delete_non_existing_knowledge(client):
    response = client.delete("/knowledge/999999")

    assert response.status_code == 404
