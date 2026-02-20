# LLM Gateway -- Design Document

Standalone FastAPI microservice that centralizes LLM inference and usage tracking for all buddy services.

## Problem

`ai-assistant` and `aiapi` both duplicate LiteLLM router setup, model configs, and the LLM call pattern. Usage tracking exists only in `ai-assistant` (via RabbitMQ). No unified view of LLM spend across services.

## Decisions

- **Architecture:** Thin proxy -- FastAPI in front of LiteLLM router
- **Storage:** PostgreSQL (usage data), dbmate for migrations
- **Auth:** JWT (service-to-service, stateless, no expiry by default)
- **Config:** YAML file defining models, deployments, tasks, fallbacks
- **Usage writes:** Async in-process (`asyncio.create_task`), zero added latency
- **Error handling:** Pass-through (LiteLLM errors forwarded to caller)
- **V1 scope:** Chat completions + embeddings + SSE streaming + usage query

## API Surface

### POST /v1/chat/completions

OpenAI-compatible format. Accepts `messages`, `model` (logical name from YAML), `response_format`, `tools`, `stream` (boolean for SSE). Returns OpenAI-compatible response.

### POST /v1/embeddings

Accepts `input` (string or list of strings), `model`. Returns embedding vectors.

### GET /v1/usage

Query usage records. Filter by `service_name`, `account_id`, `date_range`. Returns raw usage data.

All endpoints require `Authorization: Bearer <jwt>`.

## Auth

JWT payload carries `service`, `account_id`, optional `exp`. Per-request overrides via headers: `X-Account-Id`, `X-User-Id`, `X-Task-Type`.

Token generation via CLI: `python -m llm_gateway.cli create-token --service ai_assistant`.

No expiry by default for internal service tokens. Rotated manually.

## Resilience

Three layers via LiteLLM router:

1. **Retries** -- same deployment, configurable count + backoff
2. **Multiple deployments** -- same logical model on different providers/API keys, auto-failover
3. **Fallback chain** -- all deployments of model A fail, fall to model B

Usage records capture `retry_count` and `fallback_used` for observability.

## Model Config (models.yaml)

```yaml
default_model: "deepseek-chat"

models:
  - name: "deepseek-chat"
    deployments:
      - provider: deepseek
        model: deepseek/deepseek-chat
        api_key_env: DEEPSEEK_API_KEY
      - provider: openrouter
        model: openrouter/deepseek/deepseek-chat
        api_key_env: OPENROUTER_API_KEY

  - name: "deepseek-reasoner"
    deployments:
      - provider: deepseek
        model: deepseek/deepseek-reasoner
        api_key_env: DEEPSEEK_API_KEY

  - name: "gemini-flash"
    deployments:
      - provider: openrouter
        model: openrouter/google/gemini-3-flash-preview
        api_key_env: OPENROUTER_API_KEY

  - name: "gemini-pro"
    deployments:
      - provider: openrouter
        model: openrouter/google/gemini-3-pro-preview
        api_key_env: OPENROUTER_API_KEY

  - name: "embedding"
    deployments:
      - provider: openrouter
        model: openrouter/qwen/qwen3-embedding-4b
        api_key_env: OPENROUTER_API_KEY

tasks:
  multimodal: "gemini-flash"
  reasoning: "deepseek-reasoner"
  embedding: "embedding"

fallbacks:
  deepseek-chat: ["gemini-flash"]
  deepseek-reasoner: ["deepseek-chat"]

retry:
  max_retries: 3
  retry_after: 1
```

Resolution: task_type header -> task mapping -> model. Explicit `model` param bypasses task routing. No task_type -> default_model.

## Usage Storage

PostgreSQL with dbmate migrations. `dbmate up` runs on service startup.

### ENUMs

```sql
CREATE TYPE request_status AS ENUM ('success', 'error');
CREATE TYPE service_type AS ENUM ('ai_assistant', 'aiapi');
CREATE TYPE model_type AS ENUM (
    'deepseek-chat', 'deepseek-reasoner',
    'gemini-flash', 'gemini-pro', 'embedding'
);
```

### usage_events table

| Column | Type |
|---|---|
| id | UUID PK, default gen_random_uuid() |
| service | ENUM service_type |
| account_id | VARCHAR, nullable |
| user_id | VARCHAR, nullable |
| task_type | VARCHAR, nullable (freeform) |
| requested_model | ENUM model_type |
| actual_model | ENUM model_type |
| fallback_used | BOOLEAN, default false |
| retry_count | SMALLINT, default 0 |
| status | ENUM request_status |
| prompt_tokens | INT |
| completion_tokens | INT |
| total_tokens | INT |
| cost_usd | NUMERIC(10,6) |
| latency_ms | INT |
| error_message | TEXT, nullable |
| created_at | TIMESTAMPTZ, default now() |

Indexes: `(service, created_at)`, `(account_id, created_at)`.

Write path: `asyncio.create_task` with raw `asyncpg` INSERT. DB write failure logs a warning, never affects the caller.

## Data Flow

```
Caller (ai-assistant, aiapi, etc.)
  |
  |  HTTP + JWT
  v
+-----------------------------+
|  llm-gateway (FastAPI)      |
|                             |
|  auth.py   - validate JWT   |
|  routes.py - /v1/* endpoints|
|  llm.py    - LiteLLM router |
|  usage.py  - async DB write |
|  config.py - YAML loader    |
|  db.py     - asyncpg pool   |
+------+-------------+-------+
       |             |
       v             v (asyncio.create_task)
   LLM Provider   PostgreSQL
   (DeepSeek,     (usage_events table)
    OpenRouter)
```

1. Request arrives, `auth.py` validates JWT, extracts service/account/metadata
2. `routes.py` maps request to LiteLLM router call
3. `llm.py` resolves logical model via YAML config, calls LiteLLM with retries/fallbacks
4. Response goes back to caller immediately
5. `asyncio.create_task` writes usage record to Postgres (zero added latency)
6. Streaming: SSE chunks flow through as they arrive, usage captured from final chunk

On failure: LiteLLM errors pass through to caller. Usage record written with `status=error`.

## Project Structure

```
llm-gateway/
├── app/
│   ├── main.py              # FastAPI app, lifespan (db pool, router init)
│   ├── auth.py              # JWT validation, header extraction
│   ├── routes.py            # /v1/chat/completions, /v1/embeddings, /v1/usage
│   ├── llm.py               # LiteLLM router setup, call + stream wrappers
│   ├── usage.py             # async usage write via asyncpg
│   ├── config.py            # YAML loader + settings
│   ├── db.py                # asyncpg pool management
│   └── cli.py               # token generation command
├── db/
│   └── migrations/          # dbmate SQL migration files
├── models.yaml
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
└── .env.dist
```

## Dependencies

- fastapi + uvicorn
- litellm
- asyncpg
- pyjwt
- pyyaml
- sse-starlette
