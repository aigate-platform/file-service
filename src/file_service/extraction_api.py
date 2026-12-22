import json
import secrets
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Header, HTTPException
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from file_service.backend import AccessDenied, BackendUnavailable
from file_service.meta_storage import build_and_validate_meta
from file_service.ocr_client import OCRClient, OCRServiceError
from file_service.parsers import (
    inspect_pdf_pages,
    parse_csv,
    parse_docx,
    parse_txt_or_md,
    parse_xlsx_visible_only,
)


class ReadSourcesRequest(BaseModel):
    actor_id: UUID | None = None
    request_id: str | None = None
    execution_id: str | None = None
    scope: Literal["personal", "project"]
    chat_id: UUID | None = None
    project_id: UUID | None = None
    file_ids: list[UUID] = Field(min_length=1)


class IndexStatusPatch(BaseModel):
    expected_version: int
    index_status: Literal["indexing", "indexed", "failed"]
    error_message: str | None = None


class ExtractionService:
    """Handles Q2 text extraction, OCR, .meta validation, S3 non-overwrite, Q3, and indexing (M04-M08)."""

    def __init__(self, database_url: str, storage, redis_client, ocr_client: OCRClient, backend_client):
        self.database_url = database_url
        self.storage = storage
        self.redis = redis_client
        self.ocr = ocr_client
        self.backend = backend_client

    async def prepare(self, file_id: UUID) -> dict:
        async with await psycopg.AsyncConnection.connect(
            self.database_url, row_factory=dict_row
        ) as conn:
            async with conn.transaction():
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT id, storage_state, deleted_at, version, text_state, current_job_id
                        FROM files.file_objects
                        WHERE id = %s
                        FOR UPDATE
                        """,
                        (file_id,),
                    )
                    row = await cur.fetchone()
                    if row is None or row["deleted_at"] is not None or row["storage_state"] != "stored":
                        raise HTTPException(status_code=404, detail="File not available")

                    if row["text_state"] == "ready" and row["current_job_id"] is not None:
                        return {
                            "file_id": str(file_id),
                            "job_id": str(row["current_job_id"]),
                            "status": "ready",
                        }

                    await cur.execute(
                        """
                        INSERT INTO files.extraction_jobs (file_id, file_version, status)
                        VALUES (%s, %s, 'queued')
                        ON CONFLICT (file_id, file_version)
                        DO UPDATE SET updated_at = NOW()
                        RETURNING id, status
                        """,
                        (file_id, row["version"]),
                    )
                    job = await cur.fetchone()

                    await cur.execute(
                        """
                        UPDATE files.file_objects
                        SET text_state = 'processing',
                            current_job_id = %s,
                            updated_at = NOW()
                        WHERE id = %s AND version = %s
                        """,
                        (job["id"], file_id, row["version"]),
                    )

        await self.redis.lpush(
            "Q2",
            json.dumps(
                {
                    "file_id": str(file_id),
                    "job_id": str(job["id"]),
                    "file_version": row["version"],
                }
            ),
        )
        return {"file_id": str(file_id), "job_id": str(job["id"]), "status": job["status"]}

    async def process_q2_job(self, raw_payload: str) -> None:
        msg = json.loads(raw_payload)
        file_id = UUID(msg["file_id"])
        job_id = UUID(msg["job_id"])
        expected_version = int(msg["file_version"])

        async with await psycopg.AsyncConnection.connect(
            self.database_url, row_factory=dict_row
        ) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT id, mime_type, s3_raw_key, storage_state, deleted_at, version, text_state
                    FROM files.file_objects
                    WHERE id = %s
                    """,
                    (file_id,),
                )
                row = await cur.fetchone()

        if (
            row is None
            or row["deleted_at"] is not None
            or row["storage_state"] != "stored"
            or row["version"] != expected_version
            or row["text_state"] == "ready"
        ):
            return

        raw_bytes: bytes = await self.storage.get_bytes(row["s3_raw_key"])
        mime = row["mime_type"].lower()

        try:
            if mime in ("text/plain", "text/markdown"):
                full_text = parse_txt_or_md(raw_bytes)
                page_offsets = [{"page": 1, "start": 0, "end": len(full_text)}]
            elif mime == "text/csv":
                full_text = parse_csv(raw_bytes)
                page_offsets = [{"page": 1, "start": 0, "end": len(full_text)}]
            elif mime == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
                full_text = parse_docx(raw_bytes)
                page_offsets = [{"page": 1, "start": 0, "end": len(full_text)}]
            elif mime == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
                full_text = parse_xlsx_visible_only(raw_bytes)
                page_offsets = [{"page": 1, "start": 0, "end": len(full_text)}]
            elif mime in ("image/png", "image/jpeg"):
                full_text = await self.ocr.recognize(
                    raw_bytes, filename=f"{file_id}.img", content_type=mime, trace_id=str(job_id)
                )
                page_offsets = [{"page": 1, "start": 0, "end": len(full_text)}]
            elif mime == "application/pdf":
                pages = inspect_pdf_pages(raw_bytes)
                parts: list[str] = []
                page_offsets = []
                cursor = 0
                for idx, page in enumerate(pages):
                    if idx > 0:
                        cursor += 2
                    if page.needs_ocr and page.image_bytes is not None:
                        p_text = await self.ocr.recognize(
                            page.image_bytes,
                            filename=f"{file_id}_p{page.page_number}.png",
                            content_type="image/png",
                            trace_id=f"{job_id}-p{page.page_number}",
                        )
                    else:
                        p_text = page.text or ""
                    parts.append(p_text)
                    page_offsets.append(
                        {"page": page.page_number, "start": cursor, "end": cursor + len(p_text)}
                    )
                    cursor += len(p_text)
                full_text = "\n\n".join(parts)
            else:
                raise ValueError(f"Unsupported MIME type: {mime}")

            meta_doc = build_and_validate_meta(file_id, job_id, full_text, page_offsets)
            text_key = f"extracted/{file_id}/{job_id}.txt"
            meta_key = f"extracted/{file_id}/{job_id}.meta"

            await self.storage.put_bytes_if_absent(text_key, full_text.encode("utf-8"), "text/plain; charset=utf-8")
            await self.storage.put_bytes_if_absent(
                meta_key, json.dumps(meta_doc, ensure_ascii=False).encode("utf-8"), "application/json"
            )

            async with await psycopg.AsyncConnection.connect(self.database_url) as conn:
                async with conn.transaction():
                    async with conn.cursor() as cur:
                        await cur.execute(
                            """
                            UPDATE files.extraction_jobs
                            SET status = 'ready', s3_text_key = %s, s3_meta_key = %s, updated_at = NOW()
                            WHERE id = %s
                            """,
                            (text_key, meta_key, job_id),
                        )
                        await cur.execute(
                            """
                            UPDATE files.file_objects
                            SET text_state = 'ready',
                                s3_text_key = %s,
                                s3_meta_key = %s,
                                index_status = 'pending',
                                updated_at = NOW()
                            WHERE id = %s AND version = %s AND deleted_at IS NULL
                            """,
                            (text_key, meta_key, file_id, expected_version),
                        )
                        if cur.rowcount == 0:
                            raise RuntimeError("File version changed or file deleted during extraction")

            await self.redis.lpush(
                "Q3",
                json.dumps(
                    {
                        "file_id": str(file_id),
                        "job_id": str(job_id),
                        "file_version": expected_version,
                        "s3_text_key": text_key,
                        "s3_meta_key": meta_key,
                    }
                ),
            )
        except (OCRServiceError, Exception) as exc:
            async with await psycopg.AsyncConnection.connect(self.database_url) as conn:
                async with conn.transaction():
                    async with conn.cursor() as cur:
                        await cur.execute(
                            """
                            UPDATE files.extraction_jobs
                            SET status = 'failed', error_message = %s, updated_at = NOW()
                            WHERE id = %s
                            """,
                            (str(exc)[:500], job_id),
                        )
                        await cur.execute(
                            """
                            UPDATE files.file_objects
                            SET text_state = 'failed', updated_at = NOW()
                            WHERE id = %s AND version = %s AND text_state != 'ready'
                            """,
                            (file_id, expected_version),
                        )

    async def get_text(self, file_id: UUID) -> dict:
        async with await psycopg.AsyncConnection.connect(
            self.database_url, row_factory=dict_row
        ) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT id, current_job_id, text_state, deleted_at, s3_text_key, s3_meta_key
                    FROM files.file_objects
                    WHERE id = %s
                    """,
                    (file_id,),
                )
                row = await cur.fetchone()

        if row is None or row["deleted_at"] is not None:
            raise HTTPException(status_code=404, detail="File not found")
        if row["text_state"] != "ready" or not row["s3_text_key"] or not row["s3_meta_key"]:
            raise HTTPException(status_code=409, detail="Extracted text not ready")

        text_val = (await self.storage.get_bytes(row["s3_text_key"])).decode("utf-8")
        meta_val = json.loads((await self.storage.get_bytes(row["s3_meta_key"])).decode("utf-8"))
        return {
            "file_id": str(file_id),
            "job_id": str(row["current_job_id"]),
            "text": text_val,
            "char_count": meta_val["char_count"],
            "pages": meta_val["pages"],
        }

    async def read_sources(self, req: ReadSourcesRequest, trace_id: str) -> dict:
        sources_check = [
            {
                "kind": "file",
                "source_id": str(fid),
                **({"chat_id": str(req.chat_id)} if req.chat_id else {}),
                **({"project_id": str(req.project_id)} if req.project_id else {}),
            }
            for fid in req.file_ids
        ]
        await self.backend.check_access(
            actor_id=str(req.actor_id) if req.actor_id else None,
            scope=req.scope,
            action="read",
            trace_id=trace_id,
            sources=sources_check,
            **({"request_id": req.request_id} if req.request_id else {}),
            **({"execution_id": req.execution_id} if req.execution_id else {}),
        )

        results = []
        async with await psycopg.AsyncConnection.connect(
            self.database_url, row_factory=dict_row
        ) as conn:
            async with conn.cursor() as cur:
                for fid in req.file_ids:
                    await cur.execute(
                        """
                        SELECT f.id, f.filename, f.text_state, f.deleted_at, f.s3_text_key, f.s3_meta_key
                        FROM files.file_objects f
                        WHERE f.id = %s
                          AND f.deleted_at IS NULL
                          AND f.text_state = 'ready'
                          AND NOT EXISTS (
                              SELECT 1 FROM files.file_chat_links l
                              WHERE l.file_id = f.id AND l.chat_id = %s AND l.hidden_at IS NOT NULL
                          )
                        """,
                        (fid, req.chat_id),
                    )
                    row = await cur.fetchone()
                    if row is None:
                        continue
                    txt = (await self.storage.get_bytes(row["s3_text_key"])).decode("utf-8")
                    meta = json.loads((await self.storage.get_bytes(row["s3_meta_key"])).decode("utf-8"))
                    results.append(
                        {
                            "file_id": str(fid),
                            "filename": row["filename"],
                            "text": txt,
                            "pages": meta.get("pages", []),
                        }
                    )
        return {"sources": results}

    async def patch_index_status(self, file_id: UUID, body: IndexStatusPatch) -> dict:
        async with await psycopg.AsyncConnection.connect(
            self.database_url, row_factory=dict_row
        ) as conn:
            async with conn.transaction():
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT id, version, deleted_at, index_status
                        FROM files.file_objects
                        WHERE id = %s
                        FOR UPDATE
                        """,
                        (file_id,),
                    )
                    row = await cur.fetchone()
                    if row is None:
                        raise HTTPException(status_code=404, detail="File not found")
                    if row["deleted_at"] is not None:
                        raise HTTPException(status_code=409, detail="Cannot index deleted file")
                    if row["version"] != body.expected_version:
                        raise HTTPException(status_code=409, detail="File version mismatch")

                    await cur.execute(
                        """
                        UPDATE files.file_objects
                        SET index_status = %s, updated_at = NOW()
                        WHERE id = %s AND version = %s AND deleted_at IS NULL
                        """,
                        (body.index_status, file_id, body.expected_version),
                    )
        return {
            "file_id": str(file_id),
            "version": body.expected_version,
            "index_status": body.index_status,
        }


