from file_service.backend import AccessDenied


class LibraryAccess:
    def __init__(self, backend):
        self.backend = backend

    @staticmethod
    def source_ref(record):
        info = record.info

        if not info.version:
            raise AccessDenied()

        source = {
            "kind": "file",
            "source_id": info.file_id,
            "version": info.version,
        }

        if info.scope.chat_id:
            source["chat_id"] = info.scope.chat_id

        if info.scope.project_id:
            source["project_id"] = info.scope.project_id

        return source

    async def authorize(
        self, actor_id, record, trace_id,
        action="read", **context
    ):
        await self.backend.check_access(
            actor_id=actor_id,
            scope=record.info.scope.model_dump(
                exclude_none=True
            ),
            action=action,
            trace_id=trace_id,
            sources=[self.source_ref(record)],
            **context,
        )
