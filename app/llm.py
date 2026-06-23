import copy
import json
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
litellm.drop_params = True


def _litellm_routable(model: str) -> bool:
    try:
        litellm.get_llm_provider(model)
        return True
    except Exception:
        return False


def init_router(config: GatewayConfig) -> litellm.router.Router:
    model_list = []
    for model in config.models:
        for deployment in model.deployments:
            if not _litellm_routable(deployment.model):
                logger.info("skipping non-litellm deployment", model=model.name, deployment=deployment.model)
                continue
            litellm_params = {
                "model": deployment.model,
                "api_key": os.environ.get(deployment.api_key_env, ""),
            }
            if deployment.api_base:
                litellm_params["api_base"] = deployment.api_base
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


def _uses_deepseek_json_object(model: str) -> bool:
    return "deepseek" in model.lower()


def prepare_completion(model: str, messages: list[dict], kwargs: dict) -> tuple[list[dict], dict]:
    response_format = kwargs.get("response_format")
    if not response_format or response_format.get("type") != "json_schema":
        return messages, kwargs
    if not _uses_deepseek_json_object(model):
        return messages, kwargs

    json_schema = response_format.get("json_schema") or {}
    schema = json_schema.get("schema") or json_schema
    adapted = dict(kwargs)
    adapted["response_format"] = {"type": "json_object"}
    return _inject_json_schema_prompt(messages, schema), adapted


def _inject_json_schema_prompt(messages: list[dict], schema: dict) -> list[dict]:
    messages = copy.deepcopy(messages)
    instruction = f"Respond in valid JSON matching this json schema:\n{json.dumps(schema)}"
    if messages and messages[0].get("role") == "system" and isinstance(messages[0].get("content"), str):
        messages[0]["content"] += f"\n{instruction}"
    else:
        messages.insert(0, {"role": "system", "content": instruction})
    return messages


async def call_completion(router, model, messages, **kwargs) -> tuple:
    messages, kwargs = prepare_completion(model, messages, kwargs)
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
    messages, kwargs = prepare_completion(model, messages, kwargs)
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
