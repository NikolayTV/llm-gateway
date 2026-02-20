import asyncio
from datetime import datetime

from fastapi import APIRouter, Request, Depends
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from app import llm, usage
from app.auth import RequestContext, get_request_context

router = APIRouter(prefix="/v1")


class EmbeddingRequest(BaseModel):
    input: str | list[str]
    model: str | None = None


class ChatCompletionRequest(BaseModel):
    model: str | None = None
    messages: list[dict]
    stream: bool = False
    response_format: dict | None = None
    tools: list[dict] | None = None
    temperature: float | None = None
    max_tokens: int | None = None


@router.post("/chat/completions")
async def chat_completions(
    body: ChatCompletionRequest,
    request: Request,
    ctx: RequestContext = Depends(get_request_context),
):
    llm_router = request.app.state.llm_router
    pool = request.app.state.db_pool
    config = request.app.state.gateway_config

    model = config.resolve_model(task_type=ctx.task_type, model=body.model)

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

    model = config.resolve_model(task_type="embedding", model=body.model)

    try:
        response, metadata = await llm.call_embedding(llm_router, model, body.input)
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


@router.get("/usage")
async def query_usage(
    request: Request,
    ctx: RequestContext = Depends(get_request_context),
    service: str | None = None,
    account_id: str | None = None,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
    limit: int = 100,
):
    pool = request.app.state.db_pool
    conditions = []
    params = []
    idx = 1
    if service:
        conditions.append(f"service = ${idx}")
        params.append(service)
        idx += 1
    if account_id:
        conditions.append(f"account_id = ${idx}")
        params.append(account_id)
        idx += 1
    if from_date:
        conditions.append(f"created_at >= ${idx}")
        params.append(from_date)
        idx += 1
    if to_date:
        conditions.append(f"created_at <= ${idx}")
        params.append(to_date)
        idx += 1
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    params.append(min(limit, 1000))
    query = f"SELECT * FROM usage_events {where} ORDER BY created_at DESC LIMIT ${idx}"
    rows = await pool.fetch(query, *params)
    return {"events": [dict(r) for r in rows]}


async def _stream_response(llm_router, pool, ctx, model, messages, kwargs):
    metadata = None
    async for chunk in llm.stream_completion(llm_router, model, messages, **kwargs):
        if isinstance(chunk, dict) and chunk.get("_is_metadata"):
            metadata = chunk
            continue
        yield {"data": chunk.model_dump_json()}
    if metadata and pool:
        asyncio.create_task(usage.record_usage(pool, ctx, metadata))
