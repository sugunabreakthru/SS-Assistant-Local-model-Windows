"""
Centralized LLM Service for Sakthi Sugars AI Assistant
Powered by Local Ollama (qwen3.5:9B) via OpenAI-Compatible API (/v1).

Performance Optimizations:
- Persistent HTTP connection pooling with keep-alive & transient disconnect retry
- Enforced keep_alive ("24h") to keep model pinned in memory without unloading
- Explicit thinking deactivation (reasoning_effort: none / think: false) for immediate response generation
- Tuned context window (num_ctx=4096) and batch size (num_batch=512)
- High-performance token-by-token streaming (SSE generator)
- Real-time perf_counter instrumentation & performance reporting
"""

import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, AsyncGenerator, Generator, Optional

from dotenv import load_dotenv
from openai import APIConnectionError, APITimeoutError, OpenAI, Timeout

try:
    import httpx as _httpx
except ImportError:
    _httpx = None

_TIMEOUT_EXCEPTIONS: tuple[type[BaseException], ...] = (
    (APITimeoutError, _httpx.ReadTimeout, _httpx.TimeoutException)
    if _httpx is not None
    else (APITimeoutError,)
)
_CONNECT_EXCEPTIONS: tuple[type[BaseException], ...] = (
    (APIConnectionError, _httpx.ConnectError, _httpx.ConnectTimeout)
    if _httpx is not None
    else (APIConnectionError,)
)

# ==========================================================
# Environment Configuration
# ==========================================================

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"

load_dotenv(ENV_FILE, override=True)

logger = logging.getLogger("sakthi_ai.llm")

# Provider settings
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").strip().lower()

OPENAI_BASE_URL = (
    os.getenv("OPENAI_BASE_URL")
    or "http://172.16.12.50:11434/v1"
).strip().strip('"').strip("'").rstrip("/")

OPENAI_MODEL = (
    os.getenv("OPENAI_MODEL")
    or "qwen3.5:9B"
).strip().strip('"').strip("'")

OPENAI_API_KEY = (
    os.getenv("OPENAI_API_KEY")
    or "ollama"
).strip().strip('"').strip("'")

OLLAMA_BASE_URL = (
    os.getenv("OLLAMA_BASE_URL")
    or "http://172.16.12.50:11434"
).strip().strip('"').strip("'").rstrip("/")

# Timeout configurations
try:
    CONNECTION_TIMEOUT = float(os.getenv("LLM_CONNECTION_TIMEOUT", "15.0"))
except ValueError:
    CONNECTION_TIMEOUT = 15.0

try:
    GENERATION_TIMEOUT = float(os.getenv("LLM_TIMEOUT", os.getenv("LLM_GENERATION_TIMEOUT", "180.0")))
except ValueError:
    GENERATION_TIMEOUT = 180.0

try:
    DEFAULT_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "256"))
except ValueError:
    DEFAULT_MAX_TOKENS = 256

try:
    DEFAULT_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.0"))
except ValueError:
    DEFAULT_TEMPERATURE = 0.0

try:
    DEFAULT_CONTEXT_WINDOW = int(
        os.getenv("LLM_CONTEXT_WINDOW", os.getenv("OLLAMA_NUM_CTX", "4096"))
    )
    if DEFAULT_CONTEXT_WINDOW <= 0:
        DEFAULT_CONTEXT_WINDOW = 4096
except ValueError:
    DEFAULT_CONTEXT_WINDOW = 4096

DEFAULT_KEEP_ALIVE = (os.getenv("LLM_KEEP_ALIVE", "24h") or "24h").strip()
try:
    DEFAULT_NUM_BATCH = int(os.getenv("OLLAMA_NUM_BATCH", "512"))
except ValueError:
    DEFAULT_NUM_BATCH = 512

try:
    DEFAULT_NUM_THREAD = int(os.getenv("OLLAMA_NUM_THREAD", "0"))
except ValueError:
    DEFAULT_NUM_THREAD = 0

