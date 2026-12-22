from uuid import uuid4

from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


ERROR_CODES = {
    400: "INVALID_REQUEST",
    401: "UNAUTHORIZED",
    403: "ACCESS_DENIED",
    404: "NOT_FOUND",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    500: "INTERNAL_ERROR",
    503: "SERVICE_UNAVAILABLE",
}


def error_response(request, status, message):
    payload = {
        "code": ERROR_CODES.get(status, "REQUEST_FAILED"),
        "message": message,
        "trace_id": (
            request.headers.get("X-Trace-Id", "").strip()
            or str(uuid4())
        ),
    }

    request_id = request.headers.get(
        "X-Request-Id", ""
    ).strip()

    if request_id:
        payload["request_id"] = request_id

    return JSONResponse(
        status_code=status,
        content=payload,
    )


def register_error_handlers(app):

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        return error_response(
            request,
            exc.status_code,
            str(exc.detail),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return error_response(
            request,
            422,
            "Invalid request data",
        )

    @app.exception_handler(Exception)
    async def internal_error(request, exc):
        return error_response(
            request,
            500,
            "Internal server error",
        )
