"""
Verification Auto-Recorder Hook for Sakthi Sugars AI Assistant
==============================================================
Whenever a question is asked by the user via the AI assistant (API or UI),
this hook automatically logs and updates 'verification document_qwen_3.5_9b.xlsx'
on the Desktop & Workspace with:
1. System generated SQL query
2. Status (success, error, clarification_needed, validation_failed, execution_failed)
3. Latency time (Total + Process Latency Breakdown across all stages)
4. Date & time log when the question was asked (Time Asked + Remarks)
5. System generated answer (Clean Executive Summary + Data Summary)

Runs asynchronously in a serialized background thread so user requests are never blocked.
"""

import os
import re
import time
import logging
import threading
from pathlib import Path
from typing import Any, Optional
from difflib import SequenceMatcher

import shutil

logger = logging.getLogger("verification_recorder")

VERIF_FILE_NAME = (
    os.getenv("VERIFICATION_DOCUMENT_NAME")
    or "verification document_qwen_3.5_9b.xlsx"
).strip().strip('"').strip("'")

MODEL_NAME = (
    os.getenv("OPENAI_MODEL")
    or "qwen3.5:9B"
).strip().strip('"').strip("'")

_BASE_DIR = Path(__file__).resolve().parent
_WORKSPACE_DIR = next(
    (p for p in Path(__file__).resolve().parents if (p / "backend").is_dir() and (p / "frontend").is_dir()),
    _BASE_DIR.parent.parent,
)
_CUSTOM_DIR = os.getenv("VERIFICATION_OUTPUT_DIR")

DESKTOP_PATH = (Path(_CUSTOM_DIR) if _CUSTOM_DIR else (Path.home() / "Desktop")) / VERIF_FILE_NAME
WORKSPACE_PATH = _WORKSPACE_DIR / VERIF_FILE_NAME
DOCS_PATH = Path.home() / "Documents" / "sakthi-sugars-ai-assistant" / VERIF_FILE_NAME
DOCS_VERIF_PATH = _WORKSPACE_DIR / "docs" / "verification" / VERIF_FILE_NAME
FALLBACK_TEMPLATE = (
    DOCS_VERIF_PATH
    if DOCS_VERIF_PATH.exists()
    else (
        WORKSPACE_PATH
        if WORKSPACE_PATH.exists()
        else DESKTOP_PATH
    )
)

# Serialize workbook writes across threads to prevent Excel file races
_FILE_WRITE_LOCK = threading.Lock()

# Ordered human-readable stage labels for process latency breakdown
_STAGE_LABELS = [
    ("understanding_ms", "Understanding"),
    ("schema_retrieval_ms", "Schema & KB"),
    ("sql_generation_ms", "SQL Generation"),
    ("sql_validation_ms", "SQL Validation"),
    ("sql_execution_ms", "SQL Execution"),
    ("answer_generation_ms", "Answer Generation"),
    ("visualization_ms", "Visualization"),
    ("history_save_ms", "History Save"),
    ("title_generation_ms", "Title Generation"),
    ("voice_transcription_ms", "Voice Transcription"),
    ("voice_normalization_ms", "Voice Normalization"),
]


