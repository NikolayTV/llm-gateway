import pytest
from unittest.mock import patch
from fastapi import HTTPException
from starlette.testclient import TestClient
from starlette.requests import Request

from app.auth import get_request_context, RequestContext


@pytest.fixture
def mock_settings():
    with patch("app.auth.settings") as s:
        s.api_token = "test-token-abc"
        yield s


@pytest.mark.asyncio
async def test_valid_token(mock_settings):
    scope = {
        "type": "http",
        "headers": [
            (b"authorization", b"Bearer test-token-abc"),
            (b"x-service", b"ai_assistant"),
            (b"x-account-id", b"acc_1"),
        ],
    }
    request = Request(scope)
    ctx = await get_request_context(request)
    assert ctx.service == "ai_assistant"
    assert ctx.account_id == "acc_1"
    assert ctx.user_id is None


@pytest.mark.asyncio
async def test_missing_auth_header(mock_settings):
    scope = {"type": "http", "headers": []}
    request = Request(scope)
    with pytest.raises(HTTPException) as exc_info:
        await get_request_context(request)
    assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_invalid_token(mock_settings):
    scope = {
        "type": "http",
        "headers": [(b"authorization", b"Bearer wrong-token")],
    }
    request = Request(scope)
    with pytest.raises(HTTPException) as exc_info:
        await get_request_context(request)
    assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_dev_mode_no_token_configured():
    with patch("app.auth.settings") as s:
        s.api_token = ""
        scope = {
            "type": "http",
            "headers": [(b"x-service", b"dev")],
        }
        request = Request(scope)
        ctx = await get_request_context(request)
        assert ctx.service == "dev"
