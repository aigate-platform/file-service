import os
from uuid import uuid4

import psycopg
import pytest

from file_service.library_models import Scope
from file_service.library_repository import (
    PostgresLibraryRepository,
)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def database_url():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not configured")
    return url


@pytest.fixture
def documents(database_url):
    owner = uuid4()
    chat = uuid4()
    project = uuid4()

    records = {
        "personal": uuid4(),
        "project": uuid4(),
        "knowledge": uuid4(),
        "deleted": uuid4(),
        "staging": uuid4(),
    }

    with psycopg.connect(database_url) as conn:
        for kind, file_id in records.items():
            scope = (
                "personal"
                if kind in ("deleted", "staging")
                else kind
            )

            conn.execute("""
                INSERT INTO files.file_objects (
                    id, uploader_id, scope_kind,
                    project_id, personal_chat_id,
                    filename, media_type, size_bytes,
                    original_object_key, storage_state,
                    upload_deadline_at, stored_at,
                    deleted_at
                )
                VALUES (
                    %s, %s, %s, %s, %s,
                    'test.txt', 'text/plain', 10,
                    %s, %s,
                    now() + interval '1 hour',
                    now(),
                    CASE WHEN %s THEN now() ELSE NULL END
                )
            """, (
                file_id, owner, scope,
                project if scope == "project" else None,
                chat if scope == "personal" else None,
                str(file_id),
                "staging" if kind == "staging" else "stored",
                kind == "deleted",
            ))

    try:
        yield owner, chat, project, records
    finally:
        with psycopg.connect(database_url) as conn:
            conn.execute(
                "DELETE FROM files.file_objects "
                "WHERE id = ANY(%s)",
                (list(records.values()),),
            )


@pytest.mark.anyio
async def test_personal_library(database_url, documents):
    owner, chat, _, records = documents
    repo = PostgresLibraryRepository(database_url)

    result = await repo.list_documents(
        Scope(kind="personal", chat_id=str(chat)),
        owner_id=str(owner),
    )

    assert len(result) == 1
    assert result[0].info.file_id == str(records["personal"])


@pytest.mark.anyio
async def test_foreign_owner(database_url, documents):
    repo = PostgresLibraryRepository(database_url)

    result = await repo.list_documents(
        Scope(kind="personal"),
        owner_id=str(uuid4()),
    )

    assert result == []


@pytest.mark.anyio
async def test_project_library(database_url, documents):
    _, _, project, records = documents
    repo = PostgresLibraryRepository(database_url)

    result = await repo.list_documents(
        Scope(kind="project", project_id=str(project))
    )

    assert len(result) == 1
    assert result[0].info.file_id == str(records["project"])


@pytest.mark.anyio
async def test_knowledge_document(database_url, documents):
    _, _, _, records = documents
    repo = PostgresLibraryRepository(database_url)

    result = await repo.get_document(
        "knowledge", str(records["knowledge"])
    )

    assert result is not None
    assert result.info.scope.kind == "knowledge"
    assert result.info.version == "v1"


@pytest.mark.anyio
@pytest.mark.parametrize("kind", ["deleted", "staging"])
async def test_unavailable_document(
    database_url, documents, kind
):
    _, _, _, records = documents
    repo = PostgresLibraryRepository(database_url)

    assert await repo.get_document(
        "file", str(records[kind])
    ) is None


@pytest.mark.anyio
async def test_wrong_document_kind(database_url, documents):
    _, _, _, records = documents
    repo = PostgresLibraryRepository(database_url)

    assert await repo.get_document(
        "file", str(records["knowledge"])
    ) is None


@pytest.mark.anyio
async def test_invalid_id(database_url):
    repo = PostgresLibraryRepository(database_url)

    assert await repo.get_document(
        "file", "invalid-id"
    ) is None


@pytest.mark.anyio
@pytest.mark.parametrize(
    "scope_kind,position",
    [
        ("personal_user", 0),
        ("chat", 1),
        ("project", 2),
    ],
)
async def test_hidden_scope(
    database_url, documents, scope_kind, position
):
    scope_id = documents[position]
    records = documents[3]
    repo = PostgresLibraryRepository(database_url)

    with psycopg.connect(database_url) as conn:
        conn.execute("""
            INSERT INTO files.scope_states (
                scope_kind, scope_id, state
            )
            VALUES (%s, %s, 'hidden')
        """, (scope_kind, scope_id))

    try:
        kind = (
            "project"
            if scope_kind == "project"
            else "personal"
        )

        assert await repo.get_document(
            "file", str(records[kind])
        ) is None

    finally:
        with psycopg.connect(database_url) as conn:
            conn.execute("""
                DELETE FROM files.scope_states
                WHERE scope_kind = %s
                  AND scope_id = %s
            """, (scope_kind, scope_id))


@pytest.mark.anyio
async def test_project_chat_link(
    database_url, documents
):
    _, chat, project, records = documents
    repo = PostgresLibraryRepository(database_url)

    scope = Scope(
        kind="project",
        project_id=str(project),
        chat_id=str(chat),
    )

    assert await repo.list_documents(scope) == []

    with psycopg.connect(database_url) as conn:
        conn.execute("""
            INSERT INTO files.file_chat_links (
                file_id, chat_id
            )
            VALUES (%s, %s)
        """, (records["project"], chat))

    result = await repo.list_documents(scope)

    assert len(result) == 1
    assert result[0].info.file_id == str(
        records["project"]
    )

    with psycopg.connect(database_url) as conn:
        conn.execute("""
            UPDATE files.file_chat_links
            SET hidden_at = now(),
                purge_after = now() + interval '1 day'
            WHERE file_id = %s AND chat_id = %s
        """, (records["project"], chat))

    assert await repo.list_documents(scope) == []


