-- ============================================================================
-- Migration 001: Create PostgreSQL Semantic Cache Table & Indexes
-- Sakthi Sugars AI Assistant
--
-- Notes:
--   * Does NOT modify, overwrite, or delete any existing chat history tables
--     (users, conversations, messages, query_audit).
--   * Default target schema can be substituted by the migration runner
--     (default: ssl_ai2, or ssl_ai when running with non-owner ssl_app role).
--   * Automatically uses pgvector `vector(1024)` + HNSW cosine index when
--     the `vector` extension is available; otherwise falls back cleanly to
--     native PostgreSQL `DOUBLE PRECISION[]` with B-Tree & JSONB GIN indexes.
-- ============================================================================

DO $$
DECLARE
    target_schema TEXT := COALESCE(NULLIF(current_setting('sakthi.cache_schema', true), ''), 'ssl_ai2');
    has_pgvector  BOOLEAN := FALSE;
    embedding_col TEXT := 'DOUBLE PRECISION[]';
BEGIN
    -- Check whether pgvector is installed or installable
    SELECT EXISTS (
        SELECT 1 FROM pg_extension WHERE extname = 'vector'
    ) INTO has_pgvector;

    IF NOT has_pgvector THEN
        IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'vector') THEN
            BEGIN
                EXECUTE 'CREATE EXTENSION IF NOT EXISTS vector';
                has_pgvector := TRUE;
            EXCEPTION WHEN OTHERS THEN
                has_pgvector := FALSE;
            END;
        END IF;
    END IF;

    IF has_pgvector THEN
        embedding_col := 'vector(1024)';
    END IF;

    -- Create semantic_cache table if it does not already exist
    EXECUTE format($tbl$
        CREATE TABLE IF NOT EXISTS %I.semantic_cache (
            id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            question            TEXT NOT NULL,
            normalized_question TEXT NOT NULL,
            question_embedding  %s,
            embedding_model     VARCHAR(120) NOT NULL DEFAULT 'bge-m3:latest',
            embedding_dim       INTEGER NOT NULL DEFAULT 1024,
            intent              VARCHAR(120) NOT NULL,
            entities            JSONB NOT NULL DEFAULT '{}'::jsonb,
            generated_sql       TEXT,
            query_result        JSONB,
            final_answer        TEXT NOT NULL,
            data_scope          JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            expires_at          TIMESTAMPTZ NOT NULL,
            last_accessed_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            hit_count           INTEGER NOT NULL DEFAULT 0,
            source              VARCHAR(255)
        );
    $tbl$, target_schema, embedding_col);

    -- Standard B-Tree indexes for exact lookup, intent pre-filtering, and TTL expiration
    EXECUTE format(
        'CREATE INDEX IF NOT EXISTS idx_semantic_cache_normalized_question ON %I.semantic_cache (normalized_question);',
        target_schema
    );
    EXECUTE format(
        'CREATE INDEX IF NOT EXISTS idx_semantic_cache_intent_expires ON %I.semantic_cache (intent, expires_at DESC);',
        target_schema
    );
    EXECUTE format(
        'CREATE INDEX IF NOT EXISTS idx_semantic_cache_expires_at ON %I.semantic_cache (expires_at);',
        target_schema
    );
    EXECUTE format(
        'CREATE INDEX IF NOT EXISTS idx_semantic_cache_source ON %I.semantic_cache (source);',
        target_schema
    );

    -- JSONB GIN indexes for fast entity matching and table-based cache invalidation
    EXECUTE format(
        'CREATE INDEX IF NOT EXISTS idx_semantic_cache_entities_gin ON %I.semantic_cache USING GIN (entities jsonb_path_ops);',
        target_schema
    );
    EXECUTE format(
        'CREATE INDEX IF NOT EXISTS idx_semantic_cache_data_scope_gin ON %I.semantic_cache USING GIN (data_scope jsonb_path_ops);',
        target_schema
    );

    -- Vector cosine index when pgvector is available
    IF has_pgvector THEN
        EXECUTE format(
            'CREATE INDEX IF NOT EXISTS idx_semantic_cache_embedding_hnsw ON %I.semantic_cache USING hnsw (question_embedding vector_cosine_ops);',
            target_schema
        );
    END IF;
END $$;
