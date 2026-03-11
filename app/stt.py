import asyncio
import enum
import time
import tempfile
import pathlib

import groq
import httpx
import pydantic
import structlog

from app import config

logger = structlog.get_logger()

COST_PER_HOUR = {
    "whisper-large-v3": 0.111,
    "whisper-large-v3-turbo": 0.04,
}

MODELS = {
    "fast": ["whisper-large-v3-turbo", "whisper-large-v3"],
    "normal": ["whisper-large-v3", "whisper-large-v3-turbo"],
}

SUPPORTED_FORMATS = {"flac", "mp3", "mp4", "mpeg", "mpga", "m4a", "ogg", "opus", "wav", "webm"}
RENAME_MAP = {"oga": "ogg"}


class Mode(str, enum.Enum):
    fast = "fast"
    normal = "normal"


class TranscriptionResponse(pydantic.BaseModel):
    text: str
    model_used: str
    duration: float | None = None
    language: str | None = None


def compute_cost(model: str, duration_seconds: float | None) -> float | None:
    if duration_seconds is None or model not in COST_PER_HOUR:
        return None
    return round(COST_PER_HOUR[model] * duration_seconds / 3600, 8)


async def fetch_audio(url: str) -> bytes:
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return resp.content


def get_extension(filename: str) -> str:
    return pathlib.Path(filename).suffix.lower().lstrip(".")


async def convert_to_mp3(audio_data: bytes, source_ext: str) -> tuple[bytes, str]:
    with tempfile.NamedTemporaryFile(suffix=f".{source_ext}", delete=False) as src:
        src.write(audio_data)
        src_path = src.name

    dst_path = src_path.rsplit(".", 1)[0] + ".mp3"

    try:
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-y", "-i", src_path, "-vn", "-acodec", "libmp3lame", "-q:a", "2", dst_path,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()
        assert proc.returncode == 0, f"ffmpeg failed with code {proc.returncode}"
        return pathlib.Path(dst_path).read_bytes(), "audio.mp3"
    finally:
        pathlib.Path(src_path).unlink(missing_ok=True)
        pathlib.Path(dst_path).unlink(missing_ok=True)


async def prepare_audio(audio_data: bytes, filename: str) -> tuple[bytes, str]:
    ext = get_extension(filename)
    if ext in SUPPORTED_FORMATS:
        return audio_data, filename
    if ext in RENAME_MAP:
        new_ext = RENAME_MAP[ext]
        return audio_data, filename.rsplit(".", 1)[0] + f".{new_ext}"
    return await convert_to_mp3(audio_data, ext or "bin")


async def transcribe(audio_data: bytes, filename: str, mode: Mode = Mode.fast) -> tuple[TranscriptionResponse, dict]:
    audio_data, filename = await prepare_audio(audio_data, filename)
    client = groq.AsyncGroq(api_key=config.settings.groq_api_key)
    models = MODELS[mode.value]
    last_error = None
    start = time.monotonic()

    for model in models:
        try:
            transcription = await client.audio.transcriptions.create(
                file=(filename, audio_data),
                model=model,
                temperature=0,
                response_format="verbose_json",
            )
            latency_ms = int((time.monotonic() - start) * 1000)
            duration = getattr(transcription, "duration", None)
            response = TranscriptionResponse(
                text=transcription.text,
                model_used=model,
                duration=duration,
                language=getattr(transcription, "language", None),
            )
            metadata = {
                "requested_model": model,
                "actual_model": model,
                "fallback_used": model != models[0],
                "retry_count": 0,
                "latency_ms": latency_ms,
                "cost_usd": compute_cost(model, duration),
            }
            return response, metadata
        except Exception as e:
            last_error = e
            logger.warning("STT model failed, trying next", model=model, error=str(e))
            continue

    raise last_error or ValueError("All STT models failed")
