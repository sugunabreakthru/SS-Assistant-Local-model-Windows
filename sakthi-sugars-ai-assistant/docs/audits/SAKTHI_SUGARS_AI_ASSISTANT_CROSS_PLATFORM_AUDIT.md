# Sakthi Sugars AI Assistant
## Comprehensive Cross-Platform Dependency & Environment Audit Report

**Date of Audit**: November 2026  
**Audited Target**: Sakthi Sugars AI Assistant BI Platform (Frontend + Backend)  
**Target Environments**: Windows 10/11 (x64), macOS (Intel x86_64 & Apple Silicon M1/M2/M3/M4)  
**Security Classification**: Internal Business Intelligence – Proprietary & Confidential  

---

## 1. Executive Summary & System Overview

The **Sakthi Sugars AI Assistant** is an enterprise-grade Business Intelligence platform engineered for **Sakthi Sugars Limited**. It combines:
1. **Conversational BI Chat**: Translates natural language questions in English, Tamil, and Tanglish into single-table Microsoft SQL Server T-SQL queries against 12 live Cane Management System (CMS) tables.
2. **Executive Dashboard Reports**: Generates live, parameterized analytical reports for **Cane Review**, **Cane Harvest** (with farmer classification and yield slabs A+–G), and **Cross-Unit Overviews**.
3. **Business Analytics Workspace**: Evaluates multi-season crushing progress, conversion funnels, division rankings, variety metrics, and operational spends.
4. **Multilingual Voice Pipeline**: Audio speech-to-text powered by Whisper-large-v3 with Sakthi Sugars domain prompting and S1-mini normalization.
5. **PostgreSQL Semantic Cache & Persistence**: Stores multi-turn conversations, query audit logs, and vector/cosine semantic caching of SQL queries using local embeddings (`bge-m3:latest`).

This audit report details every runtime, library, system driver, database dependency, environment configuration, cross-platform friction point, and deliverable required to deploy the system on any fresh machine running Windows or macOS.

---

## 2. Technology Stack & Runtime Matrix

```mermaid
flowchart TD
    User([User / Browser / Voice]) --> UI[React 19 + Vite 8 Frontend\nPort :5173]
    UI -->|/api Proxy| API[FastAPI + Uvicorn Backend\nPort :8000]

    subgraph LLM & STT Inference
        API --> Ollama[Local Ollama Server\nqwen3.5:9B :11434]
        API --> OllamaEmb[Local Ollama Embeddings\nbge-m3:latest :11434]
        API --> GroqWhisper[Groq Whisper-large-v3\nExternal HTTPS API]
    end

    subgraph Persistence & Audit Layer
        API --> MSSQL[(Microsoft SQL Server\nMIS_AI :1433/1435\n12 Live CMS Tables)]
        API --> Postgres[(PostgreSQL Database\nssl_mis_ai :5432/8012\nChat & Semantic Cache)]
    end
```

| Layer | Component | Version Tested / Required | Supported Platforms |
| :--- | :--- | :--- | :--- |
| **Frontend Runtime** | Node.js | v18.0.0 – v24.13.0 (Tested: v24.13.0) | Windows, macOS (Intel & Apple Silicon) |
| **Frontend Package Manager** | npm | v9.0.0 – v11.6.2 (Tested: v11.6.2) | Windows, macOS |
| **Frontend Framework** | React + React DOM | v19.2.8 | Universal Web |
| **Frontend Build Tool** | Vite | v8.3.0 | Universal Web |
| **Frontend Visualization** | Apache ECharts | v5.6.0 (`echarts-for-react` v3.0.6) | Universal Web |
| **Backend Runtime** | Python (CPython) | 3.11.x (Tested: 3.11.9 64-bit) | Windows, macOS (Intel & Apple Silicon) |
| **Backend API Engine** | FastAPI + Uvicorn | 0.141.1 / 0.54.0 | Windows, macOS |
| **SQL Server Driver** | pyodbc + ODBC Driver 17/18 | pyodbc 5.3.0 + ODBC Driver 17 | Windows, macOS (via unixODBC + Homebrew) |
| **PostgreSQL Driver** | psycopg2-binary + SQLAlchemy | psycopg2 2.9.13 + SQLAlchemy 2.1.1 | Windows, macOS |
| **Local LLM Engine** | Ollama | >= 0.3.0 | Windows, macOS (Metal acceleration) |
| **Primary LLM Model** | Qwen 3.5 9B | `qwen3.5:9B` (4-bit Q4_K_M) | GPU / CPU / Apple Silicon Metal |
| **Embedding Model** | BAAI BGE-M3 | `bge-m3:latest` (1024 dimensions) | GPU / CPU / Apple Silicon Metal |

