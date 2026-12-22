import json
import secrets

from urllib.parse import quote
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import Response, PlainTextResponse

from file_service.backend import AccessDenied, BackendUnavailable
from file_service.library import DocumentNotFound, PreviewUnavailable


def create_library_router(service, token):
    router = APIRouter(prefix="/internal/v1")

    async def context(
        actor_id: str = Query(min_length=1),
        scope: str = Query(...),
        authorization: str = Header(default=""),
        x_trace_id: str = Header(default=""),
    ):
        if not token or not secrets.compare_digest(
            authorization.encode(),
            f"Bearer {token}".encode(),
        ):
            raise HTTPException(401, "Unauthorized")

        if not x_trace_id.strip():
            raise HTTPException(400, "Trace ID required")

        try:
            parsed_scope = json.loads(scope)
            if not isinstance(parsed_scope, dict):
                raise ValueError()
        except ValueError:
            raise HTTPException(422, "Invalid scope") from None

        return actor_id, parsed_scope, x_trace_id

    async def execute(operation, *args):
        try:
            return await operation(*args)
        except AccessDenied:
            raise HTTPException(403, "Access denied") from None
        except DocumentNotFound:
            raise HTTPException(404, "Document not found") from None
        except BackendUnavailable:
            raise HTTPException(503, "Backend unavailable") from None
        except PreviewUnavailable:
            raise HTTPException(415, "Preview unavailable") from None

    async def download_document(kind, id, ctx):
        document, content = await execute(
            service.download, kind, id, *ctx
        )

        filename = quote(document.name, safe="")

        return Response(
            content=content,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition":
                    f"attachment; filename*=UTF-8''{filename}",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    @router.get("/files")
    async def list_files(ctx=Depends(context)):
        return await execute(
            service.list_documents, "file", *ctx
        )

    @router.get("/files/{id}")
    async def get_file(id: str, ctx=Depends(context)):
        return await execute(
            service.get_document, "file", id, *ctx
        )

    @router.get("/files/{id}/download")
    async def download_file(id: str, ctx=Depends(context)):
        return await download_document("file", id, ctx)

    @router.get("/files/{id}/preview")
    async def preview_file(id: str, ctx=Depends(context)):
        content = await execute(
            service.preview, id, *ctx
        )
        return PlainTextResponse(
            content,
            headers={
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
                "Content-Security-Policy": "default-src 'none'; sandbox",
            },
        )

    @router.get("/knowledge")
    async def list_knowledge(ctx=Depends(context)):
        return await execute(
            service.list_documents, "knowledge", *ctx
        )

    @router.get("/knowledge/{id}")
    async def get_knowledge(id: str, ctx=Depends(context)):
        return await execute(
            service.get_document, "knowledge", id, *ctx
        )

    @router.get("/knowledge/{id}/download")
    async def download_knowledge(id: str, ctx=Depends(context)):
        return await download_document("knowledge", id, ctx)

    return router
