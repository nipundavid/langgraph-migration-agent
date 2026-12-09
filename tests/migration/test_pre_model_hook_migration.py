
import pytest

# Proposed interface for the Phase 2 migration.
from langgraph_migration_agent.rules.pre_model_hook_migration import (
    migrate_pre_model_hook,
)


def test_migrates_simple_pre_model_hook():
    source = '''
from langgraph.prebuilt import create_react_agent

def trim_messages(state):
    return {"messages": state["messages"][-5:]}

agent = create_react_agent(
    model=model,
    tools=tools,
    pre_model_hook=trim_messages,
)
'''

    expected = '''
from langchain.agents import create_agent
from langchain.agents.middleware import before_model

@before_model
def trim_messages(state, runtime):
    return {"messages": state["messages"][-5:]}

agent = create_agent(
    model=model,
    tools=tools,
    middleware=[trim_messages],
)
'''

    migrated = migrate_pre_model_hook(source)

    assert migrated == expected


def test_preserves_hook_helper_function():
    source = '''
from langgraph.prebuilt import create_react_agent

def trim_history(messages):
    return messages[-5:]

def trim_messages(state):
    return {"messages": trim_history(state["messages"])}

agent = create_react_agent(
    model=model,
    tools=tools,
    pre_model_hook=trim_messages,
)
'''

    migrated = migrate_pre_model_hook(source)

    assert "def trim_history(messages):" in migrated
    assert "return messages[-5:]" in migrated
    assert "trim_history(state[\"messages\"])" in migrated
    assert "@before_model" in migrated
    assert "pre_model_hook=trim_messages" not in migrated
    assert "middleware=[trim_messages]" in migrated


def test_does_not_wrap_unregistered_helper_function():
    source = '''
from langgraph.prebuilt import create_react_agent

def trim_messages(state):
    return {"messages": state["messages"][-5:]}

agent = create_react_agent(
    model=model,
    tools=tools,
)
'''

    expected = '''
from langchain.agents import create_agent

def trim_messages(state):
    return {"messages": state["messages"][-5:]}

agent = create_agent(
    model=model,
    tools=tools,
)
'''

    migrated = migrate_pre_model_hook(source)

    assert migrated == expected


def test_does_not_migrate_unsupported_llm_input_messages():
    source = '''
from langgraph.prebuilt import create_react_agent

def prepare_model_input(state):
    return {"llm_input_messages": state["messages"][-5:]}

agent = create_react_agent(
    model=model,
    tools=tools,
    pre_model_hook=prepare_model_input,
)
'''

    migrated = migrate_pre_model_hook(source)

    # Iteration 1: this pattern is unsupported and must remain unchanged.
    assert migrated == source
