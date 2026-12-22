from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field
from file_service.backend import AccessDenied


class BindRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actor_id: str = Field(min_length=1)
    request_id: str = Field(min_length=1)
    chat_id: str = Field(min_length=1)
    scope: dict
    file_ids: list[str] = Field(min_length=1)


class BindingRepository(Protocol):
    async def get_sources(
        self, actor_id, chat_id, scope, file_ids
    ):
        ...

    async def bind_atomic(
        self, actor_id, request_id, chat_id, scope, file_ids, sources
    ):
        ...


class BindingService:
    def __init__(self, backend, repository):
        self.backend = backend
        self.repository = repository

    async def bind(self, payload, trace_id):
        file_ids = payload.file_ids

        if any(not item.strip() for item in file_ids):
            raise AccessDenied()

        if len(file_ids) != len(set(file_ids)):
            raise AccessDenied()

        limits = await self.backend.get_settings(trace_id)

        if len(file_ids) > limits.max_attachments:
            raise AccessDenied()

        sources = await self.repository.get_sources(
            actor_id=payload.actor_id,
            chat_id=payload.chat_id,
            scope=payload.scope,
            file_ids=file_ids,
        )

        await self.backend.check_access(
            actor_id=payload.actor_id,
            scope=payload.scope,
            action="attach",
            trace_id=trace_id,
            sources=sources,
            request_id=payload.request_id,
        )

        await self.repository.bind_atomic(
            actor_id=payload.actor_id,
            request_id=payload.request_id,
            chat_id=payload.chat_id,
            scope=payload.scope,
            file_ids=file_ids,
            sources=sources,
        )

        return {
            "file_ids": file_ids,
        }
