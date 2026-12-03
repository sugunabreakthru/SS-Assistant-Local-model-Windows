# Sakthi Sugars AI Assistant — Domain Knowledge & Business Rules

## 1. Company & Sugar Industry Domain Knowledge
Sakthi Sugars Limited (SSL) is a major Indian sugar manufacturing corporation. Key operations include:
- **Sugarcane Sourcing & Contracting**: Entering into formal registration agreements with sugarcane farmers (ryots) for designated field plots.
- **Factory Processing Facilities (Units)**:
  - **SNR**: Sakthinagar Branch / Unit 1 (Appakudal, Erode District, Tamil Nadu).
  - **SGA**: Sivaganga Branch / Unit 2 (Padamathur, Sivaganga District, Tamil Nadu).
  - **MOD**: Modakurichi Branch / Unit 4 (Modakurichi, Erode District, Tamil Nadu). Note: Displayed as **Unit 4** in C-level reporting, while the underlying database code is always `'MOD'`.
- **Cane Crushing & Crushing Season**: The annual period during which mature sugarcane is harvested, delivered to the sugar mills, weighed at factory weighbridges, and crushed for sugar manufacturing.
- **Crop Types & Lifecycle**:
  - **Plant Cane (`'P'`)**: First crop cycle grown from vegetative cuttings (seed setts).
  - **Ratoon Cane (`'R%'`)**: Subsequent crop cycles resprouting from the root stool after harvest (R-1, R-2, R-3, etc.).
- **Sugar Recovery Rate (%)**: The percentage of manufactured white sugar recovered from total sugarcane crushed. Officially published in Sakthi Sugars Annual Reports: 2021 (8.96%), 2022 (9.34%), 2023 (9.41%), 2024 (8.96%), 2025 (8.18%), 2026 (7.91%).

---

## 2. Database Schema Knowledge
All operational Sakthi Sugars business data resides in Microsoft SQL Server database `MIS_AI` under the `dbo` schema.

Key Authoritative Tables:
1. `dbo.MIS_CMS_Registration`: Sugarcane farmer registrations, registered area (Extent in Acres), crop cycle (Plant vs Ratoon), drip irrigation, and balance crop.
2. `dbo.MIS_CMS_Plotwise_Supply`: Plot-level harvest supply, Crushed_Qty, Setts_Qty, Extent, and agricultural yield per acre.
3. `dbo.mis_cms_weighment`: Authoritative weighbridge weighment slips, NetWeight (Tonnes), supply channels (Registered, Broker, Other Mill), and cutting/transport charges.
4. `dbo.MIS_CMS_MD_Registration_Review`: Periodic executive snapshot review tracking monthly balance unharvested extent (`Bal_extent`) by reporting month (`Reg_Month`) and snapshot date (`Rep_date`).
5. `dbo.MIS_Rainfall_data`: Daily precipitation (`Rainfallcms`), temperature, and atmospheric humidity by weather observatory.
6. `dbo.MIS_CMS_Target_data`: Planting targets for Plant crop (`Plant_extent`) and Ratoon crop (`Ratoon_extent`) by division, section, week, and season.
7. `dbo.MIS_CMS_FARMER_COUNT_DATA1`: Registered farmer movement reconciliations (opening, new farmers, renewals, plot-overs, discontinued, closing net active farmers `closing_nos` and extent `closing_extent`).

---

## 3. Financial-Year & Seasonal-Year Logic

### Financial Year (FY)
- **Start Date**: April 1st of the starting year.
- **End Date**: March 31st of the following year.
- **Naming**: `FY 2026–27` represents April 1, 2026 through March 31, 2027.
- **Date Filter Rule**: **Always use half-open date filters** to guarantee full coverage of March 31 without timezone truncation:
  ```sql
  WHERE RegisteredDate >= '2026-04-01'
    AND RegisteredDate < '2027-04-01'
  ```
- **Strict Prohibition**: Never write `RegisteredDate <= '2027-03-31'` when the column contains a time component, as that excludes transactions occurring later on March 31st!

### Seasonal Year (SY)
- **Start Date**: October 1st of the starting year.
- **End Date**: September 30th of the following year.
- **Date Filter Rule**:
  ```sql
  WHERE DateOfPlantRatoon >= '2025-10-01'
    AND DateOfPlantRatoon < '2026-10-01'
  ```

