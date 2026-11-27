# Sakthi Sugars AI Assistant

An intelligent, full-stack Business Intelligence (BI) platform built for **Sakthi Sugars Limited**. It empowers plant managers, field officers, and executives with three integrated workspaces—**Conversational AI Chat**, **Executive Dashboard Reports**, and **Business Analytics**—backed by live Cane Management System (CMS) SQL Server databases, a modular domain knowledge base, local LLM inference (Ollama `qwen3.5:9B`), verified Python calculations, and interactive Apache ECharts visualizations in English, Tamil, and Tanglish (text or voice).

---

## Architecture Overview

```mermaid
flowchart TD
    User([User: Web UI / Voice / CLI]) --> UI[React 19 + Vite 8 Frontend :5173]
    UI -->|/api Proxy| API[FastAPI Backend :8000]

    subgraph Frontend Workspaces
        UI --> ChatUI[AI Chat & Conversation Charts]
        UI --> DashUI[Executive Dashboard Reports + PDF/CSV]
        UI --> AnalytUI[Business Analytics Workspace + PDF]
    end

    subgraph Voice Pipeline
        API --> Whisper[Whisper-large-v3 STT\nGroq / OpenAI-Compatible]
        Whisper --> S1[S1-mini Voice Normalizer\nHF Space / Neural Fallback]
    end

    subgraph Conversational Intelligence & SQL Engine
        S1 --> Orch[AI Orchestrator]
        API --> Orch
        Orch --> Spell[Domain Spelling Corrector]
        Spell --> QuUnd[Question Understanding & Context Resolver]
        QuUnd --> FilterSvc[Dynamic Filter Resolution Service]
        FilterSvc --> KB[Modular Knowledge Base & Table Registry]
        KB --> SchemaSvc[Live Schema Discovery & Scoring]
        SchemaSvc --> LLM[Local Ollama LLM\nqwen3.5:9B]
        LLM --> SQLVal[Strict Read-Only SQL Validator]
        SQLVal --> SQLExec[SQL Server Executor]
    end

    subgraph Structured BI Engines
        API --> DashSvc[Dashboard Report Service\nOverview / Cane Review / Cane Harvest]
        API --> AnalytSvc[Analytics Service\nTrends / Funnel / Rankings / Loans]
    end

    subgraph Database & Audit Layer
        SQLExec -->|ODBC Driver 17| MSSQL[(MS SQL Server: MIS_AI\n12 Live CMS Tables)]
        DashSvc -->|Parameterized Read-Only SQL| MSSQL
        AnalytSvc -->|Parameterized Read-Only SQL| MSSQL
        Orch -->|History & Audit| PG[(PostgreSQL: ssl_mis_ai\nSchema: ssl_ai2)]
        API -.->|Async Logging| Verif[Excel Verification Recorder]
    end

    subgraph Response & Visualization Assembly
        SQLExec --> AnsGen[Answer Generator + Exact Python Math Engine]
        SQLExec --> ChartSel[Apache ECharts Selector]
        AnsGen --> UI
        ChartSel --> UI
    end
```

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 19, Vite 8, Apache ECharts 5 (`echarts-for-react`), Lucide React, Oxlint |
| **Backend API** | Python 3.11+, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy |
| **LLM Inference** | Local Ollama (`qwen3.5:9B`) via OpenAI-compatible API (`/v1`) |
| **Voice Pipeline** | Whisper (`whisper-large-v3` with `whisper-large-v3-turbo` fallback) + Hugging Face `superwhisper/s1-mini` normalization |
| **Operational Data** | Microsoft SQL Server (`MIS_AI`) via `pyodbc` + ODBC Driver 17 (strictly read-only) |
| **Persistence & Audit** | PostgreSQL (`ssl_mis_ai`, schema `ssl_ai2`) via `psycopg2` for chat sessions and query audit logs |

---

## Key Features & Workspaces

