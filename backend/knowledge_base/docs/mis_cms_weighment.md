# Table Knowledge Base: dbo.mis_cms_weighment

## Table Name
`dbo.mis_cms_weighment`

## Business Purpose
Authoritative weighbridge transaction log for factory cane receipts, gross/tare/net weight measurements, supply channels, supplier/ryot deliveries, vehicle logistics, cutting and transport charges.

## Business Domain
Cane Weighment, Factory Deliveries & Cane Crushing (`cane_crushing`, `cane_supply`, `transport_logistics`)

## Primary Key
`weighment_uid` (Numeric Decimal Unique Weighment Slip ID)

## Foreign Keys
- `PlotM_UID` -> References `dbo.MIS_CMS_Registration.PlotM_UID`.
- `ryotno` -> Ryot identifier.

## Important Columns

| Column Name | Data Type | Business Meaning | Possible Values | Calculation Rules |
| :--- | :--- | :--- | :--- | :--- |
| `weighment_uid` | `decimal` | Unique weighbridge transaction slip number | Unique decimal | Primary key for weighment slips |
| `Company_cd` | `varchar(3)` | Corporate company code | `'SSL'` | Company filter |
| `Location_cd` | `varchar(3)` | Operational factory unit branch code | `'SNR'`, `'SGA'`, `'MOD'` | `'SNR'` = Unit 1 (Sakthinagar), `'SGA'` = Unit 2 (Sivaganga), `'MOD'` = Unit 4 (Modakurichi) |
| `wgt_season` | `decimal` | Weighment crushing season year | `2023`, `2024`, `2025`, `2026` | Authoritative crushing season identifier |
| `WeighmentDate` | `datetime` | Date and time when sugarcane was weighed | Date & time | Crushing date timeline filter |
| `NetWeight` | `decimal` | Net sugarcane weight delivered to mill (**Tonnes**) | Decimal numeric | Total cane crushed: `ROUND(SUM(NetWeight), 3)` |
| `GrossWeight` | `decimal` | Gross vehicle weight at entry | Tonnes | Incoming scale reading |
| `TareWeight` | `decimal` | Empty vehicle weight at exit | Tonnes | Outgoing scale reading |
| `BinderWeight` | `decimal` | Weight deduction for rope/binding materials | Tonnes | Deducted weight |
| `Foreignwgtded` | `decimal` | Deduction for foreign matter / trash | Tonnes | Trash deduction |
| `ryotno` | `varchar(12)` | Farmer / supplier code | Numeric string | Unique supplier identifier |
| `ryotname` | `varchar(50)` | Farmer / supplier name | Text name | Supplier display |
| `plottype` | `varchar(50)` | Sugarcane procurement supply channel | `'REGISTERED'`, `'UnRegistered'`, `'Broker'`, `'Oth.Mill'` | Supply channel filter: Registered vs Broker vs Other Mill |
| `division` | `varchar(50)` | Agricultural command division | Division names, or `'UR - DIVISION'` | Geographic division grouping |
| `section` | `varchar(50)` | Agricultural section | Section names | Section-level reporting |
| `village` | `varchar(50)` | Revenue village | Village names | Village reporting |
| `variety` | `varchar(10)` | Botanical sugarcane variety code | Variety codes | Variety breakdown |
| `PlantRatoon` | `varchar(50)` | Crop cycle classification | `'P'` (Plant), `'R-1'`, `'R-2'`, etc. | Plant Crop vs Ratoon Crop |
| `har_size` | `varchar(7)` | Harvesting method at weighbridge | `'Machine'`, `'Manual'` | Machine vs Manual delivery analysis |
| `vehtype` | `varchar(50)` | Transport vehicle category | `'TRACTOR'`, `'LORRY'`, `'TYRE CART'` | Transport logistics breakdown |
| `CuttingRate` | `decimal` | Harvesting cutting rate per tonne | Monetary rate | Harvesting cost calculation |

## Date Columns
- `WeighmentDate`: Transaction date at weighbridge. Used for daily, monthly, and seasonal crushing reports.
- `podate`: Plot-over date recorded upon harvest completion.
- `pr_date`: Planting / ratoon date associated with the plot.

## Location Columns
- `Location_cd`: Factory branch: `'SNR'` (Unit 1), `'SGA'` (Unit 2), `'MOD'` (Unit 4 / Modakurichi).
- `division`: Command division (e.g., `'BHAVANI'`, `'ANTHIYUR'`, `'SAKTHINAGAR'`). Note that `'UR - DIVISION'` represents unregistered broker supply yards.
- `section`: Field section.
- `village`: Revenue village.

## Relationships
- Joins with `dbo.MIS_CMS_Registration` on `PlotM_UID = PlotM_UID` to inspect planting date or drip status.
- **Critical Relationship Distinction**:
  - `dbo.mis_cms_weighment` measures **mill gate receipts** (each load weighed).
  - `dbo.MIS_CMS_Plotwise_Supply` measures **plot-level harvested volume**.
  - **Never add or join-sum NetWeight from weighment with Crushed_Qty from Plotwise_Supply** to prevent double-counting!

## Common Questions
1. What is the total cane crushed in Season 2025 / 2026?
2. How much sugarcane was received from unregistered / broker supply (`plottype = 'Broker'`)?
3. What is the division-wise crushing quantity for Unit 1 (`SNR`)?
4. What is the average cane crushing per day during peak season?
5. How much cane was harvested mechanically (`har_size = 'Machine'`)?

## Verified SQL Examples

### 1. Total Cane Crushed by Season
```sql
SELECT
    wgt_season AS Crushing_Season,
    ROUND(SUM(NetWeight), 3) AS Total_Cane_Crushed_Tonnes
FROM dbo.mis_cms_weighment
GROUP BY wgt_season
ORDER BY wgt_season DESC;
```

### 2. Supply Channel Breakdown (Registered vs Broker vs Other Mill)
```sql
SELECT
    plottype AS Supply_Channel,
    COUNT(*) AS Total_Trips,
    ROUND(SUM(NetWeight), 3) AS Delivered_Tonnes,
    ROUND(SUM(NetWeight) * 100.0 / SUM(SUM(NetWeight)) OVER(), 2) AS Percentage_Share
FROM dbo.mis_cms_weighment
WHERE wgt_season = 2025
GROUP BY plottype
ORDER BY Delivered_Tonnes DESC;
```

### 3. Factory Unit Crushing Summary
```sql
SELECT
    Location_cd AS Unit_Code,
    CASE
        WHEN Location_cd = 'SNR' THEN 'Sakthinagar (Unit 1)'
        WHEN Location_cd = 'SGA' THEN 'Sivaganga (Unit 2)'
        WHEN Location_cd = 'MOD' THEN 'Modakurichi (Unit 4)'
        ELSE Location_cd
    END AS Unit_Name,
    ROUND(SUM(NetWeight), 3) AS Total_Crushed_Tonnes
FROM dbo.mis_cms_weighment
WHERE wgt_season = 2025
GROUP BY Location_cd;
```

## Known Limitations
- Does not contain unharvested standing crop data (that is in `dbo.MIS_CMS_Registration`).
- Weighbridge weighments capture actual cane arrived at factory gates; plots with zero delivery do not appear here.