---

## 4. Location Codes, Unit-Wise Filtering & Aggregation Rules
- Database Unit Codes:
  - `'SNR'` = Sakthinagar Branch (Unit 1)
  - `'SGA'` = Sivaganga Branch (Unit 2)
  - `'MOD'` = Modakurichi Branch (Unit 4)
- **Executive Display Rule**: In C-level reports and executive dashboards, display `'MOD'` as **Unit 4**. Never alter or replace the underlying database query filter `'MOD'`.

### 4.1 All-Units Scope Rule
When the user asks for data covering:
- "all units", "all factories", "overall", "across all units", "combined units", "company-wide", "total for the entire company", "unit-wise comparison across all units", "three units", "the three units"
The SQL query must include every applicable unit from the database: `'SNR'`, `'SGA'`, and `'MOD'`.
Never default to or silently filter to any single unit (e.g. `'SNR'`) when the user has requested all units.

### 4.2 SQL Filtering Rules
When scope is all units, apply the appropriate table-specific unit column filter:
`<unit_column> IN ('SNR', 'SGA', 'MOD')`
Always check the target table schema for the exact column name:
- `dbo.mis_cms_weighment` -> `Location_cd`
- `dbo.MIS_CMS_Registration` -> `location_cd`
- `dbo.MIS_Rainfall_data` -> `Location_cd`
- `dbo.MIS_CMS_Target_data` -> `Location_CD`

Do NOT use single-unit equality (`location_cd = 'SNR'`) when all units or overall is requested.

### 4.3 Aggregation Rules
Determine whether the user wants:
1. **Unit-wise breakdown**:
   - Query: "Show crushing for all units during 2025 season." / "Show all units' crushing for the 2025 season."
   - Rule: Include `Location_cd` in `SELECT` and `GROUP BY Location_cd` (or equivalent column). Return separate rows per unit (`SNR`, `SGA`, `MOD`).
2. **Combined total**:
   - Query: "What is the total crushing across all units during the 2025 season?" / "Show overall crushing for 2025 season" / "Give the total crushing across SNR, SGA, and MOD for the 2025 season."
   - Rule: Calculate aggregate `SUM(...)` across `SNR + SGA + MOD` WITHOUT `GROUP BY` unit column.
3. **Comparison**:
   - Query: "Compare all units during the 2025 season." / "Compare the three units' registration targets and achievements."
   - Rule: Return each unit separately in rows with relevant metrics for side-by-side comparison.

Never mix unit-wise breakdown and combined total in a way that causes confusion or double-counting.

### 4.4 Unit Scope Priority
1. **Explicitly specified unit**: Use only the requested unit (e.g. "Show SNR crushing" -> `Location_cd = 'SNR'`).
2. **Explicitly specified multiple units**: Use only specified units (e.g. "Show SNR and SGA crushing" -> `Location_cd IN ('SNR', 'SGA')`).
3. **Explicitly specified all units / company-wide / overall**: Include all three units (`Location_cd IN ('SNR', 'SGA', 'MOD')`).
4. **Unit not specified**: Follow enterprise default business rules; do not silently restrict to single unit when enterprise-wide metric is asked.

### 4.5 Prevention of Single-Unit Selection Errors
When the user requests all units, the AI must NOT:
- Select only the first unit returned from schema or knowledge base.
- Default to `'SNR'`, `'SGA'`, or `'MOD'` individually.
- Use a single-unit equality filter.
- Retrieve only one unit's records and present them as company-wide data.
- Infer the unit based on the first available record.
- If a unit is missing records for the requested season, do not silently omit it from unit-wise output; display the unit indicating no data where appropriate.

### 4.6 Season and Unit Scope Independence
Season filter and unit filter are independent conditions:
- The requested season determines the date range (e.g. `CrushDate >= '2025-10-01' AND CrushDate < '2026-10-01'`).
- The requested unit scope determines which units are included (`Location_cd IN ('SNR', 'SGA', 'MOD')`).
- Applying a season filter must **never** reduce the unit scope to a single unit. For all-unit seasonal queries, both conditions must be applied simultaneously.

---

