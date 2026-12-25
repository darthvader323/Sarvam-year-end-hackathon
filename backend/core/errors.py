from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from core.logging import get_logger, request_id_ctx

logger = get_logger(__name__)


class AppError(Exception):
    """Base application exception mapped to the standard error envelope."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


class BadRequestError(AppError):
    def __init__(self, code: str, message: str, details: Any = None) -> None:
        super().__init__(code=code, message=message, status_code=400, details=details)


class UnauthorizedError(AppError):
    def __init__(self, message: str = "Authentication required.", code: str = "UNAUTHORIZED") -> None:
        super().__init__(code=code, message=message, status_code=401)


class ForbiddenError(AppError):
    def __init__(
        self,
        message: str = "You do not have permission to perform this action.",
        code: str = "FORBIDDEN",
        details: Any = None,
    ) -> None:
        super().__init__(code=code, message=message, status_code=403, details=details)


class NotFoundError(AppError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(code=code, message=message, status_code=404)


class ConflictError(AppError):
    def __init__(self, code: str, message: str, details: Any = None) -> None:
        super().__init__(code=code, message=message, status_code=409, details=details)


class PayloadTooLargeError(AppError):
    def __init__(self, message: str = "Uploaded file exceeds maximum allowed size.") -> None:
        super().__init__(code="PAYLOAD_TOO_LARGE", message=message, status_code=413)


class UnsupportedMediaTypeError(AppError):
    def __init__(self, message: str = "Unsupported audio media type.") -> None:
        super().__init__(code="UNSUPPORTED_MEDIA_TYPE", message=message, status_code=415)


class RateLimitError(AppError):
    def __init__(self, message: str = "Rate limit exceeded. Please try again shortly.") -> None:
        super().__init__(code="RATE_LIMIT_EXCEEDED", message=message, status_code=429)


class UpstreamProviderError(AppError):
    def __init__(
        self,
        code: str = "UPSTREAM_PROVIDER_ERROR",
        message: str = "The AI service failed to process the request.",
        details: Any = None,
    ) -> None:
        super().__init__(code=code, message=message, status_code=502, details=details)


class ServiceUnavailableError(AppError):
    def __init__(
        self,
        code: str = "SERVICE_UNAVAILABLE",
        message: str = "Service is temporarily unavailable.",
        details: Any = None,
    ) -> None:
        super().__init__(code=code, message=message, status_code=503, details=details)


def error_response(
    *,
    code: str,
    message: str,
    status_code: int,
    details: Any = None,
    request_id: str | None = None,
) -> JSONResponse:
    rid = request_id or request_id_ctx.get()
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details,
                "request_id": rid,
            }
        },
        headers={"X-Request-ID": rid} if rid and rid != "-" else None,
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
        return error_response(
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
            details=exc.details,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        sanitized_errors = [
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "msg": err.get("msg", "Invalid value"),
                "type": err.get("type", "validation_error"),
            }
            for err in exc.errors()
        ]
        return error_response(
            code="VALIDATION_ERROR",
            message="Request validation failed.",
            status_code=422,
            details=sanitized_errors,
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
        code_map = {
            400: "BAD_REQUEST",
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            409: "CONFLICT",
            413: "PAYLOAD_TOO_LARGE",
            415: "UNSUPPORTED_MEDIA_TYPE",
            429: "RATE_LIMIT_EXCEEDED",
        }
        return error_response(
            code=code_map.get(exc.status_code, "HTTP_ERROR"),
            message=str(exc.detail) if exc.detail else "Request failed.",
            status_code=exc.status_code,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "Unhandled server error",
            extra={"structured": {"exception_type": type(exc).__name__}},
        )
        return error_response(
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal error occurred.",
            status_code=500,
        )
