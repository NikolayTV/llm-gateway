-- migrate:up
ALTER TABLE usage_events RENAME COLUMN account_id TO agent_id;
ALTER INDEX idx_usage_account_created RENAME TO idx_usage_agent_created;

-- migrate:down
ALTER TABLE usage_events RENAME COLUMN agent_id TO account_id;
ALTER INDEX idx_usage_agent_created RENAME TO idx_usage_account_created;
