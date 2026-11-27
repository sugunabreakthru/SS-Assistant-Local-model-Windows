"""
Data Availability and Coverage Service for Sakthi Sugars AI Assistant.
=====================================================================
Determines minimum and maximum available dates, calendar years, financial years,
and seasons directly from actual database metadata/data coverage and caches them.
Validates requested years and periods before calling the LLM to prevent
unnecessary LLM calls and hallucinations on unavailable data.
"""

from datetime import datetime
import logging
import time
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)


# Default verified fallbacks in case SQL Server is briefly offline or initializing
VERIFIED_COVERAGE_FALLBACK = {
    "cane_crushing": {
        "min_year": 2023,
        "max_year": 2026,
        "min_season": 2023,
        "max_season": 2026,
        "min_date": "2023-10-04",
        "max_date": "2026-09-09",
        "available_fys": ["2023-24", "2024-25", "2025-26", "2026-27"],
    },
    "cane_supply": {
        "min_year": 2023,
        "max_year": 2026,
        "min_season": 2023,
        "max_season": 2026,
        "min_date": "2023-10-04",
        "max_date": "2026-09-09",
        "available_fys": ["2023-24", "2024-25", "2025-26", "2026-27"],
    },
    "cane_registration": {
        "min_year": 2017,
        "max_year": 2026,
        "min_season": 2017,
        "max_season": 2026,
        "min_date": "2022-10-01",
        "max_date": "2026-09-09",
        "available_fys": ["2022-23", "2023-24", "2024-25", "2025-26", "2026-27"],
    },
    "plotwise_supply": {
        "min_year": 2022,
        "max_year": 2026,
        "min_season": 2022,
        "max_season": 2026,
        "available_fys": ["2022-23", "2023-24", "2024-25", "2025-26", "2026-27"],
    },
    "rainfall_weather": {
        "min_year": 2020,
        "max_year": 2026,
        "min_season": 2020,
        "max_season": 2026,
        "min_date": "2021-10-01",
        "max_date": "2026-09-03",
        "available_fys": ["2021-22", "2022-23", "2023-24", "2024-25", "2025-26"],
    },
    "historical_sugar_recovery_rate": {
        "min_year": 2021,
        "max_year": 2026,
        "min_season": 2021,
        "max_season": 2026,
        "available_years": [2021, 2022, 2023, 2024, 2025, 2026],
    },
    "default": {
        "min_year": 2023,
        "max_year": 2026,
        "min_season": 2023,
        "max_season": 2026,
    },
}


