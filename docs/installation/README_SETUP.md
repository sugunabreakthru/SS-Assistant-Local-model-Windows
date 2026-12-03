# Sakthi Sugars AI Assistant – Cross-Platform Setup & Deployment Guide

This guide walks you through setting up and running the **Sakthi Sugars AI Assistant** on a brand-new machine from scratch.

The application is fully compatible with both **Windows (10/11 64-bit)** and **macOS (Intel and Apple Silicon M1/M2/M3/M4)**.

---

## Architecture Summary

| Component | Technology | Default Port / Access | Purpose |
| :--- | :--- | :--- | :--- |
| **Frontend** | React 19 + Vite 8 | `http://localhost:5173` | Interactive chat, ECharts visualizations, Executive Dashboard & Analytics |
| **Backend API** | FastAPI + Uvicorn | `http://localhost:8000` | REST API, SQL Generation, Read-Only Validation, Multi-turn Context |
| **LLM Inference** | Local Ollama (`qwen3.5:9B`) | `http://localhost:11434` | Natural Language to Single-Table T-SQL generation |
| **Embedding Engine**| Local Ollama (`bge-m3:latest`) | `http://localhost:11434` | 1024-dim embedding model powering PostgreSQL Semantic Cache |
| **Operational DB** | Microsoft SQL Server | Port `1433` (or `1435`) | Read-only connection to 12 Cane Management System (CMS) tables (`MIS_AI`) |
| **History & Cache** | PostgreSQL (`ssl_mis_ai`) | Port `5432` (or `8012`) | User sessions, conversations, messages, query audit logs, semantic cache |
| **Voice STT** | Groq / OpenAI Whisper | External HTTPS API | Bilingual speech-to-text transcription (`whisper-large-v3`) |

---

## Quick Start (Automated Environment Diagnostic)

Before installing or starting services, run the built-in diagnostic tool to see what is missing:

- **Windows**: Double-click `check_environment.bat`
- **macOS**: Double-click `check_environment.command` (or run `./check_environment.command` in Terminal)
- **Direct Terminal**: `python check_environment.py`

---

## Windows Installation Guide (10 / 11 64-Bit)

### 1. Required Software Downloads

Download and install each tool using the official installers below:

