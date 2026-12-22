from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from file_service.backend import (
    AccessDenied,
    BackendUnavailable,
)
from file_service.library_listing import LibraryListing
from file_service.library_models import FileInfo, Scope
from file_service.library_cursor import InvalidCursor


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def scope():
    return Scope(kind="personal")


@pytest.fixture
def records(scope):
    return [
        SimpleNamespace(
            created_at=datetime(
                2026, 1, 1, tzinfo=timezone.utc
            ),
            info=FileInfo(
                file_id=str(UUID(int=i)),
                filename=f"file-{i}.txt",
                size_bytes=10,
                media_type="text/plain",
                scope=scope,
                text_status="ready",
                index_status="indexed",
                version="v1",
            ),
        )
        for i in range(1, 5)
    ]


@pytest.mark.anyio
async def test_listing(scope, records):
    backend = AsyncMock()
    repository = AsyncMock()
    repository.list_documents.return_value = records

    service = LibraryListing(backend, repository)

    result = await service.list_documents(
        "user-1", scope, "trace-1"
    )

    assert len(result.items) == 4
    assert result.next_cursor is None
    assert backend.check_access.await_count == 5

    assert (
        repository.list_documents.call_args.kwargs[
            "owner_id"
        ] == "user-1"
    )


@pytest.mark.anyio
async def test_denied_file_is_excluded(scope, records):
    backend = AsyncMock()
    repository = AsyncMock()
    repository.list_documents.return_value = records

    async def check_access(**kwargs):
        sources = kwargs.get("sources", [])

        if sources and sources[0]["source_id"] == (
            records[1].info.file_id
        ):
            raise AccessDenied()

    backend.check_access.side_effect = check_access

    service = LibraryListing(backend, repository)

    result = await service.list_documents(
        "user-1", scope, "trace-1"
    )

    assert len(result.items) == 3

    assert records[1].info.file_id not in [
        item.file_id for item in result.items
    ]


@pytest.mark.anyio
async def test_denied_scope(scope):
    backend = AsyncMock()
    repository = AsyncMock()

    backend.check_access.side_effect = AccessDenied()

    service = LibraryListing(backend, repository)

    with pytest.raises(AccessDenied):
        await service.list_documents(
            "user-1", scope, "trace-1"
        )

    repository.list_documents.assert_not_called()


@pytest.mark.anyio
async def test_backend_unavailable(scope, records):
    backend = AsyncMock()
    repository = AsyncMock()
    repository.list_documents.return_value = records

    backend.check_access.side_effect = [
        None, BackendUnavailable()
    ]

    service = LibraryListing(backend, repository)

    with pytest.raises(BackendUnavailable):
        await service.list_documents(
            "user-1", scope, "trace-1"
        )


@pytest.mark.anyio
async def test_listing_pagination(scope, records):
    backend = AsyncMock()
    repository = AsyncMock()

    async def fetch(scope, owner_id, limit, after):
        if after is None:
            return records

        return [
            record for record in records
            if UUID(record.info.file_id) > UUID(str(after[1]))
        ]

    repository.list_documents.side_effect = fetch

    service = LibraryListing(backend, repository)

    first = await service.list_documents(
        "user-1", scope, "trace-1", limit=2
    )

    assert len(first.items) == 2
    assert first.next_cursor is not None

    second = await service.list_documents(
        "user-1", scope, "trace-1",
        limit=2,
        cursor=first.next_cursor,
    )

    assert len(second.items) == 2
    assert second.next_cursor is None

    assert [
        item.file_id
        for item in first.items + second.items
    ] == [
        record.info.file_id for record in records
    ]


@pytest.mark.anyio
async def test_invalid_cursor(scope):
    service = LibraryListing(
        AsyncMock(), AsyncMock()
    )

    with pytest.raises(InvalidCursor):
        await service.list_documents(
            "user-1", scope, "trace-1",
            cursor="invalid!"
        )


