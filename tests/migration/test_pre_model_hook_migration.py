import json
from textwrap import dedent

import pytest

from langgraph_migration_agent.migration.contextual_proposals import (
    PreModelHookContextBuilder,
    ProposalPolicy,
    apply_validated_pre_model_hook_proposal,
)
from langgraph_migration_agent.migration.migration_contracts import AnalysisOutcome, ExecutionStrategy
from langgraph_migration_agent.migration.migration_engine import MigrationEngine
from langgraph_migration_agent.rules.pre_model_hook_migration import (
    PreModelHookMigration,
    analyze_pre_model_hook,
)
from langgraph_migration_agent.analysis.import_analyzer import ImportAnalyzer
import libcst as cst


def _source(body: str) -> str:
    return dedent(body).lstrip()


def test_transforms_only_explicit_message_overwrite_through_engine():
    source = _source('''\
        from langgraph.prebuilt import create_react_agent
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES

        def trim_messages(state):
            new_messages = state["messages"][-5:]
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *new_messages]}

        agent = create_react_agent(model=model, tools=tools, pre_model_hook=trim_messages)
    ''')

    result = MigrationEngine(strategy=ExecutionStrategy.DIRECT).migrate(source)

    assert result.scenario_analyses["R004"].outcome is AnalysisOutcome.MIGRATION_REQUIRED
    assert "@before_model" in result.code
    assert "def trim_messages_before_model(state, runtime):" in result.code
    assert "middleware=[trim_messages_before_model]" in result.code
    assert "pre_model_hook=" not in result.code
    assert "from langchain.agents.middleware import before_model" in result.code
    assert "from langchain_core.messages import RemoveMessage" in result.code
    assert "from langgraph.graph.message import REMOVE_ALL_MESSAGES" in result.code


def test_helper_dependent_hook_context_includes_local_helper():
    source = _source('''\
        from langgraph.prebuilt import create_react_agent
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES

        def trim_history(messages):
            return messages[-5:]

        def trim_messages(state):
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *trim_history(state["messages"])]}

        agent = create_react_agent(model=model, tools=tools, pre_model_hook=trim_messages)
    ''')
    module = cst.parse_module(source)
    imports = ImportAnalyzer()
    module.visit(imports)
    finding, _ = analyze_pre_model_hook(module, imports.imported_names)

    context = PreModelHookContextBuilder().build(source, "agent.py", finding)

    assert "def trim_messages" in context.hook_source
    assert any("def trim_history" in helper for helper in context.helper_sources)
    assert "pre_model_hook=trim_messages" in context.agent_call_source
    assert context.source_sha256


def test_helper_dependent_hook_is_transformed_with_helper_preserved():
    source = _source('''\
        from langgraph.prebuilt import create_react_agent
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES

        def trim_history(messages):
            return messages[-5:]

        def trim_messages(state):
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *trim_history(state["messages"])]}

        agent = create_react_agent(model=model, tools=tools, pre_model_hook=trim_messages)
    ''')
    module = cst.parse_module(source)
    imports = ImportAnalyzer()
    module.visit(imports)

    finding, candidate = analyze_pre_model_hook(module, imports.imported_names)

    assert finding.analysis.outcome is AnalysisOutcome.MIGRATION_REQUIRED
    assert "def trim_history(messages):" in candidate.code
    assert "def trim_messages_before_model(state, runtime):" in candidate.code
    assert "middleware=[trim_messages_before_model]" in candidate.code


def test_imported_hook_alias_is_inconclusive_and_left_unchanged():
    source = _source('''\
        from langgraph.prebuilt import create_react_agent
        from hooks import trim_messages as trim

        agent = create_react_agent(model=model, tools=tools, pre_model_hook=trim)
    ''')
    module = cst.parse_module(source)
    imports = ImportAnalyzer()
    module.visit(imports)

    finding, candidate = analyze_pre_model_hook(module, imports.imported_names)

    assert finding.analysis.outcome is AnalysisOutcome.ANALYSIS_INCONCLUSIVE
    assert "pre_model_hook=trim" in candidate.code
    assert "@before_model" not in candidate.code


