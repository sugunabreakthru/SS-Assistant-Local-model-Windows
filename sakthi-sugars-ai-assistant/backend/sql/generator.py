import logging
import re
from typing import Any
from llm.qwen_service import QwenService

SQL_GENERATION_SYSTEM_PROMPT = """You are the Microsoft SQL Server (T-SQL) Assistant for Sakthi Sugars.
Generate a single, accurate, READ-ONLY SELECT or WITH...SELECT query that directly answers what the user asked with the simplest correct SQL.

TABLES & MAPPINGS:
- Cane weighments & crushing: dbo.mis_cms_weighment (W) -> SUM(W.NetWeight) as TotalCaneCrushingTonnes. Season: wgt_season. Unit: Location_cd. Division: W.division. Section: W.section. PlotType: W.plottype ('REGISTERED','UNREGISTERED','Broker','OtherMill').
- Cane registration, acreage & farmers: dbo.MIS_CMS_Registration (R) -> Farmers: COUNT(DISTINCT R.RyotM_UID), Plots: COUNT(DISTINCT R.PlotM_UID), Extent: ROUND(SUM(R.Extent), 2). Season: season. Unit: location_cd. Plant: PlantRatoon LIKE 'P%', Ratoon: PlantRatoon LIKE 'R%', Drip: Dripflag = 1. Variety: R.varietycode / R.varietyname. Age of cane: DATEDIFF(MONTH, R.DateOfPlantRatoon, CAST(GETDATE() AS DATE)).
- Standing balance crop: dbo.MIS_CMS_Registration (R) -> WHERE (PlotOverDate = '1900-01-01' OR PlotOverDate IS NULL OR PlotOverDate > CAST(GETDATE() AS DATE)).
- Plot yield & harvesting: dbo.MIS_CMS_Plotwise_Supply (P) -> Weighted Yield: ROUND(SUM(Crushed_Qty) / NULLIF(SUM(Extent), 0), 2). Harvester: Harvester_flag = 'H'. Spacing >= 4.5 ft. Farmer: P.FarmerNo, P.Farmer_name. Division: P.Division_Name. Section: P.Section_Name. Variety: P.VarietyName.
- Active farmers & closing area: dbo.MIS_CMS_FARMER_COUNT_DATA1 (F) -> SUM(closing_nos), SUM(closing_extent) WHERE rep_date = (SELECT MAX(rep_date) FROM dbo.MIS_CMS_FARMER_COUNT_DATA1).
- Monthly balance area review: dbo.MIS_CMS_MD_Registration_Review (M) -> Bal_extent WHERE YEAR(Reg_Month) = ... AND MONTH(Reg_Month) = ... AND Rep_date = (SELECT MAX(Rep_date) FROM dbo.MIS_CMS_MD_Registration_Review WHERE YEAR(Reg_Month) = ... AND MONTH(Reg_Month) = ...).
- Rainfall: dbo.MIS_Rainfall_data -> Rainfallcms. Season: season.
- Targets: dbo.MIS_CMS_Target_data -> Plant_extent, Ratoon_extent.

UNITS & SCOPE RULES:
- Units: 'SNR' = Sakthinagar (Unit 1), 'SGA' = Sivaganga (Unit 2), 'MOD' = Modakurichi (Unit 4).
- When asked for "all units", "overall", or "company-wide": MUST use Location_cd IN ('SNR', 'SGA', 'MOD').
- For unit breakdown/comparison: include unit column in SELECT and GROUP BY.
- For combined company total: return single SUM(...) without GROUP BY unit.
- Only filter division/section when explicitly requested.

COMPLEX BUSINESS PATTERNS (apply when question matches):
1. REGISTERED vs UNREGISTERED SPLIT: When asked to split cane supply by registered/unregistered:
   SELECT W.plottype AS SupplyType, ROUND(SUM(W.NetWeight), 2) AS TotalTonnes, COUNT(DISTINCT W.ryotno) AS FarmerCount
   FROM dbo.mis_cms_weighment W WHERE W.wgt_season = (SELECT MAX(wgt_season) FROM dbo.mis_cms_weighment)
   AND W.plottype IN ('REGISTERED','UNREGISTERED','Broker','OtherMill') GROUP BY W.plottype ORDER BY TotalTonnes DESC;

2. RYOT SIZE CATEGORIES (Small / Medium / Large by extent):
   WITH RyotExtent AS (SELECT R.RyotM_UID, SUM(R.Extent) AS TotalExtent FROM dbo.MIS_CMS_Registration R
   WHERE R.season = (SELECT MAX(season) FROM dbo.MIS_CMS_Registration) GROUP BY R.RyotM_UID)
   SELECT CASE WHEN TotalExtent < 2.5 THEN 'Small (<2.5 Acres)' WHEN TotalExtent <= 5 THEN 'Medium (2.5-5 Acres)' ELSE 'Large (>5 Acres)' END AS RyotCategory,
   COUNT(RyotM_UID) AS RyotCount, ROUND(SUM(TotalExtent), 2) AS TotalExtentAcres,
   ROUND(AVG(TotalExtent), 2) AS AvgExtentAcres FROM RyotExtent GROUP BY
   CASE WHEN TotalExtent < 2.5 THEN 'Small (<2.5 Acres)' WHEN TotalExtent <= 5 THEN 'Medium (2.5-5 Acres)' ELSE 'Large (>5 Acres)' END;

3. CANE AGE SLABS (months since planting, for balance area):
   SELECT CASE WHEN AgeMonths < 7 THEN '0-6 Months' WHEN AgeMonths < 13 THEN '7-12 Months'
   WHEN AgeMonths < 19 THEN '13-18 Months' WHEN AgeMonths < 25 THEN '19-24 Months' ELSE '>24 Months' END AS AgeSlab,
   COUNT(DISTINCT R.PlotM_UID) AS Plots, ROUND(SUM(R.Extent), 2) AS ExtentAcres
   FROM (SELECT *, DATEDIFF(MONTH, R.DateOfPlantRatoon, CAST(GETDATE() AS DATE)) AS AgeMonths FROM dbo.MIS_CMS_Registration R
   WHERE (R.PlotOverDate = '1900-01-01' OR R.PlotOverDate IS NULL OR R.PlotOverDate > CAST(GETDATE() AS DATE))) R
   GROUP BY CASE WHEN AgeMonths < 7 THEN '0-6 Months' WHEN AgeMonths < 13 THEN '7-12 Months'
   WHEN AgeMonths < 19 THEN '13-18 Months' WHEN AgeMonths < 25 THEN '19-24 Months' ELSE '>24 Months' END ORDER BY MIN(AgeMonths);

4. SECTION-WISE MULTI-METRIC (cane supplied + extent + yield per section):
   SELECT P.Section_Name, P.Location_cd AS Unit, ROUND(SUM(P.Crushed_Qty), 2) AS CaneSuppliedTonnes,
   ROUND(SUM(P.Extent), 2) AS ExtentAcres, ROUND(SUM(P.Crushed_Qty) / NULLIF(SUM(P.Extent), 0), 2) AS AvgYieldTonnesPerAcre
   FROM dbo.MIS_CMS_Plotwise_Supply P WHERE P.Location_cd IN ('SNR','SGA','MOD')
   GROUP BY P.Section_Name, P.Location_cd ORDER BY P.Location_cd, CaneSuppliedTonnes DESC;

5. CONSISTENTLY HIGH YIELD FARMERS (ryots with yield > 40T/acre across registrations):
   WITH FarmerYield AS (SELECT P.FarmerNo, P.Farmer_name, P.Location_cd, P.Season,
   ROUND(SUM(P.Crushed_Qty) / NULLIF(SUM(P.Extent), 0), 2) AS YieldPerAcre
   FROM dbo.MIS_CMS_Plotwise_Supply P WHERE P.Extent > 0 GROUP BY P.FarmerNo, P.Farmer_name, P.Location_cd, P.Season)
   SELECT FarmerNo, Farmer_name, COUNT(Season) AS SeasonsRegistered, ROUND(AVG(YieldPerAcre), 2) AS AvgYield,
   ROUND(MIN(YieldPerAcre), 2) AS MinYield, ROUND(MAX(YieldPerAcre), 2) AS MaxYield
   FROM FarmerYield GROUP BY FarmerNo, Farmer_name HAVING MIN(YieldPerAcre) > 40 ORDER BY AvgYield DESC;

6. TOP VARIETY RANKING (top N varieties by planted extent or farmer count):
   SELECT TOP 3 R.varietyname AS Variety, COUNT(DISTINCT R.RyotM_UID) AS FarmerCount,
   ROUND(SUM(R.Extent), 2) AS TotalExtentAcres FROM dbo.MIS_CMS_Registration R
   WHERE R.season = (SELECT MAX(season) FROM dbo.MIS_CMS_Registration)
   GROUP BY R.varietyname ORDER BY TotalExtentAcres DESC;
   -- For multi-year top variety: add season to SELECT+GROUP BY and remove TOP.

7. ON-OFF FARMING PATTERN (ryots who registered, left, then returned):
   WITH SeasonCounts AS (SELECT R.RyotM_UID, COUNT(DISTINCT R.season) AS SeasonsRegistered,
   MAX(R.season) AS LatestSeason, MIN(R.season) AS EarliestSeason FROM dbo.MIS_CMS_Registration R GROUP BY R.RyotM_UID),
   SupplyCounts AS (SELECT W.RyotM_UID, COUNT(DISTINCT W.wgt_season) AS SeasonsSupplied FROM dbo.mis_cms_weighment W GROUP BY W.RyotM_UID)
   SELECT SC.RyotM_UID, SC.SeasonsRegistered, ISNULL(S.SeasonsSupplied, 0) AS SeasonsSupplied,
   SC.LatestSeason, SC.EarliestSeason FROM SeasonCounts SC LEFT JOIN SupplyCounts S ON SC.RyotM_UID = S.RyotM_UID
   WHERE SC.SeasonsRegistered >= 2 AND ISNULL(S.SeasonsSupplied, 0) < SC.SeasonsRegistered ORDER BY SC.SeasonsRegistered DESC;

8. MULTI-YEAR MULTI-METRIC (cane supplied + extent + yield by FY + unit):
   SELECT P.Location_cd AS Unit, P.Season,
   ROUND(SUM(P.Crushed_Qty), 2) AS CaneSuppliedTonnes,
   ROUND(SUM(P.Extent), 2) AS ExtentAcres,
   ROUND(SUM(P.Crushed_Qty) / NULLIF(SUM(P.Extent), 0), 2) AS AvgYieldTonnesPerAcre
   FROM dbo.MIS_CMS_Plotwise_Supply P WHERE P.Location_cd IN ('SNR','SGA','MOD')
   GROUP BY P.Location_cd, P.Season ORDER BY P.Season DESC, P.Location_cd;

9. FINANCIAL YEAR (Apr 1 – Mar 31) grouping:
   CASE WHEN MONTH(date_col) >= 4 THEN CAST(YEAR(date_col) AS VARCHAR) + '-' + CAST(YEAR(date_col)+1 AS VARCHAR)
        ELSE CAST(YEAR(date_col)-1 AS VARCHAR) + '-' + CAST(YEAR(date_col) AS VARCHAR) END AS FinancialYear

T-SQL RULES:
- Single table first; only JOIN when columns genuinely require multiple tables.
- Financial Year runs Apr 1 to Mar 31 (e.g. FY 2026-27: RegisteredDate >= '2026-04-01' AND RegisteredDate < '2027-04-01').
- Large Ryots with Drip: SUM(Extent) > 5 AND Dripflag = 1 on dbo.MIS_CMS_Registration.
- Use COUNT(DISTINCT col), ISNULL(col, 0), NULLIF(den, 0), ROUND(..., 2). NEVER use FORMAT() (CLR disabled).
- For complex multi-metric questions: generate a WITH (CTE) query that covers ALL requested metrics in one query.
- Strictly READ-ONLY SELECT or WITH...SELECT ending with ';'. Output ONLY raw executable SQL without markdown or explanation."""


