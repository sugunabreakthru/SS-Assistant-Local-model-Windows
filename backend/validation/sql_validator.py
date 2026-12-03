from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError


class SQLValidator:
    """
    Validates LLM-generated SQL before execution.

    This application is READ-ONLY.

    Allowed:
        - SELECT
        - SELECT with JOIN
        - SELECT with WHERE
        - SELECT with GROUP BY
        - SELECT with ORDER BY
        - SELECT with subqueries
        - WITH ... SELECT (CTE)
        - UNION / UNION ALL

    Rejected:
        - Any write operation
        - Any schema-changing operation
        - Multiple SQL statements
        - Unauthorized tables

    This class does not execute SQL.
    """

    def validate(
        self,
        sql: str,
        allowed_tables: set[str] | None = None,
    ) -> dict[str, Any]:
        """
        Validate a SQL query.

        Returns:
            {
                "valid": bool,
                "message": str,
                "sql": str,
                "tables": list[str]
            }
        """

        # --------------------------------------------------
        # 1. Check empty SQL
        # --------------------------------------------------

        if not sql or not sql.strip():
            return self._failure(
                "SQL query is empty.",
                sql,
            )

        # --------------------------------------------------
        # 2. Clean LLM markdown
        # --------------------------------------------------

        sql = self._clean_sql(sql)

        # Strict Keyword Gatekeeper Pre-Check
        import re
        forbidden_kw = [
            "INSERT", "UPDATE", "DELETE", "DROP", "ALTER",
            "TRUNCATE", "EXEC", "EXECUTE", "MERGE", "GRANT",
            "REVOKE", "BACKUP", "RESTORE", "SHUTDOWN"
        ]
        kw_pattern = rf"\b({'|'.join(forbidden_kw)})\b"
        kw_match = re.search(kw_pattern, sql, re.IGNORECASE)
        if kw_match:
            matched_word = kw_match.group(1).upper()
            return self._failure(
                f"Security Policy Violation: Statement contains forbidden DDL/DML keyword '{matched_word}'. Only read-only SELECT operations are permitted.",
                sql,
            )

        # --------------------------------------------------
        # 3. Parse as Microsoft SQL Server / T-SQL
        # --------------------------------------------------

        try:
            statements = sqlglot.parse(
                sql,
                read="tsql",
            )

        except ParseError as exc:
            return self._failure(
                f"Invalid SQL syntax: {exc}",
                sql,
                is_syntax_error=True,
            )

        except Exception as exc:
            return self._failure(
                f"SQL parsing failed: {exc}",
                sql,
                is_syntax_error=True,
            )

        # --------------------------------------------------
        # 4. Only one statement is allowed
        # --------------------------------------------------

        if len(statements) != 1:
            return self._failure(
                "Only one SQL statement is allowed.",
                sql,
            )

        tree = statements[0]

        # --------------------------------------------------
        # 5. Check read-only
        # --------------------------------------------------

        if not self._is_read_only(tree):
            return self._failure(
                "Only read-only SELECT queries are allowed.",
                sql,
            )

        # --------------------------------------------------
        # 6. Extract tables
        # --------------------------------------------------

        used_tables = self._get_used_tables(tree)

        # --------------------------------------------------
        # 7. Check allowed tables
        # --------------------------------------------------

        if allowed_tables is not None:

            allowed_normalized = {
                self._normalize_table_name(table)
                for table in allowed_tables
            }

            unauthorized_tables = {
                table
                for table in used_tables
                if self._normalize_table_name(table)
                not in allowed_normalized
            }

            if unauthorized_tables:
                return self._failure(
                    "Query references unauthorized table(s): "
                    + ", ".join(sorted(unauthorized_tables)),
                    sql,
                    sorted(used_tables),
                )

        # --------------------------------------------------
        # 8. Check for aggregates inside GROUP BY (T-SQL Error 144)
        # --------------------------------------------------

        for group in tree.find_all(exp.Group):
            for expr in group.expressions:
                if expr.find(exp.AggFunc) is not None:
                    return self._failure(
                        "Cannot use an aggregate function (e.g. SUM, AVG) in the GROUP BY clause (SQL Server Error 144). Calculate the value in a CTE first.",
                        sql,
                        sorted(used_tables),
                        is_syntax_error=True,
                    )

        # --------------------------------------------------
        # 9. Check for outer SELECT missing FROM clause (truncated query)
        # --------------------------------------------------

        if isinstance(tree, exp.Select):
            outer_from = tree.args.get("from_")
            if outer_from is None:
                has_col_aliases = any(
                    col.table
                    for expr in tree.expressions
                    for col in (expr.find_all(exp.Column) if not isinstance(expr, exp.Column) else [expr])
                )
                if has_col_aliases or tree.args.get("with_"):
                    return self._failure(
                        "The outer SELECT statement is missing a FROM clause (references table columns or a CTE without selecting FROM a table/CTE). The query appears incomplete or truncated.",
                        sql,
                        sorted(used_tables),
                        is_syntax_error=True,
                    )

        # --------------------------------------------------
        # 10. Validation successful
        # --------------------------------------------------

        return {
            "valid": True,
            "message": "SQL query passed read-only validation.",
            "sql": sql,
            "tables": sorted(used_tables),
        }

    def validate_semantic(
        self,
        sql: str,
        analysis: Any,
    ) -> dict[str, Any]:
        """
        Validates semantic alignment between QuestionAnalysis and generated SQL:
        1. Required GROUP BY: If analysis specifies group_by dimensions (month, date, division, unit),
           verify SQL contains GROUP BY.
        2. Breakdown output: Ensure a query requesting a breakdown does not return an overall total.
        3. Unit filter: If a specific unit is requested, ensure SQL filters by that unit.
        4. Date filter: If a specific calendar date is requested, ensure SQL contains date filtering.
        5. Table match: If expected table is specified, ensure it is referenced.
        """
        if not sql or not analysis:
            return {"valid": True, "message": "No analysis to validate"}

        sql_upper = sql.upper()
        if hasattr(analysis, "group_by"):
            group_by = analysis.group_by
            filters = analysis.filters
            req_out = analysis.requested_output
            table = analysis.table
        elif isinstance(analysis, dict):
            group_by = analysis.get("group_by", [])
            filters = analysis.get("filters", {})
            req_out = analysis.get("requested_output", "")
            table = analysis.get("table", "")
        else:
            return {"valid": True, "message": "Unknown analysis format"}

        # 1. GROUP BY requirement
        if group_by and "GROUP BY" not in sql_upper:
            dim_str = ", ".join(group_by)
            return {
                "valid": False,
                "message": f"Query requires GROUP BY on '{dim_str}' because '{req_out}' breakdown was requested, but GROUP BY is missing.",
            }

        # 2. Total vs breakdown check
        if req_out in ["monthly_breakdown", "daily_breakdown", "division_breakdown", "unit_breakdown"] and "GROUP BY" not in sql_upper:
            return {
                "valid": False,
                "message": f"Query returns an overall total instead of requested {req_out}.",
            }

        # 3. Unit filter verification
        unit = filters.get("unit")
        if unit and unit != "ALL":
            if isinstance(unit, str) and unit in ["SNR", "SGA", "MOD"]:
                if unit not in sql_upper and f"'{unit}'" not in sql_upper:
                    return {
                        "valid": False,
                        "message": f"Requested unit '{unit}' is missing from the query WHERE clause.",
                    }

        # 4. Date filter verification
        target_date = filters.get("date")
        if target_date:
            if target_date not in sql:
                return {
                    "valid": False,
                    "message": f"Requested date '{target_date}' is missing from the query WHERE clause.",
                }

        # 5. Expected table verification
        if table:
            tbl_clean = table.replace("dbo.", "").upper()
            if tbl_clean not in sql_upper:
                return {
                    "valid": False,
                    "message": f"Expected fact table '{table}' is not referenced in the query.",
                }

        return {"valid": True, "message": "Semantic validation passed."}

    # ======================================================
    # READ-ONLY CHECK
    # ======================================================

    @staticmethod
    def _is_read_only(
        tree: exp.Expression,
    ) -> bool:
        """
        Allow only read-oriented SQL statements.
        """

        # Explicitly reject write/schema operations.
        forbidden_types = (
            exp.Insert,
            exp.Update,
            exp.Delete,
            exp.Merge,
            exp.Create,
            exp.Alter,
            exp.Drop,
            
            exp.Command,
        )

        for forbidden_type in forbidden_types:
            if tree.find(forbidden_type):
                return False

        # Check for SELECT.
        if tree.find(exp.Select) is None:
            return False

        # Root expression must represent a read query.
        allowed_roots = (
            exp.Select,
            exp.Union,
            exp.Intersect,
            exp.Except,
        )

        if isinstance(tree, allowed_roots):
            return True

        # CTEs are generally represented as a SELECT
        # with a WITH clause.
        if tree.find(exp.Select) is not None:
            return True

        return False

    # ======================================================
    # TABLE EXTRACTION
    # ======================================================

    @staticmethod
    def _get_used_tables(
        tree: exp.Expression,
    ) -> set[str]:
        """
        Extract table names referenced by the SQL query, excluding
        Common Table Expression (CTE) aliases defined in WITH clauses.
        """
        cte_names = {
            str(cte.alias_or_name).lower().strip("[]\"'`")
            for cte in tree.find_all(exp.CTE)
            if cte.alias_or_name
        }

        tables: set[str] = set()

        for table in tree.find_all(exp.Table):
            catalog = table.args.get("catalog")
            db = table.args.get("db")
            name = table.args.get("this")

            parts = []

            if catalog:
                parts.append(str(catalog))

            if db:
                parts.append(str(db))

            if name:
                parts.append(str(name))

            if parts:
                raw_name = str(name).strip("[]\"'`").lower() if name else ""
                # Skip if this is a CTE reference (no schema/db prefix and matches defined CTE name)
                if len(parts) == 1 and raw_name in cte_names:
                    continue
                tables.add(".".join(parts))

        return tables

    # ======================================================
    # TABLE NAME NORMALIZATION
    # ======================================================

    @staticmethod
    def _normalize_table_name(
        table_name: str,
    ) -> str:
        """
        Normalize table names for comparison.

        Examples:

            dbo.Crushing
            DBO.Crushing
            [dbo].[Crushing]

        become comparable.
        """

        normalized = table_name.strip().lower()

        normalized = normalized.replace("[", "")
        normalized = normalized.replace("]", "")

        return normalized

    # ======================================================
    # CLEAN LLM OUTPUT
    # ======================================================

    @staticmethod
    def _clean_sql(sql: str) -> str:
        """
        Remove Markdown code fences from LLM output and fix common SQL Server type mismatches.
        """
        import re

        sql = sql.strip()

        if sql.startswith("```sql"):
            sql = sql[len("```sql"):].strip()

        elif sql.startswith("```"):
            sql = sql[len("```"):].strip()

        if sql.endswith("```"):
            sql = sql[:-3].strip()

        # Fix numeric season columns compared against string financial year formats e.g. wgt_season = '2023-24' -> wgt_season = 2023
        sql = re.sub(
            r"\b((?:[A-Za-z0-9_]+\.)?(?:wgt_season|season))\s*=\s*['\"](\d{4})-\d{2,4}['\"]",
            r"\1 = \2",
            sql,
            flags=re.IGNORECASE,
        )

        # Fix unquoted integer comparisons on varchar ryotno columns e.g. W.ryotno = 64534 -> W.ryotno = '64534'
        sql = re.sub(
            r"\b((?:[A-Za-z0-9_]+\.)?ryotno)\s*=\s*(\d+)\b",
            r"\1 = '\2'",
            sql,
            flags=re.IGNORECASE,
        )

        return sql

    # ======================================================
    # FAILURE RESPONSE
    # ======================================================

    @staticmethod
    def _failure(
        message: str,
        sql: str | None,
        tables: list[str] | None = None,
        is_syntax_error: bool = False,
    ) -> dict[str, Any]:
        """
        Return a consistent validation failure response.
        """

        return {
            "valid": False,
            "message": message,
            "sql": sql,
            "tables": tables or [],
            "is_syntax_error": is_syntax_error,
        }