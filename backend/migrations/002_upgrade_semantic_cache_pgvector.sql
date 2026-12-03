-- ============================================================================
-- Migration 002 (Optional): Upgrade semantic_cache to pgvector HNSW index
-- Run this as a PostgreSQL superuser / schema owner after installing pgvector.
-- ============================================================================

DO $$
DECLARE
    target_schema TEXT := COALESCE(NULLIF(current_setting('sakthi.cache_schema', true), ''), 'ssl_ai2');
    col_type      TEXT;
BEGIN
    CREATE EXTENSION IF NOT EXISTS vector;

    SELECT data_type
    INTO col_type
    FROM information_schema.columns
    WHERE table_schema = target_schema
      AND table_name = 'semantic_cache'
      AND column_name = 'question_embedding';

    IF col_type = 'ARRAY' THEN
        EXECUTE format(
            'ALTER TABLE %I.semantic_cache ALTER COLUMN question_embedding TYPE vector(1024) USING question_embedding::vector(1024);',
            target_schema
        );
    END IF;

    EXECUTE format(
        'CREATE INDEX IF NOT EXISTS idx_semantic_cache_embedding_hnsw ON %I.semantic_cache USING hnsw (question_embedding vector_cosine_ops);',
        target_schema
    );
END $$;
