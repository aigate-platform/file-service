import secrets

from fastapi import APIRouter, Header, HTTPException

from file_service.backend import (
    AccessDenied,
    BackendUnavailable,
)
from file_service.binding import BindRequest
from file_service.binding_repository import BindingConflict


def create_binding_router(service, token):
    router = APIRouter(prefix="/internal/v1")

    @router.post("/files/bind")
    async def bind_files(
        payload: BindRequest,
        authorization: str = Header(default=""),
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

        if not x_trace_id.strip():
            raise HTTPException(
                status_code=400,
                detail="Trace ID required",
            )

        try:
            return await service.bind(
                payload, x_trace_id
            )

        except AccessDenied:
            raise HTTPException(
                status_code=403,
                detail="Access denied",
            ) from None

        except BindingConflict:
            raise HTTPException(
                status_code=409,
                detail="Binding conflict",
            ) from None

        except BackendUnavailable:
            raise HTTPException(
                status_code=503,
                detail="Backend unavailable",
            ) from None

    return router
