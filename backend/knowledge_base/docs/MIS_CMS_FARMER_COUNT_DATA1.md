# Table Knowledge Base: dbo.MIS_CMS_FARMER_COUNT_DATA1

## Table Name
`dbo.MIS_CMS_FARMER_COUNT_DATA1`

## Business Purpose
Captures movement in the registered sugarcane farmer base: opening counts, new farmer enrollments, renewal plant/ratoon acreage, plot-over completions, discontinued farmer dropouts, and closing net active farmer counts and extent.

## Business Domain
Farmer Base Movements & Net Active Farmer Reporting (`closing_area_and_farmer_stats`, `farmer_enrollment`)

## Primary Key
Composite key on `(location_cd, rep_date, divcode, seccode, Group_cd)`

## Foreign Keys
- `location_cd` -> Factory Unit branch.
- `divcode` -> Division master (`divname`).
- `seccode` -> Section master (`secname`).

## Important Columns

| Column Name | Data Type | Business Meaning | Possible Values | Calculation Rules |
| :--- | :--- | :--- | :--- | :--- |
| `company_cd` | `varchar(3)` | Corporate company code | `'SSL'` | Company filter |
| `location_cd` | `varchar(3)` | Factory unit branch operational code | `'SNR'`, `'SGA'`, `'MOD'` | `'SNR'` = Unit 1, `'SGA'` = Unit 2, `'MOD'` = Unit 4 |
| `rep_date` | `datetime` | Snapshot reporting date of the farmer count run | Date & time | Filter latest snapshot: `rep_date = (SELECT MAX(rep_date) FROM dbo.MIS_CMS_FARMER_COUNT_DATA1)` |
| `Group_cd` | `varchar(1)` | Farmer categorization group code | `'A'`, `'B'`, `'C'`, etc. | Farmer group filter |
| `divcode` | `varchar(15)` | Agricultural division code | Code string | Division grouping |
| `divname` | `varchar(50)` | Agricultural division name | Division names | Division-level reporting |
| `seccode` | `varchar(15)` | Agricultural section code | Code string | Section grouping |
| `secname` | `varchar(50)` | Agricultural section name | Section names | Section reporting |
| `empname` | `varchar(70)` | Cane field officer in charge | Officer name | Field officer attribution |
| `Opening_nos` | `decimal` | Farmer count at period start | Count | Opening farmer base |
| `Opening_extent` | `decimal` | Acreage at period start (**Acres**) | Acres | Opening acreage |
| `new_farmer_nos` | `decimal` | Number of newly enrolled farmers | Count | Total new farmers: `SUM(new_farmer_nos)` |
| `new_farmer_extent`| `decimal` | Acreage committed by newly enrolled farmers (**Acres**) | Acres | Total new farmer extent: `SUM(new_farmer_extent)` |
| `renewal_plant_nos`| `decimal` | Farmers renewing Plant crop acreage | Count | Renewal plant count |
| `renewal_plant_extent`| `decimal`| Acreage renewed for Plant crop (**Acres**) | Acres | Renewal plant area |
| `renewal_ratoon_nos`| `decimal`| Farmers renewing Ratoon crop acreage | Count | Renewal ratoon count |
| `renewal_ratoon_extent`| `decimal`| Acreage renewed for Ratoon crop (**Acres**)| Acres | Renewal ratoon area |
| `plotover_nos` | `decimal` | Farmers whose plots completed harvest | Count | Harvest completed farmers |
| `plotover_extent`| `decimal` | Acreage completed harvest (**Acres**) | Acres | Harvested area |
| `discontined_nos`| `decimal` | Farmers who dropped out or discontinued cane farming | Count | Dropout farmer count |
| `discontined_extent`| `decimal`| Acreage discontinued (**Acres**) | Acres | Dropout acreage |
| `closing_nos` | `decimal` | Net active farmers remaining at snapshot close | Count | Net active farmers: `ROUND(SUM(closing_nos), 0)` |
| `closing_extent` | `decimal` | Net active sugarcane acreage at snapshot close (**Acres**) | Acres | Closing area: `ROUND(SUM(closing_extent), 2)` |

## Calculation Rules & Business Guidelines
1. **Net Active Farmers (Closing Nos)**:
   ```sql
   SELECT ROUND(SUM(closing_nos), 0) AS Active_Farmers_Count
   FROM dbo.MIS_CMS_FARMER_COUNT_DATA1
   WHERE rep_date = (SELECT MAX(rep_date) FROM dbo.MIS_CMS_FARMER_COUNT_DATA1);
   ```
   *NEVER use `Total_Farmers` or `Active_Farmers` columns (which do not exist in the live database schema).*
2. **New Farmer Acquisition**:
   ```sql
   SELECT
       ROUND(SUM(new_farmer_nos), 0) AS New_Farmers_Count,
       ROUND(SUM(new_farmer_extent), 2) AS New_Farmer_Extent_Acres
   FROM dbo.MIS_CMS_FARMER_COUNT_DATA1
   WHERE rep_date = (SELECT MAX(rep_date) FROM dbo.MIS_CMS_FARMER_COUNT_DATA1);
   ```
3. **Closing Extent vs Balance Extent Distinction**:
   - `closing_extent` is the **Net Active Farmer Base Acreage** at report closing.
   - It is NOT unharvested standing crop balance area (standing balance area is derived from `PlotOverDate` in `dbo.MIS_CMS_Registration` or `dbo.MIS_CMS_MD_Registration_Review`).

## Date Columns
- `rep_date`: Snapshot date when the periodic farmer count reconciliation was calculated.

## Location Columns
- `location_cd`: Factory unit code: `'SNR'` (Unit 1), `'SGA'` (Unit 2), `'MOD'` (Unit 4 / Modakurichi).
- `divname`: Agricultural command division.
- `secname`: Field section.

## Common Questions
1. How many new farmers were registered, and what is their total extent?
2. What is the current closing active farmer count?
3. How many farmers discontinued in each division?

## Verified SQL Examples

### 1. New Farmer Enrollment and Extent
```sql
SELECT
    location_cd AS Unit_Code,
    ROUND(SUM(new_farmer_nos), 0) AS New_Farmers_Count,
    ROUND(SUM(new_farmer_extent), 2) AS New_Farmer_Extent_Acres
FROM dbo.MIS_CMS_FARMER_COUNT_DATA1
WHERE rep_date = (SELECT MAX(rep_date) FROM dbo.MIS_CMS_FARMER_COUNT_DATA1)
GROUP BY location_cd;
```

### 2. Net Active Farmer Base by Factory Unit
```sql
SELECT
    location_cd AS Unit_Code,
    CASE
        WHEN location_cd = 'SNR' THEN 'Sakthinagar (Unit 1)'
        WHEN location_cd = 'SGA' THEN 'Sivaganga (Unit 2)'
        WHEN location_cd = 'MOD' THEN 'Modakurichi (Unit 4)'
        ELSE location_cd
    END AS Unit_Name,
    ROUND(SUM(closing_nos), 0) AS Active_Farmers_Count,
    ROUND(SUM(closing_extent), 2) AS Active_Closing_Extent_Acres
FROM dbo.MIS_CMS_FARMER_COUNT_DATA1
WHERE rep_date = (SELECT MAX(rep_date) FROM dbo.MIS_CMS_FARMER_COUNT_DATA1)
GROUP BY location_cd;
```

## Known Limitations
- Farmer numbers and extents are stored as periodic reconciliation snapshots; always filter by `rep_date` to prevent summing multiple historical snapshots.
