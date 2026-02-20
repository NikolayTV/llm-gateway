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
