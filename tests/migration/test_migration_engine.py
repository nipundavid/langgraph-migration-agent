from textwrap import dedent

import pytest

from langgraph_migration_agent.migration.migration_engine import MigrationEngine


@pytest.fixture
def migration_engine():
    return MigrationEngine()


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


def test_migration_engine_handles_empty_source(migration_engine):
    """Verify that empty source code produces an empty migration result."""

    result = migration_engine.migrate("")

    assert result.code == ""
    assert result.diagnostics == []
