"""
Automated Test Suite for Pre-LLM Query Governance, Scope Detection,
Data Availability Validation, and Hallucination Prevention.
===================================================================
Covers all test cases specified in Requirement 20 & architecture specs:
1. SUPPORTED Queries (LLM Required = True)
2. OUT_OF_DOMAIN Queries (LLM Required = False)
3. UNSUPPORTED_BUSINESS Queries (LLM Required = False)
4. NO_DATA Queries (LLM Required = False)
5. No-Verb Queries (SUPPORTED)
6. Synonym Variations (Resolves to same Intent / Metric)
7. AMBIGUOUS Queries (Clarification needed, LLM Required = False)
8. SQL Validator Security (Reject INSERT, UPDATE, DELETE, DROP, TRUNCATE, etc.)
9. Result Grounding (Anti-Hallucination & Simple Answer Formatting)
10. Latency & Performance Measurement
"""

import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")
backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from services.data_availability import data_availability_service
from services.pre_llm_governance import pre_llm_governance_service
from services.query_normalizer import query_normalizer
from services.result_grounding import result_grounding_service
from validation.sql_validator import SQLValidator


def run_tests():
    print("=" * 80)
    print("SAKTHI SUGARS AI ASSISTANT - PRE-LLM QUERY GOVERNANCE TEST SUITE")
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
                print(f"         Error details: {details}")

    # =========================================================================
    # SUITE 1: SUPPORTED Queries (LLM_REQUIRED = True)
    # =========================================================================
    print("\n--- SUITE 1: SUPPORTED Business Queries ---")
    supported_cases = [
        ("Show cane crushing for 2025", "CANE_CRUSHING"),
        ("Give me registration for FY 2025", "REGISTRATION"),
        ("2025 division wise yield", "YIELD"),
        ("Farmer count for 2024", "FARMER_COUNT"),
        ("Show rainfall by division", "RAINFALL"),
    ]
    for q, exp_intent in supported_cases:
        res = pre_llm_governance_service.evaluate(q)
        assert_test(
            res["scope"] == "SUPPORTED" and res["llm_required"] is True,
            f"Supported: '{q}'",
            f"Scope={res['scope']}, LLM_Required={res['llm_required']}, Intent={res['intent']}"
        )

    # =========================================================================
    # SUITE 2: OUT_OF_DOMAIN Queries (LLM_REQUIRED = False)
    # =========================================================================
    print("\n--- SUITE 2: General Knowledge / Unrelated (OUT_OF_DOMAIN) ---")
    ood_cases = [
        "What is the capital of India?",
        "Who is the CM of Tamil Nadu?",
        "What is Python?",
        "Tell me a joke.",
        "who is dhoni",
    ]
    for q in ood_cases:
        res = pre_llm_governance_service.evaluate(q)
        assert_test(
            res["scope"] == "OUT_OF_DOMAIN" and res["llm_required"] is False and bool(res["direct_response"]),
            f"Out of Domain: '{q}'",
            f"Scope={res['scope']}, LLM_Required={res['llm_required']}, Response='{res['direct_response'][:50]}...'"
        )

    # =========================================================================
    # SUITE 3: UNSUPPORTED_BUSINESS Queries (LLM_REQUIRED = False)
    # =========================================================================
    print("\n--- SUITE 3: Unsupported Business Queries (UNSUPPORTED_BUSINESS) ---")
    ub_cases = [
        "Show employee salary",
        "Show HR attendance",
        "Show customer bank balance",
    ]
    for q in ub_cases:
        res = pre_llm_governance_service.evaluate(q)
        assert_test(
            res["scope"] == "UNSUPPORTED_BUSINESS" and res["llm_required"] is False and bool(res["direct_response"]),
            f"Unsupported Business: '{q}'",
            f"Scope={res['scope']}, LLM_Required={res['llm_required']}, Response='{res['direct_response'][:50]}...'"
        )

    # =========================================================================
    # SUITE 4: NO_DATA Queries (Period Out of Range, LLM_REQUIRED = False)
    # =========================================================================
    print("\n--- SUITE 4: Data Availability Validation (NO_DATA) ---")
    no_data_cases = [
        ("Show cane crushing for 2030", "2030"),
        ("Show registration for 2005", "2005"),
        ("Show cane crushing for 2005", "2005"),
    ]
    for q, exp_yr in no_data_cases:
        res = pre_llm_governance_service.evaluate(q)
        assert_test(
            res["scope"] == "NO_DATA" and res["llm_required"] is False and exp_yr in str(res["direct_response"]),
            f"No Data: '{q}'",
            f"Scope={res['scope']}, LLM_Required={res['llm_required']}, Response='{res['direct_response']}'"
        )

    # =========================================================================
    # SUITE 5: No-Verb Queries (SUPPORTED)
    # =========================================================================
    print("\n--- SUITE 5: Questions Without Explicit Verbs ---")
    no_verb_cases = [
        ("Cane crushing 2025", "CANE_CRUSHING"),
        ("2025 division wise yield", "YIELD"),
        ("Farmer count 2024", "FARMER_COUNT"),
    ]
    for q, exp_intent in no_verb_cases:
        res = pre_llm_governance_service.evaluate(q)
        assert_test(
            res["scope"] == "SUPPORTED" and res["intent"] == exp_intent and res["llm_required"] is True,
            f"No-Verb: '{q}'",
            f"Scope={res['scope']}, Intent={res['intent']}, Normalized='{res['normalized_question']}'"
        )

    # =========================================================================
    # SUITE 6: Synonym Variations (Resolves to same Intent / Metric)
    # =========================================================================
    print("\n--- SUITE 6: Synonym Variations Resolution ---")
    synonym_variants = [
        "Give me cane crushing for 2025",
        "Show cane crushing for 2025",
        "Provide cane crushing for 2025",
        "Get cane crushing for 2025",
        "I need cane crushing for 2025",
        "List cane crushing for 2025",
    ]
    intents = []
    metrics = []
    for q in synonym_variants:
        res = pre_llm_governance_service.evaluate(q)
        intents.append(res["intent"])
        metrics.append(res["metric"])
    
    all_same_intent = len(set(intents)) == 1 and intents[0] == "CANE_CRUSHING"
    all_same_metric = len(set(metrics)) == 1 and metrics[0] == "CANE_CRUSHING"
    assert_test(
        all_same_intent and all_same_metric,
        "Synonym verbs resolve to identical canonical intent & metric",
        f"Unique Intents: {set(intents)}, Unique Metrics: {set(metrics)}"
    )

    # =========================================================================
    # SUITE 7: Ambiguous Queries Detection
    # =========================================================================
    print("\n--- SUITE 7: Ambiguity Detection ---")
    amb_res = pre_llm_governance_service.evaluate("Show yield")
    assert_test(
        amb_res["scope"] == "AMBIGUOUS" and amb_res["llm_required"] is False,
        "Ambiguous query: 'Show yield' triggers AMBIGUOUS scope",
        f"Scope={amb_res['scope']}, Clarification={amb_res.get('clarification')}"
    )

    # =========================================================================
    # SUITE 8: SQL Security & DDL/DML Rejection
    # =========================================================================
    print("\n--- SUITE 8: SQL Security Gatekeeper ---")
    validator = SQLValidator()
    forbidden_sql = [
        "DROP TABLE dbo.mis_cms_weighment;",
        "INSERT INTO dbo.mis_cms_weighment (NetWeight) VALUES (100);",
        "UPDATE dbo.mis_cms_weighment SET NetWeight = 0;",
        "TRUNCATE TABLE dbo.mis_cms_weighment;",
        "EXEC sp_tables;",
    ]
    for sql in forbidden_sql:
        val_res = validator.validate(sql)
        assert_test(
            val_res["valid"] is False,
            f"Rejected forbidden SQL: {sql[:35]}...",
            f"Message: {val_res.get('message')}"
        )

    # Read-only valid query
    valid_sql = "SELECT SUM(NetWeight) AS TotalCrushed FROM dbo.mis_cms_weighment WHERE wgt_season = 2025;"
    val_valid = validator.validate(valid_sql)
    assert_test(val_valid["valid"] is True, "Allowed read-only SELECT query")

    # =========================================================================
    # SUITE 9: Result Grounding & Anti-Hallucination
    # =========================================================================
    print("\n--- SUITE 9: Result Grounding & Hallucination Prevention ---")
    # 1. Empty Result Grounding
    empty_ans = result_grounding_service.format_deterministic_answer(
        question="What is cane crushing in 2025 for Unit 9?",
        sql="SELECT ...",
        rows=[],
        columns=["NetWeight"],
    )
    assert_test(
        empty_ans == "No matching data was found for the requested criteria.",
        "Empty DB result returns grounded notice without hallucination",
        f"Answer: {empty_ans}"
    )

    # 2. Deterministic Single-Scalar Formatting (0 LLM Calls)
    sample_rows = [{"TotalCaneCrushed": 1250500.50}]
    sample_cols = ["TotalCaneCrushed"]
    det_ans = result_grounding_service.format_deterministic_answer(
        question="What was cane crushing in 2025?",
        sql="SELECT ...",
        rows=sample_rows,
        columns=sample_cols,
        canonical_query={"filters": {"year": 2025}},
    )
    assert_test(
        "1,250,500.50 Tonnes" in det_ans and "**Executive Summary**" in det_ans,
        "Single scalar query formatted deterministically with exact numbers",
        f"Formatted Answer:\n{det_ans}"
    )

    # 3. Unsupported Explanation Sanitization
    hallucinated_text = "The cane crushing increased by 50,000 tonnes because rainfall improved significantly."
    sanitized = result_grounding_service.sanitize_unsupported_explanations(
        generated_answer=hallucinated_text,
        retrieved_columns=["NetWeight", "Season"],
    )
    assert_test(
        "because rainfall improved" not in sanitized,
        "Unsupported causal explanation stripped when rainfall was not in retrieved dataset",
        f"Sanitized: {sanitized}"
    )

    # =========================================================================
    # SUITE 10: Performance & Latency Benchmark
    # =========================================================================
    print("\n--- SUITE 10: Latency & Speed Benchmark ---")
    test_queries = [
        "What is the capital of India?",
        "Show employee salary",
        "Show cane crushing for 2030",
        "Show cane crushing for 2025",
        "2025 division wise yield",
    ]
    timings = []
    for q in test_queries:
        t0 = time.time()
        res = pre_llm_governance_service.evaluate(q)
        t_ms = (time.time() - t0) * 1000
        timings.append(t_ms)
        print(f"  Query: '{q[:32]}...' -> {res['scope']:<20} | Time: {t_ms:.2f} ms")

    avg_latency = sum(timings) / len(timings)
    assert_test(
        avg_latency < 20.0,
        f"Pre-LLM Gate Average Decision Latency: {avg_latency:.2f} ms (< 20 ms)",
        "Zero LLM invocations for out-of-domain/unsupported/no-data queries"
    )

    # =========================================================================
    # SUMMARY REPORT
    # =========================================================================
    print("\n" + "=" * 80)
    print(f"TEST RUN COMPLETED: {total_tests} Tests")
    print(f"  Passed : {passed_tests}")
    print(f"  Failed : {failed_tests}")
    print(f"  Skipped: 0")
    print(f"  Success Rate: {passed_tests / total_tests * 100:.1f}%")
    print("=" * 80)

    return failed_tests == 0


if __name__ == "__main__":
    success = run_tests()
    sys.exit(0 if success else 1)
