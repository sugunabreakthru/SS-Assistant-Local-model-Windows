r"""
Test script for complex multi-metric question understanding.
Verifies that complex questions are routed to LLM SQL generation
and produce appropriate multi-column SQL (not simple SUM(NetWeight)).

Run from the backend directory:
    .venv\Scripts\python.exe test_complex_questions.py
"""

import sys
import re
import os

# ---------------------------------------------------------------------------
# Bootstrap – same path setup as tests use
# ---------------------------------------------------------------------------
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from main import orchestrator  # noqa: E402  (must come after sys.path insert)

# ---------------------------------------------------------------------------
# Test cases: (label, question, must_contain_sql_patterns, must_NOT_be_simple)
# ---------------------------------------------------------------------------
TESTS = [
    {
        "id": "Q1",
        "label": "Registered vs Unregistered split",
        "question": "Give the CANE Supplied for crushing - Registered and Un-registered for the Year ending 2026",
        # Should use plottype grouping – not a bare SUM(NetWeight) with no GROUP BY
        "must_contain": ["plottype", "GROUP BY"],
        "must_not_be_simple": True,
    },
    {
        "id": "Q2",
        "label": "Small-Medium-Large Ryot categories",
        "question": "Give the split up of in Nos.Small- Medium-Large Ryots - Cane extent and Cane Supplied - with the average Yield.-",
        "must_contain": ["CASE", "2.5"],        # size-band CASE WHEN
        "must_not_be_simple": True,
    },
    {
        "id": "Q5",
        "label": "Age of cane slabs in balance area",
        "question": "What is the age of CANE slabs in the Balance area for Unit-1?",
        "must_contain": ["DATEDIFF", "AgeSlab"],
        "must_not_be_simple": True,
    },
    {
        "id": "Q10",
        "label": "Sectionwise multi-metric FY 3 units",
        "question": "Get me the sectionwise figures for the FY - Cane Supplied-extent-avg Yield - for all 3 units",
        "must_contain": ["Section", "Extent"],
        "must_not_be_simple": True,
    },
    {
        "id": "Q11",
        "label": "On-off farming pattern",
        "question": "List ryots who have not farmed continously - who farmed on and off",
        "must_contain": ["RyotM_UID"],
        "must_not_be_simple": True,
    },
    {
        "id": "Q12",
        "label": "Consistently high yield farmers",
        "question": "List out Ryots who gave consistently high Yields more than 40T/acre",
        "must_contain": ["FarmerNo"],
        "must_not_be_simple": True,
    },
    {
        "id": "Q13",
        "label": "Top 3 variety ranking 2010-2026",
        "question": "List the top 3 variety that was planted from 2010 to 2026",
        "must_contain": ["varietyname", "TOP 3"],
        "must_not_be_simple": True,
    },
    {
        "id": "Q14",
        "label": "Past 5 years multi-metric 3 units",
        "question": "Show past 5 years FY Cane Supplied, Extent and the Yield of 3 Units",
        "must_contain": ["Extent", "Yield"],
        "must_not_be_simple": True,
    },
]

PASS = "✅ PASS"
FAIL = "❌ FAIL"
SKIP = "⚠️  SKIP"


def check(result: dict, test: dict) -> tuple[bool, str]:
    """
    Inspect the orchestrator result dict and decide pass/fail.
    Returns (passed: bool, detail: str).
    """
    sql = (result.get("sql") or "").upper()
    answer = result.get("answer") or result.get("response") or ""
    error = result.get("error") or result.get("validation_error") or ""

    if error and "Validation Failed" in str(error):
        return False, f"SQL Validation Failed – {error[:200]}"

    if not sql or sql.strip() in ("", "NONE"):
        return False, f"No SQL generated. Answer snippet: {str(answer)[:200]}"

    # Check it's NOT a plain single-table aggregation with no group-by split
    if test.get("must_not_be_simple"):
        # A "simple" query looks like SELECT SUM(...) FROM dbo.mis_cms_weighment WHERE ... (no GROUP BY or trivial one)
        is_just_sum = bool(
            re.search(r"SELECT\s+ROUND\s*\(\s*SUM\s*\(\s*W?\.?NETWEIGHT\s*\)", sql)
            and not re.search(r"GROUP\s+BY\s+\w+.*\w+", sql)
        )
        if is_just_sum:
            return False, f"Got oversimplified SUM(NetWeight) with no meaningful GROUP BY. SQL: {sql[:300]}"

    # Check required SQL patterns
    missing = [p for p in test.get("must_contain", []) if p.upper() not in sql]
    if missing:
        return False, f"SQL missing expected patterns {missing}. SQL start: {sql[:300]}"

    return True, sql[:250]


def run():
    print("\n" + "=" * 70)
    print(" SAKTHI SUGARS — Complex Question Understanding Test Suite")
    print("=" * 70)

    passed = 0
    failed = 0

    for test in TESTS:
        print(f"\n[{test['id']}] {test['label']}")
        print(f"  Q: {test['question']}")
        try:
            result = orchestrator.process_question(test["question"])
            ok, detail = check(result, test)
            if ok:
                print(f"  {PASS}")
                print(f"  SQL snippet: {detail}")
                passed += 1
            else:
                print(f"  {FAIL}: {detail}")
                failed += 1
        except Exception as exc:
            print(f"  {SKIP}: Exception – {exc}")
            failed += 1

    print("\n" + "=" * 70)
    print(f" Results: {passed} passed / {failed} failed out of {len(TESTS)} tests")
    print("=" * 70 + "\n")
    return failed == 0


if __name__ == "__main__":
    success = run()
    sys.exit(0 if success else 1)