def test_aliased_agent_constructor_import_keeps_hook_registration_unchanged():
    source = _source('''\
        from langgraph.prebuilt import create_react_agent as make_agent
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES

        def trim_messages(state):
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *state["messages"][-5:]]}

        agent = make_agent(model=model, tools=tools, pre_model_hook=trim_messages)
    ''')
    module = cst.parse_module(source)
    imports = ImportAnalyzer()
    module.visit(imports)

    finding, candidate = analyze_pre_model_hook(module, imports.imported_names)

    assert imports.has_unsupported_target_import
    assert finding.analysis.outcome is AnalysisOutcome.NO_MIGRATION_REQUIRED
    assert candidate.code == source


def test_multiple_pre_model_hook_registrations_are_inconclusive():
    source = _source('''\
        from langgraph.prebuilt import create_react_agent
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES

        def trim_messages(state):
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *state["messages"][-5:]]}

        agent_a = create_react_agent(model=model, tools=tools, pre_model_hook=trim_messages)
        agent_b = create_react_agent(model=model, tools=tools, pre_model_hook=trim_messages)
    ''')
    module = cst.parse_module(source)
    imports = ImportAnalyzer()
    module.visit(imports)

    finding, candidate = analyze_pre_model_hook(module, imports.imported_names)

    assert finding.analysis.outcome is AnalysisOutcome.ANALYSIS_INCONCLUSIVE
    assert any("Multiple pre_model_hook registrations" in item for item in finding.analysis.diagnostics)
    assert candidate.code == source


def test_existing_literal_middleware_is_preserved_when_hook_is_appended():
    source = _source('''\
        from langgraph.prebuilt import create_react_agent
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES

        def trim_messages(state):
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *state["messages"][-5:]]}

        agent = create_react_agent(
            model=model,
            tools=tools,
            middleware=[audit_middleware],
            pre_model_hook=trim_messages,
        )
    ''')
    module = cst.parse_module(source)
    imports = ImportAnalyzer()
    module.visit(imports)

    finding, candidate = analyze_pre_model_hook(module, imports.imported_names)

    assert finding.analysis.outcome is AnalysisOutcome.MIGRATION_REQUIRED
    assert "middleware=[audit_middleware, trim_messages_before_model]" in candidate.code
    assert "pre_model_hook=" not in candidate.code


def test_llm_input_messages_is_unsupported_and_not_transformed():
    source = _source('''\
        from langgraph.prebuilt import create_react_agent

        def trim_messages(state):
            return {"llm_input_messages": state["messages"][-5:]}

        agent = create_react_agent(model=model, tools=tools, pre_model_hook=trim_messages)
    ''')

    result = MigrationEngine(strategy=ExecutionStrategy.DIRECT).migrate(source)

    assert result.scenario_analyses["R004"].outcome is AnalysisOutcome.UNSUPPORTED
    assert "pre_model_hook=trim_messages" in result.code
    assert any("llm_input_messages" in item for item in result.diagnostics)


def test_unresolved_hook_is_inconclusive():
    source = _source('''\
        from langgraph.prebuilt import create_react_agent
        agent = create_react_agent(model=model, tools=tools, pre_model_hook=trim_messages)
    ''')
    module = cst.parse_module(source)
    imports = ImportAnalyzer()
    module.visit(imports)
    finding, candidate = analyze_pre_model_hook(module, imports.imported_names)

    assert finding.analysis.outcome is AnalysisOutcome.ANALYSIS_INCONCLUSIVE
    assert candidate.code == source


def _valid_proposal(context):
    return json.dumps({
        "schema_version": "2.0",
        "migration_unit_id": "R004",
        "scenario_id": context.scenario_id,
        "target_file": context.target_file,
        "source_sha256": context.source_sha256,
        "evidence_ids": list(context.evidence_ids),
        "operations": [
            {"operation": op, "hook_name": "trim_messages"}
            for op in ProposalPolicy.ALLOWED_OPERATIONS
        ],
        "rationale": "The hook explicitly replaces the messages state.",
        "assumptions": [],
        "risk_flags": ["Review behavior in the target dependency versions."],
        "confidence": 0.95,
    })


def test_structured_proposal_is_policy_checked_then_applied_as_fixed_edits():
    source = _source('''\
        from langgraph.prebuilt import create_react_agent
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES
        def trim_messages(state):
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *state["messages"][-5:]]}
        agent = create_react_agent(model=model, tools=tools, pre_model_hook=trim_messages)
    ''')
    module = cst.parse_module(source)
    imports = ImportAnalyzer()
    module.visit(imports)
    finding, _ = analyze_pre_model_hook(module, imports.imported_names)
    context = PreModelHookContextBuilder().build(source, "agent.py", finding)

    candidate, proposal = apply_validated_pre_model_hook_proposal(
        source, _valid_proposal(context), context, finding
    )

    assert proposal.scenario_id == context.scenario_id
    assert "@before_model" in candidate
    assert "pre_model_hook=" not in candidate
    assert source.startswith("from langgraph.prebuilt")


