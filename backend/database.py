"""
Database Connection and Engine Management for Sakthi Sugars AI Assistant.
Provides engine creators and health verification for Microsoft SQL Server and PostgreSQL.
"""

import os
import urllib.parse
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

# Load environment configuration
_env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
if os.path.exists(_env_path):
    load_dotenv(_env_path, override=True)
else:
    load_dotenv(override=True)

# SQL Server Configuration
DB_SERVER = os.getenv("DB_SERVER", "172.16.10.30")
DB_PORT = os.getenv("DB_PORT", "1435")
DB_DATABASE = os.getenv("DB_DATABASE", "MIS_AI")
DB_DRIVER = os.getenv("DB_DRIVER", "ODBC Driver 17 for SQL Server")
DB_TRUSTED_CONNECTION = os.getenv("DB_TRUSTED_CONNECTION", "no")
DB_USER = os.getenv("DB_USER", "suguna")
DB_PASSWORD = os.getenv("DB_PASSWORD", ";/wgQ4gr<6ND(\\6Q").strip('"').strip("'")

# PostgreSQL Configuration
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "106.51.152.194")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "8012")
POSTGRES_DB = os.getenv("POSTGRES_DB", "ssl_mis_ai")
POSTGRES_USER = os.getenv("POSTGRES_USER", "ssl_app")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "SSL_ask@2026").strip('"').strip("'")
POSTGRES_SCHEMA = os.getenv("POSTGRES_SCHEMA", "ssl_ai2")


def create_db_engine():
    """Create and return a SQLAlchemy engine for Microsoft SQL Server via pyodbc."""
    # Escape any closing curly braces in password if needed, and wrap in braces for ODBC semicolon handling
    escaped_pwd = DB_PASSWORD.replace("}", "}}")
    conn_str = (
        f"DRIVER={{{DB_DRIVER}}};"
        f"SERVER={DB_SERVER},{DB_PORT};"
        f"DATABASE={DB_DATABASE};"
        f"UID={DB_USER};"
        f"PWD={{{escaped_pwd}}};"
        "TrustServerCertificate=yes;"
    )
    params = urllib.parse.quote_plus(conn_str)
    return create_engine(
        f"mssql+pyodbc:///?odbc_connect={params}",
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
    )


def create_postgres_engine():
    """Create and return a SQLAlchemy engine for PostgreSQL."""
    pg_url = f"postgresql://{POSTGRES_USER}:{urllib.parse.quote_plus(POSTGRES_PASSWORD)}@{POSTGRES_HOST}:{POSTGRES_PORT}/{POSTGRES_DB}"
    return create_engine(
        pg_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
    )


def test_database_connection() -> bool:
    """Verify connectivity to Microsoft SQL Server."""
    try:
        engine = create_db_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def test_postgres_connection() -> bool:
    """Verify connectivity to PostgreSQL."""
    try:
        engine = create_postgres_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def validate_database_config() -> bool:
    """Verify that essential SQL Server configuration keys are present."""
    return bool(DB_SERVER and DB_DATABASE and DB_USER and DB_PASSWORD)


__all__ = [
    "create_db_engine",
    "create_postgres_engine",
    "test_database_connection",
    "test_postgres_connection",
    "validate_database_config",
    "DB_SERVER",
    "DB_PORT",
    "DB_DATABASE",
    "DB_DRIVER",
    "DB_TRUSTED_CONNECTION",
    "DB_USER",
    "DB_PASSWORD",
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
]

if __name__ == "__main__":
    sql_ok = test_database_connection()
    pg_ok = test_postgres_connection()
    print(f"SQL Server Status: {'OK' if sql_ok else 'FAILED'}")
    print(f"PostgreSQL Status: {'OK' if pg_ok else 'FAILED'}")
