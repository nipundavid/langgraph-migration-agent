import json
import ast
from pathlib import Path
from textwrap import dedent

import pytest

from langgraph_migration_agent.migration.contextual_proposals import (
    PreModelHookContextBuilder, ProposalPolicy,
)
from langgraph_migration_agent.migration.migration_contracts import (
    AnalysisOutcome, ExecutionStrategy,
)
from langgraph_migration_agent.config import LLMSettings, Settings, load_settings
from langgraph_migration_agent.migration.migration_engine import MigrationEngine
from langgraph_migration_agent.migration.llm_provider import OpenAICompatibleConfig, OpenAICompatibleProposalProvider
from langgraph_migration_agent.analysis.import_analyzer import ImportAnalyzer
from langgraph_migration_agent.rules.pre_model_hook_migration import analyze_pre_model_hook
import libcst as cst


SOURCE = dedent("""\
    from langgraph.prebuilt import create_react_agent
    from langgraph.types import RemoveMessage
    from langgraph.graph import REMOVE_ALL_MESSAGES

    def trim_messages(state):
        return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *state["messages"][-5:]]}

    agent = create_react_agent(model=model, tools=tools, pre_model_hook=trim_messages)
""")


class MockProvider:
    provider_id = "mock:test-model"

    def __init__(self, response):
        self.response = response
        self.calls = 0

    def propose(self, *, instructions, context):
        self.calls += 1
        assert "Do not return source code" in instructions
        for operation in ProposalPolicy.ALLOWED_OPERATIONS:
            assert f'"operation": "{operation}"' in instructions
        assert "assumptions and risk_flags must each be" in instructions
        assert set(context) == {
            "migration_unit_id", "scenario_id", "target_file", "source_sha256",
            "evidence_ids", "relevant_imports", "hook_source", "helper_sources", "agent_call_source",
        }
        return self.response


def proposal_for(source=SOURCE, target_file="agent.py"):
    module = cst.parse_module(source)
    imports = ImportAnalyzer()
    module.visit(imports)
    finding, _ = analyze_pre_model_hook(module, imports.imported_names)
    context = PreModelHookContextBuilder().build(source, target_file, finding)
    payload = {
        "schema_version": "2.0", "migration_unit_id": "R004",
        "scenario_id": context.scenario_id, "target_file": context.target_file,
        "source_sha256": context.source_sha256, "evidence_ids": list(context.evidence_ids),
        "operations": [{"operation": op, "hook_name": finding.hook_name} for op in ProposalPolicy.ALLOWED_OPERATIONS],
        "rationale": "The hook explicitly clears and replaces message state.",
        "assumptions": [], "risk_flags": ["Review behavior against deployed LangGraph versions."],
        "confidence": 0.94,
    }
    return json.dumps(payload)


def test_llm_proposal_is_validated_then_fixed_transform_runs():
    provider = MockProvider(proposal_for())
    result = MigrationEngine(provider, ExecutionStrategy.LLM_ASSISTED).migrate(SOURCE, "agent.py")

    assert provider.calls == 1
    assert result.strategy is ExecutionStrategy.LLM_ASSISTED
    assert result.scenario_analyses["R004"].outcome is AnalysisOutcome.MIGRATION_REQUIRED
    assert "@before_model" in result.code
    assert "from langchain.agents import create_agent" in result.code
    assert "pre_model_hook=" not in result.code


def test_fixture_r004_migration_end_to_end_with_mocked_provider():
    fixture = (
        Path(__file__).parents[1]
        / "fixtures" / "sample_langgraph_project" / "pre_model_hook_agent.py"
    )
    source = fixture.read_text(encoding="utf-8")
    target_file = fixture.name
    provider = MockProvider(proposal_for(source, target_file=target_file))

    result = MigrationEngine(provider, ExecutionStrategy.LLM_ASSISTED).migrate(
        source, target_file
    )

    assert provider.calls == 1
    assert result.scenario_analyses["R004"].outcome is AnalysisOutcome.MIGRATION_REQUIRED
    ast.parse(result.code)
    assert "from langchain.agents.middleware import before_model" in result.code
    assert "from langchain_core.messages import RemoveMessage" in result.code
    assert "from langgraph.graph.message import REMOVE_ALL_MESSAGES" in result.code
    assert "@before_model" in result.code
    assert "def trim_messages_before_model(state, runtime):" in result.code
    assert "RemoveMessage(id=REMOVE_ALL_MESSAGES)" in result.code
    assert '*state["messages"][-5:]' in result.code
    assert "middleware=[trim_messages_before_model]" in result.code
    assert "pre_model_hook=" not in result.code


def test_invalid_proposal_fails_closed_for_hook_but_keeps_deterministic_rules():
    provider = MockProvider('{"arbitrary_source_patch": "danger"}')
    result = MigrationEngine(provider, ExecutionStrategy.LLM_ASSISTED).migrate(SOURCE, "agent.py")

    assert "pre_model_hook=trim_messages" in result.code
    assert "@before_model" not in result.code
    assert "from langchain.agents import create_agent" in result.code
    assert result.scenario_analyses["R004"].outcome is AnalysisOutcome.ANALYSIS_INCONCLUSIVE
    assert any("rejected" in message for message in result.diagnostics)


