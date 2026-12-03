"""
Comprehensive verification script for all-units filtering, scope priority, and aggregation rules.
Tests the exact questions from the user prompt:
1. Show all units' crushing for the 2025 season.
2. Give the total crushing across SNR, SGA, and MOD for the 2025 season.
3. Compare unit-wise cane registration during the 2025 season.
4. Show all factories' monthly cane supply for the selected season.
5. Give the overall performance of all units during the season.
6. Show unit-wise rainfall for the specified season.
7. Compare the three units' registration targets and achievements.
8. Show overall crushing for 2025 season
9. What is the total crushing across all units during the 2025 season?
10. Show crushing for all units during 2025 season.
11. Show SNR crushing for 2025 season (Single unit test)
12. Show SGA registration for 2025 season (Single unit test)
13. Show MOD performance (Single unit test)
14. Show SNR and SGA crushing (Multi unit test)
"""

import sys
import os
import re
from sqlalchemy import text

sys.stdout.reconfigure(encoding="utf-8")
backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from database import create_db_engine
from services.query_normalizer import query_normalizer
from knowledge_base.knowledge_retriever import knowledge_retriever
from sql.executor import SQLExecutor

engine = create_db_engine()
db_executor = SQLExecutor(engine)

test_cases = [
    {
        "id": 1,
        "question": "Show all units' crushing for the 2025 season.",
        "expected_scope": "all_units",
        "expected_units": ["SNR", "SGA", "MOD"],
        "expected_type": "breakdown",
        "table": "dbo.mis_cms_weighment",
        "sql": """
            SELECT Location_cd AS Unit, SUM(NetWeight) AS Crushing_Tonnes
            FROM dbo.mis_cms_weighment
            WHERE wgt_season = 2025
              AND Location_cd IN ('SNR', 'SGA', 'MOD')
            GROUP BY Location_cd
            ORDER BY Location_cd;
        """,
        "expected_row_count": 3
    },
    {
        "id": 2,
        "question": "Give the total crushing across SNR, SGA, and MOD for the 2025 season.",
        "expected_scope": "all_units",
        "expected_units": ["SNR", "SGA", "MOD"],
        "expected_type": "combined_total",
        "table": "dbo.mis_cms_weighment",
        "sql": """
            SELECT SUM(NetWeight) AS Total_Crushing_Tonnes
            FROM dbo.mis_cms_weighment
            WHERE wgt_season = 2025
              AND Location_cd IN ('SNR', 'SGA', 'MOD');
        """,
        "expected_row_count": 1
    },
    {
        "id": 3,
        "question": "Compare unit-wise cane registration during the 2025 season.",
        "expected_scope": "all_units",
        "expected_units": ["SNR", "SGA", "MOD"],
        "expected_type": "breakdown",
        "table": "dbo.MIS_CMS_Registration",
        "sql": """
            SELECT location_cd AS Unit, COUNT(DISTINCT RyotM_UID) AS Registered_Farmers, ROUND(SUM(Extent), 2) AS Registered_Extent_Acres
            FROM dbo.MIS_CMS_Registration
            WHERE season = 2025
              AND location_cd IN ('SNR', 'SGA', 'MOD')
            GROUP BY location_cd
            ORDER BY location_cd;
        """,
        "expected_row_count": 3
    },
    {
        "id": 4,
        "question": "Show all factories' monthly cane supply for the selected season.",
        "expected_scope": "all_units",
        "expected_units": ["SNR", "SGA", "MOD"],
        "expected_type": "breakdown",
        "table": "dbo.mis_cms_weighment",
        "sql": """
            SELECT Location_cd AS Unit, YEAR(WeighmentDate) AS Year, MONTH(WeighmentDate) AS Month, DATENAME(month, WeighmentDate) AS MonthName, SUM(NetWeight) AS Cane_Supply_Tonnes
            FROM dbo.mis_cms_weighment
            WHERE wgt_season = 2025
              AND Location_cd IN ('SNR', 'SGA', 'MOD')
            GROUP BY Location_cd, YEAR(WeighmentDate), MONTH(WeighmentDate), DATENAME(month, WeighmentDate)
            ORDER BY Year, Month, Location_cd;
        """,
        "min_row_count": 1
    },
    {
        "id": 5,
        "question": "Give the overall performance of all units during the season.",
        "expected_scope": "all_units",
        "expected_units": ["SNR", "SGA", "MOD"],
        "expected_type": "breakdown",
        "table": "dbo.mis_cms_weighment",
        "sql": """
            SELECT Location_cd AS Unit, COUNT(DISTINCT ryotno) AS Total_Supplying_Farmers, SUM(NetWeight) AS Total_Crushed_Tonnes
            FROM dbo.mis_cms_weighment
            WHERE wgt_season = 2025
              AND Location_cd IN ('SNR', 'SGA', 'MOD')
            GROUP BY Location_cd;
        """,
        "expected_row_count": 3
    },
    {
        "id": 6,
        "question": "Show unit-wise rainfall for the specified season.",
        "expected_scope": "all_units",
        "expected_units": ["SNR", "SGA", "MOD"],
        "expected_type": "breakdown",
        "table": "dbo.MIS_Rainfall_data",
        "sql": """
            SELECT Location_cd AS Unit, SUM(Rainfallcms) AS Total_Rainfall_cms
            FROM dbo.MIS_Rainfall_data
            WHERE Season = 2025
              AND Location_cd IN ('SNR', 'SGA', 'MOD')
            GROUP BY Location_cd;
        """,
        "min_row_count": 1
    },
    {
        "id": 7,
        "question": "Compare the three units' registration targets and achievements.",
        "expected_scope": "all_units",
        "expected_units": ["SNR", "SGA", "MOD"],
        "expected_type": "breakdown",
        "table": "dbo.MIS_CMS_Target_data",
        "sql": """
            SELECT Location_CD AS Unit, SUM(Plant_extent) AS Target_Plant_Extent, SUM(Ratoon_extent) AS Target_Ratoon_Extent
            FROM dbo.MIS_CMS_Target_data
            WHERE Location_CD IN ('SNR', 'SGA', 'MOD')
            GROUP BY Location_CD;
        """,
        "min_row_count": 1
    },
    {
        "id": 8,
        "question": "Show overall crushing for 2025 season",
        "expected_scope": "all_units",
        "expected_units": ["SNR", "SGA", "MOD"],
        "expected_type": "combined_total",
        "table": "dbo.mis_cms_weighment",
        "sql": """
            SELECT SUM(NetWeight) AS Overall_Crushing_Tonnes
            FROM dbo.mis_cms_weighment
            WHERE wgt_season = 2025
              AND Location_cd IN ('SNR', 'SGA', 'MOD');
        """,
        "expected_row_count": 1
    },
    {
        "id": 9,
        "question": "What is the total crushing across all units during the 2025 season?",
        "expected_scope": "all_units",
        "expected_units": ["SNR", "SGA", "MOD"],
        "expected_type": "combined_total",
        "table": "dbo.mis_cms_weighment",
        "sql": """
            SELECT SUM(NetWeight) AS Total_Crushing_Across_All_Units_Tonnes
            FROM dbo.mis_cms_weighment
            WHERE wgt_season = 2025
              AND Location_cd IN ('SNR', 'SGA', 'MOD');
        """,
        "expected_row_count": 1
    },
    {
        "id": 10,
        "question": "Show crushing for all units during 2025 season.",
        "expected_scope": "all_units",
        "expected_units": ["SNR", "SGA", "MOD"],
        "expected_type": "breakdown",
        "table": "dbo.mis_cms_weighment",
        "sql": """
            SELECT Location_cd AS Unit, SUM(NetWeight) AS Crushing_Tonnes
            FROM dbo.mis_cms_weighment
            WHERE wgt_season = 2025
              AND Location_cd IN ('SNR', 'SGA', 'MOD')
            GROUP BY Location_cd;
        """,
        "expected_row_count": 3
    },
    {
        "id": 11,
        "question": "Show SNR crushing for 2025 season",
        "expected_scope": "single_unit",
        "expected_units": "SNR",
        "expected_type": "single",
        "table": "dbo.mis_cms_weighment",
        "sql": """
            SELECT Location_cd AS Unit, SUM(NetWeight) AS Crushing_Tonnes
            FROM dbo.mis_cms_weighment
            WHERE wgt_season = 2025
              AND Location_cd = 'SNR'
            GROUP BY Location_cd;
        """,
        "expected_row_count": 1
    },
    {
        "id": 12,
        "question": "Show SGA registration for 2025 season",
        "expected_scope": "single_unit",
        "expected_units": "SGA",
        "expected_type": "single",
        "table": "dbo.MIS_CMS_Registration",
        "sql": """
            SELECT location_cd AS Unit, COUNT(DISTINCT RyotM_UID) AS Registered_Farmers, ROUND(SUM(Extent), 2) AS Registered_Extent_Acres
            FROM dbo.MIS_CMS_Registration
            WHERE season = 2025
              AND location_cd = 'SGA'
            GROUP BY location_cd;
        """,
        "expected_row_count": 1
    },
    {
        "id": 13,
        "question": "Show MOD performance",
        "expected_scope": "single_unit",
        "expected_units": "MOD",
        "expected_type": "single",
        "table": "dbo.mis_cms_weighment",
        "sql": """
            SELECT Location_cd AS Unit, SUM(NetWeight) AS Crushing_Tonnes
            FROM dbo.mis_cms_weighment
            WHERE Location_cd = 'MOD'
            GROUP BY Location_cd;
        """,
        "expected_row_count": 1
    },
    {
        "id": 14,
        "question": "Show SNR and SGA crushing",
        "expected_scope": "multi_unit",
        "expected_units": ["SNR", "SGA"],
        "expected_type": "breakdown",
        "table": "dbo.mis_cms_weighment",
        "sql": """
            SELECT Location_cd AS Unit, SUM(NetWeight) AS Crushing_Tonnes
            FROM dbo.mis_cms_weighment
            WHERE Location_cd IN ('SNR', 'SGA')
            GROUP BY Location_cd;
        """,
        "expected_row_count": 2
    },
]

