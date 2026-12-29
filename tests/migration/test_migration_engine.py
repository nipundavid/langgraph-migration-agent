from textwrap import dedent

import pytest

from langgraph_migration_agent.migration.migration_contracts import (
    AnalysisOutcome,
    ExecutionStrategy,
)
from langgraph_migration_agent.migration.migration_engine import MigrationEngine


@pytest.fixture
def migration_engine():
    return MigrationEngine(strategy=ExecutionStrategy.DIRECT)


def test_migration_engine_executes_all_rules(migration_engine):
    """Verify that R001, R002 and R003 execute correctly."""

    source = dedent("""\
        from langgraph.prebuilt import create_react_agent

        agent = create_react_agent(
            model=model,
            tools=tools,
            prompt="You are a helpful assistant."
        )
    """)

    expected = dedent("""\
        from langchain.agents import create_agent

        agent = create_agent(
            model=model,
            tools=tools,
            system_prompt="You are a helpful assistant."
        )
    """)

    result = migration_engine.migrate(source)

    assert result.code == expected
    assert result.diagnostics == []
    assert result.analysis.outcome is AnalysisOutcome.MIGRATION_REQUIRED
    assert result.analysis.migration_unit_id == "M001"
    assert result.strategy is ExecutionStrategy.DIRECT


def test_migration_engine_collects_rule_diagnostics(migration_engine):
    """Verify that diagnostics from R001 are returned."""

    source = dedent("""\
        from langgraph.prebuilt import create_react_agent as cra

        agent = cra(model=model, tools=tools)
    """)

    result = migration_engine.migrate(source)

    assert result.diagnostics
    assert any("R001" in diagnostic for diagnostic in result.diagnostics)

    # Aliased imports are outside the current migration scope.
    assert "create_react_agent as cra" in result.code
    assert "cra(model=model, tools=tools)" in result.code
    assert result.analysis.outcome is AnalysisOutcome.UNSUPPORTED
    assert result.strategy is None


def test_migration_engine_preserves_unrelated_code(migration_engine):
    """Verify that unrelated Python code remains unchanged."""

    source = dedent("""\
        def greet(name):
            return f"Hello, {name}!"

        result = greet("Nipun")
    """)

    result = migration_engine.migrate(source)

    assert result.code == source
    assert result.diagnostics == []
    assert result.analysis.outcome is AnalysisOutcome.NO_MIGRATION_REQUIRED
    assert result.strategy is None


def test_migration_engine_handles_empty_source(migration_engine):
    """Verify that empty source code produces an empty migration result."""

    result = migration_engine.migrate("")

    assert result.code == ""
    assert result.diagnostics == []

def test_migration_engine_does_not_migrate_unsupported_pre_model_hook(
    migration_engine,
):
    """Unsupported hook behavior should remain unchanged."""

    source = dedent("""\
        from langgraph.prebuilt import create_react_agent

        def trim_messages(state):
            return {
                "llm_input_messages": state["messages"][-5:]
            }

        agent = create_react_agent(
            model=model,
            tools=tools,
            pre_model_hook=trim_messages,
        )
    """)

    result = migration_engine.migrate(source)

    assert "pre_model_hook=trim_messages" in result.code
    assert '"llm_input_messages"' in result.code
    assert any("R004" in diagnostic for diagnostic in result.diagnostics)
    assert result.scenario_analyses["R004"].outcome is AnalysisOutcome.UNSUPPORTED

def test_migration_engine_reports_unsupported_pre_model_hook(
    migration_engine,
):
    """Verify unsupported pre_model_hook patterns produce diagnostics."""

    source = dedent("""\
        from langgraph.prebuilt import create_react_agent

        def trim_messages(state):
            return {"messages": state["messages"][-5:]}

        agent = create_react_agent(
            model=model,
            tools=tools,
            pre_model_hook=trim_messages,
        )
    """)

    result = migration_engine.migrate(source)

    # Existing R001 and R002 migrations should still execute.
    assert "from langchain.agents import create_agent" in result.code
    assert "agent = create_agent(" in result.code

    # The hook remains unchanged.
    assert "pre_model_hook=trim_messages" in result.code

    # R004 should flag the unsupported overwrite semantics.
    assert any("R004" in diagnostic for diagnostic in result.diagnostics)

def test_migration_engine_accepts_explicit_message_overwrite(
    migration_engine,
):
    source = dedent("""\
        from langgraph.prebuilt import create_react_agent
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES

        def trim_messages(state):
            new_messages = state["messages"][-5:]
            return {
                "messages": [
                    RemoveMessage(id=REMOVE_ALL_MESSAGES),
                    *new_messages,
                ]
            }

        agent = create_react_agent(
            model=model,
            tools=tools,
            pre_model_hook=trim_messages,
        )
    """)

    result = migration_engine.migrate(source)

    assert "pre_model_hook=" not in result.code
    assert "@before_model" in result.code
    assert "middleware=[trim_messages_before_model]" in result.code
    assert result.scenario_analyses["R004"].outcome is AnalysisOutcome.MIGRATION_REQUIRED