@pytest.mark.anyio
async def test_library_pagination(database_url, documents):
    owner, _, _, records = documents
    repo = PostgresLibraryRepository(database_url)

    with psycopg.connect(database_url) as conn:
        conn.execute("""
            UPDATE files.file_objects
            SET deleted_at = NULL
            WHERE id = %s
        """, (records["deleted"],))

    scope = Scope(kind="personal")

    first = await repo.list_documents(
        scope,
        owner_id=str(owner),
        limit=1,
    )

    assert len(first) == 1

    second = await repo.list_documents(
        scope,
        owner_id=str(owner),
        limit=1,
        after=(
            first[0].created_at,
            first[0].info.file_id,
        ),
    )

    assert len(second) == 1
    assert first[0].info.file_id != second[0].info.file_id

    third = await repo.list_documents(
        scope,
        owner_id=str(owner),
        limit=1,
        after=(
            second[0].created_at,
            second[0].info.file_id,
        ),
    )

    assert third == []


@pytest.mark.anyio
async def test_service_deleted_document(
    database_url, documents
):
    _, _, _, records = documents
    repo = PostgresLibraryRepository(database_url)
    file_id = records["deleted"]

    with psycopg.connect(database_url) as conn:
        conn.execute("""
            UPDATE files.file_objects
            SET purge_after = now() + interval '1 day'
            WHERE id = %s
        """, (file_id,))

    assert await repo.get_document(
        "file", str(file_id)
    ) is None

    result = await repo.get_document(
        "file", str(file_id),
        include_deleted=True,
    )

    assert result is not None
    assert result.info.file_id == str(file_id)


@pytest.mark.anyio
async def test_service_expired_document(
    database_url, documents
):
    _, _, _, records = documents
    repo = PostgresLibraryRepository(database_url)
    file_id = records["deleted"]

    with psycopg.connect(database_url) as conn:
        conn.execute("""
            UPDATE files.file_objects
            SET deleted_at = now() - interval '2 days',
                purge_after = now() - interval '1 day'
            WHERE id = %s
        """, (file_id,))

    assert await repo.get_document(
        "file", str(file_id),
        include_deleted=True,
    ) is None


@pytest.mark.anyio
async def test_service_purged_scope(
    database_url, documents
):
    owner, _, _, records = documents
    repo = PostgresLibraryRepository(database_url)

    with psycopg.connect(database_url) as conn:
        conn.execute("""
            INSERT INTO files.scope_states (
                scope_kind, scope_id, state
            )
            VALUES ('personal_user', %s, 'purged')
        """, (owner,))

    try:
        assert await repo.get_document(
            "file", str(records["personal"]),
            include_deleted=True,
        ) is None

    finally:
        with psycopg.connect(database_url) as conn:
            conn.execute("""
                DELETE FROM files.scope_states
                WHERE scope_kind = 'personal_user'
                  AND scope_id = %s
            """, (owner,))


@pytest.mark.anyio
async def test_service_deleted_listing(
    database_url, documents
):
    owner, _, _, records = documents
    repo = PostgresLibraryRepository(database_url)

    with psycopg.connect(database_url) as conn:
        conn.execute("""
            UPDATE files.file_objects
            SET purge_after = now() + interval '1 day'
            WHERE id = %s
        """, (records["deleted"],))

    scope = Scope(kind="personal")

    normal = await repo.list_documents(
        scope, owner_id=str(owner)
    )

    service = await repo.list_documents(
        scope,
        owner_id=str(owner),
        include_deleted=True,
    )

    deleted_id = str(records["deleted"])

    assert deleted_id not in [
        r.info.file_id for r in normal
    ]

    assert deleted_id in [
        r.info.file_id for r in service
    ]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "state,expected",
    [
        ("hidden", True),
        ("expired", False),
        ("purged", False),
    ],
)
async def test_service_hidden_chat_link(
    database_url, documents, state, expected
):
    _, chat, project, records = documents
    repo = PostgresLibraryRepository(database_url)

    scope = Scope(
        kind="project",
        project_id=str(project),
        chat_id=str(chat),
    )

    with psycopg.connect(database_url) as conn:
        conn.execute("""
            INSERT INTO files.file_chat_links (
                file_id, chat_id,
                hidden_at, purge_after
            )
            VALUES (
                %s, %s,
                now() - interval '2 days',
                CASE WHEN %s
                    THEN now() - interval '1 day'
                    ELSE now() + interval '1 day'
                END
            )
        """, (
            records["project"],
            chat,
            state == "expired",
        ))

        conn.execute("""
            INSERT INTO files.scope_states (
                scope_kind, scope_id, state
            )
            VALUES ('chat', %s, %s)
        """, (
            chat,
            "purged" if state == "purged" else "hidden",
        ))

    try:
        assert await repo.list_documents(scope) == []

        result = await repo.list_documents(
            scope,
            include_deleted=True,
        )

        assert bool(result) is expected

        if expected:
            assert result[0].info.file_id == str(
                records["project"]
            )

    finally:
        with psycopg.connect(database_url) as conn:
            conn.execute("""
                DELETE FROM files.scope_states
                WHERE scope_kind = 'chat'
                  AND scope_id = %s
            """, (chat,))
