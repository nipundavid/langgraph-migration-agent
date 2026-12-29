"""Register a legacy hook as middleware without changing the hook itself.

The original function stays exactly as written, so code that calls or imports it
keeps working. A new wrapper carries the decorator and the runtime parameter.
"""

import libcst as cst
from libcst import matchers as m


def wrapper_name(hook_name: str, kind: str) -> str:
    """``kind`` is the decorator: before_model or after_model."""
    return f"{hook_name}_{kind}"


def name_in_use(module: cst.Module, name: str) -> bool:
    return bool(m.findall(module, m.Name(name)))


def add_wrapper(module: cst.Module, hook_name: str, kind: str) -> cst.Module:
    """Insert the wrapper directly after the top-level definition of the hook."""
    body = list(module.body)
    index, hook = next(
        (index, statement) for index, statement in enumerate(body)
        if isinstance(statement, cst.FunctionDef) and statement.name.value == hook_name
    )
    is_async = hook.asynchronous is not None
    wrapper = cst.parse_statement(
        f"@{kind}\n"
        f"{'async ' if is_async else ''}def {wrapper_name(hook_name, kind)}(state, runtime):\n"
        f"    return {'await ' if is_async else ''}{hook_name}(state)\n",
        config=module.config_for_parsing,
    ).with_changes(leading_lines=(cst.EmptyLine(), cst.EmptyLine()))
    body.insert(index + 1, wrapper)
    return module.with_changes(body=body)