def create_extraction_router(service: ExtractionService, token: str) -> APIRouter:
    router = APIRouter(prefix="/internal/v1")

    def verify_auth(authorization: str) -> None:
        expected = f"Bearer {token}"
        if not token or not secrets.compare_digest(authorization.encode(), expected.encode()):
            raise HTTPException(status_code=401, detail="Unauthorized")

    @router.post("/files/{file_id}/prepare")
    async def prepare_endpoint(file_id: UUID, authorization: str = Header(default="")):
        verify_auth(authorization)
        return await service.prepare(file_id)

    @router.get("/files/{file_id}/text")
    async def get_text_endpoint(file_id: UUID, authorization: str = Header(default="")):
        verify_auth(authorization)
        return await service.get_text(file_id)

    @router.post("/sources/files/read")
    async def read_sources_endpoint(
        payload: ReadSourcesRequest,
        authorization: str = Header(default=""),
        x_trace_id: str = Header(default=""),
    ):
        verify_auth(authorization)
        if not x_trace_id.strip():
            raise HTTPException(status_code=400, detail="Trace ID required")
        try:
            return await service.read_sources(payload, x_trace_id)
        except AccessDenied:
            raise HTTPException(status_code=403, detail="Access denied") from None
        except BackendUnavailable:
            raise HTTPException(status_code=503, detail="Backend unavailable") from None

    @router.patch("/files/{file_id}/index-status")
    async def patch_index_endpoint(
        file_id: UUID,
        body: IndexStatusPatch,
        authorization: str = Header(default=""),
    ):
        verify_auth(authorization)
        return await service.patch_index_status(file_id, body)

    return router
