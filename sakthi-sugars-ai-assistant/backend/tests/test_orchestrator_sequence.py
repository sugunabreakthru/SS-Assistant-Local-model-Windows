"""
Comprehensive End-to-End Verification Test for Sakthi Sugars AI Assistant.
Tests the 8 target questions individually and in sequential conversation flow.
"""

import sys
import os
import json

backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, backend_dir)

from main import orchestrator

def print_result(idx, q, res):
    print(f"\n{'='*75}")
    print(f"[{idx}] QUESTION: {q}")
    print(f"{'='*75}")
    print(f"Status: {res.get('status')} | Success: {res.get('success')}")
    print(f"Intent: {res.get('intent')}")
    print(f"Contextualized Question: {res.get('contextualized_question')}")
    
    qa = res.get("question_analysis") or (res.get("diagnostics") or {}).get("question_analysis") or {}
    print(f"Question Analysis:")
    print(f"  - Metric: {qa.get('metric')}")
    print(f"  - Aggregation: {qa.get('aggregation')}")
    print(f"  - Group By: {qa.get('group_by')}")
    print(f"  - Filters: {qa.get('filters')}")
    print(f"  - Requested Output: {qa.get('requested_output')}")
    print(f"  - Is Follow-up: {qa.get('is_followup')} ({qa.get('followup_type')})")
    
    print(f"Generated SQL:\n{res.get('sql')}")
    rows = res.get("data") or []
    print(f"Row Count: {len(rows)}")
    if rows:
        print(f"Sample Data (First 2 rows): {rows[:2]}")
    print(f"Answer:\n{res.get('answer')[:300]}...")


def test_sequential_flow():
    print("\n" + "#"*75)
    print("TEST SUITE 1: 8 TARGET QUESTIONS IN SEQUENTIAL CONVERSATION")
    print("#"*75)
    
    session_id = "test_seq_session_101"
    questions = [
        "Give month-wise cane crushed.",
        "Give total cane crushed for Unit 1.",
        "What is the balance area for Unit 1 on 15 November 2026?",
        "Give division-wise cane crushed for November.",
        "Give daily cane crushed.",
        "Give total registered farmers for Unit 2.",
        "Give the same month-wise.",
        "Now show Unit 3."
    ]
    
    for i, q in enumerate(questions, 1):
        res = orchestrator.process_question(q, conversation_id=session_id)
        print_result(i, q, res)
        
        # Assertions
        assert res.get("status") == "success", f"Q{i} failed with status {res.get('status')}"
        assert res.get("sql"), f"Q{i} missing SQL"
        assert len(res.get("data", [])) > 0, f"Q{i} returned 0 rows"
        
        if i == 1:
            # Month-wise cane crushed
            qa = res.get("question_analysis", {})
            assert "month" in qa.get("group_by", []), "Q1 must have 'month' in group_by"
            assert "GROUP BY" in res["sql"].upper(), "Q1 SQL must contain GROUP BY"
            assert len(res["data"]) > 1, "Q1 must return multiple monthly rows"
        elif i == 2:
            # Total for Unit 1
            qa = res.get("question_analysis", {})
            assert qa.get("filters", {}).get("unit") == "SNR", "Q2 must filter to Unit 1 (SNR)"
            assert "SNR" in res["sql"], "Q2 SQL must filter Location_cd = 'SNR'"
            assert len(res["data"]) == 1, "Q2 must return exactly 1 total row"
        elif i == 3:
            # Balance area for Unit 1 on 15 November 2026
            qa = res.get("question_analysis", {})
            assert qa.get("filters", {}).get("unit") == "SNR", "Q3 must filter to Unit 1 (SNR)"
            assert qa.get("filters", {}).get("date") == "2026-11-15", "Q3 must filter date 2026-11-15"
            assert "2026-11-15" in res["sql"], "Q3 SQL must filter 2026-11-15"
        elif i == 4:
            # Division-wise cane crushed for November
            qa = res.get("question_analysis", {})
            assert "division" in qa.get("group_by", []), "Q4 must group by division"
            assert qa.get("filters", {}).get("month") == 11, "Q4 must filter month 11"
            assert "date" not in qa.get("filters", {}), "Q4 must NOT inherit date from Q3"
            assert len(res["data"]) > 1, "Q4 must return multiple division rows"
        elif i == 5:
            # Daily cane crushed
            qa = res.get("question_analysis", {})
            assert "date" in qa.get("group_by", []), "Q5 must group by date"
            assert "month" not in qa.get("filters", {}), "Q5 must NOT inherit month from Q4"
            assert len(res["data"]) > 1, "Q5 must return multiple daily rows"
        elif i == 6:
            # Registered farmers for Unit 2
            qa = res.get("question_analysis", {})
            assert qa.get("metric") == "registered_farmers", "Q6 must detect registered_farmers"
            assert qa.get("filters", {}).get("unit") == "SGA", "Q6 must filter Unit 2 (SGA)"
            assert len(res["data"]) == 1, "Q6 must return 1 total row"
        elif i == 7:
            # Give the same month-wise
            qa = res.get("question_analysis", {})
            assert qa.get("is_followup") is True, "Q7 must be detected as follow-up"
            assert qa.get("metric") == "registered_farmers", "Q7 must inherit registered_farmers"
            assert qa.get("filters", {}).get("unit") == "SGA", "Q7 must inherit Unit 2 (SGA)"
            assert "month" in qa.get("group_by", []), "Q7 must add month group_by"
            assert "GROUP BY" in res["sql"].upper(), "Q7 SQL must contain GROUP BY"
            assert len(res["data"]) > 1, "Q7 must return multiple monthly rows"
        elif i == 8:
            # Now show Unit 3
            qa = res.get("question_analysis", {})
            assert qa.get("is_followup") is True, "Q8 must be detected as follow-up"
            assert qa.get("metric") == "registered_farmers", "Q8 must inherit registered_farmers"
            assert qa.get("filters", {}).get("unit") == "MOD", "Q8 must switch to Unit 3 (MOD)"
            assert "month" in qa.get("group_by", []), "Q8 must maintain month group_by"
            assert "MOD" in res["sql"], "Q8 SQL must filter Unit 3 (MOD)"
            assert len(res["data"]) > 1, "Q8 must return multiple monthly rows"

    print("\n" + "="*75)
    print("ALL 8 SEQUENTIAL TEST CASES PASSED SUCCESSFULLY!")
    print("="*75)