@pytest.mark.anyio
@pytest.mark.parametrize("limit", [-1, -100, -101])
async def test_invalid_limit(scope, limit):
    service = LibraryListing(
        AsyncMock(), AsyncMock()
    )

    with pytest.raises(ValueError):
        await service.list_documents(
            "user-1", scope, "trace-1",
            limit=limit,
        )


@pytest.mark.anyio
@pytest.mark.parametrize("allowed", [True, False])
async def test_staff_listing(scope, records, allowed):
    backend = AsyncMock()
    repository = AsyncMock()
    repository.list_documents.return_value = records

    if not allowed:
        backend.check_access.side_effect = AccessDenied()

    service = LibraryListing(backend, repository)

    async def read():
        return await service.list_documents(
            "staff-1", scope, "trace-1",
            owner_id="user-1",
        )

    if allowed:
        result = await read()

        assert len(result.items) == 4

        assert (
            repository.list_documents.call_args.kwargs[
                "owner_id"
            ] == "user-1"
        )

        for call in backend.check_access.call_args_list:
            assert call.kwargs["actor_id"] == "staff-1"
            assert call.kwargs["owner_id"] == "user-1"

    else:
        with pytest.raises(AccessDenied):
            await read()

        repository.list_documents.assert_not_called()


@pytest.mark.anyio
async def test_owner_invalid_scope():
    backend = AsyncMock()
    repository = AsyncMock()

    service = LibraryListing(backend, repository)

    with pytest.raises(AccessDenied):
        await service.list_documents(
            "staff-1",
            Scope(kind="knowledge"),
            "trace-1",
            owner_id="user-1",
        )

    backend.check_access.assert_not_called()
    repository.list_documents.assert_not_called()


@pytest.mark.anyio
@pytest.mark.parametrize("allowed", [True, False])
async def test_deleted_listing_access(
    scope, records, allowed
):
    backend = AsyncMock()
    repository = AsyncMock()
    repository.list_documents.return_value = records

    if not allowed:
        backend.check_access.side_effect = AccessDenied()

    service = LibraryListing(backend, repository)

    async def read():
        return await service.list_documents(
            "staff-1", scope, "trace-1",
            owner_id="user-1",
            include_deleted=True,
        )

    if allowed:
        result = await read()

        assert len(result.items) == len(records)

        assert (
            repository.list_documents.call_args.kwargs[
                "include_deleted"
            ] is True
        )

        for call in backend.check_access.call_args_list:
            assert call.kwargs["include_deleted"] is True
            assert call.kwargs["actor_id"] == "staff-1"
    else:
        with pytest.raises(AccessDenied):
            await read()

        repository.list_documents.assert_not_called()


@pytest.mark.anyio
async def test_deleted_knowledge_listing_denied():
    backend = AsyncMock()
    repository = AsyncMock()

    service = LibraryListing(backend, repository)

    with pytest.raises(AccessDenied):
        await service.list_documents(
            "staff-1",
            Scope(kind="knowledge"),
            "trace-1",
            include_deleted=True,
        )

    backend.check_access.assert_not_called()
    repository.list_documents.assert_not_called()


@pytest.mark.anyio
async def test_zero_limit(scope):
    backend = AsyncMock()
    repository = AsyncMock()

    service = LibraryListing(backend, repository)

    result = await service.list_documents(
        "user-1", scope, "trace-1",
        limit=0,
    )

    assert result.items == []
    backend.check_access.assert_awaited_once()
    repository.list_documents.assert_not_called()


@pytest.mark.anyio
async def test_large_limit(scope, records):
    backend = AsyncMock()
    repository = AsyncMock()

    repository.list_documents.return_value = records

    service = LibraryListing(backend, repository)

    result = await service.list_documents(
        "user-1", scope, "trace-1",
        limit=101,
    )

    assert len(result.items) == len(records)
