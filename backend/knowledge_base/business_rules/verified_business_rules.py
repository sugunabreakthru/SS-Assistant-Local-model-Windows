"""
Verified Shared Business Rules for Sakthi Sugars AI Assistant.
Decoupled from individual table knowledge bases.
"""

from typing import Any

FACTORY_UNITS_RULES = """FACTORY UNITS & BRANCH CODES (Location_cd / location_cd / Location_CD):
- Relevant Sakthi Sugars Unit Codes:
  * 'SNR' = Sakthinagar Branch / Unit 1 (Sakthinagar, Appakudal, Erode)
  * 'SGA' = Sivaganga Branch / Unit 2 (Padamathur, Sivaganga)
  * 'MOD' = Modakurichi Branch / Unit 4 (Modakurichi, Erode)

1. ALL-UNITS SCOPE RULE:
- When the user asks for data covering:
  * 'all units', 'all factories', 'across all units', 'across all factories', 'combined units'
  * 'overall', 'company-wide', 'total for the entire company', 'unit-wise comparison across all units'
  * 'all 3 units', '3 units', 'three units', 'the three units', 'the 3 units'
  * 'across SNR, SGA, and MOD'
- The SQL query MUST include every applicable unit from the database: 'SNR', 'SGA', and 'MOD'.
- When the user requests all units, the query MUST include all three units unless the database or business logic explicitly establishes a different applicable scope.
- NEVER default to any single unit ('SNR', 'SGA', or 'MOD') when the user has requested all units.

2. SEASON-SPECIFIC QUESTIONS ACROSS ALL UNITS:
- When user asks season-specific questions across all units (e.g. 'Show cane crushing for all units in 2025 season', 'Give me season-wise registration for all units', 'Compare all units during 2025 season', 'What is the total cane supplied across all units for this season?'):
  1. Identify the requested season or seasonal year.
  2. Apply the correct season/date range based on the existing Sakthi Sugars seasonal business logic (e.g. wgt_season = 2025, season = 2025, or DateOfPlantRatoon date range).
  3. Include SNR, SGA, and MOD in the query.
  4. Retrieve records belonging to all applicable units.
  5. Aggregate data correctly when the user asks for a combined total.
  6. Return unit-wise results when the user asks for a comparison or breakdown.
  7. NEVER silently restrict the query to one unit.

3. SQL FILTERING RULES:
- When the scope is all units, use the appropriate unit filter:
  location_cd IN ('SNR', 'SGA', 'MOD')
- DO NOT use location_cd = 'SNR' or any other single-unit equality condition when the user has requested all units.
- Apply the unit filter using the correct unit/location column for the table being queried:
  * dbo.mis_cms_weighment: Location_cd IN ('SNR', 'SGA', 'MOD')
  * dbo.MIS_CMS_Registration: location_cd IN ('SNR', 'SGA', 'MOD')
  * dbo.MIS_CMS_Plotwise_Supply: Location_cd IN ('SNR', 'SGA', 'MOD')
  * dbo.MIS_CMS_Target_data: Location_CD IN ('SNR', 'SGA', 'MOD')
  * dbo.MIS_CMS_MD_Registration_Review: Location_cd IN ('SNR', 'SGA', 'MOD')
  * dbo.MIS_CMS_Plot_DisposalExtent: Location_cd IN ('SNR', 'SGA', 'MOD')
  * dbo.MIS_CMS_Setts_Supply_Receipt: Location_cd IN ('SNR', 'SGA', 'MOD')
  * dbo.MIS_CMS_FARMER_COUNT_DATA1: location_cd IN ('SNR', 'SGA', 'MOD')
  * dbo.MIS_Rainfall_data: Location_cd IN ('SNR', 'SGA', 'MOD')

4. AGGREGATION RULES:
A. Unit-wise breakdown:
   If user asks: 'Show crushing for all units during 2025 season' or 'Give me season-wise registration for all units':
   Return results separately for each unit (include Location_cd in SELECT and GROUP BY).
B. Combined total:
   If user asks: 'What is the total crushing across all units during the 2025 season?', 'Show overall crushing for 2025 season', or 'Total for the entire company':
   Return the combined total of SNR + SGA + MOD. Do NOT group by unit when user explicitly wants a single combined company-wide total, unless unit-wise details are also requested.
C. Comparison:
   If user asks: 'Compare all units during the 2025 season' or 'Compare the three units for 2025 season':
   Return each unit separately (GROUP BY Location_cd) so the user can compare their values.
- Never mix unit-wise breakdown and combined total in a way that makes the result confusing or double-counted.

5. UNIT SCOPE PRIORITY:
1. Explicitly specified unit -> use ONLY the requested unit (e.g. 'SNR crushing' -> location_cd = 'SNR').
2. Explicitly specified multiple units -> use ONLY the specified units (e.g. 'SNR and SGA' -> location_cd IN ('SNR', 'SGA')).
3. Explicitly specified all units / company-wide / overall -> include SNR, SGA, and MOD (location_cd IN ('SNR', 'SGA', 'MOD')).
4. Unit not specified -> follow existing default unit-selection behavior and business rules; do not automatically assume all units unless existing system logic defines that behavior.

6. PREVENT SINGLE-UNIT SELECTION ERRORS:
- When user requests all units, the AI must NOT:
  * Select only the first unit returned from the schema or knowledge base.
  * Default to SNR, SGA, or MOD individually.
  * Use a single-unit equality filter.
  * Retrieve only one unit's records and present them as company-wide data.
  * Ignore other units because one unit appears more frequently in the database.
  * Infer the unit based on the first available record.
  * Return an answer for only one unit without clearly stating that the data is incomplete.
- If a unit is missing from the dataset for the requested season, do not silently omit it from unit-wise output. Show the unit and indicate that no data was found, where appropriate.

7. SEASON AND UNIT SCOPE MUST BE INDEPENDENT:
- The season filter and unit filter must be treated as two separate, independent conditions.
- The requested season determines the date/season range.
- The requested unit scope determines which units are included.
- Applying a season filter must NEVER cause the unit scope to be reduced to one unit!
- For all-unit seasonal queries, both filters must be applied together: correct seasonal range AND all applicable unit codes."""