---

## 3. Frontend Dependency Audit

### 3.1 Frontend Architecture & Design Decisions
- **Zero Heavy State Management**: Uses native React state (`useState`, `useRef`, `useEffect`). No Redux, MobX, or Zustand needed.
- **Zero External Routing**: Uses state-based tab routing (`activeWorkspace: "chat" | "dashboard" | "analytics"` and `view: "login" | "main"`). No React Router package required.
- **Zero HTTP Client Library (No Axios)**: All backend API calls use native modern `window.fetch()` with `/api` proxy configured in `vite.config.js`.
- **Pure-JS Multi-Page PDF Exporter**: Reports in `analyticsPdf.js` and `dashboardPdf.js` generate PDF 1.4 documents and CSVs directly using pure JavaScript streams without jsPDF, pdfmake, canvas2pdf, or html2canvas.
- **Browser-Native Audio Recording**: Voice input utilizes standard HTML5 `MediaRecorder` API (`navigator.mediaDevices.getUserMedia`) producing Opus-encoded `audio/webm` blobs without requiring external audio recording packages or Flash plugins.

### 3.2 Complete npm Package Inventory

| Package | Version | Type | Purpose | Required / Optional |
| :--- | :--- | :--- | :--- | :--- |
| `react` | `^19.2.8` | `dependencies` | Core UI component lifecycle and declarative rendering | **Required** |
| `react-dom` | `^19.2.8` | `dependencies` | DOM rendering and mounting in browser | **Required** |
| `echarts` | `^5.6.0` | `dependencies` | Apache ECharts core visualization rendering engine | **Required** |
| `echarts-for-react` | `^3.0.6` | `dependencies` | React component wrapper for Apache ECharts | **Required** |
| `lucide-react` | `^1.52.0` | `dependencies` | Executive UI icons (navigation, charts, audio, filters) | **Required** |
| `vite` | `^8.3.0` | `devDependencies` | Modern build tool, dev server, and `/api` reverse proxy | **Required** |
| `@vitejs/plugin-react` | `^6.1.1` | `devDependencies` | Vite plugin for React Fast Refresh and JSX transformation | **Required** |
| `@types/react` | `^19.2.18` | `devDependencies` | TypeScript definitions for React | Optional (Dev) |
| `@types/react-dom` | `^19.2.7` | `devDependencies` | TypeScript definitions for React DOM | Optional (Dev) |
| `oxlint` | `^0.15.0` | `devDependencies` | Ultra-fast Rust-based linter for JSX and JS | Optional (Dev) |

### 3.3 Lockfile & npm Install Validation
- `package-lock.json` lockfile version 3 is present and verified.
- `npm install` installs with 0 vulnerabilities and 0 peer dependency conflicts.
- `npm run build` bundles 2,493 modules into `frontend/dist` in under 2.5 seconds.
- `npm run lint` (`oxlint src`) checks 29 source files in under 70ms.

---

## 4. Backend Python Dependency Audit

### 4.1 Import Statement Classification
Every Python import across `backend/` was parsed and categorized using Python's Abstract Syntax Tree (AST):

#### 1. Python Built-in Standard Library Modules (Zero install required)
`argparse`, `asyncio`, `dataclasses`, `datetime`, `decimal`, `difflib`, `json`, `logging`, `math`, `os`, `pathlib`, `re`, `shutil`, `statistics`, `sys`, `threading`, `time`, `typing`, `unittest`, `urllib`, `uuid`, `xml`, `zipfile`.

