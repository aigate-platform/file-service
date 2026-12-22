import asyncio

import pytest

from file_service.backend import (
    AccessDenied,
    BackendUnavailable,
    FileLimits,
)
from file_service.binding import BindRequest, BindingService


class FakeBackend:
    def __init__(self, mode):
        self.mode = mode

    async def get_settings(self, trace_id):
        return FileLimits(
            max_attachments=3,
            max_file_bytes=1000000,
            max_user_bytes=10000000,
        )

    async def check_access(self, **kwargs):
        if self.mode == "unavailable":
            raise BackendUnavailable()

        if any(
            source["source_id"] == "foreign-file"
            for source in kwargs["sources"]
        ):
            raise AccessDenied()

        return {"allowed": True}


class FakeRepository:
    def __init__(self):
        self.bindings = []

    async def get_sources(
        self, actor_id, chat_id, scope, file_ids
    ):
        return [
            {
                "kind": "file",
                "source_id": file_id,
                "version": "v1",
                "chat_id": chat_id,
            }
            for file_id in file_ids
        ]

    async def bind_atomic(self, **kwargs):
        self.bindings.append(kwargs)


@pytest.mark.parametrize(
    "mode,file_ids,error",
    [
        ("allow", ["f1", "f2"], None),
        ("allow", ["f1", "foreign-file"], AccessDenied),
        ("unavailable", ["f1"], BackendUnavailable),
        ("allow", ["f1", "f1"], AccessDenied),
        ("allow", ["f1", "f2", "f3", "f4"], AccessDenied),
        ("allow", [" "], AccessDenied),
    ],
)
def test_binding(mode, file_ids, error):
    async def scenario():
        repository = FakeRepository()

        service = BindingService(
            FakeBackend(mode),
            repository,
        )

        payload = BindRequest(
            actor_id="user-1",
            request_id="request-1",
            chat_id="chat-1",
            scope={"kind": "personal"},
            file_ids=file_ids,
        )

        if error is not None:
            with pytest.raises(error):
                await service.bind(payload, "trace-1")

            assert repository.bindings == []

        else:
            result = await service.bind(payload, "trace-1")

            assert result == {"file_ids": file_ids}
            assert len(repository.bindings) == 1
            assert repository.bindings[0]["file_ids"] == file_ids

    asyncio.run(scenario())
