import asyncio

import httpx
import pytest

from file_service.backend import (
    BackendClient,
    AccessDenied,
    BackendUnavailable,
)


def make_client(handler):
    return BackendClient(
        "https://backend.test",
        "test-token",
        httpx.MockTransport(handler),
    )


SOURCE = {"type": "file", "id": "file-1"}


@pytest.mark.parametrize(
    "mode",
    ["allow", "deny", "source-deny",
     "missing-source", "unavailable", "invalid"]
)
def test_access(mode):
    async def scenario():
        def handler(request):
            assert request.headers["X-Trace-Id"] == "trace-1"

            if mode == "unavailable":
                return httpx.Response(503)

            if mode == "invalid":
                return httpx.Response(200, text="invalid")

            result = {
                "allowed": mode != "deny",
                "sources": [
                    {
                        "source": SOURCE,
                        "allowed": mode != "source-deny",
                    }
                ],
            }

            if mode == "missing-source":
                result["sources"] = []

            return httpx.Response(200, json=result)

        client = make_client(handler)

        async def check():
            return await client.check_access(
                actor_id="user-1",
                scope={"type": "personal"},
                action="download",
                trace_id="trace-1",
                sources=[SOURCE],
            )

        if mode == "allow":
            assert (await check())["allowed"] is True

        elif mode in (
            "deny", "source-deny", "missing-source"
        ):
            with pytest.raises(AccessDenied):
                await check()

        else:
            with pytest.raises(BackendUnavailable):
                await check()

    asyncio.run(scenario())


def test_settings():
    async def scenario():
        def handler(request):
            return httpx.Response(
                200,
                json={
                    "file_limits": {
                        "max_attachments": 5,
                        "max_file_bytes": 1000000,
                        "max_user_bytes": 10000000,
                    }
                },
            )

        limits = await make_client(
            handler
        ).get_settings("trace-1")

        assert limits.max_attachments == 5

    asyncio.run(scenario())


@pytest.mark.parametrize("allowed", [True, False])
@pytest.mark.parametrize("include_deleted", [True, False])
def test_service_access(allowed, include_deleted):
    import json

    source = {
        "kind": "file",
        "source_id": "file-1",
        "version": "v1",
    }

    async def scenario():
        def handler(request):
            payload = json.loads(request.content)

            assert payload["actor_id"] == "staff-1"
            assert payload["owner_id"] == "user-1"
            assert payload["incident_id"] == "incident-1"
            assert payload["include_deleted"] is include_deleted
            assert payload["action"] == "read"
            assert payload["scope"] == {"kind": "personal"}
            assert payload["sources"] == [source]

            return httpx.Response(
                200,
                json={
                    "allowed": allowed,
                    "sources": [
                        {
                            "source": source,
                            "allowed": allowed,
                        }
                    ],
                },
            )

        client = make_client(handler)

        async def check():
            return await client.check_access(
                actor_id="staff-1",
                scope={"kind": "personal"},
                action="read",
                trace_id="trace-1",
                sources=[source],
                owner_id="user-1",
                incident_id="incident-1",
                include_deleted=include_deleted,
            )

        if allowed:
            result = await check()
            assert result["allowed"] is True
        else:
            with pytest.raises(AccessDenied):
                await check()

    asyncio.run(scenario())
