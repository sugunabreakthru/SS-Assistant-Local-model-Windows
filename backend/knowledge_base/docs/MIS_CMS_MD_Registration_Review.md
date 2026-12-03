# Table Knowledge Base: dbo.MIS_CMS_MD_Registration_Review

## Table Name
`dbo.MIS_CMS_MD_Registration_Review`

## Business Purpose
Official executive snapshot registry for monthly registration reviews, historical balance extent tracking, and Managing Director (MD) periodic review reporting across factory locations.

## Business Domain
Monthly Registration Review & Snapshot Balance Extent (`cane_balance_area`, `registration_review`)

## Primary Key
Composite key on `(Location_cd, Reg_Month, Rep_date)`

## Foreign Keys
- `Location_cd` -> References Factory Unit location.

## Important Columns

| Column Name | Data Type | Business Meaning | Possible Values | Calculation Rules |
| :--- | :--- | :--- | :--- | :--- |
| `Company_cd` | `varchar(3)` | Corporate company identifier | `'SSL'` | Company filter |
| `Location_cd` | `varchar(3)` | Factory unit operational code | `'SNR'`, `'SGA'`, `'MOD'` | `'SNR'` = Unit 1, `'SGA'` = Unit 2, `'MOD'` = Unit 4 |
| `Reg_Month` | `date` | Reporting calendar month reference date | Dates (e.g. `2025-11-30`) | Month condition filter: `YEAR(Reg_Month) = 2025 AND MONTH(Reg_Month) = 11` |
| `Monname` | `varchar(3)` | Three-letter month abbreviation | `'Jan'`, `'Feb'`, `'Sep'`, `'Oct'`, `'Nov'`, `'Dec'`, etc. | Month label |
| `FY_Code` | `int` | Financial year code identifier | e.g. `2025` | Financial year grouping |
| `Bal_extent` | `decimal` | Balance unharvested standing extent (**Acres**) recorded in review | Decimal numeric | Total balance extent: `SUM(Bal_extent)` |
| `Rep_date` | `datetime` | Report snapshot timestamp when review was generated | Datetime | Snapshot selection: `Rep_date = (SELECT MAX(Rep_date) FROM ...)` |

## Date Columns
- `Reg_Month`: The official reporting month (usually end of month date like `2025-11-30`).
- `Rep_date`: The snapshot publication date. Different review snapshots can exist for the same month as data updates.

## Location Columns
- `Location_cd`: Factory branch:
  - `'SNR'` = Sakthinagar (Unit 1)
  - `'SGA'` = Sivaganga (Unit 2)
  - `'MOD'` = Modakurichi (Unit 4) — C-level display name: **Unit 4**

## Calculation Rules & Business Guidelines
1. **Latest Snapshot Enforcement**:
   Multiple review records may exist for a reporting month. When retrieving the balance extent for a specific month, ALWAYS filter to the latest snapshot date (`MAX(Rep_date)`) for that month:
   ```sql
   WHERE YEAR(Reg_Month) = @TargetYear
     AND MONTH(Reg_Month) = @TargetMonth
     AND Rep_date = (
         SELECT MAX(Rep_date)
         FROM dbo.MIS_CMS_MD_Registration_Review
         WHERE YEAR(Reg_Month) = @TargetYear
           AND MONTH(Reg_Month) = @TargetMonth
     )
   ```
2. **Never assume the overall latest `Rep_date` applies to historical months**:
   When querying a historical month (e.g. November 2025), apply the month condition inside the subquery to find the maximum snapshot date applicable to that specific month.

## Relationships
- Self-contained executive snapshot table. Does not require joins for standard balance extent reporting.

## Common Questions
1. What was the November 2025 balance area across all factory units?
2. Show the month-wise balance extent trend for FY 2025–26.
3. Compare the latest balance area between Unit 1 (SNR) and Unit 4 (MOD).

## Verified SQL Examples

### 1. November 2025 Balance Area by Factory Unit
```sql
SELECT
    Location_cd,
    CASE
        WHEN Location_cd = 'SNR' THEN 'Sakthinagar (Unit 1)'
        WHEN Location_cd = 'SGA' THEN 'Sivaganga (Unit 2)'
        WHEN Location_cd = 'MOD' THEN 'Modakurichi (Unit 4)'
        ELSE Location_cd
    END AS Unit_Name,
    ROUND(SUM(Bal_extent), 2) AS Balance_Extent_Acres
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

### 2. Month-Wise Balance Area Trend
```sql
SELECT
    Reg_Month,
    Monname,
    ROUND(SUM(Bal_extent), 2) AS Total_Balance_Extent
FROM dbo.MIS_CMS_MD_Registration_Review
WHERE Rep_date = (
    SELECT MAX(Rep_date)
    FROM dbo.MIS_CMS_MD_Registration_Review
)
GROUP BY Reg_Month, Monname
ORDER BY Reg_Month;
```

## Known Limitations
- Contains aggregated snapshot review figures; does not contain individual farmer or plot details (those reside in `dbo.MIS_CMS_Registration`).