def _normalize(t: Optional[str]) -> str:
    if not t:
        return ""
    s = str(t).strip().lower()
    s = re.sub(r"\bunit[\s\-]*([1-4])\b", r"unit \1", s)
    s = re.sub(r"\b(division|section|unit|village|variety|month|year|season)[\s\-]*wise\b", r"\1wise", s)
    for wrong, right in [
        ("registred", "registered"),
        ("campare", "compare"),
        ("acheivement", "achievement"),
        ("toal", "total"),
        ("plantig", "planting"),
        ("vechical", "vehicle"),
        ("vechicals", "vehicles"),
        ("crusing", "crushing"),
    ]:
        s = s.replace(wrong, right)
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _clean_answer(text: Optional[str]) -> str:
    if not text:
        return ""
    t = str(text)
    t = re.sub(r"Based on Sakthi Sugars DB and verified by Sakthi:?\s*", "", t, flags=re.IGNORECASE)
    t = re.sub(r"Based on Sakthi Sugars database records:?\s*", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\[Verified by Sakthi\]\s*", "", t, flags=re.IGNORECASE)
    t = re.sub(r"verified by sakthi sugars db:?\s*", "", t, flags=re.IGNORECASE)
    return t.strip()


def _format_ms(ms: float) -> str:
    ms_int = int(round(float(ms or 0)))
    return f"{ms_int / 1000.0:.2f}s ({ms_int}ms)"


def format_latency_breakdown(
    total_ms: float,
    timings: Optional[dict[str, Any]] = None,
) -> str:
    """
    Build a readable multi-line process latency breakdown covering all pipeline stages.
    """
    t_dict = timings if isinstance(timings, dict) else {}
    effective_total = t_dict.get("total_ms", total_ms)
    if not effective_total and total_ms:
        effective_total = total_ms

    lines = [f"Total: {_format_ms(effective_total)}"]
    seen_keys = {"total_ms"}

    for key, label in _STAGE_LABELS:
        if key in t_dict and t_dict[key] is not None:
            lines.append(f"{label}: {_format_ms(t_dict[key])}")
            seen_keys.add(key)

    # Include any extra custom timing stages if present
    for key, val in t_dict.items():
        if key not in seen_keys and val is not None:
            nice_label = key.replace("_ms", "").replace("_", " ").title()
            lines.append(f"{nice_label}: {_format_ms(val)}")

    return "\n".join(lines)


def _is_match(cell_norm: str, norm_q: str) -> bool:
    if not cell_norm or not norm_q or len(cell_norm) < 4 or len(norm_q) < 4:
        return False
    if cell_norm == norm_q:
        return True

    # 1. Units MUST match (e.g. unit 1, unit 2, unit 4)
    u1 = re.findall(r"unit\s*[1234]", cell_norm)
    u2 = re.findall(r"unit\s*[1234]", norm_q)
    if u1 != u2:
        return False

    # 2. Holding sizes MUST match (large vs small vs medium)
    for size in ["large", "small", "medium"]:
        if (size in cell_norm) != (size in norm_q):
            return False

    # 3. Negations / Drip polarity MUST match (without / no drip vs with / have drip)
    neg_words = ["without", "no drip", "not have", "have no", "do not"]
    has_neg1 = any(w in cell_norm for w in neg_words)
    has_neg2 = any(w in norm_q for w in neg_words)
    if has_neg1 != has_neg2:
        return False

    # 4. Specific seasons/years MUST match (e.g. 2025 vs 2026 vs 2024)
    y1 = set(re.findall(r"\b20\d\d\b", cell_norm))
    y2 = set(re.findall(r"\b20\d\d\b", norm_q))
    if y1 != y2:
        return False

    # Similarity check
    return SequenceMatcher(None, cell_norm, norm_q).ratio() >= 0.94


def _ensure_breakdown_column(ws, header_font, header_fill, thin_border) -> int:
    """
    Ensure the 'Process Latency Breakdown' column exists on the worksheet.
    Returns its 1-based column index.
    """
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter

    for c in range(1, ws.max_column + 1):
        val = ws.cell(1, c).value
        if val and "latency breakdown" in str(val).strip().lower():
            return c

    new_col = ws.max_column + 1
    hdr = ws.cell(1, new_col)
    hdr.value = "Process Latency Breakdown"
    hdr.font = header_font
    hdr.fill = header_fill
    hdr.border = thin_border
    hdr.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.column_dimensions[get_column_letter(new_col)].width = 44
    return new_col


def _update_file(
    file_path: Path,
    question: str,
    sql: Optional[str],
    status: str,
    latency_str: str,
    breakdown_str: str,
    asked_at: str,
    completed_at: str,
    answer: Optional[str] = None,
) -> bool:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    if not file_path.exists():
        # Only copy if the parent directory already exists (avoid creating stray folders)
        if file_path.parent.exists() and FALLBACK_TEMPLATE.exists():
            try:
                shutil.copyfile(FALLBACK_TEMPLATE, file_path)
            except Exception as e:
                logger.warning(f"Could not copy fallback template to {file_path}: {e}")
                return False
        else:
            return False

    HEADER_FONT = Font(name="Segoe UI", size=10, bold=True, color="1E293B")
    HEADER_FILL = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
    SQL_FONT = Font(name="Consolas", size=9, color="0F172A")
    BREAKDOWN_FONT = Font(name="Consolas", size=8.5, color="0F172A")
    CELL_FONT = Font(name="Segoe UI", size=9.5, color="1E293B")
    STATUS_SUCCESS_FILL = PatternFill(start_color="E6F4EA", end_color="E6F4EA", fill_type="solid")
    STATUS_ERROR_FILL = PatternFill(start_color="FCE8E6", end_color="FCE8E6", fill_type="solid")
    STATUS_CLARIF_FILL = PatternFill(start_color="FEF7E0", end_color="FEF7E0", fill_type="solid")
    THIN_BORDER = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    clean_ans = _clean_answer(answer)
    norm_q = _normalize(question)
    wb = openpyxl.load_workbook(file_path)

    # Ensure every sheet has the Process Latency Breakdown column
    for sname in wb.sheetnames:
        _ensure_breakdown_column(wb[sname], HEADER_FONT, HEADER_FILL, THIN_BORDER)

    matched = False
    remarks_text = f"Model: {MODEL_NAME} | Asked: {asked_at} | Completed: {completed_at}"

    # 1. Search existing sheets (Q1, Q2, User Questions) for matching question
    for sname in wb.sheetnames:
        ws = wb[sname]
        headers = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]

        def get_col(name: str, exclude: Optional[str] = None):
            for idx, h in enumerate(headers, 1):
                if not h:
                    continue
                hl = str(h).strip().lower()
                if exclude and exclude.lower() in hl:
                    continue
                if name.lower() in hl:
                    return idx
            return None

        q_col = get_col("question")
        sql_col = get_col("system generated query")
        ans_col = get_col("system generated answer")
        status_col = get_col("status")
        lat_col = get_col("latency", exclude="breakdown")
        brk_col = get_col("latency breakdown")
        time_col = get_col("time asked") or get_col("timestamp")
        rem_col = get_col("remarks")

        if not q_col:
            continue

        for r in range(2, ws.max_row + 1):
            cell_q = ws.cell(r, q_col).value
            if not cell_q or not str(cell_q).strip():
                continue

            cell_norm = _normalize(cell_q)
            if _is_match(cell_norm, norm_q):
                # 1. Update System Generated SQL Query (always overwrite stale SQL)
                if sql_col:
                    c_sql = ws.cell(r, sql_col)
                    c_sql.value = sql.strip() if (sql and str(sql).strip()) else "N/A"
                    c_sql.font = SQL_FONT
                    c_sql.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

                # Update System Generated Answer
                if ans_col and clean_ans:
                    c_ans = ws.cell(r, ans_col)
                    c_ans.value = clean_ans
                    c_ans.font = CELL_FONT
                    c_ans.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

                # 2. Update Status
                if status_col:
                    c_st = ws.cell(r, status_col)
                    c_st.value = status
                    c_st.font = CELL_FONT
                    c_st.alignment = Alignment(horizontal="center", vertical="center")
                    if str(status).lower() == "success":
                        c_st.fill = STATUS_SUCCESS_FILL
                    elif str(status).lower() in ["execution_failed", "error", "validation_failed"]:
                        c_st.fill = STATUS_ERROR_FILL
                    elif str(status).lower() == "clarification_needed":
                        c_st.fill = STATUS_CLARIF_FILL

                # 3. Update Total Latency & Process Latency Breakdown
                if lat_col:
                    c_lat = ws.cell(r, lat_col)
                    c_lat.value = latency_str
                    c_lat.font = CELL_FONT
                    c_lat.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

                if brk_col:
                    c_brk = ws.cell(r, brk_col)
                    c_brk.value = breakdown_str
                    c_brk.font = BREAKDOWN_FONT
                    c_brk.border = THIN_BORDER
                    c_brk.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

                # 4. Update Time Asked (exact date & time when the question was asked)
                if time_col:
                    c_time = ws.cell(r, time_col)
                    c_time.value = asked_at
                    c_time.font = CELL_FONT
                    c_time.alignment = Alignment(horizontal="center", vertical="center")

                # Update Remarks with model + asked/completed timestamps
                if rem_col:
                    c_rem = ws.cell(r, rem_col)
                    c_rem.value = remarks_text
                    c_rem.font = CELL_FONT
                    c_rem.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

                matched = True
                break

        if matched:
            break

    # 2. If NOT matched, append new question row to 'User Questions' sheet ONLY (prevents cross-sheet duplication)
    if not matched:
        if "User Questions" in wb.sheetnames:
            sheets_to_append = [wb["User Questions"]]
        else:
            sheets_to_append = [wb[wb.sheetnames[0]]]

        for target_ws in sheets_to_append:
            q_col_idx = 2
            for c in range(1, target_ws.max_column + 1):
                h = target_ws.cell(1, c).value
                if h and "question" in str(h).lower():
                    q_col_idx = c
                    break

            new_r = 2
            while target_ws.cell(new_r, q_col_idx).value is not None and str(target_ws.cell(new_r, q_col_idx).value).strip() != "":
                new_r += 1

            headers = [target_ws.cell(1, c).value for c in range(1, target_ws.max_column + 1)]

            for col_idx, h in enumerate(headers, 1):
                cell = target_ws.cell(new_r, col_idx)
                cell.font = CELL_FONT
                cell.border = THIN_BORDER
                h_lower = str(h).strip().lower() if h else ""

                if h_lower == "#":
                    cell.value = new_r - 1
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif "question" in h_lower:
                    cell.value = question
                    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
                elif "generated answer" in h_lower or "answer" in h_lower:
                    cell.value = clean_ans or "N/A"
                    cell.font = CELL_FONT
                    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
                elif "system generated" in h_lower:
                    cell.value = sql.strip() if (sql and str(sql).strip()) else "N/A"
                    cell.font = SQL_FONT
                    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
                elif "status" in h_lower:
                    cell.value = status
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                    if str(status).lower() == "success":
                        cell.fill = STATUS_SUCCESS_FILL
                    elif str(status).lower() in ["execution_failed", "error", "validation_failed"]:
                        cell.fill = STATUS_ERROR_FILL
                    elif str(status).lower() == "clarification_needed":
                        cell.fill = STATUS_CLARIF_FILL
                elif "latency breakdown" in h_lower:
                    cell.value = breakdown_str
                    cell.font = BREAKDOWN_FONT
                    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
                elif "latency" in h_lower:
                    cell.value = latency_str
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                elif "time asked" in h_lower or "timestamp" in h_lower:
                    cell.value = asked_at
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif "remarks" in h_lower:
                    cell.value = remarks_text
                    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

    try:
        wb.save(file_path)
        logger.info(f"[Auto-Recorder] Recorded in '{file_path.name}' -> {question[:45]}...")
        # Auto-update HTML preview & CSVs if export_views is available
        try:
            import sys
            root_s = str(_WORKSPACE_DIR)
            if root_s not in sys.path:
                sys.path.insert(0, root_s)
            from export_views import export_views
            export_views(str(file_path))
        except Exception:
            pass
        return True
    except PermissionError:
        # If open in Excel, write to updated copy
        alt_path = file_path.with_name(f"{file_path.stem}_updated{file_path.suffix}")
        try:
            wb.save(alt_path)
            logger.info(f"[Auto-Recorder] Primary locked, saved to '{alt_path.name}'.")
            return True
        except Exception as e:
            logger.error(f"[Auto-Recorder] Failed saving alternate file: {e}")
            return False
    except Exception as e:
        logger.error(f"[Auto-Recorder] Save error: {e}")
        return False


