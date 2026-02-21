import asyncio
import base64

from fastapi import APIRouter, Request, Depends
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from app import llm, usage
from app.auth import RequestContext, get_request_context

router = APIRouter(prefix="/v1")


class ChatCompletionRequest(BaseModel):
    model: str | None = None
    messages: list[dict]
    stream: bool = False
    response_format: dict | None = None
    tools: list[dict] | None = None
    temperature: float | None = None
    max_tokens: int | None = None


class EmbeddingRequest(BaseModel):
    input: str | list[str]
    model: str | None = None
    dimensions: int | None = None


class ImageGenerationRequest(BaseModel):
    model: str
    messages: list[dict]


@router.post("/chat/completions")
async def chat_completions(
    body: ChatCompletionRequest,
    request: Request,
    ctx: RequestContext = Depends(get_request_context),
):
    pool = request.app.state.db_pool
    config = request.app.state.gateway_config
    model = body.model or config.default_model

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
            _stream_response(config, pool, ctx, model, body.messages, kwargs)
        )

    try:
        response, metadata = await llm.call_completion(config, model, body.messages, **kwargs)
        asyncio.create_task(usage.record_usage(pool, ctx, metadata, response=response))
        return response.model_dump()
    except Exception as e:
        metadata = {
            "requested_model": model, "actual_model": model,
            "fallback_used": False, "retry_count": 0, "latency_ms": 0,
        }
        asyncio.create_task(usage.record_usage(pool, ctx, metadata, error=str(e)))
        raise


@router.post("/embeddings")
async def embeddings(
    body: EmbeddingRequest,
    request: Request,
    ctx: RequestContext = Depends(get_request_context),
):
    pool = request.app.state.db_pool
    config = request.app.state.gateway_config
    model = body.model or config.default_model

    try:
        response, metadata = await llm.call_embedding(config, model, body.input, dimensions=body.dimensions)
        asyncio.create_task(usage.record_usage(pool, ctx, metadata, response=response))
        return response.model_dump()
    except Exception as e:
        metadata = {
            "requested_model": model, "actual_model": model,
            "fallback_used": False, "retry_count": 0, "latency_ms": 0,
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
        response, metadata = await llm.call_image_generation(config, body.model, body.messages)
        asyncio.create_task(usage.record_usage(pool, ctx, metadata, response=response))

        message = response.choices[0].message
        if hasattr(message, "images") and message.images:
            img_url = message.images[0]["image_url"]["url"]
            if img_url.startswith("data:image/"):
                b64_data = img_url.split(",", 1)[1] if "," in img_url else img_url
                return {"b64_image": b64_data}

        raise ValueError("No image in response")
    except Exception as e:
        metadata = {
            "requested_model": body.model, "actual_model": body.model,
            "fallback_used": False, "retry_count": 0, "latency_ms": 0,
        }
        asyncio.create_task(usage.record_usage(pool, ctx, metadata, error=str(e)))
        raise


async def _stream_response(config, pool, ctx, model, messages, kwargs):
    metadata = None
    async for chunk in llm.stream_completion(config, model, messages, **kwargs):
        if isinstance(chunk, dict) and chunk.get("_is_metadata"):
            metadata = chunk
            continue
        yield {"data": chunk.model_dump_json()}
    if metadata and pool:
        asyncio.create_task(usage.record_usage(pool, ctx, metadata))
