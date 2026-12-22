from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from file_service.backend import (
    AccessDenied,
    BackendUnavailable,
)
from file_service.library import DocumentNotFound
from file_service.library_content import LibraryContent
from file_service.library_models import FileInfo, Scope
from file_service.library_repository import LibraryRecord


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def record():
    return LibraryRecord(
        info=FileInfo(
            file_id="file-1",
            filename="test.txt",
            size_bytes=5,
            media_type="text/plain",
            scope=Scope(kind="personal"),
            text_status="ready",
            index_status="indexed",
            version="v1",
        ),
        uploader_id="user-1",
        object_key="original/test.txt",
        created_at=datetime.now(timezone.utc),
    )


@pytest.fixture
def components(record):
    backend = AsyncMock()
    repository = AsyncMock()
    storage = AsyncMock()

    repository.get_document.return_value = record
    storage.read_original.return_value = b"hello"

    service = LibraryContent(
        backend, repository, storage
    )

    return service, backend, repository, storage


@pytest.mark.anyio
async def test_download(record, components):
    service, backend, repository, storage = components

    info, content = await service.download(
        "file", "file-1", "user-1", "trace-1"
    )

    assert info == record.info
    assert content == b"hello"
    assert backend.check_access.await_count == 2

    storage.read_original.assert_awaited_once_with(
        "file", "file-1"
    )

    for call in backend.check_access.call_args_list:
        assert call.kwargs["action"] == "download"


@pytest.mark.anyio
async def test_download_denied(components):
    service, backend, repository, storage = components

    backend.check_access.side_effect = AccessDenied()

    with pytest.raises(AccessDenied):
        await service.download(
            "file", "file-1", "user-1", "trace-1"
        )

    storage.read_original.assert_not_called()


@pytest.mark.anyio
async def test_download_missing(components):
    service, backend, repository, storage = components

    repository.get_document.return_value = None

    with pytest.raises(DocumentNotFound):
        await service.download(
            "file", "file-1", "user-1", "trace-1"
        )

    storage.read_original.assert_not_called()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "content", [b"bad", "hello", None]
)
async def test_invalid_content(components, content):
    service, backend, repository, storage = components

    storage.read_original.return_value = content

    with pytest.raises(BackendUnavailable):
        await service.download(
            "file", "file-1", "user-1", "trace-1"
        )


@pytest.mark.anyio
async def test_access_revoked(components):
    service, backend, repository, storage = components

    backend.check_access.side_effect = [
        None, AccessDenied()
    ]

    with pytest.raises(AccessDenied):
        await service.download(
            "file", "file-1", "user-1", "trace-1"
        )


@pytest.mark.anyio
async def test_deleted_during_download(
    record, components
):
    service, backend, repository, storage = components

    repository.get_document.side_effect = [
        record, None
    ]

    with pytest.raises(DocumentNotFound):
        await service.download(
            "file", "file-1", "user-1", "trace-1"
        )


@pytest.mark.anyio
async def test_knowledge_download(record, components):
    from dataclasses import replace

    service, backend, repository, storage = components

    knowledge = replace(
        record,
        info=record.info.model_copy(
            update={"scope": Scope(kind="knowledge")}
        ),
    )

    repository.get_document.return_value = knowledge

    info, content = await service.download(
        "knowledge", "file-1",
        "user-1", "trace-1",
    )

    assert info.scope.kind == "knowledge"
    assert content == b"hello"

    storage.read_original.assert_awaited_once_with(
        "knowledge", "file-1"
    )


@pytest.mark.anyio
@pytest.mark.parametrize("allowed", [True, False])
async def test_staff_download(components, allowed):
    service, backend, repository, storage = components

    if not allowed:
        backend.check_access.side_effect = AccessDenied()

    async def download():
        return await service.download(
            "file", "file-1",
            "staff-1", "trace-1",
            incident_id="incident-1",
            include_deleted=True,
        )

    if allowed:
        info, content = await download()
        assert content == b"hello"

        for call in backend.check_access.call_args_list:
            assert call.kwargs["actor_id"] == "staff-1"
            assert call.kwargs["incident_id"] == "incident-1"
            assert call.kwargs["include_deleted"] is True
            assert call.kwargs["action"] == "download"
    else:
        with pytest.raises(AccessDenied):
            await download()

        storage.read_original.assert_not_called()


@pytest.mark.anyio
async def test_storage_unavailable(components):
    service, backend, repository, storage = components

    storage.read_original.side_effect = BackendUnavailable()

    with pytest.raises(BackendUnavailable):
        await service.download(
            "file", "file-1",
            "user-1", "trace-1",
        )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "filename", ["test.txt", "test.md", "TEST.TXT"]
)
async def test_preview(record, components, filename):
    from dataclasses import replace

    service, backend, repository, storage = components

    repository.get_document.return_value = replace(
        record,
        info=record.info.model_copy(
            update={"filename": filename}
        ),
    )

    result = await service.preview(
        "file-1", "user-1", "trace-1"
    )

    assert result == "hello"
    assert backend.check_access.await_count == 2

    for call in backend.check_access.call_args_list:
        assert call.kwargs["action"] == "read"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "filename", ["test.pdf", "test.html", "test.exe"]
)
async def test_preview_invalid_format(
    record, components, filename
):
    from dataclasses import replace
    from file_service.library import PreviewUnavailable

    service, backend, repository, storage = components

    repository.get_document.return_value = replace(
        record,
        info=record.info.model_copy(
            update={"filename": filename}
        ),
    )

    with pytest.raises(PreviewUnavailable):
        await service.preview(
            "file-1", "user-1", "trace-1"
        )

    storage.read_original.assert_not_called()


@pytest.mark.anyio
async def test_preview_invalid_encoding(components):
    from file_service.library import PreviewUnavailable

    service, backend, repository, storage = components

    storage.read_original.return_value = b"\xff" * 5

    with pytest.raises(PreviewUnavailable):
        await service.preview(
            "file-1", "user-1", "trace-1"
        )


@pytest.mark.anyio
async def test_preview_large_file(record, components):
    from dataclasses import replace
    from file_service.library import PreviewUnavailable

    service, backend, repository, storage = components

    repository.get_document.return_value = replace(
        record,
        info=record.info.model_copy(
            update={"size_bytes": 1024 * 1024 + 1}
        ),
    )

    with pytest.raises(PreviewUnavailable):
        await service.preview(
            "file-1", "user-1", "trace-1"
        )

    storage.read_original.assert_not_called()


@pytest.mark.anyio
async def test_preview_denied(components):
    service, backend, repository, storage = components

    backend.check_access.side_effect = AccessDenied()

    with pytest.raises(AccessDenied):
        await service.preview(
            "file-1", "user-1", "trace-1"
        )

    storage.read_original.assert_not_called()


@pytest.mark.anyio
async def test_preview_access_revoked(components):
    service, backend, repository, storage = components

    backend.check_access.side_effect = [
        None, AccessDenied()
    ]

    with pytest.raises(AccessDenied):
        await service.preview(
            "file-1", "user-1", "trace-1"
        )