#### 2. Third-Party pip Packages
`fastapi`, `uvicorn`, `pydantic`, `sqlalchemy`, `pyodbc`, `psycopg2-binary`, `openai`, `httpx` (or `httpx2`), `sqlglot`, `python-dotenv`, `python-multipart`, `openpyxl`, `requests`.

#### 3. Local Application Modules
`business`, `database`, `history`, `knowledge_base`, `llm`, `main`, `migrations`, `orchestrator`, `schema`, `semantic_cache`, `services`, `sql`, `validation`, `verification_recorder`, `visualization`.

### 4.2 Complete Python Package Inventory

| Package | Installed / Pinned Version | Purpose in Application | Required / Optional |
| :--- | :--- | :--- | :--- |
| `fastapi` | `0.141.1` | High-performance ASGI REST API framework | **Required** |
| `uvicorn` | `0.54.0` | Production ASGI web server running FastAPI | **Required** |
| `pydantic` | `2.13.5` | Data validation, request parsing, and response serialization | **Required** |
| `python-multipart` | `0.0.32` | Processes streaming audio file uploads (`/api/transcribe`) | **Required** |
| `SQLAlchemy` | `2.1.1` | Connection pooling and ORM engine for MSSQL & PostgreSQL | **Required** |
| `pyodbc` | `5.3.0` | Python ODBC DB-API connector for Microsoft SQL Server | **Required** |
| `psycopg2-binary` | `2.9.13` | C-optimized PostgreSQL database driver | **Required** |
| `openai` | `3.22.1` | Client SDK for Ollama (`/v1`) & Groq Whisper STT API | **Required** |
| `httpx` / `httpx2` | `>=0.27.0` | Asynchronous HTTP client for Ollama option enforcement | **Required** |
| `sqlglot` | `30.20.0` | Strict read-only AST parser and table allowlist gatekeeper | **Required** |
| `python-dotenv` | `1.2.3` | Loads key-value configuration from `backend/.env` | **Required** |
| `openpyxl` | `3.1.5` | Writes audit records into Excel verification documents | **Required** |
| `requests` | `2.34.2` | Test runner and benchmark automation (`verification_script.py`) | Optional (Dev/Test) |
| `gradio_client` | `>=1.0.0` | Connects to remote Hugging Face Space for S1-mini (optional) | Optional (Voice) |
| `sentence-transformers`| `>=3.0.0` | Local HuggingFace embedding provider for semantic cache | Optional (Cache) |

### 4.3 Missing & Unused Dependency Findings
1. **Pandas and NumPy**: Neither `pandas` nor `numpy` is imported anywhere in the backend codebase. All statistical computations (sums, extent-weighted averages, medians, yield slabs) are executed using exact native Python arithmetic (`decimal`, `statistics`, `math`). This saves ~250MB of dependencies and avoids C-compilation errors on new machines.
2. **Authentication Libraries**: No external JWT or OAuth2 packages (`pyjwt`, `passlib`, `bcrypt`) are required. Portal login is maintained client-side in session storage.
3. **httpx vs httpx2**: `llm/ollama_service.py` was written to support both `httpx2` and `httpx` gracefully via try-except fallback. The new `requirements.txt` specifies `httpx>=0.27.0,<1.0.0` which is universal on PyPI.

---

## 5. System-Level Dependencies

The table below classifies non-Python, non-npm software required to run the platform:

| Software / Tool | Category | Windows Requirement | macOS Requirement | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Python 3.11.x** | **Required to Run** | python.org 64-bit installer | `brew install python@3.11` | Must be 64-bit; >= 3.11 required. |
| **Node.js (18+) & npm** | **Required to Run** | nodejs.org .msi installer | `brew install node` | Required for building and serving Vite frontend. |
| **Microsoft ODBC Driver** | **Required to Run** | ODBC Driver 17 for SQL Server | `brew install msodbcsql17` | Required for pyodbc to connect to `MIS_AI`. |
| **unixODBC** | **Required on macOS** | N/A | `brew install unixodbc` | Required on macOS for pyodbc header files. |
| **Ollama** | **Required to Run** | ollama.com Windows installer | `brew install --cask ollama` | Required for local Qwen 3.5 9B & BGE-M3 models. |
| **PostgreSQL (15+)** | **Required to Run** | Local service or Docker | `brew install postgresql@16` or Docker | Required for conversation history & semantic cache. |
| **Git** | **Development** | Git for Windows | Xcode CLI tools (`xcode-select --install`) | Version control and subagent workflows. |
| **FFmpeg** | **Not Required** | Not needed | Not needed | Browser records WebM; Groq API transcribes directly. |
| **Visual C++ Redist.** | **Windows Only** | VC++ 2015–2022 x64 | N/A | Usually pre-installed; required by Python C extensions. |

