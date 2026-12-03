# Table Relationships & Cross-Table Join Knowledge

## 1. Primary Entity Identifiers
- `PlotM_UID` / `PlotM_uid`: Unique plot agreement identifier. Present across `MIS_CMS_Registration`, `mis_cms_weighment`, and `MIS_CMS_Plotwise_Supply`.
- `RyotM_UID`: Master farmer entity identifier. Present in `MIS_CMS_Registration` and `mis_cms_weighment`.
- `FarmerNo`: Farmer number identifier in `MIS_CMS_Plotwise_Supply`.
- `location_cd` / `Location_cd` / `Location_CD`: Factory Unit operational branch code (`'SNR'`, `'SGA'`, `'MOD'`).

---

## 2. Verified Relationships & Join Logic

### Relationship 1: Registration and Weighment
- **Tables**: `dbo.MIS_CMS_Registration` (R) and `dbo.mis_cms_weighment` (W)
- **Join Condition**: `R.PlotM_UID = W.PlotM_UID`
- **Granularity**:
  - `MIS_CMS_Registration`: One row per plot agreement.
  - `mis_cms_weighment`: Many rows per plot agreement (one row per weighbridge trip).
- **Warning**: When joining to compute total extent or farmer counts alongside weighment deliveries, **pre-aggregate weighment first** using a Common Table Expression (CTE) to avoid duplicating extent across multiple weighment trips:
  ```sql
  WITH WeighmentAgg AS (
      SELECT
          PlotM_UID,
          ROUND(SUM(NetWeight), 3) AS Total_Delivered_Tonnes
      FROM dbo.mis_cms_weighment
      WHERE wgt_season = 2025
      GROUP BY PlotM_UID
  )
  SELECT
      R.location_cd,
      COUNT(DISTINCT R.RyotM_UID) AS Farmer_Count,
      ROUND(SUM(R.Extent), 2) AS Registered_Extent,
      ROUND(SUM(W.Total_Delivered_Tonnes), 3) AS Crushed_Tonnes
  FROM dbo.MIS_CMS_Registration AS R
  LEFT JOIN WeighmentAgg AS W ON R.PlotM_UID = W.PlotM_UID
  GROUP BY R.location_cd;
  ```

### Relationship 2: Registration and Plotwise Supply
- **Tables**: `dbo.MIS_CMS_Registration` (R) and `dbo.MIS_CMS_Plotwise_Supply` (P)
- **Join Condition**: `R.PlotM_UID = P.PlotM_uid`
- **Granularity**: 1-to-1 at the plot harvest level.

### Relationship 3: Registration and Planting Targets
- **Tables**: `dbo.MIS_CMS_Registration` (R) and `dbo.MIS_CMS_Target_data` (T)
- **Join Condition**: Join by `Location_CD`, `season`, and division/section code.
- **Join Pattern**: Pre-aggregate target and actual registration in separate CTEs before joining to preserve exact figures.

---

## 3. Disambiguation Rules: Avoiding Double-Counting
1. **Never combine `NetWeight` from `mis_cms_weighment` and `Crushed_Qty` from `MIS_CMS_Plotwise_Supply`** in the same summation.
2. `MIS_CMS_MD_Registration_Review` is an executive monthly snapshot table. It should NOT be joined with transactional tables (`Registration` or `Weighment`) for daily totals.
3. `MIS_CMS_FARMER_COUNT_DATA1` is a reconciliation snapshot table. It should NOT be joined with transactional plot tables for counts; use its internal columns (`closing_nos`, `closing_extent`, `new_farmer_nos`) with `rep_date = (SELECT MAX(rep_date)...)`.