def _record_worker(
    question: str,
    sql: Optional[str],
    status: str,
    latency_ms: float,
    answer: Optional[str] = None,
    timings: Optional[dict[str, Any]] = None,
    asked_at: Optional[str] = None,
):
    completed_at = time.strftime("%Y-%m-%d %H:%M:%S")
    asked_ts = asked_at or completed_at
    effective_total_ms = (
        timings.get("total_ms", latency_ms) if isinstance(timings, dict) else latency_ms
    ) or latency_ms or 0
    latency_str = _format_ms(effective_total_ms)
    breakdown_str = format_latency_breakdown(effective_total_ms, timings)

    target_paths = [
        DESKTOP_PATH,
        WORKSPACE_PATH,
        DOCS_VERIF_PATH,
        Path.home() / "Desktop" / "verification document.xlsx",
        _WORKSPACE_DIR / "verification document.xlsx",
    ]

    with _FILE_WRITE_LOCK:
        for path in target_paths:
            try:
                _update_file(
                    file_path=path,
                    question=question,
                    sql=sql,
                    status=status,
                    latency_str=latency_str,
                    breakdown_str=breakdown_str,
                    asked_at=asked_ts,
                    completed_at=completed_at,
                    answer=answer,
                )
            except Exception as exc:
                logger.debug(f"[Auto-Recorder] Error updating {path}: {exc}")


def record_verification_interaction(
    question: str,
    sql: Optional[str],
    status: str,
    latency_ms: float,
    answer: Optional[str] = None,
    timings: Optional[dict[str, Any]] = None,
    asked_at: Optional[str] = None,
):
    """
    Non-blocking entry point called whenever the user asks ANY question.
    Spawns background daemon thread with serialized Excel file writes.
    """
    if not question or not question.strip():
        return

    threading.Thread(
        target=_record_worker,
        args=(
            question.strip(),
            sql,
            status,
            latency_ms,
            answer,
            dict(timings) if isinstance(timings, dict) else None,
            asked_at,
        ),
        daemon=True,
    ).start()
