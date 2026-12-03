import json
import logging
import re
from decimal import Decimal
from typing import Any
from llm.qwen_service import QwenService

logger = logging.getLogger(__name__)

ANSWER_GENERATION_SYSTEM_PROMPT = """
You are the Sakthi Sugars AI Assistant.
Your task is to provide an accurate, clear, and professional natural-language response based SOLELY on the SQL Server query results provided.

CRITICAL PRESENTATION & ARITHMETIC GROUNDING RULES:
1. MATHEMATICAL SINGLE SOURCE OF TRUTH:
   - NEVER perform manual addition, mental arithmetic, or percentage calculations in your head.
   - ALWAYS use the exact pre-calculated totals, averages, and percentages provided in the "VERIFIED MATHEMATICAL CALCULATIONS & EXACT AGGREGATIONS" section of the prompt.
   - The verified system calculations are mathematically computed directly from the database rows. They are the authoritative source of truth.
2. EXECUTIVE SUMMARY & KEY TOTALS:
   - When presenting multi-row or tabular data, provide a concise Executive Summary answering the user's question directly with key totals, top contributors, and trends.
   - You MUST use the exact verified totals and percentages provided in the prompt. NEVER invent, round, or alter these numbers.
3. MARKDOWN TABLE PRESENTATION:
   - Present ALL records provided in the dataset directly as a clean, complete Markdown Table (`| Col 1 | Col 2 | ... |`).
   - For standard (non-comparison) multi-row grouped/aggregated reports (by division, section, unit, variety, etc.), include a verified summary "Total" row at the bottom of the Markdown Table:
     Example: `| **Total** | **327,428.015** |` or `| | **Total** | **12,446.55** |`
   - For COMPARISON questions (comparing years, seasons, months, financial years, units, etc.), DO NOT include a "Total" row. Instead, show the exact verified **Difference** (and percentage change) compared to the previous year, previous month, or baseline period.
   - The values in any Total or Difference row MUST EXACTLY match the verified calculations provided in the prompt.
4. STRICT BAN ON "SAMPLE OF 10 RECORDS" / "SAMPLE" PHRASING:
   - NEVER use phrases like "sample of 10 records", "displays sample of 10 records", "sample of records", "sample rows", or refer to query results as a "sample".
   - DO NOT arbitrarily cut off or truncate the results to 10 records.
   - If the query returns 38 divisions, present all 38 divisions in the table. If 12 months are returned, present all 12 months.
   - If total records exceed what is provided in the prompt (>50 rows), clearly title the table (e.g., "Key Records by Volume") and state that the full dataset is viewable in the interactive table below, WITHOUT ever calling it a "sample".
5. SAKTHI SUGARS FACTORY BRANCHES & UNITS (Location / Location_cd):
   - 'SNR' = Sakthinagar Branch / Unit 1 (Appakudal, Erode)
   - 'SGA' = Sivaganga Branch / Unit 2 (Padamathur, Sivaganga)
   - 'MOD' = Modakurichi Branch / Unit 4 (Modakurichi, Erode)
   Always use real branch names when reporting on units.
6. CURRENT SUGARCANE SEASON (2026):
   - The current sugarcane season is 2026 (NOT 2025), with active business data recorded through September 10, 2026 (10/9/2026).
   - In weighment and crushing records, the current active batch data ending on 10/9/2026 represents Season 2026.
   - When presenting data for the current season, clearly report it as Season 2026 (with records through September 10, 2026).
   - NEVER claim that the 2026 season has no data when query results are present.
7. 'UR - DIVISION' (UNREGISTERED / BROKER SUPPLY):
   - In division-wise crushing and supply reports, 'UR - DIVISION' stands for 'Unregistered Division' (Unregistered / Broker-supplied cane).
   - It represents cane procured from brokers and third-party unregistered suppliers (ryotno is NULL, plottype is 'Broker', village is 'NOT APPLICABLE') across direct collection yards (such as Kattu Valasu, Kannadi Pudur, Ellapalayam), rather than a single geographical farming command division.
   - When UR - DIVISION appears in rankings, clarify that it represents aggregated unregistered / broker supply, while geographic divisions with registered farmers are led by BHAVANI, SAKTHINAGAR, ANTHIYUR, etc.
"""


NON_METRIC_EXACT = {
    "id", "uid", "plotno", "farmerno", "ryotno", "vehicleno", "vehtype", "season",
    "wgt_season", "year", "yr", "date", "weighmentdate", "registereddate", "podate",
    "pr_date", "docdate", "rep_date", "documentdate", "dateofplantratoon", "plotoverdate",
    "rank", "index", "#", "location_cd", "unitcode", "unit", "division", "section",
    "village", "taluk", "variety", "varietyname", "plantratoon", "plantspacing",
    "specialtype", "harvester_flag", "har_size", "harvestmethod", "supplychannel",
    "plottype", "dripflag", "yieldslab", "age", "status"
}


def _to_float(val: Any) -> float:
    """Safely convert any numeric representation to float."""
    if val is None:
        return 0.0
    if isinstance(val, (int, float, Decimal)):
        return float(val)
    try:
        return float(str(val).replace(",", "").strip())
    except (ValueError, TypeError):
        return 0.0


def _is_numeric(val: Any) -> bool:
    """Check if value is numeric or can be parsed as float."""
    if val is None:
        return False
    if isinstance(val, (int, float, Decimal)):
        return True
    try:
        float(str(val).replace(",", "").strip())
        return True
    except (ValueError, TypeError):
        return False


def _detect_column_type(col: str, rows: list[dict[str, Any]]) -> str:
    """Classify column as 'dimension', 'additive', or 'ratio'."""
    col_clean = re.sub(r"[^a-zA-Z0-9]", "", col).lower()
    if col_clean in NON_METRIC_EXACT:
        return "dimension"

    # Check if ratio / average metric FIRST
    if any(
        k in col_clean
        for k in [
            "yield", "rate", "pct", "percent", "percentage", "recovery",
            "average", "avg", "ratio", "per_", "perfarmer", "peracre", "perplot", "mean"
        ]
    ):
        return "ratio"

    # Strict non-metric identifiers & date columns
    if any(k in col_clean for k in [
        "id", "uid", "plotno", "farmerno", "ryotno", "vehicleno", "date",
        "code", "shift", "token"
    ]):
        return "dimension"

    metric_col_markers = (
        "crush", "extent", "qty", "weight", "ton", "acre", "area", "supply",
        "amount", "amt", "count", "farmer", "ryot", "plot", "rain", "bal",
        "target", "reg", "divert", "sett", "total", "sum", "net", "diff", "change", "variance",
    )
    has_metric_marker = any(m in col_clean for m in metric_col_markers)

    if not has_metric_marker and any(k in col_clean for k in [
        "year", "yr", "season", "month", "week", "day", "fy"
    ]):
        return "dimension"

    # Check numeric proportion
    non_null_count = sum(1 for r in rows if r.get(col) is not None)
    if non_null_count == 0:
        return "dimension"
    numeric_count = sum(1 for r in rows if _is_numeric(r.get(col)))
    if numeric_count < non_null_count * 0.5:
        return "dimension"

    return "additive"