FINANCIAL_YEAR_RULES = """FINANCIAL YEAR (FY) DEFINITIONS & CALCULATION LOGIC:
- Financial Year starts on April 1 and ends on March 31 of the following year.
  * FY 2026–27 means April 1, 2026 to March 31, 2027.
  * Use half-open date filters: WHERE DateCol >= '2026-04-01' AND DateCol < '2027-04-01'.
  * NEVER use an end-date condition like DateCol <= '2027-03-31' because it truncates records with timestamps on March 31.
- Registration Timeline & Monthly Registration (Table: dbo.MIS_CMS_Registration):
  * For monthly registration queries in FY 2026–27:
    SELECT YEAR(RegisteredDate) AS Year, MONTH(RegisteredDate) AS Month, ROUND(SUM(Extent), 2) AS Total_Extent
    FROM dbo.MIS_CMS_Registration
    WHERE RegisteredDate >= '2026-04-01' AND RegisteredDate < '2027-04-01'
    GROUP BY YEAR(RegisteredDate), MONTH(RegisteredDate)
    ORDER BY Year, Month;
- Monthly Plant Crop Extent and Count in SNR:
  * Plant Crop is PlantRatoon LIKE 'P%'.
  * SELECT YEAR(RegisteredDate) AS Year, MONTH(RegisteredDate) AS Month,
           ROUND(SUM(CASE WHEN PlantRatoon LIKE 'P%' THEN Extent ELSE 0 END), 2) AS Plant_Extent,
           COUNT(CASE WHEN PlantRatoon LIKE 'P%' THEN 1 END) AS Plant_Count
    FROM dbo.MIS_CMS_Registration
    WHERE location_cd = 'SNR' AND RegisteredDate >= '2026-04-01' AND RegisteredDate < '2027-04-01' AND Season >= 2026
    GROUP BY YEAR(RegisteredDate), MONTH(RegisteredDate)
    ORDER BY Year, Month;
- For Crop Extent by Planting Date (DateOfPlantRatoon):
  * FY 2024–25: DateOfPlantRatoon >= '2024-04-01' AND DateOfPlantRatoon < '2025-04-01'.
- For Weighbridge Crushing / Cane Supply (Table: dbo.mis_cms_weighment):
  * Date column: WeighmentDate.
  * FY 2024–25: WeighmentDate >= '2024-04-01' AND WeighmentDate < '2025-04-01'."""

