<p align="center">
  <h1 align="center">LLM Gateway</h1>
  <p align="center">
    A lightweight, self-hosted proxy for LLM APIs with automatic fallbacks, retries, and usage tracking.
  </p>
  <p align="center">
    <a href="#quickstart">Quickstart</a> ·
    <a href="#features">Features</a> ·
    <a href="#api-reference">API Reference</a> ·
    <a href="#configuration">Configuration</a> ·
    <a href="#deployment">Deployment</a>
  </p>
</p>

---

LLM Gateway sits between your application and LLM providers (DeepSeek, OpenRouter, OpenAI, Anthropic, etc.). It provides a single OpenAI-compatible endpoint with built-in resilience, cost tracking, and multi-tenant auth — so your services never talk to providers directly.

```
┌──────────────┐     ┌──────────────┐     ┌──────────────────┐
│  Service A   │────▶│              │────▶│  DeepSeek API    │
├──────────────┤     │  LLM Gateway │     ├──────────────────┤
│  Service B   │────▶│              │────▶│  OpenRouter API  │
├──────────────┤     │   :8090      │     ├──────────────────┤
│  Service C   │────▶│              │────▶│  OpenAI API      │
└──────────────┘     └──────┬───────┘     └──────────────────┘
                            │
                     ┌──────▼───────┐
                     │  PostgreSQL  │
                     │  (usage log) │
                     └──────────────┘
```

## Features

