# LLM Gateway Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a standalone FastAPI microservice that proxies LLM inference via LiteLLM with resilient multi-provider failover, and tracks usage asynchronously to PostgreSQL.

**Architecture:** Thin proxy -- FastAPI validates JWT, routes to LiteLLM router (configured via YAML), returns response, writes usage async via `asyncio.create_task` + `asyncpg`. dbmate manages schema.

**Tech Stack:** FastAPI, LiteLLM, asyncpg, PyJWT, PyYAML, sse-starlette, dbmate, PostgreSQL

---

### Task 1: Project Scaffolding

**Files:**
- Create: `llm-gateway/requirements.txt`
- Create: `llm-gateway/.env.dist`
- Create: `llm-gateway/.gitignore`
- Create: `llm-gateway/models.yaml`

**Step 1: Create directory structure**

```bash
mkdir -p llm-gateway/app llm-gateway/db/migrations llm-gateway/tests
```

**Step 2: Write requirements.txt**

```
fastapi
uvicorn[standard]
litellm
asyncpg
pyjwt[crypto]
pyyaml
sse-starlette
httpx
pydantic-settings
```

**Step 3: Write .env.dist**

```
DATABASE_URL=postgresql://llmgw:llmgw@localhost:5434/llmgw
JWT_SECRET=change-me
DEEPSEEK_API_KEY=
OPENROUTER_API_KEY=
```

**Step 4: Write .gitignore**

```
__pycache__/
*.pyc
.env
.venv/
```

**Step 5: Write models.yaml**

Full model config as specified in the design doc (default_model, models with deployments, tasks, fallbacks, retry).

**Step 6: Commit**

```bash
git init && git add -A && git commit -m "chore: scaffold llm-gateway project"
```

---

### Task 2: Database Migration

**Files:**
- Create: `llm-gateway/db/migrations/20260220000001_create_usage_events.sql`

**Step 1: Write the migration**

```sql
-- migrate:up
CREATE TYPE request_status AS ENUM ('success', 'error');
CREATE TYPE service_type AS ENUM ('ai_assistant', 'aiapi');
CREATE TYPE model_type AS ENUM (
    'deepseek-chat', 'deepseek-reasoner',
    'gemini-flash', 'gemini-pro', 'embedding'
);

CREATE TABLE usage_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    service service_type NOT NULL,
    account_id VARCHAR,
    user_id VARCHAR,
    task_type VARCHAR,
    requested_model model_type NOT NULL,
    actual_model model_type NOT NULL,
    fallback_used BOOLEAN NOT NULL DEFAULT false,
    retry_count SMALLINT NOT NULL DEFAULT 0,
    status request_status NOT NULL,
    prompt_tokens INT,
    completion_tokens INT,
    total_tokens INT,
    cost_usd NUMERIC(10,6),
    latency_ms INT,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_usage_service_created ON usage_events (service, created_at);
CREATE INDEX idx_usage_account_created ON usage_events (account_id, created_at);

-- migrate:down
DROP TABLE IF EXISTS usage_events;
DROP TYPE IF EXISTS model_type;
DROP TYPE IF EXISTS service_type;
DROP TYPE IF EXISTS request_status;
```

**Step 2: Run migration against local Postgres**

```bash
DATABASE_URL="postgresql://llmgw:llmgw@localhost:5434/llmgw?sslmode=disable" dbmate up
```

Expected: tables and types created.

**Step 3: Commit**

```bash
git add -A && git commit -m "feat: add usage_events migration"
```

---

### Task 3: Config Loader

**Files:**
- Create: `llm-gateway/app/config.py`
- Create: `llm-gateway/tests/test_config.py`

**Step 1: Write failing test**

