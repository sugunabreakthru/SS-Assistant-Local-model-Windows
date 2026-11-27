"""
Question Analysis Layer for Sakthi Sugars AI Assistant.
======================================================
Extracts structured intent, metric, table, aggregation, grouping dimensions,
and entity/temporal filters before SQL generation.
Handles conversational follow-ups and prevents incorrect filter accumulation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, date, timedelta
import logging
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)

# Sakthi Sugars Factory Units
UNIT_CODES = {
    "unit 1": "SNR",
    "unit1": "SNR",
    "u1": "SNR",
    "sakthinagar": "SNR",
    "snr": "SNR",
    "unit 2": "SGA",
    "unit2": "SGA",
    "u2": "SGA",
    "sivaganga": "SGA",
    "sga": "SGA",
    "unit 3": "MOD",
    "unit3": "MOD",
    "u3": "MOD",
    "unit 4": "MOD",
    "unit4": "MOD",
    "u4": "MOD",
    "modakurichi": "MOD",
    "mod": "MOD",
}

MONTH_MAP = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

MONTH_NAMES = {
    1: "January", 2: "February", 3: "March", 4: "April",
    5: "May", 6: "June", 7: "July", 8: "August",
    9: "September", 10: "October", 11: "November", 12: "December"
}

KNOWN_DIVISIONS = [
    "SAKTHINAGAR", "BHAVANI", "ANTHIYUR", "SATHYAMANGALAM",
    "MODAKURICHI", "SIVAGANGA", "P.PUGUR", "GOBICHETTIPALAYAM",
    "KAVINDAPADI", "DHARAPURAM", "PERUNDURAI", "UR - DIVISION",
    "AMMAPET", "ATHANI", "CHITTAR", "KALLIPATTI", "KANJIKOIL",
    "KASIPALAYAM", "NAMBIYUR", "P.K.PUDUR", "T.N.PALAYAM",
    "DEVAKOTTAI", "KALAYARKOIL", "KAMUTHI", "MANAMADURAI",
    "MATHAGUPATTI", "OKKUR", "PARAMAKUDI", "PUDUVAYAL",
    "SINGAMPUNARI", "THIRUPPACHETHI", "THIRUPPUVANAM",
    "ARACHALUR NORTH", "ARACHALUR SOUTH", "AVALPOONDURAI",
    "CHENNIMALAI", "ERODE", "GANAPATHYPALAYAM", "MOLAPALAYAM"
]


@dataclass
class QuestionAnalysis:
    metric: str
    table: str
    metric_column: str
    aggregation: str
    group_by: list[str]
    filters: dict[str, Any]
    requested_output: str
    is_followup: bool = False
    followup_type: Optional[str] = None
    contextualized_question: str = ""
    sql_template: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric,
            "table": self.table,
            "metric_column": self.metric_column,
            "aggregation": self.aggregation,
            "group_by": self.group_by,
            "filters": self.filters,
            "requested_output": self.requested_output,
            "is_followup": self.is_followup,
            "followup_type": self.followup_type,
            "contextualized_question": self.contextualized_question,
            "sql_template": self.sql_template,
        }


class QuestionAnalysisService:
    """
    Dedicated Question Analysis Layer that resolves questions, extracts business filters,
    handles follow-ups accurately, and synthesizes qualified T-SQL templates.
    """

    def parse_date(self, text: str) -> Optional[str]:
        """
        Extract exact calendar date from user query.
        Handles:
        - 15 November 2026 / 15th Nov 2026 / 15 Nov 2026
        - 2026-11-15 / 15-11-2026 / 15/11/2026
        - November 15, 2026
        - yesterday / today
        """
        text_lower = text.lower()

        if "yesterday" in text_lower:
            # SQL Server relative date or system date
            y_date = date.today() - timedelta(days=1)
            return y_date.strftime("%Y-%m-%d")
        if "today" in text_lower:
            return date.today().strftime("%Y-%m-%d")

        # ISO format: 2026-11-15
        iso_m = re.search(r"\b(20\d{2})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])\b", text)
        if iso_m:
            return iso_m.group(0)

        # DD/MM/YYYY or DD-MM-YYYY
        dmy_m = re.search(r"\b(0?[1-9]|[12]\d|3[01])[/-](0?[1-9]|1[0-2])[/-](20\d{2})\b", text)
        if dmy_m:
            d, m, y = dmy_m.groups()
            return f"{y}-{int(m):02d}-{int(d):02d}"

        # Natural words: 15 November 2026 or 15th November 2026
        nat_m = re.search(
            r"\b(0?[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?\s+(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)[,]?\s+(20\d{2})\b",
            text,
            re.IGNORECASE
        )
        if nat_m:
            d_str, mo_str, y_str = nat_m.groups()
            mo_num = MONTH_MAP.get(mo_str.lower())
            if mo_num:
                return f"{y_str}-{mo_num:02d}-{int(d_str):02d}"

        # Month first: November 15, 2026
        mo_first_m = re.search(
            r"\b(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\s+(0?[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?[,]?\s+(20\d{2})\b",
            text,
            re.IGNORECASE
        )
        if mo_first_m:
            mo_str, d_str, y_str = mo_first_m.groups()
            mo_num = MONTH_MAP.get(mo_str.lower())
            if mo_num:
                return f"{y_str}-{mo_num:02d}-{int(d_str):02d}"

        return None

    def parse_month(self, text: str) -> Optional[int]:
        """Extract explicit month number (1..12)."""
        text_lower = text.lower()
        # Ensure we don't match month names that are part of a full date already
        for name, num in MONTH_MAP.items():
            if re.search(rf"\b{name}\b", text_lower):
                return num
        return None

    def parse_year(self, text: str) -> Optional[int]:
        """Extract 4-digit year e.g. 2025, 2026."""
        m = re.search(r"\b(20\d{2})\b", text)
        if m:
            return int(m.group(1))
        return None

    def parse_year_range(self, text: str) -> Optional[tuple[int, int]]:
        """Extract year range e.g. 2023 to 2025 or 2023-2025."""
        m = re.search(r"\b(20\d{2})\s*(?:to|-|through|until)\s*(20\d{2})\b", text, re.IGNORECASE)
        if m:
            y1, y2 = int(m.group(1)), int(m.group(2))
            return (min(y1, y2), max(y1, y2))
        return None

    def parse_years(self, text: str) -> list[int]:
        """Extract all 4-digit years in text e.g. [2023, 2025]."""
        matches = re.findall(r"\b(20\d{2})\b", text)
        if not matches:
            return []
        return sorted(list(dict.fromkeys(int(m) for m in matches)))

    def parse_unit(self, text: str) -> Optional[str]:
        """
        Extract single unit ('SNR', 'SGA', 'MOD') or 'ALL' if company-wide.
        """
        text_lower = text.lower()

        # Check for company-wide / all units
        all_units_patterns = [
            "all units", "all factories", "across all units", "across all factories",
            "across units", "overall", "combined units", "company-wide", "company wide",
            "all 3 units", "3 units", "three units", "the three units"
        ]
        if any(re.search(rf"\b{re.escape(p)}\b", text_lower) for p in all_units_patterns):
            return "ALL"

        # Check explicit units in priority
        # Note: avoid collision where "Unit 1" might be substring of something else
        if re.search(r"\b(unit\s*1|sakthinagar|snr)\b", text_lower) and "unit 4" not in text_lower:
            return "SNR"
        if re.search(r"\b(unit\s*2|sivaganga|sga)\b", text_lower):
            return "SGA"
        if re.search(r"\b(unit\s*4|unit\s*3|modakurichi|mod)\b", text_lower) and not re.search(r"\b(3\s+units|all\s+3\s+units)\b", text_lower):
            return "MOD"

        return None

    def parse_division(self, text: str) -> Optional[str]:
        """Extract division name."""
        text_lower = text.lower()
        for div in KNOWN_DIVISIONS:
            if re.search(rf"\b{re.escape(div.lower())}\b", text_lower):
                return div
        return None

    def parse_farmer_id(self, text: str) -> Optional[str]:
        """Extract farmer ID / ryot number (e.g. farmer 64534, ryot no 12345)."""
        m = re.search(r"\b(?:farmer|ryot)\s*(?:id|no|number)?\s*[:#]?\s*(\d+)\b", text, re.IGNORECASE)
        if m:
            return m.group(1)
        return None

    def is_followup_question(self, text: str) -> bool:
        """
        Detect whether question is a conversational follow-up to prior query.
        """
        text_lower = text.lower().strip()

        followup_starters = [
            r"^(?:give|show|what about|how about)?\s*(?:the\s+)?same\b",
            r"^same\s+(?:for|in|by|month|unit|season)\b",
            r"^now\s+(?:show|give|for|by|in|what about)\b",
            r"^what\s+about\s+(?:unit|division|season|month|\d{4})\b",
            r"^how\s+about\s+(?:unit|division|season|month|\d{4})\b",
            r"^only\s+(?:for|in|unit|division)\b",
            r"^(?:now\s+)?(?:by|in|for)\s+(?:division|unit|month|season|date)\b",
            r"^break\s+(?:it\s+)?down\s+by\b",
            r"^group\s+(?:it\s+)?by\b",
        ]
        for pat in followup_starters:
            if re.search(pat, text_lower):
                return True

        # Fragment follow-ups like "month-wise", "now show Unit 2", "Unit 3", "by division"
        fragment_patterns = [
            r"^(?:give\s+)?(?:the\s+)?same\s+month[\s-]?wise",
            r"^now\s+show\s+unit\s*[1-4]",
            r"^now\s+unit\s*[1-4]",
            r"^and\s+unit\s*[1-4]",
            r"^month[\s-]?wise\b",
            r"^division[\s-]?wise\b",
            r"^daily\b",
            r"^day[\s-]?wise\b",
            r"^unit[\s-]?wise\b",
        ]
        for pat in fragment_patterns:
            if re.search(pat, text_lower):
                return True

        return False

    def detect_metric(self, text: str) -> tuple[str, str, str, str]:
        """
        Detects primary metric, table, column, and default aggregation.
        Returns: (metric, table, column, aggregation)

        IMPORTANT: Complex multi-metric / multi-dimension questions return (None, None, None, None)
        so they fall through to LLM-based SQL generation instead of using an oversimplified template.
        """
        text_lower = text.lower()

        # ----------------------------------------------------------------
        # 0. COMPLEX MULTI-METRIC / MULTI-DIMENSION QUERIES
        #    These require LLM-generated SQL — do NOT reduce to a single metric template.
        # ----------------------------------------------------------------
        _COMPLEX_PATTERNS = [
            # Registered vs Unregistered split
            r"registered\s+and\s+un.?registered",
            r"un.?registered\s+and\s+registered",
            r"registered.*un.?registered.*crush",
            r"cane\s+supplied.*registered.*un.?registered",
            # Small / Medium / Large Ryot size categories
            r"small.{0,20}medium.{0,20}large.{0,20}ryot",
            r"large.{0,20}medium.{0,20}small.{0,20}ryot",
            r"split\s+up.{0,40}(nos|number|small|medium|large|ryot)",
            r"(nos|number).{0,40}small.{0,20}medium.{0,20}large",
            # Variety-Age-Yield slab (multi-column complex)
            r"variety.{0,30}age.{0,30}yield\s+slab",
            r"age.{0,30}yield\s+slab.{0,30}(fy|financial|unit|season)",
            # Age of cane slabs in balance area
            r"age\s+of\s+(cane|crop).{0,40}slab",
            r"age.{0,30}slab.{0,40}balance\s+area",
            # Section-wise / sectionwise multi-metric (FY + multi-column)
            r"sectionwise\s+figures",
            r"section.{0,10}wise.{0,50}(fy|financial\s+year).{0,30}(cane|extent|yield)",
            r"(cane\s+supplied|extent|avg\s+yield).{0,40}(section|sectionwise)",
            # Consistently high yield farmers (farmer list, not aggregate)
            r"consistently\s+high\s+yield",
            r"always.{0,20}high.{0,20}yield",
            r"high\s+yield(s)?\s+when.{0,30}(register|supply)",
            # Top N variety ranking over time
            r"top\s+\d+\s+variet",
            # Irregular / on-off farming history
            r"not\s+farmed.{0,40}on\s+and\s+off",
            r"on\s+and\s+off.{0,30}(farm|register|supply)",
            r"register.{0,30}2\s+times.{0,30}left",
            r"left\s+for\s+one\s+time\s+then\s+back",
            # Multi-metric multi-year reports (cane supplied + extent + yield together)
            r"(cane\s+supplied|cane\s+supply).{0,60}extent.{0,60}yield",
            r"extent.{0,60}(cane\s+supplied|cane\s+supply).{0,60}yield",
            r"yield.{0,60}extent.{0,60}(cane\s+supplied|cane\s+supply)",
            r"past\s+\d+\s+years?.{0,60}(extent|yield).{0,60}(extent|yield)",
            # Mechanised harvesting count + spacing criteria
            r"mechanis.{0,20}harvest.{0,30}(spacing|spacing.{0,10}4[\.,]5|>=?\s*4[\.,]5)",
            r"fields?.{0,30}mechanis.{0,30}(promot|spacing)",
            # Plotwise supply farmer-level list (farmer who always supplied)
            r"ryots?.{0,30}who\s+(have\s+)?(not\s+farmed|gave\s+us|supply|supplied)",
            r"list.{0,20}ryots?.{0,30}(high\s+yield|not\s+farm|on\s+and\s+off)",
        ]
        for _pat in _COMPLEX_PATTERNS:
            if re.search(_pat, text_lower):
                return None, None, None, None

        # 1. Registered Farmers
        if any(w in text_lower for w in [
            "registered farmer", "registered farmers", "farmers registered",
            "farmers are registered", "ryots registered", "registered ryots"
        ]):
            return "registered_farmers", "dbo.MIS_CMS_Registration", "RyotM_UID", "COUNT_DISTINCT"

        # 2. Active / Closing Farmers & Closing Area
        if any(w in text_lower for w in [
            "active farmer", "active farmers", "closing farmer", "closing farmers",
            "farmer count", "ryot count", "number of farmers", "how many farmers",
            "number of ryots", "how many ryots", "closing area", "closing extent"
        ]):
            metric_col = "closing_extent" if any(w in text_lower for w in ["closing area", "closing extent"]) else "closing_nos"
            metric_name = "closing_area" if any(w in text_lower for w in ["closing area", "closing extent"]) else "active_farmers"
            return metric_name, "dbo.MIS_CMS_FARMER_COUNT_DATA1", metric_col, "SUM"

        # 3. Balance Area / Standing Crop
        if any(w in text_lower for w in [
            "balance area", "bal area", "standing crop", "standing area",
            "unharvested area", "unharvested", "balance extent", "bal_extent"
        ]):
            return "balance_area", "dbo.MIS_CMS_Registration", "Extent", "SUM"

        # 4. Registered Extent / Acreage
        if any(w in text_lower for w in [
            "registered extent", "registered area", "registered acreage",
            "planted area", "cane registration", "total registration"
        ]):
            return "registered_extent", "dbo.MIS_CMS_Registration", "Extent", "SUM"

        # 5. Cane Crushing & Supply
        if any(w in text_lower for w in [
            "crush", "crushing", "crushed", "cane crushed", "cane crushing",
            "weighment", "net weight", "tonnes of cane", "cane supply", "cane supplied"
        ]):
            return "cane_crushed", "dbo.mis_cms_weighment", "NetWeight", "SUM"

        # 6. Yield
        if any(w in text_lower for w in ["yield", "tonnes per acre", "t/acre", "avg yield"]):
            return "yield", "dbo.MIS_CMS_Plotwise_Supply", "Crushed_Qty", "AVG"

        # 7. Sugar Recovery Rate
        if any(w in text_lower for w in ["recovery rate", "sugar recovery", "recovery %", "recovery"]):
            return "sugar_recovery_rate", "kb.historical_sugar_recovery_rate", "recovery_rate", "AVG"

        # 8. Rainfall
        if any(w in text_lower for w in ["rainfall", "rain", "precipitation"]):
            return "rainfall", "dbo.MIS_Rainfall_data", "Rainfallcms", "SUM"

        # 9. Ryots by Holding Category / Drip Facility
        if any(w in text_lower for w in [
            "drip", "large ryot", "large ryots", "small ryot", "small ryots",
            "medium ryot", "medium ryots", "holding", "dripflag", "drip facility"
        ]):
            return "ryots_drip", "dbo.MIS_CMS_Registration", "RyotM_UID", "COUNT_DISTINCT"

        # Default fallback: return None instead of blindly assuming cane_crushed
        return None, None, None, None

    def detect_group_by(self, text: str) -> tuple[list[str], str]:
        """
        Detects grouping dimensions and requested output breakdown.
        Returns: (group_by, requested_output)
        """
        text_lower = text.lower()

        # Month-wise
        if any(p in text_lower for p in [
            "month-wise", "monthwise", "by month", "monthly",
            "per month", "each month", "month wise"
        ]):
            return ["month"], "monthly_breakdown"

        # Daily / Day-wise
        if any(p in text_lower for p in [
            "daily", "day-wise", "daywise", "by day", "by date",
            "date-wise", "datewise", "each day", "per day", "day wise"
        ]):
            return ["date"], "daily_breakdown"

        # Division-wise
        if any(p in text_lower for p in [
            "division-wise", "divisionwise", "by division", "each division",
            "per division", "breakdown by division", "division wise", "div-wise"
        ]):
            return ["division"], "division_breakdown"

        # Unit-wise
        # Only group by unit if explicitly asking for unit-wise breakdown / comparison across units
        is_unit_wise = any(p in text_lower for p in [
            "unit-wise", "unitwise", "by unit", "each unit", "per unit",
            "factory-wise", "factorywise", "compare units", "across units",
            "unit breakdown", "unit wise"
        ])
        if is_unit_wise and not any(k in text_lower for k in ["total cane crushed for unit", "total for unit"]):
            return ["unit"], "unit_breakdown"

        # Season-wise or Multi-Year Comparison
        years = self.parse_years(text)
        if any(p in text_lower for p in [
            "season-wise", "seasonwise", "by season", "yearly", "year-wise", "yearwise"
        ]):
            return ["season"], "seasonal_breakdown"
        if len(years) >= 2 and any(w in text_lower for w in ["compare", "comparison", "vs", "versus", "between", "and", "difference"]):
            return ["season"], "seasonal_comparison"

        return [], "total"

    def analyze(
        self,
        question: str,
        conversation_state: Any = None,
        recent_context: list[dict[str, Any]] | None = None,
    ) -> QuestionAnalysis:
        """
        Analyze the question, resolve follow-ups if appropriate, and synthesize verified SQL template.
        """
        q_raw = question.strip()
        q_lower = q_raw.lower()

        # Check if user is answering a pending clarification in conversation_state
        pending_c = getattr(conversation_state, "pending_clarification", None) if conversation_state else None
        if pending_c:
            orig_q = pending_c.get("original_question", "")
            if orig_q and orig_q.lower() not in q_lower:
                q_raw = f"{orig_q.rstrip('.')} ({q_raw})"
                q_lower = q_raw.lower()

        is_followup = self.is_followup_question(q_raw)
        prev_analysis: Optional[dict[str, Any]] = None
        if conversation_state:
            prev_analysis = getattr(conversation_state, "last_analysis", None)

        # ---------------------------------------------------------------------
        # Case A: Resolving Conversational Follow-Up
        # ---------------------------------------------------------------------
        if is_followup and prev_analysis:
            # 1. Inherit core metric and table from previous analysis
            metric = prev_analysis.get("metric", "cane_crushed")
            table = prev_analysis.get("table", "dbo.mis_cms_weighment")
            metric_col = prev_analysis.get("metric_column", "NetWeight")
            agg = prev_analysis.get("aggregation", "SUM")

            # Inherit previous filters as starting point
            filters = dict(prev_analysis.get("filters", {}))
            group_by = list(prev_analysis.get("group_by", []))
            req_out = prev_analysis.get("requested_output", "total")
            followup_type = "followup_modifier"

            # Check if this follow-up specifies a new grouping dimension (e.g. "Give the same month-wise")
            new_group_by, new_req_out = self.detect_group_by(q_raw)
            if new_group_by:
                group_by = new_group_by
                req_out = new_req_out
                followup_type = "same_metric_new_grouping"

            # Check if this follow-up specifies a new unit (e.g. "Now show Unit 2", "Now Unit 3")
            new_unit = self.parse_unit(q_raw)
            if new_unit:
                if new_unit == "ALL":
                    filters["unit"] = ["SNR", "SGA", "MOD"]
                else:
                    filters["unit"] = new_unit
                followup_type = "same_query_new_unit"

            # Check if new division is specified
            new_div = self.parse_division(q_raw)
            if new_div:
                filters["division"] = new_div
                followup_type = "same_query_new_division"

            # Build readable contextualized question
            unit_label = filters.get("unit")
            if isinstance(unit_label, list):
                unit_str = "across all units"
            elif unit_label:
                u_map = {"SNR": "Unit 1 (Sakthinagar)", "SGA": "Unit 2 (Sivaganga)", "MOD": "Unit 3/4 (Modakurichi)"}
                unit_str = f"for {u_map.get(unit_label, unit_label)}"
            else:
                unit_str = ""

            group_str = f"{group_by[0]}-wise" if group_by else "total"
            metric_display = metric.replace("_", " ")
            contextualized_q = f"Give {group_str} {metric_display} {unit_str}".strip()

            analysis = QuestionAnalysis(
                metric=metric,
                table=table,
                metric_column=metric_col,
                aggregation=agg,
                group_by=group_by,
                filters=filters,
                requested_output=req_out,
                is_followup=True,
                followup_type=followup_type,
                contextualized_question=contextualized_q,
            )
            analysis.sql_template = self.build_sql(analysis)
            return analysis

        # ---------------------------------------------------------------------
        # Case B: Standalone / Independent Question (DO NOT carry forward stale filters!)
        # ---------------------------------------------------------------------
        metric, table, metric_col, agg = self.detect_metric(q_raw)
        group_by, req_out = self.detect_group_by(q_raw)

        filters: dict[str, Any] = {}

        # 1. Parse Unit
        parsed_unit = self.parse_unit(q_raw)
        if parsed_unit == "ALL":
            filters["unit"] = ["SNR", "SGA", "MOD"]
        elif parsed_unit:
            filters["unit"] = parsed_unit

        # If user asked for single unit total (e.g. "Give total cane crushed for Unit 1"),
        # ensure group_by does NOT have "unit"!
        if parsed_unit and parsed_unit != "ALL" and "unit" in group_by:
            if any(k in q_lower for k in ["total", "how much", "how many", "what is"]):
                group_by.remove("unit")
                req_out = "total"

        # 2. Parse Division
        parsed_div = self.parse_division(q_raw)
        if parsed_div:
            filters["division"] = parsed_div

        # 3. Parse Exact Date
        parsed_date = self.parse_date(q_raw)
        if parsed_date:
            filters["date"] = parsed_date

        # 4. Parse Month
        parsed_mo = self.parse_month(q_raw)
        if parsed_mo:
            filters["month"] = parsed_mo
            filters["month_name"] = MONTH_NAMES.get(parsed_mo)

        # 5. Parse Year / Season
        years = self.parse_years(q_raw)
        yr_range = self.parse_year_range(q_raw)
        if yr_range:
            filters["year_range"] = yr_range
            filters["season_range"] = yr_range
            if "season" not in group_by and "year" not in group_by:
                group_by.append("season")
                req_out = "seasonal_breakdown"
        elif len(years) >= 2:
            filters["seasons"] = years
            filters["years"] = years
            if "season" not in group_by and "year" not in group_by:
                group_by.append("season")
                req_out = "seasonal_comparison"
        else:
            parsed_yr = years[0] if years else self.parse_year(q_raw)
            if parsed_yr:
                if "season" in q_lower or metric == "cane_crushed":
                    filters["season"] = parsed_yr
                else:
                    filters["year"] = parsed_yr

        # 6. Parse Farmer ID / Ryot Number
        parsed_farmer = self.parse_farmer_id(q_raw)
        if parsed_farmer:
            filters["farmer_id"] = parsed_farmer

        contextualized_q = q_raw

        analysis = QuestionAnalysis(
            metric=metric,
            table=table,
            metric_column=metric_col,
            aggregation=agg,
            group_by=group_by,
            filters=filters,
            requested_output=req_out,
            is_followup=False,
            followup_type=None,
            contextualized_question=contextualized_q,
        )
        analysis.sql_template = self.build_sql(analysis)
        return analysis

    def build_sql(self, analysis: QuestionAnalysis) -> Optional[str]:
        """
        Synthesize qualified, read-only Microsoft SQL Server (T-SQL) query
        matching the exact QuestionAnalysis specification.
        """
        metric = analysis.metric
        if not metric:
            return None
        group_by = analysis.group_by
        filters = analysis.filters

        # ---------------------------------------------------------------------
        # 1. Cane Crushing (dbo.mis_cms_weighment)
        # ---------------------------------------------------------------------
        if metric in ["cane_crushed", "cane_supply"]:
            where_clauses = []

            # Unit filter
            unit = filters.get("unit")
            if isinstance(unit, list) and len(unit) == 3:
                where_clauses.append("W.Location_cd IN ('SNR', 'SGA', 'MOD')")
            elif isinstance(unit, list) and len(unit) > 0:
                u_str = ", ".join(f"'{u}'" for u in unit)
                where_clauses.append(f"W.Location_cd IN ({u_str})")
            elif isinstance(unit, str) and unit != "ALL":
                where_clauses.append(f"W.Location_cd = '{unit}'")

            # Division filter
            if filters.get("division"):
                where_clauses.append(f"W.division = '{filters['division']}'")

            # Date filter
            if filters.get("date"):
                where_clauses.append(f"CAST(W.WeighmentDate AS DATE) = '{filters['date']}'")

            # Month filter
            if filters.get("month"):
                where_clauses.append(f"MONTH(W.WeighmentDate) = {filters['month']}")

            # Season filter
            if filters.get("season_range"):
                s1, s2 = filters["season_range"]
                where_clauses.append(f"W.wgt_season BETWEEN {s1} AND {s2}")
            elif filters.get("seasons"):
                s_str = ", ".join(str(s) for s in filters["seasons"])
                where_clauses.append(f"W.wgt_season IN ({s_str})")
            elif filters.get("season"):
                where_clauses.append(f"W.wgt_season = {filters['season']}")
            elif filters.get("year_range"):
                y1, y2 = filters["year_range"]
                where_clauses.append(f"YEAR(W.WeighmentDate) BETWEEN {y1} AND {y2}")
            elif filters.get("years"):
                y_str = ", ".join(str(y) for y in filters["years"])
                where_clauses.append(f"YEAR(W.WeighmentDate) IN ({y_str})")
            elif filters.get("year"):
                where_clauses.append(f"YEAR(W.WeighmentDate) = {filters['year']}")

            # Farmer / Ryot ID filter
            if filters.get("farmer_id"):
                where_clauses.append(f"W.ryotno = '{filters['farmer_id']}'")

            where_str = f"\nWHERE {' AND '.join(where_clauses)}" if where_clauses else ""

            # Shape F: Farmer Cane Supply Across Seasons
            if filters.get("farmer_id"):
                extra_cond = "W.wgt_season IS NOT NULL"
                full_where = f"WHERE {' AND '.join(where_clauses + [extra_cond])}" if where_clauses else f"WHERE {extra_cond}"
                return (
                    "SELECT \n"
                    "    W.wgt_season AS Season,\n"
                    "    ROUND(SUM(W.NetWeight), 2) AS TotalCaneSupplied_Tonnes\n"
                    "FROM dbo.mis_cms_weighment W\n"
                    f"{full_where}\n"
                    "GROUP BY W.wgt_season\n"
                    "ORDER BY Season;"
                )

            # Shape A: Month-wise Cane Crushing
            if "month" in group_by:
                extra_cond = "W.WeighmentDate IS NOT NULL"
                full_where = f"WHERE {' AND '.join(where_clauses + [extra_cond])}" if where_clauses else f"WHERE {extra_cond}"
                return (
                    "SELECT \n"
                    "    DATENAME(month, W.WeighmentDate) AS CrushingMonth,\n"
                    "    MONTH(W.WeighmentDate) AS MonthNumber,\n"
                    "    YEAR(W.WeighmentDate) AS CrushingYear,\n"
                    "    ROUND(SUM(W.NetWeight), 2) AS TotalCaneCrushedTonnes\n"
                    "FROM dbo.mis_cms_weighment W\n"
                    f"{full_where}\n"
                    "GROUP BY DATENAME(month, W.WeighmentDate), MONTH(W.WeighmentDate), YEAR(W.WeighmentDate)\n"
                    "ORDER BY CrushingYear, MonthNumber;"
                )

            # Shape B: Daily Cane Crushing
            if "date" in group_by:
                extra_cond = "W.WeighmentDate IS NOT NULL"
                full_where = f"WHERE {' AND '.join(where_clauses + [extra_cond])}" if where_clauses else f"WHERE {extra_cond}"
                return (
                    "SELECT \n"
                    "    CAST(W.WeighmentDate AS DATE) AS CrushingDate,\n"
                    "    ROUND(SUM(W.NetWeight), 2) AS TotalCaneCrushedTonnes\n"
                    "FROM dbo.mis_cms_weighment W\n"
                    f"{full_where}\n"
                    "GROUP BY CAST(W.WeighmentDate AS DATE)\n"
                    "ORDER BY CrushingDate;"
                )

            # Shape C: Division-wise Cane Crushing
            if "division" in group_by:
                return (
                    "SELECT \n"
                    "    ISNULL(W.division, 'Unknown') AS Division,\n"
                    "    ROUND(SUM(W.NetWeight), 2) AS TotalCaneCrushedTonnes\n"
                    "FROM dbo.mis_cms_weighment W\n"
                    f"{where_str}\n"
                    "GROUP BY W.division\n"
                    "ORDER BY TotalCaneCrushedTonnes DESC;"
                )

            # Shape D: Unit-wise Cane Crushing
            if "unit" in group_by:
                return (
                    "SELECT \n"
                    "    W.Location_cd AS Unit,\n"
                    "    ROUND(SUM(W.NetWeight), 2) AS TotalCaneCrushedTonnes\n"
                    "FROM dbo.mis_cms_weighment W\n"
                    f"{where_str}\n"
                    "GROUP BY W.Location_cd\n"
                    "ORDER BY W.Location_cd;"
                )

            # Shape S: Season-wise / Year-wise Cane Crushing
            if "season" in group_by or "year" in group_by:
                extra_cond = "W.wgt_season IS NOT NULL"
                full_where = f"WHERE {' AND '.join(where_clauses + [extra_cond])}" if where_clauses else f"WHERE {extra_cond}"
                return (
                    "SELECT \n"
                    "    W.wgt_season AS CrushingSeason,\n"
                    "    ROUND(SUM(W.NetWeight), 2) AS TotalCaneCrushedTonnes\n"
                    "FROM dbo.mis_cms_weighment W\n"
                    f"{full_where}\n"
                    "GROUP BY W.wgt_season\n"
                    "ORDER BY CrushingSeason;"
                )

            # Shape E: Total Cane Crushing
            return (
                "SELECT \n"
                "    ROUND(SUM(W.NetWeight), 2) AS TotalCaneCrushedTonnes\n"
                "FROM dbo.mis_cms_weighment W"
                f"{where_str};"
            )

        # ---------------------------------------------------------------------
        # 2. Balance Area / Standing Crop (dbo.MIS_CMS_Registration)
        # ---------------------------------------------------------------------
        if metric == "balance_area":
            where_clauses = []

            # Unit filter
            unit = filters.get("unit")
            if isinstance(unit, str) and unit != "ALL":
                where_clauses.append(f"R.location_cd = '{unit}'")
            elif isinstance(unit, list) and len(unit) == 3:
                where_clauses.append("R.location_cd IN ('SNR', 'SGA', 'MOD')")

            # Division filter
            if filters.get("division"):
                where_clauses.append(f"R.division = '{filters['division']}'")

            # Standing crop condition on specified date or current date
            target_date = filters.get("date")
            if target_date:
                where_clauses.append(
                    f"(R.PlotOverDate = '1900-01-01' OR R.PlotOverDate IS NULL OR CAST(R.PlotOverDate AS DATE) > '{target_date}')"
                )
                where_clauses.append(
                    f"(R.RegisteredDate IS NULL OR CAST(R.RegisteredDate AS DATE) <= '{target_date}')"
                )
            else:
                where_clauses.append(
                    "(R.PlotOverDate = '1900-01-01' OR R.PlotOverDate IS NULL OR CAST(R.PlotOverDate AS DATE) > CAST(GETDATE() AS DATE))"
                )

            where_str = f"\nWHERE {' AND '.join(where_clauses)}" if where_clauses else ""

            if "division" in group_by:
                return (
                    "SELECT \n"
                    "    ISNULL(R.division, 'Unknown') AS Division,\n"
                    "    ROUND(SUM(R.Extent), 2) AS BalanceAreaAcres\n"
                    "FROM dbo.MIS_CMS_Registration R\n"
                    f"{where_str}\n"
                    "GROUP BY R.division\n"
                    "ORDER BY BalanceAreaAcres DESC;"
                )

            if "unit" in group_by:
                return (
                    "SELECT \n"
                    "    R.location_cd AS Unit,\n"
                    "    ROUND(SUM(R.Extent), 2) AS BalanceAreaAcres\n"
                    "FROM dbo.MIS_CMS_Registration R\n"
                    f"{where_str}\n"
                    "GROUP BY R.location_cd\n"
                    "ORDER BY R.location_cd;"
                )

            return (
                "SELECT \n"
                "    ROUND(SUM(R.Extent), 2) AS BalanceAreaAcres\n"
                "FROM dbo.MIS_CMS_Registration R"
                f"{where_str};"
            )

        # ---------------------------------------------------------------------
        # 3. Registered Farmers (dbo.MIS_CMS_Registration)
        # ---------------------------------------------------------------------
        if metric == "registered_farmers":
            where_clauses = []

            # Unit filter
            unit = filters.get("unit")
            if isinstance(unit, str) and unit != "ALL":
                where_clauses.append(f"R.location_cd = '{unit}'")
            elif isinstance(unit, list) and len(unit) == 3:
                where_clauses.append("R.location_cd IN ('SNR', 'SGA', 'MOD')")

            if filters.get("division"):
                where_clauses.append(f"R.division = '{filters['division']}'")

            if filters.get("season"):
                where_clauses.append(f"R.season = {filters['season']}")

            if filters.get("month"):
                where_clauses.append(f"MONTH(R.RegisteredDate) = {filters['month']}")

            where_str = f"\nWHERE {' AND '.join(where_clauses)}" if where_clauses else ""

            # Month-wise Registered Farmers
            if "month" in group_by:
                extra_cond = "R.RegisteredDate IS NOT NULL"
                full_where = f"WHERE {' AND '.join(where_clauses + [extra_cond])}" if where_clauses else f"WHERE {extra_cond}"
                return (
                    "SELECT \n"
                    "    DATENAME(month, R.RegisteredDate) AS RegistrationMonth,\n"
                    "    MONTH(R.RegisteredDate) AS MonthNumber,\n"
                    "    YEAR(R.RegisteredDate) AS RegistrationYear,\n"
                    "    COUNT(DISTINCT R.RyotM_UID) AS TotalRegisteredFarmers\n"
                    "FROM dbo.MIS_CMS_Registration R\n"
                    f"{full_where}\n"
                    "GROUP BY DATENAME(month, R.RegisteredDate), MONTH(R.RegisteredDate), YEAR(R.RegisteredDate)\n"
                    "ORDER BY RegistrationYear, MonthNumber;"
                )

            # Division-wise Registered Farmers
            if "division" in group_by:
                return (
                    "SELECT \n"
                    "    ISNULL(R.division, 'Unknown') AS Division,\n"
                    "    COUNT(DISTINCT R.RyotM_UID) AS TotalRegisteredFarmers\n"
                    "FROM dbo.MIS_CMS_Registration R\n"
                    f"{where_str}\n"
                    "GROUP BY R.division\n"
                    "ORDER BY TotalRegisteredFarmers DESC;"
                )

            # Unit-wise Registered Farmers
            if "unit" in group_by:
                return (
                    "SELECT \n"
                    "    R.location_cd AS Unit,\n"
                    "    COUNT(DISTINCT R.RyotM_UID) AS TotalRegisteredFarmers\n"
                    "FROM dbo.MIS_CMS_Registration R\n"
                    f"{where_str}\n"
                    "GROUP BY R.location_cd\n"
                    "ORDER BY R.location_cd;"
                )

            # Total Registered Farmers
            return (
                "SELECT \n"
                "    COUNT(DISTINCT R.RyotM_UID) AS TotalRegisteredFarmers\n"
                "FROM dbo.MIS_CMS_Registration R"
                f"{where_str};"
            )

        # ---------------------------------------------------------------------
        # 4. Registered Extent (dbo.MIS_CMS_Registration)
        # ---------------------------------------------------------------------
        if metric == "registered_extent":
            where_clauses = []
            unit = filters.get("unit")
            if isinstance(unit, str) and unit != "ALL":
                where_clauses.append(f"R.location_cd = '{unit}'")
            elif isinstance(unit, list) and len(unit) == 3:
                where_clauses.append("R.location_cd IN ('SNR', 'SGA', 'MOD')")

            if filters.get("division"):
                where_clauses.append(f"R.division = '{filters['division']}'")

            if filters.get("season"):
                where_clauses.append(f"R.season = {filters['season']}")

            where_str = f"\nWHERE {' AND '.join(where_clauses)}" if where_clauses else ""

            if "division" in group_by:
                return (
                    "SELECT \n"
                    "    ISNULL(R.division, 'Unknown') AS Division,\n"
                    "    ROUND(SUM(R.Extent), 2) AS TotalRegisteredExtentAcres\n"
                    "FROM dbo.MIS_CMS_Registration R\n"
                    f"{where_str}\n"
                    "GROUP BY R.division\n"
                    "ORDER BY TotalRegisteredExtentAcres DESC;"
                )

            if "unit" in group_by:
                return (
                    "SELECT \n"
                    "    R.location_cd AS Unit,\n"
                    "    ROUND(SUM(R.Extent), 2) AS TotalRegisteredExtentAcres\n"
                    "FROM dbo.MIS_CMS_Registration R\n"
                    f"{where_str}\n"
                    "GROUP BY R.location_cd\n"
                    "ORDER BY R.location_cd;"
                )

            return (
                "SELECT \n"
                "    ROUND(SUM(R.Extent), 2) AS TotalRegisteredExtentAcres\n"
                "FROM dbo.MIS_CMS_Registration R"
                f"{where_str};"
            )

        # ---------------------------------------------------------------------
        # 5. Active Farmers (dbo.MIS_CMS_FARMER_COUNT_DATA1)
        # ---------------------------------------------------------------------
        if metric in ["active_farmers", "closing_area"]:
            where_clauses = [
                "F.rep_date = (SELECT MAX(rep_date) FROM dbo.MIS_CMS_FARMER_COUNT_DATA1)"
            ]
            unit = filters.get("unit")
            if isinstance(unit, str) and unit != "ALL":
                where_clauses.append(f"F.location_cd = '{unit}'")

            where_str = f"\nWHERE {' AND '.join(where_clauses)}"

            if "division" in group_by:
                return (
                    "SELECT \n"
                    "    F.divname AS Division,\n"
                    "    ROUND(SUM(F.closing_extent), 2) AS TotalClosingExtentAcres\n"
                    "FROM dbo.MIS_CMS_FARMER_COUNT_DATA1 F\n"
                    f"{where_str}\n"
                    "GROUP BY F.divname\n"
                    "ORDER BY TotalClosingExtentAcres DESC;"
                )

            if "unit" in group_by:
                return (
                    "SELECT \n"
                    "    F.location_cd AS Unit,\n"
                    "    SUM(F.closing_nos) AS TotalActiveFarmers,\n"
                    "    ROUND(SUM(F.closing_extent), 2) AS TotalClosingExtentAcres\n"
                    "FROM dbo.MIS_CMS_FARMER_COUNT_DATA1 F\n"
                    f"{where_str}\n"
                    "GROUP BY F.location_cd\n"
                    "ORDER BY F.location_cd;"
                )

            return (
                "SELECT \n"
                "    SUM(F.closing_nos) AS TotalActiveFarmers,\n"
                "    ROUND(SUM(F.closing_extent), 2) AS TotalClosingExtentAcres\n"
                "FROM dbo.MIS_CMS_FARMER_COUNT_DATA1 F"
                f"{where_str};"
            )

        # ---------------------------------------------------------------------
        # 6. Ryots by Holding Category & Drip Facility (dbo.MIS_CMS_Registration)
        # ---------------------------------------------------------------------
        if metric == "ryots_drip":
            where_clauses = []
            q_lower = (analysis.contextualized_question or "").lower()

            # Drip filter
            if any(w in q_lower for w in ["without drip", "no drip", "non-drip", "non drip"]):
                where_clauses.append("(R.Dripflag = 0 OR R.Dripflag IS NULL)")
                drip_alias = "WithoutDrip"
            else:
                where_clauses.append("R.Dripflag = 1")
                drip_alias = "WithDrip"

            # Season filter
            if filters.get("season"):
                where_clauses.append(f"R.season = {filters['season']}")
            else:
                where_clauses.append("R.season = (SELECT MAX(season) FROM dbo.MIS_CMS_Registration)")

            # Unit filter
            unit = filters.get("unit")
            if isinstance(unit, str) and unit != "ALL":
                where_clauses.append(f"R.location_cd = '{unit}'")
            elif isinstance(unit, list) and len(unit) == 3:
                where_clauses.append("R.location_cd IN ('SNR', 'SGA', 'MOD')")

            # Division filter
            if filters.get("division"):
                where_clauses.append(f"R.division = '{filters['division']}'")

            # Holding category
            if any(w in q_lower for w in ["large ryot", "large ryots", "large"]):
                having_clause = "HAVING SUM(R.Extent) > 5"
                cat_alias = "LargeRyots"
            elif any(w in q_lower for w in ["small ryot", "small ryots", "small"]):
                having_clause = "HAVING SUM(R.Extent) < 2.5"
                cat_alias = "SmallRyots"
            elif any(w in q_lower for w in ["medium ryot", "medium ryots", "medium"]):
                having_clause = "HAVING SUM(R.Extent) >= 2.5 AND SUM(R.Extent) <= 5"
                cat_alias = "MediumRyots"
            else:
                having_clause = ""
                cat_alias = "Ryots"

            where_str = f"\n    WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
            having_str = f"\n    {having_clause}" if having_clause else ""
            alias = f"{cat_alias}{drip_alias}"

            return (
                f"SELECT COUNT(*) AS {alias}\n"
                f"FROM (\n"
                f"    SELECT R.RyotM_UID, SUM(R.Extent) AS TotalExtent\n"
                f"    FROM dbo.MIS_CMS_Registration R{where_str}\n"
                f"    GROUP BY R.RyotM_UID{having_str}\n"
                f") AS Sub;"
            )

        return None


# Global singleton instance
question_analysis_service = QuestionAnalysisService()
