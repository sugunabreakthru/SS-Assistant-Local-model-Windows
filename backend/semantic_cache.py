"""
PostgreSQL-Based Semantic Caching Service for Sakthi Sugars AI Assistant.

Provides:
- Question normalization tailored to Sakthi Sugars operational terminology
  (units, divisions, financial years, seasonal years, cane crushing, registration, yield, etc.)
- Lightweight local semantic embeddings via Ollama (`bge-m3:latest`) or optional
  local `sentence-transformers` without invoking Qwen3.5-9B
- PostgreSQL persistence in a dedicated `semantic_cache` table (preserving all existing
  chat history tables untouched), automatically supporting `pgvector` HNSW cosine search
  when installed or native PostgreSQL `DOUBLE PRECISION[]` cosine similarity otherwise
- Strict 7-point cache validation (intent, unit/division, FY/season/year, date range,
  filters/aggregations/grouping/limit, relevant SQL table/business logic, freshness/TTL)
- Configurable category-based TTL expiration and targeted cache invalidation
- Privacy-safe structured HIT/MISS latency logging
- Graceful fallback whenever PostgreSQL or the embedding service is unavailable
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import logging
import math
import os
from pathlib import Path
import re
import time
from typing import Any
import urllib.error
import urllib.request
import uuid

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.engine import Engine

# Ensure backend .env is loaded if imported standalone
_BACKEND_DIR = Path(__file__).resolve().parent
_ENV_PATH = _BACKEND_DIR / ".env"
if _ENV_PATH.exists():
    load_dotenv(_ENV_PATH, override=False)

logger = logging.getLogger("sakthi_ai.semantic_cache")


# ============================================================================
# CONFIGURATION
# ============================================================================

def _env_bool(name: str, default: bool = True) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw.strip())
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


@dataclass
class SemanticCacheConfig:
    enabled: bool = True
    schema: str = ""
    embedding_provider: str = "ollama"  # "ollama" or "sentence_transformers"
    embedding_model: str = "bge-m3:latest"
    ollama_base_url: str = "http://172.16.12.50:11434"
    embedding_timeout_seconds: float = 5.0
    similarity_threshold: float = 0.86
    top_k_candidates: int = 15
    max_scan_candidates: int = 500
    max_cached_result_rows: int = 2000
    # Configurable TTL policies (seconds)
    ttl_historical_seconds: int = 86400        # 24 hours
    ttl_current_crushing_seconds: int = 300    # 5 minutes
    ttl_current_registration_seconds: int = 900  # 15 minutes
    ttl_summary_seconds: int = 3600            # 1 hour
    ttl_default_seconds: int = 3600            # 1 hour

    @classmethod
    def from_env(cls) -> "SemanticCacheConfig":
        ollama_url = (
            os.getenv("SEMANTIC_CACHE_OLLAMA_URL")
            or os.getenv("OLLAMA_BASE_URL")
            or "http://172.16.12.50:11434"
        ).strip().strip('"').strip("'").rstrip("/")
        return cls(
            enabled=_env_bool("SEMANTIC_CACHE_ENABLED", True),
            schema=(os.getenv("SEMANTIC_CACHE_SCHEMA") or "").strip(),
            embedding_provider=(
                os.getenv("SEMANTIC_CACHE_EMBEDDING_PROVIDER", "ollama")
            ).strip().lower(),
            embedding_model=(
                os.getenv("SEMANTIC_CACHE_EMBEDDING_MODEL", "bge-m3:latest")
            ).strip().strip('"').strip("'"),
            ollama_base_url=ollama_url,
            embedding_timeout_seconds=_env_float("SEMANTIC_CACHE_EMBEDDING_TIMEOUT", 5.0),
            similarity_threshold=_env_float("SEMANTIC_CACHE_SIMILARITY_THRESHOLD", 0.86),
            top_k_candidates=_env_int("SEMANTIC_CACHE_TOP_K", 15),
            max_scan_candidates=_env_int("SEMANTIC_CACHE_MAX_SCAN_CANDIDATES", 500),
            max_cached_result_rows=_env_int("SEMANTIC_CACHE_MAX_RESULT_ROWS", 2000),
            ttl_historical_seconds=_env_int("SEMANTIC_CACHE_TTL_HISTORICAL_SECONDS", 86400),
            ttl_current_crushing_seconds=_env_int("SEMANTIC_CACHE_TTL_CURRENT_CRUSHING_SECONDS", 300),
            ttl_current_registration_seconds=_env_int("SEMANTIC_CACHE_TTL_CURRENT_REGISTRATION_SECONDS", 900),
            ttl_summary_seconds=_env_int("SEMANTIC_CACHE_TTL_SUMMARY_SECONDS", 3600),
            ttl_default_seconds=_env_int("SEMANTIC_CACHE_TTL_DEFAULT_SECONDS", 3600),
        )


# ============================================================================
# SAKTHI SUGARS DOMAIN DICTIONARIES (DETERMINISTIC, 0 LLM CALLS)
# ============================================================================

# All 37 verified Sakthi Sugars divisions (longest names checked first)
KNOWN_DIVISIONS: tuple[str, ...] = tuple(
    sorted(
        [
            "AMMAPET", "ANTHIYUR", "ATHANI", "BHAVANI", "CHITTAR", "ERODE - U1",
            "GOBI (EAST)", "GOBI (WEST)", "KALLIPATTI", "KANJIKOIL", "KASIPALAYAM",
            "KAVINDAPADI", "NAMBIYUR", "P.K.PUDUR", "SAKTHINAGAR", "T.N.PALAYAM",
            "DEVAKOTTAI", "KALAYARKOIL", "KAMUTHI", "MANAMADURAI", "MATHAGUPATTI",
            "MILL SITE", "OKKUR", "PARAMAKUDI", "PUDUVAYAL", "SINGAMPUNARI",
            "SIVAGANGAI", "THIRUPPACHETHI", "THIRUPPUVANAM",
            "ARACHALUR NORTH", "ARACHALUR SOUTH", "AVALPOONDURAI", "CHENNIMALAI",
            "ERODE", "GANAPATHYPALAYAM", "MODAKURICHI", "MOLAPALAYAM",
        ],
        key=len,
        reverse=True,
    )
)

# Divisions whose name collides with a factory unit name
_UNIT_NAMED_DIVISIONS = {"SAKTHINAGAR", "SIVAGANGAI", "MODAKURICHI"}

# Canonical month names
_MONTH_ALIASES: dict[str, str] = {
    "january": "january", "jan": "january",
    "february": "february", "feb": "february",
    "march": "march", "mar": "march",
    "april": "april", "apr": "april",
    "may": "may",
    "june": "june", "jun": "june",
    "july": "july", "jul": "july",
    "august": "august", "aug": "august",
    "september": "september", "sep": "september", "sept": "september",
    "october": "october", "oct": "october",
    "november": "november", "nov": "november",
    "december": "december", "dec": "december",
}

_SIMPLE_GREETINGS = {
    "hi", "hello", "hey", "good morning", "good afternoon", "good evening",
    "who are you", "what can you do", "help", "hello, how are you",
    "hello how are you", "how are you", "thanks", "thank you",
}

_FOLLOWUP_START_PATTERNS = (
    r"^(?:what|how)\s+about\b",
    r"^and\s+(?:for|in|by|what|how|show|compare)\b",
    r"^now\s+(?:show|break|group|filter|compare|only)\b",
    r"^only\s+(?:for|in)?\s*",
    r"^compare\s+(?:that|it|this)\b",
    r"^break\s+(?:it|that|this)\s+down\b",
    r"^group\s+(?:it|that|this)\s+by\b",
    r"^filter\s+(?:it|that|this|by)\b",
    r"^same\s+(?:for|in)\b",
    r"^for\s+(?:the\s+)?(?:previous|last|next|same|this|that)\b",
    r"^by\s+(?:division|unit|month|season|section|village|variety)\b",
)

_FORCE_REFRESH_KEYWORDS = (
    "live data", "real-time", "real time", "realtime", "refresh cache",
    "bypass cache", "no cache", "fresh from db", "latest updated right now",
)

# Primary table inference per business intent
_INTENT_TABLES: dict[str, list[str]] = {
    "cane_crushing": ["dbo.mis_cms_weighment"],
    "farmer_registration_count": ["dbo.mis_cms_registration"],
    "active_farmer_count": ["dbo.mis_cms_farmer_count_data1"],
    "discontinued_farmer_count": ["dbo.mis_cms_farmer_count_data1"],
    "new_farmer_count": ["dbo.mis_cms_farmer_count_data1"],
    "farmer_list_or_history": ["dbo.mis_cms_plotwise_supply"],
    "registered_extent": ["dbo.mis_cms_registration"],
    "balance_area": ["dbo.mis_cms_registration"],
    "md_balance_review": ["dbo.mis_cms_md_registration_review"],
    "closing_area": ["dbo.mis_cms_farmer_count_data1"],
    "plotwise_yield": ["dbo.mis_cms_plotwise_supply"],
    "mechanized_harvesting": ["dbo.mis_cms_plotwise_supply"],
    "drip_irrigation": ["dbo.mis_cms_registration"],
    "crop_loans": ["dbo.mis_cms_registration"],
    "target_vs_achievement": ["dbo.mis_cms_target_data"],
    "rainfall_weather": ["dbo.mis_rainfall_data"],
    "setts_supply": ["dbo.mis_cms_setts_supply_receipt"],
    "cane_diversion": ["dbo.mis_cms_cane_divertion"],
    "plot_disposal_loss": ["dbo.mis_cms_plot_disposalextent"],
    "transport_logistics": ["dbo.mis_cms_weighment"],
    "division_directory": ["dbo.mis_cms_registration"],
    "sugar_recovery_rate": ["kb.historical_sugar_recovery_rate"],
    "ethanol_distillery": [],
    "power_cogen": [],
}

_HELPER_TABLES = {"dbo.trn_date_mst", "trn_date_mst"}

# Optional sentence-transformers lazy cache
_ST_MODEL_CACHE: dict[str, Any] = {}


# ============================================================================
# 1. QUESTION NORMALIZATION & CONTEXT-FOLLOWUP DETECTION
# ============================================================================

def _expand_two_digit_year(yr: str) -> int:
    val = int(yr)
    if val < 100:
        return 2000 + val
    return val


def _canonical_fy_pair(start_str: str, end_str: str | None = None) -> str:
    start_y = _expand_two_digit_year(start_str)
    if end_str:
        end_y = _expand_two_digit_year(end_str)
        if end_y < start_y:
            end_y = start_y + 1
    else:
        end_y = start_y + 1
    return f"{start_y}-{end_y}"


def is_simple_greeting(question: str) -> bool:
    if not question:
        return True
    cleaned = question.strip().lower().rstrip("!?., ")
    return cleaned in _SIMPLE_GREETINGS


def is_context_dependent_followup(question: str, has_prior_context: bool = False) -> bool:
    """
    Identify short or pronoun-dependent follow-ups (e.g. "What about SGA?",
    "Now by division", "Only Unit 1", "Compare that with 2024") that must resolve
    conversation context before cache lookup so stale parameters are never reused.
    """
    if not has_prior_context or not question:
        return False
    q = question.strip().lower()
    words = q.split()
    if len(words) <= 2:
        # Very short replies like "SGA", "2025", "All divisions", "Monthly"
        return True
    for pat in _FOLLOWUP_START_PATTERNS:
        if re.search(pat, q):
            return True
    # Pronouns referencing previous turn without naming a business metric
    has_pronoun = bool(re.search(r"\b(it|that|this|same|those|them|above)\b", q))
    has_metric = bool(
        re.search(
            r"\b(crush\w*|weighment|supply|supplied|farmer|ryot|grower|regist\w*|extent|acre\w*|yield|recovery|rain\w*|target|setts|diver\w*|perish\w*|disposal|balance|closing|drip|loan|harvester|mechaniz\w*|ethanol|power|cogen)\b",
            q,
        )
    )
    if has_pronoun and not has_metric:
        return True
    return False


def normalize_question(question: str) -> str:
    """
    Normalize a user question into a clean, canonical form suitable for both
    exact lookup and high-precision semantic embedding comparison while
    strictly preserving business entities, units, divisions, years, and metrics.
    """
    if not question or not isinstance(question, str):
        return ""

    text_val = question.strip().lower()
    # Normalize unicode dashes/quotes
    text_val = re.sub(r"[–—−]", "-", text_val)
    text_val = re.sub(r"[‘’]", "'", text_val)
    text_val = re.sub(r'[“”]', '"', text_val)

    # Strip trailing question/sentence punctuation
    text_val = text_val.strip(" ?!.;,")

    # Strip conversational lead-in phrases
    lead_in_pattern = (
        r"^(?:(?:please|kindly|can you please|could you please|can you|could you|would you)\s+)*"
        r"(?:tell me|what is the|what are the|what's the|what is|what are|"
        r"show me the|show me|show the|show|"
        r"give me the|give me|give the|give|"
        r"get me the|get me|get the|get|"
        r"find me the|find the|find|"
        r"display the|display|calculate the|calculate|provide the|provide|fetch the|fetch)\s+"
    )
    text_val = re.sub(lead_in_pattern, "", text_val).strip()

    # Normalize Financial Year formats -> "fy YYYY-YYYY"
    def _fy_repl(match: re.Match) -> str:
        pair = _canonical_fy_pair(match.group(1), match.group(2))
        return f"fy {pair}"

    text_val = re.sub(
        r"\b(?:financial[\s-]?year|f\.?y\.?)\s*[-:]?\s*(\d{2,4})(?:\s*[-/]\s*(\d{2,4}))?\b",
        _fy_repl,
        text_val,
    )

    # Normalize Seasonal Year formats -> "season YYYY-YYYY" or "season YYYY"
    def _season_range_repl(match: re.Match) -> str:
        pair = _canonical_fy_pair(match.group(1), match.group(2))
        return f"season {pair}"

    text_val = re.sub(
        r"\b(?:seasonal[\s-]?year|crushing[\s-]?season|sugarcane[\s-]?season|s\.?y\.?|season)\s*[-:]?\s*(\d{4})\s*[-/]\s*(\d{2,4})\b",
        _season_range_repl,
        text_val,
    )
    text_val = re.sub(
        r"\b(\d{4})\s*[-/]\s*(\d{2,4})\s+(?:seasonal[\s-]?year|crushing[\s-]?season|sugarcane[\s-]?season|season)\b",
        _season_range_repl,
        text_val,
    )
    text_val = re.sub(
        r"\b(\d{4})\s+(?:crushing[\s-]?season|sugarcane[\s-]?season|season)\b",
        r"season \1",
        text_val,
    )
    text_val = re.sub(
        r"\b(?:seasonal[\s-]?year|crushing[\s-]?season|sugarcane[\s-]?season|s\.?y\.?)\s*[-:]?\s*(\d{4})\b",
        r"season \1",
        text_val,
    )

    # Normalize "all 3 units" / "3 units" BEFORE unit aliases so "3 units" never maps to MOD
    text_val = re.sub(
        r"\b(?:all\s+)?(?:3|three)\s+units\b",
        "all units",
        text_val,
    )

    # Normalize factory unit names to canonical codes (preserving division mentions)
    text_val = re.sub(r"\b(?:unit[\s-]?1|u1)\b", "snr", text_val)
    text_val = re.sub(r"\b(?:unit[\s-]?2|u2)\b", "sga", text_val)
    text_val = re.sub(r"\b(?:unit[\s-]?4|u4|unit[\s-]?3|u3)\b", "mod", text_val)

    # Map Sakthinagar / Sivaganga / Modakurichi to unit codes when not explicitly tagged as division
    text_val = re.sub(
        r"(?<!division\s)\bsakthi\s*nagar\b(?!\s+division)",
        "snr",
        text_val,
    )
    text_val = re.sub(
        r"(?<!division\s)\bsivagangai?\b(?!\s+division)",
        "sga",
        text_val,
    )
    text_val = re.sub(
        r"(?<!division\s)\bmodakurichi\b(?!\s+division)",
        "mod",
        text_val,
    )

    # Normalize common Sakthi Sugars domain synonyms (carefully excluding "local crushing")
    text_val = re.sub(r"\bryots\b", "farmers", text_val)
    text_val = re.sub(r"\bryot\b", "farmer", text_val)
    text_val = re.sub(r"\bgrowers\b", "farmers", text_val)
    text_val = re.sub(r"\bgrower\b", "farmer", text_val)
    text_val = re.sub(r"\bmechanised\b", "mechanized", text_val)
    text_val = re.sub(r"\bqty\b", "quantity", text_val)

    # Crushing phrasing normalization (avoid touching "local crushing")
    text_val = re.sub(
        r"(?<!local\s)\b(?:cane\s+crushing\s+quantity|cane\s+crushed\s+quantity|crushing\s+quantity|crushed\s+quantity|cane\s+crushed|crushed\s+cane|cane\s+crushing|crushing)\b",
        "cane crushing",
        text_val,
    )
    text_val = re.sub(
        r"\b(?:farmers\s+registered|registered\s+farmers)\b",
        "registered farmers",
        text_val,
    )

    # Normalize temporal prepositions for consistency
    text_val = re.sub(r"\b(?:during|for\s+the|in\s+the)\b", "in", text_val)

    # Normalize punctuation (keep hyphens, slashes, comparison operators, %, numbers, dots in decimals/names)
    text_val = re.sub(r"[,;:?]+", " ", text_val)
    text_val = re.sub(r"\s+", " ", text_val).strip()

    return text_val


# ============================================================================
# 2. DETERMINISTIC INTENT, ENTITY & DATA-SCOPE EXTRACTION
# ============================================================================

def _extract_sql_tables(sql: str | None) -> list[str]:
    if not sql or not isinstance(sql, str):
        return []
    matches = re.findall(
        r"\b(?:FROM|JOIN)\s+([\[\]A-Za-z0-9_]+(?:\.[\[\]A-Za-z0-9_]+)?)",
        sql,
        flags=re.IGNORECASE,
    )
    tables: set[str] = set()
    for raw_tbl in matches:
        clean = raw_tbl.replace("[", "").replace("]", "").strip().lower()
        if not clean or clean in {"select", "values", "unnest"}:
            continue
        # Normalize dbo prefix when omitted for known MIS tables
        if "." not in clean and (clean.startswith("mis_") or clean.startswith("trn_")):
            clean = f"dbo.{clean}"
        tables.add(clean)
    return sorted(tables)


def _detect_intent_and_subintent(raw_lower: str, norm: str) -> tuple[str, str | None]:
    """
    Deterministic business intent classifier aligned with Sakthi Sugars domain tables.
    """
    combined = f"{raw_lower} {norm}"

    # 1. Historical sugar recovery rate (Knowledge Base)
    if re.search(r"\b(recovery\s*rate|sugar\s*recovery|recovery\s*%)\b", combined) or (
        "recovery" in combined and not any(k in combined for k in ["loan recovery", "debt recovery"])
    ):
        sub = None
        if any(k in combined for k in ["highest", "maximum", "max", "peak", "best"]):
            sub = "highest"
        elif any(k in combined for k in ["lowest", "minimum", "min", "worst"]):
            sub = "lowest"
        elif any(k in combined for k in ["compare", "difference", "vs", "versus", "between"]):
            sub = "comparison"
        return "sugar_recovery_rate", sub

    # 2. Ethanol / Power (non-standard operational queries)
    if any(k in combined for k in ["ethanol", "distillery", "rectified spirit", "molasses", "alcohol"]):
        return "ethanol_distillery", None
    if any(k in combined for k in ["co-gen", "cogen", "tangedco", "megawatt", "power export", "bagasse"]):
        return "power_cogen", None

    # 3. Division directory listing
    if re.search(r"\b(list|what\s+are|how\s+many|count\s+of|show)\s+(?:the\s+|all\s+)?divisions\b", raw_lower):
        if not any(k in combined for k in ["crush", "farmer", "registered", "extent", "yield", "rain", "target", "balance"]):
            return "division_directory", None

    # 4. Rainfall / Weather
    if any(k in combined for k in ["rainfall", "rain ", "weather", "temperature", "humidity"]) or re.search(r"\brain\b", combined):
        return "rainfall_weather", None

    # 5. Setts / Seed cane
    if any(k in combined for k in ["setts", "seed cane", "seed distribution"]):
        return "setts_supply", None

    # 6. Cane diversion
    if any(k in combined for k in ["diversion", "diverted cane", "diverted quantity", "diverted unit", "diverted"]):
        return "cane_diversion", None

    # 7. Plot disposal / crop loss / local crushing / jaggery
    if any(k in combined for k in ["perished", "crop loss", "died crop", "local crushing", "jaggery", "country sugar", "otherwise disposal", "odextent"]):
        return "plot_disposal_loss", None

    # 8. Target vs achievement
    if any(k in combined for k in ["target", "achievement"]):
        return "target_vs_achievement", None

    # 9. Mechanized harvesting / plant spacing
    if any(k in combined for k in ["mechanized", "mechanised", "harvester", "plant spacing", "4.5 ft", "4.5ft", "4.5 feet", "manual harvest"]):
        return "mechanized_harvesting", None

    # 10. Plotwise yield
    if any(k in combined for k in ["yield", "tonnes per acre", "t/acre", "yield slab", "40t"]):
        return "plotwise_yield", None

    # 11. Balance area / Standing crop
    if any(k in combined for k in ["md registration review", "monthly balance area", "reported balance extent", "balance area review", "bal_extent"]):
        return "md_balance_review", None
    if any(k in combined for k in ["balance area", "standing crop", "unharvested", "pending harvest", "balance extent"]):
        return "balance_area", None

    # 12. Closing area / Farmer count stats (MIS_CMS_FARMER_COUNT_DATA1)
    if any(k in combined for k in ["closing area", "closing extent", "opening extent", "closing nos", "opening nos"]):
        return "closing_area", None
    if any(k in combined for k in ["discontinued farmer", "exit farmer", "left sugarcane", "stopped cultivating"]):
        return "discontinued_farmer_count", None
    if any(k in combined for k in ["active farmer", "net farmer count"]):
        return "active_farmer_count", None
    if any(k in combined for k in ["new farmer", "new farmers added"]):
        return "new_farmer_count", None

    # 13. Drip irrigation & Crop loans
    if any(k in combined for k in ["drip", "dripflag", "borewell", "irrigation"]):
        return "drip_irrigation", None
    if any(k in combined for k in ["crop loan", "fertilizer loan", "loan"]):
        return "crop_loans", None

    # 14. Farmer registration count vs farmer history/list
    has_farmer = bool(re.search(r"\b(farmers?|ryots?|growers?)\b", combined))
    has_reg = bool(re.search(r"\b(registered|registration)\b", combined))
    has_count_cue = bool(re.search(r"\b(how\s+many|count|number\s+of|total)\b", raw_lower))

    if has_farmer and has_reg and (has_count_cue or not any(k in combined for k in ["list", "details", "history", "top ", "names", "who are"])):
        return "farmer_registration_count", None

    if has_farmer and any(k in combined for k in ["history", "plot history", "details", "top ", "highest", "large ", "small ", "who are", "list of farmers", "list farmers", "supplying farmers"]):
        return "farmer_list_or_history", None

    if has_farmer and not any(k in combined for k in ["cane crushing", "crush", "weighment", "extent", "acre"]):
        if has_count_cue or "farmer count" in combined:
            return "farmer_registration_count", None
        return "farmer_list_or_history", None

    # 15. Registered extent / acreage / cane registration
    if any(k in combined for k in ["registered area", "registered extent", "cane extent", "acreage", "acres", "planting extent", "ratoon extent", "cultivated area"]) or (
        has_reg and not any(k in combined for k in ["cane crushing", "crush", "weighment", "supply"])
    ):
        return "registered_extent", None

    # 16. Transport logistics / burnt cane
    if any(k in combined for k in ["vehtype", "vehicle", "diesel", "cutting rate", "transport rate", "burnt cane"]):
        return "transport_logistics", None

    # 17. Cane crushing / weighment / cane supply
    if any(k in combined for k in ["cane crushing", "crush", "weighment", "weighbridge", "cane supply", "cane supplied", "netweight", "net weight", "factory receipt", "supply channel", "broker", "other mills", "sugar production", "sugar produced"]):
        sub = None
        if any(k in combined for k in ["sugar production", "sugar produced", "bags"]):
            sub = "sugar_production"
        elif any(k in combined for k in ["supply channel", "plottype", "broker", "other mills", "unregistered"]):
            sub = "supply_channel"
        return "cane_crushing", sub

    return "general_business_query", None


def _extract_entities(raw_question: str, norm_question: str, intent: str) -> dict[str, Any]:
    """
    Deterministically extract all business parameters required for strict cache validation:
    units, divisions, financial years, seasons, calendar years, months, date ranges,
    farmer IDs, varieties, crop types, supply channels, harvesting methods, farmer segments,
    aggregation type, group_by dimensions, limits, numeric thresholds, comparison flag.
    """
    raw_lower = raw_question.lower()
    raw_lower = re.sub(r"[–—−]", "-", raw_lower)
    raw_upper = raw_question.upper()

    # 1. Units & Divisions
    units: set[str] = set()
    divisions: set[str] = set()

    if re.search(r"\b(?:all\s+(?:3|three)?\s*units|across\s+(?:all\s+)?(?:3|three\s+)?units|every\s+unit|for\s+3\s+units|across\s+3\s+units|3\s+units)\b", raw_lower):
        units.add("ALL")
    else:
        if re.search(r"\b(?:snr|unit[\s-]?1|u1)\b", raw_lower):
            units.add("SNR")
        if re.search(r"\b(?:sga|unit[\s-]?2|u2)\b", raw_lower):
            units.add("SGA")
        if re.search(r"\b(?:mod|unit[\s-]?4|u4|unit[\s-]?3|u3)\b", raw_lower):
            units.add("MOD")

        # Handle city/plant names that can mean either a unit or a division
        if re.search(r"\bsakthi\s*nagar\b", raw_lower):
            if re.search(r"(?:division\s+sakthi\s*nagar|sakthi\s*nagar\s+division)", raw_lower):
                divisions.add("SAKTHINAGAR")
            else:
                units.add("SNR")
        if re.search(r"\bsivagangai?\b", raw_lower):
            if re.search(r"(?:division\s+sivagangai?|sivagangai?\s+division)", raw_lower):
                divisions.add("SIVAGANGAI")
            else:
                units.add("SGA")
        if re.search(r"\bmodakurichi\b", raw_lower):
            if re.search(r"(?:division\s+modakurichi|modakurichi\s+division)", raw_lower):
                divisions.add("MODAKURICHI")
            else:
                units.add("MOD")

    if re.search(r"\b(?:all\s+divisions|every\s+division|across\s+all\s+divisions)\b", raw_lower):
        divisions.add("ALL")
    else:
        # Match known Sakthi Sugars divisions (longest first, avoiding substring collisions)
        matched_spans: list[tuple[int, int]] = []
        for div_name in KNOWN_DIVISIONS:
            if div_name in _UNIT_NAMED_DIVISIONS:
                continue  # Already handled with division-context disambiguation above
            pattern = r"(?<![A-Z0-9])" + re.escape(div_name) + r"(?![A-Z0-9])"
            for m in re.finditer(pattern, raw_upper):
                span = (m.start(), m.end())
                if any(s <= span[0] and span[1] <= e for s, e in matched_spans):
                    continue
                divisions.add(div_name)
                matched_spans.append(span)

        # Also catch generic "division <X>" names (e.g. "Division A", "Division B")
        for m in re.finditer(r"\bdivision\s+([a-z0-9]{1,20})\b", raw_lower):
            tok = m.group(1).upper()
            if tok not in {"WISE", "BREAKDOWN", "SUMMARY", "REPORT", "DETAILS", "FOR", "IN", "OF", "BY", "AND", "OR", "ALL", "PER", "LEVEL", "DATA", "STATS"}:
                if not any(tok in d for d in divisions):
                    divisions.add(tok)

    # 2. Financial Years, Seasonal Years, Calendar Years, Exact Dates
    financial_years: set[str] = set()
    seasons: set[str] = set()
    calendar_years: set[str] = set()
    date_ranges: list[str] = []
    consumed_year_spans: list[tuple[int, int]] = []

    if re.search(r"\b(?:all\s+(?:available\s+)?financial\s+years|every\s+(?:available\s+)?financial\s+year|all\s+fy)\b", raw_lower):
        financial_years.add("ALL")
    for m in re.finditer(
        r"\b(?:financial[\s-]?year|f\.?y\.?)\s*[-:]?\s*(\d{2,4})(?:\s*[-/]\s*(\d{2,4}))?\b",
        raw_lower,
    ):
        financial_years.add(_canonical_fy_pair(m.group(1), m.group(2)))
        consumed_year_spans.append(m.span())

    if re.search(r"\b(?:all\s+(?:available\s+)?seasons|every\s+season)\b", raw_lower):
        seasons.add("ALL")
    if re.search(r"\b(?:current|latest)\s+(?:crushing\s+|sugarcane\s+)?season\b", raw_lower):
        seasons.add("CURRENT")
    if re.search(r"\b(?:previous|last|prior)\s+(?:crushing\s+|sugarcane\s+)?season\b", raw_lower):
        seasons.add("PREVIOUS")

    for m in re.finditer(
        r"\b(?:seasonal[\s-]?year|crushing[\s-]?season|sugarcane[\s-]?season|s\.?y\.?|season)\s*[-:]?\s*(\d{4})(?:\s*[-/]\s*(\d{2,4}))?\b",
        raw_lower,
    ):
        if m.group(2):
            seasons.add(_canonical_fy_pair(m.group(1), m.group(2)))
        else:
            seasons.add(m.group(1))
        consumed_year_spans.append(m.span())

    for m in re.finditer(
        r"\b(\d{4})(?:\s*[-/]\s*(\d{2,4}))?\s+(?:seasonal[\s-]?year|crushing[\s-]?season|sugarcane[\s-]?season|season)\b",
        raw_lower,
    ):
        if m.group(2):
            seasons.add(_canonical_fy_pair(m.group(1), m.group(2)))
        else:
            seasons.add(m.group(1))
        consumed_year_spans.append(m.span())

    # Exact dates: YYYY-MM-DD and DD/MM/YYYY or DD-MM-YYYY
    for m in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", raw_lower):
        date_ranges.append(m.group(0))
        consumed_year_spans.append(m.span())
    for m in re.finditer(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b", raw_lower):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            date_ranges.append(f"{y:04d}-{mo:02d}-{d:02d}")
            consumed_year_spans.append(m.span())

    # Remaining standalone year ranges like "2024-2025" or "2025-26" not tagged FY/Season
    for m in re.finditer(r"\b(20\d{2})\s*[-/]\s*(\d{2,4})\b", raw_lower):
        if any(s <= m.start() and m.end() <= e for s, e in consumed_year_spans):
            continue
        calendar_years.add(_canonical_fy_pair(m.group(1), m.group(2)))
        consumed_year_spans.append(m.span())

    # Remaining standalone 4-digit years (2000-2099)
    for m in re.finditer(r"\b(20\d{2})\b", raw_lower):
        if any(s <= m.start() and m.end() <= e for s, e in consumed_year_spans):
            continue
        calendar_years.add(m.group(1))

    # 3. Months & Quarters / Relative Periods
    months: set[str] = set()
    for alias, canonical in _MONTH_ALIASES.items():
        if re.search(rf"\b{alias}\b", raw_lower):
            # Guard "may" modal verb ("may have", "may be", "may not")
            if alias == "may" and re.search(r"\bmay\s+(?:be|have|not|also|need|differ)\b", raw_lower):
                continue
            months.add(canonical)

    quarters_or_periods: set[str] = set()
    for q_match in re.finditer(r"\b(q[1-4]|h[1-2])\b", raw_lower):
        quarters_or_periods.add(q_match.group(1))
    for period_pat, label in [
        (r"\btoday\b", "today"),
        (r"\byesterday\b", "yesterday"),
        (r"\bthis\s+week\b", "this_week"),
        (r"\blast\s+week\b", "last_week"),
        (r"\bthis\s+month\b|\bcurrent\s+month\b", "current_month"),
        (r"\blast\s+month\b|\bprevious\s+month\b", "previous_month"),
        (r"\bcurrent\s+(?:fy|financial\s+year)\b", "current_fy"),
        (r"\bprevious\s+(?:fy|financial\s+year)\b|\blast\s+(?:fy|financial\s+year)\b", "previous_fy"),
        (r"\b(?:past|last)\s+(\d+)\s+(years?|seasons?|months?|days?)\b", "rolling_window"),
    ]:
        pm = re.search(period_pat, raw_lower)
        if pm:
            if label == "rolling_window":
                quarters_or_periods.add(f"last_{pm.group(1)}_{pm.group(2).rstrip('s')}")
            else:
                quarters_or_periods.add(label)

    # 4. Farmer / Ryot IDs
    farmer_nos: set[str] = set()
    for fm in re.finditer(r"\b(?:farmer|ryot|grower)\s*(?:no\.?|number|id|#)?\s*[:#-]?\s*(\d{3,10})\b", raw_lower):
        farmer_nos.add(fm.group(1))

    # 5. Cane Varieties
    varieties: set[str] = set()
    for vm in re.finditer(r"\b(co\s*86032|86032|coc\s*13339|cov\s*09356|pi\s*001110|co\s*11015|11015|co\s*0212|212|00683)\b", raw_lower):
        varieties.add(re.sub(r"\s+", " ", vm.group(1).upper()))

    # 6. Crop Types (Plant / Ratoon)
    crop_types: set[str] = set()
    if re.search(r"\bplant\s+cane\b|\bplant\s+crop\b|\bplant\s+vs\s+ratoon\b|\bplanting\s+extent\b", raw_lower):
        crop_types.add("plant")
    if re.search(r"\bratoon\b", raw_lower):
        crop_types.add("ratoon")

    # 7. Supply Channels
    supply_channels: set[str] = set()
    for pat, label in [
        (r"\bunregistered\b", "unregistered"),
        (r"\bbroker\b", "broker"),
        (r"\bother\s+mills?\b|\both\.?\s*mill\b", "other_mills"),
        (r"\bburnt\s+cane\b|\bburnt\b", "burnt"),
    ]:
        if re.search(pat, raw_lower):
            supply_channels.add(label)
    if re.search(r"\bregistered\s+(?:supply|cane|crushing)\b", raw_lower):
        supply_channels.add("registered")

    # 8. Harvesting Methods
    harvesting_methods: set[str] = set()
    if re.search(r"\b(?:mechaniz\w*|mechanis\w*|machine\s+harvest\w*|harvester)\b", raw_lower):
        harvesting_methods.add("mechanized")
    if re.search(r"\bmanual\s+harvest\w*|\bmanual\b", raw_lower):
        harvesting_methods.add("manual")

    # 9. Farmer Segments
    farmer_segments: set[str] = set()
    if re.search(r"\blarge\s+(?:farmer|ryot|grower)s?\b", raw_lower):
        farmer_segments.add("large_ryot")
    if re.search(r"\bsmall\s+(?:farmer|ryot|grower)s?\b", raw_lower):
        farmer_segments.add("small_ryot")
    if re.search(r"\bwithout\s+drip\b|\bno\s+drip\b|\bnon[\s-]?drip\b", raw_lower):
        farmer_segments.add("non_drip")
    elif re.search(r"\bwith\s+drip\b|\bdrip\b", raw_lower):
        farmer_segments.add("drip")

    # 10. Group-by dimensions
    group_by: set[str] = set()
    dim_patterns = [
        ("division", r"\b(?:by\s+division|division[\s-]?wise|per\s+division|each\s+division|div[\s-]?wise)\b"),
        ("unit", r"\b(?:by\s+unit|unit[\s-]?wise|per\s+unit|each\s+unit|factory[\s-]?wise|across\s+(?:all\s+)?(?:3\s+|three\s+)?units)\b"),
        ("month", r"\b(?:by\s+month|month[\s-]?wise|monthly|per\s+month|each\s+month)\b"),
        ("season", r"\b(?:by\s+season|season[\s-]?wise|seasonal\s+breakdown|per\s+season|each\s+season)\b"),
        ("financial_year", r"\b(?:by\s+financial\s+year|year[\s-]?wise|fy[\s-]?wise|yearly|annual\s+trend|per\s+year)\b"),
        ("section", r"\b(?:by\s+section|section[\s-]?wise|per\s+section|each\s+section)\b"),
        ("village", r"\b(?:by\s+village|village[\s-]?wise|per\s+village|each\s+village)\b"),
        ("variety", r"\b(?:by\s+variety|variety[\s-]?wise|per\s+variety|each\s+variety)\b"),
        ("farmer", r"\b(?:by\s+farmer|farmer[\s-]?wise|by\s+ryot|ryot[\s-]?wise|per\s+farmer)\b"),
        ("crop_type", r"\b(?:plant\s+vs\.?\s+ratoon|plant\s+and\s+ratoon|by\s+crop\s+type)\b"),
        ("supply_channel", r"\b(?:by\s+supply\s+channel|by\s+plottype|channel[\s-]?wise)\b"),
        ("date", r"\b(?:daily|day[\s-]?wise|by\s+date|per\s+day)\b"),
    ]
    for dim, pat in dim_patterns:
        if re.search(pat, raw_lower):
            group_by.add(dim)

    # 11. Limit (Top N / Bottom N / First N)
    limit_obj: dict[str, Any] | None = None
    lm = re.search(r"\b(top|bottom|highest|lowest|first|last)\s+(\d{1,3})\b", raw_lower)
    if lm:
        direction = "top" if lm.group(1) in {"top", "highest", "first"} else "bottom"
        limit_obj = {"direction": direction, "n": int(lm.group(2))}

    # 12. Comparison flag
    is_comparison = bool(
        re.search(r"\b(compare|comparison|vs\.?|versus|difference\s+between|between\s+\S+\s+and\s+\S+)\b", raw_lower)
    )

    # 13. Aggregation requirement
    # Note: For volume/quantity questions ("Total crushing in SNR..." vs "Show crushing quantity for SNR..."),
    # both resolve to default aggregation "sum" when no avg/min/max/count/list/compare is specified.
    if is_comparison:
        aggregation = "compare"
    elif re.search(r"\b(average|avg|mean)\b", raw_lower):
        aggregation = "avg"
    elif re.search(r"\b(maximum|max|highest|peak|most)\b", raw_lower) and not limit_obj:
        aggregation = "max"
    elif re.search(r"\b(minimum|min|lowest|least)\b", raw_lower) and not limit_obj:
        aggregation = "min"
    elif re.search(r"\b(how\s+many|count\s+of|number\s+of|count)\b", raw_lower):
        aggregation = "count"
    elif re.search(r"\b(percentage|percent|ratio|share|proportion|rate)\b", raw_lower):
        aggregation = "ratio"
    elif re.search(r"\b(list|details|history|who\s+are)\b", raw_lower) or limit_obj:
        aggregation = "list"
    elif intent in {"farmer_registration_count", "active_farmer_count", "discontinued_farmer_count", "new_farmer_count"}:
        aggregation = "count"
    elif intent in {"plotwise_yield", "sugar_recovery_rate"}:
        aggregation = "avg"
    elif intent in {"farmer_list_or_history", "division_directory"}:
        aggregation = "list"
    else:
        aggregation = "sum"

    # 14. Numeric thresholds (e.g., "> 40", "more than 5 acres", ">= 4.5 ft")
    thresholds: set[str] = set()
    for tm in re.finditer(
        r"(>=|<=|>|<|more\s+than|greater\s+than|above|over|less\s+than|below|under|at\s+least)\s*(\d+(?:\.\d+)?)\s*(tonnes?|t/acre|t|acres?|ft|feet|%|years?)?",
        raw_lower,
    ):
        op_raw = tm.group(1)
        if op_raw in {">", "more than", "greater than", "above", "over"}:
            op = ">"
        elif op_raw in {">=", "at least"}:
            op = ">="
        elif op_raw in {"<", "less than", "below", "under"}:
            op = "<"
        else:
            op = op_raw
        val = tm.group(2)
        unit_tok = (tm.group(3) or "").strip()
        thresholds.add(f"{op}{val}{unit_tok}")

    # 15. Extra metric qualifiers that distinguish sub-metrics within the same intent
    metric_qualifiers: set[str] = set()
    for pat, q_label in [
        (r"\bnet\s*weight\b", "net_weight"),
        (r"\bgross\s*weight\b", "gross_weight"),
        (r"\btare\s*weight\b", "tare_weight"),
        (r"\bcutting\s*rate\b", "cutting_rate"),
        (r"\btransport\s*rate\b", "transport_rate"),
        (r"\bdiesel\b", "diesel"),
        (r"\bcane\s*age\b|\bage\b", "cane_age"),
        (r"\bslab\b", "slab"),
        (r"\btrend\b", "trend"),
    ]:
        if re.search(pat, raw_lower):
            metric_qualifiers.add(q_label)

    return {
        "units": sorted(units),
        "divisions": sorted(divisions),
        "financial_years": sorted(financial_years),
        "seasons": sorted(seasons),
        "calendar_years": sorted(calendar_years),
        "months": sorted(months),
        "quarters_or_periods": sorted(quarters_or_periods),
        "date_ranges": sorted(set(date_ranges)),
        "farmer_nos": sorted(farmer_nos),
        "varieties": sorted(varieties),
        "crop_types": sorted(crop_types),
        "supply_channels": sorted(supply_channels),
        "harvesting_methods": sorted(harvesting_methods),
        "farmer_segments": sorted(farmer_segments),
        "aggregation": aggregation,
        "group_by": sorted(group_by),
        "limit": limit_obj,
        "thresholds": sorted(thresholds),
        "is_comparison": is_comparison,
        "metric_qualifiers": sorted(metric_qualifiers),
    }


def _determine_freshness_policy(
    intent: str,
    entities: dict[str, Any],
    config: SemanticCacheConfig,
    now: datetime | None = None,
) -> tuple[str, int]:
    """
    Determine freshness category and TTL (in seconds) based on business domain
    and temporal scope of the question:
    - Historical reports: 24 hours (configurable)
    - Current crushing data: 5 minutes (configurable)
    - Current registration data: 15 minutes (configurable)
    - Monthly or yearly summaries: 1 hour (configurable)
    """
    ref_now = now or datetime.now(timezone.utc)
    cur_year = ref_now.year

    # 1. Audited historical recovery rate is always historical (24h)
    if intent == "sugar_recovery_rate":
        return "historical", config.ttl_historical_seconds

    # Collect all explicit numeric years referenced in the query
    mentioned_years: list[int] = []
    for fy in entities.get("financial_years", []):
        if fy == "ALL":
            continue
        m = re.match(r"(\d{4})-(\d{4})", fy)
        if m:
            mentioned_years.append(int(m.group(2)))
    for sy in entities.get("seasons", []):
        if sy in {"ALL", "CURRENT", "PREVIOUS"}:
            continue
        m = re.match(r"(\d{4})(?:-(\d{4}))?", sy)
        if m:
            mentioned_years.append(int(m.group(2) or m.group(1)))
    for cy in entities.get("calendar_years", []):
        m = re.match(r"(\d{4})(?:-(\d{4}))?", cy)
        if m:
            mentioned_years.append(int(m.group(2) or m.group(1)))

    # If the query strictly references past completed years (max year <= cur_year - 2)
    has_current_marker = (
        "CURRENT" in entities.get("seasons", [])
        or any(p in entities.get("quarters_or_periods", []) for p in ("today", "yesterday", "this_week", "current_month", "current_fy"))
    )
    if mentioned_years and not has_current_marker and max(mentioned_years) <= (cur_year - 2):
        return "historical", config.ttl_historical_seconds

    # 2. Monthly / yearly summary reports
    group_by = set(entities.get("group_by", []))
    is_summary = (
        bool(group_by & {"month", "financial_year", "season"})
        or "ALL" in entities.get("financial_years", [])
        or "ALL" in entities.get("seasons", [])
    )

    # 3. Current crushing data (high write frequency during crushing season)
    if intent in {"cane_crushing", "transport_logistics", "cane_diversion"}:
        if is_summary and not has_current_marker:
            return "summary", config.ttl_summary_seconds
        return "current_crushing", config.ttl_current_crushing_seconds

    # 4. Current registration / farmer / balance area data
    if intent in {
        "farmer_registration_count",
        "active_farmer_count",
        "discontinued_farmer_count",
        "new_farmer_count",
        "registered_extent",
        "balance_area",
        "md_balance_review",
        "closing_area",
        "drip_irrigation",
        "crop_loans",
    }:
        if is_summary and not has_current_marker:
            return "summary", config.ttl_summary_seconds
        return "current_registration", config.ttl_current_registration_seconds

    # 5. Periodic summaries & other operational reports
    if is_summary or intent in {"plotwise_yield", "rainfall_weather", "target_vs_achievement", "setts_supply", "plot_disposal_loss", "mechanized_harvesting"}:
        return "summary", config.ttl_summary_seconds

    return "default", config.ttl_default_seconds


def extract_question_metadata(
    question: str,
    intent_hint: str | None = None,
    sql: str | None = None,
    active_filters: dict[str, Any] | None = None,
    config: SemanticCacheConfig | None = None,
) -> dict[str, Any]:
    """
    Build structured semantic cache metadata for an incoming or answered question.
    Completely deterministic (0 LLM calls, < 2ms).
    """
    cfg = config or SemanticCacheConfig.from_env()
    raw_q = (question or "").strip()
    raw_lower = raw_q.lower()
    norm_q = normalize_question(raw_q)
    intent, sub_intent = _detect_intent_and_subintent(raw_lower, norm_q)
    entities = _extract_entities(raw_q, norm_q, intent)

    # Merge explicit session/UI active_filters if provided (without overwriting explicit question filters)
    clean_active: dict[str, Any] = {}
    if active_filters:
        for k, v in active_filters.items():
            if v is None or v == "":
                continue
            clean_active[str(k).lower()] = v
            kl = str(k).lower()
            if kl == "unit" and not entities["units"]:
                if isinstance(v, list):
                    entities["units"] = sorted(str(x).upper() for x in v if x)
                else:
                    entities["units"] = [str(v).upper()]
            elif kl == "division" and not entities["divisions"]:
                if isinstance(v, list):
                    entities["divisions"] = sorted(str(x).upper() for x in v if x)
                else:
                    entities["divisions"] = [str(v).upper()]
            elif kl == "financial_year" and not entities["financial_years"]:
                v_str = str(v).strip()
                if v_str.upper() in {"ALL", "ALL_FY"}:
                    entities["financial_years"] = ["ALL"]
                elif re.match(r"^\d{4}$", v_str):
                    entities["financial_years"] = [_canonical_fy_pair(v_str)]
                else:
                    entities["financial_years"] = [v_str]
            elif kl == "season" and not entities["seasons"]:
                if isinstance(v, list):
                    entities["seasons"] = sorted(str(x) for x in v if x)
                else:
                    entities["seasons"] = [str(v).upper() if str(v).upper() == "ALL" else str(v)]

    inferred_tables = list(_INTENT_TABLES.get(intent, []))
    sql_tables = _extract_sql_tables(sql)
    freshness_category, ttl_seconds = _determine_freshness_policy(intent, entities, cfg)
    force_refresh = any(kw in raw_lower for kw in _FORCE_REFRESH_KEYWORDS)

    return {
        "normalized_question": norm_q,
        "intent": intent,
        "sub_intent": sub_intent,
        "intent_hint": intent_hint,
        "entities": entities,
        "data_scope": {
            "inferred_tables": inferred_tables,
            "sql_tables": sql_tables,
            "freshness_category": freshness_category,
            "ttl_seconds": ttl_seconds,
            "force_refresh": force_refresh,
            "active_filters": clean_active,
        },
    }


# ============================================================================
# 3. LIGHTWEIGHT LOCAL EMBEDDING GENERATION (NO QWEN3.5-9B)
# ============================================================================

def cosine_similarity(vec_a: list[float] | tuple[float, ...], vec_b: list[float] | tuple[float, ...]) -> float:
    """Compute cosine similarity between two numeric vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for a, b in zip(vec_a, vec_b):
        dot += a * b
        norm_a += a * a
        norm_b += b * b
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))


