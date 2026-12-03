import openpyxl
import json

excel_path = r'C:/Users/abcom/.gemini/antigravity/brain/0e9e0949-3bde-4e1a-9d79-4332476fdfa7/.user_uploaded/media_1795178729241_a5e15287.xlsx'
wb = openpyxl.load_workbook(excel_path)
all_questions = []

for sheet_name in wb.sheetnames:
    sheet = wb[sheet_name]
    rows = list(sheet.iter_rows(values_only=True))
    for row_idx, row in enumerate(rows):
        if not row:
            continue
        col0 = str(row[0]).strip() if row[0] is not None else ''
        col1 = str(row[1]).strip() if len(row) > 1 and row[1] is not None else ''
        if not col0 or col0.lower().startswith('question'):
            continue
        all_questions.append({
            'index': len(all_questions) + 1,
            'sheet': sheet_name.strip(),
            'row': row_idx + 1,
            'question': col0,
            'remarks': col1
        })

print(f"Total questions found: {len(all_questions)}")
with open('qp_questions.json', 'w', encoding='utf-8') as f:
    json.dump(all_questions, f, indent=2, ensure_ascii=False)

for q in all_questions:
    rem = f" [Client Note: {q['remarks']}]" if q['remarks'] else ""
    print(f"{q['index']}. [{q['sheet']}] {q['question']}{rem}")
