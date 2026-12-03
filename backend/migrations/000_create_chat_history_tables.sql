-- ====================================================================
-- Migration: 000_create_chat_history_tables.sql
-- Description: Idempotent initialization of Sakthi Sugars AI Assistant
--              Chat History and Query Audit tables in PostgreSQL.
-- Default Schema: ssl_ai2 (configurable)
-- ====================================================================

-- 1. Ensure target schema exists
CREATE SCHEMA IF NOT EXISTS ssl_ai2;

-- 2. Users Master Table
CREATE TABLE IF NOT EXISTS ssl_ai2.users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    external_subject_id VARCHAR(255) UNIQUE,
    display_name VARCHAR(255) NOT NULL DEFAULT 'Sakthi Sugars User',
    email VARCHAR(255) UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 3. Conversations Table
CREATE TABLE IF NOT EXISTS ssl_ai2.conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES ssl_ai2.users(id) ON DELETE CASCADE,
    title VARCHAR(500),
    is_pinned BOOLEAN NOT NULL DEFAULT FALSE,
    is_archived BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 4. Messages Table
CREATE TABLE IF NOT EXISTS ssl_ai2.messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES ssl_ai2.conversations(id) ON DELETE CASCADE,
    role VARCHAR(32) NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 5. Query Audit Log Table
CREATE TABLE IF NOT EXISTS ssl_ai2.query_audit (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id UUID REFERENCES ssl_ai2.messages(id) ON DELETE SET NULL,
    generated_sql TEXT,
    execution_time_ms BIGINT,
    row_count BIGINT,
    status VARCHAR(64) NOT NULL DEFAULT 'success',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 6. Indexes for High-Performance Querying & History Sorting
CREATE INDEX IF NOT EXISTS idx_ssl_ai2_conversations_user_id 
    ON ssl_ai2.conversations(user_id);

CREATE INDEX IF NOT EXISTS idx_ssl_ai2_conversations_updated_at 
    ON ssl_ai2.conversations(updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_ssl_ai2_messages_conversation_id 
    ON ssl_ai2.messages(conversation_id);

CREATE INDEX IF NOT EXISTS idx_ssl_ai2_messages_created_at 
    ON ssl_ai2.messages(created_at);

CREATE INDEX IF NOT EXISTS idx_ssl_ai2_query_audit_message_id 
    ON ssl_ai2.query_audit(message_id);

CREATE INDEX IF NOT EXISTS idx_ssl_ai2_query_audit_created_at 
    ON ssl_ai2.query_audit(created_at DESC);
