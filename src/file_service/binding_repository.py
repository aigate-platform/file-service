from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from file_service.backend import AccessDenied


class BindingConflict(Exception):
    pass


class PostgresBindingRepository:

    def __init__(self, database_url):
        self.database_url = database_url

    @staticmethod
    def parse_id(value):
        try:
            return UUID(str(value))
        except (ValueError, TypeError):
            raise AccessDenied() from None

    async def get_sources(
        self, actor_id, chat_id, scope, file_ids
    ):
        actor = self.parse_id(actor_id)
        chat = self.parse_id(chat_id)
        ids = [self.parse_id(item) for item in file_ids]

        kind = scope.get("kind")

        if kind not in {"personal", "project"}:
            raise AccessDenied()

        project = (
            self.parse_id(scope.get("project_id"))
            if kind == "project"
            else None
        )

        async with await psycopg.AsyncConnection.connect(
            self.database_url,
            row_factory=dict_row,
        ) as conn:

            async with conn.cursor() as cur:

                await cur.execute(
                    """
                    SELECT id, uploader_id, scope_kind,
                           project_id, personal_chat_id,
                           storage_state, deleted_at, version
                    FROM files.file_objects
                    WHERE id = ANY(%s)
                    """,
                    (ids,),
                )

                rows = {
                    row["id"]: row
                    for row in await cur.fetchall()
                }

                sources = []

                for file_id in ids:
                    row = rows.get(file_id)

                    if row is None:
                        raise AccessDenied()

                    if (
                        row["storage_state"] != "stored"
                        or row["deleted_at"] is not None
                        or row["scope_kind"] != kind
                    ):
                        raise AccessDenied()

                    if kind == "personal":
                        if (
                            row["uploader_id"] != actor
                            or row["personal_chat_id"] != chat
                        ):
                            raise AccessDenied()

                    if kind == "project":
                        if row["project_id"] != project:
                            raise AccessDenied()

                    source = {
                        "kind": "file",
                        "source_id": str(file_id),
                        "version": row["version"],
                        "chat_id": str(chat),
                    }

                    if project is not None:
                        source["project_id"] = str(project)

                    sources.append(source)

                return sources


    async def check_scope_states(
        self, cur, actor, chat, project
    ):
        scopes = [("chat", chat)]

        if project is None:
            scopes.append(("personal_user", actor))
        else:
            scopes.append(("project", project))

        for scope_kind, scope_id in sorted(scopes):
            await cur.execute(
                """
                SELECT state
                FROM files.scope_states
                WHERE scope_kind = %s AND scope_id = %s
                FOR UPDATE
                """,
                (scope_kind, scope_id),
            )

            row = await cur.fetchone()

            if row is not None and row["state"] != "active":
                raise AccessDenied()

    async def bind_atomic(
        self, actor_id, request_id, chat_id,
        scope, file_ids, sources
    ):
        import hashlib
        import json

        actor = self.parse_id(actor_id)
        request = self.parse_id(request_id)
        chat = self.parse_id(chat_id)
        ids = [self.parse_id(item) for item in file_ids]

        kind = scope.get("kind")

        if kind not in {"personal", "project"}:
            raise AccessDenied()

        project = (
            self.parse_id(scope.get("project_id"))
            if kind == "project"
            else None
        )

        fingerprint = hashlib.sha256(
            json.dumps(
                {
                    "actor_id": str(actor),
                    "chat_id": str(chat),
                    "scope": scope,
                    "file_ids": [str(item) for item in ids],
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).digest()

        versions = {
            self.parse_id(source["source_id"]): source["version"]
            for source in sources
        }

        if len(ids) != len(set(ids)) or set(ids) != set(versions):
            raise AccessDenied()

        async with await psycopg.AsyncConnection.connect(
            self.database_url,
            row_factory=dict_row,
        ) as conn:

            async with conn.transaction():
                async with conn.cursor() as cur:

                    await self.check_scope_states(
                        cur, actor, chat, project
                    )

                    await cur.execute(
                        """
                        INSERT INTO files.file_bindings
                            (request_id, chat_id, actor_id,
                             payload_fingerprint)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (request_id) DO NOTHING
                        """,
                        (request, chat, actor, fingerprint),
                    )

                    await cur.execute(
                        """
                        SELECT payload_fingerprint
                        FROM files.file_bindings
                        WHERE request_id = %s
                        FOR UPDATE
                        """,
                        (request,),
                    )

                    binding = await cur.fetchone()

                    if bytes(binding["payload_fingerprint"]) != fingerprint:
                        raise BindingConflict()

                    await cur.execute(
                        """
                        SELECT *
                        FROM files.file_objects
                        WHERE id = ANY(%s)
                        ORDER BY id
                        FOR UPDATE
                        """,
                        (ids,),
                    )

                    rows = {
                        row["id"]: row
                        for row in await cur.fetchall()
                    }

                    for file_id in ids:
                        row = rows.get(file_id)

                        if row is None:
                            raise AccessDenied()

                        if (
                            row["storage_state"] != "stored"
                            or row["deleted_at"] is not None
                            or row["scope_kind"] != kind
                            or row["version"] != versions[file_id]
                        ):
                            raise AccessDenied()

                        if kind == "personal" and (
                            row["uploader_id"] != actor
                            or row["personal_chat_id"] != chat
                        ):
                            raise AccessDenied()

                        if kind == "project" and (
                            row["project_id"] != project
                        ):
                            raise AccessDenied()

                        await cur.execute(
                            """
                            INSERT INTO files.file_chat_links
                                (file_id, chat_id)
                            VALUES (%s, %s)
                            ON CONFLICT (file_id, chat_id)
                            DO NOTHING
                            """,
                            (file_id, chat),
                        )

                        await cur.execute(
                            """
                            SELECT hidden_at
                            FROM files.file_chat_links
                            WHERE file_id = %s AND chat_id = %s
                            FOR UPDATE
                            """,
                            (file_id, chat),
                        )

                        link = await cur.fetchone()

                        if link["hidden_at"] is not None:
                            raise AccessDenied()
