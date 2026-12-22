import secrets

from typing import Literal
from urllib.parse import quote

from fastapi import (
    APIRouter, Depends, Header,
    HTTPException, Query,
)
from fastapi.responses import Response, PlainTextResponse

from file_service.backend import (
    AccessDenied,
    BackendUnavailable,
)
from file_service.library import (
    DocumentNotFound,
    PreviewUnavailable,
)
from file_service.library_models import (
    Scope, FileInfo, FilePage,
)


def create_library_routes(
    listing, details, content, token
):
    router = APIRouter(prefix="/internal/v1")

    async def context(
        x_actor_id: str = Header(..., min_length=1),
        x_trace_id: str = Header(..., min_length=1),
        authorization: str = Header(default=""),
    ):
        if not token or not secrets.compare_digest(
            authorization.encode(),
            f"Bearer {token}".encode(),
        ):
            raise HTTPException(401, "Unauthorized")

        if not x_actor_id.strip():
            raise HTTPException(400, "Actor ID required")

        if not x_trace_id.strip():
            raise HTTPException(400, "Trace ID required")

        return x_actor_id, x_trace_id

    async def execute(operation, *args, **kwargs):
        try:
            return await operation(*args, **kwargs)
        except AccessDenied:
            raise HTTPException(403, "Access denied") from None
        except DocumentNotFound:
            raise HTTPException(404, "Document not found") from None
        except BackendUnavailable:
            raise HTTPException(503, "Service unavailable") from None
        except PreviewUnavailable:
            raise HTTPException(422, "Preview unavailable") from None
        except ValueError:
            raise HTTPException(422, "Invalid request") from None

    @router.get(
        "/files",
        response_model=FilePage,
        response_model_exclude_none=True,
        operation_id="F02_get_internal_v1_files",
    )
    async def list_files(
        scope_kind: Literal["personal", "project"],
        chat_id: str | None = Query(None, min_length=1),
        project_id: str | None = Query(None, min_length=1),
        cursor: str | None = Query(None, min_length=1),
        limit: int = Query(50, ge=0),
        incident_id: str | None = Query(None, min_length=1),
        owner_id: str | None = Query(None, min_length=1),
        include_deleted: bool = False,
        ctx=Depends(context),
    ):
        actor_id, trace_id = ctx

        try:
            scope = Scope(
                kind=scope_kind,
                chat_id=chat_id,
                project_id=project_id,
            )
        except ValueError:
            raise HTTPException(422, "Invalid scope") from None

        return await execute(
            listing.list_documents,
            actor_id, scope, trace_id,
            limit=limit,
            cursor=cursor,
            owner_id=owner_id,
            incident_id=incident_id,
            include_deleted=include_deleted,
        )

    @router.get(
        "/files/{id}",
        response_model=FileInfo,
        response_model_exclude_none=True,
        operation_id="F02_get_internal_v1_files_id",
    )
    async def get_file(
        id: str,
        incident_id: str | None = Query(None, min_length=1),
        include_deleted: bool = False,
        ctx=Depends(context),
    ):
        return await execute(
            details.get_document,
            "file", id, *ctx,
            incident_id=incident_id,
            include_deleted=include_deleted,
        )

    async def download_document(
        kind, id, ctx, **kwargs
    ):
        info, data = await execute(
            content.download,
            kind, id, *ctx, **kwargs,
        )

        filename = quote(info.filename, safe="")

        return Response(
            content=data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition":
                    f"attachment; filename*=UTF-8''{filename}",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    @router.get(
        "/files/{id}/download",
        response_class=Response,
        operation_id="F02_get_internal_v1_files_id_download",
        responses={
            200: {
                "content": {
                    "application/octet-stream": {
                        "schema": {
                            "type": "string",
                            "format": "binary",
                        }
                    }
                }
            }
        },
    )
    async def download_file(
        id: str,
        incident_id: str | None = Query(None, min_length=1),
        include_deleted: bool = False,
        ctx=Depends(context),
    ):
        return await download_document(
            "file", id, ctx,
            incident_id=incident_id,
            include_deleted=include_deleted,
        )

    @router.get(
        "/files/{id}/preview",
        response_class=PlainTextResponse,
        operation_id="F02_get_internal_v1_files_id_preview",
    )
    async def preview_file(
        id: str,
        incident_id: str | None = Query(None, min_length=1),
        include_deleted: bool = False,
        ctx=Depends(context),
    ):
        result = await execute(
            content.preview,
            id, *ctx,
            incident_id=incident_id,
            include_deleted=include_deleted,
        )

        return PlainTextResponse(
            result,
            headers={
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
                "Content-Security-Policy":
                    "default-src 'none'; sandbox",
            },
        )

    @router.get(
        "/knowledge",
        response_model=FilePage,
        response_model_exclude_none=True,
        operation_id="F05_get_internal_v1_knowledge",
    )
    async def list_knowledge(
        cursor: str | None = Query(None, min_length=1),
        limit: int = Query(50, ge=0),
        ctx=Depends(context),
    ):
        actor_id, trace_id = ctx

        return await execute(
            listing.list_documents,
            actor_id,
            Scope(kind="knowledge"),
            trace_id,
            limit=limit,
            cursor=cursor,
        )

    @router.get(
        "/knowledge/{id}",
        response_model=FileInfo,
        response_model_exclude_none=True,
        operation_id="F05_get_internal_v1_knowledge_id",
    )
    async def get_knowledge(
        id: str,
        ctx=Depends(context),
    ):
        return await execute(
            details.get_document,
            "knowledge", id, *ctx,
        )

    @router.get(
        "/knowledge/{id}/download",
        response_class=Response,
        operation_id="F05_get_internal_v1_knowledge_id_download",
        responses={
            200: {
                "content": {
                    "application/octet-stream": {
                        "schema": {
                            "type": "string",
                            "format": "binary",
                        }
                    }
                }
            }
        },
    )
    async def download_knowledge(
        id: str,
        ctx=Depends(context),
    ):
        return await download_document(
            "knowledge", id, ctx,
        )

    return router
