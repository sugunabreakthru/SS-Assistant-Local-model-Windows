"""
Qwen / LLM Service Compatibility Wrapper for Sakthi Sugars AI Assistant
Migrated to Centralized Local Ollama (qwen3.5:9b-mlx) Service.

Maintains complete backwards compatibility for existing modules:
- QwenService
- qwen_service
- ask_qwen
"""

import logging
from typing import Optional

from .ollama_service import (
    OllamaService,
    default_ollama_service,
    OPENAI_MODEL,
    DEFAULT_MAX_TOKENS,
    DEFAULT_TEMPERATURE,
    DEFAULT_CONTEXT_WINDOW,
    OllamaServiceError,
    OllamaConnectionError,
    OllamaModelNotFoundError,
)

logger = logging.getLogger(__name__)


class QwenService:
    """
    Backwards-compatible interface delegating directly to the centralized OllamaService.
    All inference is executed locally through internal Ollama (qwen3.5:9B).
    """

    def __init__(
        self,
        model_name: Optional[str] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        context_window: Optional[int] = None,
    ):
        self.service = OllamaService(
            model_name=model_name or OPENAI_MODEL,
            default_max_tokens=max_tokens or DEFAULT_MAX_TOKENS,
            default_temperature=temperature if temperature is not None else DEFAULT_TEMPERATURE,
            default_context_window=context_window if context_window is not None else DEFAULT_CONTEXT_WINDOW,
        )
        self.model = self.service.model
        self.default_max_tokens = self.service.default_max_tokens
        self.default_temperature = self.service.default_temperature
        self.default_context_window = self.service.default_context_window
        self.client = self.service.client

    def chat(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        context_window: Optional[int] = None,
    ) -> str:
        """
        Send a single prompt to the local Ollama LLM.
        """
        return self.service.chat(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
            context_window=context_window,
        )

    def chat_messages(
        self,
        messages: list[dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        context_window: Optional[int] = None,
    ) -> str:
        """
        Send multi-turn chat messages to the local Ollama LLM.
        """
        return self.service.chat_messages(
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            context_window=context_window,
        )

    def stream_chat(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        context_window: Optional[int] = None,
    ):
        """
        Stream tokens chunk-by-chunk from the local Ollama LLM.
        """
        return self.service.stream_chat(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
            context_window=context_window,
        )

    def stream_chat_messages(
        self,
        messages: list[dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        context_window: Optional[int] = None,
    ):
        """
        Stream multi-turn chat tokens from the local Ollama LLM.
        """
        return self.service.stream_chat_messages(
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            context_window=context_window,
        )

    @property
    def last_metrics(self) -> dict:
        """Expose performance metrics from the most recent LLM inference."""
        return getattr(self.service, "last_metrics", {})

    def get_health_status(self) -> dict:
        """
        Return the health status of the local Ollama model.
        """
        return self.service.get_health_status()


# Default singleton instance
qwen_service = QwenService()


def ask_qwen(prompt: str) -> str:
    """
    Direct helper for querying the local LLM.
    """
    return qwen_service.chat(prompt)