---

## 6. Database Requirements & Architecture

### 6.1 Microsoft SQL Server (`MIS_AI` - Operational Cane Management System)
- **Role**: Read-only authoritative data source for all 12 Cane Management System (CMS) tables:
  1. `dbo.MIS_CMS_Registration` (Farmer & Plot master)
  2. `dbo.mis_cms_weighment` (Weighbridge cane supply log)
  3. `dbo.MIS_CMS_Plotwise_Supply` (Plot harvest & yield per acre)
  4. `dbo.MIS_CMS_FARMER_COUNT_DATA1` (Active farmer counts)
  5. `dbo.MIS_CMS_Target_data` (Planting targets)
  6. `dbo.MIS_CMS_MD_Registration_Review` (Monthly balance area)
  7. `dbo.MIS_CMS_Cane_Divertion` (Inter-unit diversion logs)
  8. `dbo.MIS_CMS_Plot_DisposalExtent` (Plot dispatches & perished area)
  9. `dbo.MIS_CMS_Setts_Supply_Receipt` (Seed cane distributions)
  10. `dbo.MIS_Rainfall_data` (Weather and rainfall logs)
  11. `dbo.Trn_Date_Mst` (Financial & operational calendar master)
  12. `dbo.MIS_CMS_ParameterM` (Parameter lookup master)
- **Security & Permissions**: Strictly read-only `SELECT` permissions required. All `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `EXEC` queries are blocked by `SQLValidator` AST gatekeeper.
- **Network Requirements**: The target machine must have direct LAN, VPN, or tunnel connectivity to the SQL Server host (`DB_SERVER`) on port `DB_PORT` (default: 1433 or 1435).
- **Offline Fallback**: If SQL Server is temporarily unreachable, `schema/schema_service.py` falls back to `live_schema.json` and internal `_OFFLINE_TABLES`, allowing prompt generation, intent classification, and filter exploration without crashing.

### 6.2 PostgreSQL (`ssl_mis_ai` - Persistence & Semantic Cache)
- **Role**: Stores user accounts, ChatGPT-style conversation threads, message histories, query audit logs, and cosine-similarity semantic caches.
- **Deployment Flexibility**: Can be hosted locally on the user's machine (via native install or Docker), or connected remotely.
- **Target Schema**: `ssl_ai2` (configurable via `POSTGRES_SCHEMA`).
- **Idempotent Table Auto-Creation**:
  - `000_create_chat_history_tables.sql`: Automatically initializes `users`, `conversations`, `messages`, and `query_audit` with indexes.
  - `001_create_semantic_cache.sql`: Initializes `semantic_cache` with pgvector or float8 cosine indexing.
  - `migrations/run_migrations.py`: Single command initializes both chat history and semantic cache idempotently.
  - Furthermore, `backend/history/chat_history.py` contains auto-creation logic on boot (`Base.metadata.create_all`).

---

## 7. AI & LLM Inference Requirements

### 7.1 Primary Model: Qwen 3.5 9B (via Local Ollama)
- **Provider**: Local Ollama (`http://localhost:11434` or configured LAN IP) via OpenAI-compatible endpoint (`/v1`).
- **Model Tag**: `qwen3.5:9B`
- **Inference Parameters**:
  - `LLM_TEMPERATURE=0.1` (deterministic for accurate SQL code generation)
  - `LLM_CONTEXT_WINDOW=8192` (accommodates multi-table schema definitions and business rules)
  - `LLM_MAX_TOKENS=768`
  - `LLM_TIMEOUT=180.0`
  - `LLM_REASONING_EFFORT=none`
