"""Environment-only LLM client wrapper with JSON parsing and usage logging."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Ordered auto-detection from standard provider environment variables.
_PROVIDER_DEFAULTS: list[tuple[str, str]] = [
    ("GEMINI_API_KEY", "gemini/gemini-2.5-pro"),
    ("GOOGLE_API_KEY", "gemini/gemini-2.5-pro"),
    ("OPENAI_API_KEY", "gpt-4.1"),
    ("ANTHROPIC_API_KEY", "anthropic/claude-sonnet-4-20250514"),
    ("OPENROUTER_API_KEY", "openrouter/anthropic/claude-sonnet-4"),
]


def resolve_llm_model(explicit_model: str | None = None) -> str:
    """Resolve model name from CLI flag, FACTORY_LLM_MODEL, or active API key env var."""
    if explicit_model:
        return explicit_model
    env_model = os.environ.get("FACTORY_LLM_MODEL", "").strip()
    if env_model:
        return env_model
    for env_var, default_model in _PROVIDER_DEFAULTS:
        if os.environ.get(env_var, "").strip():
            return default_model
    raise RuntimeError(
        "No LLM API key found in environment variables. Set one of: "
        + ", ".join(k for k, _ in _PROVIDER_DEFAULTS)
        + " (and optionally FACTORY_LLM_MODEL)."
    )


def has_llm_credentials() -> bool:
    """Return True if at least one supported LLM API key env var is set."""
    return any(os.environ.get(k, "").strip() for k, _ in _PROVIDER_DEFAULTS) or bool(
        os.environ.get("LITELLM_API_KEY", "").strip()
    )


def extract_json_payload(text: str) -> Any:
    """Extract JSON object or array from raw or fenced LLM response text."""
    stripped = text.strip()
    if stripped.startswith("```"):
        match = re.search(r"```(?:json)?\s*\n(.*?)\n```", stripped, flags=re.DOTALL)
        if match:
            stripped = match.group(1).strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        for open_ch, close_ch in (("{", "}"), ("[", "]")):
            start = stripped.find(open_ch)
            end = stripped.rfind(close_ch)
            if start != -1 and end > start:
                return json.loads(stripped[start : end + 1])
        raise


@dataclass
class LLMClient:
    """Thin litellm wrapper reading API keys exclusively from environment variables."""

    model: str | None = None
    temperature: float = 0.2
    call_log: list[dict[str, Any]] = field(default_factory=list)

    def _effective_model(self) -> str:
        return resolve_llm_model(self.model)

    def complete_json(
        self,
        *,
        stage: str,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 8192,
    ) -> Any:
        """Invoke litellm.completion and parse structured JSON output."""
        import litellm

        model_name = self._effective_model()
        response = litellm.completion(
            model=model_name,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=self.temperature,
            max_tokens=max_tokens,
        )
        content = response.choices[0].message.content or ""
        usage = getattr(response, "usage", None)
        self.call_log.append(
            {
                "stage": stage,
                "model": model_name,
                "prompt_chars": len(system_prompt) + len(user_prompt),
                "response_chars": len(content),
                "total_tokens": getattr(usage, "total_tokens", None) if usage else None,
            }
        )
        return extract_json_payload(content)

    def write_log(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.call_log, indent=2) + "\n", encoding="utf-8")