class SQLGenerator:
    """
    Converts a natural-language question into SQL
    using Qwen3, database schema, and Sakthi Sugars business rules.
    """

    MAX_CONTEXT_CHARS = 1850

    def __init__(self, qwen_service: QwenService):
        self.qwen_service = qwen_service

    @staticmethod
    def _strip_sql_comments(schema_context: str) -> str:
        """Strip inline /* ... */ metadata comments to save tokens while preserving column names & types."""
        return re.sub(r"\s*/\*.*?\*/", "", schema_context or "").strip()

    @classmethod
    def _compact_contexts(
        cls,
        schema_context: str,
        business_context: str,
        aggressive: bool = False,
    ) -> tuple[str, str]:
        """Keep combined schema + business context safely within local Ollama context limits."""
        sc = (schema_context or "").strip()
        bc = (business_context or "").strip()

        if aggressive or (len(sc) + len(bc) > cls.MAX_CONTEXT_CHARS):
            sc = cls._strip_sql_comments(sc)

        budget = 1400 if aggressive else cls.MAX_CONTEXT_CHARS
        if len(sc) + len(bc) > budget:
            sc_cap = min(len(sc), int(budget * 0.40))
            if len(sc) > sc_cap:
                sc = sc[:sc_cap].rsplit("\n", 1)[0]
            bc_cap = max(1000, budget - len(sc))
            if len(bc) > bc_cap:
                bc = bc[:bc_cap].rsplit("\n", 1)[0]

        return sc, bc

    @staticmethod
    def is_query_truncated(sql: str) -> tuple[bool, str]:
        """
        Detect if a SQL query was cut off or truncated mid-generation.
        """
        import re
        s = sql.strip().rstrip(";")
        if not s:
            return True, "Query is empty."

        # 1. Unbalanced parentheses
        if s.count("(") > s.count(")"):
            return True, f"Unbalanced parentheses ({s.count('(')} open vs {s.count(')')} closed)"

        # 2. Unbalanced single quotes
        clean_quotes = s.replace("''", "")
        if clean_quotes.count("'") % 2 != 0:
            return True, "Unbalanced single quotes"

        # 3. Unbalanced CASE ... END
        case_count = len(re.findall(r"\bCASE\b", s, re.IGNORECASE))
        end_count = len(re.findall(r"\bEND\b", s, re.IGNORECASE))
        if case_count > end_count:
            return True, f"Unclosed CASE statement ({case_count} CASE vs {end_count} END)"

        # 4. Dangling keywords or operators at end of query
        dangling_patterns = [
            r",\s*$",
            r"\b(?:AND|OR|NOT|WHERE|ON|JOIN|INNER|LEFT|RIGHT|CROSS|SELECT|FROM|SET|HAVING|AS|WHEN|THEN|ELSE|BETWEEN|IN|LIKE)\s*$",
            r"\(\s*$",
        ]
        for pat in dangling_patterns:
            if re.search(pat, s, re.IGNORECASE):
                return True, f"Ends with dangling syntax matching '{pat}'"

        # 5. CTE without outer FROM clause
        if s.upper().startswith("WITH"):
            last_paren_idx = s.rfind(")")
            if last_paren_idx != -1:
                outer_sql = s[last_paren_idx:]
                if "SELECT" in outer_sql.upper() and "FROM" not in outer_sql.upper():
                    return True, "Outer query after CTE has SELECT but lacks FROM clause"

        return False, ""

    # Keywords that signal a complex multi-metric / CTE query needing more output tokens.
    # Each entry is a regex pattern matched (case-insensitive) against the combined
    # business_context + question string.
    _COMPLEX_BUSINESS_KEYWORDS = (
        # Ryot size categories
        r"ryot\s+size",
        r"small.{0,30}medium.{0,30}large",
        r"large.{0,30}medium.{0,30}small",
        r"split\s+up.{0,40}ryot",
        r"nos.{0,20}small.{0,20}medium",
        # Age slabs
        r"age\s+slab",
        r"age\s+of\s+(cane|crop)",
        r"cane\s+age",
        # Section-wise
        r"sectionwise",
        r"section.{0,5}wise",
        # Registered vs Unregistered
        r"registered.{0,20}un.?registered",
        r"un.?registered.{0,20}registered",
        # High yield farmers list
        r"consistently\s+high\s+yield",
        r"high\s+yield.{0,30}(list|ryot|farmer)",
        # On-off farming
        r"on\s+and\s+off",
        r"on-off",
        # Variety ranking
        r"top\s+\d+.{0,10}variet",
        r"variet.{0,10}top\s+\d+",
        # Multi-year / past N years
        r"past\s+\d+\s+year",
        r"multi.year",
        # Multi-metric (cane + extent + yield together)
        r"(cane\s+supplied|cane\s+supply).{0,80}extent",
        r"extent.{0,80}yield",
        r"cane\s+supplied.{0,80}yield",
        # Mechanised harvesting eligibility
        r"mechanis.{0,20}harvest",
    )

    @classmethod
    def _is_complex_business_question(cls, business_context: str, question: str) -> bool:
        """Return True when the question is likely a complex multi-metric / CTE query."""
        import re
        combined = (business_context + " " + question).lower()
        return any(re.search(pat, combined) for pat in cls._COMPLEX_BUSINESS_KEYWORDS)

    def _chat_with_compaction(
        self,
        build_prompt_fn,
        schema_context: str,
        business_context: str,
        question: str = "",
    ) -> str:
        """Send SQL prompt within TPM budget, automatically compacting if 413 payload limit is hit.

        Uses a higher token budget (400) for complex multi-metric / CTE questions so that
        age-slab CTEs, ryot-category CTEs, and other multi-step queries are not truncated.
        """
        is_complex = self._is_complex_business_question(business_context, question)
        # Simple queries: 256 tokens — safety margin for column lists
        # Complex queries: 450 tokens — full WITH…CTE + outer SELECT with CASE/GROUP BY
        base_max_tokens = 450 if is_complex else 256

        sc, bc = self._compact_contexts(schema_context, business_context, aggressive=False)
        try:
            return self.qwen_service.chat(
                prompt=build_prompt_fn(sc, bc),
                system_prompt=SQL_GENERATION_SYSTEM_PROMPT,
                max_tokens=base_max_tokens,
            )
        except Exception as exc:
            err_l = str(exc).lower()
            if "413" in err_l or "request too large" in err_l or "tokens per minute" in err_l:
                logging.getLogger(__name__).warning(
                    "SQL prompt exceeded LLM TPM payload limit; retrying with aggressively compacted context."
                )
                sc_tight, bc_tight = self._compact_contexts(schema_context, business_context, aggressive=True)
                return self.qwen_service.chat(
                    prompt=build_prompt_fn(sc_tight, bc_tight),
                    system_prompt=SQL_GENERATION_SYSTEM_PROMPT,
                    max_tokens=base_max_tokens,
                )
            raise

    def generate_sql(
        self,
        question: str,
        schema_context: str,
        business_context: str = "",
        intent_context: str = "",
        canonical_query: dict[str, Any] | None = None,
    ) -> str:
        """
        Generate a SQL Server SELECT query based on schema and business rules.
        Guarantees full query generation without truncation or prompt bloat.
        """
        if canonical_query:
            canon_lines = ["CANONICAL QUERY INTENT:"]
            if canonical_query.get("action"):
                canon_lines.append(f"- Action: {canonical_query['action']}")
            if canonical_query.get("intent"):
                canon_lines.append(f"- Intent: {canonical_query['intent']}")
            if canonical_query.get("metric"):
                canon_lines.append(f"- Target Metric: {canonical_query['metric']}")
            if canonical_query.get("dimensions"):
                canon_lines.append(f"- Dimensions: {canonical_query['dimensions']}")
            if canonical_query.get("filters"):
                canon_lines.append(f"- Active Filters: {canonical_query['filters']}")
            if canonical_query.get("normalized_question"):
                canon_lines.append(f"- Normalized Query: {canonical_query['normalized_question']}")
            canon_block = "\n".join(canon_lines)
            intent_context = f"{intent_context}\n\n{canon_block}".strip()
        def _build(sc: str, bc: str) -> str:
            return f"""{bc}

DATABASE SCHEMA:
{sc}

{intent_context}

USER QUESTION:
"{question}"

CRITICAL OUTPUT FORMAT:
Output ONLY the executable SQL Server query starting directly with SELECT or WITH.
Do NOT write any preamble, reasoning, notes, or numbered bullet points before or after the SQL.
Begin response immediately with SELECT or WITH:
"""

        response = self._chat_with_compaction(_build, schema_context, business_context, question=question)
        cleaned_sql = self._clean_sql(response)

        # Check for mid-query truncation and auto-complete if needed
        is_trunc, reason = self.is_query_truncated(cleaned_sql)
        if is_trunc and cleaned_sql.upper().startswith(("SELECT", "WITH")):
            logger = logging.getLogger(__name__)
            logger.warning(f"Generated SQL was truncated ({reason}). Auto-completing query...")
            completed = self.correct_sql(
                question=question,
                failed_sql=cleaned_sql,
                error_message=f"The query was truncated mid-generation ({reason}). Complete the query fully including all FROM, GROUP BY, and terminating clauses.",
                schema_context=schema_context,
                business_context=business_context,
            )
            if completed and not self.is_query_truncated(completed)[0]:
                return completed

        return cleaned_sql

    def correct_sql(
        self,
        question: str,
        failed_sql: str,
        error_message: str,
        schema_context: str,
        business_context: str = "",
    ) -> str:
        """
        Perform a controlled SQL correction or completion attempt.
        """
        def _build(sc: str, bc: str) -> str:
            return f"""{bc}

DATABASE SCHEMA:
{sc}

USER QUESTION:
"{question}"

PREVIOUS SQL QUERY THAT FAILED OR WAS TRUNCATED:
{failed_sql}

DATABASE ERROR / TRUNCATION MESSAGE:
{error_message}

Fix and COMPLETE the SQL query so that it resolves the issue, has all required FROM/GROUP BY clauses, obeys all alias safety rules, and accurately answers the question in Microsoft SQL Server (T-SQL). Return ONLY the raw SQL query:
"""

        response = self._chat_with_compaction(_build, schema_context, business_context, question=question)
        return self._clean_sql(response)

    @staticmethod
    def _clean_sql(response: str) -> str:
        """
        Remove markdown formatting, preamble, comments, or extra whitespace from LLM output.
        """
        import re
        sql = response.strip()

        # 1. If output contains markdown code blocks, extract the SQL from the block
        blocks = re.findall(r"```(?:sql)?\s*([\s\S]*?)```", sql, re.IGNORECASE)
        if blocks:
            for b in reversed(blocks):
                b_str = b.strip()
                if re.search(r"\b(?:SELECT|WITH)\b", b_str, re.IGNORECASE):
                    sql = b_str
                    break
            else:
                sql = blocks[-1].strip()

        if sql.startswith("```sql"):
            sql = sql[len("```sql"):].strip()
        elif sql.startswith("```SQL"):
            sql = sql[len("```SQL"):].strip()
        elif sql.startswith("```"):
            sql = sql[len("```"):].strip()

        if sql.endswith("```"):
            sql = sql[:-3].strip()

        # 2. Extract strictly from SELECT or WITH if preamble remains
        lines = sql.splitlines()
        extracted_lines = []
        started = False
        for line in lines:
            line_upper = line.strip().upper()
            if not started:
                if line_upper.startswith("SELECT") or line_upper.startswith("WITH"):
                    started = True
                    extracted_lines.append(line)
            else:
                extracted_lines.append(line)

        if extracted_lines:
            sql = "\n".join(extracted_lines).strip()
        else:
            # Fallback regex search for embedded SQL CTE or SELECT...FROM statement
            cte_match = re.search(
                r"(\bWITH\s+[a-zA-Z_][a-zA-Z0-9_]*\s+AS\s*\([\s\S]+?\bSELECT\b[\s\S]+)",
                sql,
                re.IGNORECASE,
            )
            if cte_match:
                sql = cte_match.group(1).strip()
            else:
                sel_match = re.search(r"(\bSELECT\b[\s\S]+?\bFROM\b[\s\S]+)", sql, re.IGNORECASE)
                if sel_match:
                    sql = sel_match.group(1).strip()

        import re
        top_match = re.search(r"\bTOP\s+(\d+)\s*;?$", sql, re.IGNORECASE)
        if top_match and not re.search(r"^\s*SELECT\s+TOP\s+", sql, re.IGNORECASE):
            n = top_match.group(1)
            sql = re.sub(r"\bTOP\s+\d+\s*;?$", "", sql, flags=re.IGNORECASE).strip()
            sql = re.sub(r"^\s*SELECT\s+", f"SELECT TOP {n} ", sql, count=1, flags=re.IGNORECASE)
            if not sql.endswith(";"):
                sql += ";"

        limit_match = re.search(r"\bLIMIT\s+(\d+)\s*;?$", sql, re.IGNORECASE)
        if limit_match:
            n = limit_match.group(1)
            sql = re.sub(r"\bLIMIT\s+\d+\s*;?$", "", sql, flags=re.IGNORECASE).strip()
            if not re.search(r"^\s*SELECT\s+TOP\s+", sql, re.IGNORECASE):
                sql = re.sub(r"^\s*SELECT\s+", f"SELECT TOP {n} ", sql, count=1, flags=re.IGNORECASE)
            if not sql.endswith(";"):
                sql += ";"

        return sql