def test_individual_questions():
    print("\n" + "#"*75)
    print("TEST SUITE 2: INDIVIDUAL STANDALONE QUESTIONS (ISOLATED SESSIONS)")
    print("#"*75)
    
    individual_cases = [
        ("Give month-wise cane crushed.", lambda res: "month" in res.get("question_analysis", {}).get("group_by", []) and len(res.get("data", [])) > 1),
        ("Give total cane crushed for Unit 1.", lambda res: res.get("question_analysis", {}).get("filters", {}).get("unit") == "SNR" and len(res.get("data", [])) == 1),
        ("What is the balance area for Unit 1 on 15 November 2026?", lambda res: "2026-11-15" in res.get("sql", "") and res.get("question_analysis", {}).get("filters", {}).get("unit") == "SNR"),
        ("Give division-wise cane crushed for November.", lambda res: "division" in res.get("question_analysis", {}).get("group_by", []) and res.get("question_analysis", {}).get("filters", {}).get("month") == 11),
        ("Give daily cane crushed.", lambda res: "date" in res.get("question_analysis", {}).get("group_by", []) and len(res.get("data", [])) > 1),
        ("Give total registered farmers for Unit 2.", lambda res: res.get("question_analysis", {}).get("filters", {}).get("unit") == "SGA" and len(res.get("data", [])) == 1),
    ]
    
    for i, (q, verifier) in enumerate(individual_cases, 1):
        isolated_session = f"isolated_test_{i}_{os.getpid()}"
        res = orchestrator.process_question(q, conversation_id=isolated_session)
        print_result(i, q, res)
        assert res.get("status") == "success"
        assert verifier(res), f"Verification failed for individual question: {q}"
        print(f"Verified standalone question {i} successfully!")

    print("\n" + "="*75)
    print("ALL INDIVIDUAL TEST CASES PASSED SUCCESSFULLY!")
    print("="*75)


if __name__ == "__main__":
    test_sequential_flow()
    test_individual_questions()
