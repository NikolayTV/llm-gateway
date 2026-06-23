import asyncio
import base64

import fastapi
from fastapi import APIRouter, Request, Depends
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from app import llm, minimax, stt, usage
from app.auth import RequestContext, get_request_context

router = APIRouter(prefix="/v1")


class EmbeddingRequest(BaseModel):
    input: str | list[str]
    model: str | None = None
    dimensions: int = 1536


class ChatCompletionRequest(BaseModel):
    model: str | None = None
    messages: list[dict]
    stream: bool = False
    response_format: dict | None = None
    tools: list[dict] | None = None
    temperature: float | None = None
    max_tokens: int | None = None


class ImageGenerationRequest(BaseModel):
    model: str | None = None
    messages: list[dict] | None = None
    prompt: str | None = None
    aspect_ratio: str = "1:1"
    subject_reference: list[dict] | None = None


class TtsRequest(BaseModel):
    model: str | None = None
    text: str
    voice_id: str = "English_expressive_narrator"
    format: str = "mp3"
    speed: float = 1.0


@router.post("/chat/completions")
async def chat_completions(
    body: ChatCompletionRequest,
    request: Request,
    ctx: RequestContext = Depends(get_request_context),
):
    llm_router = request.app.state.llm_router
    pool = request.app.state.db_pool
    config = request.app.state.gateway_config

    model = config.resolve_model(model=body.model, task_type=ctx.task_type, messages=body.messages)

    kwargs = {}
    if body.response_format:
        kwargs["response_format"] = body.response_format
    if body.tools:
        kwargs["tools"] = body.tools
    if body.temperature is not None:
        kwargs["temperature"] = body.temperature
    if body.max_tokens is not None:
        kwargs["max_tokens"] = body.max_tokens

    if body.stream:
        return EventSourceResponse(
            _stream_response(llm_router, pool, ctx, model, body.messages, kwargs)
        )

    try:
        response, metadata = await llm.call_completion(
            llm_router, model, body.messages, **kwargs
        )
        asyncio.create_task(usage.record_usage(pool, ctx, metadata, response=response))
        return response.model_dump()
    except Exception as e:
        metadata = {
            "requested_model": model,
            "actual_model": model,
            "fallback_used": False,
            "retry_count": 0,
            "latency_ms": 0,
        }
        asyncio.create_task(usage.record_usage(pool, ctx, metadata, error=str(e)))
        raise


@router.post("/embeddings")
async def embeddings(
    body: EmbeddingRequest,
    request: Request,
    ctx: RequestContext = Depends(get_request_context),
):
    llm_router = request.app.state.llm_router
    pool = request.app.state.db_pool
    config = request.app.state.gateway_config

    model = config.resolve_model(model=body.model, task_type=ctx.task_type)

    try:
        response, metadata = await llm.call_embedding(llm_router, model, body.input, dimensions=body.dimensions)
        asyncio.create_task(usage.record_usage(pool, ctx, metadata, response=response))
        return response.model_dump()
    except Exception as e:
        metadata = {
            "requested_model": model,
            "actual_model": model,
            "fallback_used": False,
            "retry_count": 0,
            "latency_ms": 0,
        }
        asyncio.create_task(usage.record_usage(pool, ctx, metadata, error=str(e)))
        raise


@router.post("/images/generations")
async def image_generations(
    body: ImageGenerationRequest,
    request: Request,
    ctx: RequestContext = Depends(get_request_context),
):
    pool = request.app.state.db_pool
    config = request.app.state.gateway_config

    try:
        model = minimax.resolve_image_model(config, body.model)
        if body.prompt:
            prompt = body.prompt
        elif body.messages:
            prompt = minimax.extract_prompt(body.messages)
        else:
            raise fastapi.HTTPException(400, "Provide prompt or messages")

        response, metadata = await minimax.generate_image(
            config,
            prompt,
            model,
            aspect_ratio=body.aspect_ratio,
            subject_reference=body.subject_reference,
        )
        asyncio.create_task(usage.record_usage(pool, ctx, metadata))
        return response.model_dump()
    except fastapi.HTTPException:
        raise
    except Exception as e:
        metadata = {
            "requested_model": body.model or config.tasks.get("image_generation", "unknown"),
            "actual_model": body.model or config.tasks.get("image_generation", "unknown"),
            "fallback_used": False,
            "retry_count": 0,
            "latency_ms": 0,
        }
        asyncio.create_task(usage.record_usage(pool, ctx, metadata, error=str(e)))
        raise


@router.post("/tts")
async def text_to_speech(
    body: TtsRequest,
    request: Request,
    ctx: RequestContext = Depends(get_request_context),
):
    pool = request.app.state.db_pool
    config = request.app.state.gateway_config

    try:
        model = minimax.resolve_tts_model(config, body.model)
        response, metadata = await minimax.synthesize_speech(
            config,
            body.text,
            model,
            voice_id=body.voice_id,
            audio_format=body.format,
            speed=body.speed,
        )
        asyncio.create_task(usage.record_usage(pool, ctx, metadata, cost_usd=metadata.pop("cost_usd", None)))
        return response.model_dump()
    except Exception as e:
        metadata = {
            "requested_model": body.model or config.tasks.get("tts", "unknown"),
            "actual_model": body.model or config.tasks.get("tts", "unknown"),
            "fallback_used": False,
            "retry_count": 0,
            "latency_ms": 0,
        }
        asyncio.create_task(usage.record_usage(pool, ctx, metadata, error=str(e)))
        raise


@router.post("/stt")
async def transcribe_audio(
    request: Request,
    file: fastapi.UploadFile | None = fastapi.File(None),
    url: str | None = fastapi.Form(None),
    base64_data: str | None = fastapi.Form(None),
    filename: str = fastapi.Form("audio.mp3"),
    mode: stt.Mode = fastapi.Form(stt.Mode.fast),
    ctx: RequestContext = Depends(get_request_context),
):
    pool = request.app.state.db_pool

    if file:
        audio_data = await file.read()
        filename = file.filename or filename
    elif url:
        audio_data = await stt.fetch_audio(url)
    elif base64_data:
        audio_data = base64.b64decode(base64_data)
    else:
        raise fastapi.HTTPException(400, "Provide file, url, or base64_data")

    try:
        response, metadata = await stt.transcribe(audio_data, filename, mode)
        asyncio.create_task(usage.record_usage(pool, ctx, metadata, cost_usd=metadata.pop("cost_usd", None)))
        return response.model_dump()
    except Exception as e:
        metadata = {
            "requested_model": f"whisper-{mode.value}",
            "actual_model": f"whisper-{mode.value}",
            "fallback_used": False,
            "retry_count": 0,
            "latency_ms": 0,
        }
        asyncio.create_task(usage.record_usage(pool, ctx, metadata, error=str(e)))
        raise


async def _stream_response(llm_router, pool, ctx, model, messages, kwargs):
    metadata = None
    async for chunk in llm.stream_completion(llm_router, model, messages, **kwargs):
        if isinstance(chunk, dict) and chunk.get("_is_metadata"):
            metadata = chunk
            continue
        yield {"data": chunk.model_dump_json()}
    if metadata and pool:
        asyncio.create_task(usage.record_usage(pool, ctx, metadata))
