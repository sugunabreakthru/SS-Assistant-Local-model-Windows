"""
Query Normalization Layer for Sakthi Sugars AI Assistant.
========================================================
Converts varied user phrasings, synonym verbs, and no-verb questions
into a structured, canonical business intent representation.
Distinguishes Financial Year (Apr-Mar), Season (Oct-Sep), and Calendar Year.
"""

from datetime import datetime
import os
import re
from typing import Any, Optional
import yaml

logger = logging = __import__("logging").getLogger(__name__)

# Base path for configuration
CONFIG_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "config"))


def _load_yaml(filename: str) -> dict[str, Any]:
    path = os.path.join(CONFIG_DIR, filename)
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        except Exception as e:
            logger.warning(f"Failed to load yaml config {filename}: {e}")
    return {}


class QueryNormalizer:
    """
    Deterministic Query Normalizer that standardizes vocabulary,
    detects intent, extracts dimensions/filters, and handles no-verb queries.
    """

    def __init__(self):
        self.synonyms_cfg = _load_yaml("synonyms.yaml")
        self.patterns_cfg = _load_yaml("intent_patterns.yaml")
        self.vocab_cfg = _load_yaml("business_vocabulary.yaml")

    def normalize(self, question: str) -> dict[str, Any]:
        """
        Normalizes natural language question into canonical query attributes.
        Returns:
            {
                "original_question": str,
                "normalized_question": str,
                "action": str,         # RETRIEVE, COMPARE, RANK, EXPLAIN
                "intent": str,         # CANE_CRUSHING, YIELD, REGISTRATION, etc.
                "metric": str,         # CANE_CRUSHING, AVERAGE_YIELD, etc.
                "dimensions": list,    # ["DIVISION", "SEASON", etc.]
                "filters": dict,       # {"season": 2025, "unit": "SNR", ...}
                "period_type": str,    # "financial_year", "season", "calendar_year", "date", "month", None
                "raw_period": str|int|None,
                "is_no_verb": bool,
            }
        """
        
        q_raw = question.strip()
        q_clean = re.sub(r"\s+", " ", q_raw)
        q_lower = q_clean.lower().rstrip("?!.")

        # 1. Check for Comparison Keywords
        action = "RETRIEVE"
        comp_syns = self.synonyms_cfg.get("comparison_keywords", {}).get("synonyms", [])
        if any(re.search(rf"\b{re.escape(k)}\b", q_lower) for k in comp_syns):
            action = "COMPARE"

        # 2. Extract Period Details (Distinguish FY, Season, CY, Date, Month)
        period_info = self._extract_period_info(q_clean, q_lower)

        # 3. Extract Dimensions (Division, Section, Unit, Variety, Crop Type, Month, Season)
        dimensions = self._extract_dimensions(q_lower)

        # 4. Extract Entities / Specific Filters (Unit code, Division name, Farmer No, Variety)
        filters = self._extract_entities_and_filters(q_clean, q_lower, period_info)

        # 5. Check No-Verb Rules First
        no_verb_match = self._check_no_verb_patterns(q_lower, period_info)
        if no_verb_match:
            intent = no_verb_match["intent"]
            metric = no_verb_match["metric"]
            action = no_verb_match.get("action", action)
            if "dimensions" in no_verb_match:
                dimensions = list(set(dimensions + no_verb_match["dimensions"]))
            norm_q = no_verb_match["normalized_question"]
            return {
                "original_question": q_raw,
                "normalized_question": norm_q,
                "action": action,
                "intent": intent,
                "metric": metric,
                "dimensions": sorted(dimensions),
                "filters": filters,
                "period_type": period_info.get("period_type"),
                "raw_period": period_info.get("raw_period"),
                "is_no_verb": True,
            }

        # 6. Detect Intent & Primary Metric from Synonyms & Patterns
        intent, metric = self._detect_intent_and_metric(q_lower)

        # 7. Normalize Action Verbs (Strip lead-in verbs like "give me", "show", "get", "tell me")
        clean_intent_text = self._strip_retrieval_verbs(q_lower)

        # 8. Build Canonical Normalized Question
        norm_q = self._build_canonical_question(
            action=action,
            metric=metric,
            intent=intent,
            dimensions=dimensions,
            filters=filters,
            period_info=period_info,
            fallback_text=q_clean,
        )

        return {
            "original_question": q_raw,
            "normalized_question": norm_q,
            "action": action,
            "intent": intent,
            "metric": metric,
            "dimensions": sorted(dimensions),
            "filters": filters,
            "period_type": period_info.get("period_type"),
            "raw_period": period_info.get("raw_period"),
            "is_no_verb": False,
        }

    def _extract_period_info(self, text_orig: str, text_lower: str) -> dict[str, Any]:
        """
        Distinguishes between:
        - Financial Year: April to March (e.g. FY 2025, 2024-25, financial year 2025)
        - Season: October to September (e.g. Season 2025, crushing season 2025)
        - Calendar Year: (e.g. year 2025, in 2025)
        - Exact Date: (e.g. 2025-06-15, 10/09/2026, selected date)
        - Month: (e.g. June 2025, November)
        """
        info: dict[str, Any] = {
            "period_type": None,
            "raw_period": None,
            "year": None,
            "season": None,
            "financial_year": None,
            "date": None,
            "month": None,
        }

        # Exact Date match: YYYY-MM-DD or DD/MM/YYYY
        iso_m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text_orig)
        if iso_m:
            info["period_type"] = "date"
            info["raw_period"] = iso_m.group(0)
            info["date"] = iso_m.group(0)
            info["year"] = int(iso_m.group(1))
            return info

        dmy_m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b", text_orig)
        if dmy_m:
            d, m, y = dmy_m.groups()
            iso_fmt = f"{y}-{int(m):02d}-{int(d):02d}"
            info["period_type"] = "date"
            info["raw_period"] = iso_fmt
            info["date"] = iso_fmt
            info["year"] = int(y)
            return info

        if "selected date" in text_lower:
            info["period_type"] = "date"
            info["raw_period"] = "selected_date"
            return info

        # Financial Year match: "FY 2025", "FY 2024-25", "2024-2025", "2024-25"
        fy_m = re.search(r"\b(?:fy|financial\s+year)\s*[-:]?\s*(\d{4})(?:[-–](\d{2,4}))?\b", text_lower)
        if fy_m:
            y1 = int(fy_m.group(1))
            y2_str = fy_m.group(2)
            fy_code = f"{y1}-{y2_str}" if y2_str else f"{y1}-{str(y1+1)[2:]}"
            info["period_type"] = "financial_year"
            info["raw_period"] = fy_code
            info["financial_year"] = fy_code
            info["year"] = y1
            return info

        range_fy = re.search(r"\b(20\d{2})[-–](\d{2,4})\b", text_lower)
        if range_fy:
            y1 = int(range_fy.group(1))
            y2_str = range_fy.group(2)
            fy_code = f"{y1}-{y2_str}"
            info["period_type"] = "financial_year"
            info["raw_period"] = fy_code
            info["financial_year"] = fy_code
            info["year"] = y1
            return info

        # Season match: "season 2025", "2025 season"
        season_m = re.search(r"\bseason\s*(\d{4})\b|\b(\d{4})\s+season\b", text_lower)
        if season_m:
            s_val = int(season_m.group(1) or season_m.group(2))
            info["period_type"] = "season"
            info["raw_period"] = s_val
            info["season"] = s_val
            info["year"] = s_val
            return info

        # Month match: e.g. "June 2025", "in June", "Nov 2024"
        months_pat = r"\b(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b"
        mo_m = re.search(months_pat, text_lower)
        yr_m = re.search(r"\b(19\d{2}|20\d{2})\b", text_lower)
        if mo_m:
            mo_str = mo_m.group(1)
            info["period_type"] = "month"
            info["month"] = mo_str
            if yr_m:
                y_val = int(yr_m.group(1))
                info["year"] = y_val
                info["raw_period"] = f"{mo_str.title()} {y_val}"
            else:
                info["raw_period"] = mo_str.title()
            return info

        # Check for multiple years (comparison / range): e.g. "for 2025 and 2023", "2024 vs 2025", "from 2023 to 2025"
        all_yrs = [int(y) for y in re.findall(r"\b(19\d{2}|20\d{2})\b", text_lower)]
        if len(all_yrs) >= 2:
            unique_yrs = sorted(list(dict.fromkeys(all_yrs)))
            if any(w in text_lower for w in ["to", "through", "until"]) and not any(w in text_lower for w in ["compare", "vs", "versus"]):
                info["period_type"] = "year_range"
                info["year_range"] = (min(unique_yrs), max(unique_yrs))
                info["raw_period"] = f"{min(unique_yrs)} to {max(unique_yrs)}"
                return info
            else:
                info["period_type"] = "year_comparison"
                info["years"] = unique_yrs
                info["raw_period"] = " and ".join(str(y) for y in unique_yrs)
                return info

        # Bare Year match: e.g. "for 2025", "in 2024", "2025"
        if yr_m:
            y_val = int(yr_m.group(1))
            # Determine if contextualised as season or calendar year
            info["year"] = y_val
            info["raw_period"] = y_val
            # In Sakthi Sugars operational reporting, single years default to operational season / calendar year
            info["period_type"] = "calendar_year"
            if y_val > 2026:
                info["is_future"] = True
            return info

        # Futuristic / Forecasting keywords
        fut_m = re.search(r"\b(future|futuristic|forecast|forecasting|predict|prediction|predictive|upcoming|next year|next season)\b", text_lower)
        if fut_m:
            info["is_future"] = True
            if not info.get("period_type"):
                info["period_type"] = "future"
                info["raw_period"] = fut_m.group(0)
            return info

        return info

    def _extract_dimensions(self, text_lower: str) -> list[str]:
        """
        Extract grouping dimensions from query text.
        """
        dims = set()
        dim_cfg = self.synonyms_cfg.get("dimension_synonyms", {})
        for dim_name, dim_data in dim_cfg.items():
            syns = dim_data.get("synonyms", [])
            for syn in syns:
                if re.search(rf"\b{re.escape(syn)}\b", text_lower):
                    dims.add(dim_name)
                    break

        # Disambiguate UNIT dimension:
        # If user explicitly asks for a combined company-wide total across all units,
        # do NOT group by UNIT unless unit-wise breakdown / comparison is also requested.
        if "UNIT" in dims:
            is_combined_total = any(k in text_lower for k in [
                "total crushing across all units", "total crushing across",
                "total cane supplied across all units", "total cane supplied across",
                "total cane crushing across", "overall crushing", "total crushing",
                "total across all factories", "total for the entire company",
                "combined total", "overall cane supply", "overall supply"
            ]) or (
                any(k in text_lower for k in ["total", "sum", "combined", "overall"]) and
                any(k in text_lower for k in ["across all units", "across all factories", "all units", "all factories", "entire company"])
            )
            is_explicit_unitwise = any(k in text_lower for k in [
                "unit-wise", "unitwise", "by unit", "each unit", "every unit",
                "compare", "comparison", "breakdown", "separately", "all units'", "all factories'"
            ])
            if is_combined_total and not is_explicit_unitwise:
                dims.discard("UNIT")

        return list(dims)

    def _extract_entities_and_filters(
        self,
        text_orig: str,
        text_lower: str,
        period_info: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Extract specific entity values (unit, division, variety, period).
        """
        filters: dict[str, Any] = {}

        # Period filters
        if period_info.get("year"):
            filters["year"] = period_info["year"]
        if period_info.get("season"):
            filters["season"] = period_info["season"]
        if period_info.get("financial_year"):
            filters["financial_year"] = period_info["financial_year"]
        if period_info.get("date"):
            filters["date"] = period_info["date"]
        if period_info.get("month"):
            filters["month"] = period_info["month"]

        # Unit filters
        all_units_patterns = [
            "all units", "all factories", "all factories'", "all units'", "across all units", "across all factories", "across factories",
            "overall", "combined units", "company-wide", "company wide", "total for the entire company",
            "entire company", "all 3 units", "3 units", "three units", "the three units", "the 3 units",
            "unit-wise", "unit wise", "unitwise", "factory-wise", "factory wise",
            "unit-wise comparison across all units", "across units"
        ]
        is_all_units = any(re.search(rf"\b{re.escape(k)}\b", text_lower) for k in all_units_patterns)

        # Detect explicitly mentioned individual units
        found_units = []
        if re.search(r"\b(unit\s*1|sakthinagar|snr)\b", text_lower) and "unit 4" not in text_lower:
            found_units.append("SNR")
        if re.search(r"\b(unit\s*2|sivaganga|sga)\b", text_lower):
            found_units.append("SGA")
        if re.search(r"\b(unit\s*4|unit\s*3|modakurichi|mod)\b", text_lower) and not re.search(r"\b(3\s+units|all\s+3\s+units|the\s+three\s+units)\b", text_lower):
            found_units.append("MOD")

        if is_all_units or len(found_units) == 3:
            filters["unit"] = ["SNR", "SGA", "MOD"]
        elif len(found_units) >= 2:
            filters["unit"] = found_units
        elif len(found_units) == 1:
            filters["unit"] = found_units[0]

        # Division filter
        div_list = [
            "SAKTHINAGAR", "BHAVANI", "ANTHIYUR", "SATHYAMANGALAM",
            "MODAKURICHI", "SIVAGANGA", "P.PUGUR", "GOBICHETTIPALAYAM",
            "KAVINDAPADI", "DHARAPURAM", "PERUNDURAI", "UR - DIVISION"
        ]
        for div in div_list:
            if re.search(rf"\b{re.escape(div.lower())}\b", text_lower):
                filters["division"] = div
                break

        # Farmer / Ryot No (4 to 6 digit integer)
        farmer_m = re.search(r"\b(?:farmer|ryot|grower)\s*(?:no|number|#)?\s*[:=]?\s*(\d{4,6})\b", text_lower)
        if farmer_m:
            filters["farmer_no"] = farmer_m.group(1)

        # Variety filter
        var_list = ["86032", "13339", "09356", "11015", "212", "00683", "83R23", "00707", "COC24", "COC71"]
        for v in var_list:
            if re.search(rf"\b{re.escape(v.lower())}\b", text_lower):
                filters["variety"] = v
                break

        # Farmer / Ryot holding category
        if any(w in text_lower for w in ["large ryot", "large ryots", "large farmer", "large farmers"]):
            filters["holding_category"] = "LARGE"
        elif any(w in text_lower for w in ["medium ryot", "medium ryots", "medium farmer", "medium farmers"]):
            filters["holding_category"] = "MEDIUM"
        elif any(w in text_lower for w in ["small ryot", "small ryots", "small farmer", "small farmers"]):
            filters["holding_category"] = "SMALL"

        # Irrigation facility filter
        if "drip" in text_lower:
            filters["irrigation"] = "DRIP"

        return filters

    def _check_no_verb_patterns(
        self,
        text_lower: str,
        period_info: dict[str, Any],
    ) -> Optional[dict[str, Any]]:
        """
        Matches questions without verbs e.g. "Cane crushing 2025", "2025 division wise yield".
        """
        no_verb_rules = self.patterns_cfg.get("no_verb_rules", [])
        for rule in no_verb_rules:
            pat = rule.get("pattern", "")
            m = re.match(pat, text_lower)
            if m:
                intent = rule["intent"]
                metric = rule["metric"]
                action = rule.get("action", "RETRIEVE")
                dims = rule.get("dimensions", [])
                template = rule.get("normalized_template", "")
                
                # Format template with regex groups if present
                if m.groups():
                    yr_val = m.group(1)
                    norm_q = template.replace("{year}", yr_val)
                else:
                    norm_q = template
                
                return {
                    "intent": intent,
                    "metric": metric,
                    "action": action,
                    "dimensions": dims,
                    "normalized_question": norm_q,
                }

        # Generalized No-Verb Heuristic:
        # e.g., "<metric> <year>" without any verb
        if period_info.get("year") and not any(w in text_lower for w in ["show", "give", "provide", "what", "how", "list", "fetch"]):
            # Check if it has cane crushing / yield / farmer count / rainfall
            if "crushing" in text_lower or "crushed" in text_lower:
                return {
                    "intent": "CANE_CRUSHING",
                    "metric": "CANE_CRUSHING",
                    "action": "RETRIEVE",
                    "dimensions": ["SEASON"] if "season" in text_lower else [],
                    "normalized_question": f"Show total cane crushing for {period_info['year']}",
                }
            if "yield" in text_lower:
                return {
                    "intent": "YIELD",
                    "metric": "AVERAGE_YIELD",
                    "action": "RETRIEVE",
                    "dimensions": ["DIVISION"] if "division" in text_lower else [],
                    "normalized_question": f"Show average yield for {period_info['year']}",
                }
            if "farmer" in text_lower or "ryot" in text_lower:
                return {
                    "intent": "FARMER_COUNT",
                    "metric": "FARMER_COUNT",
                    "action": "RETRIEVE",
                    "dimensions": [],
                    "normalized_question": f"Show farmer count for {period_info['year']}",
                }

        return None

    def _detect_intent_and_metric(self, text_lower: str) -> tuple[str, str]:
        """
        Deterministic intent and metric detection using synonyms and pattern rules.
        """
        # 0. Ryots & Drip Irrigation / Holding Classification
        if any(w in text_lower for w in ["drip", "dripflag", "drip facility", "drip irrigation"]):
            if any(w in text_lower for w in ["without", "no drip", "not have drip", "do not have"]):
                return "RYOTS_DRIP", "LARGE_RYOTS_WITHOUT_DRIP"
            return "RYOTS_DRIP", "LARGE_RYOTS_WITH_DRIP"

        if any(w in text_lower for w in ["large ryot", "large ryots", "large farmer", "large farmers"]):
            if any(w in text_lower for w in ["without", "no drip", "not have drip", "do not have"]):
                return "RYOTS_DRIP", "LARGE_RYOTS_WITHOUT_DRIP"
            return "RYOTS_DRIP", "LARGE_RYOTS_WITH_DRIP"

        # 1. Sugar Recovery Rate
        if "recovery" in text_lower:
            return "SUGAR_RECOVERY_RATE", "SUGAR_RECOVERY_RATE"

        # 1B. Percentage Variations & Distribution Intents
        has_pct_term = any(w in text_lower for w in ["percentage", "percent", "%", "pct", "proportion"])
        if has_pct_term:
            if any(w in text_lower for w in ["drip", "irrigation"]):
                return "RYOTS_DRIP", "LARGE_RYOTS_WITH_DRIP"
            if any(w in text_lower for w in ["variety", "registered", "registration", "extent", "crop type", "ratoon"]):
                return "REGISTRATION", "REGISTERED_EXTENT"
            if any(w in text_lower for w in ["crush", "crushing", "crushed", "supply", "weighment"]):
                return "CANE_CRUSHING", "CANE_CRUSHING"
            if any(w in text_lower for w in ["yield"]):
                return "YIELD", "AVERAGE_YIELD"
            if any(w in text_lower for w in ["farmer", "ryot"]):
                return "FARMER_COUNT", "FARMER_COUNT"

        # 2. Yield
        if any(w in text_lower for w in ["yield", "tonnes per acre", "t/acre"]):
            return "YIELD", "AVERAGE_YIELD"

        # 3. Balance Area
        if any(w in text_lower for w in ["balance area", "standing crop", "unharvested", "bal_extent"]):
            return "BALANCE_AREA", "BALANCE_AREA"

        # 4. Farmer Count / Stats
        if any(w in text_lower for w in [
            "closing area", "closing extent", "farmer count", "ryot count",
            "active farmers", "number of farmers", "number of ryots",
            "farmers in numbers", "ryots in numbers", "how many farmers", "how many ryots"
        ]):
            return "FARMER_COUNT", "FARMER_COUNT"

        # 5. Cane Supply
        if any(w in text_lower for w in ["cane supply", "cane supplied", "supply channel", "registered supply", "broker supply"]):
            return "CANE_SUPPLY", "CANE_SUPPLY"

        # 6. Cane Crushing / Weighment / Performance
        if any(w in text_lower for w in [
            "crush", "crushing", "crushed", "weighment", "net weight", "tonnes of cane", "tonnage",
            "performance", "factory performance", "unit performance", "overall performance",
            "total across all factories", "across all factories"
        ]):
            return "CANE_CRUSHING", "CANE_CRUSHING"

        # 6B. Farmer History
        if any(w in text_lower for w in ["farmer history", "ryot history", "plot history", "supply history"]):
            return "FARMER_HISTORY", "FARMER_HISTORY"

        # 7. Registration / Extent
        if any(w in text_lower for w in ["registered", "registration", "acreage", "extent", "planted area"]):
            return "REGISTRATION", "REGISTERED_EXTENT"

        # 8. Rainfall
        if any(w in text_lower for w in ["rain", "rainfall", "precipitation"]):
            return "RAINFALL", "RAINFALL"

        # 9. Target vs Achievement
        if any(w in text_lower for w in ["target vs", "achievement", "target"]):
            return "TARGET_ACHIEVEMENT", "TARGET_ACHIEVEMENT"

        # Default fallback
        return "GENERAL_BUSINESS", "BUSINESS_METRIC"

    def _strip_retrieval_verbs(self, text_lower: str) -> str:
        """
        Strips lead-in retrieval verbs to leave core topic text.
        """
        lead_verbs = [
            r"^give\s+me\s+", r"^give\s+", r"^get\s+me\s+", r"^get\s+",
            r"^provide\s+me\s+", r"^provide\s+", r"^show\s+me\s+", r"^show\s+",
            r"^list\s+out\s+", r"^list\s+", r"^fetch\s+me\s+", r"^fetch\s+",
            r"^retrieve\s+", r"^display\s+", r"^tell\s+me\s+", r"^tell\s+",
            r"^i\s+need\s+", r"^need\s+", r"^find\s+",
            r"^what\s+is\s+the\s+", r"^what\s+is\s+", r"^what\s+was\s+the\s+", r"^what\s+was\s+",
            r"^what\s+are\s+the\s+", r"^what\s+are\s+", r"^how\s+much\s+is\s+", r"^how\s+much\s+",
            r"^how\s+many\s+", r"^can\s+you\s+(show|give|provide)\s+", r"^please\s+(show|give|provide)\s+",
        ]
        res = text_lower
        for pat in lead_verbs:
            res = re.sub(pat, "", res).strip()
        return res

    def _build_canonical_question(
        self,
        action: str,
        metric: str,
        intent: str,
        dimensions: list[str],
        filters: dict[str, Any],
        period_info: dict[str, Any],
        fallback_text: str,
    ) -> str:
        """
        Builds a canonical question string.
        e.g. 'Show average yield grouped by division for FY 2025'
        """
        action_verb = "Compare" if action == "COMPARE" else "Show"

        metric_name = metric.replace("_", " ").lower()
        if metric == "CANE_CRUSHING":
            metric_name = "cane crushing"
        elif metric == "AVERAGE_YIELD":
            metric_name = "average yield"
        elif metric == "REGISTERED_EXTENT":
            metric_name = "registered extent"
        elif metric == "FARMER_COUNT":
            metric_name = "farmer count"
        elif metric == "LARGE_RYOTS_WITH_DRIP":
            metric_name = "large ryots with drip facility"
        elif metric == "LARGE_RYOTS_WITHOUT_DRIP":
            metric_name = "large ryots without drip facility"

        dim_part = ""
        if dimensions:
            dim_names = [d.replace("_", " ").lower() for d in dimensions]
            dim_part = f" grouped by {', '.join(dim_names)}"

        filter_parts = []
        if period_info.get("years"):
            filter_parts.append(f"between {' and '.join(str(y) for y in period_info['years'])}")
        elif period_info.get("year_range"):
            y1, y2 = period_info['year_range']
            filter_parts.append(f"from {y1} to {y2}")
        elif period_info.get("financial_year"):
            filter_parts.append(f"for FY {period_info['financial_year']}")
        elif period_info.get("season"):
            filter_parts.append(f"for season {period_info['season']}")
        elif period_info.get("year"):
            filter_parts.append(f"for {period_info['year']}")
        elif period_info.get("date"):
            filter_parts.append(f"for date {period_info['date']}")
        elif period_info.get("month"):
            filter_parts.append(f"for {period_info['month']}")

        if filters.get("unit"):
            if isinstance(filters["unit"], list):
                if len(filters["unit"]) == 3:
                    filter_parts.append("across all units (SNR, SGA, MOD)")
                else:
                    filter_parts.append(f"in {', '.join(filters['unit'])}")
            else:
                filter_parts.append(f"in {filters['unit']}")
        if filters.get("division"):
            filter_parts.append(f"in division {filters['division']}")

        period_part = (" " + " ".join(filter_parts)) if filter_parts else ""

        canonical = f"{action_verb} {metric_name}{dim_part}{period_part}".strip()
        return canonical if len(canonical) > 8 else fallback_text


# Default singleton instance
query_normalizer = QueryNormalizer()