def test_logged_openai_r004_response_is_rejected_fail_closed(caplog):
    """Keep the exact observed contract mismatch as a regression case."""
    fixture = (
        Path(__file__).parents[1]
        / "fixtures" / "sample_langgraph_project" / "pre_model_hook_agent.py"
    )
    source = fixture.read_text(encoding="utf-8")
    logged_response = json.dumps({
        "schema_version": "2.0",
        "migration_unit_id": "R004",
        "scenario_id": "pre_model_hook_to_before_model",
        "target_file": "pre_model_hook_agent.py",
        "source_sha256": "a972eef4b4bbd5e849ddc9d7471059686019bc6de43d6e6c8ff82eb8650fd047",
        "evidence_ids": [
            "hook:function:trim_messages",
            "registration:pre_model_hook",
        ],
        "operations": [
            {"operation": "register_before_model", "hook_name": "trim_messages"},
            {"operation": "unregister_pre_model_hook", "hook_name": "trim_messages"},
            {"operation": "update_agent_call", "hook_name": "trim_messages"},
        ],
        "rationale": (
            "The existing hook 'trim_messages' is registered as a pre_model_hook, "
            "but the migration scenario requires it to be registered as a before_model hook. "
            "This aligns with the updated lifecycle hook registration conventions. The operations "
            "first register the hook as before_model, then unregister it as pre_model_hook, "
            "and finally update the agent call to use before_model instead of pre_model_hook."
        ),
        "assumptions": (
            "The hook 'trim_messages' is compatible with the before_model hook signature and "
            "semantics. The agent creation function supports a before_model parameter analogous "
            "to pre_model_hook. No other code depends on the hook being registered as pre_model_hook."
        ),
        "risk_flags": (
            "Potential incompatibility if the hook relies on pre_model_hook specific behavior. "
            "Risk of runtime errors if the agent call is not updated correctly."
        ),
        "confidence": 0.95,
    })
    provider = MockProvider(logged_response)

    result = MigrationEngine(provider, ExecutionStrategy.LLM_ASSISTED).migrate(
        source, "pre_model_hook_agent.py"
    )

    assert provider.calls == 1
    assert "pre_model_hook=trim_messages" in result.code
    assert "@before_model" not in result.code
    assert result.scenario_analyses["R004"].outcome is AnalysisOutcome.ANALYSIS_INCONCLUSIVE
    assert any("rejected" in diagnostic for diagnostic in result.diagnostics)
    assert "operations violate the R004 allowlist" in caplog.text


def test_missing_provider_fails_closed_with_diagnostic():
    settings = Settings(strategy=ExecutionStrategy.LLM_ASSISTED, llm=LLMSettings())
    result = MigrationEngine(strategy=ExecutionStrategy.LLM_ASSISTED, settings=settings).migrate(SOURCE)

    assert "pre_model_hook=trim_messages" in result.code
    assert result.scenario_analyses["R004"].outcome is AnalysisOutcome.ANALYSIS_INCONCLUSIVE
    assert any("no provider configured" in message for message in result.diagnostics)


def test_provider_failure_fails_closed():
    class BrokenProvider(MockProvider):
        def propose(self, *, instructions, context):
            raise RuntimeError("private provider detail")
    result = MigrationEngine(BrokenProvider(""), ExecutionStrategy.LLM_ASSISTED).migrate(SOURCE)
    assert "pre_model_hook=trim_messages" in result.code
    assert result.scenario_analyses["R004"].outcome is AnalysisOutcome.ANALYSIS_INCONCLUSIVE
    assert "private provider detail" not in " ".join(result.diagnostics)


def test_low_confidence_and_incomplete_evidence_are_rejected():
    payload = json.loads(proposal_for())
    module = cst.parse_module(SOURCE)
    imports = ImportAnalyzer()
    module.visit(imports)
    finding, _ = analyze_pre_model_hook(module, imports.imported_names)
    from langgraph_migration_agent.migration.contextual_proposals import PreModelHookContextBuilder
    context = PreModelHookContextBuilder().build(SOURCE, "agent.py", finding)
    payload["confidence"] = 0.79
    with pytest.raises(ValueError, match="confidence"):
        from langgraph_migration_agent.migration.contextual_proposals import apply_validated_pre_model_hook_proposal
        apply_validated_pre_model_hook_proposal(SOURCE, json.dumps(payload), context, finding)
    payload["confidence"] = 0.95
    payload["evidence_ids"] = payload["evidence_ids"][:1]
    with pytest.raises(ValueError, match="all and only evidence"):
        apply_validated_pre_model_hook_proposal(SOURCE, json.dumps(payload), context, finding)


def test_provider_configuration_is_environment_driven(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "test-secret")
    monkeypatch.setenv("LANGGRAPH_MIGRATION_LLM_MODEL", "test-model")
    settings = load_settings()
    config = OpenAICompatibleConfig.from_settings(settings.llm)
    assert config is not None
    assert config.model == "test-model"
    assert config.api_key == "test-secret"


def test_model_is_told_the_schema_version_it_must_return():
    """A real model cannot guess it: the version is not part of the bounded context."""
    class CapturingProvider(MockProvider):
        def propose(self, *, instructions, context):
            self.instructions = instructions
            return super().propose(instructions=instructions, context=context)

    provider = CapturingProvider(proposal_for())
    MigrationEngine(provider, ExecutionStrategy.LLM_ASSISTED).migrate(SOURCE, "agent.py")

    assert f'schema_version must be "{ProposalPolicy.SCHEMA_VERSION}"' in provider.instructions
