from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from file_service.backend import (
    AccessDenied,
    BackendUnavailable,
)
from file_service.library import DocumentNotFound
from file_service.library_details import LibraryDetails
from file_service.library_models import FileInfo, Scope


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def record():
    return SimpleNamespace(
        uploader_id="user-1",
        info=FileInfo(
            file_id="file-1",
            filename="test.txt",
            size_bytes=10,
            media_type="text/plain",
            scope=Scope(kind="personal"),
            text_status="ready",
            index_status="indexed",
            version="v1",
        ),
    )


@pytest.mark.anyio
async def test_get_document(record):
    backend = AsyncMock()
    repository = AsyncMock()
    repository.get_document.return_value = record

    service = LibraryDetails(backend, repository)

    result = await service.get_document(
        "file", "file-1", "user-1", "trace-1"
    )

    assert result == record.info
    backend.check_access.assert_awaited_once()


@pytest.mark.anyio
async def test_missing_document():
    backend = AsyncMock()
    repository = AsyncMock()
    repository.get_document.return_value = None

    service = LibraryDetails(backend, repository)

    with pytest.raises(DocumentNotFound):
        await service.get_document(
            "file", "missing", "user-1", "trace-1"
        )

    backend.check_access.assert_not_called()


@pytest.mark.anyio
async def test_foreign_personal_document(record):
    backend = AsyncMock()
    backend.check_access.side_effect = AccessDenied()

    repository = AsyncMock()
    repository.get_document.return_value = record

    service = LibraryDetails(backend, repository)

    with pytest.raises(AccessDenied):
        await service.get_document(
            "file", record.info.file_id,
            "foreign-user", "trace-1",
        )

    backend.check_access.assert_awaited_once()

    payload = backend.check_access.call_args.kwargs

    assert payload["actor_id"] == "foreign-user"
    assert payload["owner_id"] == record.uploader_id


@pytest.mark.anyio
@pytest.mark.parametrize(
    "error", [AccessDenied, BackendUnavailable]
)
async def test_backend_error(record, error):
    backend = AsyncMock()
    repository = AsyncMock()

    repository.get_document.return_value = record
    backend.check_access.side_effect = error()

    service = LibraryDetails(backend, repository)

    with pytest.raises(error):
        await service.get_document(
            "file", "file-1", "user-1", "trace-1"
        )


@pytest.mark.anyio
async def test_knowledge_document(record):
    backend = AsyncMock()
    repository = AsyncMock()

    record.info.scope = Scope(kind="knowledge")
    repository.get_document.return_value = record

    service = LibraryDetails(backend, repository)

    result = await service.get_document(
        "knowledge", "file-1", "user-2", "trace-1"
    )

    assert result.scope.kind == "knowledge"
    backend.check_access.assert_awaited_once()


@pytest.mark.anyio
async def test_wrong_document_kind(record):
    backend = AsyncMock()
    repository = AsyncMock()
    repository.get_document.return_value = record

    service = LibraryDetails(backend, repository)

    with pytest.raises(DocumentNotFound):
        await service.get_document(
            "knowledge", "file-1", "user-1", "trace-1"
        )

    backend.check_access.assert_not_called()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "context",
    [
        {"owner_id": "user-1"},
        {"incident_id": "incident-1"},
    ],
)
@pytest.mark.parametrize("allowed", [True, False])
async def test_staff_access(record, context, allowed):
    backend = AsyncMock()
    repository = AsyncMock()
    repository.get_document.return_value = record

    if not allowed:
        backend.check_access.side_effect = AccessDenied()

    service = LibraryDetails(backend, repository)

    async def read():
        return await service.get_document(
            "file", "file-1",
            "staff-1", "trace-1",
            **context,
        )

    if allowed:
        assert await read() == record.info
    else:
        with pytest.raises(AccessDenied):
            await read()

    payload = backend.check_access.call_args.kwargs

    assert payload["actor_id"] == "staff-1"

    for key, value in context.items():
        assert payload[key] == value


@pytest.mark.anyio
async def test_wrong_owner(record):
    backend = AsyncMock()
    repository = AsyncMock()
    repository.get_document.return_value = record

    service = LibraryDetails(backend, repository)

    with pytest.raises(AccessDenied):
        await service.get_document(
            "file", "file-1",
            "staff-1", "trace-1",
            owner_id="wrong-owner",
        )

    backend.check_access.assert_not_called()


@pytest.mark.anyio
@pytest.mark.parametrize("allowed", [True, False])
async def test_deleted_document_access(record, allowed):
    backend = AsyncMock()
    repository = AsyncMock()
    repository.get_document.return_value = record

    if not allowed:
        backend.check_access.side_effect = AccessDenied()

    service = LibraryDetails(backend, repository)

    async def read():
        return await service.get_document(
            "file", "file-1",
            "staff-1", "trace-1",
            owner_id="user-1",
            include_deleted=True,
        )

    if allowed:
        assert await read() == record.info
    else:
        with pytest.raises(AccessDenied):
            await read()

    repository.get_document.assert_awaited_once_with(
        "file", "file-1",
        include_deleted=True,
    )

    payload = backend.check_access.call_args.kwargs

    assert payload["include_deleted"] is True
    assert payload["actor_id"] == "staff-1"
    assert payload["owner_id"] == "user-1"


@pytest.mark.anyio
async def test_deleted_knowledge_denied():
    backend = AsyncMock()
    repository = AsyncMock()

    service = LibraryDetails(backend, repository)

    with pytest.raises(AccessDenied):
        await service.get_document(
            "knowledge", "file-1",
            "staff-1", "trace-1",
            include_deleted=True,
        )

    repository.get_document.assert_not_called()
    backend.check_access.assert_not_called()


@pytest.mark.anyio
async def test_admin_owner_resolved_automatically(record):
    backend = AsyncMock()
    repository = AsyncMock()

    repository.get_document.return_value = record

    service = LibraryDetails(backend, repository)

    result = await service.get_document(
        "file",
        record.info.file_id,
        "admin-1",
        "trace-1",
    )

    assert result == record.info

    backend.check_access.assert_awaited_once()

    payload = backend.check_access.call_args.kwargs

    assert payload["actor_id"] == "admin-1"
    assert payload["owner_id"] == record.uploader_id
    assert payload["action"] == "read"
    assert payload["sources"][0]["source_id"] == (
        record.info.file_id
    )
