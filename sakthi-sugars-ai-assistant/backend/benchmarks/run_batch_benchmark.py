import sys
import json
import time
import os
import re

# Ensure path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from main import orchestrator

def clean_sql(sql_str):
    if not sql_str:
        return "None"
    return re.sub(r'\s+', ' ', str(sql_str)).strip()

def run_benchmark(start_idx=0, end_idx=None, delay_between=0.2, force_rerun=False):
    with open('qp_questions.json', 'r', encoding='utf-8') as f:
        questions = json.load(f)
    
    if end_idx is None:
        end_idx = len(questions)
    
    target_questions = questions[start_idx:end_idx]
    results_file = 'qp_benchmark_results.json'
    
    # Load existing results if resuming
    existing_results = {}
    if os.path.exists(results_file):
        try:
            with open(results_file, 'r', encoding='utf-8') as f:
                saved = json.load(f)
                for item in saved:
                    existing_results[item['index']] = item
        except Exception:
            pass

    print(f"Starting benchmark for {len(target_questions)} questions (Target: {start_idx+1} to {end_idx}, Total in file: {len(questions)})...", flush=True)
    
    for q_item in target_questions:
        idx = q_item['index']
        q_text = q_item['question']
        sheet = q_item.get('sheet', '')
        remarks = q_item.get('remarks', '')
        
        if not force_rerun and idx in existing_results:
            curr = existing_results[idx]
            if curr.get('status') not in ['unknown', 'Exception']:
                print(f"Skipping already completed [{idx}/{len(questions)}]: '{q_text[:40]}...' ({curr.get('status')})", flush=True)
                continue

        print(f"\n--- [{idx}/{len(questions)}] Testing: '{q_text}' [{sheet}] ---", flush=True)
        t0 = time.time()
        
        status = "unknown"
        sql_query = "None"
        row_count = 0
        answer_text = ""
        error_msg = ""
        intent = ""
        domain = ""
        timings = {}
        
        try:
            res = orchestrator.process_question(q_text)
            elapsed_ms = int((time.time() - t0) * 1000)
            
            raw_status = res.get('status', 'unknown')
            sql_query = clean_sql(res.get('sql'))
            row_count = res.get('row_count', 0)
            timings = res.get('timings', {})
            total_time_ms = timings.get('total_ms', elapsed_ms)
            intent = res.get('intent', '')
            
            # Extract answer
            ans = res.get('answer', '')
            if isinstance(ans, dict):
                answer_text = ans.get('summary', str(ans))
            else:
                answer_text = str(ans)
            
            # Map clean status
            if raw_status == 'success' and sql_query != 'None':
                answered_status = "Answered"
            elif raw_status == 'clarification_needed':
                answered_status = "Clarification Needed"
            elif raw_status in ['no_data', 'empty_result']:
                answered_status = "No Data"
            elif raw_status in ['out_of_domain', 'out_of_scope', 'unsupported']:
                answered_status = "Out of Scope"
            elif raw_status in ['validation_failed', 'sql_error']:
                answered_status = "Validation Failed"
            elif raw_status == 'error':
                answered_status = "Error"
            else:
                answered_status = raw_status.capitalize()
                
        except Exception as e:
            elapsed_ms = int((time.time() - t0) * 1000)
            total_time_ms = elapsed_ms
            answered_status = "Exception"
            error_msg = str(e)
            print(f"ERROR: {e}", flush=True)
            
        record = {
            'index': idx,
            'sheet': sheet,
            'question': q_text,
            'client_remarks': remarks,
            'status': answered_status,
            'intent': intent,
            'total_time_ms': total_time_ms,
            'row_count': row_count,
            'sql': sql_query,
            'answer_preview': answer_text[:250] if answer_text else error_msg[:250],
            'full_answer': answer_text,
            'error': error_msg
        }
        
        existing_results[idx] = record
        
        # Save after every question
        with open(results_file, 'w', encoding='utf-8') as f:
            json.dump(list(existing_results.values()), f, indent=2, ensure_ascii=False)
            
        print(f"Result: {answered_status} | Time: {total_time_ms}ms | Rows: {row_count} | SQL: {sql_query[:70]}...", flush=True)
        if delay_between > 0:
            time.sleep(delay_between)

    print("\nBenchmark run completed. Generating report...", flush=True)
    generate_markdown_report(results_file, len(questions))

