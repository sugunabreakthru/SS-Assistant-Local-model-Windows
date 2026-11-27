from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError


class SQLExecutor:
    """
    Executes SQL queries that have already passed validation.

    This class does not generate or validate SQL.
    """

    def __init__(self, engine: Engine | None = None):
        self.engine = engine

    def execute(self, sql: str) -> dict[str, Any]:
        """
        Execute a validated read-only SQL query.

        The actual SQL Server connection will be supplied
        later when database credentials are available.
        """

        if not sql or not sql.strip():
            return {
                "success": False,
                "message": "SQL query is empty.",
                "columns": [],
                "rows": [],
                "row_count": 0,
            }

        if self.engine is None:
            return {
                "success": False,
                "message": "SQL Server connection is not configured yet.",
                "columns": [],
                "rows": [],
                "row_count": 0,
            }

        import time
        max_retries = 2
        for attempt in range(max_retries):
            try:
                with self.engine.connect() as connection:
                    result = connection.execute(text(sql))

                    columns = list(result.keys())

                    rows = [
                        dict(row._mapping)
                        for row in result.fetchall()
                    ]

                    return {
                        "success": True,
                        "message": "SQL query executed successfully.",
                        "columns": columns,
                        "rows": rows,
                        "row_count": len(rows),
                    }

            except SQLAlchemyError as exc:
                if attempt < max_retries - 1 and ("08001" in str(exc) or "timeout" in str(exc).lower() or "communication link" in str(exc).lower()):
                    time.sleep(1.0)
                    continue
                return {
                    "success": False,
                    "message": f"SQL execution failed: {exc}",
                    "columns": [],
                    "rows": [],
                    "row_count": 0,
                }