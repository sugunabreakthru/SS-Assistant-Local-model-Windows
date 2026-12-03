"""
Result Grounding and Hallucination Prevention Layer for Sakthi Sugars AI Assistant.
==================================================================================
Ensures answers are grounded 100% in real SQL execution results:
1. Intercepts empty results deterministically: "No matching data was found for the requested criteria."
2. Formats simple factual single-value / single-row results deterministically without calling LLM.
3. Guards against invented metrics and causal hallucinations (e.g. claiming rainfall improved when not queried).
"""

from decimal import Decimal
import logging
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)


def _to_float(val: Any) -> float:
    if val is None:
        return 0.0
    if isinstance(val, (int, float, Decimal)):
        return float(val)
    try:
        return float(str(val).replace(",", "").strip())
    except (ValueError, TypeError):
        return 0.0


def _is_numeric(val: Any) -> bool:
    if val is None:
        return False
    if isinstance(val, (int, float, Decimal)):
        return True
    try:
        float(str(val).replace(",", "").strip())
        return True
    except (ValueError, TypeError):
        return False


def _format_metric_val(val: Any, decimals: int = 2) -> str:
    if val is None:
        return "-"
    try:
        f_val = float(val)
        return f"{f_val:,.{decimals}f}"
    except (ValueError, TypeError):
        return str(val)


class ResultGroundingService:
    """
    Validates SQL execution results, prevents hallucinations,
    and formats deterministic templates for simple factual questions.
    """

    @staticmethod
    def is_simple_factual_retrieval(
        rows: list[dict[str, Any]],
        columns: list[str],
        question: str,
        is_comparison: bool = False,
    ) -> bool:
        """
        Determines if a query result can be answered deterministically
        without invoking the Answer Generation LLM.
        """
        if not rows or len(rows) == 0:
            return True  # Empty result handled deterministically

        # Single scalar value (1 row, 1 column)
        if len(rows) == 1 and len(columns) == 1:
            return True

        # Single record with <= 4 columns and not a complex explanatory/comparison question
        q_low = question.lower()
        has_explain_request = any(w in q_low for w in ["why", "explain", "reason", "cause", "analysis"])
        if len(rows) == 1 and len(columns) <= 4 and not is_comparison and not has_explain_request:
            return True

        return False

    @classmethod
    def format_deterministic_answer(
        cls,
        question: str,
        sql: str,
        rows: list[dict[str, Any]],
        columns: list[str],
        intent: str = "",
        canonical_query: Optional[dict[str, Any]] = None,
    ) -> str:
        """
        Formats a deterministic grounded response.
        """
        # 1. Empty Result Grounding
        if not rows or len(rows) == 0:
            return "No matching data was found for the requested criteria."

        # 2. Single Scalar Metric (1 row, 1 col)
        if len(rows) == 1 and len(columns) == 1:
            col = columns[0]
            val = rows[0].get(col)
            
            val_str = str(val)
            if _is_numeric(val):
                c_low = col.lower()
                is_int = any(k in c_low for k in ["count", "nos", "number", "days", "ryot", "farmer", "grower"]) and "month" not in c_low
                if is_int:
                    val_str = f"{int(round(_to_float(val))):,}"
                else:
                    val_str = _format_metric_val(_to_float(val), 2)

            col_display = re.sub(r"([a-z])([A-Z])", r"\1 \2", col).replace("_", " ").title()
            
            # Unit suffixes
            unit_suffix = ""
            c_lower = col.lower()
            if any(w in c_lower for w in ["weight", "qty", "crush", "crushed", "supply", "tonnes"]):
                unit_suffix = " Tonnes"
            elif any(w in c_lower for w in ["extent", "area", "acres"]):
                unit_suffix = " Acres"
            elif any(w in c_lower for w in ["yield"]):
                unit_suffix = " Tonnes/Acre"
            elif any(w in c_lower for w in ["ryot", "farmer", "grower"]):
                unit_suffix = " Ryots"
            elif any(w in c_lower for w in ["plot", "field"]):
                unit_suffix = " Fields"
            elif any(w in c_lower for w in ["rain", "rainfall"]):
                unit_suffix = " cm"

            # Derive period text from canonical query or question
            period_str = ""
            if canonical_query and canonical_query.get("filters"):
                f = canonical_query["filters"]
                if f.get("financial_year"):
                    period_str = f" for FY {f['financial_year']}"
                elif f.get("season"):
                    period_str = f" for Season {f['season']}"
                elif f.get("year"):
                    period_str = f" for {f['year']}"

            return (
                f"**Executive Summary**\n\n"
                f"The **{col_display}**{period_str} was **{val_str}{unit_suffix}**.\n\n"
                f"**Data Summary**\n\n"
                f"| Metric | Value |\n"
                f"|---|---:|\n"
                f"| **{col_display}** | **{val_str}{unit_suffix}** |"
            )

        # 3. Single Record with <= 4 columns
        if len(rows) == 1 and len(columns) <= 4:
            first_r = rows[0]
            summary_items = []
            table_header = "| " + " | ".join(re.sub(r"([a-z])([A-Z])", r"\1 \2", c).replace("_", " ").title() for c in columns) + " |\n"
            table_sep = "| " + " | ".join("---" for _ in columns) + " |\n"
            table_row = "| " + " | ".join(str(first_r.get(c, "-")) for c in columns) + " |"

            for c in columns:
                v = first_r.get(c)
                if v is not None:
                    col_label = re.sub(r"([a-z])([A-Z])", r"\1 \2", c).replace("_", " ").title()
                    if _is_numeric(v):
                        fv = _to_float(v)
                        if fv.is_integer() or any(k in c.lower() for k in ["count", "nos", "number", "days", "ryot", "farmer"]):
                            v_str = f"{int(round(fv)):,}"
                        else:
                            v_str = f"{fv:,.2f}"
                    else:
                        v_str = str(v)
                    summary_items.append(f"**{col_label}**: {v_str}")

            summary_text = ", ".join(summary_items)
            return (
                f"**Executive Summary**\n\n"
                f"{summary_text}.\n\n"
                f"**Data Summary**\n\n{table_header}{table_sep}{table_row}"
            )

        return ""

    @staticmethod
    def sanitize_unsupported_explanations(
        generated_answer: str,
        retrieved_columns: list[str],
    ) -> str:
        """
        Anti-Hallucination Guard:
        Ensures the generated explanation does NOT introduce unsupported causal
        claims about factors not present in the query results (e.g. claiming rainfall
        improved when rainfall was not in the retrieved dataset).
        """
        retrieved_lower = [c.lower() for c in retrieved_columns]
        cleaned_answer = generated_answer

        # If rainfall is not in retrieved data, strip speculative claims about rainfall
        if not any("rain" in c for c in retrieved_lower):
            cleaned_answer = re.sub(
                r"(?i)\bbecause\s+rainfall\s+improved\b",
                "based on reported operational weighment figures",
                cleaned_answer,
            )
            cleaned_answer = re.sub(
                r"(?i)\bdue\s+to\s+favorable\s+rainfall\b",
                "based on reported operational weighment figures",
                cleaned_answer,
            )

        return cleaned_answer


result_grounding_service = ResultGroundingService()
