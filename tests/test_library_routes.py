from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from file_service.library_routes import create_library_routes
from file_service.backend import AccessDenied, BackendUnavailable
from file_service.library import DocumentNotFound


HEADERS = {
    "Authorization": "Bearer test-token",
    "X-Actor-Id": "user-1",
    "X-Trace-Id": "trace-1",
}

PATHS = [
    "/internal/v1/files?scope_kind=personal",
    "/internal/v1/files/file-1",
    "/internal/v1/files/file-1/download",
    "/internal/v1/files/file-1/preview",
    "/internal/v1/knowledge",
    "/internal/v1/knowledge/file-1",
    "/internal/v1/knowledge/file-1/download",
]


@pytest.fixture
def components():
    listing = AsyncMock()
    details = AsyncMock()
    content = AsyncMock()

    app = FastAPI()
    app.include_router(
        create_library_routes(
            listing, details, content, "test-token"
        )
    )

    return TestClient(app), listing, details, content


@pytest.mark.parametrize("path", PATHS)
def test_unauthorized(path, components):
    client, listing, details, content = components

    headers = {
        **HEADERS,
        "Authorization": "Bearer wrong-token",
    }

    response = client.get(path, headers=headers)

    assert response.status_code == 401
    assert not listing.mock_calls
    assert not details.mock_calls
    assert not content.mock_calls


@pytest.mark.parametrize("path", PATHS)
def test_missing_actor(path, components):
    client, listing, details, content = components

    headers = {
        key: value
        for key, value in HEADERS.items()
        if key != "X-Actor-Id"
    }

    response = client.get(path, headers=headers)

    assert response.status_code == 422
    assert not listing.mock_calls
    assert not details.mock_calls
    assert not content.mock_calls


@pytest.mark.parametrize(
    "error,status",
    [
        (AccessDenied, 403),
        (DocumentNotFound, 404),
        (BackendUnavailable, 503),
    ],
)
def test_document_errors(error, status, components):
    client, listing, details, content = components

    details.get_document.side_effect = error()

    response = client.get(
        "/internal/v1/files/file-1",
        headers=HEADERS,
    )

    assert response.status_code == status


from file_service.library_models import FileInfo, FilePage, Scope


def make_info(kind="personal"):
    return FileInfo(
        file_id="file-1",
        filename="test.txt",
        size_bytes=5,
        media_type="text/plain",
        scope=Scope(kind=kind),
        text_status="ready",
        index_status="indexed",
        version="v1",
    )


@pytest.mark.parametrize(
    "path,kind",
    [
        ("/internal/v1/files?scope_kind=personal", "personal"),
        ("/internal/v1/knowledge", "knowledge"),
    ],
)
def test_list_success(path, kind, components):
    client, listing, details, content = components

    info = make_info(kind)
    listing.list_documents.return_value = FilePage(
        items=[info]
    )

    response = client.get(path, headers=HEADERS)

    assert response.status_code == 200
    assert response.json()["items"][0]["file_id"] == "file-1"
    assert response.json()["items"][0]["scope"]["kind"] == kind


@pytest.mark.parametrize(
    "path,kind",
    [
        ("/internal/v1/files/file-1", "personal"),
        ("/internal/v1/knowledge/file-1", "knowledge"),
    ],
)
def test_details_success(path, kind, components):
    client, listing, details, content = components

    details.get_document.return_value = make_info(kind)

    response = client.get(path, headers=HEADERS)

    assert response.status_code == 200
    assert response.json()["filename"] == "test.txt"
    assert response.json()["size_bytes"] == 5
    assert response.json()["scope"]["kind"] == kind


@pytest.mark.parametrize(
    "path,kind",
    [
        ("/internal/v1/files/file-1/download", "personal"),
        ("/internal/v1/knowledge/file-1/download", "knowledge"),
    ],
)
def test_download_success(path, kind, components):
    client, listing, details, content = components

    content.download.return_value = (
        make_info(kind), b"hello"
    )

    response = client.get(path, headers=HEADERS)

    assert response.status_code == 200
    assert response.content == b"hello"
    assert response.headers["content-type"] == "application/octet-stream"
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"


def test_preview_success(components):
    client, listing, details, content = components

    content.preview.return_value = "<script>alert(1)</script>"

    response = client.get(
        "/internal/v1/files/file-1/preview",
        headers=HEADERS,
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.text == "<script>alert(1)</script>"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert "sandbox" in response.headers["content-security-policy"]
