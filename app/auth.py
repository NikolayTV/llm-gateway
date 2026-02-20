import jwt as pyjwt
from dataclasses import dataclass
from fastapi import HTTPException, Request

from app.config import settings


@dataclass
class RequestContext:
    service: str
    account_id: str | None = None
    user_id: str | None = None
    task_type: str | None = None


def validate_token(
    token: str,
    secret: str,
    account_id: str | None = None,
    user_id: str | None = None,
    task_type: str | None = None,
) -> RequestContext:
    try:
        payload = pyjwt.decode(token, secret, algorithms=["HS256"])
    except pyjwt.PyJWTError:
        raise HTTPException(status_code=401)
    service = payload.get("service")
    if not service:
        raise HTTPException(status_code=401)
    return RequestContext(
        service=service,
        account_id=account_id if account_id is not None else payload.get("account_id"),
        user_id=user_id if user_id is not None else payload.get("user_id"),
        task_type=task_type if task_type is not None else payload.get("task_type"),
    )


async def get_request_context(request: Request) -> RequestContext:
    auth = request.headers.get("Authorization")
    if not auth or not auth.startswith("Bearer "):
        raise HTTPException(status_code=401)
    token = auth[7:].strip()
    if not token:
        raise HTTPException(status_code=401)
    account_id = request.headers.get("X-Account-Id")
    user_id = request.headers.get("X-User-Id")
    task_type = request.headers.get("X-Task-Type")
    return validate_token(
        token,
        settings.jwt_secret,
        account_id=account_id,
        user_id=user_id,
        task_type=task_type,
    )
