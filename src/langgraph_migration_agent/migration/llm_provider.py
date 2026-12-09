"""Small provider boundary for structured migration proposals."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol

from langgraph_migration_agent.config import LLMSettings, Settings, load_settings
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class ProposalProvider(Protocol):
    """Return the raw structured proposal for a bounded migration context."""

    @property
    def provider_id(self) -> str: ...

    def propose(self, *, instructions: str, context: dict[str, object]) -> str: ...


@dataclass(frozen=True)
class OpenAICompatibleConfig:
    api_key: str
    model: str
    base_url: str = "https://api.openai.com/v1"
    timeout_seconds: float = 30.0

    @classmethod
    def from_settings(cls, settings: LLMSettings) -> "OpenAICompatibleConfig | None":
        if not settings.api_key:
            return None
        return cls(
            api_key=settings.api_key,
            model=settings.model,
            base_url=settings.base_url,
            timeout_seconds=settings.timeout_seconds,
        )


class OpenAICompatibleProposalProvider:
    """Minimal Chat Completions client; no provider SDK is required."""

    def __init__(self, config: OpenAICompatibleConfig) -> None:
        if not config.api_key or not config.model or config.timeout_seconds <= 0:
            raise ValueError("LLM API key, model, and positive timeout are required")
        self.config = config

    @property
    def provider_id(self) -> str:
        return f"openai-compatible:{self.config.model}"

    def propose(self, *, instructions: str, context: dict[str, object]) -> str:
        body = json.dumps({
            "model": self.config.model, "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": json.dumps(context, separators=(",", ":"))},
            ],
        }).encode("utf-8")
        request = Request(
            f"{self.config.base_url}/chat/completions", data=body,
            headers={"Authorization": f"Bearer {self.config.api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.config.timeout_seconds) as response:
                payload = json.loads(response.read())
        except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            detail = f": {exc.reason}" if isinstance(exc, URLError) else ""
            raise RuntimeError(
                f"LLM provider request failed: {type(exc).__name__}{detail}"
            ) from exc
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError("LLM provider returned an unexpected response envelope") from exc
        if not isinstance(content, str):
            raise ValueError("LLM provider returned no text proposal")
        return content


def configured_provider(settings: Settings | None = None) -> ProposalProvider | None:
    """Create the selected provider adapter, or return None without credentials."""
    settings = settings or load_settings()
    if settings.llm.provider != "openai":
        raise ValueError(f"Unsupported LLM provider '{settings.llm.provider}'")
    config = OpenAICompatibleConfig.from_settings(settings.llm)
    return OpenAICompatibleProposalProvider(config) if config is not None else None
