"""LLM client wrapper for Claude API."""

from __future__ import annotations

import anthropic

from call_log_analyzer.core.config import LLMConfig


class LLMClient:
    """Wrapper around Anthropic Claude API."""

    def __init__(self, config: LLMConfig):
        self.config = config
        self._client = anthropic.Anthropic()

    def ask(
        self,
        prompt: str,
        system: str = "",
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> str:
        """Send a prompt to Claude and return the text response."""
        messages = [{"role": "user", "content": prompt}]
        kwargs: dict = {
            "model": self.config.model,
            "max_tokens": max_tokens or self.config.max_tokens,
            "messages": messages,
        }
        if system:
            kwargs["system"] = system
        if temperature is not None:
            kwargs["temperature"] = temperature
        else:
            kwargs["temperature"] = self.config.temperature

        response = self._client.messages.create(**kwargs)
        return response.content[0].text

    def ask_structured(
        self,
        prompt: str,
        system: str = "",
        max_tokens: int | None = None,
    ) -> str:
        """Ask Claude and expect a structured (JSON) response."""
        full_prompt = (
            f"{prompt}\n\n"
            "Respond ONLY with valid JSON. No markdown, no explanation, just JSON."
        )
        return self.ask(full_prompt, system=system, max_tokens=max_tokens, temperature=0.0)
