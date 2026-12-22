from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from file_service.backend import (
    AccessDenied,
    BackendUnavailable,
)
from file_service.library_access import LibraryAccess
from file_service.library_models import FileInfo, Scope


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def record():
    return SimpleNamespace(
        info=FileInfo(
            file_id="file-1",
            filename="test.txt",
            size_bytes=10,
            media_type="text/plain",
            scope=Scope(
                kind="personal",
                chat_id="chat-1",
            ),
            text_status="ready",
            index_status="indexed",
            version="v1",
        )
    )


@pytest.mark.anyio
async def test_authorize_file(record):
    backend = AsyncMock()
    access = LibraryAccess(backend)

    await access.authorize(
        "user-1", record, "trace-1"
    )

    backend.check_access.assert_awaited_once_with(
        actor_id="user-1",
        scope={
            "kind": "personal",
            "chat_id": "chat-1",
        },
        action="read",
        trace_id="trace-1",
        sources=[{
            "kind": "file",
            "source_id": "file-1",
            "version": "v1",
            "chat_id": "chat-1",
        }],
    )


@pytest.mark.anyio
async def test_download_action(record):
    backend = AsyncMock()
    access = LibraryAccess(backend)

    await access.authorize(
        "user-1", record, "trace-1",
        action="download",
    )

    assert (
        backend.check_access.call_args.kwargs["action"]
        == "download"
    )


@pytest.mark.anyio
async def test_missing_version(record):
    backend = AsyncMock()
    access = LibraryAccess(backend)
    record.info.version = None

    with pytest.raises(AccessDenied):
        await access.authorize(
            "user-1", record, "trace-1"
        )

    backend.check_access.assert_not_called()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "error", [AccessDenied, BackendUnavailable]
)
async def test_backend_error(record, error):
    backend = AsyncMock()
    backend.check_access.side_effect = error()
    access = LibraryAccess(backend)

    with pytest.raises(error):
        await access.authorize(
            "user-1", record, "trace-1"
        )


@pytest.mark.anyio
async def test_knowledge_source(record):
    backend = AsyncMock()
    access = LibraryAccess(backend)

    record.info.scope = Scope(kind="knowledge")

    await access.authorize(
        "user-1", record, "trace-1"
    )

    payload = backend.check_access.call_args.kwargs

    assert payload["scope"] == {"kind": "knowledge"}
    assert payload["sources"] == [{
        "kind": "file",
        "source_id": "file-1",
        "version": "v1",
    }]
