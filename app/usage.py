import structlog
import asyncpg
import litellm

logger = structlog.get_logger()


async def write_usage(pool: asyncpg.Pool, data: dict) -> None:
    try:
        await pool.execute(
            """
            INSERT INTO usage_events (
                service, account_id, user_id, task_type,
                requested_model, actual_model, fallback_used, retry_count,
                status, prompt_tokens, completion_tokens, total_tokens,
                cost_usd, latency_ms, error_message
            ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15)
            """,
            data.get("service"),
            data.get("account_id"),
            data.get("user_id"),
            data.get("task_type"),
            data.get("requested_model"),
            data.get("actual_model"),
            data.get("fallback_used", False),
            data.get("retry_count", 0),
            data.get("status"),
            data.get("prompt_tokens"),
            data.get("completion_tokens"),
            data.get("total_tokens"),
            data.get("cost_usd"),
            data.get("latency_ms"),
            data.get("error_message"),
        )
    except Exception as e:
        logger.warning("Failed to write usage", error=str(e))


async def record_usage(
    pool: asyncpg.Pool,
    context,
    metadata: dict,
    response=None,
    error: str | None = None,
    cost_usd: float | None = None,
) -> None:
    prompt_tokens = None
    completion_tokens = None
    total_tokens = None

    if response and hasattr(response, "usage") and response.usage:
        u = response.usage
        prompt_tokens = getattr(u, "prompt_tokens", None)
        completion_tokens = getattr(u, "completion_tokens", None)
        total_tokens = getattr(u, "total_tokens", None)
        if cost_usd is None:
            try:
                cost_usd = float(litellm.completion_cost(completion_response=response, model=metadata.get("requested_model")))
            except Exception as e:
                logger.debug("Could not compute cost", model=getattr(response, "model", "?"), error=str(e))

    data = {
        "service": context.service or "unspecified",
        "account_id": context.account_id,
        "user_id": context.user_id,
        "task_type": context.task_type,
        "status": "error" if error else "success",
        "error_message": error,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "cost_usd": cost_usd,
        **metadata,
    }
    await write_usage(pool, data)
