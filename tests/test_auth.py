import jwt as pyjwt
import pytest
from fastapi import HTTPException

from app.auth import validate_token


def test_valid_jwt_extracts_claims():
    secret = "test-secret"
    token = pyjwt.encode({"service": "ai_assistant"}, secret, algorithm="HS256")
    claims = validate_token(token, secret)
    assert claims.service == "ai_assistant"
    assert claims.account_id is None


def test_invalid_jwt_raises():
    with pytest.raises(HTTPException) as exc_info:
        validate_token("garbage", "secret")
    assert exc_info.value.status_code == 401


def test_header_overrides():
    secret = "test-secret"
    token = pyjwt.encode({"service": "ai_assistant", "account_id": "from_jwt"}, secret, algorithm="HS256")
    claims = validate_token(token, secret, account_id="from_header", user_id="usr_456", task_type="multimodal")
    assert claims.account_id == "from_header"
    assert claims.user_id == "usr_456"
    assert claims.task_type == "multimodal"