SEASONAL_YEAR_RULES = """SEASONAL YEAR (SY) DEFINITIONS & CALCULATION LOGIC:
- Seasonal Year runs from October 1 to September 30 of the following year.
  * Example: SY 2023–24 = 01-Oct-2023 to 30-Sep-2024.
  * Example: SY 2024–25 = 01-Oct-2024 to 30-Sep-2025.
- For Planting & Ratoon Extent Calculations (Table: MIS_AI.dbo.MIS_CMS_Registration):
  * Always use MIS_AI.dbo.MIS_CMS_Registration for planting and ratoon extent calculations.
  * Always use DateOfPlantRatoon to determine the relevant Seasonal Year.
  * Derivation Logic:
    - If MONTH(DateOfPlantRatoon) >= 10 (October–December), assign the current calendar year as the starting year: YEAR(DateOfPlantRatoon).
    - If MONTH(DateOfPlantRatoon) <= 9 (January–September), assign the previous calendar year as the starting year: YEAR(DateOfPlantRatoon) - 1.
  * Year label format: 'YYYY-YY' (e.g., CONCAT(SY_StartYear, '-', RIGHT(CAST(SY_StartYear + 1 AS VARCHAR(4)), 2))).
  * Always calculate total extent using SUM(Extent).
  * Group the records by the derived Seasonal Year.
  * Exclude records with NULL DateOfPlantRatoon from year-wise calculations (WHERE DateOfPlantRatoon IS NOT NULL).
  * For filtering a specific Seasonal Year (e.g., SY 2023–24):
    DateOfPlantRatoon >= '2023-10-01' AND DateOfPlantRatoon < '2024-10-01'
  * For filtering onwards (e.g., 2020–21 onwards):
    DateOfPlantRatoon >= '2020-10-01'
- CRITICAL DISTINCTION:
  * Do NOT confuse Financial Year (April–March) with Seasonal Year (October–September)!
  * Do NOT use the integer 'season' column when the user requests Seasonal Year (SY) date-range calculations."""

ADMINISTRATIVE_HIERARCHY_RULES = """ADMINISTRATIVE HIERARCHY RULES:
- Unit, Division, Section, and Village are distinct hierarchical administrative levels, NEVER interchangeable:
  * Factory Unit: 'SNR', 'SGA', 'MOD' (column: Location_cd / location_cd).
  * Division: Geographic farming command division (e.g., 'BHAVANI', 'ANTHIYUR', 'ERODE'). Column: division / Division_Name / divname.
  * Section: Subdivision within a division. Column: section / Section_Name / secname. Code: sectcd / SecCode / seccode.
  * Village: Local revenue village. Column: village / Village_Name / vil_cd.
- Apply a dimension filter ONLY when the question explicitly requires it. If asked for registered farmers in Unit 1, filter ONLY on unit (R.location_cd = 'SNR'). Do NOT add division, section, or village joins/filters!"""

