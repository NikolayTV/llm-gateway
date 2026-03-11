import hmac
from dataclasses import dataclass

import structlog
from fastapi import HTTPException, Request

from app.config import settings

logger = structlog.get_logger()


@dataclass
class RequestContext:
    service: str | None = None
    account_id: str | None = None
    user_id: str | None = None
    task_type: str | None = None


async def get_request_context(request: Request) -> RequestContext:
    expected = settings.api_token

    # if not expected:
    #     logger.warning("auth skipped: API_TOKEN is not configured (dev mode)")
    # else:
    #     auth = request.headers.get("Authorization")
    #     if not auth or not auth.startswith("Bearer "):
    #         raise HTTPException(status_code=401, detail="Missing Authorization header")

    #     token = auth.removeprefix("Bearer ").strip()
    #     if not hmac.compare_digest(token, expected):
    #         raise HTTPException(status_code=401, detail="Invalid token")

    return RequestContext(
        service=request.headers.get("X-Service"),
        account_id=request.headers.get("X-Account-Id"),
        user_id=request.headers.get("X-User-Id"),
        task_type=request.headers.get("X-Task-Type"),
    )
