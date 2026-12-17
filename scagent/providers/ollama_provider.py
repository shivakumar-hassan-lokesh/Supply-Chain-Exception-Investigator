"""Local models through Ollama's OpenAI-compatible endpoint (e.g. qwen3:8b).

Same wire format, tools and prompts as OpenAIProvider, so a comparison with GPT-5 is like
for like. Differences are only about the server:
  * base URL from OLLAMA_BASE_URL (default http://localhost:11434/v1),
  * no API key is ever sent (a real OpenAI key must not go to a local server),
  * a longer timeout, because an 8B model on a laptop can take a while per turn.
"""
from __future__ import annotations

import os

from .openai_provider import OpenAIProvider

DEFAULT_OLLAMA_URL = "http://localhost:11434/v1"


class OllamaProvider(OpenAIProvider):
    name = "ollama"

    def __init__(self, model: str, client=None, base_url: str | None = None, timeout: float | None = None):
        if client is None:
            import openai

            client = openai.OpenAI(base_url=base_url or os.environ.get("OLLAMA_BASE_URL", DEFAULT_OLLAMA_URL),
                                   api_key="ollama-local-no-key",
                                   timeout=timeout or float(os.environ.get("OLLAMA_TIMEOUT", "600")))
        super().__init__(model, client=client)
