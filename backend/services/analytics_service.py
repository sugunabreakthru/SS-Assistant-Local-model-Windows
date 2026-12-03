"""
Executive Business Analytics Service for Sakthi Sugars AI Portal.
Computes live, database-driven analytics from SQL Server (MIS_AI) and verified
Annual Report recovery benchmarks for the Analytics workspace.
"""

from datetime import date, datetime
from decimal import Decimal
import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from business.filter_service import FilterResolutionService
from knowledge_base.analytics_kb import (
    ANALYTICS_FINANCING_CASE_SQL,
    ANALYTICS_FINANCING_ORDER,
    ANALYTICS_KNOWLEDGE_BASE,
    ANALYTICS_MONTH_ABBR,
    ANALYTICS_PERIOD_PRESETS,
    ANALYTICS_QUARTER_DEFS,
    ANALYTICS_SOURCE_NOTES,
    ANALYTICS_UNIT_LABELS,
    ANALYTICS_UNIT_SHORT_LABELS,
    get_analytics_annual_recovery_map,
    next_month_start,
    resolve_analytics_date_window,
)

logger = logging.getLogger(__name__)


def _sanitize_nested(value: Any) -> Any:
    """Recursively convert Decimals and date/datetime objects to JSON-safe Python primitives."""
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _sanitize_nested(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_nested(v) for v in value]
    return value


def _f(val: Any, decimals: int = 2) -> float:
    if val is None:
        return 0.0
    try:
        return round(float(val), decimals)
    except (TypeError, ValueError):
        return 0.0


def _i(val: Any) -> int:
    if val is None:
        return 0
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return 0


def _pct(num: float, den: float, decimals: int = 1) -> float:
    if not den or den <= 0:
        return 0.0
    return round((num / den) * 100.0, decimals)


def _season_label(season: int) -> str:
    return f"{season}–{str(season + 1)[-2:]}"


def _format_cr(rupees: float) -> float:
    return round(rupees / 10_000_000.0, 2)


def _format_date_label(dt: date | datetime | None) -> str:
    if not dt:
        return ""
    return f"{ANALYTICS_MONTH_ABBR[dt.month]} {dt.year}"


