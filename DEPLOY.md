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
JWT_SECRET=<generate-a-strong-secret>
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

## Generate Service Tokens

Each calling service needs a JWT token. Generate them with the CLI:

```bash
# Inside the container
docker compose exec llm-gateway python -m app.cli create-token --service ai_assistant

# Or locally (same JWT_SECRET)
JWT_SECRET=<your-secret> python -m app.cli create-token --service ai_assistant
JWT_SECRET=<your-secret> python -m app.cli create-token --service aiapi
JWT_SECRET=<your-secret> python -m app.cli create-token --service ai_assistant --account-id acc_123
```

Store the generated tokens in each calling service's `.env`.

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

1. Explicit `model` field in request body (highest priority)
2. `X-Task-Type` header mapped via `tasks:` in YAML
3. `default_model` from YAML (deepseek-chat)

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

Generate a token: `python -m app.cli create-token --service newapp`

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
