from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from file_service.library_models import FileInfo, Scope


@dataclass(frozen=True)
class LibraryRecord:
    info: FileInfo
    uploader_id: str
    object_key: str
    created_at: datetime


class PostgresLibraryRepository:
    BASE_QUERY = """
        SELECT f.*
        FROM files.file_objects AS f
        WHERE f.storage_state = 'stored'
          AND f.deleted_at IS NULL
          AND NOT EXISTS (
              SELECT 1
              FROM files.scope_states AS s
              WHERE s.state IN ('hidden', 'purged')
                AND (
                    (f.scope_kind = 'personal'
                     AND s.scope_kind = 'personal_user'
                     AND s.scope_id = f.uploader_id)
                    OR
                    (s.scope_kind = 'chat'
                     AND s.scope_id = f.personal_chat_id)
                    OR
                    (s.scope_kind = 'project'
                     AND s.scope_id = f.project_id)
                )
          )
    """

    SERVICE_QUERY = """
        SELECT f.*
        FROM files.file_objects AS f
        WHERE f.storage_state = 'stored'
          AND (
              f.deleted_at IS NULL
              OR (
                  f.purge_after IS NOT NULL
                  AND f.purge_after > now()
              )
          )
          AND NOT EXISTS (
              SELECT 1
              FROM files.scope_states AS s
              WHERE s.state = 'purged'
                AND (
                    (f.scope_kind = 'personal'
                     AND s.scope_kind = 'personal_user'
                     AND s.scope_id = f.uploader_id)
                    OR
                    (s.scope_kind = 'chat'
                     AND s.scope_id = f.personal_chat_id)
                    OR
                    (s.scope_kind = 'project'
                     AND s.scope_id = f.project_id)
                )
          )
    """

    def base_query(self, include_deleted=False):
        if include_deleted:
            return self.SERVICE_QUERY
        return self.BASE_QUERY

    def __init__(self, database_url):
        self.database_url = database_url

    @staticmethod
    def to_record(row):
        scope = Scope(
            kind=row["scope_kind"],
            chat_id=(
                str(row["personal_chat_id"])
                if row["personal_chat_id"] else None
            ),
            project_id=(
                str(row["project_id"])
                if row["project_id"] else None
            ),
        )

        info = FileInfo(
            file_id=str(row["id"]),
            filename=row["filename"],
            size_bytes=row["size_bytes"],
            media_type=row["media_type"],
            scope=scope,
            text_status=row["text_status"],
            index_status=row["index_status"],
            version=row["version"],
            text_stage=row["text_stage"],
            error_code=(
                row["text_error_code"]
                or row["index_error_code"]
            ),
        )

        return LibraryRecord(
            info=info,
            uploader_id=str(row["uploader_id"]),
            object_key=row["original_object_key"],
            created_at=row["created_at"],
        )

    async def fetch(self, query, params):
        async with await psycopg.AsyncConnection.connect(
            self.database_url,
            row_factory=dict_row,
        ) as connection:
            async with connection.cursor() as cursor:
                await cursor.execute(query, params)
                return await cursor.fetchall()

    async def get_document(
        self, kind, document_id, *,
        include_deleted=False
    ):
        try:
            file_id = UUID(document_id)
        except (ValueError, TypeError):
            return None

        query = (
            self.base_query(include_deleted)
            + " AND f.id = %s"
        )
        params = [file_id]

        if kind == "knowledge":
            query += " AND f.scope_kind = 'knowledge'"
        elif kind == "file":
            query += """
                AND f.scope_kind IN ('personal', 'project')
            """
        else:
            raise ValueError("Invalid document kind")

        rows = await self.fetch(query, params)

        return self.to_record(rows[0]) if rows else None

    async def list_documents(
        self, scope, owner_id=None, *,
        limit=None, after=None, include_deleted=False
    ):
        query = (
            self.base_query(include_deleted)
            + " AND f.scope_kind = %s"
        )
        params = [scope.kind]

        if scope.kind == "personal":
            if not owner_id:
                raise ValueError("Owner ID required")

            query += " AND f.uploader_id = %s"
            params.append(UUID(owner_id))

            if scope.chat_id:
                query += " AND f.personal_chat_id = %s"
                params.append(UUID(scope.chat_id))

        elif scope.kind == "project":
            query += " AND f.project_id = %s"
            params.append(UUID(scope.project_id))

            if scope.chat_id:
                query += """
                    AND EXISTS (
                        SELECT 1
                        FROM files.file_chat_links AS l
                        WHERE l.file_id = f.id
                          AND l.chat_id = %s
                          AND (
                              l.hidden_at IS NULL
                              OR (
                                  %s
                                  AND l.purge_after > now()
                              )
                          )
                          AND NOT EXISTS (
                              SELECT 1
                              FROM files.scope_states AS s
                              WHERE s.scope_kind = 'chat'
                                AND s.scope_id = l.chat_id
                                AND (
                                    s.state = 'purged'
                                    OR (
                                        NOT %s
                                        AND s.state = 'hidden'
                                    )
                                )
                          )
                    )
                """
                params.extend([
                    UUID(scope.chat_id),
                    include_deleted,
                    include_deleted,
                ])

        if after is not None:
            created_at, file_id = after

            query += """
                AND (
                    f.created_at < %s
                    OR (
                        f.created_at = %s
                        AND f.id > %s
                    )
                )
            """

            params.extend([
                created_at,
                created_at,
                UUID(str(file_id)),
            ])

        query += " ORDER BY f.created_at DESC, f.id"

        if limit is not None:
            if type(limit) is not int or limit < 1:
                raise ValueError("Invalid limit")

            query += " LIMIT %s"
            params.append(limit)

        rows = await self.fetch(query, params)

        return [self.to_record(row) for row in rows]
