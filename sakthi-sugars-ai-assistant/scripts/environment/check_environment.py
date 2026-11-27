#!/usr/bin/env python3
"""
====================================================================
Sakthi Sugars AI Assistant - Comprehensive Environment Validator
====================================================================
Validates all cross-platform dependencies, runtimes, drivers,
database connections, LLM hosts, ports, and configuration files.

Supported OS: Windows 10/11, macOS (Intel & Apple Silicon), Linux
Usage:
    python check_environment.py
====================================================================
"""

import importlib.util
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

# Determine project directories
SCRIPT_DIR = Path(__file__).resolve().parent
if (SCRIPT_DIR / "backend").exists() and (SCRIPT_DIR / "frontend").exists():
    PROJECT_ROOT = SCRIPT_DIR
elif (SCRIPT_DIR / "sakthi-sugars-ai-assistant").exists():
    PROJECT_ROOT = SCRIPT_DIR / "sakthi-sugars-ai-assistant"
else:
    PROJECT_ROOT = SCRIPT_DIR

BACKEND_DIR = PROJECT_ROOT / "backend"
FRONTEND_DIR = PROJECT_ROOT / "frontend"
ENV_FILE = BACKEND_DIR / ".env"

# Terminal Formatting
IS_TTY = sys.stdout.isatty()
GREEN = "\033[92m" if IS_TTY else ""
RED = "\033[91m" if IS_TTY else ""
YELLOW = "\033[93m" if IS_TTY else ""
BLUE = "\033[94m" if IS_TTY else ""
BOLD = "\033[1m" if IS_TTY else ""
RESET = "\033[0m" if IS_TTY else ""

OK_MARK = f"{GREEN}[✓]{RESET}"
FAIL_MARK = f"{RED}[✗]{RESET}"
WARN_MARK = f"{YELLOW}[!]{RESET}"
INFO_MARK = f"{BLUE}[i]{RESET}"

results = {
    "passed": 0,
    "failed": 0,
    "warnings": 0,
}


def log_pass(msg: str):
    results["passed"] += 1
    print(f"  {OK_MARK} {msg}")


def log_fail(msg: str):
    results["failed"] += 1
    print(f"  {FAIL_MARK} {msg}")


def log_warn(msg: str):
    results["warnings"] += 1
    print(f"  {WARN_MARK} {msg}")


def log_info(msg: str):
    print(f"  {INFO_MARK} {msg}")


def section(title: str):
    print(f"\n{BOLD}{'=' * 65}")
    print(f"  {title}")
    print(f"{'=' * 65}{RESET}")


# --------------------------------------------------------------------
# 1. Host OS & Hardware Architecture
# --------------------------------------------------------------------
def check_os():
    section("1. Operating System & Host Architecture")
    os_name = platform.system()
    os_rel = platform.release()
    arch = platform.machine()
    py_arch = platform.architecture()[0]

    log_pass(f"Host OS: {os_name} {os_rel} ({arch})")
    log_info(f"Python Architecture: {py_arch}")

    if os_name == "Darwin":
        if arch in ("arm64", "aarch64"):
            log_pass("Apple Silicon Mac (M-Series) detected - Hardware Metal acceleration supported.")
        else:
            log_info("Intel Mac detected.")
    elif os_name == "Windows":
        log_pass("Windows OS detected.")
    else:
        log_info(f"Unix/Linux-based OS detected: {os_name}")


# --------------------------------------------------------------------
# 2. Python Runtime Environment
# --------------------------------------------------------------------
def check_python():
    section("2. Python Runtime & Virtual Environment")
    ver = sys.version_info
    v_str = f"{ver.major}.{ver.minor}.{ver.micro}"

    if ver.major == 3 and ver.minor >= 11:
        log_pass(f"Python version: {v_str} (>= 3.11 required)")
    else:
        log_fail(f"Python version: {v_str} (Requires Python >= 3.11, < 3.12 recommended)")

    # Check virtual environment
    in_venv = sys.prefix != sys.base_prefix or "VIRTUAL_ENV" in os.environ
    if in_venv:
        log_pass(f"Active Virtual Environment: {sys.prefix}")
    else:
        log_warn("Running outside a virtual environment! Recommended: activate .venv first.")