class AnalyticsService:
    """
    Provides filter metadata and live SQL Server business performance analytics
    governed by ANALYTICS_KNOWLEDGE_BASE ('analytics'), covering Season Progress,
    Target Achievement, Crushing/Yield Trends, Conversion Funnel, Key Insights,
    Target vs Actual, Division Ranking, Balance Area & Disposal Type,
    Multi-Season Comparison, Variety Performance, and Crop Loan & Ops Spend Overview.
    """

    knowledge_base = ANALYTICS_KNOWLEDGE_BASE

    def __init__(
        self,
        engine: Engine | None = None,
        filter_service: FilterResolutionService | None = None,
    ):
        self.engine = engine
        self.filter_service = filter_service

    # ------------------------------------------------------------------
    # Filter Metadata
    # ------------------------------------------------------------------

    def get_analytics_filters(self) -> dict[str, Any]:
        """Load available seasons, financial years, units, divisions, and months from MIS_AI."""
        if self.engine is None:
            raise RuntimeError("SQL Server database engine is not configured.")

        units_raw = self.filter_service.get_units() if self.filter_service else []
        divisions_raw = self.filter_service.get_divisions() if self.filter_service else []

        units = [
            {
                "label": u.get("label", u.get("value")),
                "value": u.get("value"),
                "code": u.get("code", u.get("value")),
                "is_all": bool(u.get("is_all", False)),
            }
            for u in units_raw
        ] or [{"label": "All Units", "value": "ALL", "code": "ALL", "is_all": True}]

        divisions = [
            {
                "label": "All Divisions",
                "value": "ALL",
                "code": "ALL",
                "unit_code": "ALL",
                "is_all": True,
            }
        ]
        seen_divs: set[tuple[str, str]] = set()
        for d in divisions_raw:
            if d.get("is_all") or d.get("is_all_units") or d.get("is_unit"):
                continue
            val = str(d.get("value", "")).strip()
            u_code = str(d.get("unit_code", "")).strip().upper()
            if val and (u_code, val) not in seen_divs:
                seen_divs.add((u_code, val))
                divisions.append(
                    {
                        "label": d.get("label", val),
                        "value": val,
                        "code": str(d.get("code", "")),
                        "unit_code": u_code,
                        "unit_name": d.get("unit_name", ANALYTICS_UNIT_LABELS.get(u_code, u_code)),
                        "is_all": False,
                    }
                )

        with self.engine.connect() as conn:
            wgt_seasons = {
                int(r[0])
                for r in conn.execute(
                    text("SELECT DISTINCT CAST(wgt_season AS INT) FROM dbo.mis_cms_weighment WHERE wgt_season IS NOT NULL")
                ).fetchall()
                if r[0]
            }
            reg_seasons = {
                int(r[0])
                for r in conn.execute(
                    text("SELECT DISTINCT CAST(season AS INT) FROM dbo.MIS_CMS_Registration WHERE season IS NOT NULL AND season >= 2022")
                ).fetchall()
                if r[0]
            }
            plot_seasons = {
                int(r[0])
                for r in conn.execute(
                    text("SELECT DISTINCT TRY_CAST(season AS INT) FROM dbo.MIS_CMS_Plotwise_Supply WHERE season IS NOT NULL")
                ).fetchall()
                if r[0]
            }
            fy_rows = conn.execute(
                text("""
                    SELECT DISTINCT CAST(FinancialYear AS INT) AS fy
                    FROM dbo.Trn_Date_Mst
                    WHERE FinancialYear IS NOT NULL
                      AND Trn_Date >= (SELECT MIN(RegisteredDate) FROM dbo.MIS_CMS_Registration WHERE season >= 2022)
                      AND Trn_Date <= DATEADD(month, 6, (SELECT MAX(RegisteredDate) FROM dbo.MIS_CMS_Registration))
                    ORDER BY fy DESC
                """)
            ).fetchall()
            year_rows = conn.execute(
                text("""
                    SELECT DISTINCT yr FROM (
                        SELECT YEAR(RegisteredDate) AS yr FROM dbo.MIS_CMS_Registration WHERE RegisteredDate IS NOT NULL AND season >= 2022
                        UNION
                        SELECT YEAR(WeighmentDate) AS yr FROM dbo.mis_cms_weighment WHERE WeighmentDate IS NOT NULL
                    ) AS y
                    WHERE yr IS NOT NULL
                    ORDER BY yr ASC
                """)
            ).fetchall()

        all_seasons = sorted(wgt_seasons | reg_seasons | plot_seasons, reverse=True)
        # Default to the latest season with active crushing/supply data (e.g. 2025)
        default_season = max(wgt_seasons) if wgt_seasons else (all_seasons[0] if all_seasons else 2025)

        seasons = []
        for s in all_seasons:
            has_crushing = s in wgt_seasons
            lbl = _season_label(s)
            if not has_crushing and s > default_season:
                lbl = f"{lbl} (Standing)"
            seasons.append(
                {
                    "value": s,
                    "label": lbl,
                    "has_crushing": has_crushing,
                    "is_default": s == default_season,
                }
            )

        financial_years = [{"value": "ALL", "label": "All (Match Season)"}]
        financial_year_items = []
        for r in fy_rows:
            if r[0]:
                fy = int(r[0])
                item = {"value": str(fy), "label": _season_label(fy)}
                financial_years.append(item)
                financial_year_items.append(item)

        years = [int(r[0]) for r in year_rows if r[0]]
        months = [{"value": m, "label": ANALYTICS_MONTH_ABBR[m]} for m in range(1, 13)]

        return _sanitize_nested(
            {
                "success": True,
                "default_season": default_season,
                "seasons": seasons,
                "financial_years": financial_years,
                "financial_year_items": financial_year_items,
                "quarters": ANALYTICS_QUARTER_DEFS,
                "units": units,
                "divisions": divisions,
                "periods": ANALYTICS_PERIOD_PRESETS,
                "years": years,
                "months": months,
            }
        )

    # ------------------------------------------------------------------
    # Period & Filter Resolution Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_date_window(
        season: int,
        financial_year: str,
        period: str,
        start_year: int | None,
        start_month: int | None,
        end_year: int | None,
        end_month: int | None,
        calendar_mode: str = "season",
        year: int | None = None,
    ) -> tuple[date | None, date | None]:
        return resolve_analytics_date_window(
            season,
            financial_year,
            period,
            start_year,
            start_month,
            end_year,
            end_month,
            calendar_mode=calendar_mode,
            year=year,
        )

    @staticmethod
    def _scope_predicates(
        table_kind: str,
        date_col: str,
        season_col: str,
        is_fy_mode: bool,
        period_clean: str,
        range_start: date | None,
        range_end: date | None,
        quarter_months: tuple[int, ...] | None,
    ) -> str:
        """Build the primary season/date WHERE predicate for a given MIS_AI table."""
        if is_fy_mode:
            if range_start and range_end:
                extra = f" AND {date_col} > '1900-01-01'" if table_kind == "plt" else ""
                return f"{date_col} >= :range_start AND {date_col} < :range_end{extra}"
            return "1=1"

        season_cond = f"{season_col} = :season_str" if table_kind == "plt" else f"{season_col} = :season"
        if table_kind == "wgt":
            if range_start and range_end:
                return f"{season_cond} AND {date_col} >= :range_start AND {date_col} < :range_end"
            return season_cond

        if period_clean in {"Q1", "Q2", "Q3", "Q4"} and quarter_months:
            months_sql = ", ".join(str(m) for m in quarter_months)
            if table_kind == "plt":
                return f"{season_cond} AND {date_col} > '1900-01-01' AND MONTH({date_col}) IN ({months_sql})"
            return f"{season_cond} AND MONTH({date_col}) IN ({months_sql})"

        if range_start and range_end:
            return f"{season_cond} AND {date_col} >= :range_start AND {date_col} < :range_end"
        return season_cond

    @staticmethod
    def _trim_trend_series(series: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Trim a monthly/weekly trend series to the active crushing (weighment) span."""
        if not series:
            return series
        crushed_indices = [
            i for i, item in enumerate(series)
            if item.get("crushed_mt", 0) > 0
        ]
        if crushed_indices:
            return series[crushed_indices[0] : crushed_indices[-1] + 1]
        supply_indices = [
            i for i, item in enumerate(series)
            if item.get("supply_mt", 0) > 0
        ]
        if supply_indices:
            return series[supply_indices[0] : supply_indices[-1] + 1]
        return series

    @staticmethod
    def _unit_div_clause(
        unit_upper: str,
        division_clean: str,
        unit_col: str,
        div_col: str | None,
    ) -> str:
        clauses = []
        if unit_upper != "ALL":
            clauses.append(f"LTRIM(RTRIM({unit_col})) = :unit_code")
        if division_clean.upper() != "ALL" and div_col:
            clauses.append(f"LTRIM(RTRIM({div_col})) = :division_name")
        return (" AND " + " AND ".join(clauses)) if clauses else ""

    @staticmethod
    def _date_clause(date_col: str, start_dt: date | None, end_dt: date | None) -> str:
        if start_dt and end_dt:
            return f" AND {date_col} >= :range_start AND {date_col} < :range_end"
        return ""

    # ------------------------------------------------------------------
    # Main Analytics Overview Aggregator
    # ------------------------------------------------------------------

    def get_analytics_overview(
        self,
        season: int = 2025,
        financial_year: str = "ALL",
        unit: str = "ALL",
        division: str = "ALL",
        period: str = "FULL",
        start_year: int | None = None,
        start_month: int | None = None,
        end_year: int | None = None,
        end_month: int | None = None,
        calendar_mode: str = "season",
        year: int | None = None,
    ) -> dict[str, Any]:
        """Compute all analytics sections for the requested filter scope."""
        if self.engine is None:
            raise RuntimeError("SQL Server database engine is not configured.")

        mode_clean = (calendar_mode or "season").strip().lower()
        if mode_clean not in {"season", "fy"}:
            mode_clean = "season"
        # Honour explicit financial_year when caller uses legacy params without calendar_mode
        if calendar_mode == "season" and year is None and str(financial_year or "").strip().isdigit():
            mode_clean = "fy"

        if year is not None:
            effective_year = int(year)
        elif mode_clean == "fy" and str(financial_year or "").strip().isdigit():
            effective_year = int(str(financial_year).strip())
        else:
            effective_year = int(season)

        is_fy_mode = mode_clean == "fy"
        period_clean = (period or "FULL").strip().upper()
        quarter_defs = ANALYTICS_QUARTER_DEFS[mode_clean]
        active_quarter = next((q for q in quarter_defs if q["key"] == period_clean), quarter_defs[0])
        quarter_months = tuple(active_quarter["months"]) if period_clean in {"Q1", "Q2", "Q3", "Q4"} else None

        unit_upper = (unit or "ALL").strip().upper()
        division_clean = (division or "ALL").strip()
        range_start, range_end = self._resolve_date_window(
            effective_year,
            str(effective_year) if is_fy_mode else "ALL",
            period_clean,
            start_year,
            start_month,
            end_year,
            end_month,
            calendar_mode=mode_clean,
            year=effective_year,
        )

        params: dict[str, Any] = {
            "season": effective_year,
            "season_str": str(effective_year),
            "prev_season": effective_year - 1,
            "prev_season_str": str(effective_year - 1),
        }
        if unit_upper != "ALL":
            params["unit_code"] = unit_upper
        if division_clean.upper() != "ALL":
            params["division_name"] = division_clean
        if range_start and range_end:
            params["range_start"] = range_start.isoformat()
            params["range_end"] = range_end.isoformat()

        scope_ctx: dict[str, Any] = {
            "calendar_mode": mode_clean,
            "is_fy_mode": is_fy_mode,
            "effective_year": effective_year,
            "period_clean": period_clean,
            "quarter_months": quarter_months,
            "active_quarter": active_quarter,
            "quarter_defs": quarter_defs,
        }

        with self.engine.connect() as conn:
            quarter_breakdown = self._build_quarter_breakdown(
                conn, params, unit_upper, division_clean, scope_ctx
            )
            season_progress = self._build_season_progress(
                conn, params, unit_upper, division_clean, range_start, range_end, scope_ctx
            )
            season_progress["quarters"] = quarter_breakdown
            target_vs_actual, target_achievement = self._build_targets_and_achievement(
                conn, params, unit_upper, division_clean, range_start, range_end, scope_ctx
            )
            crushing_trend = self._build_crushing_trend(
                conn, params, unit_upper, division_clean, range_start, range_end, scope_ctx
            )
            conversion_funnel = self._build_conversion_funnel(
                conn, params, unit_upper, division_clean, range_start, range_end, scope_ctx
            )
            division_performance = self._build_division_performance(
                conn, params, unit_upper, division_clean, range_start, range_end, scope_ctx
            )
            balance_disposal = self._build_balance_disposal(
                conn, params, unit_upper, division_clean, range_start, range_end, scope_ctx
            )
            season_comparison = self._build_season_comparison(
                conn, effective_year, unit_upper, division_clean, calendar_mode=mode_clean
            )
            variety_performance = self._build_variety_performance(
                conn, params, unit_upper, division_clean, range_start, range_end, scope_ctx
            )
            support_overview = self._build_support_and_spend_overview(
                conn, params, unit_upper, division_clean, range_start, range_end, scope_ctx
            )

        key_insights = self._build_key_insights(
            season=effective_year,
            unit_upper=unit_upper,
            division_clean=division_clean,
            target_achievement=target_achievement,
            conversion_funnel=conversion_funnel,
            division_performance=division_performance,
            balance_disposal=balance_disposal,
            season_comparison=season_comparison,
        )

        active_period_label = season_progress.get("period_label") or _season_label(effective_year)
        if range_start and range_end:
            end_inclusive = date(
                range_end.year - 1 if range_end.month == 1 else range_end.year,
                12 if range_end.month == 1 else range_end.month - 1,
                1,
            )
            active_period_label = f"{_format_date_label(range_start)} – {_format_date_label(end_inclusive)}"

        return _sanitize_nested(
            {
                "success": True,
                "filters": {
                    "calendar_mode": mode_clean,
                    "year": effective_year,
                    "year_label": _season_label(effective_year),
                    "season": effective_year,
                    "season_label": _season_label(effective_year),
                    "financial_year": str(effective_year) if is_fy_mode else "ALL",
                    "unit": unit_upper,
                    "unit_label": ANALYTICS_UNIT_LABELS.get(unit_upper, "All Units") if unit_upper != "ALL" else "All Units",
                    "division": division_clean,
                    "period": period_clean,
                    "period_label": active_quarter["full_label"],
                    "active_period_label": active_period_label,
                    "quarters": quarter_defs,
                },
                "season_progress": season_progress,
                "target_achievement": target_achievement,
                "crushing_trend": crushing_trend,
                "conversion_funnel": conversion_funnel,
                "key_insights": key_insights,
                "target_vs_actual": target_vs_actual,
                "division_performance": division_performance,
                "balance_disposal": balance_disposal,
                "season_comparison": season_comparison,
                "variety_performance": variety_performance,
                "support_overview": support_overview,
            }
        )

    # ------------------------------------------------------------------
    # Section Builders
    # ------------------------------------------------------------------

    def _build_quarter_breakdown(
        self,
        conn,
        params: dict[str, Any],
        unit_upper: str,
        division_clean: str,
        scope_ctx: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Compute per-quarter (Q1..Q4) target, registered actual, achievement %, and crushed MT."""
        is_fy_mode = scope_ctx["is_fy_mode"]
        yr = scope_ctx["effective_year"]
        quarter_defs = [q for q in scope_ctx["quarter_defs"] if q["key"] != "FULL"]

        t_filter = self._unit_div_clause(unit_upper, division_clean, "T.Location_CD", "T.division_name")
        r_filter = self._unit_div_clause(unit_upper, division_clean, "R.location_cd", "R.division")
        w_filter = self._unit_div_clause(unit_upper, division_clean, "W.Location_cd", "W.division")

        q_params: dict[str, Any] = {**params}
        if is_fy_mode:
            q_params["fy_start"] = date(yr, 4, 1).isoformat()
            q_params["fy_end"] = date(yr + 1, 4, 1).isoformat()
            t_base = "T.Target_Date >= :fy_start AND T.Target_Date < :fy_end"
            r_base = "R.RegisteredDate >= :fy_start AND R.RegisteredDate < :fy_end"
            w_base = "W.WeighmentDate >= :fy_start AND W.WeighmentDate < :fy_end"
        else:
            t_base = "T.season = :season"
            r_base = "R.season = :season"
            w_base = "W.wgt_season = :season"

        t_rows = conn.execute(
            text(f"""
                SELECT MONTH(T.Target_Date) AS mo, SUM(ISNULL(T.Plant_extent, 0) + ISNULL(T.Ratoon_extent, 0)) AS target_ext
                FROM dbo.MIS_CMS_Target_data AS T
                WHERE {t_base} {t_filter}
                GROUP BY MONTH(T.Target_Date)
            """),
            q_params,
        ).fetchall()
        t_by_mo = {int(r.mo): _f(r.target_ext) for r in t_rows if r.mo}

        r_rows = conn.execute(
            text(f"""
                SELECT MONTH(R.RegisteredDate) AS mo, SUM(ISNULL(R.Extent, 0)) AS reg_ext
                FROM dbo.MIS_CMS_Registration AS R
                WHERE {r_base} {r_filter}
                GROUP BY MONTH(R.RegisteredDate)
            """),
            q_params,
        ).fetchall()
        r_by_mo = {int(r.mo): _f(r.reg_ext) for r in r_rows if r.mo}

        w_rows = conn.execute(
            text(f"""
                SELECT
                    MONTH(W.WeighmentDate) AS mo,
                    SUM(ISNULL(W.NetWeight, 0)) AS crushed_mt,
                    COUNT(DISTINCT CAST(W.WeighmentDate AS DATE)) AS active_days,
                    MAX(CAST(W.WeighmentDate AS DATE)) AS last_wgt
                FROM dbo.mis_cms_weighment AS W
                WHERE {w_base} {w_filter}
                GROUP BY MONTH(W.WeighmentDate)
            """),
            q_params,
        ).fetchall()
        w_by_mo = {int(r.mo): _f(r.crushed_mt) for r in w_rows if r.mo}
        days_by_mo = {int(r.mo): int(r.active_days or 0) for r in w_rows if r.mo}
        last_wgt_dates: list[date] = []
        for r in w_rows:
            if r.last_wgt:
                last_wgt_dates.append(r.last_wgt.date() if isinstance(r.last_wgt, datetime) else r.last_wgt)
        season_last_wgt = max(last_wgt_dates) if last_wgt_dates else None

        out: list[dict[str, Any]] = []
        for q in quarter_defs:
            months = q["months"]
            t_sum = round(sum(t_by_mo.get(m, 0.0) for m in months), 1)
            r_sum = round(sum(r_by_mo.get(m, 0.0) for m in months), 1)
            w_sum = round(sum(w_by_mo.get(m, 0.0) for m in months), 0)
            q_active_days = sum(days_by_mo.get(m, 0) for m in months)

            first_mo = months[0]
            last_mo = months[-1]
            start_yr = yr if (is_fy_mode and first_mo >= 4) or (not is_fy_mode and first_mo >= 10) else yr + 1
            end_yr = yr if (is_fy_mode and last_mo >= 4) or (not is_fy_mode and last_mo >= 10) else yr + 1
            q_start = date(start_yr, first_mo, 1)
            q_end = next_month_start(end_yr, last_mo)
            q_total_days = max(1, (q_end - q_start).days)

            if season_last_wgt is None:
                q_elapsed_days = 0
            elif season_last_wgt >= q_end:
                q_elapsed_days = q_total_days
            elif season_last_wgt < q_start:
                q_elapsed_days = 0
            else:
                q_elapsed_days = max(0, min(q_total_days, (season_last_wgt - q_start).days + 1))

            q_progress_pct = round(min(100.0, (q_elapsed_days / q_total_days) * 100.0), 1)

            out.append(
                {
                    "key": q["key"],
                    "label": q["label"],
                    "short": q["short"],
                    "full_label": q["full_label"],
                    "target_acres": t_sum,
                    "actual_acres": r_sum,
                    "achievement_pct": _pct(r_sum, t_sum, 1),
                    "crushed_mt": w_sum,
                    "active_days": q_active_days,
                    "elapsed_days": q_elapsed_days,
                    "total_days": q_total_days,
                    "progress_pct": q_progress_pct,
                }
            )
        return out

    def _build_season_progress(
        self,
        conn,
        params: dict[str, Any],
        unit_upper: str,
        division_clean: str,
        range_start: date | None,
        range_end: date | None,
        scope_ctx: dict[str, Any],
    ) -> dict[str, Any]:
        season = params["season"]
        is_fy_mode = scope_ctx["is_fy_mode"]
        period_clean = scope_ctx["period_clean"]
        quarter_months = scope_ctx["quarter_months"]

        if (is_fy_mode or period_clean in {"Q1", "Q2", "Q3", "Q4"}) and range_start and range_end:
            window_start = range_start
            window_end = range_end
            total_days = max(1, (window_end - window_start).days)
        else:
            trn_row = conn.execute(
                text("""
                    SELECT
                        MIN(CAST(Trn_Date AS DATE)) AS season_start,
                        MAX(CAST(Trn_Date AS DATE)) AS season_end,
                        COUNT(*) AS total_days
                    FROM dbo.Trn_Date_Mst
                    WHERE CrushingSeason = :season_str
                """),
                params,
            ).fetchone()
            raw_start = trn_row.season_start if trn_row and trn_row.season_start else date(season, 10, 1)
            window_start = raw_start.date() if isinstance(raw_start, datetime) else raw_start
            window_end = date(window_start.year + 1, window_start.month, window_start.day)
            total_days = int(trn_row.total_days) if trn_row and trn_row.total_days else 365

        w_filter = self._unit_div_clause(unit_upper, division_clean, "W.Location_cd", "W.division")
        w_scope = self._scope_predicates(
            "wgt", "W.WeighmentDate", "W.wgt_season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )
        wgt_row = conn.execute(
            text(f"""
                SELECT
                    MIN(CAST(W.WeighmentDate AS DATE)) AS first_wgt,
                    MAX(CAST(W.WeighmentDate AS DATE)) AS last_wgt,
                    COUNT(DISTINCT CAST(W.WeighmentDate AS DATE)) AS active_days,
                    SUM(ISNULL(W.NetWeight, 0)) AS total_mt
                FROM dbo.mis_cms_weighment AS W
                WHERE {w_scope}
                  {w_filter}
            """),
            params,
        ).fetchone()

        first_wgt = wgt_row.first_wgt if wgt_row else None
        last_wgt = wgt_row.last_wgt if wgt_row else None
        active_days = int(wgt_row.active_days or 0) if wgt_row else 0
        total_mt = _f(wgt_row.total_mt if wgt_row else 0)

        if last_wgt and window_start:
            first_d = first_wgt.date() if isinstance(first_wgt, datetime) else first_wgt
            last_d = last_wgt.date() if isinstance(last_wgt, datetime) else last_wgt
            elapsed_days = max(0, min(total_days, (last_d - window_start).days + 1))
            pct = round(min(100.0, (elapsed_days / max(1, total_days)) * 100.0), 1)
            period_label = f"{_format_date_label(first_d)} – {_format_date_label(last_d)}"
            subtitle = f"{active_days} active crushing days • {period_label}"
            source_note = ANALYTICS_SOURCE_NOTES["season_progress_crushing"]
        else:
            # Standing / planting-only period
            r_filter = self._unit_div_clause(unit_upper, division_clean, "R.location_cd", "R.division")
            r_scope = self._scope_predicates(
                "reg", "R.RegisteredDate", "R.season", is_fy_mode, period_clean, range_start, range_end, quarter_months
            )
            reg_row = conn.execute(
                text(f"""
                    SELECT
                        MIN(CAST(R.RegisteredDate AS DATE)) AS first_reg,
                        MAX(CAST(R.RegisteredDate AS DATE)) AS last_reg,
                        COUNT(DISTINCT CAST(R.RegisteredDate AS DATE)) AS active_days
                    FROM dbo.MIS_CMS_Registration AS R
                    WHERE {r_scope}
                      {r_filter}
                """),
                params,
            ).fetchone()
            first_r = reg_row.first_reg if reg_row else None
            last_r = reg_row.last_reg if reg_row else None
            active_days = int(reg_row.active_days or 0) if reg_row else 0
            if first_r and last_r:
                first_d = first_r.date() if isinstance(first_r, datetime) else first_r
                last_d = last_r.date() if isinstance(last_r, datetime) else last_r
                if is_fy_mode or (range_start and range_end):
                    p_start = window_start
                    if not is_fy_mode and last_d < p_start:
                        # Map prior-year planting date onto the selected season quarter window
                        p_start = date(window_start.year - 1, window_start.month, window_start.day)
                else:
                    p_start = date(season - 1, 10, 1)
                elapsed_days = max(0, min(total_days, (last_d - p_start).days + 1))
                pct = round(min(100.0, (elapsed_days / max(1, total_days)) * 100.0), 1)
                period_label = f"{_format_date_label(first_d)} – {_format_date_label(last_d)}"
                subtitle = f"Planting/Registration phase • {active_days} active days ({period_label})"
            else:
                elapsed_days = 0
                pct = 0.0
                period_label = scope_ctx["active_quarter"]["full_label"] if (is_fy_mode or period_clean != "FULL") else _season_label(season)
                subtitle = "No operational weighment or registration dates recorded"
            source_note = ANALYTICS_SOURCE_NOTES["season_progress_standing"]

        return {
            "elapsed_days": elapsed_days,
            "total_days": total_days,
            "active_days": active_days,
            "progress_pct": pct,
            "total_crushed_mt": total_mt,
            "period_label": period_label,
            "subtitle": subtitle,
            "source_note": source_note,
        }

    def _build_targets_and_achievement(
        self,
        conn,
        params: dict[str, Any],
        unit_upper: str,
        division_clean: str,
        range_start: date | None,
        range_end: date | None,
        scope_ctx: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        is_fy_mode = scope_ctx["is_fy_mode"]
        period_clean = scope_ctx["period_clean"]
        quarter_months = scope_ctx["quarter_months"]
        effective_year = scope_ctx["effective_year"]

        t_filter = self._unit_div_clause(unit_upper, division_clean, "T.Location_CD", "T.division_name")
        r_filter = self._unit_div_clause(unit_upper, division_clean, "R.location_cd", "R.division")

        t_scope = self._scope_predicates(
            "tgt", "T.Target_Date", "T.season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )
        r_scope = self._scope_predicates(
            "reg", "R.RegisteredDate", "R.season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )

        cur_t = conn.execute(
            text(f"""
                SELECT
                    SUM(ISNULL(T.Plant_extent, 0)) AS plant_target,
                    SUM(ISNULL(T.Ratoon_extent, 0)) AS ratoon_target,
                    SUM(ISNULL(T.Plant_extent, 0) + ISNULL(T.Ratoon_extent, 0)) AS total_target
                FROM dbo.MIS_CMS_Target_data AS T
                WHERE {t_scope}
                  {t_filter}
            """),
            params,
        ).fetchone()

        cur_r = conn.execute(
            text(f"""
                SELECT
                    SUM(CASE WHEN R.PlantRatoon = 'P' THEN ISNULL(R.Extent, 0) ELSE 0 END) AS plant_actual,
                    SUM(CASE WHEN R.PlantRatoon LIKE 'R%' THEN ISNULL(R.Extent, 0) ELSE 0 END) AS ratoon_actual,
                    SUM(ISNULL(R.Extent, 0)) AS total_actual,
                    SUM(CASE WHEN R.PlotOverDate > '1900-01-01' AND R.PlotOverDate <= CAST(GETDATE() AS DATE) THEN ISNULL(R.Extent, 0) ELSE 0 END) AS harvested_actual
                FROM dbo.MIS_CMS_Registration AS R
                WHERE {r_scope}
                  {r_filter}
            """),
            params,
        ).fetchone()

        prev_params: dict[str, Any] = {**params}
        if is_fy_mode and range_start and range_end:
            prev_params["prev_range_start"] = date(range_start.year - 1, range_start.month, range_start.day).isoformat()
            prev_params["prev_range_end"] = date(range_end.year - 1, range_end.month, range_end.day).isoformat()
            prev_t_scope = "T.Target_Date >= :prev_range_start AND T.Target_Date < :prev_range_end"
            prev_r_scope = "R.RegisteredDate >= :prev_range_start AND R.RegisteredDate < :prev_range_end"
        else:
            if period_clean in {"Q1", "Q2", "Q3", "Q4"} and quarter_months:
                m_sql = ", ".join(str(m) for m in quarter_months)
                prev_t_scope = f"T.season = :prev_season AND MONTH(T.Target_Date) IN ({m_sql})"
                prev_r_scope = f"R.season = :prev_season AND MONTH(R.RegisteredDate) IN ({m_sql})"
            else:
                prev_t_scope = "T.season = :prev_season"
                prev_r_scope = "R.season = :prev_season"

        prev_t = conn.execute(
            text(f"""
                SELECT SUM(ISNULL(T.Plant_extent, 0) + ISNULL(T.Ratoon_extent, 0)) AS total_target
                FROM dbo.MIS_CMS_Target_data AS T
                WHERE {prev_t_scope}
                  {t_filter}
            """),
            prev_params,
        ).fetchone()

        prev_r = conn.execute(
            text(f"""
                SELECT SUM(ISNULL(R.Extent, 0)) AS total_actual
                FROM dbo.MIS_CMS_Registration AS R
                WHERE {prev_r_scope}
                  {r_filter}
            """),
            prev_params,
        ).fetchone()

        p_tgt = _f(cur_t.plant_target if cur_t else 0)
        r_tgt = _f(cur_t.ratoon_target if cur_t else 0)
        tot_tgt = _f(cur_t.total_target if cur_t else 0)

        p_act = _f(cur_r.plant_actual if cur_r else 0)
        r_act = _f(cur_r.ratoon_actual if cur_r else 0)
        tot_act = _f(cur_r.total_actual if cur_r else 0)
        harv_act = _f(cur_r.harvested_actual if cur_r else 0)

        ach_pct = _pct(tot_act, tot_tgt, 1)
        prev_tgt = _f(prev_t.total_target if prev_t else 0)
        prev_act = _f(prev_r.total_actual if prev_r else 0)
        prev_ach_pct = _pct(prev_act, prev_tgt, 1) if prev_tgt > 0 else None
        delta_pct = round(ach_pct - prev_ach_pct, 1) if prev_ach_pct is not None else None

        rows = [
            {
                "metric": "Plant Registration",
                "unit": "Acres",
                "actual": p_act,
                "target": p_tgt,
                "achievement_pct": _pct(p_act, p_tgt, 1),
            },
            {
                "metric": "Ratoon Registration",
                "unit": "Acres",
                "actual": r_act,
                "target": r_tgt,
                "achievement_pct": _pct(r_act, r_tgt, 1),
            },
            {
                "metric": "Total Cane Registration",
                "unit": "Acres",
                "actual": tot_act,
                "target": tot_tgt,
                "achievement_pct": ach_pct,
            },
            {
                "metric": "Harvested / Plot-Over",
                "unit": "Acres",
                "actual": harv_act,
                "target": tot_act,
                "achievement_pct": _pct(harv_act, tot_act, 1),
            },
        ]

        q_suffix = f" {period_clean}" if period_clean in {"Q1", "Q2", "Q3", "Q4"} else ""
        prev_lbl = f"{'FY ' if is_fy_mode else ''}{_season_label(effective_year - 1)}{q_suffix}"
        cur_lbl = f"{'FY ' if is_fy_mode else ''}{_season_label(effective_year)}{q_suffix}"

        target_vs_actual = {
            "season_label": cur_lbl,
            "rows": rows,
            "source_note": ANALYTICS_SOURCE_NOTES["target_vs_actual"],
        }
        target_achievement = {
            "achievement_pct": ach_pct,
            "delta_pct": delta_pct,
            "prev_season_label": prev_lbl,
            "period_label": scope_ctx["active_quarter"]["full_label"],
            "actual_acres": tot_act,
            "target_acres": tot_tgt,
            "prev_achievement_pct": prev_ach_pct,
        }
        return target_vs_actual, target_achievement

    def _build_crushing_trend(
        self,
        conn,
        params: dict[str, Any],
        unit_upper: str,
        division_clean: str,
        range_start: date | None,
        range_end: date | None,
        scope_ctx: dict[str, Any],
    ) -> dict[str, Any]:
        is_fy_mode = scope_ctx["is_fy_mode"]
        period_clean = scope_ctx["period_clean"]
        quarter_months = scope_ctx["quarter_months"]

        w_filter = self._unit_div_clause(unit_upper, division_clean, "W.Location_cd", "W.division")
        p_filter = self._unit_div_clause(unit_upper, division_clean, "P.Location_cd", "P.Division_Name")
        w_scope = self._scope_predicates(
            "wgt", "W.WeighmentDate", "W.wgt_season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )
        p_scope = self._scope_predicates(
            "plt", "P.PlotOverDate", "P.season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )

        # 1. Monthly series
        w_monthly = conn.execute(
            text(f"""
                SELECT
                    YEAR(W.WeighmentDate) AS yr,
                    MONTH(W.WeighmentDate) AS mo,
                    SUM(ISNULL(W.NetWeight, 0)) AS crushed_mt,
                    COUNT(*) AS trips
                FROM dbo.mis_cms_weighment AS W
                WHERE {w_scope}
                  AND W.WeighmentDate IS NOT NULL
                  {w_filter}
                GROUP BY YEAR(W.WeighmentDate), MONTH(W.WeighmentDate)
                ORDER BY yr, mo
            """),
            params,
        ).fetchall()

        p_monthly = conn.execute(
            text(f"""
                SELECT
                    YEAR(P.PlotOverDate) AS yr,
                    MONTH(P.PlotOverDate) AS mo,
                    SUM(ISNULL(P.Extent, 0)) AS extent_acres,
                    SUM(ISNULL(P.Crushed_Qty, 0)) AS plot_supply_mt
                FROM dbo.MIS_CMS_Plotwise_Supply AS P
                WHERE {p_scope}
                  AND P.PlotOverDate IS NOT NULL
                  AND P.PlotOverDate > '1900-01-01'
                  {p_filter}
                GROUP BY YEAR(P.PlotOverDate), MONTH(P.PlotOverDate)
                ORDER BY yr, mo
            """),
            params,
        ).fetchall()

        monthly_map: dict[tuple[int, int], dict[str, Any]] = {}
        for r in w_monthly:
            key = (int(r.yr), int(r.mo))
            monthly_map[key] = {
                "yr": key[0],
                "mo": key[1],
                "label": f"{ANALYTICS_MONTH_ABBR[key[1]]}\n{str(key[0])[2:]}",
                "full_label": f"{ANALYTICS_MONTH_ABBR[key[1]]} {key[0]}",
                "crushed_mt": _f(r.crushed_mt),
                "supply_mt": 0.0,
                "trips": int(r.trips or 0),
                "extent_acres": 0.0,
                "yield_ta": None,
            }
        for r in p_monthly:
            key = (int(r.yr), int(r.mo))
            ext = _f(r.extent_acres)
            sup = _f(r.plot_supply_mt)
            yld = round(sup / ext, 2) if ext > 0 else None
            entry = monthly_map.setdefault(
                key,
                {
                    "yr": key[0],
                    "mo": key[1],
                    "label": f"{ANALYTICS_MONTH_ABBR[key[1]]}\n{str(key[0])[2:]}",
                    "full_label": f"{ANALYTICS_MONTH_ABBR[key[1]]} {key[0]}",
                    "crushed_mt": 0.0,
                    "supply_mt": 0.0,
                    "trips": 0,
                    "extent_acres": 0.0,
                    "yield_ta": None,
                },
            )
            entry["supply_mt"] = sup
            entry["extent_acres"] = ext
            entry["yield_ta"] = yld
        monthly_sorted = [monthly_map[k] for k in sorted(monthly_map.keys())]
        monthly = self._trim_trend_series(monthly_sorted)

        # 2. Weekly series (ISO weeks)
        w_weekly = conn.execute(
            text(f"""
                SELECT
                    DATEPART(YEAR, W.WeighmentDate) AS yr,
                    DATEPART(ISO_WEEK, W.WeighmentDate) AS wk,
                    MIN(CAST(W.WeighmentDate AS DATE)) AS wk_start,
                    SUM(ISNULL(W.NetWeight, 0)) AS crushed_mt
                FROM dbo.mis_cms_weighment AS W
                WHERE {w_scope}
                  AND W.WeighmentDate IS NOT NULL
                  {w_filter}
                GROUP BY DATEPART(YEAR, W.WeighmentDate), DATEPART(ISO_WEEK, W.WeighmentDate)
                ORDER BY wk_start
            """),
            params,
        ).fetchall()

        p_weekly = conn.execute(
            text(f"""
                SELECT
                    DATEPART(YEAR, P.PlotOverDate) AS yr,
                    DATEPART(ISO_WEEK, P.PlotOverDate) AS wk,
                    MIN(CAST(P.PlotOverDate AS DATE)) AS wk_start,
                    SUM(ISNULL(P.Extent, 0)) AS extent_acres,
                    SUM(ISNULL(P.Crushed_Qty, 0)) AS plot_supply_mt
                FROM dbo.MIS_CMS_Plotwise_Supply AS P
                WHERE {p_scope}
                  AND P.PlotOverDate IS NOT NULL
                  AND P.PlotOverDate > '1900-01-01'
                  {p_filter}
                GROUP BY DATEPART(YEAR, P.PlotOverDate), DATEPART(ISO_WEEK, P.PlotOverDate)
                ORDER BY wk_start
            """),
            params,
        ).fetchall()

        weekly_map: dict[tuple[int, int], dict[str, Any]] = {}
        for r in w_weekly:
            key = (int(r.yr), int(r.wk))
            wk_dt = r.wk_start
            lbl = f"{wk_dt.day:02d} {ANALYTICS_MONTH_ABBR[wk_dt.month]}" if wk_dt else f"W{key[1]}"
            weekly_map[key] = {
                "wk_start": wk_dt.isoformat() if wk_dt else f"{key[0]:04d}-W{key[1]:02d}",
                "label": lbl,
                "full_label": f"Week {key[1]} ({lbl} {key[0]})",
                "crushed_mt": _f(r.crushed_mt),
                "supply_mt": 0.0,
                "extent_acres": 0.0,
                "yield_ta": None,
            }
        for r in p_weekly:
            key = (int(r.yr), int(r.wk))
            wk_dt = r.wk_start
            lbl = f"{wk_dt.day:02d} {ANALYTICS_MONTH_ABBR[wk_dt.month]}" if wk_dt else f"W{key[1]}"
            ext = _f(r.extent_acres)
            sup = _f(r.plot_supply_mt)
            entry = weekly_map.setdefault(
                key,
                {
                    "wk_start": wk_dt.isoformat() if wk_dt else f"{key[0]:04d}-W{key[1]:02d}",
                    "label": lbl,
                    "full_label": f"Week {key[1]} ({lbl} {key[0]})",
                    "crushed_mt": 0.0,
                    "supply_mt": 0.0,
                    "extent_acres": 0.0,
                    "yield_ta": None,
                },
            )
            entry["supply_mt"] = sup
            entry["extent_acres"] = ext
            entry["yield_ta"] = round(sup / ext, 2) if ext > 0 else None

        weekly_sorted = [
            {k: v for k, v in item.items() if k != "wk_start"}
            for item in sorted(weekly_map.values(), key=lambda x: x["wk_start"])
        ]
        weekly = self._trim_trend_series(weekly_sorted)

        # 3. Yearly / Multi-Season series
        w_yearly = conn.execute(
            text(f"""
                SELECT
                    CAST(W.wgt_season AS INT) AS season_yr,
                    SUM(ISNULL(W.NetWeight, 0)) AS crushed_mt
                FROM dbo.mis_cms_weighment AS W
                WHERE W.wgt_season IS NOT NULL
                  {w_filter}
                GROUP BY CAST(W.wgt_season AS INT)
                ORDER BY season_yr ASC
            """),
            params,
        ).fetchall()

        p_yearly = conn.execute(
            text(f"""
                SELECT
                    TRY_CAST(P.season AS INT) AS season_yr,
                    SUM(ISNULL(P.Extent, 0)) AS extent_acres,
                    SUM(ISNULL(P.Crushed_Qty, 0)) AS plot_supply_mt
                FROM dbo.MIS_CMS_Plotwise_Supply AS P
                WHERE TRY_CAST(P.season AS INT) IS NOT NULL
                  {p_filter}
                GROUP BY TRY_CAST(P.season AS INT)
                ORDER BY season_yr ASC
            """),
            params,
        ).fetchall()

        recovery_map = get_analytics_annual_recovery_map()
        yearly_map: dict[int, dict[str, Any]] = {}
        for r in w_yearly:
            s_yr = int(r.season_yr)
            yearly_map[s_yr] = {
                "season": s_yr,
                "label": _season_label(s_yr),
                "full_label": f"Season {_season_label(s_yr)}",
                "crushed_mt": _f(r.crushed_mt),
                "supply_mt": 0.0,
                "extent_acres": 0.0,
                "yield_ta": None,
                "recovery_pct": recovery_map.get(s_yr) if (unit_upper == "ALL" and division_clean.upper() == "ALL") else None,
            }
        for r in p_yearly:
            s_yr = int(r.season_yr)
            ext = _f(r.extent_acres)
            p_sup = _f(r.plot_supply_mt)
            entry = yearly_map.setdefault(
                s_yr,
                {
                    "season": s_yr,
                    "label": _season_label(s_yr),
                    "full_label": f"Season {_season_label(s_yr)}",
                    "crushed_mt": 0.0,
                    "supply_mt": 0.0,
                    "extent_acres": 0.0,
                    "yield_ta": None,
                    "recovery_pct": recovery_map.get(s_yr) if (unit_upper == "ALL" and division_clean.upper() == "ALL") else None,
                },
            )
            entry["supply_mt"] = p_sup
            entry["extent_acres"] = ext
            entry["yield_ta"] = round(p_sup / ext, 2) if ext > 0 else None
        yearly_sorted = [yearly_map[k] for k in sorted(yearly_map.keys())]
        yearly_active = [y for y in yearly_sorted if (y.get("crushed_mt", 0) > 0 or y.get("supply_mt", 0) > 0)]
        yearly = yearly_active if yearly_active else yearly_sorted

        # 4. Official Annual Recovery Rate series (from verified Annual Report KB)
        recovery_series = [
            {
                "year": yr,
                "label": str(yr),
                "full_label": f"Annual Report {yr}",
                "recovery_pct": val,
            }
            for yr, val in sorted(recovery_map.items())
        ]

        return {
            "monthly": monthly,
            "weekly": weekly,
            "yearly": yearly,
            "recovery_annual": recovery_series,
            "recovery_is_company_wide": True,
            "recovery_source_note": ANALYTICS_SOURCE_NOTES["recovery_trend"],
        }

    def _build_conversion_funnel(
        self,
        conn,
        params: dict[str, Any],
        unit_upper: str,
        division_clean: str,
        range_start: date | None,
        range_end: date | None,
        scope_ctx: dict[str, Any],
    ) -> dict[str, Any]:
        is_fy_mode = scope_ctx["is_fy_mode"]
        period_clean = scope_ctx["period_clean"]
        quarter_months = scope_ctx["quarter_months"]

        t_filter = self._unit_div_clause(unit_upper, division_clean, "T.Location_CD", "T.division_name")
        r_filter = self._unit_div_clause(unit_upper, division_clean, "R.location_cd", "R.division")
        p_filter = self._unit_div_clause(unit_upper, division_clean, "P.Location_cd", "P.Division_Name")
        w_filter = self._unit_div_clause(unit_upper, division_clean, "W.Location_cd", "W.division")
        t_scope = self._scope_predicates(
            "tgt", "T.Target_Date", "T.season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )
        r_scope = self._scope_predicates(
            "reg", "R.RegisteredDate", "R.season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )
        p_scope = self._scope_predicates(
            "plt", "P.PlotOverDate", "P.season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )
        w_scope = self._scope_predicates(
            "wgt", "W.WeighmentDate", "W.wgt_season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )

        tgt_row = conn.execute(
            text(f"""
                SELECT SUM(ISNULL(T.Plant_extent, 0) + ISNULL(T.Ratoon_extent, 0)) AS target_ext
                FROM dbo.MIS_CMS_Target_data AS T
                WHERE {t_scope} {t_filter}
            """),
            params,
        ).fetchone()

        reg_row = conn.execute(
            text(f"""
                SELECT
                    SUM(ISNULL(R.Extent, 0)) AS reg_ext,
                    SUM(CASE WHEN R.PlotOverDate > '1900-01-01' AND R.PlotOverDate <= CAST(GETDATE() AS DATE) THEN ISNULL(R.Extent, 0) ELSE 0 END) AS plotover_ext,
                    COUNT(DISTINCT R.RyotM_UID) AS farmers,
                    COUNT(DISTINCT R.PlotM_UID) AS plots
                FROM dbo.MIS_CMS_Registration AS R
                WHERE {r_scope} {r_filter}
            """),
            params,
        ).fetchone()

        plt_row = conn.execute(
            text(f"""
                SELECT
                    SUM(ISNULL(P.Extent, 0)) AS surveyed_ext,
                    SUM(ISNULL(P.Total_Qty, 0)) AS total_qty_mt
                FROM dbo.MIS_CMS_Plotwise_Supply AS P
                WHERE {p_scope} {p_filter}
            """),
            params,
        ).fetchone()

        # Deduplicate weighment plots so trip-level extent rows are not multiplied,
        # and scope crushed area to REGISTERED plots so unregistered/broker dummy extents do not exceed 100%.
        wgt_row = conn.execute(
            text(f"""
                WITH WgtPlots AS (
                    SELECT
                        W.PlotM_UID,
                        MAX(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(W.plottype, '')))) = 'REGISTERED' THEN 1 ELSE 0 END) AS is_reg,
                        MAX(ISNULL(W.extent, 0)) AS plot_ext
                    FROM dbo.mis_cms_weighment AS W
                    WHERE {w_scope}
                      AND ISNULL(W.NetWeight, 0) > 0
                      AND W.PlotM_UID IS NOT NULL
                      AND W.PlotM_UID > 0
                      {w_filter}
                    GROUP BY W.PlotM_UID
                ),
                WgtTotals AS (
                    SELECT
                        SUM(ISNULL(W.NetWeight, 0)) AS total_crushed_mt,
                        SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(W.plottype, '')))) = 'REGISTERED' THEN ISNULL(W.NetWeight, 0) ELSE 0 END) AS reg_crushed_mt
                    FROM dbo.mis_cms_weighment AS W
                    WHERE {w_scope}
                      {w_filter}
                )
                SELECT
                    (SELECT SUM(CASE WHEN is_reg = 1 THEN plot_ext ELSE 0 END) FROM WgtPlots) AS reg_crushed_ext,
                    T.total_crushed_mt,
                    T.reg_crushed_mt
                FROM WgtTotals AS T
            """),
            params,
        ).fetchone()

        target_ext = _f(tgt_row.target_ext if tgt_row else 0)
        reg_ext = _f(reg_row.reg_ext if reg_row else 0)
        plotover_ext = _f(reg_row.plotover_ext if reg_row else 0)
        surveyed_ext = _f(plt_row.surveyed_ext if plt_row else 0)
        total_mt = _f(plt_row.total_qty_mt if plt_row else 0)
        crushed_ext = _f(wgt_row.reg_crushed_ext if wgt_row else 0)
        crushed_mt = _f(wgt_row.total_crushed_mt if wgt_row else 0)
        reg_crushed_mt = _f(wgt_row.reg_crushed_mt if wgt_row else 0)

        if crushed_mt > 0:
            if reg_crushed_mt > 0 and round(crushed_mt) > round(reg_crushed_mt):
                crushed_sub_detail = f"{_i(crushed_mt):,} MT total ({_i(reg_crushed_mt):,} MT reg.)"
            else:
                crushed_sub_detail = f"{_i(crushed_mt):,} MT crushed"
        else:
            crushed_sub_detail = "Crushing pending"

        raw_stages = [
            {
                "key": "target",
                "label": "Target Area",
                "value": target_ext,
                "unit": "Acres",
                "sub_detail": "Planned planting target",
            },
            {
                "key": "registered",
                "label": "Registered",
                "value": reg_ext,
                "unit": "Acres",
                "sub_detail": f"{_i(reg_row.farmers if reg_row else 0):,} farmers",
            },
            {
                "key": "plot_over",
                "label": "Plot-Over / Harvested",
                "value": plotover_ext,
                "unit": "Acres",
                "sub_detail": "Closed field agreements",
            },
            {
                "key": "surveyed",
                "label": "Surveyed Supply",
                "value": surveyed_ext,
                "unit": "Acres",
                "sub_detail": f"{_i(total_mt):,} MT total disposal" if total_mt > 0 else "No plotwise survey yet",
            },
            {
                "key": "crushed",
                "label": "Crushed",
                "value": crushed_ext,
                "unit": "Acres",
                "sub_detail": crushed_sub_detail,
            },
        ]

        max_val = max((s["value"] for s in raw_stages), default=0.0)
        stages = []
        for idx, st in enumerate(raw_stages):
            prev_val = raw_stages[idx - 1]["value"] if idx > 0 else None
            conv_pct = _pct(st["value"], prev_val, 1) if (prev_val is not None and prev_val > 0) else None
            # Keep funnel visual width monotonically tapering while reflecting relative magnitude
            rel_pct = (st["value"] / max_val * 100.0) if max_val > 0 else 0.0
            floor_pct = max(36.0, 94.0 - idx * 13.0)
            bar_width = round(min(100.0, max(floor_pct * 0.65, rel_pct)), 1) if st["value"] > 0 else 32.0
            stages.append({**st, "conversion_pct": conv_pct, "bar_width_pct": bar_width})

        return {
            "stages": stages,
            "overall_crushed_vs_registered_pct": _pct(crushed_ext, reg_ext, 1),
            "source_note": ANALYTICS_SOURCE_NOTES["conversion_funnel"],
        }

    def _build_division_performance(
        self,
        conn,
        params: dict[str, Any],
        unit_upper: str,
        division_clean: str,
        range_start: date | None,
        range_end: date | None,
        scope_ctx: dict[str, Any],
    ) -> dict[str, Any]:
        is_unit_mode = unit_upper == "ALL" and division_clean.upper() == "ALL"
        is_fy_mode = scope_ctx["is_fy_mode"]
        period_clean = scope_ctx["period_clean"]
        quarter_months = scope_ctx["quarter_months"]

        r_filter = self._unit_div_clause(unit_upper, division_clean, "R.location_cd", "R.division")
        p_filter = self._unit_div_clause(unit_upper, division_clean, "P.Location_cd", "P.Division_Name")
        r_scope = self._scope_predicates(
            "reg", "R.RegisteredDate", "R.season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )
        p_scope = self._scope_predicates(
            "plt", "P.PlotOverDate", "P.season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )

        if is_unit_mode:
            rows = conn.execute(
                text(f"""
                    WITH Reg AS (
                        SELECT
                            LTRIM(RTRIM(R.location_cd)) AS unit_code,
                            SUM(ISNULL(R.Extent, 0)) AS reg_area,
                            COUNT(DISTINCT R.RyotM_UID) AS farmers
                        FROM dbo.MIS_CMS_Registration AS R
                        WHERE {r_scope}
                          AND R.location_cd IS NOT NULL
                          AND LTRIM(RTRIM(R.location_cd)) != ''
                        GROUP BY LTRIM(RTRIM(R.location_cd))
                    ),
                    Sup AS (
                        SELECT
                            LTRIM(RTRIM(P.Location_cd)) AS unit_code,
                            SUM(ISNULL(P.Extent, 0)) AS harv_area,
                            SUM(ISNULL(P.Crushed_Qty, 0)) AS crushed_mt
                        FROM dbo.MIS_CMS_Plotwise_Supply AS P
                        WHERE {p_scope}
                          AND P.Location_cd IS NOT NULL
                          AND LTRIM(RTRIM(P.Location_cd)) != ''
                        GROUP BY LTRIM(RTRIM(P.Location_cd))
                    )
                    SELECT
                        COALESCE(Reg.unit_code, Sup.unit_code) AS unit_code,
                        COALESCE(Reg.unit_code, Sup.unit_code) AS division,
                        ISNULL(Reg.reg_area, 0) AS registered_area,
                        ISNULL(Reg.farmers, 0) AS farmers,
                        ISNULL(Sup.harv_area, 0) AS harvested_area,
                        ISNULL(Sup.crushed_mt, 0) AS cane_crushed_mt,
                        CASE
                            WHEN ISNULL(Sup.harv_area, 0) > 0
                            THEN ROUND(ISNULL(Sup.crushed_mt, 0) / Sup.harv_area, 1)
                            ELSE 0
                        END AS yield_ta
                    FROM Reg
                    FULL OUTER JOIN Sup
                        ON Reg.unit_code = Sup.unit_code
                    ORDER BY cane_crushed_mt DESC, registered_area DESC
                """),
                params,
            ).fetchall()

            all_items = []
            for idx, r in enumerate(rows, start=1):
                u_code = str(r.unit_code or "").strip().upper()
                full_lbl = ANALYTICS_UNIT_LABELS.get(u_code, u_code)
                clean_name = full_lbl.replace(f" ({u_code})", "")
                all_items.append(
                    {
                        "rank": idx,
                        "entity_type": "unit",
                        "unit_code": u_code,
                        "unit_short": ANALYTICS_UNIT_SHORT_LABELS.get(u_code, u_code),
                        "division": clean_name,
                        "registered_area": _f(r.registered_area, 0),
                        "farmers": _i(r.farmers),
                        "harvested_area": _f(r.harvested_area, 0),
                        "cane_crushed_mt": _f(r.cane_crushed_mt, 0),
                        "yield_ta": _f(r.yield_ta, 1),
                    }
                )

            return {
                "mode": "unit",
                "top_3": all_items[:3],
                "bottom_3": list(reversed(all_items[-3:])),
                "all_divisions": all_items,
                "total_count": len(all_items),
            }

        rows = conn.execute(
            text(f"""
                WITH Reg AS (
                    SELECT
                        LTRIM(RTRIM(R.location_cd)) AS unit_code,
                        LTRIM(RTRIM(R.division)) AS division,
                        SUM(ISNULL(R.Extent, 0)) AS reg_area,
                        COUNT(DISTINCT R.RyotM_UID) AS farmers
                    FROM dbo.MIS_CMS_Registration AS R
                    WHERE {r_scope}
                      AND R.division IS NOT NULL
                      AND LTRIM(RTRIM(R.division)) != ''
                      {r_filter}
                    GROUP BY LTRIM(RTRIM(R.location_cd)), LTRIM(RTRIM(R.division))
                ),
                Sup AS (
                    SELECT
                        LTRIM(RTRIM(P.Location_cd)) AS unit_code,
                        LTRIM(RTRIM(P.Division_Name)) AS division,
                        SUM(ISNULL(P.Extent, 0)) AS harv_area,
                        SUM(ISNULL(P.Crushed_Qty, 0)) AS crushed_mt
                    FROM dbo.MIS_CMS_Plotwise_Supply AS P
                    WHERE {p_scope}
                      AND P.Division_Name IS NOT NULL
                      AND LTRIM(RTRIM(P.Division_Name)) != ''
                      {p_filter}
                    GROUP BY LTRIM(RTRIM(P.Location_cd)), LTRIM(RTRIM(P.Division_Name))
                )
                SELECT
                    COALESCE(Reg.unit_code, Sup.unit_code) AS unit_code,
                    COALESCE(Reg.division, Sup.division) AS division,
                    ISNULL(Reg.reg_area, 0) AS registered_area,
                    ISNULL(Reg.farmers, 0) AS farmers,
                    ISNULL(Sup.harv_area, 0) AS harvested_area,
                    ISNULL(Sup.crushed_mt, 0) AS cane_crushed_mt,
                    CASE
                        WHEN ISNULL(Sup.harv_area, 0) > 0
                        THEN ROUND(ISNULL(Sup.crushed_mt, 0) / Sup.harv_area, 1)
                        ELSE 0
                    END AS yield_ta
                FROM Reg
                FULL OUTER JOIN Sup
                    ON Reg.unit_code = Sup.unit_code AND Reg.division = Sup.division
                ORDER BY cane_crushed_mt DESC, registered_area DESC
            """),
            params,
        ).fetchall()

        all_divisions = []
        for idx, r in enumerate(rows, start=1):
            u_code = str(r.unit_code or "").strip().upper()
            all_divisions.append(
                {
                    "rank": idx,
                    "entity_type": "division",
                    "unit_code": u_code,
                    "unit_short": ANALYTICS_UNIT_SHORT_LABELS.get(u_code, u_code),
                    "division": str(r.division or "").strip(),
                    "registered_area": _f(r.registered_area, 0),
                    "farmers": _i(r.farmers),
                    "harvested_area": _f(r.harvested_area, 0),
                    "cane_crushed_mt": _f(r.cane_crushed_mt, 0),
                    "yield_ta": _f(r.yield_ta, 1),
                }
            )

        return {
            "mode": "division",
            "top_3": all_divisions[:3],
            "top_5": all_divisions[:5],
            "bottom_5": list(reversed(all_divisions[-5:])),
            "all_divisions": all_divisions,
            "total_count": len(all_divisions),
        }

    def _build_balance_disposal(
        self,
        conn,
        params: dict[str, Any],
        unit_upper: str,
        division_clean: str,
        range_start: date | None,
        range_end: date | None,
        scope_ctx: dict[str, Any],
    ) -> dict[str, Any]:
        is_fy_mode = scope_ctx["is_fy_mode"]
        period_clean = scope_ctx["period_clean"]
        quarter_months = scope_ctx["quarter_months"]

        r_filter = self._unit_div_clause(unit_upper, division_clean, "R.location_cd", "R.division")
        d_filter = self._unit_div_clause(unit_upper, division_clean, "D.Location_cd", "D.division")
        r_scope = self._scope_predicates(
            "reg", "R.RegisteredDate", "R.season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )
        d_scope = self._scope_predicates(
            "dsp", "D.DocumentDate", "D.Season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )

        reg_row = conn.execute(
            text(f"""
                SELECT
                    SUM(CASE WHEN R.PlotOverDate IS NULL OR R.PlotOverDate = '1900-01-01' OR R.PlotOverDate > CAST(GETDATE() AS DATE) THEN ISNULL(R.Extent, 0) ELSE 0 END) AS balance_area,
                    SUM(CASE WHEN R.PlotOverDate > '1900-01-01' AND R.PlotOverDate <= CAST(GETDATE() AS DATE) THEN ISNULL(R.Extent, 0) ELSE 0 END) AS plotover_area,
                    SUM(ISNULL(R.Extent, 0)) AS total_reg
                FROM dbo.MIS_CMS_Registration AS R
                WHERE {r_scope} {r_filter}
            """),
            params,
        ).fetchone()

        disp_rows = conn.execute(
            text(f"""
                SELECT
                    UPPER(LTRIM(RTRIM(ISNULL(D.DisposalType, 'OTHERS')))) AS dtype,
                    SUM(ISNULL(D.odextent, 0)) AS ext
                FROM dbo.MIS_CMS_Plot_DisposalExtent AS D
                WHERE {d_scope} {d_filter}
                GROUP BY UPPER(LTRIM(RTRIM(ISNULL(D.DisposalType, 'OTHERS'))))
            """),
            params,
        ).fetchall()

        balance_area = _f(reg_row.balance_area if reg_row else 0, 1)
        plotover_area = _f(reg_row.plotover_area if reg_row else 0, 1)
        disp_map = {str(r.dtype): _f(r.ext, 1) for r in disp_rows}

        supplied_crush = disp_map.get("SUPPLY TO CRUSHING", 0.0)
        perished = disp_map.get("PERISHED", 0.0)
        setts = disp_map.get("CUT FOR SETTS", 0.0)
        others_disp = round(
            sum(
                v
                for k, v in disp_map.items()
                if k not in {"SUPPLY TO CRUSHING", "PERISHED", "CUT FOR SETTS"}
            ),
            1,
        )

        if (supplied_crush + perished + setts + others_disp) > 0:
            raw_items = [
                {"name": "Supplied to Crushing", "acres": supplied_crush, "key": "crushing"},
                {"name": "Balance Area (Standing)", "acres": balance_area, "key": "balance"},
                {"name": "Perished / Crop Loss", "acres": perished, "key": "perished"},
                {"name": "Setts & Other Disposals", "acres": round(setts + others_disp, 1), "key": "others"},
            ]
            source_note = ANALYTICS_SOURCE_NOTES["balance_with_disposal"]
        else:
            raw_items = [
                {"name": "Balance Area (Standing)", "acres": balance_area, "key": "balance"},
                {"name": "Plot Over / Harvested", "acres": plotover_area, "key": "crushing"},
            ]
            source_note = ANALYTICS_SOURCE_NOTES["balance_registration_only"]

        items_nonzero = [it for it in raw_items if it["acres"] > 0] or raw_items
        total_acres = round(sum(it["acres"] for it in items_nonzero), 1)
        items = [
            {
                **it,
                "pct": _pct(it["acres"], total_acres, 1),
            }
            for it in items_nonzero
        ]

        return {
            "total_acres": total_acres,
            "balance_area_acres": balance_area,
            "perished_acres": perished,
            "items": items,
            "source_note": source_note,
        }

    def _query_farmer_count_churn(
        self,
        conn,
        seasons: list[int],
        unit_upper: str,
        division_clean: str,
    ) -> dict[int, tuple[int, int]]:
        """
        Fetch Newly Registered Farmers (new_farmer_nos) and Exit Farmers (discontined_nos)
        from dbo.MIS_CMS_FARMER_COUNT_DATA1.
        The table accumulates YTD from April 1 to March 31 each year and occasionally stores
        duplicate rows for the same (location_cd, divcode, seccode, Group_cd) snapshot, so
        we take the latest rep_date per Apr-Mar year and deduplicate before summing.
        """
        if not seasons:
            return {}

        f_filter = self._unit_div_clause(unit_upper, division_clean, "F.location_cd", "F.divname")
        params: dict[str, Any] = {f"fc_s{i}": int(s) for i, s in enumerate(seasons)}
        in_sql = ", ".join(f":fc_s{i}" for i in range(len(seasons)))
        if unit_upper != "ALL":
            params["unit_code"] = unit_upper
        if division_clean.upper() != "ALL":
            params["division_name"] = division_clean

        rows = conn.execute(
            text(f"""
                WITH TargetSnap AS (
                    SELECT
                        CASE WHEN MONTH(F.rep_date) >= 4 THEN YEAR(F.rep_date) ELSE YEAR(F.rep_date) - 1 END AS yr,
                        MAX(F.rep_date) AS snap_date
                    FROM dbo.MIS_CMS_FARMER_COUNT_DATA1 AS F
                    WHERE F.rep_date IS NOT NULL
                      AND (CASE WHEN MONTH(F.rep_date) >= 4 THEN YEAR(F.rep_date) ELSE YEAR(F.rep_date) - 1 END) IN ({in_sql})
                      {f_filter}
                    GROUP BY CASE WHEN MONTH(F.rep_date) >= 4 THEN YEAR(F.rep_date) ELSE YEAR(F.rep_date) - 1 END
                ),
                Dedup AS (
                    SELECT
                        T.yr,
                        ISNULL(F.new_farmer_nos, 0) AS new_farmer_nos,
                        ISNULL(F.discontined_nos, 0) AS discontined_nos,
                        ROW_NUMBER() OVER (
                            PARTITION BY
                                T.yr,
                                F.rep_date,
                                LTRIM(RTRIM(ISNULL(F.location_cd, ''))),
                                LTRIM(RTRIM(ISNULL(F.divcode, ''))),
                                LTRIM(RTRIM(ISNULL(F.seccode, ''))),
                                LTRIM(RTRIM(ISNULL(F.Group_cd, '')))
                            ORDER BY ISNULL(F.new_farmer_nos, 0) DESC, ISNULL(F.discontined_nos, 0) DESC
                        ) AS rn
                    FROM TargetSnap AS T
                    JOIN dbo.MIS_CMS_FARMER_COUNT_DATA1 AS F
                        ON F.rep_date = T.snap_date
                    WHERE 1=1 {f_filter}
                )
                SELECT
                    yr AS s,
                    SUM(new_farmer_nos) AS new_farmers,
                    SUM(discontined_nos) AS exit_farmers
                FROM Dedup
                WHERE rn = 1
                GROUP BY yr
            """),
            params,
        ).fetchall()
        return {int(r.s): (_i(r.new_farmers), _i(r.exit_farmers)) for r in rows}

    def _build_season_comparison(
        self,
        conn,
        selected_season: int,
        unit_upper: str,
        division_clean: str,
        calendar_mode: str = "season",
    ) -> dict[str, Any]:
        is_fy_mode = calendar_mode == "fy"
        w_filter = self._unit_div_clause(unit_upper, division_clean, "W.Location_cd", "W.division")
        p_filter = self._unit_div_clause(unit_upper, division_clean, "P.Location_cd", "P.Division_Name")
        r_filter = self._unit_div_clause(unit_upper, division_clean, "R.location_cd", "R.division")

        if is_fy_mode:
            seasons = [selected_season - 2, selected_season - 1, selected_season]
            fy_max_dt = date(seasons[-1] + 1, 4, 1).isoformat()
            cur_min_dt = date(seasons[0], 4, 1).isoformat()
            fy_params: dict[str, Any] = {
                "fy_max_dt": fy_max_dt,
                "cur_min_dt": cur_min_dt,
            }
            if unit_upper != "ALL":
                fy_params["unit_code"] = unit_upper
            if division_clean.upper() != "ALL":
                fy_params["division_name"] = division_clean

            w_rows = conn.execute(
                text(f"""
                    SELECT
                        CASE WHEN MONTH(W.WeighmentDate) >= 4 THEN YEAR(W.WeighmentDate) ELSE YEAR(W.WeighmentDate) - 1 END AS s,
                        SUM(ISNULL(W.NetWeight, 0)) AS crushed_mt
                    FROM dbo.mis_cms_weighment AS W
                    WHERE W.WeighmentDate >= :cur_min_dt
                      AND W.WeighmentDate < :fy_max_dt
                      {w_filter}
                    GROUP BY CASE WHEN MONTH(W.WeighmentDate) >= 4 THEN YEAR(W.WeighmentDate) ELSE YEAR(W.WeighmentDate) - 1 END
                """),
                fy_params,
            ).fetchall()
            w_map = {int(r.s): _f(r.crushed_mt, 0) for r in w_rows}

            p_rows = conn.execute(
                text(f"""
                    SELECT
                        CASE WHEN MONTH(P.PlotOverDate) >= 4 THEN YEAR(P.PlotOverDate) ELSE YEAR(P.PlotOverDate) - 1 END AS s,
                        SUM(ISNULL(P.Crushed_Qty, 0)) AS supply_mt,
                        SUM(ISNULL(P.Extent, 0)) AS ext
                    FROM dbo.MIS_CMS_Plotwise_Supply AS P
                    WHERE P.PlotOverDate >= :cur_min_dt
                      AND P.PlotOverDate < :fy_max_dt
                      AND P.PlotOverDate > '1900-01-01'
                      {p_filter}
                    GROUP BY CASE WHEN MONTH(P.PlotOverDate) >= 4 THEN YEAR(P.PlotOverDate) ELSE YEAR(P.PlotOverDate) - 1 END
                """),
                fy_params,
            ).fetchall()
            p_map = {
                int(r.s): (
                    _f(r.supply_mt, 0),
                    round(_f(r.supply_mt) / _f(r.ext), 1) if _f(r.ext) > 0 else 0.0,
                )
                for r in p_rows
                if r.s is not None
            }

            r_rows = conn.execute(
                text(f"""
                    SELECT
                        CASE WHEN MONTH(R.RegisteredDate) >= 4 THEN YEAR(R.RegisteredDate) ELSE YEAR(R.RegisteredDate) - 1 END AS s,
                        SUM(ISNULL(R.Extent, 0)) AS reg_area,
                        COUNT(DISTINCT R.RyotM_UID) AS farmers
                    FROM dbo.MIS_CMS_Registration AS R
                    WHERE R.RegisteredDate >= :cur_min_dt
                      AND R.RegisteredDate < :fy_max_dt
                      {r_filter}
                    GROUP BY CASE WHEN MONTH(R.RegisteredDate) >= 4 THEN YEAR(R.RegisteredDate) ELSE YEAR(R.RegisteredDate) - 1 END
                """),
                fy_params,
            ).fetchall()
            r_map = {int(r.s): (_f(r.reg_area, 0), _i(r.farmers)) for r in r_rows}
        else:
            # Compare 3 consecutive operational seasons (always include seasons with crushing data)
            avail_rows = conn.execute(
                text("SELECT DISTINCT CAST(wgt_season AS INT) AS s FROM dbo.mis_cms_weighment WHERE wgt_season IS NOT NULL ORDER BY s ASC")
            ).fetchall()
            wgt_seasons = [int(r[0]) for r in avail_rows if r[0]]
            if not wgt_seasons:
                seasons = [selected_season - 2, selected_season - 1, selected_season]
            else:
                eligible = [s for s in wgt_seasons if s <= selected_season]
                if len(eligible) >= 3:
                    seasons = eligible[-3:]
                else:
                    seasons = wgt_seasons[-3:]

            season_strs = [str(s) for s in seasons]
            w_sql_in = ", ".join(f":s{i}" for i in range(len(seasons)))
            s_params: dict[str, Any] = {f"s{i}": seasons[i] for i in range(len(seasons))}
            s_params.update({f"ss{i}": season_strs[i] for i in range(len(seasons))})
            p_sql_in = ", ".join(f":ss{i}" for i in range(len(seasons)))
            if unit_upper != "ALL":
                s_params["unit_code"] = unit_upper
            if division_clean.upper() != "ALL":
                s_params["division_name"] = division_clean

            w_rows = conn.execute(
                text(f"""
                    SELECT CAST(W.wgt_season AS INT) AS s, SUM(ISNULL(W.NetWeight, 0)) AS crushed_mt
                    FROM dbo.mis_cms_weighment AS W
                    WHERE W.wgt_season IN ({w_sql_in}) {w_filter}
                    GROUP BY CAST(W.wgt_season AS INT)
                """),
                s_params,
            ).fetchall()
            w_map = {int(r.s): _f(r.crushed_mt, 0) for r in w_rows}

            p_rows = conn.execute(
                text(f"""
                    SELECT
                        TRY_CAST(P.season AS INT) AS s,
                        SUM(ISNULL(P.Crushed_Qty, 0)) AS supply_mt,
                        SUM(ISNULL(P.Extent, 0)) AS ext
                    FROM dbo.MIS_CMS_Plotwise_Supply AS P
                    WHERE P.season IN ({p_sql_in}) {p_filter}
                    GROUP BY TRY_CAST(P.season AS INT)
                """),
                s_params,
            ).fetchall()
            p_map = {
                int(r.s): (
                    _f(r.supply_mt, 0),
                    round(_f(r.supply_mt) / _f(r.ext), 1) if _f(r.ext) > 0 else 0.0,
                )
                for r in p_rows
                if r.s is not None
            }

            r_rows = conn.execute(
                text(f"""
                    SELECT
                        CAST(R.season AS INT) AS s,
                        SUM(ISNULL(R.Extent, 0)) AS reg_area,
                        COUNT(DISTINCT R.RyotM_UID) AS farmers
                    FROM dbo.MIS_CMS_Registration AS R
                    WHERE R.season IN ({w_sql_in}) {r_filter}
                    GROUP BY CAST(R.season AS INT)
                """),
                s_params,
            ).fetchall()
            r_map = {int(r.s): (_f(r.reg_area, 0), _i(r.farmers)) for r in r_rows}

        churn_map = self._query_farmer_count_churn(conn, seasons, unit_upper, division_clean)

        def _change_pct(vals: list[float]) -> float | None:
            if len(vals) < 2 or not vals[0]:
                return None
            return round(((vals[-1] - vals[0]) / vals[0]) * 100.0, 1)

        def _yoy_change_pct(vals: list[float]) -> float | None:
            if len(vals) < 2 or not vals[-2]:
                return None
            return round(((vals[-1] - vals[-2]) / vals[-2]) * 100.0, 1)

        supply_vals = [p_map.get(s, (0.0, 0.0))[0] for s in seasons]
        crushed_vals = [w_map.get(s, 0.0) for s in seasons]
        yield_vals = [p_map.get(s, (0.0, 0.0))[1] for s in seasons]
        area_vals = [r_map.get(s, (0.0, 0))[0] for s in seasons]
        farmer_vals = [float(r_map.get(s, (0.0, 0))[1]) for s in seasons]
        new_farmer_vals = [float(churn_map.get(s, (0, 0))[0]) for s in seasons]
        exit_farmer_vals = [float(churn_map.get(s, (0, 0))[1]) for s in seasons]

        metrics = [
            {"metric": "Cane Supply (MT)", "values": supply_vals, "change_pct": _change_pct(supply_vals), "yoy_change_pct": _yoy_change_pct(supply_vals), "decimals": 0},
            {"metric": "Cane Crushing (MT)", "values": crushed_vals, "change_pct": _change_pct(crushed_vals), "yoy_change_pct": _yoy_change_pct(crushed_vals), "decimals": 0},
            {"metric": "Yield (T/Acre)", "values": yield_vals, "change_pct": _change_pct(yield_vals), "yoy_change_pct": _yoy_change_pct(yield_vals), "decimals": 1},
            {"metric": "Registered Area (Acres)", "values": area_vals, "change_pct": _change_pct(area_vals), "yoy_change_pct": _yoy_change_pct(area_vals), "decimals": 0},
            {"metric": "Registered Farmers", "values": [int(v) for v in farmer_vals], "change_pct": _change_pct(farmer_vals), "yoy_change_pct": _yoy_change_pct(farmer_vals), "decimals": 0},
            {"metric": "Newly Registered Farmers", "values": [int(v) for v in new_farmer_vals], "change_pct": _change_pct(new_farmer_vals), "yoy_change_pct": _yoy_change_pct(new_farmer_vals), "decimals": 0},
            {"metric": "Exit Farmers", "values": [int(v) for v in exit_farmer_vals], "change_pct": _change_pct(exit_farmer_vals), "yoy_change_pct": _yoy_change_pct(exit_farmer_vals), "decimals": 0},
        ]

        return {
            "seasons": [{"season": s, "label": _season_label(s)} for s in seasons],
            "metrics": metrics,
        }

    def _build_variety_performance(
        self,
        conn,
        params: dict[str, Any],
        unit_upper: str,
        division_clean: str,
        range_start: date | None,
        range_end: date | None,
        scope_ctx: dict[str, Any],
    ) -> dict[str, Any]:
        is_fy_mode = scope_ctx["is_fy_mode"]
        period_clean = scope_ctx["period_clean"]
        quarter_months = scope_ctx["quarter_months"]

        p_filter = self._unit_div_clause(unit_upper, division_clean, "P.Location_cd", "P.Division_Name")
        p_scope = self._scope_predicates(
            "plt", "P.PlotOverDate", "P.season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )

        rows = conn.execute(
            text(f"""
                SELECT
                    COALESCE(NULLIF(LTRIM(RTRIM(P.VarietyName)), ''), 'UNKNOWN') AS variety,
                    SUM(ISNULL(P.Extent, 0)) AS area_acres,
                    SUM(ISNULL(P.Crushed_Qty, 0)) AS crushed_mt
                FROM dbo.MIS_CMS_Plotwise_Supply AS P
                WHERE {p_scope} {p_filter}
                GROUP BY COALESCE(NULLIF(LTRIM(RTRIM(P.VarietyName)), ''), 'UNKNOWN')
                ORDER BY crushed_mt DESC, area_acres DESC
            """),
            params,
        ).fetchall()

        mode = "harvest"
        if not rows:
            # Fallback to Registration varieties if Plotwise has no records yet (e.g., Season 2026)
            r_filter = self._unit_div_clause(unit_upper, division_clean, "R.location_cd", "R.division")
            r_scope = self._scope_predicates(
                "reg", "R.RegisteredDate", "R.season", is_fy_mode, period_clean, range_start, range_end, quarter_months
            )
            rows = conn.execute(
                text(f"""
                    SELECT
                        COALESCE(NULLIF(LTRIM(RTRIM(R.varietyname)), ''), 'UNKNOWN') AS variety,
                        SUM(ISNULL(R.Extent, 0)) AS area_acres,
                        CAST(0 AS DECIMAL(18,2)) AS crushed_mt
                    FROM dbo.MIS_CMS_Registration AS R
                    WHERE {r_scope} {r_filter}
                    GROUP BY COALESCE(NULLIF(LTRIM(RTRIM(R.varietyname)), ''), 'UNKNOWN')
                    ORDER BY area_acres DESC
                """),
                params,
            ).fetchall()
            mode = "registration"

        total_crushed = sum(_f(r.crushed_mt) for r in rows)
        total_area = sum(_f(r.area_acres) for r in rows)
        share_denom = total_crushed if (mode == "harvest" and total_crushed > 0) else total_area

        top_4 = rows[:4]
        rest = rows[4:]
        out_rows = []
        for r in top_4:
            area = _f(r.area_acres, 0)
            crushed = _f(r.crushed_mt, 0)
            raw_area = _f(r.area_acres)
            raw_cr = _f(r.crushed_mt)
            yld = round(raw_cr / raw_area, 1) if (raw_area > 0 and raw_cr > 0) else 0.0
            share = _pct(raw_cr if (mode == "harvest" and total_crushed > 0) else raw_area, share_denom, 1)
            out_rows.append(
                {
                    "variety": str(r.variety),
                    "area_acres": area,
                    "crushed_mt": crushed,
                    "yield_ta": yld,
                    "share_pct": share,
                }
            )

        if rest:
            r_area = sum(_f(r.area_acres) for r in rest)
            r_cr = sum(_f(r.crushed_mt) for r in rest)
            out_rows.append(
                {
                    "variety": "Others",
                    "area_acres": round(r_area, 0),
                    "crushed_mt": round(r_cr, 0),
                    "yield_ta": round(r_cr / r_area, 1) if (r_area > 0 and r_cr > 0) else 0.0,
                    "share_pct": _pct(r_cr if (mode == "harvest" and total_crushed > 0) else r_area, share_denom, 1),
                }
            )

        return {
            "mode": mode,
            "rows": out_rows,
            "total_varieties": len(rows),
        }

    def _build_support_and_spend_overview(
        self,
        conn,
        params: dict[str, Any],
        unit_upper: str,
        division_clean: str,
        range_start: date | None,
        range_end: date | None,
        scope_ctx: dict[str, Any],
    ) -> dict[str, Any]:
        is_fy_mode = scope_ctx["is_fy_mode"]
        period_clean = scope_ctx["period_clean"]
        quarter_months = scope_ctx["quarter_months"]

        # Mode 1: Crop Loan & Farmer Financing/Drip Coverage (MIS_CMS_Registration)
        r_filter = self._unit_div_clause(unit_upper, division_clean, "R.location_cd", "R.division")
        r_scope = self._scope_predicates(
            "reg", "R.RegisteredDate", "R.season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )
        cat_rows = conn.execute(
            text(f"""
                SELECT
                    {ANALYTICS_FINANCING_CASE_SQL} AS category,
                    COUNT(DISTINCT R.RyotM_UID) AS farmers,
                    SUM(ISNULL(R.Extent, 0)) AS acres
                FROM dbo.MIS_CMS_Registration AS R
                WHERE {r_scope} {r_filter}
                GROUP BY {ANALYTICS_FINANCING_CASE_SQL}
            """),
            params,
        ).fetchall()

        sorted_cats = sorted(cat_rows, key=lambda r: ANALYTICS_FINANCING_ORDER.get(str(r.category), 9))
        total_acres = sum(_f(r.acres, 1) for r in sorted_cats)
        loan_items = [
            {
                "name": str(r.category),
                "acres": _f(r.acres, 0),
                "farmers": _i(r.farmers),
                "pct": _pct(_f(r.acres), total_acres, 1),
            }
            for r in sorted_cats
            if _f(r.acres) > 0
        ]

        # Mode 2: Operational Harvest & Seed Setts Spend in ₹ Cr (mis_cms_weighment + MIS_CMS_Setts_Supply_Receipt)
        w_filter = self._unit_div_clause(unit_upper, division_clean, "W.Location_cd", "W.division")
        w_scope = self._scope_predicates(
            "wgt", "W.WeighmentDate", "W.wgt_season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )
        w_spend = conn.execute(
            text(f"""
                SELECT
                    SUM(ISNULL(W.NetWeight, 0) * ISNULL(W.CuttingRate, 0)) AS cutting_amt,
                    SUM(ISNULL(W.NetWeight, 0) * ISNULL(W.TransportRate, 0)) AS transport_amt
                FROM dbo.mis_cms_weighment AS W
                WHERE {w_scope} {w_filter}
            """),
            params,
        ).fetchone()

        s_filter = self._unit_div_clause(unit_upper, division_clean, "S.Location_cd", "S.Rec_division")
        s_scope = self._scope_predicates(
            "setts", "S.Rec_Docdate", "S.Rec_Season", is_fy_mode, period_clean, range_start, range_end, quarter_months
        )
        s_spend = conn.execute(
            text(f"""
                SELECT
                    SUM(ISNULL(S.Rec_Qtyintonnes, 0) * ISNULL(S.Rec_Rate, 0)) AS setts_amt,
                    SUM(ISNULL(S.Rec_tr_amount, 0) + ISNULL(S.Rec_tr_subs_amount, 0)) AS setts_trans_subs
                FROM dbo.MIS_CMS_Setts_Supply_Receipt AS S
                WHERE {s_scope} {s_filter}
            """),
            params,
        ).fetchone()

        cutting_cr = _format_cr(_f(w_spend.cutting_amt if w_spend else 0))
        transport_cr = _format_cr(_f(w_spend.transport_amt if w_spend else 0))
        setts_cr = _format_cr(_f(s_spend.setts_amt if s_spend else 0))
        subs_cr = _format_cr(_f(s_spend.setts_trans_subs if s_spend else 0))
        total_spend_cr = round(cutting_cr + transport_cr + setts_cr + subs_cr, 2)

        spend_items = [
            {"name": "Cutting Charges", "amount_cr": cutting_cr, "pct": _pct(cutting_cr, total_spend_cr, 1)},
            {"name": "Transport Charges", "amount_cr": transport_cr, "pct": _pct(transport_cr, total_spend_cr, 1)},
            {"name": "Setts Seed Value", "amount_cr": setts_cr, "pct": _pct(setts_cr, total_spend_cr, 1)},
            {"name": "Setts Trans. & Subsidy", "amount_cr": subs_cr, "pct": _pct(subs_cr, total_spend_cr, 1)},
        ]
        spend_items = [it for it in spend_items if it["amount_cr"] > 0]

        return {
            "financing": {
                "total_acres": round(total_acres, 0),
                "crop_loan_acres": next((it["acres"] for it in loan_items if it["name"] == "Crop Loan"), 0),
                "items": loan_items,
            },
            "ops_spend": {
                "total_cr": total_spend_cr,
                "items": spend_items,
            },
            "source_note": ANALYTICS_SOURCE_NOTES["support_overview"],
        }

    @staticmethod
    def _build_key_insights(
        season: int,
        unit_upper: str,
        division_clean: str,
        target_achievement: dict[str, Any],
        conversion_funnel: dict[str, Any],
        division_performance: dict[str, Any],
        balance_disposal: dict[str, Any],
        season_comparison: dict[str, Any],
    ) -> list[dict[str, Any]]:
        insights: list[dict[str, Any]] = []
        s_lbl = _season_label(season)
        scope_lbl = (
            division_clean
            if division_clean.upper() != "ALL"
            else (ANALYTICS_UNIT_SHORT_LABELS.get(unit_upper, unit_upper) if unit_upper != "ALL" else "all 3 units")
        )

        # 1. Supply / Crushing YoY comparison
        comp_seasons = [s["season"] for s in season_comparison.get("seasons", [])]
        metrics_by_name = {m["metric"]: m for m in season_comparison.get("metrics", [])}
        supply_m = metrics_by_name.get("Cane Supply (MT)", {})
        yield_m = metrics_by_name.get("Yield (T/Acre)", {})
        reg_area_m = metrics_by_name.get("Registered Area (Acres)", {})

        if season in comp_seasons:
            idx = comp_seasons.index(season)
            cur_sup = supply_m.get("values", [0])[idx] if idx < len(supply_m.get("values", [])) else 0
            prev_sup = supply_m.get("values", [0])[idx - 1] if idx > 0 else 0
            if prev_sup > 0 and cur_sup > 0:
                diff_pct = round(((cur_sup - prev_sup) / prev_sup) * 100.0, 1)
                trend = "up" if diff_pct >= 0 else "down"
                direction_word = "up" if diff_pct >= 0 else "down"
                top_div = (division_performance.get("top_3") or [None])[0]
                if top_div and division_clean.upper() == "ALL":
                    top_note = (
                        f", led by {top_div['division']} ({top_div['unit_code']})"
                        if division_performance.get("mode") == "unit"
                        else f", led by {top_div['division']} ({top_div['unit_short']})"
                    )
                else:
                    top_note = ""
                insights.append(
                    {
                        "type": trend,
                        "headline": f"Cane supply is {direction_word} by {abs(diff_pct):.1f}%",
                        "detail": f"vs {_season_label(comp_seasons[idx - 1])} across {scope_lbl}{top_note}.",
                    }
                )
        else:
            # Standing season fallback (e.g. 2026)
            ach = target_achievement.get("achievement_pct", 0)
            insights.append(
                {
                    "type": "info",
                    "headline": f"Season {s_lbl} is in planting & growth phase",
                    "detail": f"{_i(target_achievement.get('actual_acres', 0)):,} Acres registered ({ach:.1f}% of target).",
                }
            )

        # 2. Target achievement / registration change
        ach_pct = target_achievement.get("achievement_pct", 0)
        delta_pct = target_achievement.get("delta_pct")
        if delta_pct is not None:
            insights.append(
                {
                    "type": "up" if delta_pct >= 0 else "down",
                    "headline": f"Target achievement at {ach_pct:.1f}% ({'+' if delta_pct >= 0 else ''}{delta_pct:.1f}%)",
                    "detail": f"vs {target_achievement.get('prev_season_label')} ({_i(target_achievement.get('actual_acres', 0)):,} / {_i(target_achievement.get('target_acres', 0)):,} Acres).",
                }
            )
        elif reg_area_m.get("change_pct") is not None:
            chg = reg_area_m["change_pct"]
            insights.append(
                {
                    "type": "up" if chg >= 0 else "down",
                    "headline": f"Registered area shifted {'+' if chg >= 0 else ''}{chg:.1f}%",
                    "detail": f"across {scope_lbl} over the last 3 seasons.",
                }
            )

        # 3. Yield performance
        if season in comp_seasons:
            idx = comp_seasons.index(season)
            cur_y = yield_m.get("values", [0])[idx] if idx < len(yield_m.get("values", [])) else 0
            prev_y = yield_m.get("values", [0])[idx - 1] if idx > 0 else 0
            if prev_y > 0 and cur_y > 0:
                y_diff = round(((cur_y - prev_y) / prev_y) * 100.0, 1)
                insights.append(
                    {
                        "type": "up" if y_diff >= 0 else "down",
                        "headline": f"Cane yield {'improved' if y_diff >= 0 else 'declined'} by {abs(y_diff):.1f}%",
                        "detail": f"averaging {cur_y:.1f} T/Acre vs {prev_y:.1f} T/Acre in {_season_label(comp_seasons[idx - 1])}.",
                    }
                )

        # 4. Balance area & perished crop alert
        bal_ac = balance_disposal.get("balance_area_acres", 0)
        per_ac = balance_disposal.get("perished_acres", 0)
        per_note = f" ({_i(per_ac):,} Acres marked perished)" if per_ac > 0 else ""
        insights.append(
            {
                "type": "info",
                "headline": f"{_i(bal_ac):,} Acres standing balance area",
                "detail": f"awaiting harvest in Season {s_lbl}{per_note}.",
            }
        )

        return insights[:4]