BALANCE_VS_CLOSING_AREA_RULES = """CRITICAL DISTINCTION: BALANCE AREA VS CLOSING AREA:
- Balance Area (Standing Crop in field):
  * Definition: Standing crop area remaining in the field to be harvested.
  * Primary Table: dbo.MIS_CMS_Registration.
  * Formula: SUM(CASE WHEN R.PlotOverDate = '1900-01-01' OR R.PlotOverDate IS NULL OR R.PlotOverDate > CAST(GETDATE() AS DATE) THEN R.Extent ELSE 0 END).
  * Also tracked at executive reporting level in dbo.MIS_CMS_MD_Registration_Review (column Bal_extent).
  * For a specific historical month snapshot (e.g. November 2025):
    Filter YEAR(Reg_Month) = 2025 AND MONTH(Reg_Month) = 11 AND apply the month condition to the MAX(Rep_date) snapshot selection:
    SELECT Location_cd, SUM(Bal_extent) AS Total_Bal_Extent
    FROM dbo.MIS_CMS_MD_Registration_Review
    WHERE YEAR(Reg_Month) = 2025 AND MONTH(Reg_Month) = 11
      AND Rep_date = (SELECT MAX(Rep_date) FROM dbo.MIS_CMS_MD_Registration_Review WHERE YEAR(Reg_Month) = 2025 AND MONTH(Reg_Month) = 11)
    GROUP BY Location_cd;
- Closing Area (Net Active Farmer Base Extent):
  * Definition: Net active registered farmer base acreage remaining at the close of reporting.
  * Primary Table: dbo.MIS_CMS_FARMER_COUNT_DATA1 (column closing_extent on latest rep_date).
  * Formula: SUM(F.closing_extent) WHERE rep_date = (SELECT MAX(rep_date) FROM dbo.MIS_CMS_FARMER_COUNT_DATA1).
  * It is NOT standing crop balance area."""

MECHANIZED_HARVESTING_GLOBAL_RULES = """MECHANIZED HARVESTING VERIFIED DEFINITIONS:
- Field Eligibility: Recorded in dbo.MIS_CMS_Plotwise_Supply under column Harvester_flag ('H' = Harvester eligible, 'M' = Manual). Verified eligible value is 'H'. NEVER assume '1', 'Y', or 'TRUE'.
- Spacing Threshold: Row spacing >= 4.5 ft is required for harvester machines.
  Filter: PlantSpacing IN ('4.5 FEET', '5 FEET', '5.5 FEET', '6 FEET', '6.5 FEET', '8 FEET') or TRY_CAST(RTRIM(REPLACE(PlantSpacing, ' FEET', '')) AS DECIMAL(5,2)) >= 4.5.
- Delivery Harvest Method at Weighbridge: In dbo.mis_cms_weighment under column har_size ('Machine' vs 'Manual'). Do NOT confuse field eligibility with actual weighbridge delivery method."""

