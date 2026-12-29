"""Flag legacy arguments left on v1 create_agent. Diagnostic only; nothing is edited."""

import libcst as cst

from langgraph_migration_agent.analysis.names import dotted_name


LEFTOVER_ARGUMENTS = {
    "pre_model_hook": "R004: pre_model_hook is left on create_agent, which does not "
                      "accept it; migrate the hook manually.",
    "post_model_hook": "R005: post_model_hook is left on create_agent, which does not "
                       "accept it; migrate the hook manually.",
    "prompt": "R003: prompt is left on create_agent, which does not accept it; "
              "move it to system_prompt or middleware manually.",
}


def add_leftover_argument_flags(module: cst.Module, diagnostics: list[str]) -> list[str]:
    """Append a flag per leftover argument, unless its rule has already reported.

    Covers the unaliased top-level ``from langchain.agents import create_agent``.
    """
    if not any(_imports_create_agent(statement) for statement in module.body):
        return diagnostics

    class Finder(cst.CSTVisitor):
        def __init__(self) -> None:
            self.found: set[str] = set()

        def visit_Call(self, node: cst.Call) -> None:
            if isinstance(node.func, cst.Name) and node.func.value == "create_agent":
                self.found.update(a.keyword.value for a in node.args if a.keyword is not None)

    finder = Finder()
    module.visit(finder)
    reported = {diagnostic.split(":")[0] for diagnostic in diagnostics}
    return diagnostics + [
        message for name, message in LEFTOVER_ARGUMENTS.items()
        if name in finder.found and message.split(":")[0] not in reported
    ]


def _imports_create_agent(statement: cst.BaseStatement) -> bool:
    if not isinstance(statement, cst.SimpleStatementLine):
        return False
    return any(
        isinstance(small, cst.ImportFrom)
        and dotted_name(small.module) == "langchain.agents"
        and isinstance(small.names, tuple)
        and any(
            alias.asname is None
            and isinstance(alias.name, cst.Name)
            and alias.name.value == "create_agent"
            for alias in small.names
        )
        for small in statement.body
    )
