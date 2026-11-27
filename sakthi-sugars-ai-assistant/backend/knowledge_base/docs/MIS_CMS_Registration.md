# Table Knowledge Base: dbo.MIS_CMS_Registration

## Table Name
`dbo.MIS_CMS_Registration`

## Business Purpose
Authoritative master agreement registry for sugarcane farmer registrations, committed acreage/extent, cane varieties, plant/ratoon stages, standing crop balance area, irrigation facilities, and agricultural loans across Sakthi Sugars factory units.

## Business Domain
Sugarcane Farmer & Plot Registration (`cane_registration`, `cane_balance_area`)

## Primary Key
`PlotM_UID` (Numeric Decimal Unique Plot Agreement ID)

## Foreign Keys
- `RyotM_UID` -> References unique master farmer/ryot entity.
- `UYM_UID` -> References Unit-Year-Month master.
- `DivisionM_UID` -> References Division master (`divcd`, `division`).
- `SectionM_UID` -> References Section master (`sectcd`, `section`).
- `VillageM_UID` -> References Village master (`vil_cd`, `village`).

## Important Columns

| Column Name | Data Type | Business Meaning | Possible Values | Calculation Rules |
| :--- | :--- | :--- | :--- | :--- |
| `PlotM_UID` | `decimal` | Unique plot agreement identifier | Unique integer-like decimal | Primary key for plot records |
| `RyotM_UID` | `decimal` | Unique farmer identifier | Master farmer ID | Unique farmer count: `COUNT(DISTINCT RyotM_UID)` |
| `COMPANY_CD` | `varchar(3)` | Corporate company code | `'SSL'` (Sakthi Sugars Limited) | Factory filter |
| `location_cd` | `varchar(3)` | Factory Unit operational branch code | `'SNR'`, `'SGA'`, `'MOD'` | `'SNR'` = Sakthinagar (Unit 1), `'SGA'` = Sivaganga (Unit 2), `'MOD'` = Modakurichi (Unit 4). Preserved as `'MOD'` in DB. |
| `season` | `decimal` | Registration planting season year | `2017`, `2022`, `2023`, `2024`, `2025`, `2026` | Current active registration season is `2026` |
| `DocumentNo` | `varchar(20)` | Official registration agreement number | Text code | Agreement reference |
| `PlotNo` | `bigint` | Farmer field plot number | Integer | Plot agreement numbering |
| `PlotType` | `varchar(50)` | Plot category type | `'REGISTERED'`, etc. | Agreement classification |
| `RegisteredDate` | `datetime` | Date the agreement was formally registered | Date & time | Half-open financial year filter: `>= '2026-04-01' AND < '2027-04-01'` |
| `DateOfPlantRatoon` | `smalldatetime` | Planting date or ratoon initiation date | Date & time | Cane age calculation: `DATEDIFF(day, DateOfPlantRatoon, CAST(GETDATE() AS DATE))` |
| `PlotOverDate` | `datetime` | Harvest completion date | Date & time | Standing crop filter: `PlotOverDate = '1900-01-01' OR PlotOverDate IS NULL OR PlotOverDate > CAST(GETDATE() AS DATE)` |
| `Extent` | `decimal` | Registered sugarcane land extent in **Acres** | Decimal numeric | Total registered area: `ROUND(SUM(Extent), 2)` |
| `PlantRatoon` | `varchar(50)` | Crop cycle classification | `'P'` (Plant Crop), `'R-1'`, `'R-2'`, `'R-3'`, etc. (Ratoon stages) | Plant Crop: `PlantRatoon LIKE 'P%'`; Ratoon Crop: `PlantRatoon LIKE 'R%'` |
| `varietycode` | `varchar(10)` | Botanical sugarcane variety code | Text code | Variety filtering |
| `varietyname` | `varchar(50)` | Botanical sugarcane variety name | `'CO 86032'`, `'COC 13339'`, etc. | Variety grouping & breakdown |
| `PlantSpacing` | `varchar(50)` | Row planting spacing in feet | `'4 FEET'`, `'4.5 FEET'`, `'5 FEET'`, etc. | Suitable mechanized spacing: 4.5 feet or greater (`4.5 FEET`, `5 FEET`) |
| `Dripflag` | `bit` | Micro-irrigation drip status flag | `1` (True / Drip installed), `0` (False / No drip) | Drip farmer count: `COUNT(DISTINCT CASE WHEN Dripflag = 1 THEN RyotM_UID END)` |
| `division` | `varchar(50)` | Geographic agricultural command division | `'BHAVANI'`, `'ANTHIYUR'`, `'MILL SITE'`, etc. | Command division grouping |
| `section` | `varchar(50)` | Agricultural field section | Field section names | Section-level reporting |
| `village` | `varchar(50)` | Revenue village location | Village names | Village-level analysis |
| `SpecialType` | `varchar(50)` | Harvest operation type | `'Mechanical-Harvest'`, `'Manual-Harvest'` | Special harvesting classification |

