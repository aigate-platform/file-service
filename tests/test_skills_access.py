import asyncio
import json

import httpx
import pytest

from file_service.backend import BackendClient, AccessDenied


@pytest.mark.parametrize("status", [200, 403, 404])
def test_skill_access(status):

    def handler(request):
        assert request.method == "POST"
        assert request.url.path == "/internal/v1/access/check"

        assert request.headers["Authorization"] == "Bearer test-token"
        assert request.headers["X-Trace-Id"] == "trace-1"

        assert json.loads(request.content) == {
            "actor_id": "owner-1",
            "scope": {"kind": "personal"},
            "action": "read",
            "sources": [],
            "request_id": "request-1",
            "execution_id": "execution-1",
        }

        return httpx.Response(
            status,
            json={
                "allowed": status == 200,
                "sources": [],
            },
        )

    backend = BackendClient(
        "http://backend.test",
        "test-token",
        transport=httpx.MockTransport(handler),
    )

    async def check():
        return await backend.check_access(
            actor_id="owner-1",
            scope={"kind": "personal"},
            action="read",
            trace_id="trace-1",
            request_id="request-1",
            execution_id="execution-1",
        )

    if status == 200:
        assert asyncio.run(check())["allowed"] is True
    else:
        with pytest.raises(AccessDenied):
            asyncio.run(check())
