# Table Knowledge Base: dbo.MIS_Rainfall_data

## Table Name
`dbo.MIS_Rainfall_data`

## Business Purpose
Captures meteorological records including daily precipitation (in centimeters and units), temperature ranges (minimum and maximum), and humidity across rain gauge stations in Sakthi Sugars command areas.

## Business Domain
Meteorological & Agro-Climatic Intelligence (`rainfall_weather`)

## Primary Key
`UID` (Numeric Decimal Unique Meteorological Entry ID)

## Foreign Keys
- `Location_cd` -> Factory Unit branch.
- `RainfallLocationM_UID` -> Rain gauge location master (`Location`).

## Important Columns

| Column Name | Data Type | Business Meaning | Possible Values | Calculation Rules |
| :--- | :--- | :--- | :--- | :--- |
| `UID` | `decimal` | Unique meteorological transaction ID | Numeric decimal | Primary key |
| `Company_cd` | `varchar(3)` | Corporate company code | `'SSL'` | Company filter |
| `Location_cd` | `varchar(3)` | Factory unit branch code | `'SNR'`, `'SGA'`, `'MOD'` | `'SNR'` = Unit 1, `'SGA'` = Unit 2, `'MOD'` = Unit 4 |
| `season` | `decimal` | Agricultural seasonal year | `2024`, `2025`, `2026` | Season filtering |
| `DocumentDate` | `smalldatetime`| Date and time of rainfall observation | Date & time | Weather observation timeline |
| `Location` | `varchar(50)` | Rain gauge station / weather observatory name | Station names (e.g. `'THIRUPPUVANAM'`, `'MANAMADURAI'`) | Rain station grouping |
| `Rainfallcms` | `decimal` | Measured precipitation in **Centimeters (cm)** | Decimal numeric | Total rainfall (cm): `ROUND(SUM(Rainfallcms), 2)` |
| `Rainfallunits`| `decimal` | Precipitation measurement in standard units | Decimal numeric | Unit precipitation |
| `Minimumtemp` | `decimal` | Minimum recorded temperature in degrees Celsius (°C) | Numeric temperature | `ROUND(AVG(Minimumtemp), 1)` |
| `Maximumtemp` | `decimal` | Maximum recorded temperature in degrees Celsius (°C) | Numeric temperature | `ROUND(AVG(Maximumtemp), 1)` |
| `Humidity` | `decimal` | Relative atmospheric humidity percentage (%) | Percentage (0-100) | `ROUND(AVG(Humidity), 1)` |

## Date Columns
- `DocumentDate`: Date of observation.

## Location Columns
- `Location_cd`: Factory branch (`'SNR'`, `'SGA'`, `'MOD'`).
- `Location`: Specific rain gauge observatory location.

## Relationships
- Can be correlated with `dbo.mis_cms_weighment` or `dbo.MIS_CMS_Registration` on `Location_cd` and date ranges to analyze rainfall impact on planting and crushing.

## Common Questions
1. What was the total rainfall recorded in Season 2025?
2. Which rain gauge station recorded the highest rainfall?
3. What is the monthly rainfall distribution for Unit 2 (Sivaganga)?

## Verified SQL Examples

### 1. Total Rainfall by Factory Unit for Season 2025
```sql
SELECT
    Location_cd,
    CASE
        WHEN Location_cd = 'SNR' THEN 'Sakthinagar (Unit 1)'
        WHEN Location_cd = 'SGA' THEN 'Sivaganga (Unit 2)'
        WHEN Location_cd = 'MOD' THEN 'Modakurichi (Unit 4)'
        ELSE Location_cd
    END AS Unit_Name,
    ROUND(SUM(Rainfallcms), 2) AS Total_Rainfall_cm,
    ROUND(AVG(Maximumtemp), 1) AS Avg_Max_Temp_C,
    ROUND(AVG(Humidity), 1) AS Avg_Humidity_Pct
FROM dbo.MIS_Rainfall_data
WHERE season = 2025
GROUP BY Location_cd;
```

### 2. Monthly Rainfall Trend
```sql
SELECT
    YEAR(DocumentDate) AS Year,
    MONTH(DocumentDate) AS Month,
    ROUND(SUM(Rainfallcms), 2) AS Total_Rainfall_cm
FROM dbo.MIS_Rainfall_data
WHERE DocumentDate >= '2025-01-01' AND DocumentDate < '2026-01-01'
GROUP BY YEAR(DocumentDate), MONTH(DocumentDate)
ORDER BY Year, Month;
```

## Known Limitations
- Records rainfall in centimeters (`Rainfallcms`). Do not confuse with millimeters without explicit unit conversion.
