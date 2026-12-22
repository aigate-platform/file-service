import asyncio

import pytest

from file_service.backend import AccessDenied
from file_service.skills import (
    SkillService,
    SkillInput,
    SkillReadRequest,
    SkillNotFound,
    InvalidSkillUpdate,
)


class FakeBackend:

    async def check_access(self, **kwargs):
        if kwargs["actor_id"] != "user-1":
            raise AccessDenied()

        return {"allowed": True, "sources": []}


class FakeRepository:

    def __init__(self):
        self.items = {}

    async def get_owner(self, skill_id):
        item = self.items.get(skill_id)
        return item[0] if item else None

    async def list_owned(self, owner_id):
        return [
            data for owner, data in self.items.values()
            if owner == owner_id
        ]

    async def get_owned(self, owner_id, skill_id):
        item = self.items.get(skill_id)

        if item and item[0] == owner_id:
            return item[1]

        return None

    async def create(self, owner_id, payload):
        skill_id = f"skill-{len(self.items) + 1}"
        data = {"skill_id": skill_id, **payload}
        self.items[skill_id] = (owner_id, data)
        return data

    async def update_owned(
        self, owner_id, skill_id, changes
    ):
        data = await self.get_owned(owner_id, skill_id)

        if data is None:
            return None

        data.update(changes)
        return data

    async def delete_owned(self, owner_id, skill_id):
        if await self.get_owned(owner_id, skill_id) is None:
            return False

        del self.items[skill_id]
        return True


@pytest.fixture
def service():
    return SkillService(
        FakeBackend(), FakeRepository()
    )


def run(coro):
    return asyncio.run(coro)


def create(service, name="Test"):
    return run(service.create_skill(
        "user-1",
        SkillInput(name=name, text="Prompt"),
        "trace-1",
    ))


def test_create_skill(service):
    skill = create(service)
    assert skill["name"] == "Test"
    assert skill["text"] == "Prompt"


def test_list_skills(service):
    create(service)
    result = run(service.list_skills(
        "user-1", "trace-1"
    ))
    assert len(result["items"]) == 1


def test_get_skill(service):
    skill = create(service)
    result = run(service.get_skill(
        "user-1", skill["skill_id"], "trace-1"
    ))
    assert result == skill


def test_update_skill(service):
    skill = create(service)
    result = run(service.update_skill(
        "user-1", skill["skill_id"],
        {"name": "Updated"}, "trace-1"
    ))
    assert result["name"] == "Updated"


def test_delete_skill(service):
    skill = create(service)
    result = run(service.delete_skill(
        "user-1", skill["skill_id"], "trace-1"
    ))
    assert result == {"accepted": True}


def test_missing_skill(service):
    with pytest.raises(SkillNotFound):
        run(service.get_skill(
            "user-1", "missing", "trace-1"
        ))


def test_invalid_update(service):
    skill = create(service)

    with pytest.raises(InvalidSkillUpdate):
        run(service.update_skill(
            "user-1", skill["skill_id"],
            {"owner_id": "user-2"}, "trace-1"
        ))


def test_foreign_skill(service):
    skill = run(service.repository.create(
        "user-2",
        {"name": "Private", "text": "Secret"}
    ))

    with pytest.raises(SkillNotFound):
        run(service.get_skill(
            "user-1", skill["skill_id"], "trace-1"
        ))


def test_backend_denied(service):
    with pytest.raises(AccessDenied):
        run(service.list_skills(
            "user-2", "trace-1"
        ))


def test_read_preserves_order(service):
    first = create(service, "First")
    second = create(service, "Second")

    result = run(service.read_skills(
        SkillReadRequest(skill_ids=[
            second["skill_id"],
            first["skill_id"],
        ]),
        "trace-1", "request-1", "execution-1",
    ))

    assert [
        item["name"] for item in result["items"]
    ] == ["Second", "First"]


def test_read_foreign_skill(service):
    skill = run(service.repository.create(
        "user-2",
        {"name": "Private", "text": "Secret"}
    ))

    with pytest.raises(AccessDenied):
        run(service.read_skills(
            SkillReadRequest(
                skill_ids=[skill["skill_id"]]
            ),
            "trace-1", "request-1", "execution-1",
        ))


def test_read_missing_skill(service):
    with pytest.raises(SkillNotFound):
        run(service.read_skills(
            SkillReadRequest(skill_ids=["missing"]),
            "trace-1", "request-1", "execution-1",
        ))


def test_empty_read_checks_backend(service):
    calls = []

    async def check_access(**kwargs):
        calls.append(kwargs)
        return {"allowed": True, "sources": []}

    service.backend.check_access = check_access

    result = run(service.read_skills(
        SkillReadRequest(skill_ids=[]),
        "trace-1", "request-1", "execution-1",
    ))

    assert result == {"items": []}
    assert len(calls) == 1
    assert calls[0]["actor_id"] is None
    assert calls[0]["request_id"] == "request-1"
    assert calls[0]["execution_id"] == "execution-1"


def test_empty_read_denied(service):
    with pytest.raises(AccessDenied):
        run(service.read_skills(
            SkillReadRequest(skill_ids=[]),
            "trace-1", "request-1", "execution-1",
        ))
