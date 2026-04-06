import os
import time
from collections.abc import AsyncGenerator

import litellm
import litellm.router
import structlog

from app.config import GatewayConfig

logger = structlog.get_logger()

litellm.suppress_debug_info = True
litellm.modify_params = True


def init_router(config: GatewayConfig) -> litellm.router.Router:
    model_list = []
    for model in config.models:
        for deployment in model.deployments:
            litellm_params = {
                "model": deployment.model,
                "api_key": os.environ.get(deployment.api_key_env, ""),
            }
            if deployment.extra_body:
                litellm_params["extra_body"] = deployment.extra_body
            model_list.append({
                "model_name": model.name,
                "litellm_params": litellm_params,
            })
    fallbacks = [{k: v} for k, v in config.fallbacks.items()]
    return litellm.router.Router(
        model_list=model_list,
        fallbacks=fallbacks,
        num_retries=config.retry.max_retries,
        retry_after=config.retry.retry_after,
    )


async def call_completion(router, model, messages, **kwargs) -> tuple:
    start = time.monotonic()
    response = await router.acompletion(model=model, messages=messages, **kwargs)
    latency_ms = int((time.monotonic() - start) * 1000)
    hidden = getattr(response, "_hidden_params", {}) or {}
    model_group = hidden.get("model_group", model)
    metadata = {
        "requested_model": model,
        "actual_model": model_group,
        "retry_count": 0,
        "fallback_used": model_group != model,
        "latency_ms": latency_ms,
    }
    return response, metadata


async def call_embedding(router, model, input_data, **kwargs) -> tuple:
    start = time.monotonic()
    response = await router.aembedding(model=model, input=input_data, **kwargs)
    latency_ms = int((time.monotonic() - start) * 1000)
    hidden = getattr(response, "_hidden_params", {}) or {}
    model_group = hidden.get("model_group", model)
    metadata = {
        "requested_model": model,
        "actual_model": model_group,
        "retry_count": 0,
        "fallback_used": model_group != model,
        "latency_ms": latency_ms,
    }
    return response, metadata


async def stream_completion(router, model, messages, **kwargs) -> AsyncGenerator:
    start = time.monotonic()
    response = await router.acompletion(model=model, messages=messages, stream=True, **kwargs)
    async for chunk in response:
        yield chunk
    latency_ms = int((time.monotonic() - start) * 1000)
    yield {
        "requested_model": model,
        "actual_model": model,
        "fallback_used": False,
        "retry_count": 0,
        "latency_ms": latency_ms,
        "_is_metadata": True,
    }