```python
import yaml
from pathlib import Path

def test_load_config_parses_models(tmp_path):
    cfg_file = tmp_path / "models.yaml"
    cfg_file.write_text(yaml.dump({
        "default_model": "deepseek-chat",
        "models": [{"name": "deepseek-chat", "deployments": [
            {"provider": "deepseek", "model": "deepseek/deepseek-chat", "api_key_env": "DEEPSEEK_API_KEY"}
        ]}],
        "tasks": {},
        "fallbacks": {},
        "retry": {"max_retries": 3, "retry_after": 1},
    }))
    from app.config import load_config
    cfg = load_config(cfg_file)
    assert cfg.default_model == "deepseek-chat"
    assert len(cfg.models) == 1
    assert cfg.retry.max_retries == 3

def test_load_config_resolves_task_to_model(tmp_path):
    cfg_file = tmp_path / "models.yaml"
    cfg_file.write_text(yaml.dump({
        "default_model": "deepseek-chat",
        "models": [
            {"name": "deepseek-chat", "deployments": [
                {"provider": "deepseek", "model": "deepseek/deepseek-chat", "api_key_env": "DEEPSEEK_API_KEY"}
            ]},
            {"name": "gemini-flash", "deployments": [
                {"provider": "openrouter", "model": "openrouter/google/gemini-3-flash-preview", "api_key_env": "OPENROUTER_API_KEY"}
            ]},
        ],
        "tasks": {"multimodal": "gemini-flash"},
        "fallbacks": {},
        "retry": {"max_retries": 2, "retry_after": 1},
    }))
    from app.config import load_config
    cfg = load_config(cfg_file)
    assert cfg.resolve_model(task_type="multimodal") == "gemini-flash"
    assert cfg.resolve_model(task_type=None) == "deepseek-chat"
    assert cfg.resolve_model(task_type="unknown") == "deepseek-chat"
```

**Step 2: Run test to verify it fails**

```bash
cd llm-gateway && pytest tests/test_config.py -v
```

Expected: FAIL -- `app.config` not found.

**Step 3: Implement config.py**

Pydantic models for config structure: `Deployment`, `ModelConfig`, `RetryConfig`, `GatewayConfig`. `load_config(path)` reads YAML, returns `GatewayConfig`. `resolve_model(task_type, model)` method resolves logical model name. Also `Settings` via pydantic-settings for env vars (`DATABASE_URL`, `JWT_SECRET`).

**Step 4: Run test to verify pass**

```bash
pytest tests/test_config.py -v
```

Expected: PASS

**Step 5: Commit**

```bash
git add -A && git commit -m "feat: add YAML config loader"
```

---

### Task 4: Database Pool

**Files:**
- Create: `llm-gateway/app/db.py`

**Step 1: Implement db.py**

Two functions: `init_pool(dsn) -> asyncpg.Pool` and `close_pool(pool)`. Thin wrappers around `asyncpg.create_pool`. Pool size 5-10 connections, configurable.

**Step 2: Commit**

```bash
git add -A && git commit -m "feat: add asyncpg pool management"
```

---

### Task 5: JWT Auth

**Files:**
- Create: `llm-gateway/app/auth.py`
- Create: `llm-gateway/tests/test_auth.py`

**Step 1: Write failing test**

```python
import jwt as pyjwt
import pytest
from fastapi import HTTPException

def test_valid_jwt_extracts_claims():
    secret = "test-secret"
    token = pyjwt.encode({"service": "ai_assistant"}, secret, algorithm="HS256")
    from app.auth import validate_token
    claims = validate_token(token, secret)
    assert claims.service == "ai_assistant"

def test_invalid_jwt_raises():
    from app.auth import validate_token
    with pytest.raises(HTTPException):
        validate_token("garbage", "secret")

def test_header_overrides():
    secret = "test-secret"
    token = pyjwt.encode({"service": "ai_assistant"}, secret, algorithm="HS256")
    from app.auth import validate_token
    claims = validate_token(token, secret, account_id="acc_123", user_id="usr_456", task_type="multimodal")
    assert claims.account_id == "acc_123"
    assert claims.user_id == "usr_456"
    assert claims.task_type == "multimodal"
```

**Step 2: Run test to verify fails**

```bash
pytest tests/test_auth.py -v
```

**Step 3: Implement auth.py**

`RequestContext` dataclass with `service`, `account_id`, `user_id`, `task_type`. `validate_token(token, secret, **header_overrides) -> RequestContext`. Decodes JWT, merges header overrides. FastAPI dependency `get_request_context` that reads `Authorization` header + `X-Account-Id`, `X-User-Id`, `X-Task-Type` headers.

**Step 4: Run test to verify pass**

```bash
pytest tests/test_auth.py -v
```

**Step 5: Commit**

```bash
git add -A && git commit -m "feat: add JWT auth with header overrides"
```

---

### Task 6: LLM Router Setup

**Files:**
- Create: `llm-gateway/app/llm.py`

**Step 1: Implement llm.py**

`init_router(config: GatewayConfig) -> litellm.router.Router` -- reads model config, builds `model_list` and `fallbacks` for LiteLLM router. Resolves `api_key_env` to actual env var values. Sets retry config.

`call_completion(router, model, messages, **kwargs)` -- wraps `router.acompletion`, captures timing, retry count, fallback info. Returns `(response, metadata)` where metadata has `actual_model`, `retry_count`, `fallback_used`, `latency_ms`.