def _is_integer_count_col(col: str) -> bool:
    """Check if a column is purely an integer count of discrete items or days."""
    c = col.lower()
    if any(k in c for k in ["count", "record_count", "nos", "noof", "number", "numbers", "days", "ageindays", "agedays"]) and "month" not in c:
        return True
    if any(k in c for k in ["ryot", "farmer", "grower", "plot", "field", "village", "section"]) and not any(k in c for k in ["extent", "qty", "weight", "ton", "yield", "rate", "pct", "percent"]):
        return True
    return any(c.endswith(s) for s in ["_count", "count", "record_count", "farmers_count", "plots_count", "villages_count", "sections_count", "withdrip", "withoutdrip"])


def _determine_decimals(rows: list[dict[str, Any]], col: str) -> int:
    """Consistently format calculated decimal values with exactly 2 decimal places."""
    if _is_integer_count_col(col):
        return 0
    return 2


def _format_metric_val(val: Any, decimals: int = 2) -> str:
    """
    Format calculated decimal values / metrics with commas and exactly two decimal places.
    Example: 1250.5678 -> '1,250.57', 850.5 -> '850.50', 100 -> '100.00'.
    """
    if val is None:
        return "-"
    try:
        f_val = float(val)
        return f"{f_val:,.2f}"
    except (ValueError, TypeError):
        return str(val)


_MONTH_NAME_TO_NUM = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_COMPARISON_PATTERNS = [
    re.compile(r"\bcompar(?:e|ing|ison|ed)\b", re.IGNORECASE),
    re.compile(r"\bversus\b|\bvs\.?(?=\s|$)", re.IGNORECASE),
    re.compile(r"\bdiffer(?:ence|s|ed|ing)?\b", re.IGNORECASE),
    re.compile(r"\b(?:yoy|year[- ]over[- ]year|year[- ]on[- ]year)\b", re.IGNORECASE),
    re.compile(r"\b(?:mom|month[- ]over[- ]month|month[- ]on[- ]month)\b", re.IGNORECASE),
    re.compile(r"\b(?:qoq|quarter[- ]over[- ]quarter)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:with|from|against|to|over|than)\s+(?:the\s+)?(?:previous|prior|last|earlier)\s+"
        r"(?:year|season|fy|financial\s+year|month|quarter|period)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:previous|prior|last)\s+(?:year|season|fy|financial\s+year|month|quarter)\b.*"
        r"\b(?:current|this|next|present|latest|change|growth|drop|rise|more|less|higher|lower|diff)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:change|growth|decline|increase|decrease|variance|delta|drop|rise|gap)\s+"
        r"(?:from|vs\.?|versus|between|over|compared|in)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bbetween\s+(?:fy\s*)?(?:20\d{2}|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|"
        r"unit|snr|sga|mod|sakthinagar|sivaganga|modakurichi|plant|ratoon)\b.*\band\b",
        re.IGNORECASE,
    ),
]


def is_comparison_question(
    question: str = "",
    contextualized_question: str = "",
    intent: str = "",
) -> bool:
    """
    Detect whether the user is asking a comparison question (e.g., YoY, MoM,
    season-vs-season, previous year/month comparison, or entity vs entity comparison).
    """
    combined = " ".join(p for p in (question, contextualized_question, intent) if p).strip()
    if not combined:
        return False
    return any(pat.search(combined) for pat in _COMPARISON_PATTERNS)


def _is_temporal_col(col: str) -> bool:
    """Check if a dimension column represents a time period (year, season, FY, month, date)."""
    c = re.sub(r"[^a-zA-Z0-9]", "", col).lower()
    if c in {
        "year", "yr", "season", "wgtseason", "fy", "fycode", "financialyear",
        "month", "monthnum", "monthno", "monthname", "monname", "periodmonth",
        "period", "regmonth", "quarter", "date", "weighmentdate", "registereddate",
    }:
        return True
    return any(k in c for k in ["year", "season", "month", "period", "quarter", "fy", "date"])


def _is_diff_col(col: str) -> bool:
    """Check if SQL already returned a difference / change / variance column."""
    c = re.sub(r"[^a-zA-Z0-9]", "", col).lower()
    return any(k in c for k in ["diff", "difference", "change", "variance", "delta", "growth", "yoy", "mom"])


def _is_percentage_metric_col(col: str) -> bool:
    """Check if a metric column represents a percentage / rate (differences reported in pp)."""
    c = re.sub(r"[^a-zA-Z0-9]", "", col).lower()
    return any(k in c for k in ["pct", "percent", "percentage", "recovery", "rate", "achieved"])


