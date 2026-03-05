-- migrate:up
ALTER TABLE usage_events
    ALTER COLUMN requested_model TYPE VARCHAR USING requested_model::text,
    ALTER COLUMN actual_model TYPE VARCHAR USING actual_model::text,
    ALTER COLUMN service TYPE VARCHAR USING service::text,
    ALTER COLUMN status TYPE VARCHAR USING status::text;
DROP TYPE IF EXISTS model_type;
DROP TYPE IF EXISTS service_type;
DROP TYPE IF EXISTS request_status;

-- migrate:down
CREATE TYPE model_type AS ENUM (
    'deepseek-chat', 'deepseek-reasoner',
    'gemini-flash', 'gemini-pro', 'embedding'
);
CREATE TYPE service_type AS ENUM ('ai_assistant', 'aiapi');
CREATE TYPE request_status AS ENUM ('success', 'error');
ALTER TABLE usage_events
    ALTER COLUMN requested_model TYPE model_type USING requested_model::model_type,
    ALTER COLUMN actual_model TYPE model_type USING actual_model::model_type,
    ALTER COLUMN service TYPE service_type USING service::service_type,
    ALTER COLUMN status TYPE request_status USING status::request_status;