`call_embedding(router, model, input)` -- wraps `router.aembedding`, same metadata capture.

`stream_completion(router, model, messages, **kwargs)` -- async generator wrapping `router.acompletion(stream=True)`, yields chunks, captures usage from final chunk.

**Step 2: Commit**

```bash
git add -A && git commit -m "feat: add LiteLLM router with resilience tracking"
```

---

### Task 7: Async Usage Writer

**Files:**
- Create: `llm-gateway/app/usage.py`
- Create: `llm-gateway/tests/test_usage.py`

**Step 1: Write failing test**

```python
import asyncio
import pytest

@pytest.mark.asyncio
async def test_write_usage_inserts_row(pg_pool):
    from app.usage import write_usage
    await write_usage(pg_pool, dict(
        service="ai_assistant",
        requested_model="deepseek-chat",
        actual_model="deepseek-chat",
        fallback_used=False,
        retry_count=0,
        status="success",
        prompt_tokens=100,
        completion_tokens=50,
        total_tokens=150,
        cost_usd=0.001,
        latency_ms=200,
    ))
    row = await pg_pool.fetchrow("SELECT * FROM usage_events LIMIT 1")
    assert row["service"] == "ai_assistant"
    assert row["prompt_tokens"] == 100
```

**Step 2: Run test to verify fails**

```bash
pytest tests/test_usage.py -v
```

Requires test Postgres. Add a `conftest.py` fixture that creates a test DB and runs dbmate.

**Step 3: Implement usage.py**

`write_usage(pool, data: dict)` -- raw asyncpg INSERT into usage_events. Called via `asyncio.create_task` from routes. Wraps in try/except, logs warning on failure.

`record_usage(pool, context: RequestContext, metadata: dict, response)` -- extracts usage from LiteLLM response (tokens, cost via `litellm.completion_cost`), merges with request context, calls `write_usage`.

**Step 4: Run test to verify pass**

```bash
pytest tests/test_usage.py -v
```

**Step 5: Commit**

```bash
git add -A && git commit -m "feat: add async usage writer"
```

---

### Task 8: Chat Completions Endpoint

**Files:**
- Create: `llm-gateway/app/routes.py`
- Create: `llm-gateway/tests/test_routes.py`

**Step 1: Write failing test**

```python
import pytest
from unittest.mock import AsyncMock, patch
from httpx import AsyncClient, ASGITransport

@pytest.mark.asyncio
async def test_chat_completions_returns_openai_format(app, auth_headers):
    mock_response = AsyncMock()
    mock_response.choices = [AsyncMock(message=AsyncMock(content="Hello!"))]
    mock_response.usage = AsyncMock(prompt_tokens=10, completion_tokens=5, total_tokens=15)

    with patch("app.llm.call_completion", return_value=(mock_response, {"actual_model": "deepseek-chat", "retry_count": 0, "fallback_used": False, "latency_ms": 100})):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/v1/chat/completions", json={
                "model": "deepseek-chat",
                "messages": [{"role": "user", "content": "hi"}],
            }, headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["choices"][0]["message"]["content"] == "Hello!"
```

**Step 2: Run test to verify fails**

```bash
pytest tests/test_routes.py::test_chat_completions_returns_openai_format -v
```

**Step 3: Implement routes.py**

`POST /v1/chat/completions` -- validates request, resolves model (explicit model > task_type > default), calls `llm.call_completion`, fires `asyncio.create_task(usage.record_usage(...))`, returns OpenAI-compatible JSON.

For `stream=True`: returns `EventSourceResponse` from sse-starlette, wraps `llm.stream_completion` generator.

**Step 4: Run test to verify pass**

```bash
pytest tests/test_routes.py -v
```

**Step 5: Commit**

```bash
git add -A && git commit -m "feat: add /v1/chat/completions endpoint"
```

---

### Task 9: Embeddings Endpoint

**Files:**
- Modify: `llm-gateway/app/routes.py`
- Create: `llm-gateway/tests/test_embeddings.py`

**Step 1: Write failing test**

```python
@pytest.mark.asyncio
async def test_embeddings_returns_vectors(app, auth_headers):
    mock_response = AsyncMock()
    mock_response.data = [AsyncMock(embedding=[0.1, 0.2, 0.3])]
    mock_response.usage = AsyncMock(prompt_tokens=5, total_tokens=5)

    with patch("app.llm.call_embedding", return_value=(mock_response, {"actual_model": "embedding", "retry_count": 0, "fallback_used": False, "latency_ms": 50})):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/v1/embeddings", json={
                "input": "hello world",
                "model": "embedding",
            }, headers=auth_headers)
    assert resp.status_code == 200
    assert len(resp.json()["data"][0]["embedding"]) == 3
```