def test_proposal_rejects_stale_source_and_arbitrary_edit_field():
    source = _source('''\
        from langgraph.prebuilt import create_react_agent
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES
        def trim_messages(state):
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *state["messages"][-5:]]}
        agent = create_react_agent(model=model, tools=tools, pre_model_hook=trim_messages)
    ''')
    module = cst.parse_module(source)
    imports = ImportAnalyzer()
    module.visit(imports)
    finding, _ = analyze_pre_model_hook(module, imports.imported_names)
    context = PreModelHookContextBuilder().build(source, "agent.py", finding)

    with pytest.raises(ValueError, match="source_sha256"):
        apply_validated_pre_model_hook_proposal(
            source + "# changed\n", _valid_proposal(context), context, finding
        )
    payload = json.loads(_valid_proposal(context))
    payload["source_patch"] = "arbitrary code"
    with pytest.raises(ValueError, match="fields"):
        ProposalPolicy().validate_json(json.dumps(payload), context, finding)


def test_transform_preserves_module_docstring_and_future_import_order():
    source = _source('''\
        "Module documentation."
        from __future__ import annotations
        from langgraph.prebuilt import create_react_agent
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES

        def trim_messages(state):
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *state["messages"][-5:]]}

        agent = create_react_agent(model=model, tools=tools, pre_model_hook=trim_messages)
    ''')

    result = MigrationEngine(strategy=ExecutionStrategy.DIRECT).migrate(source)
    lines = result.code.splitlines()

    assert result.scenario_analyses["R004"].outcome is AnalysisOutcome.MIGRATION_REQUIRED
    assert lines[0] == '"Module documentation."'
    assert lines[1] == "from __future__ import annotations"
    assert lines[2] == "from langchain.agents.middleware import before_model"
    assert "from langchain_core.messages import RemoveMessage" in lines
    assert "from langgraph.graph.message import REMOVE_ALL_MESSAGES" in lines
    assert lines.index("from langchain_core.messages import RemoveMessage") < lines.index(
        "def trim_messages_before_model(state, runtime):"
    )


def test_duplicate_hook_definition_is_inconclusive():
    source = _source('''\
        from langgraph.prebuilt import create_react_agent
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES
        def trim_messages(state):
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *state["messages"][-5:]]}
        def trim_messages(state):
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *state["messages"][-3:]]}
        agent = create_react_agent(model=model, tools=tools, pre_model_hook=trim_messages)
    ''')

    result = MigrationEngine(strategy=ExecutionStrategy.DIRECT).migrate(source)

    assert result.scenario_analyses["R004"].outcome is AnalysisOutcome.ANALYSIS_INCONCLUSIVE
    assert "pre_model_hook=trim_messages" in result.code


def test_hook_called_elsewhere_keeps_working():
    source = dedent("""\
        from langgraph.prebuilt import create_react_agent
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES

        def trim(state):
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES)]}

        agent = create_react_agent(model=model, pre_model_hook=trim)
        preview = trim(sample_state)
    """)

    result = MigrationEngine(strategy=ExecutionStrategy.DIRECT).migrate(source)

    assert "\ndef trim(state):\n" in result.code
    assert "@before_model\ndef trim_before_model(state, runtime):\n    return trim(state)\n" in result.code
    assert "preview = trim(sample_state)" in result.code
    assert "middleware=[trim_before_model]" in result.code
    assert result.diagnostics == []


@pytest.mark.parametrize("taken", ["trim_before_model = 1\n", "from x import trim_before_model\n"])
def test_wrapper_name_already_in_use_is_refused(taken):
    source = taken + dedent("""\
        from langgraph.prebuilt import create_react_agent
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES

        def trim(state):
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES)]}

        agent = create_react_agent(model=model, pre_model_hook=trim)
    """)

    result = MigrationEngine(strategy=ExecutionStrategy.DIRECT).migrate(source)

    assert "@before_model" not in result.code
    assert any("already in use" in d for d in result.diagnostics)