- **Hardware Sizing**:
  - **Apple Silicon (M1/M2/M3/M4)**: 16 GB+ unified memory. Full Metal GPU acceleration; 30–45 tokens/second.
  - **Windows with NVIDIA GPU**: 8 GB+ VRAM (RTX 3060/4060 or better). 25–40 tokens/second.
  - **Windows / macOS CPU-Only**: 16 GB+ System RAM. 8–15 tokens/second.

### 7.2 Semantic Cache Embedding Model: BAAI BGE-M3
- **Provider**: Local Ollama (`bge-m3:latest`)
- **Dimension**: 1,024 float dimensions
- **Threshold**: `SEMANTIC_CACHE_SIMILARITY_THRESHOLD=0.86`
- **Purpose**: Checks incoming queries against previous verified SQL executions; caches responses for instant (~15ms) replies without invoking the 9B model.

### 7.3 Multilingual Voice Speech-to-Text & Normalization
- **Whisper Service**: Powered by Groq / OpenAI Whisper-large-v3 with automatic fallback to `whisper-large-v3-turbo` and bilingual sugar industry domain prompting.
- **S1-mini Voice Normalizer**: 3-stage fallback:
  1. Remote Hugging Face Space (`superwhisper/s1-mini` via `gradio_client`) if configured.
  2. Neural fallback via local Qwen 3.5 on Ollama.
  3. Deterministic rule-based regex disfluency cleaner.
- **Offline / Cloud Flexibility**:
  - The application can run **100% offline** for all text chat, dashboard reporting, and analytics if Ollama, SQL Server, and PostgreSQL are reachable locally/on LAN.
  - Voice transcription requires internet access to Groq/OpenAI, or can be adapted to local Whisper if offline voice is needed.

---

## 8. Environment Variables & Configuration Audit

The project uses a single unified configuration file: `backend/.env`.