1. **Python 3.11.9 (64-bit)**:
   - [Download Python 3.11.9 Windows Installer (64-bit)](https://www.python.org/downloads/release/python-3119/)
   - *Important*: During installation, check the box: **"Add python.exe to PATH"**.
2. **Node.js (LTS Version 18, 20, or 24)**:
   - [Download Node.js Windows Installer (.msi)](https://nodejs.org/)
3. **Git for Windows (Optional, recommended)**:
   - [Download Git for Windows](https://git-scm.com/download/win)
4. **Microsoft ODBC Driver 17 for SQL Server**:
   - [Download Microsoft ODBC Driver 17 for SQL Server (x64)](https://learn.microsoft.com/en-us/sql/connect/odbc/download-odbc-driver-for-sql-server)
   - *Note*: If your organization uses ODBC Driver 18, download [ODBC Driver 18](https://learn.microsoft.com/en-us/sql/connect/odbc/download-odbc-driver-for-sql-server) instead and set `DB_DRIVER=ODBC Driver 18 for SQL Server` in `.env`.
5. **Ollama (for Local LLM inference)**:
   - [Download Ollama for Windows](https://ollama.com/download/windows)

---

### 2. Verify System Runtimes (PowerShell or Command Prompt)

Open a new PowerShell terminal and verify versions:

```powershell
python --version
# Expected: Python 3.11.x

node -v
# Expected: v18.x.x, v20.x.x, or v24.x.x

npm -v
# Expected: v9.x.x or higher
```

---

### 3. Local Ollama LLM Setup

1. Start Ollama (it typically starts automatically in the system tray).
2. Pull the required models:
   ```powershell
   # 1. Main SQL reasoning and conversation model (~5.5 GB)
   ollama pull qwen3.5:9B

   # 2. Semantic cache embedding model (~1.2 GB)
   ollama pull bge-m3:latest
   ```
3. Test Ollama inference:
   ```powershell
   ollama run qwen3.5:9B "Say Sakthi Sugars AI Assistant is ready"
   ```

---

### 4. PostgreSQL Setup (Chat History & Semantic Cache)

You can use either a locally installed PostgreSQL instance, a Docker container, or an existing company PostgreSQL server:

#### Option A: Local Windows Installer
1. Download [PostgreSQL for Windows](https://www.postgresql.org/download/windows/).
2. Set a password for user `postgres` (e.g. your secure password).
3. Open `psql` or pgAdmin and run:
   ```sql
   CREATE DATABASE ssl_mis_ai;
   CREATE USER ssl_app WITH ENCRYPTED PASSWORD 'your_secure_password';
   GRANT ALL PRIVILEGES ON DATABASE ssl_mis_ai TO ssl_app;
   ```

#### Option B: Docker Container
```powershell
docker run -d --name sakthi-postgres -p 5432:5432 -e POSTGRES_DB=ssl_mis_ai -e POSTGRES_USER=ssl_app -e POSTGRES_PASSWORD=your_secure_password postgres:16-alpine
```

---

### 5. Backend Configuration & Dependencies

1. Open PowerShell and navigate to `backend`:
   ```powershell
   cd sakthi-sugars-ai-assistant\backend
   ```
2. Create and activate a Python 3.11 virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   # If execution policy blocks scripts, run:
   # Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   ```
3. Upgrade pip and install all backend requirements:
   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```
4. Create your `.env` configuration file:
   ```powershell
   copy .env.example .env
   ```
5. Edit `.env` with Notepad or VS Code and configure your credentials:
   - `DB_SERVER`: IP or hostname of Microsoft SQL Server (`MIS_AI`).
   - `DB_USER` / `DB_PASSWORD`: Read-only credentials for SQL Server.
   - `POSTGRES_HOST`: `localhost` (or your PostgreSQL host).
   - `POSTGRES_PASSWORD`: Your PostgreSQL password.
   - `OPENROUTER_API_KEY`: Your Groq/OpenAI API key (required for voice transcription).
6. Initialize the PostgreSQL schema and tables:
   ```powershell
   python migrations\run_migrations.py
   ```
7. Verify database connectivity:
   ```powershell
   python database.py
   ```

---

### 6. Frontend Setup

1. Open a new PowerShell terminal and navigate to `frontend`:
   ```powershell
   cd sakthi-sugars-ai-assistant\frontend
   ```
2. Install npm dependencies:
   ```powershell
   npm install
   ```
3. Verify production build:
   ```powershell
   npm run build
   ```

---

### 7. Starting the Application (Windows)

#### Option 1: One-Click Startup Script
Double-click `start_sakthi_assistant.bat` in the project root. It will:
- Check all prerequisites
- Start Uvicorn backend on port `8000`
- Start Vite frontend on port `5173`
- Open your default browser to `http://localhost:5173`

#### Option 2: Manual Terminal Startup
- **Terminal 1 (Backend)**:
  ```powershell
  cd sakthi-sugars-ai-assistant\backend
  .\.venv\Scripts\activate
  uvicorn main:app --reload --host 0.0.0.0 --port 8000
  ```
- **Terminal 2 (Frontend)**:
  ```powershell
  cd sakthi-sugars-ai-assistant\frontend
  npm run dev
  ```
- Access application: `http://localhost:5173`

---

## macOS Installation Guide (Intel & Apple Silicon M1/M2/M3/M4)

### 1. Hardware & Architecture Compatibility

- **Apple Silicon (M1/M2/M3/M4)**: 100% natively supported. Ollama uses Apple Silicon's unified memory and Metal GPU acceleration, resulting in 25–45 tokens/second inference speed.
- **Intel Mac (x86_64)**: Supported. Ollama will run inference using AVX2 CPU instructions or compatible discrete AMD GPUs.
- **Minimum RAM**: 16 GB Unified Memory / RAM recommended.

---

### 2. Install Homebrew & Core Runtimes

Open Terminal on macOS and execute:

```bash
# 1. Install Homebrew (if not already installed)
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# 2. Add Homebrew to PATH (Apple Silicon):
echo 'eval "$(/opt/homebrew/bin/brew shellenv)"' >> ~/.zprofile
eval "$(/opt/homebrew/bin/brew shellenv)"

# 3. Install Python 3.11, Node.js, and unixODBC
brew install python@3.11 node unixodbc
```

---

### 3. Install Microsoft ODBC Driver on macOS

Microsoft provides official macOS drivers via Homebrew:

```bash
# 1. Tap the Microsoft Homebrew repository
brew tap microsoft/mssql-release https://github.com/Microsoft/homebrew-mssql-release
brew update

# 2. Install ODBC Driver 17 and tools
HOMEBREW_ACCEPT_EULA=Y brew install msodbcsql17 mssql-tools

# 3. Verify driver registration
cat /opt/homebrew/etc/odbcinst.ini
# (On Intel Mac: cat /usr/local/etc/odbcinst.ini)
# You should see: [ODBC Driver 17 for SQL Server]
```

---

### 4. Install & Configure Ollama on macOS

1. Download [Ollama for macOS](https://ollama.com/download/mac) or install via brew:
   ```bash
   brew install --cask ollama
   ```
2. Launch the Ollama application.
3. Pull models:
   ```bash
   ollama pull qwen3.5:9B
   ollama pull bge-m3:latest
   ```

---

### 5. PostgreSQL Setup on macOS

```bash
# Install and start PostgreSQL
brew install postgresql@16
brew services start postgresql@16

# Create database and user
psql postgres -c "CREATE DATABASE ssl_mis_ai;"
psql postgres -c "CREATE USER ssl_app WITH ENCRYPTED PASSWORD 'your_secure_password';"
psql postgres -c "GRANT ALL PRIVILEGES ON DATABASE ssl_mis_ai TO ssl_app;"
```

---

### 6. Backend Configuration & Dependencies (macOS)

1. Navigate to `backend`:
   ```bash
   cd sakthi-sugars-ai-assistant/backend
   ```
2. Create and activate a Python 3.11 virtual environment:
   ```bash
   python3.11 -m venv .venv
   source .venv/bin/activate
   ```
3. Install dependencies:
   ```bash
   pip install --upgrade pip
   
   # For pyodbc compilation against Homebrew's unixODBC on Apple Silicon:
   export CFLAGS="-I/opt/homebrew/include"
   export LDFLAGS="-L/opt/homebrew/lib"
   pip install -r requirements.txt
   ```
4. Configure `.env`:
   ```bash
   cp .env.example .env
   nano .env  # or open with any text editor
   ```
   Set `DB_DRIVER=ODBC Driver 17 for SQL Server`, database credentials, and API keys.
5. Initialize PostgreSQL schema:
   ```bash
   python migrations/run_migrations.py
   ```
6. Verify connectivity:
   ```bash
   python database.py
   ```

---

### 7. Frontend Setup (macOS)

1. In a new Terminal tab:
   ```bash
   cd sakthi-sugars-ai-assistant/frontend
   npm install
   npm run build
   ```

---

### 8. Starting the Application (macOS)

#### Option 1: One-Click Startup Script
Make executable and run:
```bash
chmod +x start_sakthi_assistant.command check_environment.command
./start_sakthi_assistant.command
```
Or double-click `start_sakthi_assistant.command` directly in Finder.

#### Option 2: Manual Terminal Startup
- **Terminal Tab 1**:
  ```bash
  cd sakthi-sugars-ai-assistant/backend
  source .venv/bin/activate
  uvicorn main:app --reload --host 0.0.0.0 --port 8000
  ```
- **Terminal Tab 2**:
  ```bash
  cd sakthi-sugars-ai-assistant/frontend
  npm run dev
  ```
- Open `http://localhost:5173`.

---

## Verification & Diagnostics Checklist

Run these commands from `backend/` to verify each subsystem:

| Subsystem | Test Command | Expected Result |
| :--- | :--- | :--- |
| **All Diagnostics** | `python ../check_environment.py` | `Passed Checks: 36, Failed Checks: 0` |
| **Database Engines** | `python database.py` | Both MSSQL and Postgres return `[SUCCESS]` |
| **Modular Knowledge Base** | `python test_modular_knowledge_base.py` | `ALL TESTS PASSED! 100% VERIFIED` |
| **Dynamic Business Filters**| `python test_dynamic_business_filters.py` | `12/12 Scenarios Passed` |
| **Executive Reports API** | `python test_dashboard_api.py` | `Status: 200 OK` across all report types |
| **Business Analytics API**| `python test_analytics_api.py` | All KPIs and trend calculations pass |
| **Apache ECharts Engine** | `python test_visualization.py` | `Ran 19 tests in 0.007s - OK` |

---

## Troubleshooting Guide

### 1. `pyodbc.Error: ('01000', "[01000] [unixODBC][Driver Manager]Can't open lib 'ODBC Driver 17 for SQL Server'")`
- **Cause**: The ODBC driver name in `.env` does not match the driver name registered in `/etc/odbcinst.ini` or Homebrew's `odbcinst.ini`.
- **Fix**: Run `python -c "import pyodbc; print(pyodbc.drivers())"` to see registered names. Update `DB_DRIVER` in `.env` to match exactly.

### 2. `psycopg2.errors.InsufficientPrivilege: permission denied for database ssl_mis_ai`
- **Cause**: User `ssl_app` does not have permission to create schemas on PostgreSQL.
- **Fix**: Run `python migrations/run_migrations.py`. The migration runner automatically checks existing schemas (`ssl_ai2`, `ssl_ai`, `public`) and utilizes writable schemas without failing.

### 3. Ollama Returns `connection refused` on `http://172.16.15.50:11434`
- **Cause**: The configured remote Mac Ollama host is unreachable or Ollama is not running.
- **Fix**: Run Ollama locally on your machine (`ollama serve`) and set `OPENAI_BASE_URL=http://localhost:11434/v1` and `OLLAMA_BASE_URL=http://localhost:11434` in `.env`.

### 4. `Port 8000 or Port 5173 is already in use`
- **Windows**: Find and terminate process:
  ```powershell
  netstat -ano | findstr :8000
  taskkill /PID <PID> /F
  ```
- **macOS**: Find and terminate process:
  ```bash
  lsof -ti :8000 | xargs kill -9
  lsof -ti :5173 | xargs kill -9
  ```

### 5. Whisper Audio Transcription Fails
- **Cause**: Missing `OPENROUTER_API_KEY` in `.env`.
- **Fix**: Set `OPENROUTER_API_KEY=your_groq_or_openai_api_key` and `OPENROUTER_BASE_URL=https://api.groq.com/openai/v1`.
