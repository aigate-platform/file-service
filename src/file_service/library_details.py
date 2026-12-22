from file_service.backend import AccessDenied
from file_service.library import DocumentNotFound
from file_service.library_access import LibraryAccess


class LibraryDetails:
    def __init__(self, backend, repository):
        self.repository = repository
        self.access = LibraryAccess(backend)

    async def checked_document(
        self, kind, document_id,
        actor_id, trace_id, action="read",
        *, owner_id=None, incident_id=None,
        include_deleted=False,
    ):
        if not actor_id:
            raise AccessDenied()

        if kind not in ("file", "knowledge"):
            raise DocumentNotFound()

        if include_deleted:
            if kind != "file":
                raise AccessDenied()

            record = await self.repository.get_document(
                kind, document_id,
                include_deleted=True,
            )
        else:
            record = await self.repository.get_document(
                kind, document_id
            )

        if record is None:
            raise DocumentNotFound()

        scope_kind = record.info.scope.kind

        if kind == "knowledge":
            if scope_kind != "knowledge":
                raise DocumentNotFound()
        elif scope_kind not in ("personal", "project"):
            raise DocumentNotFound()

        if owner_id is not None:
            if scope_kind != "personal":
                raise AccessDenied()

            if owner_id != record.uploader_id:
                raise AccessDenied()

        if (
            scope_kind == "personal"
            and record.uploader_id != actor_id
            and owner_id is None
            and incident_id is None
        ):
            owner_id = record.uploader_id

        context = {}

        if include_deleted:
            context["include_deleted"] = True

        if owner_id is not None:
            context["owner_id"] = owner_id

        if incident_id is not None:
            context["incident_id"] = incident_id

        await self.access.authorize(
            actor_id,
            record,
            trace_id,
            action=action,
            **context,
        )

        return record

    async def get_document(
        self, kind, document_id,
        actor_id, trace_id,
        *, owner_id=None, incident_id=None,
        include_deleted=False,
    ):
        record = await self.checked_document(
            kind, document_id,
            actor_id, trace_id,
            owner_id=owner_id,
            incident_id=incident_id,
            include_deleted=include_deleted,
        )

        return record.info
