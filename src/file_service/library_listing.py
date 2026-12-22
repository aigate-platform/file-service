from file_service.backend import AccessDenied
from file_service.library_access import LibraryAccess
from file_service.library_cursor import (
    encode_cursor,
    decode_cursor,
)
from file_service.library_models import FilePage


class LibraryListing:
    def __init__(self, backend, repository):
        self.backend = backend
        self.repository = repository
        self.access = LibraryAccess(backend)

    async def list_documents(
        self,
        actor_id,
        scope,
        trace_id,
        limit=50,
        cursor=None,
        *,
        owner_id=None,
        incident_id=None,
        include_deleted=False,
    ):
        if type(limit) is not int or limit < 0:
            raise ValueError("Invalid limit")

        if not actor_id:
            raise AccessDenied()

        context = {}
        repository_options = {}

        if include_deleted:
            if scope.kind not in ("personal", "project"):
                raise AccessDenied()

            context["include_deleted"] = True
            repository_options["include_deleted"] = True

        if owner_id is not None:
            if scope.kind != "personal" or not owner_id:
                raise AccessDenied()

            context["owner_id"] = owner_id

        if incident_id is not None:
            if not incident_id:
                raise AccessDenied()

            context["incident_id"] = incident_id

        after = (
            decode_cursor(cursor)
            if cursor is not None else None
        )

        await self.backend.check_access(
            actor_id=actor_id,
            scope=scope.model_dump(exclude_none=True),
            action="read",
            trace_id=trace_id,
            **context,
        )

        owner_id = (
            (owner_id or actor_id)
            if scope.kind == "personal"
            else None
        )

        if limit == 0:
            return FilePage(items=[])

        visible = []
        batch_size = 100

        while True:
            records = await self.repository.list_documents(
                scope,
                owner_id=owner_id,
                limit=batch_size,
                after=after,
                **repository_options,
            )

            if not records:
                break

            for record in records:
                after = (
                    record.created_at,
                    record.info.file_id,
                )

                try:
                    source = self.access.source_ref(record)

                    if scope.chat_id:
                        source["chat_id"] = scope.chat_id

                    await self.backend.check_access(
                        actor_id=actor_id,
                        scope=scope.model_dump(
                            exclude_none=True
                        ),
                        action="read",
                        trace_id=trace_id,
                        sources=[source],
                        **context,
                    )

                except AccessDenied:
                    continue

                visible.append(record)

                if len(visible) > limit:
                    last = visible[limit - 1]

                    return FilePage(
                        items=[
                            item.info
                            for item in visible[:limit]
                        ],
                        next_cursor=encode_cursor(
                            last.created_at,
                            last.info.file_id,
                        ),
                    )

            if len(records) < batch_size:
                break

        return FilePage(
            items=[item.info for item in visible]
        )