def generate_markdown_report(results_file, total_questions_count):
    if not os.path.exists(results_file):
        print(f"No results file {results_file} found.")
        return
        
    with open(results_file, 'r', encoding='utf-8') as f:
        results = json.load(f)
        
    results.sort(key=lambda x: x['index'])
    
    answered = sum(1 for r in results if r['status'] == 'Answered')
    clarification = sum(1 for r in results if r['status'] == 'Clarification Needed')
    no_data = sum(1 for r in results if r['status'] == 'No Data')
    out_of_scope = sum(1 for r in results if r['status'] == 'Out of Scope')
    failed = sum(1 for r in results if r['status'] in ['Validation Failed', 'Error', 'Exception'])
    
    md = []
    md.append("# Sakthi Sugars AI Assistant — Benchmark Evaluation Report")
    md.append(f"\n**Test Dataset:** `QP_Booklet.xlsx` (Total Questions: {len(results)} evaluated of {total_questions_count})")
    md.append(f"\n### Executive Summary Statistics")
    md.append(f"| Category | Count | Percentage |")
    md.append(f"|---|---:|---:|")
    md.append(f"| **Answered (SQL Generated & Data Returned)** | **{answered}** | **{answered/len(results)*100:.1f}%** |")
    md.append(f"| **Clarification Needed (Disambiguation)** | **{clarification}** | **{clarification/len(results)*100:.1f}%** |")
    md.append(f"| **No Data (Empty DB Result)** | **{no_data}** | **{no_data/len(results)*100:.1f}%** |")
    md.append(f"| **Out of Scope (Genuine Non-Business/Unmapped)** | **{out_of_scope}** | **{out_of_scope/len(results)*100:.1f}%** |")
    md.append(f"| **Validation Failed / Error** | **{failed}** | **{failed/len(results)*100:.1f}%** |")
    md.append(f"| **Total Evaluated** | **{len(results)}** | **100.0%** |")
    
    md.append("\n---\n")
    md.append("### Detailed Question Evaluation Table\n")
    md.append("| # | Sheet | Question | Status | Time (ms) | Rows | SQL Query | Summary / Remarks |")
    md.append("|---|---|---|---|---:|---:|---|---|")
    
    for r in results:
        idx = r['index']
        sheet = r.get('sheet', '')
        q = r['question'].replace('|', '\\|')
        st = r['status']
        t = r['total_time_ms']
        rc = r.get('row_count', 0)
        sql = r.get('sql', 'None').replace('|', '\\|')
        if len(sql) > 120:
            sql = f"`{sql[:115]}...`"
        elif sql != 'None':
            sql = f"`{sql}`"
            
        rem = r.get('client_remarks', '')
        ans_prev = r.get('answer_preview', '').replace('\n', ' ').replace('|', '\\|')
        if len(ans_prev) > 150:
            ans_prev = ans_prev[:145] + "..."
            
        notes = []
        if rem:
            notes.append(f"**Client Note:** {rem}")
        if ans_prev:
            notes.append(f"**Output:** {ans_prev}")
        note_str = "<br>".join(notes) if notes else "-"
        
        md.append(f"| {idx} | {sheet} | {q} | **{st}** | {t} | {rc} | {sql} | {note_str} |")
        
    report_content = "\n".join(md)
    with open('qp_benchmark_report.md', 'w', encoding='utf-8') as f:
        f.write(report_content)
        
    print(f"Report written to qp_benchmark_report.md successfully.")

if __name__ == '__main__':
    start = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    end = int(sys.argv[2]) if len(sys.argv) > 2 else 70
    run_benchmark(start, end)