## 5. Crop Cycle: Plant vs Ratoon
- In `dbo.MIS_CMS_Registration`:
  - **Plant Crop**: `PlantRatoon LIKE 'P%'` (or `'P'`). Represents freshly planted cane.
  - **Ratoon Crop**: `PlantRatoon LIKE 'R%'` (e.g. `'R-1'`, `'R-2'`, `'R-3'`). Represents regrowth from root stubble.
- **Plant crop extent**:
  ```sql
  ROUND(SUM(CASE WHEN PlantRatoon LIKE 'P%' THEN Extent ELSE 0 END), 2) AS Plant_Extent
  ```
- **Ratoon crop extent**:
  ```sql
  ROUND(SUM(CASE WHEN PlantRatoon LIKE 'R%' THEN Extent ELSE 0 END), 2) AS Ratoon_Extent
  ```
- **Plant crop farmer count**:
  ```sql
  COUNT(DISTINCT CASE WHEN PlantRatoon LIKE 'P%' THEN RyotM_UID END) AS Plant_Farmer_Count
  ```

---

## 6. Drip Irrigation Business Rules
- Micro-irrigation status is tracked via `Dripflag` in `dbo.MIS_CMS_Registration`.
- **Stored Values**: Stored as SQL Server `bit` (True / 1 = Drip installed, False / 0 = No drip).
- **Drip Farmer Count**: `COUNT(DISTINCT CASE WHEN Dripflag = 1 THEN RyotM_UID END)`.
- **Large Ryot Holding Classification**:
  - Ryots are classified by their total holding across all plots:
    - Large Ryots: `SUM(Extent) > 5.0 Acres`.
    - Medium Ryots: `SUM(Extent) BETWEEN 2.5 AND 5.0 Acres`.
    - Small Ryots: `SUM(Extent) < 2.5 Acres`.
  - Drip availability is evaluated after summing the farmer's extent: `MAX(CASE WHEN Dripflag = 1 THEN 1 ELSE 0 END) = 1`.

---

## 7. Harvesting Methodology & Spacing Rules
- In `dbo.MIS_CMS_Plotwise_Supply`:
  - `Harvester_flag = 'H'`: Mechanized Harvester.
  - `Harvester_flag = 'M'`: Manual harvesting.
- In `dbo.mis_cms_weighment`:
  - `har_size = 'Machine'`: Machine harvesting.
  - `har_size = 'Manual'`: Manual harvesting.
- **Plant Spacing**:
  - Agronomic rule: Suitable row planting spacing for mechanized harvesters is **4.5 feet or greater** (`4.5 FEET`, `5 FEET`, `5.5 FEET`). Narrow spacing (< 4.5 ft) restricts harvester accessibility.

---

## 8. Authoritative Sugar Industry Business Calculations

### A. Total Registered Area (Acres)
```sql
SELECT ROUND(SUM(Extent), 2) AS Total_Registered_Extent
FROM dbo.MIS_CMS_Registration;
```

### B. Plant Crop Extent (Acres)
```sql
SELECT ROUND(
    SUM(CASE
        WHEN PlantRatoon LIKE 'P%' THEN Extent
        ELSE 0
    END), 2
) AS Plant_Extent
FROM dbo.MIS_CMS_Registration;
```

### C. Ratoon Crop Extent (Acres)
```sql
SELECT ROUND(
    SUM(CASE
        WHEN PlantRatoon LIKE 'R%' THEN Extent
        ELSE 0
    END), 2
) AS Ratoon_Extent
FROM dbo.MIS_CMS_Registration;
```

### D. Plant Crop Farmer Count
```sql
SELECT COUNT(DISTINCT CASE WHEN PlantRatoon LIKE 'P%' THEN RyotM_UID END) AS Plant_Farmer_Count
FROM dbo.MIS_CMS_Registration;
```

### E. Total Crushed Quantity (Tonnes)
From Plotwise Supply:
```sql
SELECT ROUND(SUM(Crushed_Qty), 3) AS Total_Crushed_Qty
FROM dbo.MIS_CMS_Plotwise_Supply;
```
From Weighment:
```sql
SELECT ROUND(SUM(NetWeight), 3) AS Total_Crushed_NetWeight
FROM dbo.mis_cms_weighment;
```

