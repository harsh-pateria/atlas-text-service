import logging
import time
import uuid
from contextvars import ContextVar

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger(__name__)

# ContextVar makes the request ID accessible anywhere in the async call chain
# without passing it explicitly through every function signature.
request_id_var: ContextVar[str] = ContextVar("request_id", default="")


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Assigns a unique ID to every request.

    - Reads X-Request-ID from incoming headers (useful for tracing across
      upstream proxies).
    - Generates a new UUID4 if the header is absent.
    - Stores the ID in a ContextVar so log records at any layer can include it.
    - Echoes the ID back in the response X-Request-ID header.
    - Logs a structured line at request start and end (method, path, status,
      duration in ms).
    """

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_var.set(req_id)

        start = time.perf_counter()
        logger.info(
            "Request started",
            extra={"request_id": req_id, "method": request.method, "path": request.url.path},
        )

        response = await call_next(request)

        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.info(
            "Request finished",
            extra={
                "request_id": req_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )

        response.headers["X-Request-ID"] = req_id
        request_id_var.reset(token)
        return response
