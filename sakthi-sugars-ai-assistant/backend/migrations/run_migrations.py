"""
PostgreSQL Migration Runner for Sakthi Sugars AI Assistant Semantic Cache.

Usage:
    python migrations/run_migrations.py
    python migrations/run_migrations.py --schema ssl_ai2
"""

import argparse
import logging
import os
import sys
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Engine

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import create_postgres_engine

logger = logging.getLogger("sakthi_ai.migrations")
MIGRATIONS_DIR = Path(__file__).resolve().parent


def resolve_writable_cache_schema(engine: Engine, preferred_schema: str | None = None) -> str:
    """
    Determine which PostgreSQL schema should host `semantic_cache`:
    1. If `preferred_schema` (or SEMANTIC_CACHE_SCHEMA) already contains `semantic_cache`, use it.
    2. If `current_user` has CREATE privilege on `preferred_schema`, use it.
    3. Otherwise, inspect fallback schemas (`ssl_ai`, `public`) where `semantic_cache` exists
       or `current_user` has CREATE privilege.
    """
    env_cache_schema = (os.getenv("SEMANTIC_CACHE_SCHEMA") or "").strip()
    pg_schema = (os.getenv("POSTGRES_SCHEMA") or "ssl_ai2").strip()
    candidates: list[str] = []
    for s in [preferred_schema, env_cache_schema, pg_schema, "ssl_ai", "public"]:
        if s and s not in candidates:
            candidates.append(s)

    with engine.connect() as conn:
        # First pass: check if semantic_cache already exists and is accessible
        for schema in candidates:
            exists = conn.execute(
                text(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM information_schema.tables
                        WHERE table_schema = :s AND table_name = 'semantic_cache'
                    )
                    """
                ),
                {"s": schema},
            ).scalar()
            if exists:
                return schema

        # Second pass: find first candidate schema where current_user has CREATE privilege
        for schema in candidates:
            can_create = conn.execute(
                text(
                    """
                    SELECT EXISTS (
                        SELECT 1 FROM pg_namespace WHERE nspname = :s
                    ) AND has_schema_privilege(current_user, :s, 'CREATE')
                    """
                ),
                {"s": schema},
            ).scalar()
            if can_create:
                return schema

    # Default back to preferred/configured schema (will surface permission error clearly if needed)
    return preferred_schema or env_cache_schema or pg_schema


def run_chat_history_migration(
    engine: Engine | None = None,
    schema: str | None = None,
) -> dict:
    """
    Execute 000_create_chat_history_tables.sql idempotently against PostgreSQL.
    Creates schema, users, conversations, messages, and query_audit tables and indexes.
    """
    eng = engine or create_postgres_engine()
    target_schema = (schema or os.getenv("POSTGRES_SCHEMA") or "ssl_ai2").strip()
    with eng.connect() as conn:
        existing = [
            row[0]
            for row in conn.execute(
                text(
                    """
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema = :s AND table_name IN ('users', 'conversations', 'messages', 'query_audit')
                    """
                ),
                {"s": target_schema},
            ).fetchall()
        ]

    # If all 4 tables already exist, we don't need to re-run DDL
    if len(existing) >= 4:
        logger.info("All chat history tables already exist in schema '%s': %s", target_schema, existing)
        return {
            "success": True,
            "schema": target_schema,
            "status": "already_initialized",
            "tables_verified": existing,
        }

    sql_file = MIGRATIONS_DIR / "000_create_chat_history_tables.sql"
    if sql_file.exists():
        raw_sql = sql_file.read_text(encoding="utf-8")
        if target_schema != "ssl_ai2":
            raw_sql = raw_sql.replace("ssl_ai2", target_schema)
        try:
            with eng.begin() as conn:
                conn.execute(text(raw_sql))
        except Exception as ddl_err:
            logger.warning(f"Direct SQL migration failed ({ddl_err}); attempting fallback table creation...")
            from history.chat_history import Base
            Base.metadata.create_all(bind=eng)
    else:
        from history.chat_history import Base
        Base.metadata.create_all(bind=eng)

    with eng.connect() as conn:
        tables = [
            row[0]
            for row in conn.execute(
                text(
                    """
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema = :s
                    ORDER BY table_name
                    """
                ),
                {"s": target_schema},
            ).fetchall()
        ]

    result = {
        "success": True,
        "schema": target_schema,
        "tables_verified": tables,
    }
    logger.info("Chat history migration verified: schema=%s, tables=%s", target_schema, tables)
    return result


def run_semantic_cache_migration(
    engine: Engine | None = None,
    schema: str | None = None,
) -> dict:
    """
    Execute 001_create_semantic_cache.sql idempotently against PostgreSQL.
    Returns metadata including resolved schema and pgvector availability.
    """
    eng = engine or create_postgres_engine()
    target_schema = resolve_writable_cache_schema(eng, preferred_schema=schema)
    sql_file = MIGRATIONS_DIR / "001_create_semantic_cache.sql"
    migration_sql = sql_file.read_text(encoding="utf-8")

    with eng.begin() as conn:
        conn.execute(
            text("SELECT set_config('sakthi.cache_schema', :schema_name, true)"),
            {"schema_name": target_schema},
        )
        conn.execute(text(migration_sql))

        # Inspect resulting table column type & indexes
        col_info = conn.execute(
            text(
                """
                SELECT data_type, udt_name
                FROM information_schema.columns
                WHERE table_schema = :s
                  AND table_name = 'semantic_cache'
                  AND column_name = 'question_embedding'
                """
            ),
            {"s": target_schema},
        ).fetchone()

        indexes = [
            row[0]
            for row in conn.execute(
                text(
                    """
                    SELECT indexname
                    FROM pg_indexes
                    WHERE schemaname = :s AND tablename = 'semantic_cache'
                    ORDER BY indexname
                    """
                ),
                {"s": target_schema},
            ).fetchall()
        ]

    uses_pgvector = bool(col_info and col_info[1] == "vector")
    result = {
        "success": True,
        "schema": target_schema,
        "table": f"{target_schema}.semantic_cache",
        "embedding_column_type": col_info[1] if col_info else "unknown",
        "pgvector_enabled": uses_pgvector,
        "indexes": indexes,
    }
    logger.info(
        "Semantic cache migration verified: table=%s, embedding_type=%s, pgvector=%s, indexes=%d",
        result["table"],
        result["embedding_column_type"],
        result["pgvector_enabled"],
        len(indexes),
    )
    return result


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    )
    parser = argparse.ArgumentParser(description="Run PostgreSQL migrations for Sakthi Sugars AI Assistant.")
    parser.add_argument("--schema", default=None, help="Target PostgreSQL schema (default: auto-resolved)")
    args = parser.parse_args()

    print("\n--- Running Chat History & Query Audit Migration (000) ---")
    h_res = run_chat_history_migration(schema=args.schema)
    print("Chat History Migration Result:")
    for k, v in h_res.items():
        print(f"  {k}: {v}")

    print("\n--- Running Semantic Cache Migration (001) ---")
    res = run_semantic_cache_migration(schema=args.schema)
    print("Semantic Cache Migration Result:")
    for k, v in res.items():
        print(f"  {k}: {v}")
