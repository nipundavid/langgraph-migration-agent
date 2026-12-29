"""Message imports must be valid in v1 whether or not a hook was migrated."""

import ast

import pytest

from langgraph_migration_agent.migration.migration_contracts import ExecutionStrategy
from langgraph_migration_agent.migration.migration_engine import MigrationEngine


LEGACY = (
    "from langgraph.types import RemoveMessage\n"
    "from langgraph.graph import REMOVE_ALL_MESSAGES, StateGraph\n"
)


@pytest.mark.parametrize(
    "call",
    [
        "agent = create_react_agent(model=model)\n",
        "agent = create_react_agent(model=model, pre_model_hook=lambda s: s)\n",
    ],
)
def test_legacy_message_imports_are_fixed_without_a_hook_migration(call):
    source = "from langgraph.prebuilt import create_react_agent\n" + LEGACY + call

    result = MigrationEngine(strategy=ExecutionStrategy.DIRECT).migrate(source)

    assert "from langchain_core.messages import RemoveMessage\n" in result.code
    assert "from langgraph.graph.message import REMOVE_ALL_MESSAGES\n" in result.code
    assert "from langgraph.graph import StateGraph\n" in result.code
    assert "from langgraph.types import RemoveMessage" not in result.code
    ast.parse(result.code)


def test_files_outside_the_migration_are_left_untouched():
    result = MigrationEngine(strategy=ExecutionStrategy.DIRECT).migrate(LEGACY)

    assert result.code == LEGACY


def test_legacy_name_listed_last_and_parenthesized_imports_stay_valid():
    source = (
        "from langgraph.prebuilt import create_react_agent\n"
        "from langgraph.graph import StateGraph, REMOVE_ALL_MESSAGES\n"
        "from langgraph.types import (\n    RemoveMessage,\n    Command,\n)\n"
        "agent = create_react_agent(model=model)\n"
    )

    result = MigrationEngine(strategy=ExecutionStrategy.DIRECT).migrate(source)

    ast.parse(result.code)
    assert "from langgraph.graph.message import REMOVE_ALL_MESSAGES\n" in result.code
    assert "from langchain_core.messages import RemoveMessage\n" in result.code
