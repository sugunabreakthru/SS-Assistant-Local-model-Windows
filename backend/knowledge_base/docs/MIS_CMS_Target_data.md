# Table Knowledge Base: dbo.MIS_CMS_Target_data

## Table Name
`dbo.MIS_CMS_Target_data`

## Business Purpose
Captures agricultural targets set by Sakthi Sugars management for sugarcane acreage registration (Plant crop and Ratoon crop targets) broken down by factory unit, division, section, week, and season.

## Business Domain
Agricultural Targets & Registration Goals (`target_vs_achievement`, `cane_registration`)

## Primary Key
`uid` (Numeric Decimal Unique Target Record ID)

## Foreign Keys
- `Location_CD` -> Factory Unit branch.
- `divisionm_uid` -> Farming division master (`division_name`).
- `sectionm_uid` -> Farming section master (`section_name`).

## Important Columns

| Column Name | Data Type | Business Meaning | Possible Values | Calculation Rules |
| :--- | :--- | :--- | :--- | :--- |
| `uid` | `decimal` | Unique target entry identifier | Numeric decimal | Primary key |
| `Company_cd` | `varchar(3)` | Corporate company code | `'SSL'` | Company filter |
| `Location_CD` | `varchar(3)` | Operational factory unit branch code | `'SNR'`, `'SGA'`, `'MOD'` | `'SNR'` = Unit 1, `'SGA'` = Unit 2, `'MOD'` = Unit 4 |
| `season` | `int` | Agricultural target season year | `2024`, `2025`, `2026`, `2027` | Target season filter |
| `Target_Date` | `smalldatetime`| Target start period date | Date & time | Target schedule date |
| `Target_To_date` | `smalldatetime`| Target deadline / end period date | Date & time | Target milestone date |
| `Weekno` | `varchar(2)` | Target schedule week number | `'W1'`, `'W2'`, `'W3'`, `'W4'` | Weekly target tracking |
| `division_name` | `varchar(50)` | Agricultural command division name | Division names | Division-level target analysis |
| `section_name` | `varchar(50)` | Agricultural section name | Section names | Section-level target analysis |
| `Plant_extent` | `decimal` | Target Plant crop registration area in **Acres** | Decimal numeric | Total plant target: `SUM(Plant_extent)` |
| `Ratoon_extent` | `decimal` | Target Ratoon crop registration area in **Acres**| Decimal numeric | Total ratoon target: `SUM(Ratoon_extent)` |

## Calculation Rules & Business Metrics
- **Total Target Extent**:
  ```sql
  ROUND(SUM(Plant_extent + Ratoon_extent), 2) AS Total_Target_Extent
  ```
- **Target vs Achievement Analysis**:
  Combine target from `dbo.MIS_CMS_Target_data` with actual registered extent from `dbo.MIS_CMS_Registration`:
  ```sql
  Achievement_Pct = ROUND((Actual_Extent / NULLIF(Target_Extent, 0)) * 100.0, 2)
  ```

## Date Columns
- `Target_Date`: Start date of the target period.
- `Target_To_date`: Target end date.
- `CreatedDate`: Date target was entered in system.

## Location Columns
- `Location_CD`: Factory unit code (`'SNR'`, `'SGA'`, `'MOD'`).
- `division_name`: Agricultural farming division.
- `section_name`: Field section.

## Common Questions
1. What is the total planting target for Season 2026?
2. What are the division-wise Plant and Ratoon registration targets?
3. How does the target compare to actual registered area?

## Verified SQL Examples

### 1. Total Planting and Ratoon Targets by Unit
```sql
SELECT
    Location_CD AS Unit_Code,
    ROUND(SUM(Plant_extent), 2) AS Target_Plant_Extent,
    ROUND(SUM(Ratoon_extent), 2) AS Target_Ratoon_Extent,
    ROUND(SUM(Plant_extent + Ratoon_extent), 2) AS Total_Target_Extent
FROM dbo.MIS_CMS_Target_data
WHERE season = 2026
GROUP BY Location_CD;
```

### 2. Division-Wise Target Breakdown
```sql
SELECT
    division_name,
    ROUND(SUM(Plant_extent), 2) AS Plant_Target,
    ROUND(SUM(Ratoon_extent), 2) AS Ratoon_Target,
    ROUND(SUM(Plant_extent + Ratoon_extent), 2) AS Total_Target
FROM dbo.MIS_CMS_Target_data
WHERE season = 2026
GROUP BY division_name
ORDER BY Total_Target DESC;
```

## Known Limitations
- Stores planned target goals; actual field achievements are recorded in `dbo.MIS_CMS_Registration`.
