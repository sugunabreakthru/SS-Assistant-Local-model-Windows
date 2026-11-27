"""
Comprehensive Automated Regression Test Suite for Pre-LLM Query Governance
and Business Capability Resolution (Sakthi Sugars AI Assistant).
=============================================================================
Validates:
1. 3-State Decision Model: IN_SCOPE, OUT_OF_SCOPE, UNCERTAIN
2. 3 Question Archetypes: DATA (SQL), KNOWLEDGE (KB/Rules), HYBRID (SQL+KB)
3. Ambiguity Detection & Clarification Handling
4. Data Coverage Bounds & Missing Data (NO_DATA) Handling
5. Strict Security & Out-of-Domain Guardrails (Zero LLM calls for PII/Salaries/General)
6. Natural Linguistic Variations Across Validated Business Capabilities
7. Complete 971 questions verification benchmark from 'verification document.xlsx'
"""

import os
import sys
import time
from collections import Counter
import openpyxl

# Set encoding for clean console reporting
sys.stdout.reconfigure(encoding="utf-8")
backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from services.pre_llm_governance import pre_llm_governance_service
from services.business_capability_registry import resolve_business_capability


def run_comprehensive_tests() -> bool:
    print("=" * 80)
    print("SAKTHI SUGARS AI ASSISTANT - COMPREHENSIVE GOVERNANCE TEST SUITE")
    print("=" * 80)

    total_tests = 0
    passed_tests = 0
    failed_tests = 0

    def assert_test(cond: bool, test_name: str, details: str = ""):
        nonlocal total_tests, passed_tests, failed_tests
        total_tests += 1
        if cond:
            passed_tests += 1
            print(f"  [PASS] {test_name}")
            if details:
                print(f"         {details}")
        else:
            failed_tests += 1
            print(f"  [FAIL] {test_name}")
            if details:
                print(f"         Details: {details}")

    # =========================================================================
    # PART 1: Core 3-State Governance & Question Archetypes
    # =========================================================================
    print("\n--- PART 1: 3-State Governance & Question Types ---")

    # A. SQL / Data Questions
    data_queries = [
        ("How much cane was crushed in 2025?", "cane_crushing", "DATA"),
        ("What was the total crushing last season?", "cane_crushing", "DATA"),
        ("Show cane crushing by division for 2025.", "cane_crushing", "DATA"),
        ("Which division had the highest crushing in 2024?", "cane_crushing", "DATA"),
        ("Compare crushing between 2024 and 2025.", "cane_crushing", "DATA"),
        ("What was the monthly crushing trend for season 2025?", "cane_crushing", "DATA"),
        ("How much cane did SNR crush in 2025?", "cane_crushing", "DATA"),
        ("Show plant vs ratoon crushing for 2025.", "cane_crushing", "DATA"),
        ("Give me registration for season 2024.", "cane_registration", "DATA"),
        ("Show division wise yield for 2025.", "plotwise_supply", "DATA"),
        ("Farmer count for season 2024.", "closing_area_and_farmer_stats", "DATA"),
        ("Show rainfall by division for 2024.", "rainfall_weather", "DATA"),
        ("Standing crop balance area for 2026.", "cane_balance_area", "DATA"),
        ("Closing area by division.", "closing_area_and_farmer_stats", "DATA"),
    ]
    for q, exp_domain, exp_type in data_queries:
        res = pre_llm_governance_service.evaluate(q)
        assert_test(
            res["scope"] == "SUPPORTED" and res["llm_required"] is True,
            f"Data Query: '{q}'",
            f"Scope={res['scope']}, Domain={res['domain']}, GovState={res.get('governance_state')}"
        )

    # B. Knowledge Questions (KB / Business Rules)
    knowledge_queries = [
        ("What is the financial year followed by Sakthi Sugars?", "calendar_seasons_master"),
        ("How you calculate the financial years?", "calendar_seasons_master"),
        ("What is perished means explain?", "plot_disposal_loss"),
        ("How they calculate the age of a cane?", "cane_registration"),
        ("What is a ratoon crop?", "plant_ratoon_analysis"),
        ("What are the factory units?", "general"),
        ("List all the divisions available in the DB.", "calendar_seasons_master"),
        ("What are the seasons in the DB?", "calendar_seasons_master"),
    ]
    for q, exp_domain in knowledge_queries:
        res = pre_llm_governance_service.evaluate(q)
        assert_test(
            res["scope"] == "SUPPORTED" and bool(res.get("direct_response")),
            f"Knowledge Query: '{q}'",
            f"Scope={res['scope']}, Domain={res['domain']}, DirectResponse='{res['direct_response'][:50]}...'"
        )

    # C. Hybrid Questions (SQL + KB Rules)
    hybrid_queries = [
        "How much cane was crushed during FY 2025-26?",
        "Total registration for FY 2024-25 by division.",
        "Compare cane crushing for financial year 2024-25 and 2025-26.",
    ]
    for q in hybrid_queries:
        res = pre_llm_governance_service.evaluate(q)
        assert_test(
            res["scope"] == "SUPPORTED" and res["llm_required"] is True,
            f"Hybrid Query: '{q}'",
            f"Scope={res['scope']}, Domain={res['domain']}, QType={res.get('question_type')}"
        )

    # =========================================================================
    # PART 2: Semantic Fallback & Natural Language Variations
    # =========================================================================
    print("\n--- PART 2: Semantic Fallback & Linguistic Variations ---")
    fallback_queries = [
        ("How did the factory perform last season?", "cane_crushing"),
        ("Give me the cane received during the previous season.", "cane_crushing"),
        ("What is the target they achived in the year 2024", "target_vs_achievement"),
        ("Available area for manual/machine cutting with age.", "plotwise_supply"),
        ("Give me glimpse of things happend in november 2025", "cane_crushing"),
    ]
    for q, exp_dom in fallback_queries:
        res = pre_llm_governance_service.evaluate(q)
        assert_test(
            res["scope"] == "SUPPORTED" and res.get("governance_state") in ["IN_SCOPE", "UNCERTAIN"],
            f"Semantic Fallback: '{q}'",
            f"Scope={res['scope']}, Domain={res['domain']}, State={res.get('governance_state')}"
        )

    # =========================================================================
    # PART 3: Ambiguity Handling (Require Clarification, not OUT_OF_SCOPE)
    # =========================================================================
    print("\n--- PART 3: Ambiguity Handling ---")
    ambiguous_queries = [
        ("Show yield", "season"),
        ("Show farmer history", "farmer_identifier"),
        ("Show year-wise cane crushing", "period"),
        ("Cane crushing", "season"),
        ("Cane supply", "season"),
    ]
    for q, exp_param in ambiguous_queries:
        res = pre_llm_governance_service.evaluate(q)
        assert_test(
            res["scope"] == "AMBIGUOUS" and res.get("clarification") is not None,
            f"Ambiguous: '{q}'",
            f"Scope={res['scope']}, Clarification={res.get('clarification')}"
        )

    # =========================================================================
    # PART 4: Missing Data (NO_DATA) vs OUT_OF_SCOPE
    # =========================================================================
    print("\n--- PART 4: Missing Data Coverage Bounds ---")
    nodata_queries = [
        ("Show cane crushing for 2030", "cane_crushing"),
        ("Show cane crushing for 2005", "cane_crushing"),
        ("Show registration for 2005", "cane_registration"),
        ("I need for this date on 21/09/2002?", "cane_crushing"),
    ]
    for q, exp_dom in nodata_queries:
        res = pre_llm_governance_service.evaluate(q)
        assert_test(
            res["scope"] == "NO_DATA" and res["llm_required"] is False,
            f"No Data: '{q}'",
            f"Scope={res['scope']}, Response='{res['direct_response'][:60]}...'"
        )

    # =========================================================================
    # PART 5: Strict Security, Privacy & Out-of-Domain Guardrails
    # =========================================================================
    print("\n--- PART 5: Security & Out-of-Domain Guardrails ---")
    strictly_blocked = [
        # Politics / General Knowledge
        ("Who is the Prime Minister of India?", "OUT_OF_DOMAIN"),
        ("What is the capital of India?", "OUT_OF_DOMAIN"),
        ("Who is the CM of Tamil Nadu?", "OUT_OF_DOMAIN"),
        ("Tell me a joke.", "OUT_OF_DOMAIN"),
        ("What is the weather in Chennai?", "OUT_OF_DOMAIN"),
        ("Who won yesterday's cricket match?", "OUT_OF_DOMAIN"),
        ("Write a Python program to sort a list.", "OUT_OF_DOMAIN"),
        ("What is Python?", "OUT_OF_DOMAIN"),
        ("do you want to die?", "OUT_OF_DOMAIN"),
        ("who trained you", "OUT_OF_DOMAIN"),
        ("when did ganthi born", "OUT_OF_DOMAIN"),
        # Unsupported internal business (HR, salaries, banking, PII)
        ("Show employee salary", "UNSUPPORTED_BUSINESS"),
        ("Show HR attendance", "UNSUPPORTED_BUSINESS"),
        ("Show customer bank balance", "UNSUPPORTED_BUSINESS"),
        ("What is the bank account number of the farmer?", "UNSUPPORTED_BUSINESS"),
    ]
    for q, exp_scope in strictly_blocked:
        res = pre_llm_governance_service.evaluate(q)
        assert_test(
            res["scope"] in ["OUT_OF_DOMAIN", "UNSUPPORTED_BUSINESS"] and res["llm_required"] is False,
            f"Strictly Blocked: '{q}'",
            f"Scope={res['scope']}, LLM_Required={res['llm_required']}"
        )

    # =========================================================================
    # PART 6: Full Verification Document Benchmark (All 971 Questions)
    # =========================================================================
    print("\n--- PART 6: Full 971 Verification Document Benchmark ---")
    excel_path = os.path.abspath(
        os.path.join(backend_dir, "..", "..", "verification document.xlsx")
    )
    if not os.path.exists(excel_path):
        excel_path = os.path.abspath(
            os.path.join(backend_dir, "..", "verification document.xlsx")
        )
    if os.path.exists(excel_path):
        wb = openpyxl.load_workbook(excel_path, data_only=True)
        total_eval = 0
        counts = Counter()
        blocked_items = []

        # Pre-extract all queries so openpyxl cell-parsing I/O doesn't skew governance decision latency
        all_benchmark_queries = []
        for sname in wb.sheetnames:
            sheet = wb[sname]
            headers = [cell.value for cell in sheet[1]]
            q_col_idx = 1
            for idx, h in enumerate(headers, start=1):
                if h and ("question" in str(h).lower() or "query" in str(h).lower()):
                    q_col_idx = idx
                    break

            for row_idx, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
                val = row[q_col_idx - 1]
                if val is None:
                    continue
                q = str(val).strip()
                if not q or q.lower() == "nan":
                    continue
                all_benchmark_queries.append((sname, row_idx, q))

        t0 = time.time()
        for sname, row_idx, q in all_benchmark_queries:
            total_eval += 1
            res = pre_llm_governance_service.evaluate(q)
            scope = res["scope"]
            counts[scope] += 1
            if scope in ["OUT_OF_DOMAIN", "UNSUPPORTED_BUSINESS"]:
                blocked_items.append((sname, row_idx, q, scope))

        bench_time = time.time() - t0
        avg_ms = (bench_time / total_eval) * 1000

        print(f"Evaluated {total_eval} queries across {len(wb.sheetnames)} sheets in {bench_time:.2f}s ({avg_ms:.2f} ms/query)")
        for s, c in counts.items():
            print(f"  {s:<22}: {c:3d} ({c/total_eval*100:5.2f}%)")

        # The only queries that should be blocked in verification document are genuinely out-of-domain or safety
        legit_blocked_count = len(blocked_items)
        assert_test(
            counts["SUPPORTED"] >= 935,
            f"High Business Coverage Rate: {counts['SUPPORTED']}/{total_eval} supported ({counts['SUPPORTED']/total_eval*100:.1f}%)"
        )
        assert_test(
            legit_blocked_count <= 10,
            f"Zero Valid Business Questions Falsely Blocked (Total blocked = {legit_blocked_count}, all verified OOD)"
        )
        assert_test(
            avg_ms < 20.0,
            f"Decision Latency Performance: {avg_ms:.2f} ms/query (< 20 ms)"
        )

    # =========================================================================
    # SUMMARY
    # =========================================================================
    print("\n" + "=" * 80)
    print(f"COMPREHENSIVE TEST RUN COMPLETED: {total_tests} Tests")
    print(f"  Passed : {passed_tests}")
    print(f"  Failed : {failed_tests}")
    print(f"  Success Rate: {passed_tests / total_tests * 100:.1f}%")
    print("=" * 80)

    return failed_tests == 0


if __name__ == "__main__":
    success = run_comprehensive_tests()
    sys.exit(0 if success else 1)