## Date Columns
- `RegisteredDate`: Date agreement was registered with factory. Used for registration timelines and Financial Year analysis.
- `DateOfPlantRatoon`: Date cane was planted or ratoon sprouted. Used for crop life-cycle and cane age in days.
- `PlotOverDate`: Date harvest was finished. Value `'1900-01-01'` or future date indicates unharvested standing crop balance area.

## Location Columns
- `location_cd`: Factory branch code:
  - `'SNR'` = Unit 1 (Sakthinagar, Erode)
  - `'SGA'` = Unit 2 (Sivaganga, Sivaganga)
  - `'MOD'` = Unit 4 (Modakurichi, Erode) — Displayed as **Unit 4** in C-level reporting.
- `divcd` / `division`: Agricultural farming division.
- `sectcd` / `section`: Field section.
- `vil_cd` / `village`: Revenue village.

## Relationships
- Direct join with `dbo.mis_cms_weighment` via `PlotM_UID`:
  ```sql
  FROM dbo.MIS_CMS_Registration AS R
  JOIN dbo.mis_cms_weighment AS W ON R.PlotM_UID = W.PlotM_UID
  ```
- Direct join with `dbo.MIS_CMS_Plotwise_Supply` via `PlotM_UID`:
  ```sql
  FROM dbo.MIS_CMS_Registration AS R
  JOIN dbo.MIS_CMS_Plotwise_Supply AS P ON R.PlotM_UID = P.PlotM_uid
  ```

## Common Questions
1. What is the total registered area / extent?
2. How much Plant crop area was registered in SNR during FY 2026–27?
3. How many registered farmers have drip irrigation?
4. What is the monthly registration trend for FY 2026–27?
5. What is the standing balance area in each factory unit?

## Verified SQL Examples

### 1. Total Registered Extent
```sql
SELECT ROUND(SUM(Extent), 2) AS Total_Registered_Extent
FROM dbo.MIS_CMS_Registration;
```

### 2. Plant Crop Extent & Farmer Count in SNR
```sql
SELECT
    ROUND(SUM(CASE WHEN PlantRatoon LIKE 'P%' THEN Extent ELSE 0 END), 2) AS Plant_Extent,
    COUNT(DISTINCT CASE WHEN PlantRatoon LIKE 'P%' THEN RyotM_UID END) AS Plant_Farmer_Count
FROM dbo.MIS_CMS_Registration
WHERE location_cd = 'SNR';
```

### 3. Monthly Registration for Financial Year 2026–27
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

### 4. Standing Crop Balance Area
```sql
SELECT
    location_cd,
    ROUND(SUM(Extent), 2) AS Balance_Area_Acres
FROM dbo.MIS_CMS_Registration
WHERE (PlotOverDate = '1900-01-01' OR PlotOverDate IS NULL OR PlotOverDate > CAST(GETDATE() AS DATE))
GROUP BY location_cd;
```

## Known Limitations
- Does not record cane mill weighbridge weighment quantities (that is in `dbo.mis_cms_weighment`).
- Extent is in **Acres**, while crushing quantities are in **Tonnes**. Never add or compare them directly without division.
- One farmer (`RyotM_UID`) can register multiple plots (`PlotM_UID`). Always use `COUNT(DISTINCT RyotM_UID)` when counting unique farmers.
