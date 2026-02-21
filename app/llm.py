import time
import logging
from collections.abc import AsyncGenerator

import litellm

from app.config import GatewayConfig

logger = logging.getLogger(__name__)

litellm.suppress_debug_info = True
litellm.drop_params = True
logging.getLogger("LiteLLM").setLevel(logging.WARNING)
logging.getLogger("LiteLLM Router").setLevel(logging.WARNING)
logging.getLogger("litellm").setLevel(logging.WARNING)


async def _call_with_fallbacks(config: GatewayConfig, model: str, fn, **kwargs) -> tuple:
    models = config.get_fallbacks(model)
    last_error = None
    for i, m in enumerate(models):
        try:
            start = time.monotonic()
            response = await fn(model=m, api_key=config.get_api_key(m), **kwargs)
            latency_ms = int((time.monotonic() - start) * 1000)
            metadata = {
                "requested_model": model,
                "actual_model": getattr(response, "model", None) or m,
                "retry_count": 0,
                "fallback_used": i > 0,
                "latency_ms": latency_ms,
            }
            return response, metadata
        except Exception as e:
            logger.warning("Model '%s' failed: %s", m, e)
            last_error = e
    raise last_error


async def call_completion(config: GatewayConfig, model: str, messages: list, **kwargs) -> tuple:
    return await _call_with_fallbacks(
        config, model, litellm.acompletion, messages=messages, **kwargs
    )


async def call_embedding(config: GatewayConfig, model: str, input_data, dimensions=None) -> tuple:
    kwargs = {"input": input_data}
    if dimensions:
        kwargs["dimensions"] = dimensions
    return await _call_with_fallbacks(
        config, model, litellm.aembedding, **kwargs
    )


async def call_image_generation(config: GatewayConfig, model: str, messages: list) -> tuple:
    return await _call_with_fallbacks(
        config, model, litellm.acompletion,
        messages=messages, modalities=["image", "text"],
    )


async def stream_completion(config: GatewayConfig, model: str, messages: list, **kwargs) -> AsyncGenerator:
    start = time.monotonic()
    api_key = config.get_api_key(model)
    response = await litellm.acompletion(
        model=model, messages=messages, stream=True, api_key=api_key, **kwargs
    )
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