print("=" * 80)
print("COMPREHENSIVE ALL-UNITS SCOPE, AGGREGATION & FILTERING VERIFICATION")
print("=" * 80)

passed = 0
failed = 0

for tc in test_cases:
    q = tc["question"]
    print(f"\n--- TEST #{tc['id']}: \"{q}\" ---")
    
    # 1. Normalization check
    norm = query_normalizer.normalize(q)
    unit_filter = norm.get("filters", {}).get("unit")
    dims = norm.get("dimensions", [])
    
    print(f"1. Normalizer Output:")
    print(f"   Filters: {norm.get('filters')}")
    print(f"   Dimensions: {dims}")
    print(f"   Canonical: \"{norm.get('canonical_question')}\"")
    
    test_ok = True
    if tc["expected_scope"] == "all_units":
        if unit_filter != ["SNR", "SGA", "MOD"]:
            print(f"   [FAIL] Expected unit filter ['SNR', 'SGA', 'MOD'], got {unit_filter}")
            test_ok = False
        else:
            print(f"   [PASS] Unit filter includes all 3 units: {unit_filter}")
            
        if tc["expected_type"] == "combined_total":
            if "UNIT" in dims:
                print(f"   [FAIL] Combined total question should NOT have UNIT dimension, but got {dims}")
                test_ok = False
            else:
                print(f"   [PASS] Combined total correctly omits UNIT dimension (prevents grouping).")
    elif tc["expected_scope"] == "single_unit":
        if unit_filter != tc["expected_units"]:
            print(f"   [FAIL] Expected single unit {tc['expected_units']}, got {unit_filter}")
            test_ok = False
        else:
            print(f"   [PASS] Correctly resolved to single unit: {unit_filter}")
    elif tc["expected_scope"] == "multi_unit":
        if set(unit_filter or []) != set(tc["expected_units"]):
            print(f"   [FAIL] Expected multiple units {tc['expected_units']}, got {unit_filter}")
            test_ok = False
        else:
            print(f"   [PASS] Correctly resolved to multiple units: {unit_filter}")

    # 2. Knowledge Retrieval check
    kb_res = knowledge_retriever.retrieve_for_question(q)
    primary_meta = kb_res.get("primary_table") or {}
    matched_table = primary_meta.get("full_table_name")
    b_rules = kb_res.get("business_rules", [])
    factory_rules_applied = any("SNR" in r and "MOD" in r for r in b_rules)
    
    print(f"2. Knowledge Retriever:")
    print(f"   Primary Table: {matched_table} (Expected: {tc['table']})")
    print(f"   Factory Rules Triggered: {factory_rules_applied}")
    
    if matched_table and matched_table.lower() == tc["table"].lower():
        print(f"   [PASS] Table match: {matched_table}")
    else:
        print(f"   [FAIL] Table mismatch: got {matched_table}, expected {tc['table']}")
        test_ok = False
        
    if not factory_rules_applied and tc["expected_scope"] in ("all_units", "multi_unit"):
        print(f"   [FAIL] Factory rules should be triggered!")
        test_ok = False
    else:
        print(f"   [PASS] Factory rules successfully attached.")

    # 3. Direct SQL Server Execution & Row Validation
    exec_res = db_executor.execute(tc["sql"].strip())
    if not exec_res.get("success", False):
        print(f"3. SQL Server Execution: [FAIL] {exec_res.get('message')}")
        test_ok = False
    else:
        rows = exec_res["rows"]
        row_count = len(rows)
        print(f"3. SQL Server Execution: [PASS] Returned {row_count} rows.")
        for r in rows[:3]:
            print(f"      Row: {dict(r)}")
        if "expected_row_count" in tc:
            if row_count != tc["expected_row_count"]:
                print(f"   [FAIL] Expected row count {tc['expected_row_count']}, got {row_count}")
                test_ok = False
            else:
                print(f"   [PASS] Row count matches expected: {row_count}")
        elif "min_row_count" in tc:
            if row_count < tc["min_row_count"]:
                print(f"   [FAIL] Expected at least {tc['min_row_count']} rows, got {row_count}")
                test_ok = False
            else:
                print(f"   [PASS] Row count >= {tc['min_row_count']}")

    if test_ok:
        passed += 1
    else:
        failed += 1

print("\n" + "=" * 80)
print(f"SUMMARY: {passed}/{len(test_cases)} TESTS PASSED ({failed} FAILED)")
print("=" * 80)
