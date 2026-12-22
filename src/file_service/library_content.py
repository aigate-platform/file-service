from file_service.library import (
    DocumentNotFound,
    PreviewUnavailable,
)
from file_service.library_details import LibraryDetails
from file_service.backend import BackendUnavailable


class LibraryContent:
    def __init__(self, backend, repository, storage):
        self.details = LibraryDetails(
            backend, repository
        )
        self.storage = storage

    async def download(
        self, kind, document_id,
        actor_id, trace_id, *,
        owner_id=None,
        incident_id=None,
        include_deleted=False,
    ):
        context = {
            "owner_id": owner_id,
            "incident_id": incident_id,
            "include_deleted": include_deleted,
        }

        record = await self.details.checked_document(
            kind, document_id,
            actor_id, trace_id,
            action="download",
            **context,
        )

        content = await self.storage.read_original(
            kind, record.info.file_id
        )

        if not isinstance(content, bytes):
            raise BackendUnavailable()

        if len(content) != record.info.size_bytes:
            raise BackendUnavailable()

        current = await self.details.checked_document(
            kind, document_id,
            actor_id, trace_id,
            action="download",
            **context,
        )

        if current != record:
            raise DocumentNotFound()

        return record.info, content

    MAX_PREVIEW_BYTES = 1024 * 1024

    async def preview(
        self, document_id,
        actor_id, trace_id, *,
        owner_id=None,
        incident_id=None,
        include_deleted=False,
    ):
        context = {
            "owner_id": owner_id,
            "incident_id": incident_id,
            "include_deleted": include_deleted,
        }

        record = await self.details.checked_document(
            "file", document_id,
            actor_id, trace_id,
            action="read",
            **context,
        )

        if not record.info.filename.lower().endswith(
            (".txt", ".md")
        ):
            raise PreviewUnavailable()

        if record.info.size_bytes > self.MAX_PREVIEW_BYTES:
            raise PreviewUnavailable()

        content = await self.storage.read_original(
            "file", record.info.file_id
        )

        if not isinstance(content, bytes):
            raise BackendUnavailable()

        if len(content) > self.MAX_PREVIEW_BYTES:
            raise PreviewUnavailable()

        if len(content) != record.info.size_bytes:
            raise BackendUnavailable()

        current = await self.details.checked_document(
            "file", document_id,
            actor_id, trace_id,
            action="read",
            **context,
        )

        if current != record:
            raise DocumentNotFound()

        try:
            return content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise PreviewUnavailable() from None