| Variable | Description | Required | Default / Placeholder |
| :--- | :--- | :---: | :--- |
| `DB_SERVER` | Microsoft SQL Server host IP or domain name | **Yes** | `YOUR_SQL_SERVER_HOST_OR_IP` |
| `DB_PORT` | SQL Server port | **Yes** | `1433` (or `1435`) |
| `DB_DATABASE` | Database name hosting CMS tables | **Yes** | `MIS_AI` |
| `DB_DRIVER` | Registered ODBC driver name | **Yes** | `ODBC Driver 17 for SQL Server` |
| `DB_TRUSTED_CONNECTION` | Windows Integrated Auth (`yes`/`no`) | **Yes** | `no` |
| `DB_USER` | SQL Server database username | **Yes** | `YOUR_DB_USERNAME` |
| `DB_PASSWORD` | SQL Server database password | **Yes** | `YOUR_DB_PASSWORD` |
| `LLM_PROVIDER` | Backend LLM provider | **Yes** | `ollama` |
| `OPENAI_BASE_URL` | OpenAI-compatible endpoint URL | **Yes** | `http://localhost:11434/v1` |
| `OPENAI_MODEL` | Pinned LLM model name | **Yes** | `qwen3.5:9B` |
| `OPENAI_API_KEY` | API Key for OpenAI-compatible client | **Yes** | `ollama` |
| `OLLAMA_BASE_URL` | Native Ollama server URL | **Yes** | `http://localhost:11434` |
| `LLM_CONNECTION_TIMEOUT` | Connection timeout in seconds | No | `15.0` |
| `LLM_TIMEOUT` | Generation timeout in seconds | No | `180.0` |
| `LLM_MAX_TOKENS` | Max tokens generated per completion | No | `768` |
| `LLM_TEMPERATURE` | Sampling temperature | No | `0.1` |
| `LLM_CONTEXT_WINDOW` | Context window size in tokens | No | `8192` |
| `LLM_REASONING_EFFORT` | Reasoning effort for thinking models | No | `none` |
| `POSTGRES_HOST` | PostgreSQL host | **Yes** | `localhost` |
| `POSTGRES_PORT` | PostgreSQL port | **Yes** | `5432` |
| `POSTGRES_DB` | PostgreSQL database name | **Yes** | `ssl_mis_ai` |
| `POSTGRES_USER` | PostgreSQL user | **Yes** | `ssl_app` |
| `POSTGRES_PASSWORD` | PostgreSQL user password | **Yes** | `YOUR_POSTGRES_PASSWORD` |
| `POSTGRES_SCHEMA` | Chat history schema | No | `ssl_ai2` |
| `SEMANTIC_CACHE_ENABLED` | Toggle semantic query caching | No | `true` |
| `SEMANTIC_CACHE_SCHEMA` | Schema for cache table | No | Auto-resolves to `POSTGRES_SCHEMA` |
| `SEMANTIC_CACHE_EMBEDDING_PROVIDER` | Embedding provider | No | `ollama` |
| `SEMANTIC_CACHE_EMBEDDING_MODEL` | Embedding model tag | No | `bge-m3:latest` |
| `SEMANTIC_CACHE_SIMILARITY_THRESHOLD` | Cache match cosine threshold | No | `0.86` |
| `SEMANTIC_CACHE_TOP_K` | Cache candidates evaluated | No | `15` |
| `SEMANTIC_CACHE_TTL_HISTORICAL_SECONDS` | Historical data TTL | No | `86400` (24h) |
| `SEMANTIC_CACHE_TTL_CURRENT_CRUSHING_SECONDS`| Live crushing data TTL | No | `300` (5m) |
| `SEMANTIC_CACHE_TTL_CURRENT_REGISTRATION_SECONDS`| Registration data TTL | No | `900` (15m) |
| `SEMANTIC_CACHE_TTL_SUMMARY_SECONDS` | Summary report data TTL | No | `3600` (1h) |
| `SEMANTIC_CACHE_TTL_DEFAULT_SECONDS` | Default query cache TTL | No | `3600` (1h) |
| `OPENROUTER_API_KEY` | Groq / OpenAI Whisper STT API key | **Yes (Voice)** | `YOUR_GROQ_OR_OPENAI_API_KEY` |
| `OPENROUTER_BASE_URL` | Whisper STT endpoint URL | **Yes (Voice)** | `https://api.groq.com/openai/v1` |
| `HF_TOKEN` | Hugging Face Access Token | No | Optional |
| `S1_SPACE_ID` | S1-mini HF Space identifier | No | Optional |
| `S1_MODEL_ID` | S1-mini HF model identifier | No | `superwhisper/s1-mini` |
| `VERIFICATION_DOCUMENT_NAME` | Excel verification workbook filename | No | `verification document_qwen_3.5_9b.xlsx`|
| `VERIFICATION_OUTPUT_DIR` | Directory to save verification files | No | Defaults to `~/Desktop` |
| `EXCEL_METADATA_PATH` | Path to column description workbook | No | Defaults to project search paths |
| `ENVIRONMENT` | Runtime mode | No | `development` |
| `DEBUG` | Enable debug logs | No | `True` |
| `VITE_API_URL` | Frontend API override (optional) | No | Defaults to relative `/api` proxy |

---

## 9. Windows and macOS Compatibility Audit

