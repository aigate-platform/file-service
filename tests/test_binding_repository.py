import asyncio
import os
from uuid import uuid4

import psycopg
import pytest

from file_service.backend import AccessDenied
from file_service.binding_repository import (
    BindingConflict,
    PostgresBindingRepository,
)


@pytest.fixture
def db():
    url = os.getenv("TEST_DATABASE_URL")

    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")

    with psycopg.connect(url, autocommit=True) as conn:
        assert conn.execute(
            "SELECT current_database()"
        ).fetchone()[0] == "dlp_files_test"

        yield conn, url


@pytest.mark.parametrize(
    "mode",
    [
        "personal",
        "project",
        "foreign",
        "repeat",
        "conflict",
        "rollback",
        "deleted",
        "hidden",
        "version",
        "hidden_link",
    ],
)
def test_binding_repository(db, mode):
    conn, url = db

    actor = uuid4()
    chat = uuid4()
    request = uuid4()
    project = uuid4() if mode == "project" else None
    file_ids = [uuid4(), uuid4()]

    kind = "project" if project else "personal"
    scope = {"kind": kind}

    if project:
        scope["project_id"] = str(project)

    repository = PostgresBindingRepository(url)

    def execute(sql, params=()):
        return conn.execute(sql, params)

    try:
        for file_id in file_ids:
            execute(
                """
                INSERT INTO files.file_objects (
                    id, uploader_id, scope_kind,
                    project_id, personal_chat_id,
                    filename, media_type, size_bytes,
                    original_object_key, storage_state,
                    upload_deadline_at, stored_at
                )
                VALUES (
                    %s, %s, %s, %s, %s,
                    'test.txt', 'text/plain', 10,
                    %s, 'stored',
                    now() + interval '1 hour', now()
                )
                """,
                (
                    file_id,
                    uuid4() if mode == "foreign" else actor,
                    kind,
                    project,
                    None if project else chat,
                    f"test/{file_id}",
                ),
            )

        if mode == "deleted":
            execute(
                """
                UPDATE files.file_objects
                SET deleted_at = now()
                WHERE id = %s
                """,
                (file_ids[1],),
            )

        args = {
            "actor_id": str(actor),
            "chat_id": str(chat),
            "scope": scope,
            "file_ids": [str(i) for i in file_ids],
        }

        if mode in {"foreign", "deleted"}:
            with pytest.raises(AccessDenied):
                asyncio.run(repository.get_sources(**args))

        else:
            sources = asyncio.run(
                repository.get_sources(**args)
            )

            assert len(sources) == 2
            assert sources[0]["version"] == "v1"
            assert sources[0]["kind"] == "file"
            assert sources[0]["source_id"] == str(file_ids[0])

            bind_args = {
                **args,
                "request_id": str(request),
                "sources": sources,
            }

            if mode == "hidden":
                execute(
                    """
                    INSERT INTO files.scope_states
                        (scope_kind, scope_id, state)
                    VALUES ('chat', %s, 'hidden')
                    """,
                    (chat,),
                )

            if mode == "hidden_link":
                execute(
                    """
                    INSERT INTO files.file_chat_links
                        (file_id, chat_id, hidden_at, purge_after)
                    VALUES (%s, %s, now(), now())
                    """,
                    (file_ids[1], chat),
                )

            if mode == "version":
                execute(
                    """
                    UPDATE files.file_objects
                    SET version = 'v2'
                    WHERE id = %s
                    """,
                    (file_ids[1],),
                )

            if mode == "rollback":
                execute(
                    """
                    UPDATE files.file_objects
                    SET deleted_at = now()
                    WHERE id = %s
                    """,
                    (file_ids[1],),
                )

            if mode in {
                "hidden", "version", "rollback", "hidden_link"
            }:
                with pytest.raises(AccessDenied):
                    asyncio.run(
                        repository.bind_atomic(**bind_args)
                    )

            else:
                asyncio.run(
                    repository.bind_atomic(**bind_args)
                )

                if mode == "repeat":
                    asyncio.run(
                        repository.bind_atomic(**bind_args)
                    )

                if mode == "conflict":
                    changed = {
                        **bind_args,
                        "file_ids": [str(file_ids[0])],
                        "sources": sources[:1],
                    }

                    with pytest.raises(BindingConflict):
                        asyncio.run(
                            repository.bind_atomic(**changed)
                        )

        links = execute(
            """
            SELECT count(*)
            FROM files.file_chat_links
            WHERE chat_id = %s AND hidden_at IS NULL
            """,
            (chat,),
        ).fetchone()[0]

        bindings = execute(
            """
            SELECT count(*)
            FROM files.file_bindings
            WHERE request_id = %s
            """,
            (request,),
        ).fetchone()[0]

        if mode in {"personal", "project", "repeat", "conflict"}:
            assert links == 2
            assert bindings == 1
        else:
            assert links == 0
            assert bindings == 0

    finally:
        execute(
            "DELETE FROM files.file_bindings WHERE request_id = %s",
            (request,),
        )

        execute(
            "DELETE FROM files.file_chat_links WHERE chat_id = %s",
            (chat,),
        )

        execute(
            "DELETE FROM files.file_objects WHERE id = ANY(%s)",
            (file_ids,),
        )

        execute(
            "DELETE FROM files.scope_states WHERE scope_id = %s",
            (chat,),
        )
