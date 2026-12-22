from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from file_service.backend import AccessDenied


class SkillNotFound(Exception):
    pass


class InvalidSkillUpdate(Exception):
    pass


class SkillInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True
    )

    name: str = Field(min_length=1)
    text: str
    description: str | None = None


class Skill(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    text: str
    description: str | None = None


class SkillReadRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True
    )

    skill_ids: list[str]


class SkillRepository(Protocol):

    async def get_owner(self, skill_id):
        ...


    async def list_owned(self, owner_id):
        ...

    async def get_owned(self, owner_id, skill_id):
        ...

    async def create(self, owner_id, payload):
        ...

    async def update_owned(
        self, owner_id, skill_id, changes
    ):
        ...

    async def delete_owned(
        self, owner_id, skill_id
    ):
        ...


class SkillService:

    def __init__(self, backend, repository):
        self.backend = backend
        self.repository = repository

    @staticmethod
    def serialize(skill):
        return Skill.model_validate(
            skill
        ).model_dump(exclude_none=True)

    async def authorize(self, actor_id, trace_id):
        if not actor_id or not actor_id.strip():
            raise AccessDenied()

        await self.backend.check_access(
            actor_id=actor_id,
            scope={"kind": "personal"},
            action="manage_skill",
            trace_id=trace_id,
        )

    async def list_skills(self, actor_id, trace_id):
        await self.authorize(actor_id, trace_id)

        skills = await self.repository.list_owned(
            actor_id
        )

        return {
            "items": [
                self.serialize(skill)
                for skill in skills
            ]
        }

    async def get_skill(
        self, actor_id, skill_id, trace_id
    ):
        await self.authorize(actor_id, trace_id)

        skill = await self.repository.get_owned(
            actor_id, skill_id
        )

        if skill is None:
            raise SkillNotFound()

        return self.serialize(skill)

    async def create_skill(
        self, actor_id, payload, trace_id
    ):
        await self.authorize(actor_id, trace_id)

        skill = await self.repository.create(
            actor_id,
            payload.model_dump(exclude_none=True),
        )

        return self.serialize(skill)

    async def update_skill(
        self, actor_id, skill_id,
        changes, trace_id
    ):
        if not isinstance(changes, dict) or not changes:
            raise InvalidSkillUpdate()

        if set(changes) - {
            "name", "text", "description"
        }:
            raise InvalidSkillUpdate()

        if any(
            not isinstance(value, str)
            for value in changes.values()
        ):
            raise InvalidSkillUpdate()

        if "name" in changes and not changes["name"]:
            raise InvalidSkillUpdate()

        await self.authorize(actor_id, trace_id)

        skill = await self.repository.update_owned(
            actor_id, skill_id, changes
        )

        if skill is None:
            raise SkillNotFound()

        return self.serialize(skill)

    async def delete_skill(
        self, actor_id, skill_id, trace_id
    ):
        await self.authorize(actor_id, trace_id)

        deleted = await self.repository.delete_owned(
            actor_id, skill_id
        )

        if not deleted:
            raise SkillNotFound()

        return {"accepted": True}


    async def read_skills(
        self, payload, trace_id,
        request_id, execution_id
    ):
        if not all(
            isinstance(value, str) and value.strip()
            for value in (
                trace_id, request_id, execution_id
            )
        ):
            raise AccessDenied()

        if any(
            not skill_id.strip()
            for skill_id in payload.skill_ids
        ):
            raise InvalidSkillUpdate()

        if not payload.skill_ids:
            await self.backend.check_access(
                actor_id=None,
                scope={"kind": "personal"},
                action="read",
                trace_id=trace_id,
                request_id=request_id,
                execution_id=execution_id,
            )
            return {"items": []}

        items = []

        for skill_id in payload.skill_ids:
            owner_id = await self.repository.get_owner(
                skill_id
            )

            if not owner_id:
                raise SkillNotFound()

            await self.backend.check_access(
                actor_id=owner_id,
                scope={"kind": "personal"},
                action="read",
                trace_id=trace_id,
                request_id=request_id,
                execution_id=execution_id,
            )

            skill = await self.repository.get_owned(
                owner_id, skill_id
            )

            if skill is None:
                raise SkillNotFound()

            items.append(self.serialize(skill))

        return {"items": items}
