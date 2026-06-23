import base64
from unittest.mock import AsyncMock, patch

import pytest

from app.config import Deployment, GatewayConfig, ModelConfig
from app.minimax import extract_prompt, generate_image, resolve_image_model, synthesize_speech


def test_extract_prompt_from_string_message():
    prompt = extract_prompt([{"role": "user", "content": "A red cat on a roof"}])
    assert prompt == "A red cat on a roof"


def test_extract_prompt_from_multimodal_message():
    prompt = extract_prompt([{
        "role": "user",
        "content": [
            {"type": "text", "text": "Generate this scene"},
            {"type": "image_url", "image_url": {"url": "https://example.com/a.jpg"}},
        ],
    }])
    assert prompt == "Generate this scene"


def test_resolve_image_model_uses_task_default():
    config = GatewayConfig(
        default_model="deepseek/deepseek-v4-flash",
        models=[ModelConfig(name="minimax/image-01", deployments=[
            Deployment(provider="minimax", model="image-01", api_key_env="MINMAX_API_KEY")
        ])],
        tasks={"image_generation": "minimax/image-01"},
    )
    assert resolve_image_model(config, None) == "minimax/image-01"


@pytest.mark.asyncio
async def test_generate_image_returns_base64():
    config = GatewayConfig(
        default_model="minimax/image-01",
        models=[ModelConfig(name="minimax/image-01", deployments=[
            Deployment(provider="minimax", model="image-01", api_key_env="MINMAX_API_KEY")
        ])],
    )
    raw = b"fake-image-bytes"
    jpeg_like_b64 = "/9j/" + base64.b64encode(raw).decode()
    payload = {
        "base_resp": {"status_code": 0, "status_msg": "success"},
        "data": {"image_base64": [jpeg_like_b64]},
    }

    mock_resp = AsyncMock()
    mock_resp.raise_for_status = lambda: None
    mock_resp.json = lambda: payload

    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=mock_resp)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    with patch.dict("os.environ", {"MINMAX_API_KEY": "test-key"}):
        with patch("app.minimax.httpx.AsyncClient", return_value=mock_client):
            response, metadata = await generate_image(config, "prompt", "minimax/image-01")

    assert response.b64_image == jpeg_like_b64
    assert len(base64.b64decode(response.b64_image)) > 0
    assert metadata["requested_model"] == "minimax/image-01"


@pytest.mark.asyncio
async def test_synthesize_speech_returns_audio():
    config = GatewayConfig(
        default_model="minimax/speech-2.8-turbo",
        models=[ModelConfig(name="minimax/speech-2.8-turbo", deployments=[
            Deployment(provider="minimax", model="speech-2.8-turbo", api_key_env="MINMAX_API_KEY")
        ])],
    )
    raw = b"audio-bytes"
    payload = {
        "base_resp": {"status_code": 0, "status_msg": "success"},
        "data": {"audio": raw.hex()},
    }

    mock_resp = AsyncMock()
    mock_resp.raise_for_status = lambda: None
    mock_resp.json = lambda: payload

    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=mock_resp)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    with patch.dict("os.environ", {"MINMAX_API_KEY": "test-key"}):
        with patch("app.minimax.httpx.AsyncClient", return_value=mock_client):
            response, metadata = await synthesize_speech(config, "Hello", "minimax/speech-2.8-turbo")

    assert base64.b64decode(response.audio_base64) == raw
    assert response.format == "mp3"
    assert metadata["requested_model"] == "minimax/speech-2.8-turbo"
