import base64
import os
import time

import httpx
import pydantic
import structlog

from app.config import Deployment, GatewayConfig

logger = structlog.get_logger()

API_BASE = "https://api.minimax.io"
IMAGE_MODEL = "image-01"
TTS_MODELS = {"minimax/speech-2.8-hd": "speech-2.8-hd", "minimax/speech-2.8-turbo": "speech-2.8-turbo"}


class ImageGenerationResponse(pydantic.BaseModel):
    b64_image: str
    model_used: str


class TtsResponse(pydantic.BaseModel):
    audio_base64: str
    model_used: str
    format: str


def _api_key(deployment: Deployment) -> str:
    return os.environ.get(deployment.api_key_env, "")


def _headers(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}


def extract_prompt(messages: list[dict]) -> str:
    for msg in reversed(messages):
        content = msg.get("content")
        if isinstance(content, str) and content.strip():
            return content.strip()
        if isinstance(content, list):
            parts = []
            for part in content:
                if isinstance(part, dict) and part.get("type") == "text":
                    text = part.get("text", "")
                    if text.strip():
                        parts.append(text.strip())
            if parts:
                return "\n".join(parts)
    raise ValueError("No text prompt found in messages")


def resolve_image_model(config: GatewayConfig, model: str | None) -> str:
    if model and model in config.model_names:
        return model
    task_model = config.tasks.get("image_generation")
    if task_model and task_model in config.model_names:
        return task_model
    raise ValueError("No image generation model configured")


def resolve_tts_model(config: GatewayConfig, model: str | None) -> str:
    if model and model in config.model_names:
        return model
    task_model = config.tasks.get("tts")
    if task_model and task_model in config.model_names:
        return task_model
    raise ValueError("No TTS model configured")


def _minimax_model_id(logical_model: str) -> str:
    if logical_model.startswith("minimax/"):
        return logical_model.split("/", 1)[1]
    return logical_model


async def generate_image(
    config: GatewayConfig,
    prompt: str,
    model: str,
    aspect_ratio: str = "1:1",
    subject_reference: list[dict] | None = None,
) -> tuple[ImageGenerationResponse, dict]:
    deployment = config.get_deployment(model)
    assert deployment is not None, f"Unknown image model: {model}"

    body: dict = {
        "model": IMAGE_MODEL,
        "prompt": prompt,
        "aspect_ratio": aspect_ratio,
        "response_format": "base64",
        "n": 1,
    }
    if subject_reference:
        body["subject_reference"] = subject_reference

    start = time.monotonic()
    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(
            f"{API_BASE}/v1/image_generation",
            headers=_headers(_api_key(deployment)),
            json=body,
        )
        resp.raise_for_status()
        data = resp.json()

    base_resp = data.get("base_resp") or {}
    assert base_resp.get("status_code") == 0, base_resp.get("status_msg", "image generation failed")

    payload = data.get("data") or {}
    images = payload.get("image_base64") or payload.get("image_urls") or []
    assert images, "No image returned"

    image_b64 = images[0]
    if image_b64.startswith(("http://", "https://")):
        async with httpx.AsyncClient(timeout=60) as client:
            img_resp = await client.get(image_b64)
            img_resp.raise_for_status()
            raw = img_resp.content
        image_b64 = base64.b64encode(raw).decode()
    else:
        raw = base64.b64decode(image_b64)

    latency_ms = int((time.monotonic() - start) * 1000)
    response = ImageGenerationResponse(b64_image=image_b64, model_used=model)
    metadata = {
        "requested_model": model,
        "actual_model": model,
        "fallback_used": False,
        "retry_count": 0,
        "latency_ms": latency_ms,
    }
    return response, metadata


async def synthesize_speech(
    config: GatewayConfig,
    text: str,
    model: str,
    voice_id: str = "English_expressive_narrator",
    audio_format: str = "mp3",
    speed: float = 1.0,
) -> tuple[TtsResponse, dict]:
    deployment = config.get_deployment(model)
    assert deployment is not None, f"Unknown TTS model: {model}"

    minimax_model = TTS_MODELS.get(model) or _minimax_model_id(model)
    body = {
        "model": minimax_model,
        "text": text,
        "stream": False,
        "language_boost": "auto",
        "output_format": "hex",
        "voice_setting": {
            "voice_id": voice_id,
            "speed": speed,
            "vol": 1,
            "pitch": 0,
        },
        "audio_setting": {
            "sample_rate": 32000,
            "bitrate": 128000,
            "format": audio_format,
            "channel": 1,
        },
    }

    start = time.monotonic()
    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(
            f"{API_BASE}/v1/t2a_v2",
            headers=_headers(_api_key(deployment)),
            json=body,
        )
        resp.raise_for_status()
        data = resp.json()

    base_resp = data.get("base_resp") or {}
    assert base_resp.get("status_code") == 0, base_resp.get("status_msg", "TTS failed")

    audio_hex = (data.get("data") or {}).get("audio", "")
    assert audio_hex, "No audio returned"

    audio_b64 = base64.b64encode(bytes.fromhex(audio_hex)).decode()
    latency_ms = int((time.monotonic() - start) * 1000)
    response = TtsResponse(audio_base64=audio_b64, model_used=model, format=audio_format)
    metadata = {
        "requested_model": model,
        "actual_model": model,
        "fallback_used": False,
        "retry_count": 0,
        "latency_ms": latency_ms,
        "cost_usd": None,
    }
    return response, metadata
