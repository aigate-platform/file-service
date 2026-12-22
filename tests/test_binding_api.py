import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from file_service.binding_api import (
    create_binding_router,
)
from file_service.backend import (
    AccessDenied,
    BackendUnavailable,
)


class FakeService:
    def __init__(self, mode):
        self.mode = mode
        self.calls = 0

    async def bind(self, payload, trace_id):
        self.calls += 1

        if self.mode == "deny":
            raise AccessDenied()

        if self.mode == "unavailable":
            raise BackendUnavailable()

        return {
            "request_id": payload.request_id,
            "file_ids": payload.file_ids,
        }


@pytest.mark.parametrize(
    "mode,token,trace,status,calls",
    [
        ("allow", "test-token", "trace-1", 200, 1),
        ("deny", "test-token", "trace-1", 403, 1),
        ("unavailable", "test-token", "trace-1", 503, 1),
        ("allow", "wrong", "trace-1", 401, 0),
        ("allow", "test-token", "", 400, 0),
    ],
)
def test_binding_api(
    mode, token, trace, status, calls
):
    service = FakeService(mode)

    app = FastAPI()
    app.include_router(
        create_binding_router(
            service, "test-token"
        )
    )

    with TestClient(app) as client:
        response = client.post(
            "/internal/v1/files/bind",
            headers={
                "Authorization": f"Bearer {token}",
                "X-Trace-Id": trace,
            },
            json={
                "actor_id": "user-1",
                "request_id": "request-1",
                "scope": {"type": "personal"},
                "file_ids": ["file-1"],
            },
        )

    assert response.status_code == status
    assert service.calls == calls

    if status == 200:
        assert response.json()["file_ids"] == [
            "file-1"
        ]