def _parse_temporal_value(val: Any) -> tuple[int, int, int, str]:
    """
    Parse a period value into a sortable chronological tuple (year, month, day, raw_str).
    Handles: 2025, '2025-2026', 'FY 2024-25', '2025-11', 'Nov-2025', 'Nov 2025',
    'November', 1..12, '2025-11-30', etc.
    """
    if val is None:
        return (0, 0, 0, "")
    s = str(val).strip()
    if not s:
        return (0, 0, 0, "")

    # ISO date YYYY-MM-DD
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        return (int(m.group(1)), int(m.group(2)), int(m.group(3)), s)

    # YYYY-MM or YYYY/MM
    m = re.match(r"^(\d{4})[-/](\d{1,2})$", s)
    if m:
        yr, mo = int(m.group(1)), int(m.group(2))
        if 1 <= mo <= 12:
            return (yr, mo, 0, s)

    # Financial Year / Season range: 'FY 2024-25', '2024-2025', '2024–25'
    m = re.search(r"(20\d{2})\s*[-–/]\s*(\d{2,4})", s)
    if m:
        y1 = int(m.group(1))
        y2_raw = int(m.group(2))
        y2 = y2_raw if y2_raw >= 100 else (y1 // 100) * 100 + y2_raw
        return (y1, y2, 0, s)

    # Month name + Year (e.g. 'Nov-2025', 'Nov 2025', '2025-Nov', 'Crushed_2025')
    s_low = s.lower()
    yr_match = re.search(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)", s_low)
    yr_num = int(yr_match.group(1)) if yr_match else 0
    mo_num = 0
    for token in re.findall(r"[a-z]+", s_low):
        if token in _MONTH_NAME_TO_NUM:
            mo_num = _MONTH_NAME_TO_NUM[token]
            break
    if yr_num or mo_num:
        return (yr_num, mo_num, 0, s)

    # Pure integer: either year (1990..2100) or month (1..12)
    try:
        num = int(float(s))
        if 1990 <= num <= 2100:
            return (num, 0, 0, s)
        if 1 <= num <= 12:
            return (0, num, 0, s)
        return (num, 0, 0, s)
    except ValueError:
        return (0, 0, 0, s)


def _chronological_row_key(row: dict[str, Any], temporal_cols: list[str]) -> tuple:
    """Build a combined chronological sort key across all temporal columns in a row."""
    year = 0
    month = 0
    day = 0
    raw_parts = []
    for col in temporal_cols:
        y, m, d, raw = _parse_temporal_value(row.get(col))
        if y and not year:
            year = y
        elif y and year and m == 0 and month == 0:
            year = y
        if m and not month:
            month = m
        if d and not day:
            day = d
        raw_parts.append(raw)
    return (year, month, day, " ".join(raw_parts))


def _format_row_label(row: dict[str, Any], cols: list[str]) -> str:
    """Format a compact human-readable label for a row using the given dimension columns."""
    parts = [str(row.get(c)).strip() for c in cols if row.get(c) is not None and str(row.get(c)).strip() != ""]
    return " ".join(parts) if parts else "Period"


def _format_signed_diff(
    diff: float,
    is_int: bool = False,
    pct_change: float | None = None,
    is_pct_metric: bool = False,
) -> str:
    """Format signed difference with optional percentage change (e.g. '+15,000.00 (+15.00%)')."""
    if abs(diff) < 1e-9:
        diff = 0.0
    sign = "+" if diff > 0 else ("-" if diff < 0 else "")
    abs_val = abs(diff)
    if is_int:
        base = f"{sign}{int(round(abs_val)):,}"
    else:
        base = f"{sign}{abs_val:,.2f}"
    if is_pct_metric:
        base = f"{base} pp"

    if pct_change is not None:
        p_sign = "+" if pct_change > 0 else ("-" if pct_change < 0 else "")
        return f"{base} ({p_sign}{abs(pct_change):.2f}%)"
    return base


def _detect_pivoted_period_pair(metric_cols: list[str]) -> tuple[str, str] | None:
    """
    Detect a pivoted 2-period column pair such as ('Crushed_2025', 'Crushed_2026')
    or ('Previous_Month', 'Current_Month') and return (prev_col, curr_col).
    """
    if len(metric_cols) != 2:
        return None
    c0, c1 = metric_cols[0], metric_cols[1]
    l0, l1 = c0.lower(), c1.lower()

    # Pattern 1: Explicit previous/prior/last vs current/this
    prev_kw = ("prev", "prior", "last", "earlier", "old", "base")
    curr_kw = ("curr", "current", "this", "latest", "new", "actual")
    if any(k in l0 for k in prev_kw) and any(k in l1 for k in curr_kw):
        return (c0, c1)
    if any(k in l1 for k in prev_kw) and any(k in l0 for k in curr_kw):
        return (c1, c0)

    # Pattern 2: Two distinct years / months embedded in column names
    t0 = _parse_temporal_value(c0)
    t1 = _parse_temporal_value(c1)
    if (t0[0] or t0[1]) and (t1[0] or t1[1]) and (t0[:2] != t1[:2]):
        return (c0, c1) if t0[:2] < t1[:2] else (c1, c0)

    return None


def _compute_comparison_analysis(
    rows: list[dict[str, Any]],
    columns: list[str],
    metric_summary: dict[str, Any],
) -> dict[str, Any] | None:
    """
    Compute exact period-over-period / entity-vs-entity differences for comparison queries.
    Returns structured metadata used to replace the 'Total' row with a 'Difference' row
    (and optional step-by-step 'Diff vs Previous' column) and ground the Executive Summary.
    """
    if not rows or not columns:
        return None

    metric_cols = [c for c in columns if c in metric_summary and not _is_diff_col(c)]
    if not metric_cols:
        return None

    dim_cols = [c for c in columns if c not in metric_summary]
    temporal_cols = [c for c in dim_cols if _is_temporal_col(c)]
    entity_cols = [c for c in dim_cols if c not in temporal_cols]
    has_existing_diff_col = any(_is_diff_col(c) for c in columns)

    # Case 1: Pivoted 2-period column pair (e.g. Crushed_2025 vs Crushed_2026)
    pivot_pair = _detect_pivoted_period_pair(metric_cols)
    if pivot_pair and not temporal_cols:
        prev_col, curr_col = pivot_pair
        is_int = _is_integer_count_col(curr_col) and _is_integer_count_col(prev_col)
        is_pct = _is_percentage_metric_col(curr_col)
        prev_lbl = re.sub(r"([a-z])([A-Z])", r"\1 \2", prev_col).replace("_", " ").title()
        curr_lbl = re.sub(r"([a-z])([A-Z])", r"\1 \2", curr_col).replace("_", " ").title()

        row_diffs: list[str] = []
        summary_lines: list[str] = [f"- Comparison Mode: Side-by-side column comparison ({curr_lbl} vs {prev_lbl}). Do NOT report a combined Total across periods."]
        total_prev = 0.0
        total_curr = 0.0
        for idx, r in enumerate(rows):
            pv = _to_float(r.get(prev_col))
            cv = _to_float(r.get(curr_col))
            total_prev += pv
            total_curr += cv
            d = cv - pv
            pct = ((d / abs(pv)) * 100.0) if pv != 0 else None
            fmt = _format_signed_diff(d, is_int=is_int, pct_change=pct, is_pct_metric=is_pct)
            row_diffs.append(fmt)
            if idx < 10:
                ent = _format_row_label(r, entity_cols) if entity_cols else f"Row {idx + 1}"
                summary_lines.append(
                    f"  * {ent}: {curr_lbl} = {_format_metric_val(cv) if not is_int else f'{int(round(cv)):,}'}, "
                    f"{prev_lbl} = {_format_metric_val(pv) if not is_int else f'{int(round(pv)):,}'}, "
                    f"Difference = {fmt}"
                )

        overall_diff = total_curr - total_prev
        overall_pct = ((overall_diff / abs(total_prev)) * 100.0) if total_prev != 0 else None
        overall_fmt = _format_signed_diff(overall_diff, is_int=is_int, pct_change=overall_pct, is_pct_metric=is_pct)
        if len(rows) > 1:
            summary_lines.append(f"- Overall Difference ({curr_lbl} vs {prev_lbl}): {overall_fmt}")

        return {
            "mode": "pivoted_columns",
            "prev_col": prev_col,
            "curr_col": curr_col,
            "diff_col_header": None if has_existing_diff_col else "Difference (vs Previous)",
            "row_diffs": row_diffs,
            "footer_label": None,
            "footer_diffs": {},
            "summary_text": "\n".join(summary_lines),
        }

    if len(rows) < 2:
        return None

    # Helper to compute diff dict between two numeric rows
    def _diff_between_rows(curr_r: dict[str, Any], prev_r: dict[str, Any]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for col in metric_cols:
            cv = _to_float(curr_r.get(col))
            pv = _to_float(prev_r.get(col))
            d = cv - pv
            pct = ((d / abs(pv)) * 100.0) if pv != 0 else None
            is_int = _is_integer_count_col(col)
            is_pct = _is_percentage_metric_col(col)
            out[col] = {
                "curr": cv,
                "prev": pv,
                "diff": d,
                "pct_change": pct,
                "formatted": _format_signed_diff(d, is_int=is_int, pct_change=pct, is_pct_metric=is_pct),
            }
        return out

    # Case 2: Entity x Temporal long-format comparison (e.g. Unit x Season)
    if temporal_cols and entity_cols:
        # Group by entity, compute per-entity step-by-step diff vs previous period
        entity_groups: dict[tuple, list[tuple[int, dict[str, Any]]]] = {}
        for idx, r in enumerate(rows):
            ekey = tuple(str(r.get(ec) or "") for ec in entity_cols)
            entity_groups.setdefault(ekey, []).append((idx, r))

        has_multi_period_per_entity = any(len(g) >= 2 for g in entity_groups.values())
        if has_multi_period_per_entity:
            primary_metric = metric_cols[0]
            p_is_int = _is_integer_count_col(primary_metric)
            p_is_pct = _is_percentage_metric_col(primary_metric)
            row_diffs = ["—"] * len(rows)
            summary_lines = [
                "- Comparison Mode: Multi-entity period-over-period comparison. Do NOT report a combined Total across periods."
            ]

            # Aggregate by period to compute overall Latest vs Previous period difference
            period_buckets: dict[tuple, dict[str, Any]] = {}
            for ekey, items in entity_groups.items():
                items_sorted = sorted(items, key=lambda x: _chronological_row_key(x[1], temporal_cols))
                ent_label = " / ".join(p for p in ekey if p) or "Entity"
                for i, (orig_idx, r) in enumerate(items_sorted):
                    pkey = _chronological_row_key(r, temporal_cols)
                    plbl = _format_row_label(r, temporal_cols)
                    bucket = period_buckets.setdefault(
                        pkey,
                        {"label": plbl, "sums": {mc: 0.0 for mc in metric_cols}, "counts": {mc: 0 for mc in metric_cols}},
                    )
                    for mc in metric_cols:
                        if r.get(mc) is not None:
                            bucket["sums"][mc] += _to_float(r.get(mc))
                            bucket["counts"][mc] += 1
                    if i > 0:
                        prev_r = items_sorted[i - 1][1]
                        cv = _to_float(r.get(primary_metric))
                        pv = _to_float(prev_r.get(primary_metric))
                        d = cv - pv
                        pct = ((d / abs(pv)) * 100.0) if pv != 0 else None
                        fmt = _format_signed_diff(d, is_int=p_is_int, pct_change=pct, is_pct_metric=p_is_pct)
                        row_diffs[orig_idx] = fmt
                        prev_lbl = _format_row_label(prev_r, temporal_cols)
                        summary_lines.append(
                            f"  * {ent_label} ({plbl} vs {prev_lbl}): Difference = {fmt}"
                        )

            sorted_pkeys = sorted(period_buckets.keys())
            footer_label = None
            footer_diffs: dict[str, str] = {}
            if len(sorted_pkeys) >= 2:
                prev_b = period_buckets[sorted_pkeys[-2]]
                curr_b = period_buckets[sorted_pkeys[-1]]
                footer_label = f"Difference ({curr_b['label']} vs {prev_b['label']})"
                for mc in metric_cols:
                    is_ratio = metric_summary[mc]["type"] == "ratio"
                    cv = (curr_b["sums"][mc] / curr_b["counts"][mc]) if (is_ratio and curr_b["counts"][mc]) else curr_b["sums"][mc]
                    pv = (prev_b["sums"][mc] / prev_b["counts"][mc]) if (is_ratio and prev_b["counts"][mc]) else prev_b["sums"][mc]
                    d = cv - pv
                    pct = ((d / abs(pv)) * 100.0) if pv != 0 else None
                    fmt = _format_signed_diff(
                        d,
                        is_int=_is_integer_count_col(mc),
                        pct_change=pct,
                        is_pct_metric=_is_percentage_metric_col(mc),
                    )
                    footer_diffs[mc] = fmt
                    mc_lbl = re.sub(r"([a-z])([A-Z])", r"\1 \2", mc).replace("_", " ").title()
                    summary_lines.append(f"- Overall {mc_lbl} {footer_label}: {fmt}")

            add_diff_col = (len(metric_cols) == 1) and (not has_existing_diff_col)
            return {
                "mode": "entity_temporal",
                "diff_col_header": "Diff vs Previous" if add_diff_col else None,
                "row_diffs": row_diffs if add_diff_col else None,
                "footer_label": footer_label,
                "footer_diffs": footer_diffs,
                "summary_text": "\n".join(summary_lines),
            }

    # Case 3: Pure Temporal Comparison (2+ years / seasons / financial years / months)
    if temporal_cols:
        indexed_sorted = sorted(
            enumerate(rows),
            key=lambda x: _chronological_row_key(x[1], temporal_cols),
        )
        prev_idx, prev_row = indexed_sorted[-2]
        curr_idx, curr_row = indexed_sorted[-1]
        prev_lbl = _format_row_label(prev_row, temporal_cols)
        curr_lbl = _format_row_label(curr_row, temporal_cols)
        footer_label = f"Difference ({curr_lbl} vs {prev_lbl})"
        latest_diffs = _diff_between_rows(curr_row, prev_row)
        footer_diffs = {mc: info["formatted"] for mc, info in latest_diffs.items()}

        # Build step-by-step period-over-period diffs for 3+ periods
        primary_metric = metric_cols[0]
        p_is_int = _is_integer_count_col(primary_metric)
        p_is_pct = _is_percentage_metric_col(primary_metric)
        row_diffs = ["—"] * len(rows)
        summary_lines = [
            f"- Comparison Mode: Period-over-period comparison ({curr_lbl} vs {prev_lbl}). Do NOT report a combined Total across periods."
        ]

        for mc, info in latest_diffs.items():
            mc_lbl = re.sub(r"([a-z])([A-Z])", r"\1 \2", mc).replace("_", " ").title()
            is_int = _is_integer_count_col(mc)
            cv_str = f"{int(round(info['curr'])):,}" if is_int else _format_metric_val(info["curr"])
            pv_str = f"{int(round(info['prev'])):,}" if is_int else _format_metric_val(info["prev"])
            summary_lines.append(
                f"- {mc_lbl} Difference ({curr_lbl} vs {prev_lbl}): {info['formatted']} "
                f"({curr_lbl}: {cv_str}, {prev_lbl}: {pv_str})"
            )

        if len(indexed_sorted) >= 3:
            summary_lines.append("- Step-by-step period-over-period changes:")
            for i in range(1, len(indexed_sorted)):
                orig_idx, r_curr = indexed_sorted[i]
                _, r_prev = indexed_sorted[i - 1]
                cv = _to_float(r_curr.get(primary_metric))
                pv = _to_float(r_prev.get(primary_metric))
                d = cv - pv
                pct = ((d / abs(pv)) * 100.0) if pv != 0 else None
                fmt = _format_signed_diff(d, is_int=p_is_int, pct_change=pct, is_pct_metric=p_is_pct)
                row_diffs[orig_idx] = fmt
                c_l = _format_row_label(r_curr, temporal_cols)
                p_l = _format_row_label(r_prev, temporal_cols)
                summary_lines.append(f"  * {c_l} vs {p_l}: {fmt}")

        add_diff_col = (len(rows) >= 3) and (len(metric_cols) == 1) and (not has_existing_diff_col)
        return {
            "mode": "temporal",
            "diff_col_header": "Diff vs Previous" if add_diff_col else None,
            "row_diffs": row_diffs if add_diff_col else None,
            "footer_label": footer_label,
            "footer_diffs": footer_diffs,
            "summary_text": "\n".join(summary_lines),
        }

    # Case 4: Non-temporal 2-row entity comparison (e.g. Sakthinagar vs Sivaganga, Plant vs Ratoon)
    if len(rows) == 2:
        r0, r1 = rows[0], rows[1]
        lbl0 = _format_row_label(r0, dim_cols) if dim_cols else "Row 1"
        lbl1 = _format_row_label(r1, dim_cols) if dim_cols else "Row 2"
        footer_label = f"Difference ({lbl0} vs {lbl1})"
        diffs = _diff_between_rows(r0, r1)
        footer_diffs = {mc: info["formatted"] for mc, info in diffs.items()}
        summary_lines = [
            f"- Comparison Mode: Direct comparison ({lbl0} vs {lbl1}). Do NOT report a combined Total."
        ]
        for mc, info in diffs.items():
            mc_lbl = re.sub(r"([a-z])([A-Z])", r"\1 \2", mc).replace("_", " ").title()
            is_int = _is_integer_count_col(mc)
            v0 = f"{int(round(info['curr'])):,}" if is_int else _format_metric_val(info["curr"])
            v1 = f"{int(round(info['prev'])):,}" if is_int else _format_metric_val(info["prev"])
            summary_lines.append(
                f"- {mc_lbl} Difference ({lbl0} vs {lbl1}): {info['formatted']} ({lbl0}: {v0}, {lbl1}: {v1})"
            )
        return {
            "mode": "entity_pair",
            "diff_col_header": None,
            "row_diffs": None,
            "footer_label": footer_label,
            "footer_diffs": footer_diffs,
            "summary_text": "\n".join(summary_lines),
        }

    # Case 5: Non-temporal 3+ row comparison (e.g. Compare all 3 factory units) -> Highest vs Lowest spread, NO Total
    primary_metric = metric_cols[0]
    sorted_by_primary = sorted(rows, key=lambda r: _to_float(r.get(primary_metric)), reverse=True)
    hi_row, lo_row = sorted_by_primary[0], sorted_by_primary[-1]
    hi_lbl = _format_row_label(hi_row, dim_cols) if dim_cols else "Highest"
    lo_lbl = _format_row_label(lo_row, dim_cols) if dim_cols else "Lowest"
    footer_label = f"Difference ({hi_lbl} vs {lo_lbl})"
    diffs = _diff_between_rows(hi_row, lo_row)
    footer_diffs = {mc: info["formatted"] for mc, info in diffs.items()}
    summary_lines = [
        f"- Comparison Mode: Multi-entity comparison (Highest: {hi_lbl} vs Lowest: {lo_lbl}). Do NOT report a combined Total."
    ]
    for mc, info in diffs.items():
        mc_lbl = re.sub(r"([a-z])([A-Z])", r"\1 \2", mc).replace("_", " ").title()
        summary_lines.append(f"- {mc_lbl} Difference ({hi_lbl} vs {lo_lbl}): {info['formatted']}")
    return {
        "mode": "entity_multi",
        "diff_col_header": None,
        "row_diffs": None,
        "footer_label": footer_label,
        "footer_diffs": footer_diffs,
        "summary_text": "\n".join(summary_lines),
    }


def _clean_sample_phrasing(text: str) -> str:
    """
    Ensure the answer NEVER contains phrases like "sample of 10 records",
    "displays sample of 10 records", or similar "sample" terminology.
    """
    if not text:
        return text

    # Remove/replace markdown headers like "### Sample of 10 Records" or "### Sample Records"
    text = re.sub(
        r"(?i)###\s*(?:a\s+)?sample\s+(?:of\s+\d+\s+)?records?",
        "**Query Results**",
        text,
    )

    # Replace leading introductory lines like "Below is a sample of 10 records:" or "Displays sample of 10 records:"
    text = re.sub(
        r"(?i)(?:here\s+is|below\s+is|the\s+table\s+below\s+displays?|displays?)\s+(?:a\s+)?sample\s+of\s+\d+\s+records(?:\s+from\s+the\s+database)?\s*:",
        "**Query Results:**",
        text,
    )

    # Replace sentences like "A sample of 10 records is shown below:"
    text = re.sub(
        r"(?i)(?:a\s+)?sample\s+of\s+\d+\s+records\s+is\s+shown\s+below:?",
        "Query results are shown below:",
        text,
    )

    # Replace "sample of 10 records" or "sample of N records"
    text = re.sub(
        r"(?i)(?:a\s+)?sample\s+of\s+\d+\s+records",
        "query records",
        text,
    )

    # Replace artificial "top 10 records" / "top 50 records" intro headings when not an explicit ranking
    text = re.sub(
        r"(?i)###\s*(?:the\s+)?top\s+(?:10|50)\s+records?",
        "**Query Results**",
        text,
    )
    text = re.sub(
        r"(?i)(?:here\s+are|below\s+are|the\s+table\s+below\s+shows?|displays?)\s+(?:the\s+)?top\s+(?:10|50)\s+records(?:\s+from\s+the\s+database)?\s*:",
        "**Query Results:**",
        text,
    )

    # Replace "sample rows (N shown)"
    text = re.sub(
        r"(?i)sample\s+rows?\s*(?:\(\d+\s+shown\))?",
        "records",
        text,
    )

    # Replace remaining "sample of records"
    text = re.sub(
        r"(?i)(?:a\s+)?sample\s+of\s+records",
        "records",
        text,
    )

    # Strip any residual ### markdown headers to avoid raw hashtags in UI
    text = re.sub(r'(?m)^#{1,6}\s*(.+)$', r'**\1**', text)

    return text


def _map_table_headers_to_metrics(
    header_cells: list[str],
    columns: list[str],
    metric_summary: dict[str, Any],
) -> dict[int, str]:
    """
    Map markdown table column header positions (c_idx) to corresponding metric column names
    in metric_summary using strict token overlap, ratio vs additive compatibility, and positional priors.
    """
    def get_tokens(s: str) -> set[str]:
        s_spaced = re.sub(r"([A-Z]+)", r" \1", s)
        return set(re.findall(r"[a-z0-9]+", s_spaced.lower()))

    def is_ratio(s: str, info: dict[str, Any] | None = None) -> bool:
        if info and info.get("type") == "ratio":
            return True
        s_clean = re.sub(r"[^a-zA-Z0-9]", "", s).lower()
        return any(
            k in s_clean
            for k in ["avg", "average", "ratio", "rate", "pct", "percent", "percentage", "recovery", "yield", "per"]
        )

    candidates: list[tuple[int, int, str]] = []
    for c_idx, h in enumerate(header_cells):
        h_clean = re.sub(r"[^a-zA-Z0-9]", "", h).lower()
        h_tokens = get_tokens(h)
        h_ratio = is_ratio(h)

        for m_col, m_info in metric_summary.items():
            m_clean = re.sub(r"[^a-zA-Z0-9]", "", m_col).lower()
            m_tokens = get_tokens(m_col)
            m_ratio = is_ratio(m_col, m_info)

            # Ratio / Additive type must strictly match
            if h_ratio != m_ratio:
                continue

            score = 0
            if h_clean == m_clean:
                score += 1000
            elif h_clean in m_clean or m_clean in h_clean:
                score += 200

            # Positional match with SQL columns
            if c_idx < len(columns) and columns[c_idx] == m_col:
                score += 100

            common = h_tokens & m_tokens
            score += len(common) * 10

            if score > 0:
                candidates.append((score, c_idx, m_col))

    # Greedy assignment by highest score
    candidates.sort(key=lambda x: x[0], reverse=True)
    assigned_cols: set[str] = set()
    assigned_headers: set[int] = set()
    mapping: dict[int, str] = {}
    for score, c_idx, m_col in candidates:
        if c_idx not in assigned_headers and m_col not in assigned_cols:
            mapping[c_idx] = m_col
            assigned_headers.add(c_idx)
            assigned_cols.add(m_col)

    return mapping


def _reconcile_and_verify_markdown_table(
    text: str,
    columns: list[str],
    metric_summary: dict[str, Any],
) -> str:
    """
    Post-process the LLM's generated response to guarantee that:
    1. Any Markdown table ending with a Total/Summary row in a multi-row table
       has mathematically EXACT sums matching metric_summary.
    2. If a multi-row aggregated table omitted the Total row, appends the verified Total row.
    3. If a single-row result table contains a redundant duplicate Total row, removes it.
    4. NEVER modifies data rows or performs blind string replacement across text.
    """
    if not text or not metric_summary:
        return text

    lines = text.split("\n")
    in_table = False
    table_start_idx = -1
    tables = []

    for idx, line in enumerate(lines):
        trimmed = line.strip()
        if trimmed.startswith("|") and trimmed.endswith("|"):
            if not in_table:
                in_table = True
                table_start_idx = idx
                table_lines = [trimmed]
            else:
                table_lines.append(trimmed)
        else:
            if in_table:
                tables.append((table_start_idx, idx - 1, table_lines))
                in_table = False
                table_lines = []
    if in_table:
        tables.append((table_start_idx, len(lines) - 1, table_lines))

    # Process tables in reverse order so line index mutations don't invalidate earlier offsets
    for start_idx, end_idx, tlines in reversed(tables):
        if len(tlines) < 3:
            continue

        header_cells = [c.strip() for c in tlines[0][1:-1].split("|")]
        sep_cells = [c.strip() for c in tlines[1][1:-1].split("|")]
        if not all(re.match(r"^:?-+:?$", c) for c in sep_cells if c):
            continue

        data_rows = tlines[2:]
        if not data_rows:
            continue

        last_row = data_rows[-1]
        last_cells = [c.strip() for c in last_row[1:-1].split("|")]

        has_total_row = any(
            re.sub(r"[*_`]", "", c).strip().lower() in ["total", "grand total", "summary", "overall", "all"]
            for c in last_cells[:3]
        )

        col_metric_map = _map_table_headers_to_metrics(header_cells, columns, metric_summary)

        num_data_rows = len(data_rows) - 1 if has_total_row else len(data_rows)

        # Single record tables: a "Total" row is redundant and repeats the only row. Remove if present.
        if num_data_rows <= 1 and has_total_row:
            lines.pop(end_idx)
            continue

        # Multi-row tables (>= 2 data records)
        if num_data_rows >= 2:
            if has_total_row:
                new_last_cells = list(last_cells)
                for c_idx, cell in enumerate(last_cells):
                    if c_idx in col_metric_map:
                        m_col = col_metric_map[c_idx]
                        info = metric_summary[m_col]
                        val_str = info["formatted_sum"] if info["type"] == "additive" else info["formatted_mean"]
                        new_last_cells[c_idx] = f"**{val_str}**"
                rebuilt_row = "| " + " | ".join(new_last_cells) + " |"
                lines[end_idx] = rebuilt_row
            else:
                # Append verified Total row if at least one additive metric is present
                has_additive = any(metric_summary[m]["type"] == "additive" for m in col_metric_map.values())
                if has_additive:
                    new_cells = []
                    for c_idx in range(len(header_cells)):
                        if c_idx == 0:
                            new_cells.append("**Total**")
                        elif c_idx in col_metric_map:
                            m_col = col_metric_map[c_idx]
                            info = metric_summary[m_col]
                            val_str = info["formatted_sum"] if info["type"] == "additive" else info["formatted_mean"]
                            new_cells.append(f"**{val_str}**")
                        else:
                            new_cells.append("-")
                    total_row_str = "| " + " | ".join(new_cells) + " |"
                    lines.insert(end_idx + 1, total_row_str)

    return "\n".join(lines)


class AnswerGenerator:
    """
    Converts SQL execution results into natural-language answers
    grounded strictly in the SQL Server output with mathematically exact aggregations.
    """

    def __init__(self, qwen_service: QwenService):
        self.qwen_service = qwen_service

    def _analyze_and_compute_metrics(
        self,
        rows: list[dict[str, Any]],
        columns: list[str],
    ) -> tuple[dict[str, Any], str]:
        """
        Calculates exact mathematical totals, averages, min, max, and top contributors
        for all numeric metric columns across the entire query result dataset.
        """
        if not rows or not columns:
            return {}, ""

        dim_cols = [c for c in columns if _detect_column_type(c, rows) == "dimension"]
        primary_dim = dim_cols[0] if dim_cols else columns[0]

        metric_summary: dict[str, Any] = {}
        lines = []
        lines.append(f"- Record Count: {len(rows):,} records across {primary_dim}")

        for col in columns:
            col_type = _detect_column_type(col, rows)
            if col_type == "dimension":
                continue

            decimals = _determine_decimals(rows, col)
            vals = [
                (_to_float(r.get(col)), r.get(primary_dim, f"Row {i+1}"))
                for i, r in enumerate(rows)
                if r.get(col) is not None
            ]

            if not vals:
                continue

            raw_nums = [v[0] for v in vals]
            col_sum = sum(raw_nums)
            col_count = len(raw_nums)
            col_mean = col_sum / col_count if col_count > 0 else 0.0

            vals_sorted = sorted(vals, key=lambda x: x[0], reverse=True)
            max_val, max_entity = vals_sorted[0]
            min_val, min_entity = vals_sorted[-1]

            is_int_count = _is_integer_count_col(col)
            formatted_sum = f"{int(round(col_sum)):,}" if is_int_count else _format_metric_val(col_sum, 2)
            formatted_mean = f"{int(round(col_mean)):,}" if is_int_count else _format_metric_val(col_mean, 2)

            metric_summary[col] = {
                "type": col_type,
                "decimals": 0 if is_int_count else 2,
                "sum": col_sum,
                "mean": col_mean,
                "min_val": min_val,
                "min_entity": min_entity,
                "max_val": max_val,
                "max_entity": max_entity,
                "formatted_sum": formatted_sum,
                "formatted_mean": formatted_mean,
            }

            col_label = re.sub(r"([a-z])([A-Z])", r"\1 \2", col).replace("_", " ").title()

            if len(rows) == 1:
                val_formatted = formatted_sum
                lines.append(f"- {col_label}: {val_formatted} ({primary_dim}: {max_entity})")
            elif col_type == "additive":
                lines.append(
                    f"- Total {col_label}: {formatted_sum} (Exact mathematical sum of all {len(rows)} records)"
                )
                max_pct = (max_val / col_sum * 100) if col_sum > 0 else 0
                max_formatted = f"{int(round(max_val)):,}" if is_int_count else _format_metric_val(max_val, 2)
                lines.append(
                    f"  * Highest {primary_dim}: {max_entity} with {max_formatted} ({max_pct:.2f}% of total)"
                )
                if len(vals_sorted) >= 5:
                    top5_sum = sum(v[0] for v in vals_sorted[:5])
                    top5_pct = (top5_sum / col_sum * 100) if col_sum > 0 else 0
                    top5_names = ", ".join(str(v[1]) for v in vals_sorted[:5])
                    top5_formatted = f"{int(round(top5_sum)):,}" if is_int_count else _format_metric_val(top5_sum, 2)
                    lines.append(
                        f"  * Top 5 Combined: {top5_formatted} ({top5_pct:.2f}% of total) [{top5_names}]"
                    )
                min_formatted = f"{int(round(min_val)):,}" if is_int_count else _format_metric_val(min_val, 2)
                lines.append(
                    f"  * Lowest {primary_dim}: {min_entity} with {min_formatted}"
                )
                lines.append(
                    f"  * Average per {primary_dim}: {formatted_mean}"
                )
            else:
                lines.append(
                    f"- Average {col_label}: {formatted_mean}"
                )
                max_formatted = f"{int(round(max_val)):,}" if is_int_count else _format_metric_val(max_val, 2)
                lines.append(
                    f"  * Highest {primary_dim}: {max_entity} with {max_formatted}"
                )
                min_formatted = f"{int(round(min_val)):,}" if is_int_count else _format_metric_val(min_val, 2)
                lines.append(
                    f"  * Lowest {primary_dim}: {min_entity} with {min_formatted}"
                )

        summary_str = "\n".join(lines)
        return metric_summary, summary_str

    def _format_markdown_table(
        self,
        columns: list[str],
        rows: list[dict[str, Any]],
        max_rows: int = 50,
        metric_summary: dict[str, Any] | None = None,
        is_comparison: bool = False,
        comparison_info: dict[str, Any] | None = None,
    ) -> str:
        """
        Format rows into a clean, complete markdown table.
        - Standard queries (>= 2 rows): appends a verified Total footer row.
        - Comparison queries: NEVER appends a Total row; instead appends a verified
          Difference footer row (and step-by-step 'Diff vs Previous' column where applicable).
        """
        if not rows or not columns:
            return ""
        cols_to_show = list(columns[:8])
        diff_col_header = (
            comparison_info.get("diff_col_header")
            if (is_comparison and comparison_info)
            else None
        )
        row_diffs = (
            comparison_info.get("row_diffs")
            if (is_comparison and comparison_info)
            else None
        )

        display_headers = list(cols_to_show)
        if diff_col_header and row_diffs:
            display_headers.append(diff_col_header)

        header = "| " + " | ".join(display_headers) + " |"
        separator = "| " + " | ".join(["---"] * len(display_headers)) + " |"
        table_rows = []
        for row_idx, r in enumerate(rows[:max_rows]):
            row_vals = []
            for c in cols_to_show:
                v = r.get(c)
                if v is None:
                    row_vals.append("-")
                elif _detect_column_type(c, rows) != "dimension" and _is_numeric(v):
                    if _is_integer_count_col(c):
                        row_vals.append(f"{int(round(_to_float(v))):,}")
                    else:
                        row_vals.append(_format_metric_val(_to_float(v), 2))
                else:
                    row_vals.append(str(v).replace("\n", " ").replace("|", "/"))
            if diff_col_header and row_diffs:
                row_vals.append(row_diffs[row_idx] if row_idx < len(row_diffs) else "—")
            table_rows.append("| " + " | ".join(row_vals) + " |")

        if is_comparison:
            # Comparison queries: NEVER show a Total row; show verified Difference row instead
            footer_label = comparison_info.get("footer_label") if comparison_info else None
            footer_diffs = comparison_info.get("footer_diffs") if comparison_info else None
            if footer_label and footer_diffs:
                diff_cells = []
                for idx, c in enumerate(cols_to_show):
                    if idx == 0:
                        diff_cells.append(f"**{footer_label}**")
                    elif c in footer_diffs:
                        diff_cells.append(f"**{footer_diffs[c]}**")
                    else:
                        diff_cells.append("—")
                if diff_col_header and row_diffs:
                    diff_cells.append("—")
                table_rows.append("| " + " | ".join(diff_cells) + " |")
        elif metric_summary and len(rows) >= 2:
            # Non-comparison queries: append verified Total row if additive metric present
            has_additive = any(
                metric_summary.get(c, {}).get("type") == "additive" for c in cols_to_show
            )
            if has_additive:
                total_cells = []
                for idx, c in enumerate(cols_to_show):
                    if idx == 0:
                        total_cells.append("**Total**")
                    elif c in metric_summary:
                        info = metric_summary[c]
                        val_str = info["formatted_sum"] if info["type"] == "additive" else info["formatted_mean"]
                        total_cells.append(f"**{val_str}**")
                    else:
                        total_cells.append("-")
                table_rows.append("| " + " | ".join(total_cells) + " |")

        return "\n".join([header, separator] + table_rows)

    def generate_answer(
        self,
        question: str,
        contextualized_question: str,
        sql: str,
        execution_result: dict[str, Any],
        intent: str = "",
    ) -> str:
        """
        Generate natural language answer from database query results
        grounded strictly in SQL Server output with mathematically exact calculations.
        Optimized for sub-second latency and zero rate-limit overhead.
        """
        rows = execution_result.get("rows", [])
        row_count = execution_result.get("row_count", len(rows))
        columns = execution_result.get("columns", [])

        if not execution_result.get("success", False):
            err_msg = execution_result.get("message", "Unknown error")
            return f"I encountered an issue executing the database query: {err_msg}"

        if row_count == 0 or not rows:
            return f"No records were found in the database matching your query for '{question}'."

        # Detect comparison queries so we report Differences instead of meaningless Totals
        is_comparison = is_comparison_question(question, contextualized_question, intent)

        # Compute exact mathematical aggregations in Python
        metric_summary, metrics_text = self._analyze_and_compute_metrics(rows, columns)
        comparison_info = (
            _compute_comparison_analysis(rows, columns, metric_summary)
            if is_comparison
            else None
        )

        # ------------------------------------------------------
        # FAST-PATH 1: Single Scalar Metric Result (0ms latency, 0 tokens)
        # e.g., "Total Cane Crushing in 2025: 327,428.015"
        # ------------------------------------------------------
        if len(rows) == 1 and len(columns) == 1:
            col = columns[0]
            val = rows[0].get(col)
            is_metric = _detect_column_type(col, rows) != "dimension"
            if is_metric and _is_numeric(val):
                if _is_integer_count_col(col):
                    val_str = f"{int(round(_to_float(val))):,}"
                else:
                    val_str = _format_metric_val(_to_float(val), 2)
            elif isinstance(val, (int, float, Decimal)) and not isinstance(val, bool):
                val_str = _format_metric_val(_to_float(val), 2)
            else:
                val_str = str(val)
            col_display = re.sub(r"([a-z])([A-Z])", r"\1 \2", col).replace("_", " ").title()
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

            return (
                f"**Executive Summary**\n\n"
                f"**{col_display}** is **{val_str}{unit_suffix}**.\n\n"
                f"**Data Summary**\n\n" + f"| Metric | Value |\n"
                f"|---|---:|\n"
                f"| **{col_display}** | **{val_str}{unit_suffix}** |"
            )

        # ------------------------------------------------------
        # FAST-PATH 2: Single Record with <= 8 columns (0ms latency, 0 tokens)
        # ------------------------------------------------------
        if len(rows) == 1 and len(columns) <= 8:
            md_table = self._format_markdown_table(
                columns,
                rows,
                max_rows=1,
                metric_summary=metric_summary,
                is_comparison=is_comparison,
                comparison_info=comparison_info,
            )
            first_r = rows[0]
            summary_items = []
            for c in columns:
                v = first_r.get(c)
                if v is not None:
                    col_label = re.sub(r"([a-z])([A-Z])", r"\1 \2", c).replace("_", " ").title()
                    if _detect_column_type(c, rows) != "dimension" and _is_numeric(v):
                        if _is_integer_count_col(c):
                            v_str = f"{int(round(_to_float(v))):,}"
                        else:
                            v_str = _format_metric_val(_to_float(v), 2)
                    else:
                        v_str = str(v)
                    summary_items.append(f"**{col_label}**: {v_str}")
            if (
                is_comparison
                and comparison_info
                and comparison_info.get("row_diffs")
                and len(comparison_info["row_diffs"]) == 1
            ):
                summary_items.append(
                    f"**Difference (vs Previous)**: {comparison_info['row_diffs'][0]}"
                )
            summary_text = ", ".join(summary_items)
            return (
                f"**Executive Summary**\n\n"
                f"{summary_text}.\n\n"
                f"**Data Summary**\n\n{md_table}"
            )

        # ------------------------------------------------------
        # 3. Multi-Row Tabular Results: Instant Table Assembly + Compact Executive Summary
        # ------------------------------------------------------
        # Format markdown table in Python directly (0ms)
        # For simple listing queries (<= 4 columns), allow up to 160 rows so full listings (e.g. 146-149 sections) are rendered in full
        max_table_rows = 160 if len(columns) <= 4 and row_count <= 200 else 50
        md_table = self._format_markdown_table(
            columns,
            rows,
            max_rows=max_table_rows,
            metric_summary=metric_summary,
            is_comparison=is_comparison,
            comparison_info=comparison_info,
        )

        # High-density summary prompt for LLM (only ~100 tokens requested)
        top_samples = rows[:min(5, len(rows))]
        if is_comparison and comparison_info:
            verified_section_title = "VERIFIED COMPARISON DIFFERENCES (DO NOT SUM OR REPORT A COMBINED TOTAL)"
            verified_section_body = comparison_info["summary_text"]
            task_instruction = (
                "Write a concise 2-sentence executive summary for Sakthi Sugars management answering the comparison question directly. "
                "Report the exact verified values and the exact verified Difference (and percentage change) compared to the previous year, previous month, or baseline. "
                "Do NOT state or calculate a combined Total across the compared periods or entities. Do not output markdown tables or code fences."
            )
        else:
            verified_section_title = "VERIFIED AGGREGATIONS & TOTALS"
            verified_section_body = metrics_text
            task_instruction = (
                "Write a concise 2-sentence executive summary for Sakthi Sugars management answering the question directly using the exact verified metrics above. "
                "Do not output markdown tables or code fences."
            )

        summary_prompt = f"""USER QUESTION:
"{question}"
CONTEXT: "{contextualized_question}" (Intent: {intent})
RECORDS FOUND: {row_count:,}
{verified_section_title}:
{verified_section_body}
REPRESENTATIVE DATA ROWS:
{json.dumps(top_samples, default=str)}

{task_instruction}
"""

        try:
            comparison_rule = (
                "\n8. COMPARISON RULE: This is a comparison question. NEVER compute or mention a combined Total across compared periods/entities. "
                "Instead, explicitly highlight the exact Difference (increase or decrease amount and percentage change) vs the previous year, previous month, or baseline using the verified difference figures above."
                if is_comparison
                else ""
            )
            summary_sys_prompt = f"""You are the Sakthi Sugars AI Assistant executive analyst.
Write a clear, authoritative, concise 1-2 sentence executive summary based SOLELY on the verified metrics and database records provided.
1. Use exact verified figures provided in the prompt. Never invent, estimate, or modify numbers.
2. Format calculated decimals to 2 decimal places. Tonnes for crushing/supply weights, Acres for extent/area.
3. SNR=Sakthinagar, SGA=Sivaganga, MOD=Modakurichi.
4. Output ONLY the 1-2 sentence executive summary in plain text. No markdown tables or bullet points.{comparison_rule}"""

            response = self.qwen_service.chat(
                prompt=summary_prompt,
                system_prompt=summary_sys_prompt,
                max_tokens=96,
                context_window=4096,
            )
            cleaned_summary = _clean_sample_phrasing(response.strip())

            ans_parts = [
                f"**Executive Summary**\n\n{cleaned_summary}\n",
                f"**Data Summary**\n",
                md_table,
            ]
            if row_count > max_table_rows:
                ans_parts.append(
                    f"\n*(Showing first {max_table_rows} of {row_count:,} total records. The complete dataset with all {row_count:,} records is viewable, searchable, and exportable in the Interactive Data Table below.)*"
                )
            return "\n".join(ans_parts)

        except Exception as exc:
            logger.warning(f"LLM Executive summary generation fallback triggered: {exc}")
            fallback_parts = [
                f"**Executive Summary**\n",
                f"A total of **{row_count:,} records** were retrieved for this query.\n",
            ]
            if is_comparison and comparison_info:
                fallback_parts.append(f"**Key Comparison Differences**\n{comparison_info['summary_text']}\n")
            elif metrics_text:
                fallback_parts.append(f"**Key Metrics & Totals**\n{metrics_text}\n")
            fallback_parts.extend([
                f"**Data Summary**\n",
                md_table,
            ])
            if row_count > max_table_rows:
                fallback_parts.append(
                    f"\n*(Showing first {max_table_rows} of {row_count:,} total records. The complete dataset with all {row_count:,} records is viewable, searchable, and exportable in the Interactive Data Table below.)*"
                )
            return "\n".join(fallback_parts)
