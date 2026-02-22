# Production Deployment Guide

This guide covers deploying LLM Gateway to production. For local development, see the [README](README.md).

---

## Table of Contents

- [Architecture Overview](#architecture-overview)
- [Prerequisites](#prerequisites)
- [Docker Compose](#docker-compose)
- [Kubernetes](#kubernetes)
- [Database Setup](#database-setup)
- [Security Checklist](#security-checklist)
- [Service Registration](#service-registration)
- [Health Checks & Monitoring](#health-checks--monitoring)
- [Scaling](#scaling)
- [Troubleshooting](#troubleshooting)

---

## Architecture Overview

```
                    ┌─────────────────────────────────────────────┐
                    │              Production Setup                │
                    │                                             │
  Clients ────────▶│  Load Balancer / Reverse Proxy (:443)       │
                    │         │                                   │
                    │         ▼                                   │
                    │  ┌─────────────┐  ┌─────────────┐          │
                    │  │  Gateway 1  │  │  Gateway 2  │  ...     │
                    │  │    :8090    │  │    :8090    │          │
                    │  └──────┬──────┘  └──────┬──────┘          │
                    │         │                │                  │
                    │         ▼                ▼                  │
                    │  ┌──────────────────────────┐              │
                    │  │  PostgreSQL (managed)     │              │
                    │  └──────────────────────────┘              │
                    └─────────────────────────────────────────────┘
```

The gateway is stateless — scale horizontally by adding instances. All state lives in PostgreSQL.

---

## Prerequisites

| Requirement | Minimum | Recommended |
|---|---|---|
| Docker | 24+ | Latest |
| PostgreSQL | 14 | 16 |
| RAM | 256 MB | 512 MB |
| CPU | 1 vCPU | 2 vCPU |
| [dbmate](https://github.com/amacneil/dbmate) | Latest | Bundled in Docker image |

---

## Docker Compose

### 1. Configure environment

```bash
cp .env.dist .env
```

```bash
# .env — production values
DATABASE_URL=postgresql://llmgw:$(openssl rand -hex 16)@llm-gateway-db:5432/llmgw
JWT_SECRET=$(openssl rand -hex 32)
ADMIN_SECRET=$(openssl rand -hex 32)

# Provider keys
DEEPSEEK_API_KEY=sk-...
OPENROUTER_API_KEY=sk-or-...
```

### 2. Deploy

```bash
docker compose up --build -d
```

This will:
1. Start PostgreSQL 16 on port 5434 (host-mapped)
2. Wait for DB health check
3. Run dbmate migrations automatically
4. Start the gateway on port 8090

### 3. Verify

```bash
curl http://localhost:8090/health
# {"status":"ok"}
```

### Compose in an existing stack

Add the gateway to your root `docker-compose.yml`:

```yaml
services:
  llm-gateway:
    build: ./llm-gateway
    ports:
      - "8090:8090"
    env_file: ./llm-gateway/.env
    restart: unless-stopped
    stop_grace_period: 70s
    depends_on:
      your-postgres:
        condition: service_healthy
```

Set `DATABASE_URL` to point at your existing Postgres instance. Migrations run on container start.

---

## Kubernetes

### Deployment

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: llm-gateway
spec:
  replicas: 2
  selector:
    matchLabels:
      app: llm-gateway
  template:
    metadata:
      labels:
        app: llm-gateway
    spec:
      containers:
        - name: llm-gateway
          image: your-registry/llm-gateway:latest
          ports:
            - containerPort: 8090
          envFrom:
            - secretRef:
                name: llm-gateway-secrets
          readinessProbe:
            httpGet:
              path: /health
              port: 8090
            initialDelaySeconds: 5
            periodSeconds: 10
          livenessProbe:
            httpGet:
              path: /health
              port: 8090
            initialDelaySeconds: 10
            periodSeconds: 30
          resources:
            requests:
              memory: "256Mi"
              cpu: "250m"
            limits:
              memory: "512Mi"
              cpu: "1000m"
```

### Service

```yaml
apiVersion: v1
kind: Service
metadata:
  name: llm-gateway
spec:
  selector:
    app: llm-gateway
  ports:
    - port: 8090
      targetPort: 8090
```

### Secrets

```bash
kubectl create secret generic llm-gateway-secrets \
  --from-literal=DATABASE_URL='postgresql://...' \
  --from-literal=JWT_SECRET='...' \
  --from-literal=ADMIN_SECRET='...' \
  --from-literal=DEEPSEEK_API_KEY='sk-...' \
  --from-literal=OPENROUTER_API_KEY='sk-or-...'
```

### Migrations

Run as an init container or a Job before deployment:

```yaml
initContainers:
  - name: migrate
    image: your-registry/llm-gateway:latest
    command: ["dbmate", "-d", "db/migrations", "-u", "$(DATABASE_URL)", "up"]
    envFrom:
      - secretRef:
          name: llm-gateway-secrets
```

---

## Database Setup

### Managed Postgres (recommended for production)

Use AWS RDS, GCP Cloud SQL, or any managed PostgreSQL 14+. Create a database and user:

```sql
CREATE USER llmgw WITH PASSWORD 'strong-password-here';
CREATE DATABASE llmgw OWNER llmgw;
```

### Run migrations

```bash
DATABASE_URL="postgresql://llmgw:pass@your-db-host:5432/llmgw?sslmode=require" \
  dbmate -d db/migrations up
```

### Backup

Usage events are append-only. Standard `pg_dump` works:

```bash
pg_dump -h your-db-host -U llmgw -d llmgw -t usage_events --data-only > usage_backup.sql
```

---

## Security Checklist

- [ ] **JWT_SECRET** — use `openssl rand -hex 32`, never use the default
- [ ] **ADMIN_SECRET** — set a strong value or leave unset to disable admin API entirely
- [ ] **DATABASE_URL** — use strong credentials, enable SSL (`?sslmode=require`)
- [ ] **API keys** — store in secrets manager, not in version control
- [ ] **Network** — gateway should not be publicly accessible; place behind a reverse proxy or VPN
- [ ] **TLS** — terminate TLS at the load balancer / reverse proxy
- [ ] **`.env` file** — listed in `.gitignore`, never commit

---

## Service Registration

### Via CLI (simple)

```bash
# Inside the container
docker compose exec llm-gateway python -m app.cli create-token --service my-app

# Locally (same JWT_SECRET)
JWT_SECRET=your-secret python -m app.cli create-token --service my-app
JWT_SECRET=your-secret python -m app.cli create-token --service my-app --account-id acc_123
```

### Via Admin API (programmatic)

```bash
curl -X POST http://localhost:8090/admin/services \
  -H "Authorization: Bearer $ADMIN_SECRET" \
  -H "Content-Type: application/json" \
  -d '{"name": "my-app"}'
# Returns: {"service": "my-app", "token": "eyJ..."}
```

### List registered services

```bash
curl http://localhost:8090/admin/services \
  -H "Authorization: Bearer $ADMIN_SECRET"
```

---

## Health Checks & Monitoring

### Health endpoint

```bash
curl http://localhost:8090/health
# {"status":"ok"}
```

### Usage queries

```sql
-- Requests per hour (last 24h)
SELECT date_trunc('hour', created_at) AS hour, count(*), sum(cost_usd)
FROM usage_events
WHERE created_at > now() - interval '24 hours'
GROUP BY hour ORDER BY hour DESC;

-- Error rate by model
SELECT actual_model, status, count(*)
FROM usage_events
WHERE created_at > now() - interval '1 hour'
GROUP BY actual_model, status;

-- Cost by service (this month)
SELECT service, sum(cost_usd) AS total_cost, count(*) AS requests
FROM usage_events
WHERE created_at > date_trunc('month', now())
GROUP BY service ORDER BY total_cost DESC;

-- Fallback usage
SELECT requested_model, actual_model, count(*)
FROM usage_events
WHERE fallback_used = true AND created_at > now() - interval '24 hours'
GROUP BY requested_model, actual_model;
```

### Docker logs

```bash
docker compose logs -f llm-gateway
```

---

## Scaling

### Horizontal scaling

The gateway is stateless. Scale by adding replicas:

```bash
# Docker Compose
docker compose up --scale llm-gateway=3 -d
```

```yaml
# Kubernetes
spec:
  replicas: 5
```

### Connection pooling

The gateway uses asyncpg with a connection pool (default: 2–10 connections). For high throughput, tune via code or use PgBouncer in front of Postgres.

### Rate limiting

Not built-in. Add at the reverse proxy layer (nginx, Envoy, cloud LB).

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `401 Unauthorized` | Invalid or missing JWT | Regenerate token with correct `JWT_SECRET` |
| `403 Admin API disabled` | `ADMIN_SECRET` not set | Set `ADMIN_SECRET` env var |
| Connection refused on `:8090` | Gateway not running | Check `docker compose logs llm-gateway` |
| `relation "usage_events" does not exist` | Migrations not run | Run `dbmate -d db/migrations up` |
| Provider timeout | Upstream LLM slow/down | Fallbacks should kick in; check `models.yaml` |
| High latency | Cold start or provider issue | Check `latency_ms` in usage_events |

### Reset everything

```bash
docker compose down -v   # removes volumes (DB data)
docker compose up --build -d
```

---

## Hot-Reload Config

Update `models.yaml` and reload without restarting:

```bash
curl -X POST http://localhost:8090/admin/reload \
  -H "Authorization: Bearer $ADMIN_SECRET"
# {"fallbacks": ["deepseek/deepseek-chat", ...]}
```