def generate_question_embedding(
    question_text: str,
    config: SemanticCacheConfig | None = None,
) -> list[float] | None:
    """
    Generate a semantic vector embedding using a lightweight local embedding model
    (default: local Ollama `bge-m3:latest` via `/api/embed`; optional local
    `sentence-transformers`). Never invokes Qwen3.5-9B.

    Returns None gracefully if the embedding service is unavailable.
    """
    if not question_text or not question_text.strip():
        return None

    cfg = config or SemanticCacheConfig.from_env()
    provider = cfg.embedding_provider

    # Provider 1: Local Ollama lightweight embedding endpoint (/api/embed)
    if provider == "ollama":
        embed_url = f"{cfg.ollama_base_url}/api/embed"
        payload = json.dumps(
            {
                "model": cfg.embedding_model,
                "input": question_text.strip(),
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            embed_url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "SakthiSugarsAI-SemanticCache/1.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=cfg.embedding_timeout_seconds) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                embeddings = data.get("embeddings")
                if isinstance(embeddings, list) and embeddings and isinstance(embeddings[0], list):
                    return [float(x) for x in embeddings[0]]
                # Legacy Ollama /api/embeddings shape fallback
                single = data.get("embedding")
                if isinstance(single, list) and single:
                    return [float(x) for x in single]
                logger.warning("Embedding response missing vector data from %s", embed_url)
                return None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            logger.warning(
                "Local Ollama embedding service unavailable (%s, model=%s): %s",
                embed_url,
                cfg.embedding_model,
                exc,
            )
            return None
        except Exception as exc:
            logger.warning("Unexpected embedding error: %s", exc)
            return None

    # Provider 2: Optional local sentence-transformers (if installed & configured)
    if provider in {"sentence_transformers", "local", "huggingface"}:
        try:
            model = _ST_MODEL_CACHE.get(cfg.embedding_model)
            if model is None:
                from sentence_transformers import SentenceTransformer  # type: ignore
                model = SentenceTransformer(cfg.embedding_model)
                _ST_MODEL_CACHE[cfg.embedding_model] = model
            vec = model.encode(question_text.strip(), normalize_embeddings=True)
            return [float(x) for x in vec.tolist()]
        except Exception as exc:
            logger.warning(
                "Local sentence-transformers embedding unavailable (model=%s): %s",
                cfg.embedding_model,
                exc,
            )
            return None

    logger.warning("Unknown SEMANTIC_CACHE_EMBEDDING_PROVIDER=%s", provider)
    return None


# ============================================================================
# 4. STRICT CACHE VALIDATION RULES (7-POINT VERIFICATION)
# ============================================================================

def _parse_dt(val: Any) -> datetime | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        if val.tzinfo is None:
            return val.replace(tzinfo=timezone.utc)
        return val
    if isinstance(val, str):
        try:
            dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            return None
    return None


def _primary_fact_tables(tables: list[str] | None) -> set[str]:
    if not tables:
        return set()
    return {
        t.strip().lower()
        for t in tables
        if t and t.strip().lower() not in _HELPER_TABLES
    }


def validate_cache_match(
    incoming_meta: dict[str, Any],
    cached_entry: dict[str, Any],
    similarity: float,
    similarity_threshold: float = 0.86,
    now: datetime | None = None,
) -> tuple[bool, str]:
    """
    Strictly validate whether a candidate cached entry is safe to return.
    Never accepts a cache hit solely on high embedding similarity!

    Checks all 7 mandatory rules:
    1. Compatible data freshness (not expired, not force-refresh).
    2. Similarity threshold met.
    3. Same business intent (and sub-intent).
    4. Same division and unit.
    5. Same financial year, seasonal year, and calendar year.
    6. Same date range, months, and period filters.
    7. Same filters, aggregation, grouping, limit, thresholds, and relevant table/business logic.

    Returns: (is_valid: bool, reason: str)
    """
    now_utc = now or datetime.now(timezone.utc)

    # Rule 7 (Freshness): Must not be force-refresh and must not be expired
    if incoming_meta.get("data_scope", {}).get("force_refresh"):
        return False, "force_refresh_requested"

    expires_at = _parse_dt(cached_entry.get("expires_at"))
    if expires_at is None or expires_at <= now_utc:
        return False, "cache_entry_expired"

    # Similarity threshold check
    if similarity < similarity_threshold:
        return False, f"similarity_below_threshold ({similarity:.4f} < {similarity_threshold:.4f})"

    # Rule 1: Same business intent (and sub_intent)
    inc_intent = incoming_meta.get("intent")
    cac_intent = cached_entry.get("intent")
    if not inc_intent or inc_intent != cac_intent:
        return False, f"intent_mismatch ({inc_intent} != {cac_intent})"

    inc_sub = incoming_meta.get("sub_intent")
    cac_entities = cached_entry.get("entities") or {}
    if isinstance(cac_entities, str):
        try:
            cac_entities = json.loads(cac_entities)
        except Exception:
            cac_entities = {}
    cac_scope = cached_entry.get("data_scope") or {}
    if isinstance(cac_scope, str):
        try:
            cac_scope = json.loads(cac_scope)
        except Exception:
            cac_scope = {}

    cac_sub = cac_scope.get("sub_intent")
    if inc_sub != cac_sub:
        return False, f"sub_intent_mismatch ({inc_sub} != {cac_sub})"

    inc_entities = incoming_meta.get("entities") or {}

    # Rule 2: Same division or unit
    if inc_entities.get("units", []) != cac_entities.get("units", []):
        return False, f"unit_mismatch ({inc_entities.get('units')} != {cac_entities.get('units')})"
    if inc_entities.get("divisions", []) != cac_entities.get("divisions", []):
        return False, f"division_mismatch ({inc_entities.get('divisions')} != {cac_entities.get('divisions')})"

    # Rule 3: Same financial year, seasonal year, or calendar year
    if inc_entities.get("financial_years", []) != cac_entities.get("financial_years", []):
        return False, f"financial_year_mismatch ({inc_entities.get('financial_years')} != {cac_entities.get('financial_years')})"
    if inc_entities.get("seasons", []) != cac_entities.get("seasons", []):
        return False, f"season_mismatch ({inc_entities.get('seasons')} != {cac_entities.get('seasons')})"
    if inc_entities.get("calendar_years", []) != cac_entities.get("calendar_years", []):
        return False, f"calendar_year_mismatch ({inc_entities.get('calendar_years')} != {cac_entities.get('calendar_years')})"

    # Rule 4: Same date range, months, quarters/periods
    if inc_entities.get("months", []) != cac_entities.get("months", []):
        return False, f"month_mismatch ({inc_entities.get('months')} != {cac_entities.get('months')})"
    if inc_entities.get("date_ranges", []) != cac_entities.get("date_ranges", []):
        return False, f"date_range_mismatch ({inc_entities.get('date_ranges')} != {cac_entities.get('date_ranges')})"
    if inc_entities.get("quarters_or_periods", []) != cac_entities.get("quarters_or_periods", []):
        return False, f"period_mismatch ({inc_entities.get('quarters_or_periods')} != {cac_entities.get('quarters_or_periods')})"

    # Rule 5: Same filters, aggregation, group_by, limit, thresholds, comparison, metric qualifiers
    strict_entity_keys = (
        "farmer_nos",
        "varieties",
        "crop_types",
        "supply_channels",
        "harvesting_methods",
        "farmer_segments",
        "aggregation",
        "group_by",
        "limit",
        "thresholds",
        "is_comparison",
        "metric_qualifiers",
    )
    for key in strict_entity_keys:
        if inc_entities.get(key) != cac_entities.get(key):
            return False, f"filter_or_aggregation_mismatch[{key}] ({inc_entities.get(key)} != {cac_entities.get(key)})"

    # Rule 6: Same relevant table & business logic
    inc_tables = _primary_fact_tables(incoming_meta.get("data_scope", {}).get("inferred_tables"))
    cac_inferred = _primary_fact_tables(cac_scope.get("inferred_tables"))
    cac_sql_tables = _primary_fact_tables(cac_scope.get("sql_tables"))
    if inc_tables and cac_inferred and inc_tables != cac_inferred:
        return False, f"inferred_table_mismatch ({sorted(inc_tables)} != {sorted(cac_inferred)})"
    if inc_tables and cac_sql_tables and not (inc_tables & cac_sql_tables):
        # Allow KB-backed recovery rate (no SQL table)
        if inc_intent != "sugar_recovery_rate":
            return False, f"sql_table_mismatch ({sorted(inc_tables)} not in {sorted(cac_sql_tables)})"

    # Ensure cached query has GROUP BY if incoming question expects grouping
    cached_sql = cached_entry.get("generated_sql") or ""
    if inc_entities.get("group_by") and cached_sql:
        if "GROUP BY" not in cached_sql.upper():
            return False, "cached_sql_missing_group_by"

    # Ensure cached answer is non-empty
    if not (cached_entry.get("final_answer") or "").strip():
        return False, "empty_cached_answer"

    return True, "matched"


# ============================================================================
# 5. PRIVACY-SAFE STRUCTURED LOGGING
# ============================================================================

def _sanitize_question_for_log(question: str | None) -> str | None:
    """
    Mask potential farmer IDs or phone numbers in logs so confidential
    farmer details are never exposed unnecessarily.
    """
    if not question:
        return None
    sanitized = re.sub(
        r"(\b(?:farmer|ryot|grower)\s*(?:no\.?|number|id|#)?\s*[:#-]?\s*)\d{3,10}\b",
        r"\1[REDACTED]",
        question,
        flags=re.IGNORECASE,
    )
    return sanitized[:200]


def log_cache_request_metrics(
    *,
    cache_status: str,
    similarity_score: float | None = None,
    matched_cached_question: str | None = None,
    cache_lookup_ms: int = 0,
    sql_generation_ms: int = 0,
    sql_execution_ms: int = 0,
    answer_generation_ms: int = 0,
    total_response_ms: int = 0,
    intent: str | None = None,
    match_type: str | None = None,
    rejection_reason: str | None = None,
) -> dict[str, Any]:
    """
    Emit a structured JSON log record for every user request (HIT or MISS)
    without logging SQL result rows or confidential farmer information.
    """
    payload = {
        "event": "semantic_cache_metrics",
        "cache_status": cache_status,
        "similarity_score": round(float(similarity_score), 4) if similarity_score is not None else None,
        "matched_cached_question": _sanitize_question_for_log(matched_cached_question),
        "match_type": match_type,
        "intent": intent,
        "rejection_reason": rejection_reason,
        "cache_lookup_ms": int(cache_lookup_ms or 0),
        "sql_generation_ms": int(sql_generation_ms or 0),
        "sql_execution_ms": int(sql_execution_ms or 0),
        "answer_generation_ms": int(answer_generation_ms or 0),
        "total_response_ms": int(total_response_ms or 0),
    }
    logger.info("SEMANTIC_CACHE %s", json.dumps(payload, ensure_ascii=False))
    return payload


# ============================================================================
# 6. SEMANTIC CACHE SERVICE (POSTGRESQL + PGVECTOR / ARRAY SUPPORT)
# ============================================================================

class SemanticCacheService:
    """
    Reusable PostgreSQL semantic caching service.
    Reuses the existing SQLAlchemy PostgreSQL engine without modifying any
    existing chat-history tables.
    """

    def __init__(
        self,
        engine: Engine | None = None,
        config: SemanticCacheConfig | None = None,
        auto_migrate: bool = True,
        embedding_fn=None,
    ):
        self.engine = engine
        self.config = config or SemanticCacheConfig.from_env()
        self._embedding_fn = embedding_fn or generate_question_embedding
        self.schema: str = self.config.schema or os.getenv("POSTGRES_SCHEMA", "ssl_ai2")
        self.pgvector_enabled: bool = False
        self._ready: bool = False

        if self.engine is not None and self.config.enabled:
            self._initialize_storage(auto_migrate=auto_migrate)

    def _initialize_storage(self, auto_migrate: bool = True) -> None:
        """
        Verify or migrate the `semantic_cache` table in PostgreSQL and detect
        whether `pgvector` is active. Never raises on startup if PostgreSQL is down.
        """
        try:
            from migrations.run_migrations import (
                resolve_writable_cache_schema,
                run_semantic_cache_migration,
            )

            preferred = self.config.schema or None
            if auto_migrate:
                res = run_semantic_cache_migration(engine=self.engine, schema=preferred)
                self.schema = res["schema"]
                self.pgvector_enabled = bool(res.get("pgvector_enabled", False))
                self._ready = True
            else:
                self.schema = resolve_writable_cache_schema(self.engine, preferred_schema=preferred)
                with self.engine.connect() as conn:
                    col_udt = conn.execute(
                        text(
                            """
                            SELECT udt_name
                            FROM information_schema.columns
                            WHERE table_schema = :s
                              AND table_name = 'semantic_cache'
                              AND column_name = 'question_embedding'
                            """
                        ),
                        {"s": self.schema},
                    ).scalar()
                    if col_udt:
                        self.pgvector_enabled = (col_udt == "vector")
                        self._ready = True
        except Exception as exc:
            logger.warning(
                "SemanticCacheService initialization deferred (PostgreSQL unavailable or permission limited): %s",
                exc,
            )
            self._ready = False

    @property
    def table_fqn(self) -> str:
        # Schema name validated to safe SQL identifier characters only
        safe_schema = re.sub(r"[^A-Za-z0-9_]", "", self.schema) or "ssl_ai"
        return f'"{safe_schema}"."semantic_cache"'

    def _ensure_ready(self) -> bool:
        if not self.config.enabled or self.engine is None:
            return False
        if not self._ready:
            self._initialize_storage(auto_migrate=True)
        return self._ready

    def _embed(self, text_value: str) -> list[float] | None:
        if self._embedding_fn is generate_question_embedding:
            return generate_question_embedding(text_value, config=self.config)
        # Support custom injected embedding function (e.g. unit tests)
        try:
            return self._embedding_fn(text_value)
        except TypeError:
            return self._embedding_fn(text_value, self.config)

    @staticmethod
    def _format_vector_literal(embedding: list[float]) -> str:
        return "[" + ",".join(f"{float(v):.8f}" for v in embedding) + "]"

    @staticmethod
    def _row_to_entry(row: Any) -> dict[str, Any]:
        mapping = dict(row._mapping)
        for json_col in ("entities", "query_result", "data_scope"):
            val = mapping.get(json_col)
            if isinstance(val, str):
                try:
                    mapping[json_col] = json.loads(val)
                except Exception:
                    pass
        if mapping.get("id") is not None:
            mapping["id"] = str(mapping["id"])
        return mapping

    # ------------------------------------------------------------------
    # CORE SYNC API
    # ------------------------------------------------------------------

    def search_semantic_cache(
        self,
        question: str,
        active_filters: dict[str, Any] | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """
        Look up a matching, non-expired, strictly validated answer in PostgreSQL
        BEFORE schema retrieval, LLM invocation, SQL generation, or SQL execution.

        Returns a dict with:
            hit: bool
            cache_status: "HIT" | "MISS" | "BYPASS" | "UNAVAILABLE"
            entry: dict | None
            similarity_score: float | None
            matched_question: str | None
            match_type: "exact_normalized" | "semantic_vector" | None
            rejection_reason: str | None
            cache_lookup_ms: int
            metadata: dict
        """
        t0 = time.perf_counter()
        meta = extract_question_metadata(
            question=question,
            active_filters=active_filters,
            config=self.config,
        )

        if not self.config.enabled:
            return {
                "hit": False,
                "cache_status": "BYPASS",
                "entry": None,
                "similarity_score": None,
                "matched_question": None,
                "match_type": None,
                "rejection_reason": "cache_disabled",
                "cache_lookup_ms": int((time.perf_counter() - t0) * 1000),
                "metadata": meta,
            }

        if meta["data_scope"].get("force_refresh"):
            return {
                "hit": False,
                "cache_status": "BYPASS",
                "entry": None,
                "similarity_score": None,
                "matched_question": None,
                "match_type": None,
                "rejection_reason": "force_refresh_requested",
                "cache_lookup_ms": int((time.perf_counter() - t0) * 1000),
                "metadata": meta,
            }

        if not self._ensure_ready():
            return {
                "hit": False,
                "cache_status": "UNAVAILABLE",
                "entry": None,
                "similarity_score": None,
                "matched_question": None,
                "match_type": None,
                "rejection_reason": "postgres_cache_unavailable",
                "cache_lookup_ms": int((time.perf_counter() - t0) * 1000),
                "metadata": meta,
            }

        now_utc = now or datetime.now(timezone.utc)
        norm_q = meta["normalized_question"]
        intent = meta["intent"]
        last_rejection: str | None = None
        best_rejected_sim: float | None = None

        try:
            with self.engine.connect() as conn:
                # ----------------------------------------------------------
                # Phase A: Fast exact normalized_question lookup (0 embedding cost)
                # ----------------------------------------------------------
                exact_rows = conn.execute(
                    text(
                        f"""
                        SELECT id, question, normalized_question, intent, entities,
                               generated_sql, query_result, final_answer, data_scope,
                               created_at, expires_at, last_accessed_at, hit_count, source
                        FROM {self.table_fqn}
                        WHERE normalized_question = :nq
                          AND expires_at > :now_utc
                        ORDER BY created_at DESC
                        LIMIT 5
                        """
                    ),
                    {"nq": norm_q, "now_utc": now_utc},
                ).fetchall()

                for row in exact_rows:
                    entry = self._row_to_entry(row)
                    ok, reason = validate_cache_match(
                        incoming_meta=meta,
                        cached_entry=entry,
                        similarity=1.0,
                        similarity_threshold=self.config.similarity_threshold,
                        now=now_utc,
                    )
                    if ok:
                        return {
                            "hit": True,
                            "cache_status": "HIT",
                            "entry": entry,
                            "similarity_score": 1.0,
                            "matched_question": entry.get("question"),
                            "match_type": "exact_normalized",
                            "rejection_reason": None,
                            "cache_lookup_ms": int((time.perf_counter() - t0) * 1000),
                            "metadata": meta,
                        }
                    last_rejection = reason
                    best_rejected_sim = 1.0

                # ----------------------------------------------------------
                # Phase B: Semantic vector similarity lookup
                # First check whether any active candidates exist for this intent
                # so cold/empty intents avoid unnecessary embedding roundtrips!
                # ----------------------------------------------------------
                active_count = conn.execute(
                    text(
                        f"""
                        SELECT COUNT(1)
                        FROM {self.table_fqn}
                        WHERE intent = :intent
                          AND expires_at > :now_utc
                          AND question_embedding IS NOT NULL
                          AND embedding_model = :model
                        """
                    ),
                    {
                        "intent": intent,
                        "now_utc": now_utc,
                        "model": self.config.embedding_model,
                    },
                ).scalar() or 0

                if active_count == 0:
                    return {
                        "hit": False,
                        "cache_status": "MISS",
                        "entry": None,
                        "similarity_score": best_rejected_sim,
                        "matched_question": None,
                        "match_type": None,
                        "rejection_reason": last_rejection or "no_active_candidates_for_intent",
                        "cache_lookup_ms": int((time.perf_counter() - t0) * 1000),
                        "metadata": meta,
                    }

                query_embedding = self._embed(norm_q)
                if not query_embedding:
                    return {
                        "hit": False,
                        "cache_status": "MISS",
                        "entry": None,
                        "similarity_score": None,
                        "matched_question": None,
                        "match_type": None,
                        "rejection_reason": "embedding_service_unavailable",
                        "cache_lookup_ms": int((time.perf_counter() - t0) * 1000),
                        "metadata": meta,
                    }

                ranked_candidates: list[tuple[float, dict[str, Any]]] = []

                if self.pgvector_enabled:
                    vec_lit = self._format_vector_literal(query_embedding)
                    cand_rows = conn.execute(
                        text(
                            f"""
                            SELECT id, question, normalized_question, intent, entities,
                                   generated_sql, query_result, final_answer, data_scope,
                                   created_at, expires_at, last_accessed_at, hit_count, source,
                                   1 - (question_embedding <=> CAST(:qvec AS vector)) AS similarity
                            FROM {self.table_fqn}
                            WHERE intent = :intent
                              AND expires_at > :now_utc
                              AND question_embedding IS NOT NULL
                              AND embedding_model = :model
                            ORDER BY question_embedding <=> CAST(:qvec AS vector) ASC
                            LIMIT :top_k
                            """
                        ),
                        {
                            "qvec": vec_lit,
                            "intent": intent,
                            "now_utc": now_utc,
                            "model": self.config.embedding_model,
                            "top_k": self.config.top_k_candidates,
                        },
                    ).fetchall()
                    for row in cand_rows:
                        entry = self._row_to_entry(row)
                        sim = float(entry.pop("similarity", 0.0) or 0.0)
                        ranked_candidates.append((sim, entry))
                else:
                    cand_rows = conn.execute(
                        text(
                            f"""
                            SELECT id, question, normalized_question, question_embedding,
                                   intent, entities, generated_sql, query_result,
                                   final_answer, data_scope, created_at, expires_at,
                                   last_accessed_at, hit_count, source
                            FROM {self.table_fqn}
                            WHERE intent = :intent
                              AND expires_at > :now_utc
                              AND question_embedding IS NOT NULL
                              AND embedding_model = :model
                            ORDER BY last_accessed_at DESC
                            LIMIT :max_scan
                            """
                        ),
                        {
                            "intent": intent,
                            "now_utc": now_utc,
                            "model": self.config.embedding_model,
                            "max_scan": self.config.max_scan_candidates,
                        },
                    ).fetchall()
                    for row in cand_rows:
                        entry = self._row_to_entry(row)
                        cand_emb = entry.pop("question_embedding", None)
                        if not cand_emb:
                            continue
                        sim = cosine_similarity(query_embedding, cand_emb)
                        ranked_candidates.append((sim, entry))
                    ranked_candidates.sort(key=lambda pair: pair[0], reverse=True)
                    ranked_candidates = ranked_candidates[: self.config.top_k_candidates]

                # Evaluate ranked candidates against ALL 7 validation rules
                for sim, entry in ranked_candidates:
                    if sim < self.config.similarity_threshold:
                        if best_rejected_sim is None:
                            best_rejected_sim = sim
                            last_rejection = f"similarity_below_threshold ({sim:.4f} < {self.config.similarity_threshold:.4f})"
                        break

                    ok, reason = validate_cache_match(
                        incoming_meta=meta,
                        cached_entry=entry,
                        similarity=sim,
                        similarity_threshold=self.config.similarity_threshold,
                        now=now_utc,
                    )
                    if ok:
                        return {
                            "hit": True,
                            "cache_status": "HIT",
                            "entry": entry,
                            "similarity_score": round(sim, 4),
                            "matched_question": entry.get("question"),
                            "match_type": "semantic_vector",
                            "rejection_reason": None,
                            "cache_lookup_ms": int((time.perf_counter() - t0) * 1000),
                            "metadata": meta,
                        }
                    if best_rejected_sim is None or sim > best_rejected_sim:
                        best_rejected_sim = sim
                        last_rejection = reason

        except Exception as exc:
            logger.warning("Semantic cache search failed (falling back to normal workflow): %s", exc)
            return {
                "hit": False,
                "cache_status": "UNAVAILABLE",
                "entry": None,
                "similarity_score": None,
                "matched_question": None,
                "match_type": None,
                "rejection_reason": f"db_error: {type(exc).__name__}",
                "cache_lookup_ms": int((time.perf_counter() - t0) * 1000),
                "metadata": meta,
            }

        return {
            "hit": False,
            "cache_status": "MISS",
            "entry": None,
            "similarity_score": round(best_rejected_sim, 4) if best_rejected_sim is not None else None,
            "matched_question": None,
            "match_type": None,
            "rejection_reason": last_rejection or "no_matching_candidate",
            "cache_lookup_ms": int((time.perf_counter() - t0) * 1000),
            "metadata": meta,
        }

    def save_semantic_cache(
        self,
        *,
        question: str,
        final_answer: str,
        generated_sql: str | None = None,
        query_result: dict[str, Any] | list[Any] | None = None,
        intent_hint: str | None = None,
        active_filters: dict[str, Any] | None = None,
        source: str | None = None,
        ttl_seconds: int | None = None,
        now: datetime | None = None,
    ) -> str | None:
        """
        Save a validated query result and final natural-language answer into
        PostgreSQL `semantic_cache` for future reuse.
        Returns the cache entry UUID string, or None if skipped/unavailable.
        """
        if not self.config.enabled or not question or not (final_answer or "").strip():
            return None
        if not self._ensure_ready():
            return None

        meta = extract_question_metadata(
            question=question,
            intent_hint=intent_hint,
            sql=generated_sql,
            active_filters=active_filters,
            config=self.config,
        )

        # Do not cache force-refresh queries
        if meta["data_scope"].get("force_refresh"):
            return None

        # Safeguard: Do not cache query if it has grouping entities but lacks GROUP BY in SQL
        if meta.get("entities", {}).get("group_by") and generated_sql:
            if "GROUP BY" not in generated_sql.upper():
                logger.warning("Skipping semantic cache save: query has group_by entities but SQL lacks GROUP BY.")
                return None

        now_utc = now or datetime.now(timezone.utc)
        eff_ttl = int(ttl_seconds if ttl_seconds is not None else meta["data_scope"]["ttl_seconds"])
        expires_at = now_utc + timedelta(seconds=max(1, eff_ttl))

        norm_q = meta["normalized_question"]
        embedding = self._embed(norm_q)
        emb_dim = len(embedding) if embedding else 0

        # Persist sub_intent inside data_scope for exact validation on retrieval
        data_scope = dict(meta["data_scope"])
        data_scope["sub_intent"] = meta.get("sub_intent")
        data_scope["intent_hint"] = intent_hint

        # Cap oversized result payloads so JSONB stays lean
        safe_query_result = query_result
        if isinstance(query_result, dict) and isinstance(query_result.get("rows"), list):
            rows = query_result["rows"]
            if len(rows) > self.config.max_cached_result_rows:
                safe_query_result = {
                    **query_result,
                    "rows": rows[: self.config.max_cached_result_rows],
                    "truncated": True,
                }

        entities_json = json.dumps(meta["entities"], ensure_ascii=False, default=str)
        scope_json = json.dumps(data_scope, ensure_ascii=False, default=str)
        result_json = (
            json.dumps(safe_query_result, ensure_ascii=False, default=str)
            if safe_query_result is not None
            else None
        )

        try:
            with self.engine.begin() as conn:
                # Upsert / deduplicate on (normalized_question, intent, entities)
                existing_id = conn.execute(
                    text(
                        f"""
                        SELECT id
                        FROM {self.table_fqn}
                        WHERE normalized_question = :nq
                          AND intent = :intent
                          AND entities = CAST(:entities AS jsonb)
                        ORDER BY created_at DESC
                        LIMIT 1
                        """
                    ),
                    {
                        "nq": norm_q,
                        "intent": meta["intent"],
                        "entities": entities_json,
                    },
                ).scalar()

                if self.pgvector_enabled:
                    emb_param = self._format_vector_literal(embedding) if embedding else None
                    emb_sql_expr = "CAST(:embedding AS vector)"
                else:
                    emb_param = embedding
                    emb_sql_expr = ":embedding"

                if existing_id:
                    conn.execute(
                        text(
                            f"""
                            UPDATE {self.table_fqn}
                            SET question = :question,
                                question_embedding = {emb_sql_expr},
                                embedding_model = :emb_model,
                                embedding_dim = :emb_dim,
                                generated_sql = :generated_sql,
                                query_result = CAST(:query_result AS jsonb),
                                final_answer = :final_answer,
                                data_scope = CAST(:data_scope AS jsonb),
                                created_at = :now_utc,
                                expires_at = :expires_at,
                                last_accessed_at = :now_utc,
                                source = :source
                            WHERE id = :id
                            """
                        ),
                        {
                            "id": existing_id,
                            "question": question.strip(),
                            "embedding": emb_param,
                            "emb_model": self.config.embedding_model,
                            "emb_dim": emb_dim,
                            "generated_sql": generated_sql,
                            "query_result": result_json,
                            "final_answer": final_answer,
                            "data_scope": scope_json,
                            "now_utc": now_utc,
                            "expires_at": expires_at,
                            "source": source,
                        },
                    )
                    return str(existing_id)

                new_id = uuid.uuid4()
                conn.execute(
                    text(
                        f"""
                        INSERT INTO {self.table_fqn} (
                            id, question, normalized_question, question_embedding,
                            embedding_model, embedding_dim, intent, entities,
                            generated_sql, query_result, final_answer, data_scope,
                            created_at, expires_at, last_accessed_at, hit_count, source
                        )
                        VALUES (
                            :id, :question, :nq, {emb_sql_expr},
                            :emb_model, :emb_dim, :intent, CAST(:entities AS jsonb),
                            :generated_sql, CAST(:query_result AS jsonb), :final_answer,
                            CAST(:data_scope AS jsonb),
                            :now_utc, :expires_at, :now_utc, 0, :source
                        )
                        """
                    ),
                    {
                        "id": new_id,
                        "question": question.strip(),
                        "nq": norm_q,
                        "embedding": emb_param,
                        "emb_model": self.config.embedding_model,
                        "emb_dim": emb_dim,
                        "intent": meta["intent"],
                        "entities": entities_json,
                        "generated_sql": generated_sql,
                        "query_result": result_json,
                        "final_answer": final_answer,
                        "data_scope": scope_json,
                        "now_utc": now_utc,
                        "expires_at": expires_at,
                        "source": source,
                    },
                )
                return str(new_id)
        except Exception as exc:
            logger.warning("Failed to save semantic cache entry (non-fatal): %s", exc)
            return None

    def update_cache_hit_count(self, entry_id: str | uuid.UUID) -> bool:
        """
        Increment hit_count and refresh last_accessed_at for a matched cache entry.
        """
        if not entry_id or not self._ensure_ready():
            return False
        try:
            with self.engine.begin() as conn:
                res = conn.execute(
                    text(
                        f"""
                        UPDATE {self.table_fqn}
                        SET hit_count = hit_count + 1,
                            last_accessed_at = :now_utc
                        WHERE id = :id
                        """
                    ),
                    {"id": str(entry_id), "now_utc": datetime.now(timezone.utc)},
                )
                return bool(res.rowcount and res.rowcount > 0)
        except Exception as exc:
            logger.warning("Failed to update cache hit count for %s: %s", entry_id, exc)
            return False

    def invalidate_cache(
        self,
        *,
        table_name: str | None = None,
        intent: str | None = None,
        unit: str | None = None,
        division: str | None = None,
        financial_year: str | None = None,
        season: str | None = None,
        source: str | None = None,
        expired_only: bool = False,
        all_entries: bool = False,
    ) -> int:
        """
        Invalidate cache entries selectively (by SQL source table, intent, unit,
        division, FY, season, source conversation, or expiration) or clear all.
        Never affects chat history tables.
        Returns number of removed entries.
        """
        if not self._ensure_ready():
            return 0

        clauses: list[str] = []
        params: dict[str, Any] = {}

        if all_entries:
            clauses = ["TRUE"]
        else:
            if expired_only:
                clauses.append("expires_at <= :now_utc")
                params["now_utc"] = datetime.now(timezone.utc)
            if table_name:
                clean_tbl = table_name.strip().lower().replace("[", "").replace("]", "")
                if "." not in clean_tbl and (clean_tbl.startswith("mis_") or clean_tbl.startswith("trn_")):
                    clean_tbl = f"dbo.{clean_tbl}"
                clauses.append(
                    "(data_scope->'sql_tables' @> CAST(:tbl_json AS jsonb) "
                    "OR data_scope->'inferred_tables' @> CAST(:tbl_json AS jsonb))"
                )
                params["tbl_json"] = json.dumps([clean_tbl])
            if intent:
                clauses.append("intent = :intent")
                params["intent"] = intent.strip()
            if unit:
                clauses.append("entities->'units' @> CAST(:unit_json AS jsonb)")
                params["unit_json"] = json.dumps([unit.strip().upper()])
            if division:
                clauses.append("entities->'divisions' @> CAST(:div_json AS jsonb)")
                params["div_json"] = json.dumps([division.strip().upper()])
            if financial_year:
                fy_clean = financial_year.strip()
                m = re.match(r"^(?:fy\s*)?(\d{2,4})(?:\s*[-/]\s*(\d{2,4}))?$", fy_clean, re.IGNORECASE)
                if m:
                    fy_clean = _canonical_fy_pair(m.group(1), m.group(2))
                clauses.append("entities->'financial_years' @> CAST(:fy_json AS jsonb)")
                params["fy_json"] = json.dumps([fy_clean])
            if season:
                clauses.append("entities->'seasons' @> CAST(:season_json AS jsonb)")
                params["season_json"] = json.dumps([str(season).strip()])
            if source:
                clauses.append("source = :source")
                params["source"] = source.strip()

        if not clauses:
            return 0

        where_sql = " AND ".join(clauses)
        try:
            with self.engine.begin() as conn:
                res = conn.execute(
                    text(f"DELETE FROM {self.table_fqn} WHERE {where_sql}"),
                    params,
                )
                deleted = int(res.rowcount or 0)
                logger.info(
                    "Invalidated %d semantic_cache entries (filters=%s)",
                    deleted,
                    list(params.keys()) if not all_entries else ["ALL"],
                )
                return deleted
        except Exception as exc:
            logger.warning("Failed to invalidate semantic cache: %s", exc)
            return 0

    def get_cache_stats(self) -> dict[str, Any]:
        """Return operational metrics for the semantic cache (no sensitive query rows)."""
        if not self._ensure_ready():
            return {
                "enabled": self.config.enabled,
                "available": False,
                "schema": self.schema,
                "pgvector_enabled": self.pgvector_enabled,
            }
        try:
            now_utc = datetime.now(timezone.utc)
            with self.engine.connect() as conn:
                row = conn.execute(
                    text(
                        f"""
                        SELECT
                            COUNT(*) AS total_entries,
                            COUNT(*) FILTER (WHERE expires_at > :now_utc) AS active_entries,
                            COUNT(*) FILTER (WHERE expires_at <= :now_utc) AS expired_entries,
                            COALESCE(SUM(hit_count), 0) AS total_hits
                        FROM {self.table_fqn}
                        """
                    ),
                    {"now_utc": now_utc},
                ).fetchone()
                return {
                    "enabled": self.config.enabled,
                    "available": True,
                    "schema": self.schema,
                    "table": f"{self.schema}.semantic_cache",
                    "pgvector_enabled": self.pgvector_enabled,
                    "embedding_provider": self.config.embedding_provider,
                    "embedding_model": self.config.embedding_model,
                    "similarity_threshold": self.config.similarity_threshold,
                    "total_entries": int(row.total_entries or 0),
                    "active_entries": int(row.active_entries or 0),
                    "expired_entries": int(row.expired_entries or 0),
                    "total_hits": int(row.total_hits or 0),
                    "ttl_config_seconds": {
                        "historical": self.config.ttl_historical_seconds,
                        "current_crushing": self.config.ttl_current_crushing_seconds,
                        "current_registration": self.config.ttl_current_registration_seconds,
                        "summary": self.config.ttl_summary_seconds,
                        "default": self.config.ttl_default_seconds,
                    },
                }
        except Exception as exc:
            logger.warning("Failed to read semantic cache stats: %s", exc)
            return {
                "enabled": self.config.enabled,
                "available": False,
                "error": str(exc),
            }

    # ------------------------------------------------------------------
    # ASYNC WRAPPERS FOR NON-BLOCKING FASTAPI ASYNC ENDPOINTS
    # ------------------------------------------------------------------

    async def async_search_semantic_cache(
        self,
        question: str,
        active_filters: dict[str, Any] | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            self.search_semantic_cache,
            question,
            active_filters,
            now,
        )

    async def async_save_semantic_cache(self, **kwargs: Any) -> str | None:
        return await asyncio.to_thread(self.save_semantic_cache, **kwargs)

    async def async_update_cache_hit_count(self, entry_id: str | uuid.UUID) -> bool:
        return await asyncio.to_thread(self.update_cache_hit_count, entry_id)

    async def async_invalidate_cache(self, **kwargs: Any) -> int:
        return await asyncio.to_thread(self.invalidate_cache, **kwargs)

    async def async_get_cache_stats(self) -> dict[str, Any]:
        return await asyncio.to_thread(self.get_cache_stats)


# ============================================================================
# MODULE-LEVEL CONVENIENCE FUNCTIONS (REUSABLE API)
# ============================================================================

_default_cache_service: SemanticCacheService | None = None


def configure_default_semantic_cache(service: SemanticCacheService) -> None:
    global _default_cache_service
    _default_cache_service = service


def get_default_semantic_cache() -> SemanticCacheService | None:
    return _default_cache_service


def search_semantic_cache(
    question: str,
    *,
    service: SemanticCacheService | None = None,
    active_filters: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    svc = service or _default_cache_service
    if svc is None:
        return {
            "hit": False,
            "cache_status": "UNAVAILABLE",
            "entry": None,
            "similarity_score": None,
            "matched_question": None,
            "match_type": None,
            "rejection_reason": "semantic_cache_not_configured",
            "cache_lookup_ms": 0,
            "metadata": extract_question_metadata(question, active_filters=active_filters),
        }
    return svc.search_semantic_cache(question=question, active_filters=active_filters, now=now)


def save_semantic_cache(
    *,
    question: str,
    final_answer: str,
    generated_sql: str | None = None,
    query_result: dict[str, Any] | list[Any] | None = None,
    intent_hint: str | None = None,
    active_filters: dict[str, Any] | None = None,
    source: str | None = None,
    ttl_seconds: int | None = None,
    service: SemanticCacheService | None = None,
) -> str | None:
    svc = service or _default_cache_service
    if svc is None:
        return None
    return svc.save_semantic_cache(
        question=question,
        final_answer=final_answer,
        generated_sql=generated_sql,
        query_result=query_result,
        intent_hint=intent_hint,
        active_filters=active_filters,
        source=source,
        ttl_seconds=ttl_seconds,
    )


def update_cache_hit_count(
    entry_id: str | uuid.UUID,
    *,
    service: SemanticCacheService | None = None,
) -> bool:
    svc = service or _default_cache_service
    if svc is None:
        return False
    return svc.update_cache_hit_count(entry_id)


def invalidate_cache(
    *,
    service: SemanticCacheService | None = None,
    **kwargs: Any,
) -> int:
    svc = service or _default_cache_service
    if svc is None:
        return 0
    return svc.invalidate_cache(**kwargs)
