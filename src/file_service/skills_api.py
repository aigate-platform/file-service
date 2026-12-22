import secrets

from pydantic import BaseModel

from fastapi import APIRouter, Depends, Header, HTTPException

from file_service.backend import (
    AccessDenied,
    BackendUnavailable,
)

from file_service.skills import (
    Skill,
    SkillInput,
    SkillReadRequest,
    SkillNotFound,
    InvalidSkillUpdate,
)


class SkillList(BaseModel):
    items: list[Skill]


class SkillAck(BaseModel):
    accepted: bool


def create_skills_router(service, token):
    router = APIRouter(prefix="/internal/v1")

    def context(
        authorization: str = Header(default=""),
        x_actor_id: str = Header(default=""),
        x_trace_id: str = Header(default=""),
    ):
        expected = f"Bearer {token}"

        if not token or not secrets.compare_digest(
            authorization.encode(),
            expected.encode(),
        ):
            raise HTTPException(
                status_code=401,
                detail="Unauthorized",
            )

        if not x_actor_id.strip() or not x_trace_id.strip():
            raise HTTPException(
                status_code=400,
                detail="Actor and trace IDs required",
            )

        return x_actor_id, x_trace_id

    async def execute(method, *args):
        try:
            return await method(*args)

        except AccessDenied:
            raise HTTPException(
                status_code=403,
                detail="Access denied",
            ) from None

        except SkillNotFound:
            raise HTTPException(
                status_code=404,
                detail="Skill not found",
            ) from None

        except InvalidSkillUpdate:
            raise HTTPException(
                status_code=400,
                detail="Invalid skill update",
            ) from None

        except BackendUnavailable:
            raise HTTPException(
                status_code=503,
                detail="Backend unavailable",
            ) from None

    @router.get("/skills", response_model=SkillList, response_model_exclude_none=True)
    async def list_skills(ctx=Depends(context)):
        return await execute(
            service.list_skills, *ctx
        )

    @router.post("/skills", status_code=201, response_model=Skill, response_model_exclude_none=True)
    async def create_skill(
        payload: SkillInput,
        ctx=Depends(context),
    ):
        actor_id, trace_id = ctx

        return await execute(
            service.create_skill,
            actor_id, payload, trace_id,
        )


    @router.post("/skills/read", response_model=SkillList, response_model_exclude_none=True)
    async def read_skills(
        payload: SkillReadRequest,
        authorization: str = Header(default=""),
        x_trace_id: str = Header(default=""),
        x_request_id: str = Header(default=""),
        x_execution_id: str = Header(default=""),
    ):
        expected = f"Bearer {token}"

        if not token or not secrets.compare_digest(
            authorization.encode(),
            expected.encode(),
        ):
            raise HTTPException(
                status_code=401,
                detail="Unauthorized",
            )

        if not all(
            value.strip()
            for value in (
                x_trace_id,
                x_request_id,
                x_execution_id,
            )
        ):
            raise HTTPException(
                status_code=400,
                detail="Required headers missing",
            )

        return await execute(
            service.read_skills,
            payload,
            x_trace_id,
            x_request_id,
            x_execution_id,
        )

    @router.get("/skills/{id}", response_model=Skill, response_model_exclude_none=True)
    async def get_skill(
        id: str,
        ctx=Depends(context),
    ):
        actor_id, trace_id = ctx

        return await execute(
            service.get_skill,
            actor_id, id, trace_id,
        )

    @router.patch("/skills/{id}", response_model=Skill, response_model_exclude_none=True)
    async def update_skill(
        id: str,
        payload: dict,
        ctx=Depends(context),
    ):
        actor_id, trace_id = ctx

        return await execute(
            service.update_skill,
            actor_id, id, payload, trace_id,
        )

    @router.delete("/skills/{id}", response_model=SkillAck)
    async def delete_skill(
        id: str,
        ctx=Depends(context),
    ):
        actor_id, trace_id = ctx

        return await execute(
            service.delete_skill,
            actor_id, id, trace_id,
        )

    return router
