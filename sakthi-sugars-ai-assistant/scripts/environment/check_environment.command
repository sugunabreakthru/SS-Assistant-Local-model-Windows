#!/bin/bash
# ====================================================================
# Sakthi Sugars AI Assistant - Environment Check for macOS
# ====================================================================

# Navigate to script directory
cd "$(dirname "$0")"

echo "===================================================================="
echo "  Sakthi Sugars AI Assistant - macOS Environment Audit"
echo "===================================================================="

# Locate Python
PYTHON_BIN=""
if [ -f "backend/.venv/bin/python" ]; then
    PYTHON_BIN="backend/.venv/bin/python"
elif [ -f "sakthi-sugars-ai-assistant/backend/.venv/bin/python" ]; then
    PYTHON_BIN="sakthi-sugars-ai-assistant/backend/.venv/bin/python"
elif command -v python3 &>/dev/null; then
    PYTHON_BIN="python3"
elif command -v python &>/dev/null; then
    PYTHON_BIN="python"
fi

if [ -z "$PYTHON_BIN" ]; then
    echo "[ERROR] Python 3.11+ is not found on your system!"
    echo "Install via Homebrew: brew install python@3.11"
    echo ""
    read -p "Press Enter to exit..."
    exit 1
fi

echo "[INFO] Running environment diagnostics using: $PYTHON_BIN"
echo ""

if [ -f "check_environment.py" ]; then
    "$PYTHON_BIN" check_environment.py
elif [ -f "sakthi-sugars-ai-assistant/check_environment.py" ]; then
    "$PYTHON_BIN" sakthi-sugars-ai-assistant/check_environment.py
else
    echo "[ERROR] check_environment.py not found in the current directory!"
fi

echo ""
echo "===================================================================="
echo "  Audit complete. Press Enter to close this window."
echo "===================================================================="
read -p ""
