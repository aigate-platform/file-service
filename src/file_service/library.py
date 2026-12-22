from dataclasses import dataclass
from typing import Protocol

from file_service.backend import AccessDenied


class DocumentNotFound(Exception):
    pass


class PreviewUnavailable(Exception):
    pass


@dataclass(frozen=True)
class Document:
    id: str
    name: str
    media_type: str
    size: int
    text_stage: str
    status: str
    kind: str


class LibraryRepository(Protocol):
    async def list_documents(self, kind, scope):
        ...

    async def get_document(self, kind, document_id):
        ...


class ObjectReader(Protocol):
    async def read_original(self, kind, document_id):
        ...


class LibraryService:
    def __init__(self, backend, repository, storage):
        self.backend = backend
        self.repository = repository
        self.storage = storage

    @staticmethod
    def visible(document, kind):
        return (
            document is not None
            and document.kind == kind
            and document.status == "stored"
        )

    @staticmethod
    def serialize(document):
        return {
            "id": document.id,
            "name": document.name,
            "media_type": document.media_type,
            "size": document.size,
            "text_stage": document.text_stage,
        }

    async def authorize(
        self, actor_id, scope, trace_id, document, action
    ):
        await self.backend.check_access(
            actor_id=actor_id,
            scope=scope,
            action=action,
            trace_id=trace_id,
            sources=[
                {
                    "type": document.kind,
                    "id": document.id,
                }
            ],
        )

    async def list_documents(
        self, kind, actor_id, scope, trace_id
    ):
        await self.backend.check_access(
            actor_id=actor_id,
            scope=scope,
            action="read",
            trace_id=trace_id,
        )

        documents = await self.repository.list_documents(
            kind, scope
        )

        result = []

        for document in documents:
            if not self.visible(document, kind):
                continue

            try:
                await self.authorize(
                    actor_id, scope, trace_id,
                    document, "read"
                )
            except AccessDenied:
                continue

            result.append(self.serialize(document))

        return result

    async def checked_document(
        self, kind, document_id,
        actor_id, scope, trace_id,
        action="read",
    ):
        document = await self.repository.get_document(
            kind, document_id
        )

        if not self.visible(document, kind):
            raise DocumentNotFound()

        await self.authorize(
            actor_id, scope, trace_id,
            document, action
        )

        return document

    async def get_document(
        self, kind, document_id,
        actor_id, scope, trace_id
    ):
        document = await self.checked_document(
            kind, document_id,
            actor_id, scope, trace_id
        )
        return self.serialize(document)

    async def download(
        self, kind, document_id,
        actor_id, scope, trace_id
    ):
        document = await self.checked_document(
            kind, document_id,
            actor_id, scope, trace_id,
            action="download",
        )

        content = await self.storage.read_original(
            kind, document_id
        )

        current = await self.checked_document(
            kind, document_id,
            actor_id, scope, trace_id,
            action="download",
        )

        if current != document:
            raise DocumentNotFound()

        return document, content

    async def preview(
        self, document_id,
        actor_id, scope, trace_id
    ):
        document = await self.checked_document(
            "file", document_id,
            actor_id, scope, trace_id
        )

        if not document.name.lower().endswith(
            (".txt", ".md")
        ):
            raise PreviewUnavailable()

        if document.size > 1024 * 1024:
            raise PreviewUnavailable()

        content = await self.storage.read_original(
            "file", document_id
        )

        if len(content) > 1024 * 1024:
            raise PreviewUnavailable()

        current = await self.checked_document(
            "file", document_id,
            actor_id, scope, trace_id
        )

        if current != document:
            raise DocumentNotFound()

        try:
            return content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise PreviewUnavailable() from None