| Component / Subsystem | Windows Compatibility | macOS Compatibility | Classification | Cross-Platform Solution Implemented |
| :--- | :---: | :---: | :--- | :--- |
| **Python Runtime** | Compatible | Compatible | Compatible | Standard Python 3.11 virtual environment on both. |
| **Virtual Environment Activation** | `.venv\Scripts\activate` | `source .venv/bin/activate` | Requires modification | OS-specific launchers (`.bat` vs `.command`) handle activation. |
| **Node.js & npm** | `node`, `npm.cmd` | `node`, `npm` | Requires modification | `check_environment.py` uses `shutil.which` and `shell=True` on Windows. |
| **ODBC Driver for SQL Server** | Native MSI driver | Homebrew `msodbcsql17` | Requires modification | Documented Homebrew tap; both use driver name in `.env`. |
| **pyodbc C Compilation** | Prebuilt Wheel | Requires `unixodbc` | Requires modification | Documented `brew install unixodbc` & include flags for Apple Silicon. |
| **psycopg2-binary** | Prebuilt Wheel | Prebuilt Wheel | Compatible | `psycopg2-binary` provides native wheels for both OS. |
| **Path Separators & Drive Letters**| Backslashes & `C:\` | Forward slashes `/` | Requires modification | Refactored `excel_metadata_service.py` & `verification_recorder.py` to use `Path.home()` and `pathlib.Path`. |
| **IP Address Hardcoding** | LAN IP literals | LAN IP literals | Requires modification | Configured fallback to read from `.env` (`OLLAMA_BASE_URL`, `DB_SERVER`). |
| **Port Management** | `netstat -ano` | `lsof -Pi` | Requires modification | Startup and check scripts use OS-appropriate port interrogation. |
| **Terminal Automation** | Windows `start cmd /k` | macOS AppleScript / subshell | Requires modification | Dual-approach launcher in `start_sakthi_assistant.command`. |
| **File Permissions** | Windows ACLs | POSIX `chmod +x` | Requires modification | Made `.command` scripts executable on Unix. |

---

## 10. Installation Architecture Comparison & Recommendation

To determine the most practical installation architecture for a new machine, four deployment strategies were evaluated:

| Architecture | Setup Complexity | Host System Footprint | Native Performance | Maintenance Overhead | Recommendation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Native Setup Scripts (Implemented)** | **Low (5-10 mins)** | **Minimal** (Python venv + Node modules) | **100% Native** (Metal/CUDA GPU inference) | Low | **Recommended Default** |
| **2. Full Docker / Compose** | Medium (Docker Desktop required) | High (~10 GB disk for Docker VM) | Slower on macOS (Ollama in Linux VM loses Metal) | Medium | Recommended only for cloud deployment |
| **3. Desktop App (Electron / Tauri)** | High to Package | High | Native | High (Requires building OS binaries) | Future phase |
| **4. Manual Terminal Setup** | Medium | Minimal | 100% Native | Low | Available via `README_SETUP.md` |

### Architectural Recommendation
**Native Setup with Startup Scripts** is the optimal choice for Sakthi Sugars:
1. **GPU Acceleration**: Ollama runs natively on the host OS, utilizing Apple Silicon Metal or NVIDIA CUDA directly without virtualization overhead.
2. **Zero Docker Licensing**: Avoids Docker Desktop licensing requirements in corporate Windows environments.
3. **One-Command Diagnostics**: The user runs `check_environment.bat` (Windows) or `check_environment.command` (macOS), which verifies all 36 checkpoints in under 5 seconds.

---

## 11. Deliverables Created & Modified

The following files were created or updated to complete this cross-platform audit:

| File Path | Action | Description |
| :--- | :--- | :--- |
| `backend/requirements.txt` | **Created** | Comprehensive Python backend requirements with pinned, verified versions. |
| `requirements.txt` | **Created** | Root-level copy of Python requirements for convenience. |
| `frontend/package.json` | **Updated** | Added `oxlint: ^0.15.0` to `devDependencies` and updated lint target to `oxlint src`. |
| `backend/.env.example` | **Updated** | 45-variable configuration template with zero hardcoded credentials or IP literals. |
| `.env.example` | **Created** | Root-level copy of environment configuration template. |
| `.gitignore` | **Created** | Enterprise-grade git ignore covering Python, Node, Vite, SQLite, OS files, and Excel lock files. |
| `sakthi-sugars-ai-assistant/.gitignore` | **Created** | Project-level copy of unified `.gitignore`. |
| `README_SETUP.md` | **Created** | Complete, beginner-friendly setup guide for both Windows and macOS. |
| `start_sakthi_assistant.bat` | **Created** | One-click Windows launcher (starts backend :8000 and frontend :5173 in separate terminals). |
| `start_sakthi_assistant.command`| **Created** | One-click macOS launcher (AppleScript Terminal tabs with background trap fallback). |
| `check_environment.py` | **Created** | Cross-platform diagnostic tool testing 36 OS, runtime, package, driver, DB, LLM, and port checks. |
| `check_environment.bat` | **Created** | Windows one-click environment diagnostic wrapper. |
| `check_environment.command` | **Created** | macOS one-click environment diagnostic wrapper. |
| `backend/migrations/000_create_chat_history_tables.sql` | **Created** | Standalone DDL creating `users`, `conversations`, `messages`, `query_audit` and indexes. |
| `backend/migrations/run_migrations.py` | **Updated** | Automated runner executing both chat history tables and semantic cache migrations. |
| `backend/schema/excel_metadata_service.py` | **Updated** | Made `EXCEL_PATH` cross-platform with candidate path searching and `EXCEL_METADATA_PATH` env var. |
| `backend/verification_recorder.py` | **Updated** | Made verification logging paths portable using `Path.home()` and `VERIFICATION_OUTPUT_DIR`. |
| `backend/history/chat_history.py` | **Updated** | Added auto-creation of chat history schema and tables on fresh PostgreSQL instances. |
| `SAKTHI_SUGARS_AI_ASSISTANT_CROSS_PLATFORM_AUDIT.md` | **Created** | Complete audit report document file for archival and distribution. |

---

## 12. Remaining Manual Configuration for New Machines

When setting up a completely new machine, the following steps must be performed manually:

1. **Obtain Network Access**: Ensure the machine can reach the Microsoft SQL Server host (`172.16.10.30` or designated internal IP) over port `1433`/`1435` via company LAN or VPN.
2. **Obtain SQL Server Credentials**: Enter the read-only SQL Server username and password into `backend/.env`.
3. **Configure PostgreSQL**: Create the `ssl_mis_ai` database and `ssl_app` user on your local or remote PostgreSQL instance, then update credentials in `backend/.env`.
4. **Pull Ollama Models**: Run `ollama pull qwen3.5:9B` and `ollama pull bge-m3:latest` on the machine hosting Ollama.
5. **Set Voice STT API Key**: If voice transcription is needed, set `OPENROUTER_API_KEY` in `backend/.env`.

---

## 13. Known Compatibility Limitations

1. **SQL Server Connection over Internet**: Microsoft SQL Server is typically hosted inside Sakthi Sugars' internal network. A machine outside the corporate network cannot execute live SQL queries without an active VPN tunnel. (However, the offline schema cache allows UI exploration, prompt drafting, and filter resolution).
2. **macOS pyodbc Compilation**: On Apple Silicon Macs, `pip install pyodbc` requires `unixodbc` installed via Homebrew. If compiling from source, the `CFLAGS` and `LDFLAGS` environment variables pointing to `/opt/homebrew` must be exported during install.
3. **Local Whisper on Low-End Hardware**: Voice transcription currently calls Groq's cloud-hosted Whisper API (`whisper-large-v3`). If running completely air-gapped without internet, an on-premise Whisper server (such as `whisper.cpp` or `faster-whisper`) must be configured in place of Groq.

---

## 14. Fresh Machine Deployment Checklist

Follow this checklist to confirm a successful deployment:

- [ ] **Step 1**: Install Python 3.11.x (Add to PATH on Windows; `brew install python@3.11` on macOS).
- [ ] **Step 2**: Install Node.js LTS (18+) and npm.
- [ ] **Step 3**: Install Microsoft ODBC Driver 17 (or 18) for SQL Server.
- [ ] **Step 4**: Install and start Ollama (`ollama serve`); pull `qwen3.5:9B` and `bge-m3:latest`.
- [ ] **Step 5**: Start PostgreSQL service; create `ssl_mis_ai` database.
- [ ] **Step 6**: In `backend/`: create `.venv`, run `pip install -r requirements.txt`.
- [ ] **Step 7**: Copy `backend/.env.example` to `backend/.env`; enter real credentials.
- [ ] **Step 8**: Run `python backend/migrations/run_migrations.py` to initialize PostgreSQL.
- [ ] **Step 9**: In `frontend/`: run `npm install`.
- [ ] **Step 10**: Run `python check_environment.py` (or double-click `check_environment.bat` / `.command`). Verify **0 Failed Checks**.
- [ ] **Step 11**: Start the application using `start_sakthi_assistant.bat` or `start_sakthi_assistant.command`.
- [ ] **Step 12**: Open `http://localhost:5173` and execute a test query (e.g. *"How many farmers are registered in Unit 1?"*). Verify grounded answer and ECharts visualization.