RYOT_HOLDING_SIZE_RULES = """BUSINESS LOGIC: RYOTS & DRIP IRRIGATION CLASSIFICATION (SIMPLE DIRECT QUERY)
Table: dbo.MIS_CMS_Registration
Relevant Columns:
- RyotM_UID: Unique Ryot ID
- Extent: Registered land extent in acres
- Dripflag: Drip irrigation indicator (1 = Yes, 0 = No, NULL = No)
- season: Seasonal year (values: 2022 to 2026, latest is 2026)

Business Query Patterns:
1. Large Ryots With Drip:
   Filter WHERE Dripflag = 1 AND season = '2026' GROUP BY RyotM_UID HAVING SUM(Extent) > 5.
   For Count / Numbers:
   SELECT COUNT(*) AS LargeRyotsWithDrip
   FROM (
       SELECT RyotM_UID, SUM(Extent) AS TotalExtent
       FROM dbo.MIS_CMS_Registration
       WHERE Dripflag = 1
         AND season = (SELECT MAX(season) FROM dbo.MIS_CMS_Registration)
       GROUP BY RyotM_UID
       HAVING SUM(Extent) > 5
   ) AS LargeRyots;
   (Returns exactly 567 Ryots for season 2026).

   For Listing:
   SELECT RyotM_UID, SUM(Extent) AS TotalExtent
   FROM dbo.MIS_CMS_Registration
   WHERE Dripflag = 1
     AND season = (SELECT MAX(season) FROM dbo.MIS_CMS_Registration)
   GROUP BY RyotM_UID
   HAVING SUM(Extent) > 5
   ORDER BY TotalExtent DESC;

2. Large Ryots Without Drip:
   Filter WHERE (Dripflag = 0 OR Dripflag IS NULL) AND season = ... GROUP BY RyotM_UID HAVING SUM(Extent) > 5.
   SELECT COUNT(*) AS LargeRyotsWithoutDrip
   FROM (
       SELECT RyotM_UID, SUM(Extent) AS TotalExtent
       FROM dbo.MIS_CMS_Registration
       WHERE (Dripflag = 0 OR Dripflag IS NULL)
         AND season = (SELECT MAX(season) FROM dbo.MIS_CMS_Registration)
       GROUP BY RyotM_UID
       HAVING SUM(Extent) > 5
   ) AS LargeRyots;

3. Small Ryots Without Drip:
   Filter WHERE (Dripflag = 0 OR Dripflag IS NULL) AND season = ... GROUP BY RyotM_UID HAVING SUM(Extent) < 2.5.
   SELECT COUNT(*) AS SmallRyotsWithoutDrip
   FROM (
       SELECT RyotM_UID, SUM(Extent) AS TotalExtent
       FROM dbo.MIS_CMS_Registration
       WHERE (Dripflag = 0 OR Dripflag IS NULL)
         AND season = (SELECT MAX(season) FROM dbo.MIS_CMS_Registration)
       GROUP BY RyotM_UID
       HAVING SUM(Extent) < 2.5
   ) AS SmallRyots;"""

CANE_SUPPLY_EXTENT_YIELD_RULES = """CANE SUPPLIED, EXTENT, AND YIELD CALCULATION RULES:
- Primary Table: dbo.MIS_CMS_Plotwise_Supply (alias: P)
- When a question asks for Cane Supplied, Extent, and Yield (or plotwise supply and yield):
  * ALWAYS query dbo.MIS_CMS_Plotwise_Supply!
  * Cane Supplied (Tonnes) = ROUND(SUM(P.Crushed_Qty), 2)
  * Extent (Acres) = ROUND(SUM(P.Extent), 2)
  * Average Yield (Tonnes/Acre) = ROUND(SUM(P.Crushed_Qty) / NULLIF(SUM(P.Extent), 0), 2)
  * For '3 units', ALWAYS include P.Location_cd in both SELECT and GROUP BY:
    CASE P.Location_cd
        WHEN 'SNR' THEN 'Unit 1 (Sakthinagar)'
        WHEN 'SGA' THEN 'Unit 2 (Sivaganga)'
        WHEN 'MOD' THEN 'Unit 4 (Modakurichi)'
        ELSE P.Location_cd
    END AS Unit
  * Financial Year (April-March): Group by DateOfPlantRatoon (planting/ratoon initiation date):
    CASE 
        WHEN MONTH(P.DateOfPlantRatoon) >= 4 THEN CONCAT(YEAR(P.DateOfPlantRatoon), '-', RIGHT(CAST(YEAR(P.DateOfPlantRatoon) + 1 AS VARCHAR(4)), 2))
        ELSE CONCAT(YEAR(P.DateOfPlantRatoon) - 1, '-', RIGHT(CAST(YEAR(P.DateOfPlantRatoon) AS VARCHAR(4)), 2))
    END AS FinancialYear
    WHERE P.DateOfPlantRatoon IS NOT NULL
  * CRITICAL: NEVER use dbo.mis_cms_weighment for Extent because the extent column in weighment is duplicated on every trip/truck slip, causing massive duplication.
  * CRITICAL: NEVER use UNION ALL between dbo.mis_cms_weighment and dbo.MIS_CMS_Registration for Yield calculations."""

