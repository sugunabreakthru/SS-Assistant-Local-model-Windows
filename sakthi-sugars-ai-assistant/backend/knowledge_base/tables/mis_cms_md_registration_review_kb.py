"""
Table Knowledge Base: dbo.MIS_CMS_MD_Registration_Review
Authoritative executive management review of standing crop balance area and monthly registration status.
"""

from typing import Any

TABLE_METADATA: dict[str, Any] = {
    "database": "MIS_AI",
    "schema": "dbo",
    "table_name": "MIS_CMS_MD_Registration_Review",
    "table_identifier": "mis_cms_md_registration_review",
    "purpose": "Company-level monthly executive review tracking reported standing crop balance area (Bal_extent) by factory branch unit, report date (Rep_date), month name (Monname), financial year (FY_Code), and registration month (Reg_Month).",
    "primary_key": [],
    "foreign_keys": [],
    "row_granularity": "One row per reporting month per factory unit per snapshot date.",

    # Verified columns matching live SQL Server schema
    "columns": {
        "Company_cd": {"type": "VARCHAR(3)", "nullable": False, "description": "Company code ('SSL')."},
        "Location_cd": {"type": "VARCHAR(3)", "nullable": True, "description": "Factory unit code ('SNR' for Unit 1, 'SGA' for Unit 2, 'MOD' for Unit 4)."},
        "Rep_date": {"type": "DATETIME", "nullable": True, "description": "Review snapshot date. For latest snapshot, filter by MAX(Rep_date)."},
        "FY_Code": {"type": "INT", "nullable": True, "description": "Financial year code."},
        "Monname": {"type": "VARCHAR(3)", "nullable": True, "description": "Review month abbreviation (e.g. 'Jan', 'Feb', 'Nov', 'Dec')."},
        "Bal_extent": {"type": "DECIMAL(38,2)", "nullable": True, "description": "Reported standing crop balance area in ACRES."},
        "Reg_Month": {"type": "DATE", "nullable": True, "description": "Registration reporting month date (e.g. '2025-11-30')."},
    },

    "business_terms": [
        "md registration review", "monthly balance area", "reported balance extent",
        "balance area for the day", "executive balance report", "november balance area",
        "november 2025 balance area", "balance area for month", "monthly registration review"
    ],

    "verified_metrics": {
        "review_balance_extent": "SUM(M.Bal_extent) in Acres",
    },

    "valid_filters": [
        "Location_cd ('SNR', 'SGA', 'MOD')",
        "Rep_date (DATETIME snapshot)",
        "Reg_Month (DATE)",
        "FY_Code", "Monname"
    ],

    "aggregation_rules": [
        "LATEST REPORTED BALANCE EXTENT FOR A SPECIFIC MONTH: When calculating balance area for a particular month (e.g. November 2025), filter YEAR(Reg_Month) and MONTH(Reg_Month) AND apply the month condition to the Rep_date snapshot selection: WHERE YEAR(Reg_Month) = 2025 AND MONTH(Reg_Month) = 11 AND Rep_date = (SELECT MAX(Rep_date) FROM dbo.MIS_CMS_MD_Registration_Review WHERE YEAR(Reg_Month) = 2025 AND MONTH(Reg_Month) = 11).",
        "OVERALL LATEST BALANCE EXTENT: When no specific month is asked, filter by WHERE Rep_date = (SELECT MAX(Rep_date) FROM dbo.MIS_CMS_MD_Registration_Review).",
    ],

    "common_mistakes": [
        "OMITTING Rep_date: Omitting Rep_date filter will accumulate balance area across all historical monthly review snapshots.",
        "ASSUMING OVERALL LATEST Rep_date APPLIES TO HISTORICAL MONTH: When querying a specific historical month (e.g. November 2025), always apply the month condition inside the subquery to find the latest snapshot date for that month.",
    ],

    "sql_examples": [
        {
            "description": "November 2025 balance area across factory units",
            "sql": "SELECT Location_cd, SUM(Bal_extent) AS Total_Bal_Extent FROM dbo.MIS_CMS_MD_Registration_Review WHERE YEAR(Reg_Month) = 2025 AND MONTH(Reg_Month) = 11 AND Rep_date = (SELECT MAX(Rep_date) FROM dbo.MIS_CMS_MD_Registration_Review WHERE YEAR(Reg_Month) = 2025 AND MONTH(Reg_Month) = 11) GROUP BY Location_cd;"
        },
        {
            "description": "Current balance area from executive review table",
            "sql": "SELECT M.Location_cd AS UnitCode, SUM(M.Bal_extent) AS BalanceAreaAcres FROM dbo.MIS_CMS_MD_Registration_Review AS M WHERE M.Rep_date = (SELECT MAX(Rep_date) FROM dbo.MIS_CMS_MD_Registration_Review) GROUP BY M.Location_cd;"
        }
    ],

    "duplicate_warnings": "Contains monthly snapshots. Always filter by applicable MAX(Rep_date)."
}
