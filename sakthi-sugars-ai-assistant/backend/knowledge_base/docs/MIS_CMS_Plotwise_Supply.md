# Table Knowledge Base: dbo.MIS_CMS_Plotwise_Supply

## Table Name
`dbo.MIS_CMS_Plotwise_Supply`

## Business Purpose
Plot-wise sugarcane supply, harvested area, crushed volume, seed setts distribution, cane diversion, harvesting method (mechanized vs manual), and agricultural yield calculation per plot.

## Business Domain
Sugarcane Harvest & Plot Yield Analysis (`plotwise_supply`, `mechanized_harvesting`)

## Primary Key
`PlotM_uid` (Numeric Decimal Unique Plot Agreement ID)

## Foreign Keys
- `PlotM_uid` -> References `dbo.MIS_CMS_Registration.PlotM_UID`.
- `FarmerNo` -> References Farmer code (`Farmer_name`).

## Important Columns

| Column Name | Data Type | Business Meaning | Possible Values | Calculation Rules |
| :--- | :--- | :--- | :--- | :--- |
| `PlotM_uid` | `decimal` | Unique plot agreement identifier | Decimal numeric | Primary key for plot supply record |
| `FarmerNo` | `varchar(12)` | Farmer unique membership number | Text code | Unique farmer identification |
| `Farmer_name` | `varchar(50)` | Farmer registered full name | Grower name | Supplier display |
| `Company_cd` | `varchar(3)` | Corporate company identifier | `'SSL'` | Company filter |
| `Location_cd` | `varchar(3)` | Operational factory unit branch code | `'SNR'`, `'SGA'`, `'MOD'` | `'SNR'` = Unit 1, `'SGA'` = Unit 2, `'MOD'` = Unit 4 |
| `season` | `varchar(4)` | Sugarcane harvesting crushing season | `'2023'`, `'2024'`, `'2025'`, `'2026'` | Crushing season year |
| `Division_Name` | `varchar(50)` | Agricultural command division name | Division names | Geographic division grouping |
| `Section_Name` | `varchar(50)` | Agricultural section name | Section names | Section-level reporting |
| `DateOfPlantRatoon`| `smalldatetime`| Crop planting or ratoon initiation date | Date & time | Cane age at harvest: `DATEDIFF(day, DateOfPlantRatoon, PlotOverDate)` |
| `PlotOverDate` | `datetime` | Harvest completion / plot-over date | Date & time | Harvested period filter: `>= '2026-04-01' AND < '2027-04-01'` |
| `Extent` | `decimal` | Harvested plot land area in **Acres** | Decimal numeric | Harvested acreage: `SUM(Extent)` |
| `PlantRatoon` | `varchar(50)` | Crop cycle classification | `'P'` (Plant), `'R-1'`, `'R-2'` | Plant Crop: `LIKE 'P%'`; Ratoon Crop: `LIKE 'R%'` |
| `VarietyName` | `varchar(50)` | Sugarcane botanical variety name | Variety names | Variety-wise yield analysis |
| `Crushed_Qty` | `decimal` | Sugarcane quantity supplied to mill for crushing (**Tonnes**) | Numeric volume | Total crushed: `SUM(Crushed_Qty)` |
| `Setts_Qty` | `decimal` | Sugarcane quantity distributed as seed setts (**Tonnes**) | Numeric volume | Total seed setts: `SUM(Setts_Qty)` |
| `Diverted_Qty` | `decimal` | Sugarcane quantity diverted to jaggery / other mills (**Tonnes**) | Numeric volume | Total diverted: `SUM(Diverted_Qty)` |
| `Total_Qty` | `decimal` | Total harvested cane volume (**Tonnes**) | Numeric volume | `Crushed_Qty + Setts_Qty + Diverted_Qty` |
| `Harvester_flag` | `varchar(1)` | Sugarcane harvesting methodology flag | `'H'` (Mechanized Harvester), `'M'` (Manual Harvesting) | Mechanized harvesting filter: `Harvester_flag = 'H'` |
| `PlantSpacing` | `varchar(50)` | Row planting spacing in feet | `'4 FEET'`, `'4.5 FEET'`, `'5 FEET'`, `'PIT'`, etc. | Suitable mechanized spacing: 4.5 feet or greater (`PlantSpacing LIKE '4.5%' OR PlantSpacing LIKE '5%'`) |
| `NoDays` | `int` | Elapsed crop duration days from planting to harvest | Integer | Crop maturity days |