SQL_SERVER_SYNTAX_RULES = """SQL SERVER (T-SQL) SIMPLICITY & SAFETY RULES:
- All queries must be strictly READ-ONLY SELECT statements (or WITH ... SELECT CTEs).
- Prefer ONE source table when it contains all required information.
- Use explicit table aliases (e.g. FROM dbo.mis_cms_weighment AS W) and prefix EVERY column reference with its declared alias.
- NEVER use aggregate functions (e.g. SUM, AVG) inside a GROUP BY clause (SQL Server Error 144). Calculate aggregates in a CTE first if grouping by aggregate tiers/slabs.
- Handle NULLs safely with ISNULL(col, 0) and prevent divide-by-zero using NULLIF(denominator, 0).
- Round calculated metrics (yield, averages, percentages) using ROUND(..., 2).
- Do NOT automatically add default season or date filters unless the user explicitly asks for 'current season', 'latest season', or a specific period."""

CANE_AGE_CALCULATION_RULES = """CANE AGE VS CROP TYPE (PLANT / RATOON) - CRITICAL RULES:
1. AGE IS NOT CROP TYPE:
   - NEVER use or alias PlantRatoon ('P', 'R-1', 'R-2', 'Plant', 'Ratoon') as 'Age'!
   - PlantRatoon represents CROP TYPE / CROP CYCLE (Plant crop vs Ratoon stage), NOT the age of the crop.
   - When the user asks for 'age', 'cane age', 'crop age', 'how many days old', 'standing crop age', or 'age slabs/buckets', they want the actual time elapsed in DAYS (or months) from the planting/ratoon date!
2. AGE IN DAYS FORMULAS (Always calculated from DateOfPlantRatoon):
   - Standing / Unharvested Crop (dbo.MIS_CMS_Registration R):
     * Age in Days: DATEDIFF(day, R.DateOfPlantRatoon, CAST(GETDATE() AS DATE))
     * Average Age in Days: ROUND(AVG(DATEDIFF(day, R.DateOfPlantRatoon, CAST(GETDATE() AS DATE)) * 1.0), 0) AS AvgAgeInDays
     * Age in Months: ROUND(AVG(DATEDIFF(day, R.DateOfPlantRatoon, CAST(GETDATE() AS DATE)) * 1.0 / 30.0), 1) AS AvgAgeInMonths
   - Harvested / Supplied Plots (dbo.MIS_CMS_Plotwise_Supply P):
     * Age at Harvest in Days: DATEDIFF(day, P.DateOfPlantRatoon, ISNULL(P.PlotOverDate, CAST(GETDATE() AS DATE)))
     * Average Age in Days: ROUND(AVG(DATEDIFF(day, P.DateOfPlantRatoon, ISNULL(P.PlotOverDate, CAST(GETDATE() AS DATE))) * 1.0), 0) AS AvgAgeInDays
   - Weighbridge Deliveries (dbo.mis_cms_weighment W JOIN dbo.MIS_CMS_Registration R ON W.PlotM_UID = R.PlotM_UID):
     * Cane Age in Days: DATEDIFF(day, R.DateOfPlantRatoon, W.WeighmentDate)
     * Average Cane Age in Days: ROUND(AVG(DATEDIFF(day, R.DateOfPlantRatoon, W.WeighmentDate) * 1.0), 0) AS AvgCaneAgeInDays
3. AGE SLABS / BRACKETS (e.g. Variety - Age - Yield Slab or Age Distribution):
   - Group by actual age in days (using CASE on DATEDIFF(day, DateOfPlantRatoon, ...)):
     * '< 300 Days' (or 'Below 300 Days (<10 Mo)')
     * '300 - 360 Days' (or '300 - 360 Days (10-12 Mo)')
     * '> 360 Days' (or 'Above 360 Days (>12 Mo)')
   - Or include ROUND(AVG(DATEDIFF(day, DateOfPlantRatoon, ...)), 0) AS AvgAgeInDays.
   - NEVER put PlantRatoon as Age or AgeSlab!"""


