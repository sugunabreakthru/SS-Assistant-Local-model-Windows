#!/bin/bash
# ====================================================================
# Sakthi Sugars AI Assistant - Master Launcher (macOS)
# ====================================================================

# Resolve directory of this script
cd "$(dirname "$0")"
ROOT_DIR="$(pwd)"

echo "===================================================================="
echo "       SAKTHI SUGARS LIMITED - AI ASSISTANT LAUNCHER (macOS)"
echo "===================================================================="
echo ""

# 1. Resolve Project Root
if [ -f "backend/main.py" ]; then
    PROJECT_ROOT="$ROOT_DIR"
elif [ -f "sakthi-sugars-ai-assistant/backend/main.py" ]; then
    PROJECT_ROOT="$ROOT_DIR/sakthi-sugars-ai-assistant"
else
    echo "[ERROR] Could not locate Sakthi Sugars project directory!"
    read -p "Press Enter to exit..."
    exit 1
fi

BACKEND_DIR="$PROJECT_ROOT/backend"
FRONTEND_DIR="$PROJECT_ROOT/frontend"
VENV_ACTIVATE="$BACKEND_DIR/.venv/bin/activate"

# 2. Check Virtual Environment
echo "[1/5] Checking Python Virtual Environment..."
if [ ! -f "$VENV_ACTIVATE" ]; then
    echo ""
    echo "[ERROR] Virtual environment not found at: $BACKEND_DIR/.venv"
    echo ""
    echo "Please set up the virtual environment first:"
    echo "  1. cd \"$BACKEND_DIR\""
    echo "  2. python3 -m venv .venv"
    echo "  3. source .venv/bin/activate"
    echo "  4. pip install -r requirements.txt"
    echo ""
    read -p "Press Enter to exit..."
    exit 1
fi
echo "[OK] Python virtual environment verified."

# 3. Check Backend .env Configuration
echo "[2/5] Checking Backend Environment Configuration..."
if [ ! -f "$BACKEND_DIR/.env" ]; then
    echo ""
    echo "[ERROR] Configuration file missing: $BACKEND_DIR/.env"
    echo ""
    echo "Please initialize your .env file:"
    echo "  cp \"$BACKEND_DIR/.env.example\" \"$BACKEND_DIR/.env\""
    echo "  and configure your database and LLM credentials."
    echo ""
    read -p "Press Enter to exit..."
    exit 1
fi
echo "[OK] Backend .env file present."

# 4. Check Frontend Dependencies
echo "[3/5] Checking Frontend Dependencies..."
if [ ! -d "$FRONTEND_DIR/node_modules" ]; then
    echo ""
    echo "[ERROR] frontend/node_modules is missing!"
    echo ""
    echo "Please install Node packages first:"
    echo "  1. cd \"$FRONTEND_DIR\""
    echo "  2. npm install"
    echo ""
    read -p "Press Enter to exit..."
    exit 1
fi
echo "[OK] Frontend node_modules verified."

# 5. Check Ports
echo "[4/5] Checking Server Ports..."
if lsof -Pi :8002 -sTCP:LISTEN -t >/dev/null ; then
    echo "[WARNING] Port 8002 is already in use! A backend instance may already be running."
fi

if lsof -Pi :5716 -sTCP:LISTEN -t >/dev/null ; then
    echo "[WARNING] Port 5716 is already in use! A frontend instance may already be running."
fi

echo ""
echo "===================================================================="
echo "[5/5] Starting Sakthi Sugars AI Assistant Services..."
echo "===================================================================="
echo ""

# Launch using macOS Terminal tabs or fall back to background jobs
USE_OSASCRIPT=false
if command -v osascript &>/dev/null; then
    USE_OSASCRIPT=true
fi

if [ "$USE_OSASCRIPT" = true ]; then
    echo "[LAUNCH] Opening Backend in Terminal..."
    osascript <<EOF
tell application "Terminal"
    do script "echo '=== Sakthi Sugars Backend :8002 ===' && cd \"$BACKEND_DIR\" && source .venv/bin/activate && uvicorn main:app --reload --host 0.0.0.0 --port 8002"
end tell
EOF

    sleep 2

    echo "[LAUNCH] Opening Frontend in Terminal..."
    osascript <<EOF
tell application "Terminal"
    do script "echo '=== Sakthi Sugars Frontend :5716 ===' && cd \"$FRONTEND_DIR\" && npm run dev"
end tell
EOF

    sleep 3
    echo "[LAUNCH] Opening browser at http://localhost:5716 ..."
    open "http://localhost:5716"

    echo ""
    echo "===================================================================="
    echo "  APPLICATION SUCCESSFULLY LAUNCHED IN DEDICATED TERMINALS!"
    echo "===================================================================="
    echo "  - Frontend Web App : http://localhost:5716"
    echo "  - Backend REST API : http://localhost:8002"
    echo "  - Swagger API Docs : http://localhost:8002/docs"
    echo "===================================================================="
    echo ""
    read -p "Press Enter to close this launcher..."
else
    # Fallback to background processes in single terminal with trap cleanup
    echo "[LAUNCH] Starting Uvicorn Backend in background..."
    (cd "$BACKEND_DIR" && source .venv/bin/activate && uvicorn main:app --reload --host 0.0.0.0 --port 8002) &
    BACKEND_PID=$!

    sleep 2

    echo "[LAUNCH] Starting Vite Frontend in background..."
    (cd "$FRONTEND_DIR" && npm run dev) &
    FRONTEND_PID=$!

    trap "echo 'Shutting down services...'; kill $BACKEND_PID $FRONTEND_PID 2>/dev/null; exit 0" INT TERM EXIT

    sleep 3
    open "http://localhost:5716" 2>/dev/null || true

    echo ""
    echo "===================================================================="
    echo "  SERVICES RUNNING. Press Ctrl+C in this terminal to shut down both."
    echo "===================================================================="
    wait
fi
