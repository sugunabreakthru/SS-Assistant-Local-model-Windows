# Sakthi Sugars AI Assistant
# Docker Deployment Analysis Report

**Document Version:** 1.0  
**Analysis Date:** 24 November 2026  
**Project Root:** `sakthi-sugars-ai-assistant/`  
**Prepared For:** Sakthi Sugars Limited — Technical & Management Team  
**Classification:** Internal — Confidential  
**Status:** ANALYSIS ONLY — No source files modified

---

## Table of Contents

1. [Existing Project Architecture](#1-existing-project-architecture)
2. [Frontend Analysis](#2-frontend-analysis)
3. [Backend Analysis](#3-backend-analysis)
4. [SQL Server Analysis](#4-sql-server-analysis)
5. [PostgreSQL Analysis](#5-postgresql-analysis)
6. [AI / LLM / Ollama Analysis](#6-ai--llm--ollama-analysis)
7. [Complete Dependency List](#7-complete-dependency-list)
8. [Docker Compatibility Report](#8-docker-compatibility-report)
9. [Recommended Docker Architecture](#9-recommended-docker-architecture)
10. [Client Hardware Requirements](#10-client-hardware-requirements)
11. [Security Requirements](#11-security-requirements)
12. [Missing Dependencies and Configuration](#12-missing-dependencies-and-configuration)
13. [Potential Deployment Risks](#13-potential-deployment-risks)
14. [Files Required for Docker Deployment](#14-files-required-for-docker-deployment)
15. [Step-by-Step Deployment Plan](#15-step-by-step-deployment-plan)
16. [Final Recommendations](#16-final-recommendations)

---

## 1. Existing Project Architecture

### 1.1 Overview

The **Sakthi Sugars AI Assistant** is a full-stack Business Intelligence (BI) platform built for Sakthi Sugars Limited. It delivers three integrated workspaces — Conversational AI Chat, Executive Dashboard Reports, and Business Analytics — powered by live SQL Server data, local LLM inference, and interactive visualizations.

**Project directory structure:**

```
SS-Groq-API/
└── sakthi-sugars-ai-assistant/
    ├── backend/           ← Python 3.11 FastAPI application
    ├── frontend/          ← React 19 + Vite 8 application
    ├── docs/              ← Architecture, audit, and business logic docs
    └── scripts/           ← Startup scripts (Windows .bat, macOS .command)
```

### 1.2 Current Runtime Architecture (Non-Docker)

In the current non-containerised setup, components run across three separate network hosts:

| Component | Host | Port | Technology |
|---|---|---|---|
| Frontend (dev) | `localhost` | `5716` | Vite Dev Server |
| Backend API | `localhost` | `8002` | FastAPI + Uvicorn |
| SQL Server | `172.16.10.30` | `1435` | MS SQL Server (MIS_AI) |
| PostgreSQL | `106.51.152.194` | `8012` | PostgreSQL (ssl_mis_ai) |
| Ollama LLM | `172.16.12.50` | `11434` | Ollama (qwen3.5:9B) |
| Whisper STT | Groq Cloud API | `443` | External API |

**Source:** Verified from `backend/.env`, `vite.config.js`, and `start_sakthi_assistant.bat`

### 1.3 Key Observations

- SQL Server, PostgreSQL, and Ollama are **remote network services** — not running on the same machine as the application code.
- The Docker migration must bring all services on-premises in a single-host deployment.
- The frontend currently uses Vite's development proxy (`/api` → `http://127.0.0.1:8002`). In production Docker, this proxy must be replicated in Nginx.
- All three factory units (SNR, SGA, MOD) connect to the same `MIS_AI` database, differentiated by `location_cd`.

### 1.4 Application Workspaces

| Workspace | Technology | Data Source |
|---|---|---|
| Conversational AI Chat | Ollama qwen3.5:9B + SQL Server | MIS_AI + PostgreSQL history |
| Executive Dashboard Reports | Python calculations + SQL Server | MIS_AI |
| Business Analytics | Python calculations + SQL Server | MIS_AI |
| Voice Input Pipeline | Groq Whisper STT + S1-mini | External (Groq) + Ollama fallback |

---

## 2. Frontend Analysis

**Reference files:**
- [`frontend/package.json`](../../frontend/package.json)
- [`frontend/vite.config.js`](../../frontend/vite.config.js)
- [`frontend/src/utils/apiConfig.js`](../../frontend/src/utils/apiConfig.js)

### 2.1 Framework and Version

| Item | Value | Verification |
|---|---|---|
| Framework | React 19.2.8 | ✅ Verified — `package.json` line 16 |
| Build Tool | Vite 8.3.0 | ✅ Verified — `package.json` line 24 |
| Language | JavaScript (JSX), ES modules | ✅ Verified — `"type": "module"` in `package.json` |
| Linter | Oxlint 0.15.0 | ✅ Verified — `package.json` line 23 |

### 2.2 Production npm Dependencies

| Package | Version | Purpose |
|---|---|---|
| `react` | `^19.2.8` | UI framework |
| `react-dom` | `^19.2.8` | React DOM renderer |
| `echarts` | `^5.6.0` | Apache ECharts charting library |
| `echarts-for-react` | `^3.0.6` | ECharts React integration wrapper |
| `lucide-react` | `^1.52.0` | SVG icon library |

### 2.3 Development npm Dependencies

| Package | Version | Purpose |
|---|---|---|
| `vite` | `^8.3.0` | Build tool and dev server |
| `@vitejs/plugin-react` | `^6.1.1` | Vite plugin for React (Babel transform) |
| `@types/react` | `^19.2.18` | TypeScript type definitions |
| `@types/react-dom` | `^19.2.7` | TypeScript type definitions |
| `oxlint` | `^0.15.0` | JavaScript/JSX linter |

### 2.4 Required Environment Variables

| Variable | Purpose | Default Behavior |
|---|---|---|
| `VITE_API_URL` | Overrides API base URL | Defaults to `""` (same-origin relative path) |

**Source:** `frontend/src/utils/apiConfig.js` line 6:
```javascript
export const API_BASE_URL = import.meta.env.VITE_API_URL || "";
```

> **Important:** `VITE_API_URL` is baked into the bundle at **build time** by Vite. If not set, the frontend uses relative `/api/*` paths and relies on the web server (Nginx) to proxy requests to the backend. This is the recommended approach for Docker deployment.

### 2.5 API Communication

- All API calls use `/api/*` relative paths.
- `vite.config.js` proxies `/api` → `http://127.0.0.1:8002` during development only.
- In production Docker, Nginx must replicate this proxy rule.
- WebSocket upgrades are supported (`ws: true` in Vite proxy config).

**Proxy configuration (`vite.config.js` lines 11–16):**
```javascript
proxy: {
  '/api': {
    target: 'http://127.0.0.1:8002',
    changeOrigin: true,
    ws: true,
  },
},
```

### 2.6 Port Configuration

| Mode | Port | Source |
|---|---|---|
| Development (Vite dev server) | `5716` | `vite.config.js` line 9 |
| Preview (Vite preview) | `5716` | `vite.config.js` line 20 |
| Production (Nginx inside Docker) | `80` (recommended) | To be configured |

### 2.7 Build Commands

| Command | Purpose |
|---|---|
| `npm run dev` | Start Vite development server on port 5716 |
| `npm run build` | Production build → `frontend/dist/` |
| `npm run preview` | Preview the production build locally |
| `npm run lint` | Run Oxlint linter checks |

### 2.8 Frontend Component Structure

| Directory | Components |
|---|---|
| `src/components/` | ChatInput, ChatMessage, Header, Sidebar, LoginPage, SettingsModal, SuggestionCards, SakthiLogo, ErrorBoundary |
| `src/components/charts/` | ChartContainer, DynamicChart, ConversationCharts, DataTable, KpiCard, ShowChartsButton |
| `src/components/dashboard/` | DashboardView, DashboardCaneReviewTables, DashboardCaneHarvestTables, DashboardReportCharts |
| `src/components/analytics/` | AnalyticsView |
| `src/utils/` | apiConfig.js, analyticsPdf.js, dashboardPdf.js, spellingCorrector.js, titleGenerator.js |

### 2.9 Static Assets

**`frontend/public/`:** `favicon.ico`, `favicon.png`, `favicon.svg`, `favicon-16x16.png`, `favicon-32x32.png`, `apple-touch-icon.png`, `icons.svg`, `index.html`, `sakthi-logo.png`

**`frontend/src/assets/`:** `sakthi-logo.png`, `sakthi-logo.svg`, `vite.svg`

### 2.10 Production Build Status

> ✅ **A production build already exists** at `frontend/dist/` containing:
> - `dist/index.html`
> - `dist/assets/index-DyoEqnQ6.js` (bundled JavaScript)
> - `dist/assets/index-CISgQ7ef.css` (bundled CSS)
> - `dist/assets/sakthi-logo-zn8sBB0U.png`
> - All public assets copied

The existing build can be served directly by Nginx. However, for reproducibility and correctness, the Docker image should perform a fresh build.

### 2.11 External Service Dependencies from Frontend

None. All external service calls go through the FastAPI backend. The frontend only communicates with `/api/*` endpoints on the same origin.

### 2.12 Docker Readiness Assessment

**✅ READY FOR DOCKER.** The frontend compiles to a fully static bundle (`dist/`) that can be served by Nginx or any web server. The only configuration requirement is an Nginx proxy rule for `/api/*` → backend container.

---

## 3. Backend Analysis

**Reference files:**
- [`backend/main.py`](../../backend/main.py)
- [`backend/database.py`](../../backend/database.py)
- [`backend/requirements.txt`](../../backend/requirements.txt)
- [`backend/.env.example`](../../backend/.env.example)

### 3.1 Python Version Requirement

**Specified in `requirements.txt` lines 3–4:**
```
# Python Version Requirement: >=3.11, <3.12 (Verified on Python 3.11.9)
# Supported Operating Systems: Windows 10/11, macOS (Intel & Apple Silicon)
```

> ✅ **Verified:** Python 3.11.x is required. Python 3.12+ is **not tested** and may have compatibility issues with some packages.

### 3.2 Framework and Version

| Component | Package | Version | Source |
|---|---|---|---|
| Web framework | FastAPI | `0.141.1` | `requirements.txt` line 8 |
| ASGI server | Uvicorn | `0.54.0` | `requirements.txt` line 9 |
| Data validation | Pydantic | `2.13.5` | `requirements.txt` line 10 |
| Form/file parsing | python-multipart | `0.0.32` | `requirements.txt` line 11 |

### 3.3 All Python Package Dependencies

| Package | Version Spec | Purpose | Source |
|---|---|---|---|
| `fastapi` | `0.141.1` | REST API web framework | `requirements.txt` line 8 |
| `uvicorn` | `0.54.0` | ASGI production server | `requirements.txt` line 9 |
| `pydantic` | `2.13.5` | Data models and validation | `requirements.txt` line 10 |
| `python-multipart` | `0.0.32` | Multipart form/file upload | `requirements.txt` line 11 |
| `SQLAlchemy` | `2.1.1` | ORM — SQL Server + PostgreSQL | `requirements.txt` line 14 |
| `pyodbc` | `5.3.0` | MS SQL Server ODBC connector | `requirements.txt` line 15 |
| `psycopg2-binary` | `2.9.13` | PostgreSQL binary connector | `requirements.txt` line 16 |
| `openai` | `3.22.1` | OpenAI-compat client (Ollama + Groq) | `requirements.txt` line 19 |
| `httpx` | `>=0.27.0,<1.0.0` | Async HTTP client (OllamaService) | `requirements.txt` line 20 |
| `sqlglot` | `30.20.0` | SQL AST parsing (security validator) | `requirements.txt` line 23 |
| `python-dotenv` | `1.2.3` | `.env` file loader | `requirements.txt` line 26 |
| `pyyaml` | `>=6.0.0` | YAML file parsing | `requirements.txt` line 27 |
| `openpyxl` | `3.1.5` | Excel verification logging | `requirements.txt` line 30 |
| `requests` | `2.34.2` | HTTP client for tests | `requirements.txt` line 33 |

**Unlisted optional dependency:**

| Package | Used In | Status | Impact if Missing |
|---|---|---|---|
| `gradio_client` | `llm/s1_service.py` line 61 | ⚠️ Optional, NOT in requirements.txt | App falls back to Ollama neural normalization — no breakage |

### 3.4 Backend Entry Point and Startup Commands

**Entry point file:** `backend/main.py`

| Environment | Startup Command | Source |
|---|---|---|
| Development | `uvicorn main:app --reload --host 0.0.0.0 --port 8002` | `start_sakthi_assistant.bat` line 97 |
| Production | `uvicorn main:app --host 0.0.0.0 --port 8002 --workers 1` | `main.py` `__main__` block |

> **⚠️ Important:** The `--reload` flag must be **removed** for Docker production deployment. Auto-reload watches source files and spawns sub-processes — not suitable for containers.

### 3.5 All API Routes

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/` | Root status banner |
| `GET` | `/api/health` | Service health check |
| `GET` | `/api/llm/health` | Ollama LLM health check with test inference |
| `GET` | `/api/db/health` | SQL Server + PostgreSQL connectivity check |
| `POST` | `/api/chat` | Main conversational AI endpoint |
| `POST` | `/api/chat/stream` | Streaming SSE chat endpoint |
| `POST` | `/api/chat/voice` | End-to-end voice query pipeline |
| `POST` | `/api/transcribe` | Whisper STT audio transcription |
| `GET` | `/api/filters/options` | Business filter options (DB-driven) |
| `GET` | `/api/filters/state/{id}` | Conversation filter state |
| `POST` | `/api/filters/clear/{id}` | Clear conversation filters |
| `GET` | `/api/dashboard/filters` | Dashboard filter options |
| `POST` | `/api/dashboard/report` | Generate dashboard report |
| `GET` | `/api/analytics/filters` | Analytics filter options |
| `POST` | `/api/analytics/overview` | Business analytics overview |
| `GET` | `/api/conversations` | List chat conversations |
| `GET` | `/api/history/{id}` | Get conversation message history |
| `PATCH` | `/api/conversations/{id}` | Rename conversation |
| `DELETE` | `/api/conversations/{id}` | Delete conversation |
| `POST` | `/api/charts/generate` | On-demand ECharts generation |
| `GET` | `/api/conversations/{id}/charts` | Reconstruct conversation charts |
| `GET` | `/api/schema` | Full SQL Server schema |
| `POST` | `/api/schema/relevant` | Relevant schema for a question |
| `POST` | `/api/sql/generate` | Generate T-SQL without executing |
| `POST` | `/api/sql/validate` | Validate SQL against read-only rules |
| `POST` | `/api/sql/execute` | Execute validated read-only SQL |
| `GET` | `/api/cache/stats` | Semantic cache statistics |
| `POST` | `/api/cache/invalidate` | Invalidate semantic cache entries |
| `POST` | `/api/governance/evaluate` | Pre-LLM governance gate evaluation |
| `GET` | `/api/governance/coverage` | Data coverage bounds |

### 3.6 Internal Module Dependency Map

```
backend/
├── main.py                                ← FastAPI entry point
├── database.py                            ← SQLAlchemy engines (MSSQL + PostgreSQL)
├── semantic_cache.py                      ← PostgreSQL semantic cache service
├── verification_recorder.py              ← Excel audit logger
├── business/
│   └── filter_service.py                 ← DB-driven filter resolver (SQL Server)
├── history/
│   └── chat_history.py                   ← PostgreSQL conversation persistence
├── knowledge_base/
│   ├── table_registry.py                 ← 12-table catalog + Annual Report KB
│   ├── knowledge_retriever.py            ← On-demand KB retriever
│   ├── analytics_kb.py                   ← Analytics KPIs and date window rules
│   ├── cane_harvest_report_kb.py         ← Cane Harvest calculation rules
│   ├── dashboard_knowledge_base.py       ← Dashboard reporting specifications
│   ├── business_rules/                   ← Verified domain business rules
│   ├── relationships/                    ← SQL join relationship definitions
│   ├── tables/                           ← 13 per-table Python KB modules
│   └── docs/                             ← Markdown schema reference docs
├── llm/
│   ├── ollama_service.py                 ← Ollama client + health checks
│   ├── qwen_service.py                   ← Wrapper delegating to OllamaService
│   ├── s1_service.py                     ← Voice transcript normalizer
│   └── whisper_service.py                ← Groq Whisper STT service
├── orchestrator/
│   ├── orchestrator.py                   ← Central AI pipeline
│   └── question_understanding.py         ← Intent classifier
├── schema/
│   ├── schema_service.py                 ← Live schema discovery
│   ├── live_schema.json                  ← Cached SQL Server schema (12 tables)
│   └── excel_metadata_service.py         ← Optional Excel metadata loader
├── services/
│   ├── analytics_service.py              ← Business analytics engine
│   ├── dashboard_report_service.py       ← Dashboard report generator
│   ├── data_availability.py              ← Data coverage service
│   ├── pre_llm_governance.py             ← Pre-LLM query governance
│   ├── query_normalizer.py               ← Query normalization
│   ├── result_grounding.py               ← Python math grounding
│   ├── spelling_service.py               ← Domain spelling corrector
│   └── title_generator.py                ← Chat title generator
├── sql/
│   ├── answer_generator.py               ← Answer synthesis
│   ├── executor.py                       ← SQL Server query executor
│   └── generator.py                      ← T-SQL generation prompt engine
├── validation/
│   └── sql_validator.py                  ← Read-only AST SQL gatekeeper
└── visualization/
    └── chart_selector.py                 ← ECharts config selector
```

### 3.7 Environment Variables

| Variable | Category | Description |
|---|---|---|
| `DB_SERVER` | SQL Server | Host IP or hostname |
| `DB_PORT` | SQL Server | TCP port (current: `1435`) |
| `DB_DATABASE` | SQL Server | Database name (`MIS_AI`) |
| `DB_DRIVER` | SQL Server | ODBC driver name |
| `DB_TRUSTED_CONNECTION` | SQL Server | Windows auth (`yes`/`no`) |
| `DB_USER` | SQL Server | Login username |
| `DB_PASSWORD` | SQL Server | Login password (redacted) |
| `LLM_PROVIDER` | LLM | Provider identifier (`ollama`) |
| `OPENAI_BASE_URL` | LLM | Ollama OpenAI-compatible URL |
| `OPENAI_MODEL` | LLM | Model name (`qwen3.5:9B`) |
| `OPENAI_API_KEY` | LLM | Placeholder key (`ollama`) |
| `OLLAMA_BASE_URL` | LLM | Native Ollama server URL |
| `LLM_CONNECTION_TIMEOUT` | LLM | Connect timeout in seconds |
| `LLM_TIMEOUT` | LLM | Generation timeout in seconds |
| `LLM_MAX_TOKENS` | LLM | Maximum output tokens |
| `LLM_TEMPERATURE` | LLM | Sampling temperature |
| `LLM_CONTEXT_WINDOW` | LLM | Context window size |
| `LLM_KEEP_ALIVE` | LLM | Model keep-alive duration |
| `LLM_REASONING_EFFORT` | LLM | Reasoning effort level |
| `OLLAMA_NUM_BATCH` | LLM | Batch processing size |
| `POSTGRES_HOST` | PostgreSQL | Host IP or hostname |
| `POSTGRES_PORT` | PostgreSQL | TCP port (current: `8012`) |
| `POSTGRES_DB` | PostgreSQL | Database name (`ssl_mis_ai`) |
| `POSTGRES_USER` | PostgreSQL | Login username |
| `POSTGRES_PASSWORD` | PostgreSQL | Login password (redacted) |
| `POSTGRES_SCHEMA` | PostgreSQL | Schema name (`ssl_ai2`) |
| `SEMANTIC_CACHE_ENABLED` | Cache | Enable/disable semantic cache |
| `SEMANTIC_CACHE_EMBEDDING_MODEL` | Cache | Embedding model identifier |
| `SEMANTIC_CACHE_SIMILARITY_THRESHOLD` | Cache | Cosine similarity threshold |
| `OPENROUTER_API_KEY` | Voice | Groq API key for Whisper STT |
| `OPENROUTER_BASE_URL` | Voice | Groq endpoint URL |
| `HF_TOKEN` | Voice | Hugging Face API token |
| `S1_SPACE_ID` | Voice | HF Space ID for S1-mini |
| `S1_MODEL_ID` | Voice | S1-mini model identifier |
| `PORT` | Server | Backend port (default `8002`) |
| `ENVIRONMENT` | Server | `development` or `production` |
| `DEBUG` | Server | Enable debug logging |
| `VERIFICATION_DOCUMENT_NAME` | Logging | Excel output filename |
| `VERIFICATION_OUTPUT_DIR` | Logging | Output directory for Excel logs |

### 3.8 Database Connectivity

**SQL Server connection** (`database.py` lines 36–54):
- Driver: pyodbc via SQLAlchemy `mssql+pyodbc:///?odbc_connect=...`
- Authentication: SQL Server Auth (`DB_TRUSTED_CONNECTION=no`)
- SSL: `TrustServerCertificate=yes`
- Pool: `pool_size=5`, `max_overflow=10`, `pool_pre_ping=True`

**PostgreSQL connection** (`database.py` lines 57–65):
- URL: `postgresql://{user}:{password}@{host}:{port}/{db}`
- Pool: Same settings as SQL Server

### 3.9 Required OS-Level Packages (Linux Docker Container)

| Package | Purpose |
|---|---|
| `curl`, `gnupg2`, `apt-transport-https` | Downloading Microsoft ODBC Driver |
| `unixodbc`, `unixodbc-dev` | ODBC infrastructure library and headers |
| `msodbcsql17` | Microsoft ODBC Driver 17 for SQL Server (Linux) |
| `libgssapi-krb5-2` | Kerberos libraries (required by msodbcsql17) |
| `gcc`, `g++`, `build-essential` | Compile native C extensions (pyodbc) |
| `python3.11`, `python3.11-dev` | Python runtime and headers |
| `libpq-dev` | PostgreSQL headers (if psycopg2 built from source) |
| `nginx` | Web server for serving React static files |

### 3.10 Microsoft ODBC Driver 17 on Linux

- **Required driver:** `ODBC Driver 17 for SQL Server` (confirmed in `DB_DRIVER` env var)
- **Linux installation:** Via Microsoft's APT repository (`packages.microsoft.com`)
- **Supported base images:** Debian 11/12, Ubuntu 20.04/22.04/24.04
- **Recommended base:** `python:3.11-slim-bookworm` (Debian 12 Bookworm)
- **Driver package:** `msodbcsql17` from `packages.microsoft.com/debian/12/prod`
- **Compatibility:** Supports SQL Server 2012 through 2022

### 3.11 File Upload and Persistent Storage

| Resource | Purpose | Docker Requirement |
|---|---|---|
| `backend/.env` | Configuration | Config mount or env vars |
| `backend/schema/live_schema.json` | Cached SQL Server schema | Bundle in image |
| `backend/knowledge_base/` | Domain knowledge files | Bundle in image |
| Verification Excel files | Audit log output | ✅ Volume mount needed |
| Audio upload buffer | Whisper input (UploadFile) | In-memory — no volume needed |

> **⚠️ Warning:** `verification_recorder.py` defaults to writing to `~/Desktop` (Windows path). In Docker (Linux), this defaults to `/root/Desktop` which is ephemeral. Set `VERIFICATION_OUTPUT_DIR=/app/logs` and mount a persistent volume.

### 3.12 Linux Container Compatibility Assessment

✅ **Backend CAN run in a Linux Docker container** provided:
1. Python 3.11.x is used (not 3.10 or 3.12+)
2. Microsoft ODBC Driver 17 is installed (Linux packages available from Microsoft)
3. `DB_TRUSTED_CONNECTION=no` — Windows Integrated Auth is NOT used (confirmed in `.env`)
4. `VERIFICATION_OUTPUT_DIR` env var points to a writable Docker volume
5. `--reload` is removed from the uvicorn startup command

---

## 4. SQL Server Analysis

**Reference files:**
- [`backend/.env`](../../backend/.env)
- [`backend/database.py`](../../backend/database.py)
- [`backend/schema/live_schema.json`](../../backend/schema/live_schema.json)

### 4.1 Current SQL Server Configuration

| Item | Value | Verification |
|---|---|---|
| Host IP | `172.16.10.30` | ✅ Verified — `backend/.env` line 5 |
| Port | `1435` (non-standard) | ✅ Verified — `backend/.env` line 6 |
| Database | `MIS_AI` | ✅ Verified — `backend/.env` line 7 |
| ODBC Driver | `ODBC Driver 17 for SQL Server` | ✅ Verified — `backend/.env` line 9 |
| Auth Mode | SQL Server Auth (`no` Windows auth) | ✅ Verified — `backend/.env` line 11 |
| Login User | `suguna` | ✅ Verified — `backend/.env` line 13 |
| SSL/Certificate | `TrustServerCertificate=yes` | ✅ Verified — `database.py` line 46 |
| SQL Server Version | **Needs Verification** | ❌ Not determinable from source code |
| SQL Server Edition | **Needs Verification** | ❌ Not determinable from source code |

### 4.2 Database Tables Referenced (12 Live Tables)

All tables are in `dbo` schema of `MIS_AI` database. Access is strictly read-only.

| Table | Primary Purpose | Key Columns |
|---|---|---|
| `dbo.MIS_CMS_Registration` | Farmer & Plot Registration Master | RyotM_UID, PlotM_UID, Extent, season, location_cd, division, section, village |
| `dbo.mis_cms_weighment` | Weighbridge Cane Crushing & Supply Log | NetWeight, wgt_season, WeighmentDate, plottype, Location_cd, division |
| `dbo.MIS_CMS_Plotwise_Supply` | Plot-Level Harvest, Yield & Mechanized Harvesting | FarmerNo, PlotNo, season, Extent, Crushed_Qty, Total_Qty, Harvester_flag |
| `dbo.MIS_CMS_FARMER_COUNT_DATA1` | Daily/Periodic Active Farmer Counts | rep_date, location_cd, closing_nos, closing_extent |
| `dbo.MIS_CMS_Target_data` | Planting & Registration Targets | Target_Date, season, Location_CD, Plant_extent, Ratoon_extent |
| `dbo.MIS_CMS_MD_Registration_Review` | Executive Monthly Balance Review | Rep_date, Location_cd, FY_Code, Monname, Bal_extent |
| `dbo.MIS_CMS_Cane_Divertion` | Inter-Unit Cane Diversion Log | Registered_unit_name, Diverted_unit_name, season, netweight |
| `dbo.MIS_CMS_Plot_DisposalExtent` | Plot Disposals & Field Crop Losses | Season, DisposalType, odextent, division |
| `dbo.MIS_CMS_Setts_Supply_Receipt` | Seed Cane Distribution | Sup_season, sup_Qtyintonnes, Rec_Qtyintonnes, sup_division |
| `dbo.MIS_Rainfall_data` | Weather & Rainfall Measurements | DocumentDate, season, Location_cd, Rainfallcms |
| `dbo.Trn_Date_Mst` | Operational Calendar Master | Trn_Date, CrushingSeason, PlantingSeason, FinancialYear |
| `dbo.MIS_CMS_ParameterM` | System Parameter Lookup | UID, ParametertypeM_UID, Parametername, Statusid |

**Non-SQL Knowledge Source:**
| Source | Purpose |
|---|---|
| `Annual Report (Sugar_Data.xlsx)` | Historical Sugar Recovery Rates (2021–2026) — served from Knowledge Base |

### 4.3 Factory Unit Code Hierarchy

| Code | Unit Name | Location |
|---|---|---|
| `SNR` | Sakthinagar Branch | Appakudal, Erode District, Tamil Nadu |
| `SGA` | Sivaganga Branch | Padamathur, Sivaganga District, Tamil Nadu |
| `MOD` | Modakurichi Branch | Modakurichi, Erode District, Tamil Nadu |

### 4.4 Column Collation

**Verified from `backend/schema/live_schema.json` line 8:**
```json
"SQL_Latin1_General_CP1_CI_AS"
```
This is the Windows SQL Server collation (case-insensitive). Must be matched if SQL Server is containerized.

### 4.5 SQL Server Docker Compatibility Analysis

| Factor | Assessment |
|---|---|
| Official Docker Image | Available: `mcr.microsoft.com/mssql/server:2022-latest` |
| Linux Support | ✅ SQL Server 2017+ supports Linux containers |
| CPU Architecture | ⚠️ **amd64/x86_64 ONLY — no ARM64 support** |
| Minimum RAM | ⚠️ 2 GB minimum, 4 GB recommended for SQL Server container |
| Data File Restoration | Requires `.bak` backup file of `MIS_AI` database |
| License | Developer Edition = free; Express Edition = 10 GB DB size limit |
| Persistent Storage | Required — `/var/opt/mssql` must be on a mounted volume |
| Collation Setting | `MSSQL_COLLATION=SQL_Latin1_General_CP1_CI_AS` |
| Custom Port | Currently `1435` — change to standard `1433` in Docker |

### 4.6 SQL Server Docker Strategy Options

**Option A — SQL Server in Docker (Recommended for full on-premises):**
- Use `mcr.microsoft.com/mssql/server:2022-latest`
- Restore `MIS_AI.bak` on first run via entrypoint script
- Mount persistent volume at `/var/opt/mssql`
- Requires amd64 (Intel/AMD x86_64) hardware

**Option B — Keep SQL Server on Existing Windows Server (Simpler):**
- Do NOT containerize SQL Server
- Update `DB_SERVER` and `DB_PORT` in `.env` to point to existing Windows SQL Server
- Backend Docker container connects over LAN
- No backup file required; no data migration risk

> **Recommendation:** Option B is safer if the SQL Server is already well-managed on the Windows host. Use Option A only if bringing everything onto a single Docker host is mandatory.

### 4.7 Database Backup and Persistence Requirements

| Item | Requirement |
|---|---|
| Initial data | Full `.bak` backup of `MIS_AI` database |
| Database size | **Needs Verification** from DBA |
| Backup schedule | Recommended: daily automated `.bak` to host volume |
| Persistent volume | `/var/opt/mssql` → host directory `/data/mssql` |

---

## 5. PostgreSQL Analysis

**Reference files:**
- [`backend/.env`](../../backend/.env) lines 50–57
- [`backend/history/chat_history.py`](../../backend/history/chat_history.py)
- [`backend/migrations/000_create_chat_history_tables.sql`](../../backend/migrations/000_create_chat_history_tables.sql)
- [`backend/migrations/001_create_semantic_cache.sql`](../../backend/migrations/001_create_semantic_cache.sql)
- [`backend/migrations/002_upgrade_semantic_cache_pgvector.sql`](../../backend/migrations/002_upgrade_semantic_cache_pgvector.sql)

### 5.1 Current PostgreSQL Configuration

| Item | Value | Verification |
|---|---|---|
| Host IP | `106.51.152.194` (external/cloud) | ✅ Verified — `backend/.env` line 52 |
| Port | `8012` (non-standard) | ✅ Verified — `backend/.env` line 53 |
| Database | `ssl_mis_ai` | ✅ Verified — `backend/.env` line 54 |
| Schema | `ssl_ai2` | ✅ Verified — `backend/.env` line 57 |
| Username | `ssl_app` | ✅ Verified — `backend/.env` line 55 |
| PostgreSQL Version | **Needs Verification** | ❌ Not determinable from source |

### 5.2 Database Schema — Tables

All tables reside in the `ssl_ai2` schema within the `ssl_mis_ai` database.

| Table | Purpose | Primary Key | Key Columns |
|---|---|---|---|
| `ssl_ai2.users` | User account registry | `id UUID` | `external_subject_id`, `display_name`, `email` |
| `ssl_ai2.conversations` | Chat session index | `id UUID` | `user_id`, `title`, `is_pinned`, `is_archived` |
| `ssl_ai2.messages` | Individual chat messages | `id UUID` | `conversation_id`, `role`, `content` |
| `ssl_ai2.query_audit` | SQL generation audit log | `id UUID` | `message_id`, `generated_sql`, `execution_time_ms`, `row_count`, `status` |
| `ssl_ai2.semantic_cache` | Query result cache | `id UUID` | `question`, `question_embedding`, `intent`, `generated_sql`, `query_result`, `final_answer`, `expires_at` |

### 5.3 SQLAlchemy ORM Models

Defined in `backend/history/chat_history.py` lines 30–76:

| Model Class | Table | Fields |
|---|---|---|
| `User` | `ssl_ai2.users` | `id`, `external_subject_id`, `display_name`, `email`, `created_at`, `updated_at` |
| `Conversation` | `ssl_ai2.conversations` | `id`, `user_id`, `title`, `is_pinned`, `is_archived`, `created_at`, `updated_at` |
| `Message` | `ssl_ai2.messages` | `id`, `conversation_id`, `role`, `content`, `created_at` |
| `QueryAudit` | `ssl_ai2.query_audit` | `id`, `message_id`, `generated_sql`, `execution_time_ms`, `row_count`, `status`, `created_at` |

### 5.4 Auto-Schema Migration

From `chat_history.py` lines 95–101:
```python
conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {POSTGRES_SCHEMA};"))
Base.metadata.create_all(bind=self.engine)
```

> ✅ **Tables are auto-created on first backend startup.** No manual migration is required for chat history. The semantic cache is also auto-initialized by `SemanticCacheService`.

### 5.5 pgvector Extension

From `001_create_semantic_cache.sql` line 23:
```sql
SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') INTO has_pgvector;
```

| Scenario | Behavior |
|---|---|
| pgvector installed | Uses `vector(1024)` column type + HNSW cosine index |
| pgvector NOT installed | Falls back to `DOUBLE PRECISION[]` + B-Tree index |
| Upgrade path | `002_upgrade_semantic_cache_pgvector.sql` upgrades existing column to vector type |

**Recommendation:** Use `pgvector/pgvector:pg16` Docker image to get pgvector out of the box.

### 5.6 PostgreSQL Migration Scripts

| File | Purpose | Run When |
|---|---|---|
| `000_create_chat_history_tables.sql` | Creates users, conversations, messages, query_audit tables | Auto-run on first startup (or manual) |
| `001_create_semantic_cache.sql` | Creates semantic_cache table with pgvector support | Auto-run on first startup (or manual) |
| `002_upgrade_semantic_cache_pgvector.sql` | Upgrades DOUBLE PRECISION[] to vector(1024) + HNSW index | Optional — run after enabling pgvector |

### 5.7 PostgreSQL Docker Compatibility

✅ **Fully compatible with Docker.** PostgreSQL has excellent official Docker support with well-established data persistence patterns.

| Item | Recommendation |
|---|---|
| Docker Image | `pgvector/pgvector:pg16` |
| Container Port | `5432` (internal) |
| Persistent Volume | `/var/lib/postgresql/data` |
| Init Script | Run `000_create_chat_history_tables.sql` on first boot |
| Backup Method | `pg_dump -Fc ssl_mis_ai > backup.dump` |

### 5.8 Data Migration from Existing PostgreSQL

| Step | Command |
|---|---|
| Export | `pg_dump -h 106.51.152.194 -p 8012 -U ssl_app -d ssl_mis_ai -Fc > ssl_mis_ai_backup.dump` |
| Restore | `pg_restore -h localhost -p 5432 -U ssl_app -d ssl_mis_ai ssl_mis_ai_backup.dump` |
| Fresh start | Alternatively, start fresh — the app auto-creates all tables on first startup |

---

## 6. AI / LLM / Ollama Analysis

**Reference files:**
- [`backend/llm/ollama_service.py`](../../backend/llm/ollama_service.py)
- [`backend/llm/whisper_service.py`](../../backend/llm/whisper_service.py)
- [`backend/llm/s1_service.py`](../../backend/llm/s1_service.py)
- [`backend/.env`](../../backend/.env) lines 18–36

### 6.1 LLM Provider and Model

| Item | Value | Verification |
|---|---|---|
| LLM Provider | Ollama (self-hosted) | ✅ `LLM_PROVIDER=ollama` in `.env` line 21 |
| Model Name | `qwen3.5:9B` | ✅ `OPENAI_MODEL=qwen3.5:9B` in `.env` line 23 |
| OpenAI-compat endpoint | `http://172.16.12.50:11434/v1` | ✅ `.env` line 22 |
| Native Ollama endpoint | `http://172.16.12.50:11434` | ✅ `.env` line 25 |
| API Key | `ollama` (placeholder) | ✅ `.env` line 24 |

### 6.2 LLM Generation Parameters

| Parameter | Value | Purpose |
|---|---|---|
| `LLM_MAX_TOKENS` | `256` | Maximum output tokens per response |
| `LLM_TEMPERATURE` | `0.0` | Deterministic output (no randomness) |
| `LLM_CONTEXT_WINDOW` | `4096` | Context window size for each inference |
| `LLM_KEEP_ALIVE` | `24h` | Keep model pinned in GPU/RAM between requests |
| `LLM_REASONING_EFFORT` | `none` | Disables Qwen's internal thinking/chain-of-thought |
| `OLLAMA_NUM_BATCH` | `512` | Batch processing size |
| `LLM_CONNECTION_TIMEOUT` | `15.0` seconds | Timeout for initial connection |
| `LLM_TIMEOUT` | `180.0` seconds | Timeout for full generation |

### 6.3 Embedding Model for Semantic Cache

From `.env.example` lines 77–78:
- Embedding model: **`bge-m3:latest`** served via Ollama
- This is a **separate lightweight model** that must also be pulled in Ollama
- Approximate model size: ~1.2 GB on disk

### 6.4 Ollama Failover Logic

From `ollama_service.py` lines 304–321, the service has automatic failover:
1. Tries configured remote Ollama URL (`172.16.12.50:11434`)
2. Falls back to native `/api/tags` endpoint
3. Auto-switches to `127.0.0.1:11434` if remote is unreachable

> **For Docker:** `OLLAMA_BASE_URL` must be set to `http://ollama:11434` and `OPENAI_BASE_URL` to `http://ollama:11434/v1` using the Docker service name.

### 6.5 Voice Pipeline — Whisper STT (Groq API)

**Reference:** `backend/llm/whisper_service.py`

| Item | Value |
|---|---|
| Provider | Groq Cloud API |
| Model | `whisper-large-v3` (fallback: `whisper-large-v3-turbo`) |
| API Key Variable | `OPENROUTER_API_KEY` |
| Base URL Variable | `OPENROUTER_BASE_URL` |
| Default Base URL | `https://api.groq.com/openai/v1` |
| Internet Required | ✅ **YES — cloud API** |
| Offline Alternative | None (feature unavailable without Groq access) |

> **⚠️ Critical:** `OPENROUTER_API_KEY` is **missing from the current `.env` file** but is required for voice transcription. This must be added before Docker deployment.

### 6.6 Voice Normalization — S1-mini Service

**Reference:** `backend/llm/s1_service.py`

| Tier | Method | Requires |
|---|---|---|
| Primary (optional) | Hugging Face Space `superwhisper/s1-mini` | Internet + `HF_TOKEN` + `S1_SPACE_ID` |
| Fallback 1 | Neural normalization via local Ollama Qwen | Ollama running locally |
| Fallback 2 | Deterministic regex heuristics | Nothing — always available |

> ✅ **Voice normalization works fully offline** via Ollama fallback if HF Space is not configured.

### 6.7 Ollama Docker Compatibility

| Factor | Assessment |
|---|---|
| Official Docker Image | ✅ `ollama/ollama:latest` |
| CPU-only inference | ✅ Supported — model runs entirely on CPU |
| NVIDIA GPU | ✅ Requires `--gpus all` and NVIDIA Container Toolkit on host |
| AMD GPU (ROCm) | ✅ Via `ollama/ollama:rocm` image |
| Apple Silicon (ARM) | ❌ Not available in Docker on macOS ARM |
| ARM64 Linux | ⚠️ Ollama supports ARM64, but Qwen 9B is very slow |
| Model persistence | Requires volume mount at `/root/.ollama` |
| First-run model download | Requires internet access |

### 6.8 Qwen 3.5:9B Model Resource Requirements

| Resource | Minimum (CPU) | Recommended (GPU) |
|---|---|---|
| Model file size (Q4 quantized) | 5–6 GB | 5–6 GB |
| Model file size (full Q8) | 9–10 GB | 9–10 GB |
| RAM (CPU inference) | 16 GB | — |
| VRAM (GPU inference) | — | 10–12 GB |
| CPU cores (inference speed) | 8+ cores | 4+ cores (GPU handles compute) |
| Inference speed (CPU only) | 1–3 tokens/sec | 20–40 tokens/sec |
| Disk space on Ollama volume | 10 GB (model + metadata) | 10 GB |

### 6.9 Offline Operation Capability

| Feature | Offline Capable | Notes |
|---|---|---|
| AI Chat (text) | ✅ Yes | Ollama runs locally |
| Dashboard Reports | ✅ Yes | SQL Server data only |
| Business Analytics | ✅ Yes | SQL Server data only |
| Semantic Cache | ✅ Yes | PostgreSQL local |
| Chat History | ✅ Yes | PostgreSQL local |
| Voice Input (Whisper) | ❌ No | Requires Groq internet API |
| S1-mini normalization | ✅ Yes | Falls back to local Ollama |

---

## 7. Complete Dependency List

### 7.1 Frontend Dependencies

**Node.js:** 18+ required (Vite 8 requirement)

| Package | Version | Type | Purpose |
|---|---|---|---|
| react | ^19.2.8 | Production | UI framework |
| react-dom | ^19.2.8 | Production | DOM renderer |
| echarts | ^5.6.0 | Production | Charts |
| echarts-for-react | ^3.0.6 | Production | React chart wrapper |
| lucide-react | ^1.52.0 | Production | Icon library |
| vite | ^8.3.0 | Development | Build tool |
| @vitejs/plugin-react | ^6.1.1 | Development | React plugin |
| @types/react | ^19.2.18 | Development | Type definitions |
| @types/react-dom | ^19.2.7 | Development | Type definitions |
| oxlint | ^0.15.0 | Development | Linter |

### 7.2 Backend Python Dependencies

**Python:** 3.11.x required (verified on 3.11.9)

| Package | Version | Type | Purpose |
|---|---|---|---|
| fastapi | 0.141.1 | Production | Web framework |
| uvicorn | 0.54.0 | Production | ASGI server |
| pydantic | 2.13.5 | Production | Validation |
| python-multipart | 0.0.32 | Production | File uploads |
| SQLAlchemy | 2.1.1 | Production | ORM |
| pyodbc | 5.3.0 | Production | SQL Server connector |
| psycopg2-binary | 2.9.13 | Production | PostgreSQL connector |
| openai | 3.22.1 | Production | Ollama + Groq client |
| httpx | >=0.27.0,<1.0.0 | Production | Async HTTP |
| sqlglot | 30.20.0 | Production | SQL AST parsing |
| python-dotenv | 1.2.3 | Production | Env file loader |
| pyyaml | >=6.0.0 | Production | YAML parsing |
| openpyxl | 3.1.5 | Production | Excel logging |
| requests | 2.34.2 | Production/Test | HTTP client |
| gradio_client | (unlisted) | Optional | HF S1-mini Space |

### 7.3 Operating System Dependencies (Linux Docker)

| Package | Required for |
|---|---|
| curl, gnupg2, apt-transport-https | Downloading MS ODBC Driver |
| unixodbc, unixodbc-dev | ODBC infrastructure |
| msodbcsql17 | SQL Server ODBC Driver 17 |
| libgssapi-krb5-2 | Kerberos (required by ODBC) |
| gcc, g++, build-essential | Compile native C extensions |
| python3.11, python3.11-dev | Python runtime and headers |
| libpq-dev | PostgreSQL headers |
| nginx | Serve React static files |

### 7.4 Database Dependencies

| Component | Technology | Version Required |
|---|---|---|
| SQL Server DB | MS SQL Server | 2017+ (for Linux Docker support) |
| SQL Server Driver | ODBC Driver 17 for SQL Server | 17.x |
| PostgreSQL DB | PostgreSQL | 14+ (16 recommended) |
| PostgreSQL Extension | pgvector | 0.5+ (optional but recommended) |

### 7.5 AI and LLM Dependencies

| Component | Requirement | Size |
|---|---|---|
| Ollama server | `ollama/ollama:latest` Docker image | ~100 MB image |
| Main LLM model | `qwen3.5:9B` (pull via Ollama) | ~5–6 GB |
| Embedding model | `bge-m3:latest` (pull via Ollama) | ~1.2 GB |
| Whisper STT | Groq API key (`OPENROUTER_API_KEY`) | External service |

### 7.6 External Services

| Service | Required? | Offline Alternative |
|---|---|---|
| Groq API (Whisper STT) | Optional — voice input only | None — disable voice feature |
| Hugging Face Space (S1-mini) | No | Ollama fallback (built-in) |
| SQL Server MIS_AI | ✅ Yes | Containerize or point to local |
| PostgreSQL ssl_mis_ai | ⚠️ Optional | Containerize locally |
| Ollama qwen3.5:9B | ✅ Yes | Containerize locally |

---

## 8. Docker Compatibility Report

### 8.1 Compatibility Table

| Component | Docker Support | Base Image | Requirements | Potential Issues |
|---|---|---|---|---|
| **React Frontend** | ✅ Yes | `nginx:alpine` | Node 18+ for build; Nginx for serving | Must proxy `/api/*` to backend container |
| **FastAPI Backend** | ✅ Yes (Linux) | `python:3.11-slim-bookworm` | ODBC Driver 17, unixodbc, build-essential | ODBC driver Linux install; remove `--reload` |
| **SQL Server** | ⚠️ Conditional | `mcr.microsoft.com/mssql/server:2022-latest` | amd64 only, 2 GB RAM min, `.bak` restore | ARM64 not supported; backup file needed |
| **PostgreSQL** | ✅ Yes | `pgvector/pgvector:pg16` | Volume at `/var/lib/postgresql/data` | Schema/data migration from cloud PostgreSQL |
| **Ollama** | ✅ CPU / ⚠️ GPU | `ollama/ollama:latest` | Volume at `/root/.ollama`, internet for model pull | GPU needs NVIDIA Container Toolkit |
| **Qwen 3.5:9B** | ✅ Yes (via Ollama) | (via Ollama container) | 6–10 GB disk, 16 GB RAM (CPU) | Very slow on CPU; first run needs internet |
| **bge-m3 Embeddings** | ✅ Yes (via Ollama) | (via Ollama container) | ~1.2 GB disk | Needs `ollama pull bge-m3:latest` |
| **Whisper STT** | ❌ No | External — Groq Cloud | Internet + Groq API key | Cannot be containerized; cloud-only |

### 8.2 Required Docker Images Summary

| Image | Tag | Purpose |
|---|---|---|
| `python:3.11-slim-bookworm` | `3.11-slim-bookworm` | Backend base image |
| `node:20-alpine` | `20-alpine` | Frontend build stage |
| `nginx:alpine` | `alpine` | Frontend production serving |
| `mcr.microsoft.com/mssql/server` | `2022-latest` | SQL Server (optional) |
| `pgvector/pgvector` | `pg16` | PostgreSQL with pgvector |
| `ollama/ollama` | `latest` | LLM inference server |

### 8.3 Container Ports Reference

| Container | Internal Port | Suggested External Port |
|---|---|---|
| Frontend (Nginx) | `80` | `80` or `5716` |
| Backend (FastAPI/Uvicorn) | `8002` | `8002` |
| SQL Server | `1433` | `1433` |
| PostgreSQL | `5432` | `5432` |
| Ollama | `11434` | `11434` |

### 8.4 Docker Volumes Reference

| Volume Name | Container Mount Path | Container | Purpose |
|---|---|---|---|
| `mssql_data` | `/var/opt/mssql` | sql_server | SQL Server data files |
| `postgres_data` | `/var/lib/postgresql/data` | postgres | PostgreSQL data files |
| `ollama_data` | `/root/.ollama` | ollama | LLM model weights |
| `app_logs` | `/app/logs` | backend | Verification Excel, logs |

### 8.5 Container Startup Dependencies

The correct startup order must be enforced in `docker-compose.yml`:

```
sql_server  ──┐
postgres    ──┤  → backend  →  frontend (nginx)
ollama      ──┘
```

All backend dependencies (SQL Server, PostgreSQL, Ollama) must be healthy before the backend starts.

---

## 9. Recommended Docker Architecture

### 9.1 Target Container Architecture

```
┌─────────────────────────── Docker Host (Linux amd64) ──────────────────────────────┐
│                                                                                      │
│   ┌─────────────────┐    ┌─────────────────────────────────────────────────────┐   │
│   │ Client Browser  │    │            Docker Network: sakthi_net               │   │
│   └────────┬────────┘    │                                                     │   │
│            │             │  ┌───────────────────────┐                          │   │
│       :80  │             │  │   nginx:alpine         │                          │   │
│       or   │◄────────────┤  │   Frontend Container  │                          │   │
│      :5716 │             │  │   Serves React dist/   │                          │   │
│            │             │  │   Proxies /api/* ──────┼──────────────┐          │   │
│            │             │  └───────────────────────┘              │          │   │
│            │             │                                          ▼          │   │
│            │             │  ┌───────────────────────────────────────────┐     │   │
│            │             │  │   python:3.11-slim-bookworm               │     │   │
│            │             │  │   Backend Container (FastAPI :8002)        │     │   │
│            │             │  │   ODBC Driver 17 + pyodbc + psycopg2      │     │   │
│            │             │  └───┬────────────────┬──────────┬──────────┘     │   │
│            │             │      │                │          │                 │   │
│            │             │      ▼                ▼          ▼                 │   │
│            │             │ ┌─────────┐  ┌──────────┐  ┌──────────┐          │   │
│            │             │ │ MSSQL   │  │ pgvector │  │  ollama  │          │   │
│            │             │ │ 2022    │  │  :pg16   │  │  :latest │          │   │
│            │             │ │:1433    │  │  :5432   │  │  :11434  │          │   │
│            │             │ └────┬────┘  └────┬─────┘  └────┬─────┘          │   │
│            │             │      │             │             │                 │   │
│            │             │      ▼             ▼             ▼                 │   │
│            │             │  [mssql_data] [postgres_data] [ollama_data]       │   │
│            │             │   Volume         Volume          Volume            │   │
│            │             └─────────────────────────────────────────────────-─┘   │
│            │                                                                      │
│            │             ┌────────────────────────────────────────────────────┐  │
│            │             │   External (Internet Required for Voice Only)       │  │
│            │             │   ☁️  Groq API  (Whisper STT - whisper-large-v3)   │  │
│            │             └────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────────────────────────┘
```

### 9.2 Docker Compose Service Names

| Service | Docker Hostname | Backend env var value |
|---|---|---|
| backend | `backend` | — |
| frontend | `frontend` | — |
| SQL Server | `sql_server` | `DB_SERVER=sql_server` |
| PostgreSQL | `postgres` | `POSTGRES_HOST=postgres` |
| Ollama | `ollama` | `OLLAMA_BASE_URL=http://ollama:11434` |

### 9.3 Environment Variable Changes for Docker

| Variable | Current Value | Docker Value |
|---|---|---|
| `DB_SERVER` | `172.16.10.30` | `sql_server` |
| `DB_PORT` | `1435` | `1433` |
| `POSTGRES_HOST` | `106.51.152.194` | `postgres` |
| `POSTGRES_PORT` | `8012` | `5432` |
| `OLLAMA_BASE_URL` | `http://172.16.12.50:11434` | `http://ollama:11434` |
| `OPENAI_BASE_URL` | `http://172.16.12.50:11434/v1` | `http://ollama:11434/v1` |
| `VERIFICATION_OUTPUT_DIR` | (not set) | `/app/logs` |
| `ENVIRONMENT` | `development` | `production` |
| `DEBUG` | `True` | `False` |

---

## 10. Client Hardware Requirements

### 10.1 Minimum Requirements (CPU-Only, No GPU)

| Resource | Minimum | Notes |
|---|---|---|
| RAM | **32 GB** | SQL Server: 4 GB, Ollama Qwen 9B: 14 GB, PostgreSQL: 1 GB, Backend: 1 GB, OS+Nginx: 2–3 GB |
| CPU Cores | **8 cores** | Qwen 9B needs as many cores as possible for inference |
| CPU Architecture | **x86_64 (Intel/AMD)** | ARM64 not supported — SQL Server requirement |
| Storage | **100 GB SSD** | OS: 20 GB, Models: 10 GB, SQL DB: 20–40 GB, PostgreSQL: 5 GB, Logs: 5 GB, Buffer: 20 GB |
| GPU | None | CPU-only inference (slow: 1–3 tokens/second) |
| Network | Ethernet LAN | Required for SQL Server connectivity |
| Operating System | Ubuntu 22.04 LTS or Ubuntu 24.04 LTS | amd64 — Docker Desktop or Docker Engine |

### 10.2 Recommended Requirements (With GPU)

| Resource | Recommended | Notes |
|---|---|---|
| RAM | **64 GB** | Headroom for concurrent users and large datasets |
| CPU Cores | **16 cores** | Intel Xeon or AMD EPYC |
| CPU Architecture | **x86_64 (Intel/AMD)** | Mandatory |
| Storage | **200 GB NVMe SSD** | NVMe preferred for database I/O performance |
| GPU | **NVIDIA with 12 GB+ VRAM** | RTX 3080/4080, RTX A4000, NVIDIA T4, A10G |
| GPU Driver | NVIDIA Driver 525+ | Required for NVIDIA Container Toolkit |
| Container Toolkit | NVIDIA Container Toolkit | Required for GPU passthrough |
| Operating System | Ubuntu 22.04 LTS or Ubuntu 24.04 LTS | amd64 |

### 10.3 Architecture Restriction

> **⚠️ CRITICAL: ARM64 hardware (Apple Silicon M-series, AWS Graviton, Raspberry Pi 64-bit) CANNOT run SQL Server in Docker.** The `mcr.microsoft.com/mssql/server` image is **amd64-only**. The entire stack must run on **Intel/AMD x86_64 hardware**.

### 10.4 Verified vs Estimated Requirements

| Item | Status |
|---|---|
| Python 3.11 requirement | ✅ Verified — `requirements.txt` comment, line 3 |
| Backend port 8002 | ✅ Verified — `backend/.env` and `start_sakthi_assistant.bat` |
| Frontend port 5716 | ✅ Verified — `vite.config.js` lines 9, 20 |
| ODBC Driver 17 requirement | ✅ Verified — `backend/.env` line 9 |
| Ollama endpoint at `172.16.12.50:11434` | ✅ Verified — `backend/.env` lines 22, 25 |
| SQL Server at `172.16.10.30:1435` | ✅ Verified — `backend/.env` lines 5–6 |
| PostgreSQL at `106.51.152.194:8012` | ✅ Verified — `backend/.env` lines 52–53 |
| RAM requirements for Qwen 9B | ⚠️ Estimated — based on model size and architecture |
| SQL Server database size | ❌ Needs Verification from DBA |
| SQL Server version on `172.16.10.30` | ❌ Needs Verification — run `SELECT @@VERSION` |
| PostgreSQL version on `106.51.152.194` | ❌ Needs Verification — run `SELECT version()` |

---

## 11. Security Requirements

### 11.1 Credentials Management

| Credential | Current State | Docker Recommendation |
|---|---|---|
| SQL Server password (`DB_PASSWORD`) | Plain text in `.env` | Use Docker Secrets or runtime env injection — never bake into image |
| PostgreSQL password (`POSTGRES_PASSWORD`) | Plain text in `.env` | Same — Docker Secrets or runtime env |
| Groq API key (`OPENROUTER_API_KEY`) | Missing from current `.env` | Add to production env — never bake into image |
| HF Token (`HF_TOKEN`) | Present in `.env` | Use Docker Secrets or runtime env |

### 11.2 Docker Secrets Strategy

For production deployment:
1. Create a `.env.docker` file (not committed to version control, excluded from Docker image via `.dockerignore`)
2. Pass credentials at runtime: `docker compose --env-file .env.docker up`
3. Or use Docker Swarm Secrets / Kubernetes Secrets for enterprise deployments

### 11.3 SQL Server Access Security

- Application uses **SQL Server Authentication** (`DB_TRUSTED_CONNECTION=no`) — compatible with Docker Linux containers
- Application enforces **read-only access** at the SQL validator level (sqlglot AST check)
- **Recommendation:** Create a **dedicated read-only SQL login** for Docker deployment, separate from `suguna` account
- Use `GRANT SELECT ON SCHEMA::dbo TO docker_read_user;` to restrict to SELECT only

### 11.4 Network Isolation

| Recommendation | Detail |
|---|---|
| Private Docker network | All containers on `sakthi_net` bridge network |
| No exposed database ports | SQL Server and PostgreSQL use `expose:` not `ports:` |
| External access | Only frontend port (80) and backend port (8002) to LAN |
| Backend-to-database | Only through Docker internal network |

### 11.5 CORS Configuration

**Current setting (`main.py` lines 57–63):**
```python
app.add_middleware(CORSMiddleware, allow_origins=["*"], ...)
```

> **⚠️ Warning:** CORS is currently `allow_origins=["*"]` (all origins). In production Docker, restrict to the specific frontend origin, e.g., `allow_origins=["http://192.168.1.100"]`.

### 11.6 HTTPS Considerations

| Scenario | Recommendation |
|---|---|
| LAN-only deployment (no external access) | HTTP is acceptable within a private network |
| Accessible beyond LAN | Nginx SSL termination with self-signed or CA certificate |
| Enterprise deployment | Use internal CA certificate + HTTPS throughout |

### 11.7 Data Persistence and Backup

| Data | Volume | Recommended Backup Frequency |
|---|---|---|
| SQL Server data | `/var/opt/mssql` | Daily automated `.bak` to host |
| PostgreSQL chat history | `/var/lib/postgresql/data` | Weekly `pg_dump` |
| Ollama model weights | `/root/.ollama` | No backup needed — re-pullable |
| Verification Excel logs | `/app/logs` | Daily rotation, 30-day retention |

### 11.8 Automatic Restart Policy

All containers must use `restart: unless-stopped` in `docker-compose.yml` to ensure they restart automatically after server reboot or crash.

### 11.9 Offline Installation Requirements

For airgap/offline Docker delivery:
- Save all Docker images: `docker save image:tag | gzip > image.tar.gz`
- Pre-download Ollama models: snapshot `/root/.ollama` volume directory
- Pre-download Python wheels: `pip download -r requirements.txt -d ./wheels`
- Pre-download npm packages: pre-built `frontend/dist/` included in image build
- Provide all as a physical delivery package (USB/external drive)

---

## 12. Missing Dependencies and Configuration

### 12.1 Missing from requirements.txt

| Package | Where Used | Impact |
|---|---|---|
| `gradio_client` | `llm/s1_service.py` line 61 | Optional — S1-mini HF Space access; falls back to Ollama |

**No critical production packages are missing.** The optional `gradio_client` has a built-in fallback.

### 12.2 Missing Environment Variables (Present in .env.example, Absent from Current .env)

| Variable | Purpose | Priority | Impact if Missing |
|---|---|---|---|
| `OPENROUTER_API_KEY` | Groq Whisper STT API key | 🔴 High | Voice input fails completely |
| `OPENROUTER_BASE_URL` | Groq endpoint URL | 🔴 High | Voice input fails completely |
| `SEMANTIC_CACHE_ENABLED` | Enable semantic cache | 🟡 Medium | Defaults to enabled; not a blocker |
| `SEMANTIC_CACHE_EMBEDDING_MODEL` | bge-m3 model | 🟡 Medium | Cache may fall back to simpler matching |
| `VERIFICATION_OUTPUT_DIR` | Excel log output directory | 🟡 Medium | Defaults to ~/Desktop — wrong in Docker |
| `EXCEL_METADATA_PATH` | Optional Excel metadata | 🟢 Low | Optional feature — no impact |

### 12.3 Configuration Changes Required for Docker

| Setting | Current Value | Required Docker Value | Reason |
|---|---|---|---|
| `DB_SERVER` | `172.16.10.30` | `sql_server` | Docker service name |
| `DB_PORT` | `1435` | `1433` | Standard SQL Server port in container |
| `POSTGRES_HOST` | `106.51.152.194` | `postgres` | Docker service name |
| `POSTGRES_PORT` | `8012` | `5432` | Standard PostgreSQL port in container |
| `OLLAMA_BASE_URL` | `http://172.16.12.50:11434` | `http://ollama:11434` | Docker service name |
| `OPENAI_BASE_URL` | `http://172.16.12.50:11434/v1` | `http://ollama:11434/v1` | Docker service name |
| `VERIFICATION_OUTPUT_DIR` | (not set) | `/app/logs` | Linux-compatible writable path |
| `ENVIRONMENT` | `development` | `production` | Disable dev features |
| `DEBUG` | `True` | `False` | Reduce log verbosity |
| Uvicorn `--reload` | Present | Remove | Not suitable for containers |

### 12.4 Node.js Version Specification

The `package.json` does not include an `engines` field specifying the Node.js version. For Docker, the image should use `node:20-alpine` or `node:18-alpine` as the build base.

---

## 13. Potential Deployment Risks

| Risk | Severity | Description | Recommended Mitigation |
|---|---|---|---|
| SQL Server backup unavailable | 🔴 Critical | Cannot containerize without `.bak` of `MIS_AI` | Obtain backup from DBA; or use network SQL Server (Option B) |
| SQL Server version below 2017 | 🔴 Critical | No Linux Docker image for SQL Server < 2017 | Verify version: `SELECT @@VERSION`; upgrade or keep on Windows |
| SQL Server amd64-only | 🔴 Critical | Cannot run on ARM hardware | Ensure client uses Intel/AMD x86_64 server |
| Qwen 9B slow on CPU-only | 🟠 High | 1–3 tokens/sec — unusable in production | Provide NVIDIA GPU, or switch to smaller model (qwen2.5:3b) |
| ODBC Driver Linux installation | 🟠 High | Requires internet during Docker build | Pre-download `msodbcsql17.deb` for offline builds |
| Groq API internet dependency | 🟠 High | Voice feature requires cloud access | Acceptable with LAN internet; disable voice if airgapped |
| Missing OPENROUTER_API_KEY | 🟠 High | Voice/transcribe endpoints return 500 errors | Add to production `.env` before deployment |
| VERIFICATION_OUTPUT_DIR ~/Desktop | 🟡 Medium | Writes to container's ephemeral home dir | Set `VERIFICATION_OUTPUT_DIR=/app/logs` and mount volume |
| CORS allow_origins=["*"] | 🟡 Medium | Any origin can access the API | Restrict to specific frontend origin in production |
| uvicorn --reload in production | 🟡 Medium | Unnecessary overhead; wastes resources | Remove `--reload` flag in Dockerfile CMD |
| openai package v3.22.1 (legacy) | 🟡 Medium | Very old SDK version — may have compatibility issues | Test thoroughly; upgrade only if issues found |
| HF_TOKEN exposed in .env | 🟡 Medium | Sensitive token in config file | Use Docker Secrets or runtime env injection |
| PostgreSQL non-standard port 8012 | 🟢 Low | Changes to 5432 in Docker — env var update needed | Update env vars to reflect standard port |
| Collation mismatch | 🟢 Low | SQL Server collation must match if re-containerized | Set `MSSQL_COLLATION=SQL_Latin1_General_CP1_CI_AS` |

---

## 14. Files Required for Docker Deployment

The following new files need to be created for Docker deployment. **None of these exist yet.** No existing source files need modification.

| File Path | Purpose |
|---|---|
| `backend/Dockerfile` | Backend Python image with ODBC Driver 17 |
| `frontend/Dockerfile` | Multi-stage: Node build → Nginx serve |
| `docker-compose.yml` | Orchestrates all 5 services + volumes + network |
| `docker-compose.override.yml` | Development-time overrides (optional) |
| `backend/.env.docker` | Docker-specific environment variable overrides |
| `backend/.dockerignore` | Exclude `.env`, `.venv`, `__pycache__`, `.git` |
| `frontend/.dockerignore` | Exclude `node_modules`, `dist` |
| `nginx/nginx.conf` | Nginx proxy config: `/api/*` → `http://backend:8002` |
| `scripts/docker/init_mssql.sh` | SQL Server first-run restore from `.bak` file |
| `scripts/docker/init_postgres.sh` | PostgreSQL first-run schema creation |
| `scripts/docker/pull_models.sh` | Ollama model pull on first start |
| `scripts/docker/health_check.sh` | Container health check for backend |
| `scripts/docker/offline_save_images.sh` | Save Docker images for offline transfer |
| `scripts/docker/offline_load_images.sh` | Load saved Docker images at client site |

---

## 15. Step-by-Step Deployment Plan

> **Note:** This plan is provided for planning purposes only. Implementation begins only after client approval.

### Phase 1: Verification and Preparation (Before Implementation)

| Step | Action | Who | Expected Output |
|---|---|---|---|
| 1.1 | Run `SELECT @@VERSION` on `172.16.10.30` SQL Server | DBA | SQL Server version confirmed |
| 1.2 | Obtain full `.bak` backup of `MIS_AI` database | DBA | `MIS_AI_backup.bak` file |
| 1.3 | Confirm client hardware specs (CPU, RAM, GPU, OS) | IT Team | Hardware spec sheet |
| 1.4 | Confirm internet access at client premises | IT Team | Network access confirmation |
| 1.5 | Obtain Groq API key (if voice input required) | Management | `OPENROUTER_API_KEY` value |
| 1.6 | Verify PostgreSQL version on `106.51.152.194` | DBA | PostgreSQL version number |
| 1.7 | Decide: Containerize SQL Server OR use existing | Management + DBA | Architecture decision |

### Phase 2: Create Docker Configuration Files

| Step | Action | File Created |
|---|---|---|
| 2.1 | Create Backend Dockerfile | `backend/Dockerfile` |
| 2.2 | Create Frontend Dockerfile (multi-stage) | `frontend/Dockerfile` |
| 2.3 | Create Nginx proxy configuration | `nginx/nginx.conf` |
| 2.4 | Create Docker Compose file | `docker-compose.yml` |
| 2.5 | Create Docker-specific env template | `backend/.env.docker` |
| 2.6 | Create .dockerignore files | `backend/.dockerignore`, `frontend/.dockerignore` |
| 2.7 | Create initialization scripts | `scripts/docker/*.sh` |

### Phase 3: Database Container Setup

| Step | Action |
|---|---|
| 3.1 | Configure SQL Server container with collation setting |
| 3.2 | Write restore script to load `MIS_AI.bak` on first run |
| 3.3 | Configure PostgreSQL container with init script |
| 3.4 | Test database connectivity from backend container |
| 3.5 | Migrate existing PostgreSQL data (if required) |

### Phase 4: LLM Container Setup

| Step | Action |
|---|---|
| 4.1 | Configure Ollama container with volume mount |
| 4.2 | Create model pull entrypoint script |
| 4.3 | Pull `qwen3.5:9B` model (requires internet, ~6 GB download) |
| 4.4 | Pull `bge-m3:latest` embedding model (~1.2 GB download) |
| 4.5 | Test Ollama health from backend: `GET /api/llm/health` |
| 4.6 | Configure GPU passthrough (if NVIDIA GPU is available) |

### Phase 5: Integration Build and Testing

| Step | Action | Test Command |
|---|---|---|
| 5.1 | Build all Docker images | `docker compose build` |
| 5.2 | Start all containers | `docker compose up -d` |
| 5.3 | Test API health | `GET http://localhost:8002/api/health` |
| 5.4 | Test database health | `GET http://localhost:8002/api/db/health` |
| 5.5 | Test LLM health | `GET http://localhost:8002/api/llm/health` |
| 5.6 | Test chat endpoint | `POST http://localhost:8002/api/chat` |
| 5.7 | Test dashboard report | `POST http://localhost:8002/api/dashboard/report` |
| 5.8 | Test analytics | `POST http://localhost:8002/api/analytics/overview` |
| 5.9 | Test voice input | `POST http://localhost:8002/api/transcribe` (if Groq key available) |
| 5.10 | Test full UI | Open `http://localhost:5716` in browser |

### Phase 6: Offline Packaging for Client Delivery

| Step | Action |
|---|---|
| 6.1 | Save all Docker images to tar files: `docker save <image> | gzip > <name>.tar.gz` |
| 6.2 | Snapshot Ollama model volume (copy `/root/.ollama` directory) |
| 6.3 | Bundle: images + volumes + docker-compose.yml + .env.docker template |
| 6.4 | Write client installation guide |
| 6.5 | Test offline installation on clean machine |
| 6.6 | Deliver to client IT team on physical media |

---

## 16. Final Recommendations

### 16.1 Architecture Decision Summary

| Decision | Recommendation | Reason |
|---|---|---|
| SQL Server containerization | ⚠️ **Conditional** | Only if SQL Server 2017+ backup is available and client uses amd64 hardware |
| PostgreSQL containerization | ✅ **Strongly Recommended** | Simple, clean Docker support; built-in auto-migration |
| Ollama containerization | ✅ **Recommended** | Required for local LLM; configure GPU passthrough |
| Frontend (Nginx) | ✅ **Recommended** | Serves pre-built static bundle; handles API proxying |
| Backend containerization | ✅ **Fully Feasible** | ODBC Driver 17 available on Linux; tested configuration |

### 16.2 LLM Model Recommendation for CPU-Only Hardware

If the client has **no NVIDIA GPU**, replacing `qwen3.5:9B` with a smaller quantized model is strongly recommended:

| Model | Size | CPU Speed | Quality |
|---|---|---|---|
| `qwen3.5:9B` (current) | ~6 GB | 1–3 tok/s | Best |
| `qwen2.5:7b-instruct` | ~4.5 GB | 2–5 tok/s | Very Good |
| `qwen2.5:3b-instruct-q4_K_M` | ~2 GB | 8–12 tok/s | Good |

Only the `OPENAI_MODEL` and `OLLAMA_MODEL` environment variables need to change — no code modifications required.

### 16.3 Voice Feature Offline Strategy

Groq Whisper STT is internet-dependent. Options:

| Option | Effort | Offline? |
|---|---|---|
| Keep Groq API (current) | Zero | ❌ No |
| Disable voice input feature | Low | ✅ Yes |
| Deploy local `faster-whisper` container | High | ✅ Yes |

**Recommendation:** Keep Groq if internet is available; disable voice input if the client needs fully airgapped operation.

### 16.4 Pre-Deployment Verification Checklist

Before implementation begins, the following must be confirmed:

- [ ] SQL Server version confirmed as 2017 or later (run `SELECT @@VERSION`)
- [ ] `MIS_AI` database `.bak` backup file obtained from DBA
- [ ] Client hardware confirmed as amd64 (Intel/AMD x86_64) — not ARM
- [ ] Client RAM ≥ 32 GB (minimum) or ≥ 64 GB (recommended with GPU)
- [ ] NVIDIA GPU available (for acceptable Ollama inference speed)
- [ ] NVIDIA Container Toolkit installed on host (if GPU is used)
- [ ] Groq API key obtained for `OPENROUTER_API_KEY` (for voice feature)
- [ ] Internet access available at client premises (for model pull on first run)
- [ ] Architecture decision made: Containerize SQL Server or use existing Windows Server

### 16.5 Component Readiness Summary

| Component | Docker Readiness | Key Requirement |
|---|---|---|
| ✅ React Frontend | **READY** | Builds to static bundle; Nginx serves it |
| ✅ FastAPI Backend | **READY** | Python 3.11 + ODBC Driver 17 on Linux |
| ✅ PostgreSQL | **READY** | Official Docker image; auto-migration built-in |
| ⚠️ SQL Server | **CONDITIONAL** | Needs SQL Server 2017+ backup; amd64 hardware |
| ⚠️ Ollama + Qwen 9B | **CONDITIONAL** | Works on CPU (slow); needs GPU for production |
| ❌ Whisper STT | **NOT CONTAINERIZABLE** | Cloud API — requires internet connection |

### 16.6 Recommended Next Steps

1. **Obtain the 5 verification items** listed in Section 16.4 above.
2. **Share this report** with the client's IT team for hardware confirmation.
3. **Approve the architecture** (particularly the SQL Server strategy — Option A vs Option B).
4. **Proceed to Docker implementation** — create Dockerfiles, docker-compose.yml, and initialization scripts.
5. **Test on development hardware** before delivering to client.

---

*This report was generated based on direct source code analysis of the Sakthi Sugars AI Assistant project.*  
*Analysis date: 24 November 2026*  
*No source files were modified during this analysis.*  
*All credentials, passwords, and API keys have been redacted from this report.*

---

**End of Report**
