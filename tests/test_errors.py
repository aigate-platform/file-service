import pytest

from fastapi.testclient import TestClient
from file_service.app import create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv(
        "BACKEND_URL", "http://backend.test"
    )
    monkeypatch.setenv("BACKEND_TOKEN", "test-backend")
    monkeypatch.setenv("FILE_SERVICE_TOKEN", "test-file")
    monkeypatch.setenv("DATABASE_URL", "dbname=test")

    return TestClient(create_app())


def test_unauthorized_error(client):
    response = client.get(
        "/internal/v1/skills",
        headers={"X-Trace-Id": "trace-1"},
    )

    assert response.status_code == 401
    assert response.json() == {
        "code": "UNAUTHORIZED",
        "message": "Unauthorized",
        "trace_id": "trace-1",
    }


def test_missing_actor_error(client):
    response = client.get(
        "/internal/v1/skills",
        headers={
            "Authorization": "Bearer test-file",
            "X-Trace-Id": "trace-2",
        },
    )

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"
    assert response.json()["trace_id"] == "trace-2"


def test_validation_error(client):
    response = client.post(
        "/internal/v1/skills",
        headers={
            "Authorization": "Bearer test-file",
            "X-Actor-Id": "user-1",
            "X-Trace-Id": "trace-3",
        },
        json={"name": ""},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert response.json()["trace_id"] == "trace-3"


def test_generated_trace_id(client):
    response = client.get("/internal/v1/skills")

    assert response.status_code == 401
    assert response.json()["trace_id"]


def test_request_id_in_error(client):
    response = client.post(
        "/internal/v1/skills/read",
        headers={
            "X-Trace-Id": "trace-4",
            "X-Request-Id": "request-1",
        },
        json={"skill_ids": []},
    )

    assert response.status_code == 401
    assert response.json()["request_id"] == "request-1"