# --------------------------------------------------------------------
# 3. Python Backend Dependencies
# --------------------------------------------------------------------
def check_python_packages():
    section("3. Python Backend Packages")
    required_packages = [
        ("fastapi", "FastAPI Core Web Framework"),
        ("uvicorn", "Uvicorn ASGI Server"),
        ("pydantic", "Pydantic v2 Data Validation"),
        ("sqlalchemy", "SQLAlchemy ORM & Engine"),
        ("pyodbc", "pyodbc SQL Server Driver"),
        ("psycopg2", "psycopg2 PostgreSQL Driver"),
        ("openai", "OpenAI / Ollama Client SDK"),
        ("sqlglot", "SQLGlot Read-Only AST Validator"),
        ("dotenv", "python-dotenv Config Loader"),
        ("openpyxl", "openpyxl Excel Logging Engine"),
    ]

    for mod_name, desc in required_packages:
        spec = importlib.util.find_spec(mod_name)
        if spec is not None:
            try:
                mod = importlib.import_module(mod_name)
                m_ver = getattr(mod, "__version__", "installed")
                log_pass(f"{desc} ({mod_name}=={m_ver})")
            except Exception as e:
                log_warn(f"{desc} ({mod_name} installed, import warning: {e})")
        else:
            # Check for psycopg2-binary fallback
            if mod_name == "psycopg2":
                spec_bin = importlib.util.find_spec("psycopg2")
                if spec_bin:
                    log_pass(f"{desc} (psycopg2-binary)")
                    continue
            log_fail(f"Missing required package: {mod_name} ({desc}) -> Run: pip install -r backend/requirements.txt")

    # Check HTTP client (httpx or httpx2)
    spec_hx = importlib.util.find_spec("httpx") or importlib.util.find_spec("httpx2")
    if spec_hx:
        log_pass(f"Async HTTP Client ({spec_hx.name})")
    else:
        log_fail("Missing HTTP Client: Neither 'httpx' nor 'httpx2' found.")

    # Optional packages
    section("3.1 Optional Python Add-ons")
    opt_packages = [
        ("requests", "Requests HTTP Library (for verification benchmark runner)"),
        ("gradio_client", "Gradio Client (for remote HF Space S1-mini normalizer)"),
        ("sentence_transformers", "SentenceTransformers (alternative local embedding provider)"),
    ]
    for mod_name, desc in opt_packages:
        spec = importlib.util.find_spec(mod_name)
        if spec is not None:
            log_pass(f"Installed: {desc}")
        else:
            log_info(f"Optional: {mod_name} not installed ({desc})")


# --------------------------------------------------------------------
# 4. Node.js, npm & Frontend Dependencies
# --------------------------------------------------------------------
def check_node_and_frontend():
    section("4. Node.js, npm & Frontend Environment")

    # Node.js check
    try:
        node_cmd = "node" if platform.system() != "Windows" else (shutil.which("node") or "node")
        node_out = subprocess.check_output([node_cmd, "-v"], stderr=subprocess.STDOUT, text=True).strip()
        log_pass(f"Node.js installed: {node_out}")
    except (FileNotFoundError, subprocess.SubprocessError):
        log_fail("Node.js is not installed or not found in system PATH. Install Node >= 18.")

    # npm check
    try:
        npm_cmd = "npm" if platform.system() != "Windows" else (shutil.which("npm") or "npm.cmd")
        npm_out = subprocess.check_output([npm_cmd, "-v"], stderr=subprocess.STDOUT, text=True, shell=(platform.system() == "Windows")).strip()
        log_pass(f"npm installed: v{npm_out}")
    except (FileNotFoundError, subprocess.SubprocessError):
        log_fail("npm is not installed or not found in system PATH.")

    # Check frontend package.json & node_modules
    pkg_json = FRONTEND_DIR / "package.json"
    if pkg_json.exists():
        log_pass(f"Found frontend/package.json at: {pkg_json.name}")
    else:
        log_fail(f"Missing frontend/package.json at: {pkg_json}")

    node_modules = FRONTEND_DIR / "node_modules"
    if node_modules.exists() and any(node_modules.iterdir()):
        log_pass("frontend/node_modules directory present.")
        # Check vital frontend libraries
        vital_pkgs = ["react", "react-dom", "echarts", "echarts-for-react", "lucide-react", "vite"]
        missing_vital = [p for p in vital_pkgs if not (node_modules / p).exists()]
        if not missing_vital:
            log_pass("All primary frontend packages present (React, ECharts, Lucide, Vite).")
        else:
            log_warn(f"Some frontend packages missing in node_modules: {missing_vital} -> Run: npm install")
    else:
        log_fail("frontend/node_modules is missing or empty! Run: cd frontend && npm install")