**Step 2: Run test, verify fails**

**Step 3: Implement `POST /v1/embeddings`** in routes.py

**Step 4: Run test, verify pass**

**Step 5: Commit**

```bash
git add -A && git commit -m "feat: add /v1/embeddings endpoint"
```

---

### Task 10: Usage Query Endpoint

**Files:**
- Modify: `llm-gateway/app/routes.py`
- Create: `llm-gateway/tests/test_usage_query.py`

**Step 1: Write failing test**

```python
@pytest.mark.asyncio
async def test_usage_query_filters_by_service(app, auth_headers, pg_pool):
    await pg_pool.execute("""
        INSERT INTO usage_events (service, requested_model, actual_model, status, prompt_tokens, completion_tokens, total_tokens, cost_usd, latency_ms)
        VALUES ('ai_assistant', 'deepseek-chat', 'deepseek-chat', 'success', 100, 50, 150, 0.001, 200)
    """)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/v1/usage", params={"service": "ai_assistant"}, headers=auth_headers)
    assert resp.status_code == 200
    assert len(resp.json()["events"]) == 1
```

**Step 2: Run test, verify fails**

**Step 3: Implement `GET /v1/usage`** -- query params: `service`, `account_id`, `from_date`, `to_date`, `limit` (default 100). Raw asyncpg SELECT with dynamic WHERE clauses.

**Step 4: Run test, verify pass**

**Step 5: Commit**

```bash
git add -A && git commit -m "feat: add /v1/usage query endpoint"
```

---

### Task 11: FastAPI App & Lifespan

**Files:**
- Create: `llm-gateway/app/main.py`

**Step 1: Implement main.py**

FastAPI app with `lifespan` context manager:
- On startup: load YAML config, init asyncpg pool, init LiteLLM router, run dbmate (via subprocess)
- On shutdown: close pool
- Mount routes
- Store pool, router, config in `app.state`

**Step 2: Manual smoke test**

```bash
cd llm-gateway && uvicorn app.main:app --port 8090
curl -H "Authorization: Bearer <token>" http://localhost:8090/v1/chat/completions -d '{"messages":[{"role":"user","content":"ping"}]}'
```

**Step 3: Commit**

```bash
git add -A && git commit -m "feat: add FastAPI app with lifespan"
```

---

### Task 12: CLI Token Generator

**Files:**
- Create: `llm-gateway/app/cli.py`

**Step 1: Implement cli.py**

`python -m app.cli create-token --service ai_assistant --account-id optional` -- encodes JWT with `JWT_SECRET` from env, prints token. Uses argparse.

**Step 2: Test manually**

```bash
JWT_SECRET=test python -m app.cli create-token --service ai_assistant
```

Expected: prints a JWT string.

**Step 3: Commit**

```bash
git add -A && git commit -m "feat: add CLI token generator"
```

---

### Task 13: Docker & Compose

**Files:**
- Create: `llm-gateway/Dockerfile`
- Create: `llm-gateway/docker-compose.yml`

**Step 1: Write Dockerfile**

Python 3.12 slim, install dbmate binary, copy requirements, pip install, copy app. Entrypoint: `dbmate up && uvicorn app.main:app --host 0.0.0.0 --port 8090`.

**Step 2: Write docker-compose.yml**

Two services: `llm-gateway` (the app) and `llm-gateway-db` (postgres:16, port 5434, volume for data). Gateway depends_on db.

**Step 3: Test**

```bash
cd llm-gateway && docker compose up --build
```

Expected: DB starts, migrations run, app serves on :8090.

**Step 4: Commit**

```bash
git add -A && git commit -m "chore: add Dockerfile and docker-compose"
```

---

## Task Order & Dependencies

```
Task 1 (scaffold) -> Task 2 (migration) -> Task 3 (config)
                                              |
                              Task 4 (db pool) + Task 5 (auth)
                                              |
                                       Task 6 (llm router)
                                              |
                                       Task 7 (usage writer)
                                              |
                              Task 8 (completions) + Task 9 (embeddings)
                                              |
                                       Task 10 (usage query)
                                              |
                                       Task 11 (app main)
                                              |
                              Task 12 (CLI) + Task 13 (docker)
```
