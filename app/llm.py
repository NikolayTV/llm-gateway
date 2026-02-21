import os
import time
import logging
from collections.abc import AsyncGenerator

import litellm
import litellm.router

from app.config import GatewayConfig

logger = logging.getLogger(__name__)

litellm.suppress_debug_info = True
logging.getLogger("LiteLLM").setLevel(logging.WARNING)
logging.getLogger("LiteLLM Router").setLevel(logging.WARNING)
logging.getLogger("litellm").setLevel(logging.WARNING)


def init_router(config: GatewayConfig) -> litellm.router.Router:
    model_list = []
    for model in config.models:
        for deployment in model.deployments:
            model_list.append({
                "model_name": model.name,
                "litellm_params": {
                    "model": deployment.model,
                    "api_key": os.environ.get(deployment.api_key_env, ""),
                }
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
    metadata = {
        "requested_model": model,
        "actual_model": response.model or model,
        "retry_count": 0,
        "fallback_used": (response.model or model) != model,
        "latency_ms": latency_ms,
    }
    return response, metadata


async def call_embedding(router, model, input_data, dimensions=None) -> tuple:
    start = time.monotonic()
    kwargs = {"model": model, "input": input_data}
    if dimensions:
        kwargs["dimensions"] = dimensions
    response = await router.aembedding(**kwargs)
    latency_ms = int((time.monotonic() - start) * 1000)
    actual = getattr(response, "model", None) or model
    metadata = {
        "requested_model": model,
        "actual_model": actual,
        "retry_count": 0,
        "fallback_used": actual != model,
        "latency_ms": latency_ms,
    }
    return response, metadata


async def call_image_generation(model, messages) -> tuple:
    start = time.monotonic()
    litellm.drop_params = True
    response = await litellm.acompletion(
        model=model,
        messages=messages,
        modalities=["image", "text"],
    )
    latency_ms = int((time.monotonic() - start) * 1000)
    metadata = {
        "requested_model": model,
        "actual_model": getattr(response, "model", None) or model,
        "retry_count": 0,
        "fallback_used": False,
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
