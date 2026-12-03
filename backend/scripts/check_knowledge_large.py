import re

filepath = r"backend\business\knowledge.py"
with open(filepath, "r", encoding="utf-8") as f:
    lines = f.readlines()

for i, l in enumerate(lines, 1):
    if "large" in l.lower():
        print(f"Line {i}: {l.strip()}")

