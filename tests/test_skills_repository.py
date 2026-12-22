import asyncio
import os
from uuid import uuid4

import pytest

from file_service.skills_repository import (
    PostgresSkillRepository,
)


@pytest.fixture
def repository():
    url = os.getenv("TEST_DATABASE_URL")

    if not url:
        pytest.skip("Test database is not configured")

    return PostgresSkillRepository(url)


def test_postgres_skill_crud(repository):

    async def scenario():
        owner = str(uuid4())
        stranger = str(uuid4())

        skill = await repository.create(
            owner,
            {
                "name": "Integration test",
                "text": "Test prompt",
                "description": "PostgreSQL test",
            },
        )

        skill_id = skill["skill_id"]

        try:
            assert skill["name"] == "Integration test"

            assert await repository.get_owner(
                skill_id
            ) == owner

            result = await repository.get_owned(
                owner, skill_id
            )
            assert result == skill

            items = await repository.list_owned(owner)
            assert skill in items

            updated = await repository.update_owned(
                owner,
                skill_id,
                {"name": "Updated"},
            )
            assert updated["name"] == "Updated"

            assert await repository.get_owned(
                stranger, skill_id
            ) is None

            assert await repository.update_owned(
                stranger,
                skill_id,
                {"name": "Forbidden"},
            ) is None

            assert not await repository.delete_owned(
                stranger, skill_id
            )

            assert await repository.list_owned(
                stranger
            ) == []

            assert await repository.delete_owned(
                owner, skill_id
            )

            assert await repository.get_owned(
                owner, skill_id
            ) is None

        finally:
            await repository.delete_owned(
                owner, skill_id
            )

    asyncio.run(scenario())


def test_invalid_uuid(repository):

    async def scenario():
        assert await repository.get_owner(
            "invalid"
        ) is None

        assert await repository.get_owned(
            "invalid", "invalid"
        ) is None

        assert not await repository.delete_owned(
            "invalid", "invalid"
        )

    asyncio.run(scenario())