## Date Columns
- `DateOfPlantRatoon`: Planting or ratoon start date.
- `PlotOverDate`: Date harvest was finished. Used to establish the financial year and reporting month in which harvest occurred.

## Location Columns
- `Location_cd`: Factory branch: `'SNR'` (Unit 1), `'SGA'` (Unit 2), `'MOD'` (Unit 4 / Modakurichi).
- `DivCode` / `Division_Name`: Farming command division.
- `SecCode` / `Section_Name`: Farming section.

## Relationships
- Joins with `dbo.MIS_CMS_Registration` on `PlotM_uid = PlotM_UID`.
- Weighment comparison: Weighment data (`dbo.mis_cms_weighment`) represents mill gate receipts, while `dbo.MIS_CMS_Plotwise_Supply` represents plot-level harvesting aggregations. Do NOT sum quantities across both tables simultaneously to avoid double-counting.

## Common Questions
1. What is the total crushed quantity in Season 2025 / 2026?
2. What is the average sugarcane yield per acre?
3. What is the mechanised harvesting extent and crushed quantity (`Harvester_flag = 'H'`)?
4. What is the average yield by variety for FY 2026–27?
5. How much cane was supplied for seed setts (`Setts_Qty`)?

## Verified SQL Examples

### 1. Total Crushed Quantity
```sql
SELECT ROUND(SUM(Crushed_Qty), 3) AS Total_Crushed_Qty
FROM dbo.MIS_CMS_Plotwise_Supply;
```

### 2. Weighted Average Sugarcane Yield
```sql
SELECT
    ROUND(SUM(Crushed_Qty), 3) AS Total_Crushed_Qty,
    ROUND(SUM(Extent), 2) AS Total_Extent,
    ROUND(
        SUM(Crushed_Qty) / NULLIF(SUM(Extent), 0),
        2
    ) AS Average_Yield_Tonnes_Per_Acre
FROM dbo.MIS_CMS_Plotwise_Supply;
```
*Note: Always calculate yield as a weighted average (`SUM(Crushed_Qty) / SUM(Extent)`), never as a simple average of plot yields (`AVG(yield)`).*

### 3. Average Yield by Factory Unit
```sql
SELECT
    Location_cd,
    ROUND(SUM(Crushed_Qty), 3) AS Total_Crushed_Qty,
    ROUND(SUM(Extent), 2) AS Harvested_Extent,
    ROUND(SUM(Crushed_Qty) / NULLIF(SUM(Extent), 0), 2) AS Average_Yield
FROM dbo.MIS_CMS_Plotwise_Supply
GROUP BY Location_cd;
```

### 4. Mechanized vs Manual Harvesting Comparison
```sql
SELECT
    CASE
        WHEN Harvester_flag = 'H' THEN 'Mechanized Harvesting'
        WHEN Harvester_flag = 'M' THEN 'Manual Harvesting'
        ELSE 'Other / Unspecified'
    END AS Harvesting_Method,
    COUNT(DISTINCT PlotM_uid) AS Total_Plots,
    ROUND(SUM(Extent), 2) AS Total_Extent,
    ROUND(SUM(Crushed_Qty), 3) AS Total_Crushed_Qty,
    ROUND(SUM(Crushed_Qty) / NULLIF(SUM(Extent), 0), 2) AS Average_Yield
FROM dbo.MIS_CMS_Plotwise_Supply
GROUP BY Harvester_flag;
```

## Known Limitations
- Records in this table represent plots that have been supplied or harvested. Unharvested plots do not appear here (they reside in `dbo.MIS_CMS_Registration`).
- Always check that `Extent > 0` and use `NULLIF(SUM(Extent), 0)` to prevent division-by-zero errors.