class DataAvailabilityService:
    """
    Data Coverage and Availability Gatekeeper.
    Queries and caches real database coverage ranges so queries for unavailable periods
    (e.g., year 2030, or year 2005) are intercepted deterministically without calling LLM.
    """

    CACHE_TTL_SECONDS = 3600  # 1 hour

    def __init__(self, engine: Engine | None = None):
        self._engine = engine
        self._coverage_cache: dict[str, Any] = {}
        self._last_refresh = 0.0

    @property
    def engine(self) -> Engine | None:
        if self._engine is None:
            try:
                from database import create_db_engine
                self._engine = create_db_engine()
            except Exception as exc:
                logger.warning(f"DataAvailabilityService could not initialize db engine: {exc}")
        return self._engine

    def refresh_coverage(self, force: bool = False) -> dict[str, Any]:
        """
        Query actual database tables to determine coverage periods.
        """
        now = time.time()
        if not force and self._coverage_cache and (now - self._last_refresh < self.CACHE_TTL_SECONDS):
            return self._coverage_cache

        eng = self.engine
        if not eng:
            self._coverage_cache = VERIFIED_COVERAGE_FALLBACK
            self._last_refresh = now
            return self._coverage_cache

        new_coverage = dict(VERIFIED_COVERAGE_FALLBACK)
        try:
            with eng.connect() as conn:
                # 1. mis_cms_weighment
                try:
                    res = conn.execute(
                        text("SELECT MIN(WeighmentDate), MAX(WeighmentDate), MIN(wgt_season), MAX(wgt_season) FROM dbo.mis_cms_weighment")
                    ).fetchone()
                    if res and res[0] and res[1]:
                        min_d, max_d, min_s, max_s = res
                        min_y = min_d.year
                        max_y = max_d.year
                        # Note: weighments recorded up to Sept 2026 represent current season 2026
                        eff_max_s = max(int(max_s or 2025), max_y)
                        new_coverage["cane_crushing"] = {
                            "min_year": min_y,
                            "max_year": max_y,
                            "min_season": int(min_s or 2023),
                            "max_season": eff_max_s,
                            "min_date": min_d.strftime("%Y-%m-%d"),
                            "max_date": max_d.strftime("%Y-%m-%d"),
                            "available_fys": [f"{y}-{str(y+1)[2:]}" for y in range(min_y, max_y + 1)],
                        }
                        new_coverage["cane_supply"] = new_coverage["cane_crushing"]
                except Exception as e:
                    logger.debug(f"Weighment coverage query: {e}")

                # 2. MIS_CMS_Registration
                try:
                    res = conn.execute(
                        text("SELECT MIN(RegisteredDate), MAX(RegisteredDate), MIN(season), MAX(season) FROM dbo.MIS_CMS_Registration")
                    ).fetchone()
                    if res and res[0] and res[1]:
                        min_d, max_d, min_s, max_s = res
                        min_s_val = int(min_s or 2017)
                        max_s_val = int(max_s or 2026)
                        new_coverage["cane_registration"] = {
                            "min_year": min_s_val,
                            "max_year": max_s_val,
                            "min_season": min_s_val,
                            "max_season": max_s_val,
                            "min_date": min_d.strftime("%Y-%m-%d"),
                            "max_date": max_d.strftime("%Y-%m-%d"),
                            "available_fys": [f"{y}-{str(y+1)[2:]}" for y in range(min_d.year, max_d.year + 1)],
                        }
                except Exception as e:
                    logger.debug(f"Registration coverage query: {e}")

                # 3. MIS_CMS_Plotwise_Supply
                try:
                    res = conn.execute(
                        text("SELECT MIN(season), MAX(season) FROM dbo.MIS_CMS_Plotwise_Supply")
                    ).fetchone()
                    if res and res[0] and res[1]:
                        new_coverage["plotwise_supply"] = {
                            "min_year": int(res[0]),
                            "max_year": 2026,
                            "min_season": int(res[0]),
                            "max_season": 2026,
                        }
                except Exception as e:
                    logger.debug(f"Plotwise supply coverage query: {e}")

                # 4. MIS_Rainfall_data
                try:
                    res = conn.execute(
                        text("SELECT MIN(DocumentDate), MAX(DocumentDate), MIN(season), MAX(season) FROM dbo.MIS_Rainfall_data")
                    ).fetchone()
                    if res and res[0] and res[1]:
                        min_d, max_d, min_s, max_s = res
                        new_coverage["rainfall_weather"] = {
                            "min_year": min_d.year,
                            "max_year": max_d.year,
                            "min_season": int(min_s or 2020),
                            "max_season": int(max_s or 2026),
                            "min_date": min_d.strftime("%Y-%m-%d"),
                            "max_date": max_d.strftime("%Y-%m-%d"),
                        }
                except Exception as e:
                    logger.debug(f"Rainfall coverage query: {e}")

            self._coverage_cache = new_coverage
            self._last_refresh = now
            logger.info("Database data coverage bounds refreshed successfully.")
        except Exception as exc:
            logger.warning(f"Database coverage refresh failed: {exc}. Using fallback bounds.")
            self._coverage_cache = VERIFIED_COVERAGE_FALLBACK
            self._last_refresh = now

        return self._coverage_cache

    def get_coverage(self, domain: str = "cane_crushing") -> dict[str, Any]:
        """
        Get cached or fresh coverage bounds for a given domain.
        """
        all_cov = self.refresh_coverage()
        return all_cov.get(domain) or all_cov.get("default", VERIFIED_COVERAGE_FALLBACK["default"])

    def validate_data_availability(
        self,
        domain: str,
        year: Optional[int] = None,
        season: Optional[int] = None,
        financial_year: Optional[str] = None,
        date_str: Optional[str] = None,
        is_future: bool = False,
    ) -> tuple[bool, str, dict[str, Any]]:
        """
        Validates if requested period exists within actual database bounds.

        Returns:
            (is_available: bool, explanation: str, coverage_metadata: dict)
        """
        cov = self.get_coverage(domain)
        min_y = cov.get("min_year", 2023)
        max_y = cov.get("max_year", 2026)
        min_s = cov.get("min_season", 2023)
        max_s = cov.get("max_season", 2026)

        domain_label = domain.replace("_", " ").title()
        if domain in ["cane_crushing", "cane_supply"]:
            domain_label = "Cane crushing"
        elif domain == "cane_registration":
            domain_label = "Cane registration"
        elif domain == "plotwise_supply":
            domain_label = "Yield"
        elif domain == "rainfall_weather":
            domain_label = "Rainfall"
        elif domain == "historical_sugar_recovery_rate":
            domain_label = "Sugar recovery rate"
        elif domain == "default":
            domain_label = "Operational"

        # 1. Validate requested Season
        if season is not None:
            if season > max_s or season < min_s:
                msg = (
                    f"{domain_label} data for season {season} is not available in the current database. "
                    f"Data is available only from season {min_s} to {max_s}."
                )
                return False, msg, {"requested": f"Season {season}", "max_available": max_s, "min_available": min_s}

        # 2. Validate requested Year (Calendar / General)
        if year is not None:
            if year > max_y or year < min_y:
                msg = (
                    f"{domain_label} data for {year} is not available in the current database. "
                    f"Data is available only from {min_y} to {max_y}."
                )
                return False, msg, {"requested": str(year), "max_available": max_y, "min_available": min_y}

        # 3. Validate Futuristic / Prediction Queries (without specific year)
        if is_future:
            msg = (
                f"Future predictions and forecasts are not supported. "
                f"{domain_label} data is available only from {min_y} to {max_y}."
            )
            return False, msg, {"requested": "future", "max_available": max_y, "min_available": min_y}

        # 3. Validate requested Financial Year
        if financial_year:
            # Parse start year from '2024-25' or '2025'
            fy_clean = financial_year.replace("FY", "").replace("fy", "").strip()
            parts = fy_clean.split("-")
            try:
                fy_start = int(parts[0])
                if fy_start > max_y or fy_start < min_y:
                    msg = (
                        f"{domain_label} data for FY {financial_year} is not available in the current database. "
                        f"Data is available only from FY {min_y}-{str(min_y+1)[2:]} to FY {max_y}-{str(max_y+1)[2:]}."
                    )
                    return False, msg, {"requested": f"FY {financial_year}", "max_available": max_y, "min_available": min_y}
            except (ValueError, IndexError):
                pass

        # 4. Validate requested exact date
        if date_str:
            try:
                # Expect YYYY-MM-DD or DD/MM/YYYY
                dt = None
                if "-" in date_str:
                    dt = datetime.strptime(date_str, "%Y-%m-%d")
                elif "/" in date_str:
                    dt = datetime.strptime(date_str, "%d/%m/%Y")
                if dt:
                    if dt.year > max_y or dt.year < min_y:
                        msg = (
                            f"{domain_label} data for date {date_str} is not available in the current database. "
                            f"Data is available only from {min_y} to {max_y}."
                        )
                        return False, msg, {"requested": date_str, "max_available": max_y, "min_available": min_y}
            except Exception:
                pass

        return True, "Data is within available bounds.", cov


# Default singleton instance
data_availability_service = DataAvailabilityService()