# --------------------------------------------------------------------
# 5. Environment Variables & Secrets Inspection
# --------------------------------------------------------------------
def check_configuration():
    section("5. Environment Variables & Configuration Files")

    if not ENV_FILE.exists():
        log_fail(f"Missing backend configuration: {ENV_FILE}")
        log_info(f"Resolution: Copy '{BACKEND_DIR / '.env.example'}' to '{ENV_FILE}' and fill in values.")
        return {}

    log_pass(f"Environment configuration file exists: {ENV_FILE.name}")

    # Parse .env key-values
    env_vars = {}
    with open(ENV_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env_vars[k.strip()] = v.strip().strip('"').strip("'")

    vital_keys = [
        ("DB_SERVER", "SQL Server Host / IP"),
        ("DB_DATABASE", "SQL Server Database (MIS_AI)"),
        ("DB_USER", "SQL Server User"),
        ("POSTGRES_HOST", "PostgreSQL Host"),
        ("POSTGRES_DB", "PostgreSQL Database (ssl_mis_ai)"),
        ("LLM_PROVIDER", "LLM Provider (ollama)"),
        ("OPENAI_MODEL", "LLM Model (qwen3.5:9B)"),
    ]

    for k, desc in vital_keys:
        val = env_vars.get(k)
        if not val:
            log_fail(f"Missing required variable: {k} ({desc})")
        elif "YOUR_" in val:
            log_warn(f"Placeholder detected for {k}: '{val}' - Update with actual credentials.")
        else:
            log_pass(f"Configured {k}: {desc}")

    # Check offline schema cache
    schema_cache = BACKEND_DIR / "schema" / "live_schema.json"
    if schema_cache.exists():
        log_pass("Cached SQL Server schema file present (schema/live_schema.json).")
    else:
        log_warn("schema/live_schema.json missing! Offline schema resolution will use code fallback.")

    return env_vars


# --------------------------------------------------------------------
# 6. Microsoft ODBC Driver for SQL Server
# --------------------------------------------------------------------
def check_odbc_driver(env_vars: dict):
    section("6. SQL Server ODBC Driver")
    configured_driver = env_vars.get("DB_DRIVER", "ODBC Driver 17 for SQL Server")

    try:
        import pyodbc
        available_drivers = pyodbc.drivers()
        log_info(f"ODBC Drivers registered on host OS: {available_drivers}")

        has_driver = any("ODBC Driver" in d and "SQL Server" in d for d in available_drivers)
        exact_match = any(configured_driver.lower() in d.lower() for d in available_drivers)

        if exact_match:
            log_pass(f"Configured driver '{configured_driver}' is installed and verified.")
        elif has_driver:
            matching = [d for d in available_drivers if "SQL Server" in d]
            log_warn(f"Configured driver '{configured_driver}' not found, but alternatives exist: {matching}")
            log_info(f"Resolution: Update DB_DRIVER in backend/.env to match one of {matching}")
        else:
            log_fail("No Microsoft ODBC Driver for SQL Server detected on this machine!")
            if platform.system() == "Darwin":
                log_info("Install on macOS via Homebrew: brew install msodbcsql17 mssql-tools")
            elif platform.system() == "Windows":
                log_info("Install on Windows: Download 'ODBC Driver 17 for SQL Server' from Microsoft.")
    except Exception as e:
        log_fail(f"Unable to query pyodbc drivers: {e}")


# --------------------------------------------------------------------
# 7. Live Database Connectivity Tests
# --------------------------------------------------------------------
def check_database_connections(env_vars: dict):
    section("7. Database Connectivity")

    # 1. SQL Server
    db_server = env_vars.get("DB_SERVER", "")
    if not db_server or "YOUR_" in db_server:
        log_warn("SQL Server connection skipped: DB_SERVER not configured.")
    else:
        try:
            sys.path.insert(0, str(BACKEND_DIR))
            from database import create_db_engine
            from sqlalchemy import text

            engine = create_db_engine()
            with engine.connect() as conn:
                res = conn.execute(text("SELECT DB_NAME() AS db, @@SERVERNAME AS srv")).fetchone()
                log_pass(f"SQL Server Connected! Database: '{res[0]}', Server: '{res[1]}'")
        except Exception as e:
            log_fail(f"SQL Server connection failed: {e}")
            log_info("Verify network/VPN route to SQL Server and credentials in backend/.env.")

    # 2. PostgreSQL
    pg_host = env_vars.get("POSTGRES_HOST", "")
    if not pg_host or "YOUR_" in pg_host:
        log_warn("PostgreSQL connection skipped: POSTGRES_HOST not configured.")
    else:
        try:
            sys.path.insert(0, str(BACKEND_DIR))
            from database import create_postgres_engine
            from sqlalchemy import text

            engine_pg = create_postgres_engine()
            with engine_pg.connect() as conn:
                res = conn.execute(text("SELECT current_database(), current_user")).fetchone()
                log_pass(f"PostgreSQL Connected! Database: '{res[0]}', User: '{res[1]}'")
        except Exception as e:
            log_warn(f"PostgreSQL connection unavailable: {e}")
            log_info("Chat history will run in offline fallback mode if PostgreSQL is unreachable.")


# --------------------------------------------------------------------
# 8. Local Ollama LLM Connectivity Tests
# --------------------------------------------------------------------
def check_llm_connectivity(env_vars: dict):
    section("8. Local Ollama LLM Service")
    ollama_url = env_vars.get("OLLAMA_BASE_URL", "http://172.16.15.50:11434").rstrip("/")
    target_model = env_vars.get("OPENAI_MODEL", "qwen3.5:9b-mlx")

    tags_endpoint = f"{ollama_url}/api/tags"
    try:
        req = Request(tags_endpoint, headers={"User-Agent": "SakthiSugarsEnvironmentChecker/1.0"})
        with urlopen(req, timeout=5.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            models = [m.get("name") for m in data.get("models", [])]
            log_pass(f"Ollama server reachable at: {ollama_url}")
            log_info(f"Available Ollama models: {models}")

            # Check target model
            model_found = any(target_model.lower() in m.lower() for m in models)
            if model_found:
                log_pass(f"Configured model '{target_model}' is pulled and ready.")
            else:
                log_fail(f"Configured model '{target_model}' not found on Ollama server!")
                log_info(f"Resolution: Run 'ollama pull {target_model}' on the Ollama host.")

            # Check semantic cache embedding model
            emb_model = env_vars.get("SEMANTIC_CACHE_EMBEDDING_MODEL", "bge-m3:latest")
            emb_found = any(emb_model.lower() in m.lower() for m in models)
            if emb_found:
                log_pass(f"Semantic Cache embedding model '{emb_model}' is pulled.")
            else:
                log_warn(f"Embedding model '{emb_model}' not found. Run 'ollama pull {emb_model}'.")

    except URLError as e:
        log_fail(f"Unable to reach Ollama server at {ollama_url} ({e})")
        log_info("Resolution: Start Ollama ('ollama serve') or check OLLAMA_BASE_URL in backend/.env.")
    except Exception as e:
        log_fail(f"Ollama health check error: {e}")


# --------------------------------------------------------------------
# 9. Port Availability
# --------------------------------------------------------------------
def check_port_open(port: int) -> bool:
    """Returns True if the port is currently available (free)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        res = s.connect_ex(("127.0.0.1", port))
        return res != 0


def check_ports():
    section("9. Network Port Availability")
    ports = [
        (8002, "FastAPI Backend Server"),
        (5716, "Vite Frontend Development Server"),
    ]

    for port, name in ports:
        if check_port_open(port):
            log_pass(f"Port {port} is free for {name}.")
        else:
            log_warn(f"Port {port} is currently IN USE. A previous instance of {name} may be running.")


# --------------------------------------------------------------------
# MAIN EXECUTION & SUMMARY REPORT
# --------------------------------------------------------------------
def main():
    print(f"\n{BOLD}{BLUE}{'#' * 65}")
    print("  SAKTHI SUGARS AI ASSISTANT - ENVIRONMENT AUDIT & VALIDATION")
    print(f"{'#' * 65}{RESET}\n")

    check_os()
    check_python()
    check_python_packages()
    check_node_and_frontend()
    env_vars = check_configuration()
    check_odbc_driver(env_vars)
    check_database_connections(env_vars)
    check_llm_connectivity(env_vars)
    check_ports()

    # Final Summary Banner
    print(f"\n{BOLD}{'=' * 65}")
    print("  AUDIT SUMMARY")
    print(f"{'=' * 65}{RESET}")
    print(f"  {GREEN}Passed Checks  : {results['passed']}{RESET}")
    print(f"  {YELLOW}Warnings       : {results['warnings']}{RESET}")
    print(f"  {RED}Failed Checks  : {results['failed']}{RESET}")
    print(f"{BOLD}{'=' * 65}{RESET}")

    if results["failed"] == 0 and results["warnings"] == 0:
        print(f"\n{GREEN}{BOLD}✓ CONGRATULATIONS! Environment is 100% ready to run Sakthi Sugars AI Assistant.{RESET}\n")
        return 0
    elif results["failed"] == 0:
        print(f"\n{YELLOW}{BOLD}! SYSTEM READY WITH NOTICES: Review the warnings above before starting.{RESET}\n")
        return 0
    else:
        print(f"\n{RED}{BOLD}✗ CRITICAL ISSUES DETECTED: Resolve the failed checks above before running the app.{RESET}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