### 1. Conversational AI BI Chat
- **Natural Language to Single-Table SQL**: Converts business questions into optimized Microsoft SQL Server T-SQL queries with single-table priority to avoid unnecessary joins and entity conflation across Unit, Division, Section, and Village.
- **Modular Domain Knowledge Base**: Uses a lightweight `TABLE_REGISTRY` and on-demand `KnowledgeRetriever` to inject only relevant table schemas, verified business rules, relationships, and Annual Report benchmarks—preventing prompt bloat.
- **Domain-Aware Spelling Correction**: Automatically fixes common sugarcane and CMS typos (e.g., *ryot*, *ratoon*, *crushing*, *division*, *recovery*) on both frontend and backend.
- **Context-Aware Dynamic Filters & Clarification**: Detects ambiguous queries and renders interactive database-driven filter pills (Units, Divisions, Seasons, Financial Years, Months, Varieties, Crop Types, Harvesting Methods), preserving context across multi-turn follow-ups.
- **Strict Read-Only Security Validator**: Enforces read-only `SELECT` statements against allowlisted `MIS_AI` tables and blocks all destructive or procedural commands (`DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `TRUNCATE`, `EXEC`).
- **100% Mathematical Grounding**: Computes exact totals, averages, and percentages in Python directly from returned rows before answer synthesis, guaranteeing zero arithmetic hallucinations.
- **Interactive Visualizations & On-Demand Chart Deck**: Auto-selects optimal **Apache ECharts** visuals (Bar, Line, Stacked Bar, Pie/Donut), supports on-demand **Show Charts** across an entire conversation, and renders searchable, sortable, paginated data tables with CSV/Excel export.
- **Persistent Session Management**: Stores conversations in PostgreSQL with auto-generated ChatGPT-style titles, date-grouped sidebar history (*Today*, *Yesterday*, *Previous 7 Days*, *Older*), search, rename, and delete.

### 2. Executive Dashboard & Reports (`DashboardView`)
- **Parameterized Live Reports**: Generates structured reports directly from `MIS_AI` filtered by **Unit**, **Division**, and **Month/Year range**:
  - **Cane Review Report**: Registrations, planting targets vs. achievement, and standing crop balance area.
  - **Cane Harvest Report**: Harvest Overview and Registration Overview—including farmer size classification (`Small`, `Medium`, `Large`), median and extent-weighted average yields, `A+`–`G` yield slab categorisation, harvesting cycle, crop life cycle, farmer retention/run-rate, and drip registration. (See [CANE_HARVEST_REPORT_CALCULATIONS.md](./CANE_HARVEST_REPORT_CALCULATIONS.md) for exact formulas.)
  - **Overview Report**: High-level cross-unit summary supported via API.
- **Executive Exports**: One-click **PDF** and **CSV** report downloads with charts and formatted tables.

### 3. Business Analytics Workspace (`AnalyticsView`)
- **Live Executive Analytics**: Driven by `AnalyticsService` and `ANALYTICS_KNOWLEDGE_BASE` with filters for **Crushing Season**, **Financial Year**, **Unit**, **Division**, and **Period Presets** (`FULL`, `H1`, `H2`, `Q1`–`Q4`, `CUSTOM`).
- **Comprehensive Visual Modules**: Season Progress, Target Achievement, Monthly/Weekly/Yearly Crushing & Yield Trends, Cane Conversion Funnel, Key Insights, Division-wise Performance Ranking, Balance Area & Disposal Type Breakdown, Multi-Season Comparison, Variety Performance, and Crop Loan & Operational Spend Overview.
- **PDF Export**: Full analytics dashboard export via one-click PDF generation.

### 4. Multilingual Voice Pipeline
- Supports **English, Tamil (தமிழ்), and Tanglish** speech input via `/api/transcribe` and end-to-end `/api/chat/voice`.
- Uses `whisper-large-v3` (with automatic `whisper-large-v3-turbo` fallback and domain prompting) followed by `S1Service` (`superwhisper/s1-mini` Hugging Face Space → neural Qwen fallback → deterministic speech cleanup heuristics) to strip filler words and preserve Sakthi Sugars domain terms.

### 5. Portal UX, CLI & Verification Auditing
- **Portal Login & Theme Support**: Sign-in portal (`LoginPage`), Light/Dark theme persistence, and `SettingsModal`.
- **Interactive Terminal CLI**: Query the full AI pipeline directly from the command line using `backend/cli_chat.py`.
- **Automated Verification Recorder**: Asynchronously logs every `/api/chat`, `/api/chat/voice`, and `/api/assistant/test` interaction—including generated SQL, status, per-stage latency timings, timestamp, and answer—to an Excel verification workbook (`verification_recorder.py`).

---

## Cane Management System (CMS) Schema & Knowledge Sources

The platform connects read-only to **Microsoft SQL Server (`MIS_AI`)** containing **12 live tables**, supplemented by **1 verified Annual Report Knowledge Base source**:

| Table / Source | Primary Purpose & Key Columns |
| :--- | :--- |
| `dbo.MIS_CMS_Registration` | **Authoritative Farmer & Plot Registration Master**<br>`RyotM_UID`, `PlotM_UID`, `Extent`, `season`, `location_cd`, `division`, `section`, `village`, `taluk`, `varietyname`, `PlantRatoon` (`P`/`R`), `DateOfPlantRatoon`, `PlotOverDate`, `Dripflag`, `irrigation`, `RegisteredDate`, `CropLoanFeasibility_UID`. |
| `dbo.mis_cms_weighment` | **Factory Weighbridge Cane Crushing & Supply Log**<br>`NetWeight`, `wgt_season`, `WeighmentDate`, `plottype` (Registered/Unregistered/Broker/Other Mills), `Location_cd`, `division`, `section`, `village`, `taluk`, `ryotno`, `ryotname`, `vehtype`, `har_size`, `BurntCane`, `DieselQty`, `CuttingRate`, `TransportRate`. |
| `dbo.MIS_CMS_Plotwise_Supply` | **Plot-Level Harvest, Yield & Mechanized Harvesting**<br>`FarmerNo`, `Farmer_name`, `PlotNo`, `PlotOverDate`, `season`, `Location_cd`, `Division_Name`, `Section_Name`, `Extent`, `Crushed_Qty`, `Diverted_Qty`, `Setts_Qty`, `Total_Qty`, `Harvester_flag`, `PlantSpacing`, `SpecialType`. |
| `dbo.MIS_CMS_FARMER_COUNT_DATA1` | **Daily/Periodic Active Farmer Counts & Closing Area**<br>`rep_date`, `location_cd`, `divname`, `secname`, `Opening_nos`, `Opening_extent`, `new_farmer_nos`, `discontined_nos`, `discontined_extent`, `closing_nos`, `closing_extent`. |
| `dbo.MIS_CMS_Target_data` | **Planting & Registration Targets by Division/Section**<br>`Target_Date`, `season`, `Location_CD`, `division_name`, `section_name`, `Plant_extent`, `Ratoon_extent`, `Target_To_date`, `Weekno`. |
| `dbo.MIS_CMS_MD_Registration_Review` | **Executive Monthly Standing Crop Balance Review**<br>`Rep_date`, `Location_cd`, `FY_Code`, `Monname`, `Bal_extent`. |
| `dbo.MIS_CMS_Cane_Divertion` | **Inter-Unit & External Mill Cane Diversion Log**<br>`Registered_unit_name`, `Diverted_unit_name`, `season`, `weighmentdate`, `netweight`, `division`, `section`. |
| `dbo.MIS_CMS_Plot_DisposalExtent` | **Off-Mill Plot Disposals & Field Crop Losses**<br>`Season`, `DocumentDate`, `DisposalType` (Perished, Seed Setts, Local Crushing/Jaggery, Otherwise Disposal), `odextent`, `division`, `section`, `varietyname`. |
| `dbo.MIS_CMS_Setts_Supply_Receipt` | **Seed Cane (Setts) Distribution & Transport Subsidies**<br>`Sup_season`, `Rec_Season`, `sup_docdate`, `Rec_Docdate`, `sup_Qtyintonnes`, `Rec_Qtyintonnes`, `sup_division`, `Rec_division`, `Rec_tr_subs_amount`, `SettsReceiver_RyotM_UID`. |
| `dbo.MIS_Rainfall_data` | **Command Area Weather & Rainfall Measurements**<br>`DocumentDate`, `season`, `Location_cd`, `DivShortname`, `Location`, `Rainfallcms`, `Minimumtemp`, `Maximumtemp`, `Humidity`. |
| `dbo.Trn_Date_Mst` | **Operational Calendar Master**<br>`Trn_Date`, `CrushingSeason`, `PlantingSeason`, `FinancialYear`, `PlantingWeek`. |
| `dbo.MIS_CMS_ParameterM` | **System Parameter Lookup Master**<br>`UID`, `ParametertypeM_UID`, `Parametername`, `Statusid`. |
| `Annual Report (Sugar_Data.xlsx)` *(KB)* | **Verified Historical Sugar Recovery Rates (Non-SQL KB)**<br>Official published annual recovery percentages (`2021`–`2026`), served directly from the Knowledge Base without recalculation. |

### Factory Unit Code Hierarchy (`location_cd`)
- **Unit 1 (`'SNR'`)**: Sakthinagar Branch (Appakudal, Erode District, TN)
- **Unit 2 (`'SGA'`)**: Sivaganga Branch (Padamathur, Sivaganga District, TN)
- **Unit 4 (`'MOD'`)**: Modakurichi Branch (Modakurichi, Erode District, TN)

---

## Project Structure

```text
sakthi-sugars-ai-assistant/
├── README.md                                  # Project documentation
├── CANE_HARVEST_REPORT_CALCULATIONS.md        # Detailed Cane Harvest Report math & SQL guide
├── backend/
│   ├── business/
│   │   ├── filter_service.py                  # Dynamic database-driven business filter resolver
│   │   └── knowledge.py                       # Domain routing rules & business glossary facade
│   ├── history/
│   │   ├── chat_history.py                    # PostgreSQL conversation & query persistence
│   │   └── conversation_state.py              # Multi-turn active filter & clarification state
│   ├── knowledge_base/
│   │   ├── table_registry.py                  # Lightweight central catalog of all 12 tables + Annual Report KB
│   │   ├── knowledge_retriever.py             # Question-based on-demand KB & rule retriever
│   │   ├── analytics_kb.py                    # Business Analytics KPIs, buckets & date window rules
│   │   ├── cane_harvest_report_kb.py          # Cane Harvest Report rules & yield slab definitions
│   │   ├── dashboard_knowledge_base.py        # Dashboard reporting specifications
│   │   ├── business_rules/                    # Verified cross-table domain business rules
│   │   ├── relationships/                     # Verified SQL table join relationships
│   │   ├── tables/                            # 13 per-table & recovery-rate Python KB modules
│   │   └── docs/                              # Markdown domain, schema & per-table reference docs
│   ├── llm/
│   │   ├── ollama_service.py                  # Centralized Local Ollama (qwen3.5:9B) client & health checks
│   │   ├── qwen_service.py                    # Backwards-compatible wrapper delegating to OllamaService
│   │   ├── s1_service.py                      # S1-mini / neural bilingual voice transcript normalizer
│   │   └── whisper_service.py                 # Whisper-large-v3 speech-to-text service
│   ├── orchestrator/
│   │   ├── orchestrator.py                    # Central AI query pipeline & stage latency tracking
│   │   └── question_understanding.py          # Intent classifier & multi-turn context rewriter
│   ├── schema/
│   │   ├── live_schema.json                   # Cached live schema of all 12 SQL Server tables
│   │   ├── schema_service.py                  # Live schema discovery, scoring & prompt injection
│   │   └── excel_metadata_service.py          # Optional Excel column-description metadata loader
│   ├── services/
│   │   ├── analytics_service.py               # Live SQL Server Business Analytics engine
│   │   ├── dashboard_report_service.py        # Parameterized Overview, Cane Review & Cane Harvest reports
│   │   ├── spelling_service.py                # Domain-aware sugarcane/CMS spelling corrector
│   │   └── title_generator.py                 # ChatGPT-style conversation title generator
│   ├── sql/
│   │   ├── answer_generator.py                # Mathematically grounded executive answer synthesizer
│   │   ├── executor.py                        # Read-only SQL Server query executor
│   │   └── generator.py                       # Single-table T-SQL generation prompt engine
│   ├── validation/
│   │   └── sql_validator.py                   # Read-only AST & table-allowlist SQL security gatekeeper
│   ├── visualization/
│   │   └── chart_selector.py                  # Deterministic Apache ECharts configuration selector
│   ├── cli_chat.py                            # Interactive command-line chat interface
│   ├── database.py                            # SQLAlchemy engines & connection tests (MSSQL + Postgres)
│   ├── main.py                                # FastAPI entry point & all REST API endpoints
│   ├── verification_recorder.py               # Async Excel verification auto-recorder hook
│   ├── .env.example                           # Environment variable template
│   └── test_*.py                              # Automated unit, API, filter, KB & regression test suites
│
└── frontend/
    ├── src/
    │   ├── components/
    │   │   ├── charts/                        # ChartContainer, DynamicChart, ConversationCharts, DataTable, KpiCard, ShowChartsButton
    │   │   ├── ClarificationFilter/           # Interactive multi-dimension clarification filter pills
    │   │   ├── AnalyticsView.jsx              # Executive Business Analytics workspace
    │   │   ├── DashboardView.jsx              # Executive Dashboard Reports workspace
    │   │   ├── DashboardCaneReviewTables.jsx  # Cane Review Report tables
    │   │   ├── DashboardCaneHarvestTables.jsx # Cane Harvest Report tables
    │   │   ├── DashboardReportCharts.jsx      # Executive KPIs & Dashboard ECharts
    │   │   ├── ChatInput.jsx                  # Text + voice recording input bar
    │   │   ├── ChatMessage.jsx                # Grounded AI message, SQL viewer, tables & charts
    │   │   ├── Header.jsx                     # Workspace header & theme/settings controls
    │   │   ├── Sidebar.jsx                    # Navigation & date-grouped chat history management
    │   │   ├── LoginPage.jsx                  # Portal authentication page
    │   │   ├── SettingsModal.jsx              # Application preferences modal
    │   │   ├── SuggestionCards.jsx            # Starter domain prompt cards
    │   │   └── SakthiLogo.jsx                 # Brand logo component
    │   ├── utils/
    │   │   ├── apiConfig.js                   # Relative / VITE_API_URL endpoint resolver
    │   │   ├── analyticsPdf.js                # Business Analytics PDF exporter
    │   │   ├── dashboardPdf.js                # Dashboard Report PDF & CSV exporter
    │   │   ├── spellingCorrector.js           # Client-side domain typo correction
    │   │   └── titleGenerator.js              # Client-side smart session title formatter
    │   ├── App.jsx                            # Main React application & workspace router
    │   └── main.jsx                           # Application entry point
    ├── package.json                           # Node dependencies & scripts
    └── vite.config.js                         # Vite server & /api proxy configuration
```

---

## Getting Started

### 1. Prerequisites
- **Python**: Version 3.11+
- **Node.js**: Version 18+ and `npm`
- **ODBC Driver**: [ODBC Driver 17 for SQL Server](https://learn.microsoft.com/en-us/sql/connect/odbc/download-odbc-driver-for-sql-server) installed on the host machine.
- **Local Ollama Server**: Reachable Ollama host running `qwen3.5:9b-mlx` (e.g., `http://172.16.15.50:11434`).
- **Database Access**: Network/VPN access to SQL Server (`MIS_AI`) and a PostgreSQL instance (`ssl_mis_ai`, schema `ssl_ai2`) for chat history persistence.

### 2. Backend Setup

1. Open a terminal in `backend`:
   ```powershell
   cd backend
   ```
2. Activate the virtual environment:
   ```powershell
   .venv\Scripts\activate
   ```
3. Copy `.env.example` to `.env` and fill in your environment values:
   ```powershell
   copy .env.example .env
   ```
   Key configuration variables in `backend/.env`:
   ```env
   # Microsoft SQL Server (Read-only Cane Management System)
   DB_SERVER=YOUR_DB_SERVER
   DB_PORT=1435
   DB_DATABASE=MIS_AI
   DB_DRIVER=ODBC Driver 17 for SQL Server
   DB_TRUSTED_CONNECTION=no
   DB_USER=YOUR_DB_USER
   DB_PASSWORD=YOUR_DB_PASSWORD

   # Local Ollama OpenAI-Compatible Configuration (Mac Server: qwen3.5:9b-mlx)
   LLM_PROVIDER=ollama
   OPENAI_BASE_URL=http://172.16.15.50:11434/v1
   OPENAI_MODEL=qwen3.5:9b-mlx
   OPENAI_API_KEY=ollama
   OLLAMA_BASE_URL=http://172.16.15.50:11434
   LLM_CONNECTION_TIMEOUT=15.0
   LLM_TIMEOUT=180.0
   LLM_MAX_TOKENS=768
   LLM_TEMPERATURE=0.1
   LLM_CONTEXT_WINDOW=8192
   LLM_REASONING_EFFORT=none

   # PostgreSQL Chat History Database
   POSTGRES_HOST=YOUR_POSTGRES_HOST
   POSTGRES_PORT=8012
   POSTGRES_DB=ssl_mis_ai
   POSTGRES_USER=ssl_app
   POSTGRES_PASSWORD=YOUR_POSTGRES_PASSWORD
   POSTGRES_SCHEMA=ssl_ai2

   # Hugging Face S1-mini Voice Normalization (Optional; falls back to neural/heuristics)
   HF_TOKEN=YOUR_HUGGINGFACE_TOKEN
   S1_SPACE_ID=YOUR_USERNAME/YOUR_S1_SPACE
   S1_MODEL_ID=superwhisper/s1-mini

   # Groq / OpenAI-Compatible Whisper STT (Required for voice transcription)
   OPENROUTER_API_KEY=YOUR_GROQ_OR_OPENAI_API_KEY
   OPENROUTER_BASE_URL=https://api.groq.com/openai/v1

   # Application & Verification Logging (Optional)
   ENVIRONMENT=development
   DEBUG=True
   VERIFICATION_DOCUMENT_NAME=verification document_qwen_3.5_9b.xlsx
   ```
4. Verify database connectivity:
   ```powershell
   python database.py
   ```
5. Start the FastAPI backend server:
   ```powershell
   uvicorn main:app --reload --host 0.0.0.0 --port 8000
   ```
   - API Base URL: `http://localhost:8000`
   - Interactive Swagger Docs: `http://localhost:8000/docs`
   - Optional CLI Chat Mode: `python cli_chat.py`

### 3. Frontend Setup

1. Open a new terminal in `frontend`:
   ```powershell
   cd frontend
   ```
2. Install dependencies:
   ```powershell
   npm install
   ```
3. Start the Vite development server:
   ```powershell
   npm run dev
   ```
   The web application will be accessible at `http://localhost:5173`. Vite automatically proxies `/api/*` requests to `http://127.0.0.1:8000` (see `frontend/vite.config.js`). You can override the API origin via `VITE_API_URL` if deploying separately.
4. Additional frontend scripts:
   ```powershell
   npm run build    # Production build into frontend/dist
   npm run preview  # Preview production build with /api proxy
   npm run lint     # Run Oxlint checks
   ```

---

## API Endpoints Reference

### Health & Connectivity
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Root status banner returning API version and online status. |
| `GET` | `/api/health` | Service health check reporting active LLM model and provider (`ollama`). |
| `GET` | `/api/llm/health` | Full pre-flight health check for Local Ollama (server reachability, model availability, and live test inference). |
| `GET` | `/api/db/health` | Verifies live connectivity to Microsoft SQL Server (`MIS_AI`) and PostgreSQL (`ssl_mis_ai`). |

### Conversational AI & Voice
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/chat` | Main conversational BI endpoint (filter state injection, question understanding, KB/schema retrieval, SQL generation/validation/execution, grounded answer synthesis, ECharts selection, title generation, and verification logging). |
| `POST` | `/api/transcribe` | Transcribes uploaded audio via Whisper (`whisper-large-v3`) and normalizes domain terms via S1-mini. |
| `POST` | `/api/chat/voice` | End-to-end voice query pipeline: Audio → Whisper STT → S1-mini Normalization → AI Orchestrator → Grounded Response. |
| `POST` | `/api/assistant/test` | Direct diagnostic endpoint for testing the AI Orchestrator pipeline with latency breakdown. |

### Dynamic Business Filters
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/filters/options` | Fetches database-verified options by `dimension` (`division`, `financial_year`, `season`, `month`, `unit`, `variety`, `crop_type`, `harvesting_method`) and optional `domain`. |
| `GET` | `/api/filters/state/{conversation_id}` | Returns active filters, dimensions, pending clarification, and last domain/question for a session. |
| `POST` | `/api/filters/clear/{conversation_id}` | Clears all active filters and pending clarifications for a session. |

### Executive Dashboard Reports
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/dashboard/filters` | Dynamically loads available units, divisions, years, and months from `MIS_AI`. |
| `POST` | `/api/dashboard/report` | Generates parameterized `overview`, `cane_review`, or `cane_harvest` reports for the requested unit, division, and date range. |

### Business Analytics
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/analytics/filters` | Dynamically loads available crushing seasons, financial years, units, divisions, period presets, and date ranges from `MIS_AI`. |
| `POST` | `/api/analytics/overview` | Computes live executive analytics (season progress, trends, conversion funnel, division rankings, disposal breakdown, variety performance, and crop loan/ops spend). |

### Conversation History & On-Demand Charts
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/conversations` | Lists recent conversations from PostgreSQL (`?limit=100`). |
| `GET` | `/api/history/{conversation_id}` | Retrieves full message history for a conversation from PostgreSQL. |
| `PATCH` | `/api/conversations/{conversation_id}` | Renames a saved conversation. |
| `DELETE` | `/api/conversations/{conversation_id}` | Deletes a conversation and its messages from PostgreSQL. |
| `POST` | `/api/charts/generate` | Generates optimal ECharts configuration on demand for supplied query rows and columns. |
| `GET` | `/api/conversations/{conversation_id}/charts` | Reconstructs all chartable visualizations across an entire conversation for the **Show Charts** deck. |

### Schema & SQL Diagnostics
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/schema` | Returns the full discovered schema of `MIS_AI`. |
| `POST` | `/api/schema/relevant` | Returns top-k relevant tables and formatted schema context for a natural language question. |
| `POST` | `/api/sql/generate` | Generates a T-SQL query for a question without executing it. |
| `POST` | `/api/sql/validate` | Validates a SQL query against read-only AST rules and allowlisted tables. |
| `POST` | `/api/sql/execute` | Validates and executes a read-only SQL query against SQL Server (`MIS_AI`). |

---

## Running Test Suites

Run automated test suites from `backend/` using the virtual environment:

| Test Suite | Command |
| :--- | :--- |
| **Database Connectivity** | `.venv\Scripts\python.exe test_db.py` |
| **Modular Knowledge Base** | `.venv\Scripts\python.exe test_modular_knowledge_base.py` |
| **Dynamic Business Filters (12 Scenarios)** | `.venv\Scripts\python.exe test_dynamic_business_filters.py` |
| **All Dynamic Services** | `.venv\Scripts\python.exe test_all_dynamic_services.py` |
| **Dashboard Report API** | `.venv\Scripts\python.exe test_dashboard_api.py` |
| **Business Analytics API** | `.venv\Scripts\python.exe test_analytics_api.py` |
| **Historical Recovery Rate Domain** | `.venv\Scripts\python.exe test_historical_recovery_rate.py` |
| **Chart & Visualization Selection** | `.venv\Scripts\python.exe test_visualization.py` |
| **S1-mini Voice Normalization** | `.venv\Scripts\python.exe test_s1.py` |
| **API Integration Tests** | `.venv\Scripts\python.exe test_integration_api.py` |
| **Ollama / Migration Scenarios** | `.venv\Scripts\python.exe test_migration_scenarios.py` |
| **End-to-End Regression Suite** | `.venv\Scripts\python.exe test_regression_all.py` |

---

## Additional Documentation

- [Cane Harvest Report Calculation Guide](./CANE_HARVEST_REPORT_CALCULATIONS.md) — Exact farmer classification, median/weighted yield, and `A+`–`G` yield slab calculation logic.
- [Domain & Business Rules](./backend/knowledge_base/docs/DOMAIN_AND_BUSINESS_RULES.md) — Core Sakthi Sugars CMS terminology and analytical rules.
- [Schema Relationships](./backend/knowledge_base/docs/SCHEMA_RELATIONSHIPS.md) — Verified join keys and relationships across `MIS_AI` tables.

---

## License & Confidentiality

Internal software property of **Sakthi Sugars Limited**. All rights reserved. Contains proprietary agricultural business logic, database schemas, and factory reporting structures.
