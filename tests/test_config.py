from pathlib import Path

import pytest

from langgraph_migration_agent.config import load_settings
from langgraph_migration_agent.migration.migration_contracts import ExecutionStrategy
from langgraph_migration_agent.migration.llm_provider import configured_provider


def test_defaults_preserve_direct_strategy_and_openai_defaults(tmp_path):
    settings = load_settings(tmp_path / "missing.yml", environ={})
    assert settings.strategy is ExecutionStrategy.DIRECT
    assert settings.llm.provider == "openai"
    assert settings.llm.model == "gpt-4.1-mini"
    assert settings.llm.timeout_seconds == 30
    assert configured_provider(settings) is None


def test_yaml_settings_and_nested_configuration_load(tmp_path):
    path = tmp_path / "migration-agent.yml"
    path.write_text("migration:\n  strategy: LLM_ASSISTED\nllm:\n  provider: openai\n  model: yaml-model\n  timeout_seconds: 45\n  proposal:\n    min_confidence: 0.9\n", encoding="utf-8")
    settings = load_settings(path, environ={})
    assert settings.strategy is ExecutionStrategy.LLM_ASSISTED
    assert settings.llm.model == "yaml-model"
    assert settings.llm.timeout_seconds == 45
    assert settings.llm.proposal["min_confidence"] == 0.9


def test_dotenv_secret_and_environment_overrides_take_precedence(tmp_path):
    path = tmp_path / "migration-agent.yml"
    path.write_text("migration:\n  strategy: DIRECT\nllm:\n  model: yaml-model\n", encoding="utf-8")
    (tmp_path / ".env").write_text("OPENAI_API_KEY=dotenv-secret\nLANGGRAPH_MIGRATION_LLM_MODEL=dotenv-model\n", encoding="utf-8")
    settings = load_settings(path, environ={"LANGGRAPH_MIGRATION_STRATEGY": "LLM_ASSISTED", "LANGGRAPH_MIGRATION_LLM_MODEL": "env-model"})
    assert settings.strategy is ExecutionStrategy.LLM_ASSISTED
    assert settings.llm.model == "env-model"
    assert settings.llm.api_key == "dotenv-secret"
    assert configured_provider(settings) is not None


def test_process_secret_overrides_dotenv_secret(tmp_path):
    path = tmp_path / "migration-agent.yml"
    path.write_text("llm:\n  provider: openai\n", encoding="utf-8")
    (tmp_path / ".env").write_text("OPENAI_API_KEY=dotenv-secret\n", encoding="utf-8")
    assert load_settings(path, environ={"OPENAI_API_KEY": "process-secret"}).llm.api_key == "process-secret"


@pytest.mark.parametrize("yaml_text, message", [
    ("migration:\n  strategy: AUTO\n", "strategy"),
    ("llm:\n  provider: google\n", "provider"),
    ("llm:\n  timeout_seconds: 0\n", "timeout"),
])
def test_invalid_configuration_is_rejected(tmp_path, yaml_text, message):
    path = tmp_path / "migration-agent.yml"
    path.write_text(yaml_text, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_settings(path, environ={})


def test_llm_assisted_without_key_has_no_provider(tmp_path):
    path = tmp_path / "migration-agent.yml"
    path.write_text("migration:\n  strategy: LLM_ASSISTED\n", encoding="utf-8")
    settings = load_settings(path, environ={})
    assert configured_provider(settings) is None