### F. Weighted Average Sugarcane Yield (Tonnes / Acre)
```sql
SELECT
    ROUND(SUM(Crushed_Qty), 3) AS Total_Crushed_Qty,
    ROUND(SUM(Extent), 2) AS Total_Extent,
    ROUND(
        SUM(Crushed_Qty) / NULLIF(SUM(Extent), 0),
        2
    ) AS Average_Yield
FROM dbo.MIS_CMS_Plotwise_Supply;
```
*Rule: Average yield must ALWAYS be calculated as a weighted average (`Total Crushed Qty / Total Relevant Harvested Extent`), never as a simple arithmetic average of individual plot yields.*

### G. Monthly Registration for Financial Year
```sql
SELECT
    YEAR(RegisteredDate) AS Year,
    MONTH(RegisteredDate) AS Month,
    ROUND(SUM(Extent), 2) AS Total_Extent
FROM dbo.MIS_CMS_Registration
WHERE RegisteredDate >= '2026-04-01'
  AND RegisteredDate < '2027-04-01'
GROUP BY
    YEAR(RegisteredDate),
    MONTH(RegisteredDate)
ORDER BY
    Year,
    Month;
```

### H. Monthly Plant Crop Extent and Farmer Count
```sql
SELECT
    YEAR(RegisteredDate) AS Year,
    MONTH(RegisteredDate) AS Month,
    ROUND(SUM(
        CASE
            WHEN PlantRatoon LIKE 'P%' THEN Extent
            ELSE 0
        END
    ), 2) AS Plant_Extent,
    COUNT(
        CASE
            WHEN PlantRatoon LIKE 'P%' THEN 1
        END
    ) AS Plant_Count
FROM dbo.MIS_CMS_Registration
WHERE location_cd = 'SNR'
  AND RegisteredDate >= '2026-04-01'
  AND RegisteredDate < '2027-04-01'
  AND Season >= 2026
GROUP BY
    YEAR(RegisteredDate),
    MONTH(RegisteredDate)
ORDER BY
    Year,
    Month;
```

### I. Monthly Snapshot Balance Area Review
```sql
SELECT
    Location_cd,
    ROUND(SUM(Bal_extent), 2) AS Balance_Extent
FROM dbo.MIS_CMS_MD_Registration_Review
WHERE YEAR(Reg_Month) = 2025
  AND MONTH(Reg_Month) = 11
  AND Rep_date = (
      SELECT MAX(Rep_date)
      FROM dbo.MIS_CMS_MD_Registration_Review
      WHERE YEAR(Reg_Month) = 2025
        AND MONTH(Reg_Month) = 11
  )
GROUP BY Location_cd;
```

---

## 9. Critical Disambiguation & Anti-Double-Counting Rules
1. **Weighment vs Plotwise Supply**:
   - `dbo.mis_cms_weighment` measures **mill gate receipts** (each delivery scale ticket).
   - `dbo.MIS_CMS_Plotwise_Supply` measures **plot-level harvested volume and yield**.
   - Do NOT add or combine quantities across both tables; they represent different analytical viewpoints.
2. **Standing Balance Area vs Closing Area**:
   - **Balance Area**: Unharvested standing crop remaining in fields (`PlotOverDate = '1900-01-01'` in `dbo.MIS_CMS_Registration` or `Bal_extent` in `dbo.MIS_CMS_MD_Registration_Review`).
   - **Closing Area**: Net registered farmer acreage active at period close (`closing_extent` in `dbo.MIS_CMS_FARMER_COUNT_DATA1`).
3. **Cane Age vs Crop Type**:
   - `PlantRatoon` (`'P'`, `'R-1'`, `'R-2'`) is **Crop Cycle**, NOT Age!
   - Cane Age is measured in **Days**: `DATEDIFF(day, DateOfPlantRatoon, CAST(GETDATE() AS DATE))` (or `/ 30.0` for months). Never output PlantRatoon alone as Age.

---

## 10. Strict Read-Only Security Guardrails
1. Only `SELECT` and `WITH ... SELECT` queries are permitted.
2. The following statements are strictly prohibited and immediately blocked:
   `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `TRUNCATE`, `CREATE`, `EXEC`, `EXECUTE`, `MERGE`, `GRANT`, `REVOKE`.
3. Multiple statements separated by semicolons are strictly prohibited.
4. All table and column names must be validated against the live database schema.
5. If a user asks a query relying on non-existent columns, the AI must NOT invent columns; it must explicitly clarify that schema verification is required.