def test_migration_engine_reports_lambda_pre_model_hook(
    migration_engine,
):
    source = dedent("""\
        from langgraph.prebuilt import create_react_agent

        agent = create_react_agent(
            model=model,
            tools=tools,
            pre_model_hook=lambda state: {
                "messages": state["messages"][-5:]
            },
        )
    """)

    result = migration_engine.migrate(source)

    assert "pre_model_hook=lambda state" in result.code
    assert any("R004" in diagnostic for diagnostic in result.diagnostics)

def test_migration_engine_reports_function_call_pre_model_hook(
    migration_engine,
):
    source = dedent("""\
        from langgraph.prebuilt import create_react_agent

        def get_hook():
            return trim_messages

        agent = create_react_agent(
            model=model,
            tools=tools,
            pre_model_hook=get_hook(),
        )
    """)

    result = migration_engine.migrate(source)

    assert "pre_model_hook=get_hook()" in result.code
    assert any("R004" in diagnostic for diagnostic in result.diagnostics)

def test_migration_engine_reports_unresolved_pre_model_hook(
    migration_engine,
):
    source = dedent("""\
        from langgraph.prebuilt import create_react_agent

        agent = create_react_agent(
            model=model,
            tools=tools,
            pre_model_hook=trim_messages,
        )
    """)

    result = migration_engine.migrate(source)

    assert "pre_model_hook=trim_messages" in result.code
    assert any("R004" in diagnostic for diagnostic in result.diagnostics)

def test_migration_engine_reports_string_overwrite_constant(
    migration_engine,
):
    source = dedent("""\
        from langgraph.prebuilt import create_react_agent
        from langgraph.types import RemoveMessage

        def trim_messages(state):
            new_messages = state["messages"][-5:]
            return {
                "messages": [
                    RemoveMessage(id="REMOVE_ALL_MESSAGES"),
                    *new_messages,
                ]
            }

        agent = create_react_agent(
            model=model,
            tools=tools,
            pre_model_hook=trim_messages,
        )
    """)

    result = migration_engine.migrate(source)

    assert "pre_model_hook=trim_messages" in result.code
    assert any("R004" in diagnostic for diagnostic in result.diagnostics)

def test_migration_engine_does_not_accept_unrelated_remove_message(
    migration_engine,
):
    source = dedent("""\
        from langgraph.prebuilt import create_react_agent
        from langgraph.types import RemoveMessage

        def trim_messages(state):
            RemoveMessage(id=REMOVE_ALL_MESSAGES)
            return {"messages": state["messages"][-5:]}

        agent = create_react_agent(
            model=model,
            tools=tools,
            pre_model_hook=trim_messages,
        )
    """)

    result = migration_engine.migrate(source)

    assert "pre_model_hook=trim_messages" in result.code
    assert any("R004" in diagnostic for diagnostic in result.diagnostics)

def test_migration_engine_reports_each_unsupported_pre_model_hook(
    migration_engine,
):
    source = dedent("""\
        from langgraph.prebuilt import create_react_agent

        def trim_messages(state):
            return {"messages": state["messages"][-5:]}

        def trim_messages_alt(state):
            return {"messages": state["messages"][-3:]}

        agent_a = create_react_agent(
            model=model,
            tools=tools,
            pre_model_hook=trim_messages,
        )

        agent_b = create_react_agent(
            model=model,
            tools=tools,
            pre_model_hook=trim_messages_alt,
        )
    """)

    result = migration_engine.migrate(source)

    r004_diagnostics = [
        diagnostic
        for diagnostic in result.diagnostics
        if "R004" in diagnostic
    ]

    assert len(r004_diagnostics) == 1
    assert result.scenario_analyses["R004"].outcome is AnalysisOutcome.ANALYSIS_INCONCLUSIVE
    assert "pre_model_hook=trim_messages" in result.code
    assert "pre_model_hook=trim_messages_alt" in result.code

def test_analysis_outcomes_and_execution_strategies_are_separate():
    """All target analysis outcomes exist independently from execution strategy."""
    from langgraph_migration_agent.migration.migration_contracts import AnalysisResult

    assert {item.value for item in AnalysisOutcome} == {
        "MIGRATION_REQUIRED",
        "NO_MIGRATION_REQUIRED",
        "UNSUPPORTED",
        "ANALYSIS_INCONCLUSIVE",
    }
    assert {item.value for item in ExecutionStrategy} == {"DIRECT", "LLM_ASSISTED"}
    inconclusive = AnalysisResult(AnalysisOutcome.ANALYSIS_INCONCLUSIVE)
    assert inconclusive.outcome is AnalysisOutcome.ANALYSIS_INCONCLUSIVE


def test_wildcard_import_is_unsupported_and_left_unchanged(migration_engine):
    source = "from langgraph.prebuilt import *\n"

    result = migration_engine.migrate(source)

    assert result.code == source
    assert result.analysis.outcome is AnalysisOutcome.UNSUPPORTED
    assert result.strategy is None
