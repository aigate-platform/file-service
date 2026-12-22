import os

import httpx
from pydantic import BaseModel, ConfigDict, Field


class AccessDenied(Exception):
    pass


class BackendUnavailable(Exception):
    pass


class FileLimits(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    max_attachments: int = Field(ge=0)
    max_file_bytes: int = Field(ge=0)
    max_user_bytes: int = Field(ge=0)


class BackendClient:
    def __init__(
        self, base_url, token, transport=None
    ):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.transport = transport

    @classmethod
    def from_env(cls):
        return cls(
            os.environ["BACKEND_URL"],
            os.environ["BACKEND_TOKEN"],
        )

    async def request(
        self, method, path, trace_id, payload=None
    ):
        if not self.token or not trace_id:
            raise BackendUnavailable()

        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                timeout=10,
                follow_redirects=False,
                transport=self.transport,
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "X-Trace-Id": trace_id,
                },
            ) as client:
                response = await client.request(
                    method, path, json=payload
                )

            if response.status_code in (403, 404):
                raise AccessDenied()

            if response.status_code != 200:
                raise BackendUnavailable()

            result = response.json()

            if not isinstance(result, dict):
                raise BackendUnavailable()

            return result

        except AccessDenied:
            raise
        except Exception:
            raise BackendUnavailable() from None

    async def check_access(
        self, actor_id, scope, action,
        trace_id, sources=None, **context
    ):
        sources = sources or []

        payload = {
            "scope": scope,
            "action": action,
            "sources": sources,
        }

        if actor_id is not None:
            payload["actor_id"] = actor_id
        elif not (
            context.get("request_id")
            and context.get("execution_id")
        ):
            raise AccessDenied()

        for key in (
            "request_id", "execution_id",
            "incident_id", "owner_id", "include_deleted"
        ):
            if key in context:
                payload[key] = context[key]

        result = await self.request(
            "POST",
            "/internal/v1/access/check",
            trace_id,
            payload,
        )

        if result.get("allowed") is not True:
            raise AccessDenied()

        confirmed = result.get("sources")

        if not isinstance(confirmed, list):
            raise BackendUnavailable()

        for source in sources:
            matches = [
                item for item in confirmed
                if isinstance(item, dict)
                and item.get("source") == source
            ]

            if len(matches) != 1:
                raise AccessDenied()

            if matches[0].get("allowed") is not True:
                raise AccessDenied()

        return result

    async def get_settings(self, trace_id):
        result = await self.request(
            "GET",
            "/internal/v1/settings",
            trace_id,
        )

        try:
            return FileLimits.model_validate(
                result["file_limits"]
            )
        except Exception:
            raise BackendUnavailable() from None
