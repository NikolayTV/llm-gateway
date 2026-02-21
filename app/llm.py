import asyncio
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
    max_retries = config.retry.max_retries
    retry_after = config.retry.retry_after
    last_error = None
    for i, m in enumerate(models):
        for attempt in range(max_retries):
            try:
                start = time.monotonic()
                response = await fn(model=m, api_key=config.get_api_key(m), **kwargs)
                latency_ms = int((time.monotonic() - start) * 1000)
                metadata = {
                    "requested_model": model,
                    "actual_model": getattr(response, "model", None) or m,
                    "retry_count": attempt,
                    "fallback_used": i > 0,
                    "latency_ms": latency_ms,
                }
                return response, metadata
            except Exception as e:
                last_error = e
                if attempt < max_retries - 1:
                    logger.warning("Model '%s' attempt %d failed: %s, retrying in %ds", m, attempt + 1, e, retry_after)
                    await asyncio.sleep(retry_after)
                else:
                    logger.warning("Model '%s' exhausted %d retries: %s", m, max_retries, e)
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
    models = config.get_fallbacks(model)
    last_error = None
    for i, m in enumerate(models):
        try:
            start = time.monotonic()
            api_key = config.get_api_key(m)
            response = await litellm.acompletion(
                model=m, messages=messages, stream=True, api_key=api_key, **kwargs
            )
            async for chunk in response:
                yield chunk
            latency_ms = int((time.monotonic() - start) * 1000)
            yield {
                "requested_model": model,
                "actual_model": m,
                "fallback_used": i > 0,
                "retry_count": 0,
                "latency_ms": latency_ms,
                "_is_metadata": True,
            }
            return
        except Exception as e:
            logger.warning("Stream model '%s' failed: %s", m, e)
            last_error = e
    raise last_error