def get_relevant_business_rules(question: str) -> list[str]:
    """
    Select ONLY the business rules relevant to the specific user question.
    Avoids injecting irrelevant global glossaries into the prompt.
    """
    q_lower = question.lower()
    selected_rules: list[str] = []

    # Factory unit rules
    unit_keywords = [
        "unit", "units", "snr", "sga", "mod", "sakthinagar", "sivaganga", "modakurichi",
        "factory", "factories", "branch", "branches",
        "all units", "all factories", "across all units", "across all factories",
        "overall", "combined units", "company-wide", "company wide",
        "entire company", "three units", "all 3 units", "3 units", "the three units", "the 3 units",
        "unit-wise", "unitwise", "factory-wise", "factorywise",
        "across units", "across factories", "total for the entire company"
    ]
    if any(k in q_lower for k in unit_keywords):
        selected_rules.append(FACTORY_UNITS_RULES)

    # Financial year rules
    if any(k in q_lower for k in ["financial year", "financial season", "fy", "completed financial", "fy-", "fy ", "financial"]):
        selected_rules.append(FINANCIAL_YEAR_RULES)

    # Seasonal year rules
    if any(k in q_lower for k in ["seasonal year", "seasonal season", "sy", "seasonal", "sy-", "sy ", "season-wise extent", "season wise extent", "seasonal year-wise"]):
        selected_rules.append(SEASONAL_YEAR_RULES)

    # If question compares years or asks for year-wise planting/ratoon extent without specifying FY vs SY, include both
    if any(k in q_lower for k in ["year-wise", "year wise", "yearwise", "compare"]) and any(k in q_lower for k in ["extent", "planting", "ratoon", "year"]):
        if FINANCIAL_YEAR_RULES not in selected_rules:
            selected_rules.append(FINANCIAL_YEAR_RULES)
        if SEASONAL_YEAR_RULES not in selected_rules:
            selected_rules.append(SEASONAL_YEAR_RULES)

    # Balance area vs closing area rules
    if any(k in q_lower for k in ["balance area", "standing crop", "bal_extent", "closing area", "closing extent", "standing cane"]):
        selected_rules.append(BALANCE_VS_CLOSING_AREA_RULES)

    # Mechanized harvesting rules
    if any(k in q_lower for k in ["mechanized", "mechanised", "harvester", "harvest_flag", "harvest flag", "spacing", "4.5"]):
        selected_rules.append(MECHANIZED_HARVESTING_GLOBAL_RULES)

    # Cane supplied, extent, and yield rules
    if any(k in q_lower for k in ["yield", "cane supplied", "plotwise"]) and any(k in q_lower for k in ["extent", "supplied", "crushed", "plot"]):
        selected_rules.append(CANE_SUPPLY_EXTENT_YIELD_RULES)

    # Ryot holding size and drip facility rules
    if any(k in q_lower for k in ["large", "small", "medium", "holding", "drip", "ryot", "farmer size", "landholding"]):
        selected_rules.append(RYOT_HOLDING_SIZE_RULES)

    # Administrative hierarchy rules (when administrative hierarchy dimensions are explicitly involved)
    if any(k in q_lower for k in ["division", "section", "village", "taluk", "hierarchy", "administrative"]):
        selected_rules.append(ADMINISTRATIVE_HIERARCHY_RULES)

    # Cane age rules
    if any(k in q_lower for k in ["age", "days old", "crop life", "duration", "how old", "how many days", "much days"]):
        selected_rules.append(CANE_AGE_CALCULATION_RULES)

    return selected_rules

