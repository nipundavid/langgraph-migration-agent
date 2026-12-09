"""Central application settings loader with YAML, dotenv, and environment precedence."""
from __future__ import annotations

import logging
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

import yaml
from dotenv import dotenv_values

from langgraph_migration_agent.migration.migration_contracts import ExecutionStrategy


@dataclass(frozen=True)
class LLMSettings:
    provider: str = "openai"
    model: str = "gpt-4.1-mini"
    base_url: str = "https://api.openai.com/v1"
    timeout_seconds: float = 30.0
    api_key: str | None = field(default=None, repr=False, compare=False)
    proposal: dict[str, object] = field(default_factory=lambda: {"min_confidence": 0.8, "require_evidence": True})
    retry: dict[str, object] = field(default_factory=lambda: {"enabled": False, "max_attempts": 2})


@dataclass(frozen=True)
class Settings:
    strategy: ExecutionStrategy = ExecutionStrategy.DIRECT
    log_level: str = "INFO"
    llm: LLMSettings = field(default_factory=LLMSettings)
    review: dict[str, object] = field(default_factory=lambda: {"require_human_approval": True})
    validation: dict[str, object] = field(default_factory=lambda: {"syntax_check": True, "reject_unvalidated_changes": True})
    config_path: Path | None = None


def _section(document: object, name: str) -> dict[str, object]:
    if not isinstance(document, dict):
        raise ValueError("Configuration file must contain a YAML mapping")
    value = document.get(name, {})
    if not isinstance(value, dict):
        raise ValueError(f"Configuration section '{name}' must be a mapping")
    return value


def load_settings(
    config_path: str | Path | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> Settings:
    """Load settings once; precedence is process env, adjacent .env, YAML, defaults."""
    env = os.environ if environ is None else environ
    path = Path(config_path) if config_path is not None else Path.cwd() / "migration-agent.yml"
    path = path.expanduser().resolve()
    document: object = {}
    if path.exists():
        try:
            document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as exc:
            raise ValueError(f"Cannot read configuration file '{path}': {type(exc).__name__}") from exc
    migration = _section(document, "migration")
    llm_data = _section(document, "llm")
    review = _section(document, "review")
    validation = _section(document, "validation")
    logging_data = _section(document, "logging")
    dotenv_path = path.parent / ".env"
    dotenv = dotenv_values(dotenv_path) if dotenv_path.exists() else {}

    def setting(name: str, yaml_value: object, default: str) -> str:
        return str(env.get(name) or dotenv.get(name) or (yaml_value if yaml_value is not None else default))

    strategy_value = setting("LANGGRAPH_MIGRATION_STRATEGY", migration.get("strategy"), "DIRECT").upper()
    log_level = setting("LANGGRAPH_MIGRATION_LOG_LEVEL", logging_data.get("level"), "INFO").upper()
    if log_level not in logging.getLevelNamesMapping():
        raise ValueError("logging.level must be a standard Python log level")
    try:
        strategy = ExecutionStrategy(strategy_value)
    except ValueError as exc:
        raise ValueError("migration.strategy must be DIRECT or LLM_ASSISTED") from exc

    provider = setting("LANGGRAPH_MIGRATION_LLM_PROVIDER", llm_data.get("provider"), "openai").strip().lower()
    if provider != "openai":
        raise ValueError(f"Unsupported LLM provider '{provider}'; supported provider: openai")
    model = setting("LANGGRAPH_MIGRATION_LLM_MODEL", llm_data.get("model"), "gpt-4.1-mini").strip()
    base_url = setting("LANGGRAPH_MIGRATION_LLM_BASE_URL", llm_data.get("base_url"), "https://api.openai.com/v1").rstrip("/")
    timeout_raw = setting("LANGGRAPH_MIGRATION_LLM_TIMEOUT_SECONDS", llm_data.get("timeout_seconds"), "30")
    try:
        timeout = float(timeout_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("llm.timeout_seconds must be a positive number") from exc
    if not model or not base_url or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("llm.model, llm.base_url, and a positive llm.timeout_seconds are required")
    api_key = env.get("OPENAI_API_KEY") or dotenv.get("OPENAI_API_KEY")
    proposal = llm_data.get("proposal", {})
    retry = llm_data.get("retry", {})
    if not isinstance(proposal, dict) or not isinstance(retry, dict):
        raise ValueError("llm.proposal and llm.retry must be mappings")
    return Settings(
        strategy=strategy,
        log_level=log_level,
        llm=LLMSettings(provider, model, base_url, timeout, api_key, dict(proposal), dict(retry)),
        review=review,
        validation=validation,
        config_path=path if path.exists() else None,
    )
