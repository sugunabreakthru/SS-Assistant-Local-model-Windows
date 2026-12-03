import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import create_db_engine
from sqlalchemy import text
from services.question_analysis import question_analysis_service
from history.conversation_state import ConversationState

engine = create_db_engine()

# Simulated state object
state = ConversationState(conversation_id="test_conversation")

seq_questions = [
    "Give month-wise cane crushed.",
    "Give total cane crushed for Unit 1.",
    "What is the balance area for Unit 1 on 15 November 2026?",
    "Give division-wise cane crushed for November.",
    "Give daily cane crushed.",
    "Give total registered farmers for Unit 2.",
    "Give the same month-wise.",
    "Now show Unit 3."
]

print("=== TESTING SEQUENTIAL CONVERSATION FLOW ===")
for i, q in enumerate(seq_questions, 1):
    analysis = question_analysis_service.analyze(q, conversation_state=state)
    # Update state.last_analysis
    state.last_analysis = analysis.to_dict()
    state.last_question = q
    state.active_filters = dict(analysis.filters)
    
    print(f"\n[{i}] Question: '{q}'")
    print(f"    Is Follow-up: {analysis.is_followup} ({analysis.followup_type})")
    print(f"    Contextualized: '{analysis.contextualized_question}'")
    print(f"    Metric: {analysis.metric}, Agg: {analysis.aggregation}, GroupBy: {analysis.group_by}")
    print(f"    Filters: {analysis.filters}")
    print(f"    SQL:\n{analysis.sql_template}")
    
    with engine.connect() as conn:
        res = conn.execute(text(analysis.sql_template))
        rows = [dict(r._mapping) for r in res.fetchmany(3)]
        print(f"    Sample DB Result ({len(rows)} rows): {rows}")
