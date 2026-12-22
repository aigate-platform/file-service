from fastapi.testclient import TestClient
from file_service.app import create_app


def test_all_anastasia_routes(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
    monkeypatch.setenv("BACKEND_URL", "http://localhost:8001")
    monkeypatch.setenv("BACKEND_TOKEN", "test-token")
    monkeypatch.setenv("FILE_SERVICE_TOKEN", "test-token")

    app = create_app()
    client = TestClient(app)

    response = client.get("/openapi.json")
    assert response.status_code == 200

    paths = response.json()["paths"]

    expected = {
        ("POST", "/internal/v1/files/bind"),
        ("GET", "/internal/v1/files"),
        ("GET", "/internal/v1/files/{id}"),
        ("GET", "/internal/v1/files/{id}/download"),
        ("GET", "/internal/v1/files/{id}/preview"),
        ("GET", "/internal/v1/knowledge"),
        ("GET", "/internal/v1/knowledge/{id}"),
        ("GET", "/internal/v1/knowledge/{id}/download"),
        ("GET", "/internal/v1/skills"),
        ("POST", "/internal/v1/skills"),
        ("GET", "/internal/v1/skills/{id}"),
        ("PATCH", "/internal/v1/skills/{id}"),
        ("DELETE", "/internal/v1/skills/{id}"),
        ("POST", "/internal/v1/skills/read"),
    }

    actual = {
        (method.upper(), path)
        for path, methods in paths.items()
        for method in methods
    }

    assert expected <= actual, expected - actual
