"""Removing the last argument must not leave the closing paren indented."""

import pytest

from langgraph_migration_agent.migration.migration_contracts import ExecutionStrategy
from langgraph_migration_agent.migration.migration_engine import MigrationEngine


HOOK = (
    "from langgraph.prebuilt import create_react_agent\n"
    "from langgraph.types import RemoveMessage\n"
    "from langgraph.graph import REMOVE_ALL_MESSAGES\n\n"
    "def trim(state):\n"
    "    return {'messages': [RemoveMessage(id=REMOVE_ALL_MESSAGES), *state['messages'][-5:]]}\n\n"
)


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (
            "agent = create_react_agent(\n    model=model,\n    middleware=[log],\n    pre_model_hook=trim,\n)\n",
            "agent = create_agent(\n    model=model,\n    middleware=[log, trim_before_model],\n)\n",
        ),
        (
            "agent = create_react_agent(\n    model=model,\n    middleware=[log],\n    pre_model_hook=trim\n)\n",
            "agent = create_agent(\n    model=model,\n    middleware=[log, trim_before_model],\n)\n",
        ),
        (
            "agent = create_react_agent(model=model, middleware=[log], pre_model_hook=trim)\n",
            "agent = create_agent(model=model, middleware=[log, trim_before_model])\n",
        ),
        (
            "agent = create_react_agent(\n    model=model,\n    middleware=[log],  # keep me\n    pre_model_hook=trim,\n)\n",
            "agent = create_agent(\n    model=model,\n    middleware=[log, trim_before_model],  # keep me\n)\n",
        ),
    ],
)
def test_call_layout_survives_merging_into_existing_middleware(call, expected):
    result = MigrationEngine(strategy=ExecutionStrategy.DIRECT).migrate(HOOK + call)

    assert result.code.endswith(expected), result.code