DEFAULT_REASONING_EFFORT = (os.getenv("LLM_REASONING_EFFORT", "none") or "none").strip().lower()


# ==========================================================
# Custom Exceptions
# ==========================================================

class OllamaServiceError(RuntimeError):
    """Base exception for local Ollama service failures."""
    pass


class OllamaConnectionError(OllamaServiceError):
    """Raised when the local Ollama server cannot be reached."""
    pass


class OllamaModelNotFoundError(OllamaServiceError):
    """Raised when the specified model is not hosted on the Ollama server."""
    pass


class OllamaInferenceTimeout(OllamaServiceError):
    """Raised when generation times out."""
    pass


# ==========================================================
# Centralized Ollama LLM Service
# ==========================================================

class OllamaService:
    """
    Centralized LLM service connecting to locally hosted Qwen 3.5 9B on Ollama.
    Implements optimized chat completions and streaming with strict internal hosting rules.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        model_name: Optional[str] = None,
        api_key: Optional[str] = None,
        ollama_base_url: Optional[str] = None,
        connection_timeout: Optional[float] = None,
        generation_timeout: Optional[float] = None,
        default_max_tokens: Optional[int] = None,
        default_temperature: Optional[float] = None,
        default_context_window: Optional[int] = None,
        keep_alive: Optional[str] = None,
        num_batch: Optional[int] = None,
        num_thread: Optional[int] = None,
        reasoning_effort: Optional[str] = None,
    ):
        self.base_url = (base_url or OPENAI_BASE_URL).rstrip("/")
        self.model = model_name or OPENAI_MODEL
        self.api_key = api_key or OPENAI_API_KEY
        self.ollama_base_url = (ollama_base_url or OLLAMA_BASE_URL).rstrip("/")
        self.connection_timeout = connection_timeout or CONNECTION_TIMEOUT
        self.generation_timeout = generation_timeout or GENERATION_TIMEOUT
        self.default_max_tokens = default_max_tokens or DEFAULT_MAX_TOKENS
        self.default_temperature = default_temperature if default_temperature is not None else DEFAULT_TEMPERATURE
        self.default_context_window = (
            default_context_window if default_context_window is not None else DEFAULT_CONTEXT_WINDOW
        )
        self.keep_alive = keep_alive or DEFAULT_KEEP_ALIVE
        self.num_batch = num_batch or DEFAULT_NUM_BATCH
        self.num_thread = num_thread if num_thread is not None else DEFAULT_NUM_THREAD
        self.reasoning_effort = reasoning_effort if reasoning_effort is not None else DEFAULT_REASONING_EFFORT

        # Metrics from the last inference call
        self.last_metrics: dict[str, Any] = {}

        # Health status cache (60s TTL to prevent hammering /api/tags on every call)
        self._last_health_check_time = 0.0
        self._cached_health_ok = False
        self._health_cache_ttl = 60.0

        # OpenAI Client with custom timeout (retained for backwards compatibility)
        http_timeout = Timeout(
            connect=self.connection_timeout,
            read=self.generation_timeout,
            write=30.0,
            pool=30.0,
        )
        self.client = OpenAI(
            base_url=self.base_url,
            api_key=self.api_key,
            timeout=http_timeout,
            max_retries=1,
        )

        # Persistent HTTP client with connection pooling and keep-alive
        self._limits = (
            _httpx.Limits(max_keepalive_connections=10, max_connections=20, keepalive_expiry=60.0)
            if _httpx is not None
            else None
        )
        self._http_client = self._create_http_client()
        self._async_http_client: Optional[_httpx.AsyncClient] = None

        logger.info(
            "OllamaService initialized: base_url=%s, model=%s, keep_alive=%s, "
            "connect_timeout=%.1fs, gen_timeout=%.1fs, temp=%.2f, max_tokens=%d, num_ctx=%d, num_batch=%d",
            self.base_url,
            self.model,
            self.keep_alive,
            self.connection_timeout,
            self.generation_timeout,
            self.default_temperature,
            self.default_max_tokens,
            self.default_context_window,
            self.num_batch,
        )

    def _create_http_client(self) -> Optional["_httpx.Client"]:
        if _httpx is None:
            return None
        return _httpx.Client(
            limits=self._limits,
            timeout=_httpx.Timeout(
                connect=self.connection_timeout,
                read=self.generation_timeout,
                write=30.0,
                pool=30.0,
            ),
        )

    def _get_http_client(self, recreate: bool = False) -> Optional["_httpx.Client"]:
        """Get or recreate persistent HTTP client."""
        if _httpx is None:
            return None
        if recreate or self._http_client is None or getattr(self._http_client, "is_closed", False):
            if self._http_client is not None:
                try:
                    self._http_client.close()
                except Exception:
                    pass
            self._http_client = self._create_http_client()
        return self._http_client

    def _get_async_http_client(self) -> Optional["_httpx.AsyncClient"]:
        """Get or create async persistent HTTP client for streaming."""
        if _httpx is None:
            return None
        if self._async_http_client is None or getattr(self._async_http_client, "is_closed", False):
            self._async_http_client = _httpx.AsyncClient(
                limits=self._limits,
                timeout=_httpx.Timeout(
                    connect=self.connection_timeout,
                    read=self.generation_timeout,
                    write=30.0,
                    pool=30.0,
                ),
            )
        return self._async_http_client

    # ------------------------------------------------------
    # Server & Model Connectivity Verification
    # ------------------------------------------------------

    def check_server_connectivity(self, timeout: Optional[float] = None) -> tuple[bool, str]:
        """Verify that the internal Ollama server is reachable via OpenAI-compatible HTTP endpoint."""
        to = timeout or self.connection_timeout
        check_url = f"{self.base_url}/models"
        headers = {
            "User-Agent": "SakthiSugarsAI/1.0",
            "Authorization": f"Bearer {self.api_key}",
        }
        try:
            req = urllib.request.Request(check_url, headers=headers)
            with urllib.request.urlopen(req, timeout=to) as resp:
                if resp.status == 200:
                    return True, "Ollama OpenAI-compatible server is reachable and responding."
                return False, f"Ollama server returned HTTP {resp.status} on /v1/models."
        except urllib.error.URLError as exc:
            # Fallback check against native /api/tags if /v1/models had network issue
            try:
                native_tags_url = f"{self.ollama_base_url}/api/tags"
                req_native = urllib.request.Request(native_tags_url, headers={"User-Agent": "SakthiSugarsAI/1.0"})
                with urllib.request.urlopen(req_native, timeout=to) as resp_native:
                    if resp_native.status == 200:
                        return True, "Ollama server is reachable and responding via native API."
            except Exception:
                pass

            # Failover: If remote host is unreachable, try local host (127.0.0.1:11434)
            if "127.0.0.1" not in self.base_url and "localhost" not in self.base_url:
                try:
                    local_test_url = "http://127.0.0.1:11434/api/tags"
                    req_local = urllib.request.Request(local_test_url, headers={"User-Agent": "SakthiSugarsAI/1.0"})
                    with urllib.request.urlopen(req_local, timeout=1.5) as resp_local:
                        if resp_local.status == 200:
                            logger.info("Remote Ollama server offline. Automatically switched to local Ollama server at 127.0.0.1:11434.")
                            self.base_url = "http://127.0.0.1:11434/v1"
                            self.ollama_base_url = "http://127.0.0.1:11434"
                            if self._http_client is not None:
                                try:
                                    self._http_client.close()
                                except Exception:
                                    pass
                                self._http_client = self._create_http_client()
                            return True, "Ollama server reachable via localhost failover."
                except Exception:
                    pass

            msg = (
                f"Cannot connect to internal Ollama server at {self.base_url} ({self.ollama_base_url}). "
                f"Reason: {exc.reason}. Please verify the internal server is online and Ollama is running."
            )
            return False, msg
        except Exception as exc:
            return False, f"Connection error: {exc}"

    def check_model_availability(self, timeout: Optional[float] = None) -> tuple[bool, list[str], str]:
        """Verify that the configured model (e.g. qwen3.5:9b-mlx) exists on the Ollama server."""
        to = timeout or self.connection_timeout
        models: list[str] = []
        models_url = f"{self.base_url}/models"
        headers = {
            "User-Agent": "SakthiSugarsAI/1.0",
            "Authorization": f"Bearer {self.api_key}",
        }
        try:
            req = urllib.request.Request(models_url, headers=headers)
            with urllib.request.urlopen(req, timeout=to) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                models = [m.get("id", "") for m in data.get("data", []) if m.get("id")]
        except Exception:
            # Fallback to query native tags
            tags_url = f"{self.ollama_base_url}/api/tags"
            try:
                req_native = urllib.request.Request(tags_url, headers={"User-Agent": "SakthiSugarsAI/1.0"})
                with urllib.request.urlopen(req_native, timeout=to) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
            except Exception as exc:
                return False, [], f"Failed to query available models from Ollama at {self.base_url}: {exc}"

        target_lower = self.model.lower()
        matched = any(m.lower() == target_lower for m in models)
        if matched:
            return True, models, f"Model '{self.model}' is available on the internal Ollama server."

        # Failover: if configured model not found on local server, select available Qwen model
        qwen_candidates = [m for m in models if "qwen" in m.lower()]
        if qwen_candidates:
            preferred = [m for m in qwen_candidates if "4b" in m.lower()] or qwen_candidates
            old_model = self.model
            self.model = preferred[0]
            logger.info(f"Model '{old_model}' not found on {self.ollama_base_url}. Using available '{self.model}'.")
            return True, models, f"Model '{self.model}' selected from available models: {models}"

        return False, models, f"Model '{self.model}' not found in installed models: {models}"

    def _build_payload(
        self,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
        context_window: int,
        stream: bool = False,
    ) -> dict[str, Any]:
        """Build standard OpenAI-compatible `/v1/chat/completions` payload."""
        options: dict[str, Any] = {
            "num_ctx": context_window,
            "num_batch": self.num_batch,
        }
        if self.num_thread > 0:
            options["num_thread"] = self.num_thread

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": stream,
            "options": options,
        }
        if self.keep_alive:
            payload["keep_alive"] = self.keep_alive
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort

        return payload

    def _post_ollama_chat(
        self,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
        context_window: int,
        timeout: Optional[float] = None,
    ) -> dict[str, Any]:
        """
        Execute a chat request against Ollama's OpenAI-compatible `/v1/chat/completions` endpoint.
        Uses persistent HTTP client with keep-alive and auto-reconnect.
        """
        chat_url = f"{self.base_url}/chat/completions"
        payload = self._build_payload(
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            context_window=context_window,
            stream=False,
        )
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
            "User-Agent": "SakthiSugarsAI/1.0",
        }

        client = self._get_http_client()
        if client is not None:
            req_kwargs: dict[str, Any] = {"json": payload, "headers": headers}
            if timeout is not None:
                req_kwargs["timeout"] = _httpx.Timeout(
                    connect=self.connection_timeout,
                    read=timeout,
                    write=30.0,
                    pool=30.0,
                )
            try:
                resp = client.post(chat_url, **req_kwargs)
                resp.raise_for_status()
                return resp.json()
            except (_httpx.ConnectError, _httpx.RemoteProtocolError, _httpx.NetworkError) as retry_exc:
                # If persistent socket was closed by remote server, recreate client once and retry
                logger.warning(f"Ollama connection dropped ({retry_exc}). Reconnecting with fresh socket...")
                client = self._get_http_client(recreate=True)
                if client is not None:
                    resp = client.post(chat_url, **req_kwargs)
                    resp.raise_for_status()
                    return resp.json()
                raise

        # Fallback to standard urllib
        req = urllib.request.Request(
            chat_url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
        )
        with urllib.request.urlopen(req, timeout=timeout or self.generation_timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_inference(self, timeout: Optional[float] = None) -> tuple[bool, str, float]:
        """Verify inference capability with a minimal prompt."""
        t0 = time.time()
        try:
            response = self._post_ollama_chat(
                messages=[{"role": "user", "content": "Respond with PONG only."}],
                temperature=self.default_temperature,
                max_tokens=30,
                context_window=self.default_context_window,
                timeout=timeout,
            )
            latency_ms = (time.time() - t0) * 1000.0
            content = self._extract_response_content(response)
            return True, content, round(latency_ms, 2)
        except Exception as exc:
            latency_ms = (time.time() - t0) * 1000.0
            return False, str(exc), round(latency_ms, 2)

    def get_health_status(self) -> dict[str, Any]:
        """Comprehensive health-check for /api/llm/health endpoint."""
        server_ok, server_msg = self.check_server_connectivity()
        model_ok, available_models, model_msg = (False, [], "Server unreachable")
        inference_ok, inference_msg, latency_ms = (False, "Skipped due to server/model failure", 0.0)

        if server_ok:
            model_ok, available_models, model_msg = self.check_model_availability()
            if model_ok:
                inference_ok, inference_msg, latency_ms = self.test_inference(timeout=30.0)

        is_healthy = server_ok and model_ok and inference_ok

        return {
            "status": "healthy" if is_healthy else "degraded" if (server_ok and model_ok) else "unhealthy",
            "provider": LLM_PROVIDER,
            "server_available": server_ok,
            "ollama_base_url": self.ollama_base_url,
            "openai_base_url": self.base_url,
            "model_configured": self.model,
            "model_available": model_ok,
            "available_models": available_models,
            "api_response_status": "ok" if server_ok else "error",
            "inference_working": inference_ok,
            "test_latency_ms": latency_ms,
            "parameters": {
                "temperature": self.default_temperature,
                "max_tokens": self.default_max_tokens,
                "context_window": self.default_context_window,
                "keep_alive": self.keep_alive,
                "num_batch": self.num_batch,
                "num_thread": self.num_thread,
                "reasoning_effort": self.reasoning_effort,
            },
            "timeouts": {
                "connection_timeout_seconds": self.connection_timeout,
                "generation_timeout_seconds": self.generation_timeout,
            },
            "messages": {
                "server": server_msg,
                "model": model_msg,
                "inference": inference_msg,
            },
        }

    # ------------------------------------------------------
    # Pre-Flight Verification
    # ------------------------------------------------------

    def _verify_preflight(self) -> None:
        """Verify server and model connectivity before making an inference request."""
        now = time.time()
        if self._cached_health_ok and (now - self._last_health_check_time < self._health_cache_ttl):
            return

        server_ok, server_msg = self.check_server_connectivity(timeout=4.0)
        if not server_ok:
            self._cached_health_ok = False
            raise OllamaConnectionError(
                f"Local Ollama Server Unavailable at {self.ollama_base_url}. {server_msg}"
            )

        model_ok, available_models, model_msg = self.check_model_availability(timeout=4.0)
        if not model_ok:
            self._cached_health_ok = False
            raise OllamaModelNotFoundError(
                f"Model '{self.model}' is not available on local Ollama server at {self.ollama_base_url}. "
                f"Available models: {available_models}. Please run: `ollama run {self.model}` on the server."
            )

        self._cached_health_ok = True
        self._last_health_check_time = now

    # ------------------------------------------------------
    # Content Extraction
    # ------------------------------------------------------

    @staticmethod
    def _extract_response_content(choice: Any) -> str:
        """Extract response content from OpenAI response dict, Ollama response dict, or OpenAI choice."""
        if isinstance(choice, dict):
            if "choices" in choice and choice["choices"]:
                c = choice["choices"][0]
                msg = c.get("message") or {}
                finish_reason = c.get("finish_reason")
            else:
                msg = choice.get("message") or {}
                finish_reason = choice.get("done_reason") or choice.get("finish_reason")
            content = (msg.get("content") or "").strip()
            reasoning = msg.get("thinking") or msg.get("reasoning") or msg.get("reasoning_content")
        else:
            content = (choice.message.content or "").strip()
            reasoning = getattr(choice.message, "reasoning", None)
            if not reasoning:
                reasoning = getattr(choice.message, "reasoning_content", None)
            finish_reason = getattr(choice, "finish_reason", None)

        if content:
            return content

        if reasoning:
            r_str = str(reasoning).strip()
            sql_blocks = re.findall(r"```(?:sql)?\s*([\s\S]*?)```", r_str, re.IGNORECASE)
            if sql_blocks:
                return sql_blocks[-1].strip()

            cte_match = re.search(
                r"(\bWITH\s+[a-zA-Z_][a-zA-Z0-9_]*\s+AS\s*\([\s\S]+?\bSELECT\b[\s\S]+?;?)",
                r_str,
                re.IGNORECASE,
            )
            if cte_match:
                return cte_match.group(1).strip()

            select_match = re.search(
                r"(\bSELECT\b[\s\S]+?\bFROM\b[\s\S]+?;?)",
                r_str,
                re.IGNORECASE,
            )
            if select_match:
                return select_match.group(1).strip()

            if finish_reason != "length":
                clean = re.sub(r"^Thinking Process:\s*", "", r_str, flags=re.IGNORECASE).strip()
                return clean

        return ""

    # ------------------------------------------------------
    # Core Chat Inference & Performance Reporting
    # ------------------------------------------------------

    def _call_ollama(
        self,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
        context_window: int,
    ) -> str:
        """Execute chat completion against local Ollama OpenAI-compatible `/v1/chat/completions` endpoint."""
        self._verify_preflight()

        current_max_tokens = max_tokens
        max_retries = 2

        for attempt in range(max_retries):
            try:
                t0 = time.perf_counter()
                response = self._post_ollama_chat(
                    messages=messages,
                    temperature=temperature,
                    max_tokens=current_max_tokens,
                    context_window=context_window,
                )
                t_http = time.perf_counter() - t0

                # Extract performance counters from Ollama response (OpenAI or native)
                usage = response.get("usage") or {}
                prompt_eval_count = usage.get("prompt_tokens") or response.get("prompt_eval_count", 0)
                eval_count = usage.get("completion_tokens") or response.get("eval_count", 0)
                load_dur_s = response.get("load_duration", 0) / 1e9
                prompt_eval_dur_s = response.get("prompt_eval_duration", 0) / 1e9
                eval_dur_s = response.get("eval_duration", 0) / 1e9
                total_dur_s = response.get("total_duration", 0) / 1e9

                pe_tps = (prompt_eval_count / prompt_eval_dur_s) if prompt_eval_dur_s > 0 else ((prompt_eval_count / t_http) if t_http > 0 else 0.0)
                gen_tps = (eval_count / eval_dur_s) if eval_dur_s > 0 else ((eval_count / t_http) if t_http > 0 else 0.0)

                self.last_metrics = {
                    "http_roundtrip_ms": int(t_http * 1000),
                    "model_load_ms": int(load_dur_s * 1000),
                    "prompt_eval_count": prompt_eval_count,
                    "prompt_eval_ms": int(prompt_eval_dur_s * 1000) if prompt_eval_dur_s > 0 else int(t_http * 500),
                    "prompt_tokens_per_sec": round(pe_tps, 2),
                    "eval_count": eval_count,
                    "eval_ms": int(eval_dur_s * 1000) if eval_dur_s > 0 else int(t_http * 1000),
                    "tokens_per_sec": round(gen_tps, 2),
                    "total_ollama_ms": int(total_dur_s * 1000) if total_dur_s > 0 else int(t_http * 1000),
                }

                logger.info(
                    "\n============================================================\n"
                    "LOCAL LLM PERFORMANCE REPORT\n"
                    "============================================================\n"
                    "Model: %s | Keep-Alive: %s | Num Ctx: %d\n"
                    "Model Loading Time:       %d ms\n"
                    "Prompt Tokens Evaluated:  %d (%d ms @ %.1f t/s)\n"
                    "Tokens Generated:         %d (%d ms @ %.1f t/s)\n"
                    "LLM Generation Time:      %d ms\n"
                    "Total Request Time:       %d ms\n"
                    "============================================================",
                    self.model,
                    self.keep_alive,
                    context_window,
                    self.last_metrics["model_load_ms"],
                    prompt_eval_count,
                    self.last_metrics["prompt_eval_ms"],
                    pe_tps,
                    eval_count,
                    self.last_metrics["eval_ms"],
                    gen_tps,
                    self.last_metrics["eval_ms"],
                    self.last_metrics["http_roundtrip_ms"],
                )

                content = self._extract_response_content(response)
                if content:
                    return content

                finish_reason = response.get("done_reason") or (
                    response.get("choices", [{}])[0].get("finish_reason")
                    if response.get("choices")
                    else None
                )
                if finish_reason == "length":
                    logger.warning(
                        "Local Ollama response truncated with empty content (finish_reason='length'). Current limit: %d",
                        current_max_tokens,
                    )
                    if current_max_tokens < 600 and attempt < max_retries - 1:
                        current_max_tokens = min(current_max_tokens + 128, 512)
                        logger.info("Retrying with expanded token limit (%d)...", current_max_tokens)
                        continue

                raise OllamaServiceError("Local Ollama model returned an empty response.")

            except _TIMEOUT_EXCEPTIONS as exc:
                err_msg = (
                    f"Local Ollama inference timed out after {self.generation_timeout}s for model '{self.model}'. "
                    "The local server CPU may be under heavy load. Please increase LLM_TIMEOUT or re-try."
                )
                logger.error(err_msg)
                raise OllamaInferenceTimeout(err_msg) from exc

            except _CONNECT_EXCEPTIONS as exc:
                logger.warning("Connection issue on attempt %d: %s. Reconnecting...", attempt + 1, exc)
                self._get_http_client(recreate=True)
                if attempt == max_retries - 1:
                    self._cached_health_ok = False
                    err_msg = (
                        f"Unable to connect to local Ollama server at {self.base_url} ({exc}). "
                        f"Ensure the internal Ollama server is running at {self.base_url}."
                    )
                    logger.error(err_msg)
                    raise OllamaConnectionError(err_msg) from exc
                time.sleep(0.5)

            except Exception as exc:
                err_str = str(exc)
                if "connection" in err_str.lower() or "connect" in err_str.lower() or "10054" in err_str:
                    logger.warning("Socket reset on attempt %d: %s. Recreating client...", attempt + 1, exc)
                    self._get_http_client(recreate=True)
                    if attempt == max_retries - 1:
                        self._cached_health_ok = False
                        raise OllamaConnectionError(f"Connection to local Ollama failed: {exc}") from exc
                    time.sleep(0.5)
                    continue

                logger.error("Local Ollama inference error on attempt %d: %s", attempt + 1, exc)
                if attempt == max_retries - 1:
                    raise OllamaServiceError(f"Inference failed with local Ollama: {exc}") from exc
                time.sleep(0.5)

        raise OllamaServiceError("Failed to obtain response from local Ollama model.")

        raise OllamaServiceError("Failed to obtain response from local Ollama model.")

    def chat(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        context_window: Optional[int] = None,
    ) -> str:
        """Send a single prompt to the local Ollama LLM."""
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        temp = temperature if temperature is not None else self.default_temperature
        tokens = max_tokens if max_tokens is not None else self.default_max_tokens
        ctx = context_window if context_window is not None else self.default_context_window

        return self._call_ollama(
            messages=messages,
            temperature=temp,
            max_tokens=tokens,
            context_window=ctx,
        )

    def chat_messages(
        self,
        messages: list[dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        context_window: Optional[int] = None,
    ) -> str:
        """Send multi-turn chat messages to the local Ollama LLM."""
        temp = temperature if temperature is not None else self.default_temperature
        tokens = max_tokens if max_tokens is not None else self.default_max_tokens
        ctx = context_window if context_window is not None else self.default_context_window

        return self._call_ollama(
            messages=messages,
            temperature=temp,
            max_tokens=tokens,
            context_window=ctx,
        )

    # ------------------------------------------------------
    # Streaming Support (Token-by-Token)
    # ------------------------------------------------------

    def stream_chat(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        context_window: Optional[int] = None,
    ) -> Generator[str, None, None]:
        """
        Stream tokens synchronously from local Ollama LLM.
        Yields token strings as they are generated by the model.
        """
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        temp = temperature if temperature is not None else self.default_temperature
        tokens = max_tokens if max_tokens is not None else self.default_max_tokens
        ctx = context_window if context_window is not None else self.default_context_window

        yield from self.stream_chat_messages(
            messages=messages,
            temperature=temp,
            max_tokens=tokens,
            context_window=ctx,
        )

    def stream_chat_messages(
        self,
        messages: list[dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        context_window: Optional[int] = None,
    ) -> Generator[str, None, None]:
        """
        Stream multi-turn chat tokens from local Ollama LLM.
        """
        self._verify_preflight()
        temp = temperature if temperature is not None else self.default_temperature
        tokens = max_tokens if max_tokens is not None else self.default_max_tokens
        ctx = context_window if context_window is not None else self.default_context_window

        chat_url = f"{self.base_url}/chat/completions"
        payload = self._build_payload(
            messages=messages,
            temperature=temp,
            max_tokens=tokens,
            context_window=ctx,
            stream=True,
        )
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
            "User-Agent": "SakthiSugarsAI/1.0",
        }

        client = self._get_http_client()
        if client is not None:
            try:
                with client.stream("POST", chat_url, json=payload, headers=headers, timeout=self.generation_timeout) as resp:
                    resp.raise_for_status()
                    for line in resp.iter_lines():
                        if not line:
                            continue
                        line_str = line.strip() if isinstance(line, str) else line.decode("utf-8").strip()
                        if line_str.startswith("data:"):
                            line_str = line_str[5:].strip()
                        if not line_str or line_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(line_str)
                            choices = chunk.get("choices")
                            if choices and isinstance(choices, list) and len(choices) > 0:
                                delta = choices[0].get("delta", {})
                                content = delta.get("content", "")
                                if content:
                                    yield content
                                if choices[0].get("finish_reason"):
                                    break
                            else:
                                msg = chunk.get("message", {})
                                content = msg.get("content", "")
                                if content:
                                    yield content
                                if chunk.get("done"):
                                    break
                        except json.JSONDecodeError:
                            continue
                    return
            except Exception as stream_err:
                logger.warning(f"Streaming error with httpx: {stream_err}. Retrying via urllib...")

        # Fallback to urllib streaming
        req = urllib.request.Request(
            chat_url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
        )
        with urllib.request.urlopen(req, timeout=self.generation_timeout) as resp:
            for line in resp:
                if not line:
                    continue
                line_str = line.decode("utf-8").strip()
                if line_str.startswith("data:"):
                    line_str = line_str[5:].strip()
                if not line_str or line_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(line_str)
                    choices = chunk.get("choices")
                    if choices and isinstance(choices, list) and len(choices) > 0:
                        delta = choices[0].get("delta", {})
                        content = delta.get("content", "")
                        if content:
                            yield content
                        if choices[0].get("finish_reason"):
                            break
                    else:
                        msg = chunk.get("message", {})
                        content = msg.get("content", "")
                        if content:
                            yield content
                        if chunk.get("done"):
                            break
                except json.JSONDecodeError:
                    continue


# ==========================================================
# Central Default Service Instance
# ==========================================================

default_ollama_service = OllamaService()
