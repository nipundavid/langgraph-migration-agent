"""create_agent has no pre_model_hook, so a leftover one must be flagged, never edited."""

import pytest

from langgraph_migration_agent.migration.migration_contracts import ExecutionStrategy
from langgraph_migration_agent.migration.migration_engine import MigrationEngine


CALL = "agent = create_agent(model=model, pre_model_hook=trim)\n"
V1_IMPORT = "from langchain.agents import create_agent\n"
OLD_AGENT = (
    "from langgraph.prebuilt import create_react_agent\n"
    "other = create_react_agent(model=model)\n"
)


def leftover_flags(source):
    result = MigrationEngine(strategy=ExecutionStrategy.DIRECT).migrate(source)
    return result, [d for d in result.diagnostics if "left on create_agent" in d]


@pytest.mark.parametrize("source", [V1_IMPORT + CALL, V1_IMPORT + CALL + OLD_AGENT])
def test_leftover_hook_is_flagged(source):
    result, flags = leftover_flags(source)

    assert len(flags) == 1
    assert flags[0].startswith("R004:")
    assert CALL in result.code


@pytest.mark.parametrize(
    "source",
    [
        V1_IMPORT + "agent = create_agent(model=model)\n",
        "from mylib import create_agent\n" + CALL,
    ],
)
def test_other_calls_are_not_flagged(source):
    _, flags = leftover_flags(source)

    assert flags == []


@pytest.mark.parametrize(
    "source",
    [
        # Migrated in this run: R003 only renames a literal string.
        "from langgraph.prebuilt import create_react_agent\n"
        "agent = create_react_agent(model=model, prompt=TEXT)\n",
        # Already on create_agent, as on a rerun.
        V1_IMPORT + "agent = create_agent(model=model, prompt=TEXT)\n",
    ],
)
def test_leftover_prompt_is_flagged(source):
    result = MigrationEngine(strategy=ExecutionStrategy.DIRECT).migrate(source)

    flags = [d for d in result.diagnostics if "left on create_agent" in d]
    assert len(flags) == 1
    assert flags[0].startswith("R003:")
    assert "create_agent(model=model, prompt=TEXT)" in result.code


def test_renamed_literal_prompt_is_not_flagged():
    source = (
        "from langgraph.prebuilt import create_react_agent\n"
        'agent = create_react_agent(model=model, prompt="Be brief.")\n'
    )

    _, flags = leftover_flags(source)

    assert flags == []