- **OpenAI-compatible API** — drop-in replacement for `/v1/chat/completions`, `/v1/embeddings`, and `/v1/images/generations`
- **Automatic fallbacks** — if DeepSeek is down, seamlessly retry on OpenRouter (or any chain you configure)
- **Retries with backoff** — configurable retry count and delay per model
- **Streaming support** — full SSE streaming pass-through
- **Usage tracking** — every request logged to PostgreSQL with tokens, cost, latency, and status
- **Multi-tenant auth** — JWT-based service tokens with optional account/user scoping
- **Admin API** — register services, list them, hot-reload config without restart
- **100+ LLM providers** — powered by [LiteLLM](https://github.com/BerriAI/litellm), supports any provider it supports
- **Tiny footprint** — single Python process, ~200 lines of core logic

## Quickstart

### Prerequisites

- Docker & Docker Compose
- At least one LLM API key (DeepSeek, OpenRouter, OpenAI, etc.)

### 1. Clone and configure

```bash
git clone https://github.com/your-org/llm-gateway.git
cd llm-gateway
cp .env.dist .env
```

Edit `.env`:

```bash
DATABASE_URL=postgresql://llmgw:llmgw@llm-gateway-db:5432/llmgw
JWT_SECRET=<generate-a-strong-secret>       # openssl rand -hex 32
DEEPSEEK_API_KEY=sk-...
OPENROUTER_API_KEY=sk-or-...
```

### 2. Start

```bash
docker compose up --build -d
```

This starts Postgres, runs migrations, and launches the gateway on port **8090**.

### 3. Verify

```bash
curl http://localhost:8090/health
# {"status":"ok"}
```

### 4. Create a service token

```bash
docker compose exec llm-gateway python -m app.cli create-token --service my-app
```

### 5. Make your first request

```bash
curl -X POST http://localhost:8090/v1/chat/completions \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"messages": [{"role": "user", "content": "Hello!"}]}'
```

That's it. Your app now talks to LLMs through the gateway.

---

## API Reference

All endpoints are OpenAI-compatible. Point any OpenAI SDK at `http://your-gateway:8090/v1` and it works.

### Authentication

Every request requires a JWT bearer token:

```
Authorization: Bearer <service-token>
```

Optional context headers (tracked in usage logs):

| Header | Description |
|---|---|
| `X-Account-Id` | Tenant/account identifier |
| `X-User-Id` | End-user identifier |
| `X-Task-Type` | Task category (e.g. `chat`, `code`, `multimodal`) |

### POST `/v1/chat/completions`

Standard chat completions. Supports all common parameters:

```json
{
  "model": "deepseek/deepseek-chat",
  "messages": [{"role": "user", "content": "Hello"}],
  "stream": false,
  "temperature": 0.7,
  "max_tokens": 4096,
  "response_format": {"type": "json_object"},
  "tools": [...]
}
```

- `model` — optional, defaults to `default_model` from `models.yaml`
- `stream` — set `true` for SSE streaming

### POST `/v1/embeddings`

```json
{
  "input": "text to embed",
  "model": "openai/text-embedding-3-small",
  "dimensions": 1536
}
```

`input` accepts a string or array of strings.

### POST `/v1/images/generations`

```json
{
  "model": "openai/gpt-image-1",
  "messages": [{"role": "user", "content": "A cat in space"}]
}
```

Returns `{"b64_image": "..."}` with the base64-encoded image.

### GET `/health`

Returns `{"status": "ok"}`. No auth required.

### Admin Endpoints

Require `ADMIN_SECRET` env var and `Authorization: Bearer <admin-secret>` header.

| Method | Endpoint | Description |
|---|---|---|
| POST | `/admin/services` | Register a new service, returns JWT |
| GET | `/admin/services` | List all registered services |
| POST | `/admin/reload` | Hot-reload `models.yaml` without restart |

---

## Configuration

### `models.yaml`

The gateway's brain. Controls model routing, fallbacks, and retries:

```yaml
default_model: deepseek/deepseek-chat

fallbacks:
  deepseek/deepseek-chat:
    - openrouter/deepseek/deepseek-chat
  deepseek/deepseek-reasoner:
    - deepseek/deepseek-chat

retry:
  max_retries: 3
  retry_after: 1
```

**How fallbacks work:** When `deepseek/deepseek-chat` fails all retries, the gateway automatically tries `openrouter/deepseek/deepseek-chat` before returning an error.

**Model names** follow LiteLLM's `provider/model` convention. See [LiteLLM docs](https://docs.litellm.ai/docs/providers) for the full list.

### Environment Variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `DATABASE_URL` | Yes | — | PostgreSQL connection string |
| `JWT_SECRET` | Yes | — | Secret for signing/verifying service JWTs |
| `ADMIN_SECRET` | No | — | Secret for admin API access (disabled if unset) |
| `HOST` | No | `0.0.0.0` | Bind address |
| `PORT` | No | `8099` | Bind port |
| `<PROVIDER>_API_KEY` | Yes* | — | API key per provider (e.g. `DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_API_KEY`) |

*At least one provider API key is required.

### Adding a New Provider

1. Set the API key: `NEWPROVIDER_API_KEY=sk-...` in `.env`
2. Reference it in `models.yaml`:

```yaml
fallbacks:
  deepseek/deepseek-chat:
    - newprovider/some-model
```

3. Reload: `curl -X POST http://localhost:8090/admin/reload -H "Authorization: Bearer <admin-secret>"`

No restart needed.

---

## Deployment

### Docker Compose (recommended)

```bash
docker compose up --build -d
```

The included `docker-compose.yml` handles everything: Postgres, migrations, and the gateway.

For production, add to your existing compose stack:

```yaml
services:
  llm-gateway:
    build: ./llm-gateway
    ports:
      - "8090:8090"
    env_file: ./llm-gateway/.env
    restart: unless-stopped
    stop_grace_period: 70s
```

### Bare Metal

```bash
pip install -r requirements.txt

# Start Postgres
docker run -d --name llmgw-db -p 5434:5432 \
  -e POSTGRES_USER=llmgw -e POSTGRES_PASSWORD=llmgw -e POSTGRES_DB=llmgw \
  postgres:16-alpine

# Run migrations
DATABASE_URL="postgresql://llmgw:llmgw@localhost:5434/llmgw?sslmode=disable" dbmate -d db/migrations up

# Start the gateway
cp .env.dist .env  # edit with your keys
uvicorn app.main:app --port 8090 --reload
```

### Database Migrations

Migrations are managed by [dbmate](https://github.com/amacneil/dbmate) and live in `db/migrations/`. They run automatically on container start.

To run manually:

```bash
DATABASE_URL="..." dbmate -d db/migrations up
```

---

## CLI

### Create a service token

```bash
python -m app.cli create-token --service my-app
python -m app.cli create-token --service my-app --account-id acc_123
```

Set `JWT_SECRET` env var to match your gateway's secret.

---

## Client Integration

Replace direct LLM calls with a single HTTP call to the gateway:

### Python (httpx)

```python
import httpx

GATEWAY = "http://llm-gateway:8090"
TOKEN = os.environ["LLM_GATEWAY_TOKEN"]

async def chat(messages, model=None, stream=False):
    headers = {"Authorization": f"Bearer {TOKEN}"}
    body = {"messages": messages, "stream": stream}
    if model:
        body["model"] = model
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{GATEWAY}/v1/chat/completions", json=body, headers=headers, timeout=120)
        resp.raise_for_status()
        return resp.json()
```

### Python (OpenAI SDK)

```python
from openai import OpenAI

client = OpenAI(base_url="http://llm-gateway:8090/v1", api_key=TOKEN)
response = client.chat.completions.create(
    model="deepseek/deepseek-chat",
    messages=[{"role": "user", "content": "Hello"}],
)
```

### cURL

```bash
curl -X POST http://localhost:8090/v1/chat/completions \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "X-Account-Id: acc_123" \
  -H "X-Task-Type: chat" \
  -d '{"messages": [{"role": "user", "content": "Hello"}], "stream": true}'
```

---

## Monitoring

### Via SQL

```sql
SELECT service, actual_model, count(*), sum(cost_usd)
FROM usage_events
GROUP BY service, actual_model;
```

### Via Docker

```bash
docker compose exec llm-gateway-db psql -U llmgw -c \
  "SELECT date_trunc('hour', created_at) AS hour, count(*), sum(cost_usd)
   FROM usage_events GROUP BY hour ORDER BY hour DESC LIMIT 24;"
```

---

## Project Structure

```
llm-gateway/
├── app/
│   ├── main.py          # FastAPI app, lifespan, health check
│   ├── routes.py         # /v1 API endpoints
│   ├── llm.py            # LiteLLM calls with fallback + retry logic
│   ├── usage.py          # Async usage event writer
│   ├── auth.py           # JWT validation + request context
│   ├── admin.py          # Admin endpoints (services, reload)
│   ├── config.py         # Settings + models.yaml loader
│   └── cli.py            # Token generation CLI
├── db/migrations/        # dbmate SQL migrations
├── tests/                # pytest test suite
├── models.yaml           # Model routing config
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── .env.dist             # Environment template
```

## Testing

```bash
pip install pytest
pytest
```

---

## License

MIT
