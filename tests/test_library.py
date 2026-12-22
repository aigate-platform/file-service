from dataclasses import replace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from file_service.backend import AccessDenied, BackendUnavailable
from file_service.library import Document, LibraryService
from file_service.library_api import create_library_router


HEADERS = {
    "Authorization": "Bearer test-token",
    "X-Trace-Id": "trace-001",
}

PARAMS = {
    "actor_id": "owner",
    "scope": '{"type":"personal"}',
}

CONTENT = b"<script>alert(1)</script>"


class Backend:
    unavailable = False

    async def check_access(self, actor_id, **kwargs):
        if self.unavailable:
            raise BackendUnavailable()
        if actor_id != "owner":
            raise AccessDenied()


class Repository:
    def __init__(self):
        self.documents = {
            ("file", "f1"): Document(
                "f1", "test.txt", "text/plain",
                len(CONTENT), "ready", "stored", "file"
            ),
            ("knowledge", "k1"): Document(
                "k1", "knowledge.txt", "text/plain",
                len(CONTENT), "ready", "stored", "knowledge"
            ),
        }

    async def list_documents(self, kind, scope):
        return [
            doc for doc in self.documents.values()
            if doc.kind == kind
        ]

    async def get_document(self, kind, document_id):
        return self.documents.get((kind, document_id))


class Storage:
    def __init__(self):
        self.calls = 0

    async def read_original(self, kind, document_id):
        self.calls += 1
        return CONTENT


@pytest.fixture
def setup():
    backend = Backend()
    repository = Repository()
    storage = Storage()

    service = LibraryService(
        backend, repository, storage
    )

    app = FastAPI()
    app.include_router(
        create_library_router(service, "test-token")
    )

    with TestClient(app) as client:
        yield client, backend, repository, storage


@pytest.mark.parametrize("path", [
    "/files",
    "/files/f1",
    "/files/f1/download",
    "/files/f1/preview",
    "/knowledge",
    "/knowledge/k1",
    "/knowledge/k1/download",
])
def test_routes(setup, path):
    client, _, _, _ = setup

    response = client.get(
        "/internal/v1" + path,
        headers=HEADERS,
        params=PARAMS,
    )

    assert response.status_code == 200


def test_metadata(setup):
    client, _, _, _ = setup

    response = client.get(
        "/internal/v1/files/f1",
        headers=HEADERS,
        params=PARAMS,
    )

    assert response.json() == {
        "id": "f1",
        "name": "test.txt",
        "media_type": "text/plain",
        "size": len(CONTENT),
        "text_stage": "ready",
    }


def test_foreign_user(setup):
    client, _, _, storage = setup

    response = client.get(
        "/internal/v1/files/f1/download",
        headers=HEADERS,
        params={**PARAMS, "actor_id": "other"},
    )

    assert response.status_code == 403
    assert storage.calls == 0


def test_hidden_document(setup):
    client, _, repository, storage = setup

    key = ("file", "f1")
    repository.documents[key] = replace(
        repository.documents[key],
        status="hidden",
    )

    response = client.get(
        "/internal/v1/files/f1/download",
        headers=HEADERS,
        params=PARAMS,
    )

    assert response.status_code == 404
    assert storage.calls == 0


def test_hidden_list(setup):
    client, _, repository, _ = setup

    key = ("file", "f1")
    repository.documents[key] = replace(
        repository.documents[key],
        status="hidden",
    )

    response = client.get(
        "/internal/v1/files",
        headers=HEADERS,
        params=PARAMS,
    )

    assert response.json() == []


def test_safe_preview(setup):
    client, _, _, _ = setup

    response = client.get(
        "/internal/v1/files/f1/preview",
        headers=HEADERS,
        params=PARAMS,
    )

    assert response.content == CONTENT
    assert response.headers["content-type"].startswith(
        "text/plain"
    )
    assert response.headers["x-content-type-options"] == "nosniff"


def test_download(setup):
    client, _, _, _ = setup

    response = client.get(
        "/internal/v1/files/f1/download",
        headers=HEADERS,
        params=PARAMS,
    )

    assert response.content == CONTENT
    assert response.headers["content-disposition"].startswith(
        "attachment"
    )


def test_unauthorized(setup):
    client, _, _, _ = setup

    response = client.get(
        "/internal/v1/files",
        params=PARAMS,
    )

    assert response.status_code == 401


def test_backend_unavailable(setup):
    client, backend, _, storage = setup
    backend.unavailable = True

    response = client.get(
        "/internal/v1/files/f1/download",
        headers=HEADERS,
        params=PARAMS,
    )

    assert response.status_code == 503
    assert storage.calls == 0


def test_unsupported_preview(setup):
    client, _, repository, _ = setup

    key = ("file", "f1")
    repository.documents[key] = replace(
        repository.documents[key],
        name="test.pdf",
    )

    response = client.get(
        "/internal/v1/files/f1/preview",
        headers=HEADERS,
        params=PARAMS,
    )

    assert response.status_code == 415
