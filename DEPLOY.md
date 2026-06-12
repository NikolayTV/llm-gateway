# LLM Gateway Deployment

## Prerequisites

- Docker & Docker Compose
- API keys: DeepSeek and/or OpenRouter

## Quick Start (Docker Compose)

```bash
cd llm-gateway
cp .env.dist .env
```

Edit `.env`:

```
DATABASE_URL=postgresql://llmgw:llmgw@llm-gateway-db:5432/llmgw
API_TOKEN=<generate-a-strong-secret>
DEEPSEEK_API_KEY=sk-...
OPENROUTER_API_KEY=sk-or-...
```

Note: inside Docker Compose, the DB host is `llm-gateway-db` (the service name), port `5432` (internal). From the host machine, the DB is accessible at `localhost:5434`.

```bash
docker compose up --build -d
```

This will:
1. Start Postgres 16 on port 5434 (host)
2. Wait for DB health check
3. Run dbmate migrations (create tables + ENUMs)
4. Start the gateway on port 8090

Verify:

```bash
curl http://localhost:8090/health
# {"status":"ok"}
```

## Service Authentication

All calling services use the same `API_TOKEN` from `.env`. Set it as `LLM_GATEWAY_TOKEN` in each caller's environment.

To generate a random token:

```bash
python -m app.cli generate-token
```

## Calling the Gateway

### Chat Completions

```bash
curl -X POST http://localhost:8090/v1/chat/completions \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "messages": [{"role": "user", "content": "Hello"}]
  }'
```

Optional headers:

```
X-Account-Id: acc_123
X-User-Id: usr_456
X-Task-Type: multimodal
```

Optional body fields: `model`, `stream`, `response_format`, `tools`, `temperature`, `max_tokens`.

### Streaming

```bash
curl -X POST http://localhost:8090/v1/chat/completions \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "messages": [{"role": "user", "content": "Hello"}],
    "stream": true
  }'
```

### Embeddings

```bash
curl -X POST http://localhost:8090/v1/embeddings \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "input": "some text to embed"
  }'
```

### Query Usage

```bash
curl "http://localhost:8090/v1/usage?service=ai_assistant&limit=50" \
  -H "Authorization: Bearer <token>"
```

Filters: `service`, `account_id`, `from_date`, `to_date`, `limit` (max 1000).

## Model Routing

Configured in `models.yaml`. The gateway resolves which model to use in this order:

1. Vision content in `messages` (`image_url` / `image` parts) → `tasks.multimodal` (or `tasks.vision`) — overrides explicit `model` because DeepSeek API models are text-only
2. Explicit `model` field in request body (known logical model name)
3. `X-Task-Type` header mapped via `tasks:` in YAML (e.g. `multimodal_describe`)
4. `default_model` from YAML (`deepseek/deepseek-chat`)

DeepSeek chat models (`deepseek-chat`, `deepseek-v4-*`) are **text-only** on the official API. Image understanding is routed to `openrouter/google/gemini-3-flash-preview` via task/vision routing — not via LiteLLM fallback on DeepSeek errors.

## Adding Models or Services

### New model

1. Add the model to `models.yaml` (name + deployments)
2. Add the ENUM value via a new dbmate migration:

```bash
# Create migration file
cat > db/migrations/20260221000001_add_model_xyz.sql << 'EOF'
-- migrate:up
ALTER TYPE model_type ADD VALUE 'xyz';

-- migrate:down
EOF
```

3. Rebuild and restart: `docker compose up --build -d`

### New service

Same pattern -- add to `service_type` ENUM via migration:

```bash
cat > db/migrations/20260221000002_add_service_newapp.sql << 'EOF'
-- migrate:up
ALTER TYPE service_type ADD VALUE 'newapp';

-- migrate:down
EOF
```

The new service will authenticate using the same `API_TOKEN`.

## Running Locally (without Docker)

```bash
cd llm-gateway
pip install -r requirements.txt

# Start Postgres (e.g. via docker)
docker run -d --name llmgw-db -p 5434:5432 \
  -e POSTGRES_USER=llmgw -e POSTGRES_PASSWORD=llmgw -e POSTGRES_DB=llmgw \
  postgres:16-alpine

# Run migrations
DATABASE_URL="postgresql://llmgw:llmgw@localhost:5434/llmgw?sslmode=disable" dbmate -d db/migrations up

# Start
cp .env.dist .env  # edit with your keys, keep DATABASE_URL as localhost:5434
uvicorn app.main:app --port 8090 --reload
```

## Integration with Existing Services

In `ai-assistant` or `aiapi`, replace direct LiteLLM calls with HTTP calls to the gateway:

```python
import httpx

GATEWAY_URL = "http://llm-gateway:8090"
GATEWAY_TOKEN = os.environ["LLM_GATEWAY_TOKEN"]

async def call_llm(messages, task_type=None, model=None):
    headers = {"Authorization": f"Bearer {GATEWAY_TOKEN}"}
    if task_type:
        headers["X-Task-Type"] = task_type
    body = {"messages": messages}
    if model:
        body["model"] = model
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{GATEWAY_URL}/v1/chat/completions", json=body, headers=headers, timeout=120)
        resp.raise_for_status()
        return resp.json()
```

When running in Docker Compose alongside other services, add `llm-gateway` to the shared network in the root `docker-compose.yml`.

## Monitoring

Check usage via the API:

```bash
curl "http://localhost:8090/v1/usage?service=ai_assistant&from_date=2026-02-20T00:00:00Z" \
  -H "Authorization: Bearer <token>"
```

Or query Postgres directly:

```bash
docker compose exec llm-gateway-db psql -U llmgw -c \
  "SELECT service, actual_model, count(*), sum(cost_usd) FROM usage_events GROUP BY service, actual_model;"
```
