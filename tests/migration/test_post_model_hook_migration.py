"""R005: post_model_hook is wrapped in @after_model middleware, only for shapes that map exactly."""

import ast
from textwrap import dedent

import pytest

from langgraph_migration_agent.migration.migration_contracts import (
    AnalysisOutcome,
    ExecutionStrategy,
)
from langgraph_migration_agent.migration.migration_engine import MigrationEngine


IMPORT = "from langgraph.prebuilt import create_react_agent\n"
HOOK = dedent("""\

    def check_reply(state):
        if state["messages"]:
            return {"checked": True}
        return None

    """)
CALL = "agent = create_react_agent(model=model, post_model_hook=check_reply)\n"


def migrate(source):
    return MigrationEngine(strategy=ExecutionStrategy.DIRECT).migrate(source)


def test_supported_hook_becomes_after_model_middleware():
    result = migrate(IMPORT + HOOK + CALL)

    assert "from langchain.agents.middleware import after_model\n" in result.code
    # The original function is left exactly as written.
    assert HOOK in result.code
    assert "    return check_reply(state)\n" in result.code
    assert "@after_model\ndef check_reply_after_model(state, runtime):" in result.code
    assert "create_agent(model=model, middleware=[check_reply_after_model])" in result.code
    assert result.diagnostics == []
    assert result.scenario_analyses["R005"].outcome is AnalysisOutcome.MIGRATION_REQUIRED
    ast.parse(result.code)


def test_async_hook_is_supported():
    result = migrate(IMPORT + HOOK.replace("def check", "async def check") + CALL)

    assert "@after_model\nasync def check_reply_after_model(state, runtime):\n    return await check_reply(state)\n" in result.code
    ast.parse(result.code)


def test_pre_and_post_hooks_on_one_agent_both_migrate():
    source = IMPORT + dedent("""\
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES

        def trim(state):
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *state["messages"][-5:]]}
        """) + HOOK + dedent("""\
        agent = create_react_agent(
            model=model,
            pre_model_hook=trim,
            post_model_hook=check_reply,
        )
        """)

    result = migrate(source)

    assert "@before_model\ndef trim_before_model(state, runtime):" in result.code
    assert "@after_model\ndef check_reply_after_model(state, runtime):" in result.code
    assert "middleware=[trim_before_model, check_reply_after_model]" in result.code
    assert "_model_hook=" not in result.code
    assert result.diagnostics == []
    ast.parse(result.code)


@pytest.mark.parametrize(
    ("hook", "call", "reason"),
    [
        (HOOK, "agent = create_react_agent(model=model, post_model_hook=lambda s: None)\n",
         "not a simple function reference"),
        (HOOK, CALL + CALL.replace("agent =", "other ="), "Multiple post_model_hook"),
        ("", "from hooks import check_reply\n" + CALL, "Could not resolve"),
        (HOOK + HOOK, CALL, "Multiple top-level definitions"),
        (HOOK, CALL.replace("model=model", "model=model, middleware=[other]"),
         "existing middleware"),
        (HOOK + "check_reply_after_model = 1\n", CALL, "already in use"),
        (HOOK.replace("(state)", "(state, config)"), CALL, "exactly one"),
        ("@trace\n" + HOOK.lstrip(), CALL, "Decorated"),
        (HOOK.replace("return None", "return Command(goto='x')"), CALL, "return"),
        (HOOK.replace('{"checked": True}', '{"jump_to": "end"}'), CALL, "return"),
        (HOOK.replace("return None", "yield None"), CALL, "return"),
        ("after_model = 1\n" + HOOK, CALL, "already bound"),
    ],
)
def test_unclear_shapes_are_left_unchanged_and_flagged(hook, call, reason):
    result = migrate(IMPORT + hook + call)

    flags = [d for d in result.diagnostics if d.startswith("R005:")]
    assert len(flags) == 1 and reason in flags[0]
    assert "post_model_hook=" in result.code
    assert "@after_model" not in result.code
    assert "create_agent(" in result.code
    assert result.scenario_analyses["R005"].outcome is not AnalysisOutcome.MIGRATION_REQUIRED


def test_hook_called_elsewhere_keeps_working():
    result = migrate(IMPORT + HOOK + CALL + "preview = check_reply(sample)\n")

    assert HOOK in result.code
    assert "preview = check_reply(sample)" in result.code
    assert "middleware=[check_reply_after_model]" in result.code
    assert result.diagnostics == []


def test_same_function_can_be_both_hooks():
    source = IMPORT + dedent("""\
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES

        def trim(state):
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES)]}

        agent = create_react_agent(model=model, pre_model_hook=trim, post_model_hook=trim)
        """)

    result = migrate(source)

    assert "middleware=[trim_before_model, trim_after_model]" in result.code
    assert result.diagnostics == []
    ast.parse(result.code)


def test_leftover_on_create_agent_is_flagged():
    source = "from langchain.agents import create_agent\nagent = create_agent(post_model_hook=h)\n"

    result = migrate(source)

    assert [d.split(":")[0] for d in result.diagnostics] == ["R005"]
    assert result.code == source
