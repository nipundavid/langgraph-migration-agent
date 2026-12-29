"""R005: post_model_hook to @after_model middleware.

Source: "Post-model hook" in
https://docs.langchain.com/oss/python/migrate/langchain-v1

Deterministic under both strategies: for the supported shape the mapping is
mechanical, so there is nothing for a model to judge.
"""

from __future__ import annotations

from dataclasses import dataclass

import libcst as cst
from libcst import matchers as m

from langgraph_migration_agent.analysis.names import dotted_name
from langgraph_migration_agent.migration.migration_contracts import (
    AnalysisOutcome,
    AnalysisResult,
)
from langgraph_migration_agent.rules.hook_wrapper import (
    add_wrapper,
    name_in_use,
    wrapper_name,
)


@dataclass(frozen=True)
class PostModelHookFinding:
    analysis: AnalysisResult
    hook_name: str | None = None


def analyze_post_model_hook(
    module: cst.Module, imported_names: dict[str, str]
) -> PostModelHookFinding:
    """Classify using the original source only; nothing is edited here."""
    registrations = [
        (call, argument)
        for call in _agent_calls(module, imported_names)
        for argument in call.args
        if _is_keyword(argument, "post_model_hook")
    ]
    if not registrations:
        return PostModelHookFinding(AnalysisResult(
            AnalysisOutcome.NO_MIGRATION_REQUIRED, migration_unit_id="R005"
        ))
    if len(registrations) > 1:
        return _refuse("Multiple post_model_hook registrations need contextual mapping.")

    call, registration = registrations[0]
    if not isinstance(registration.value, cst.Name):
        return _refuse("post_model_hook is not a simple function reference.")
    name = registration.value.value

    definitions = [
        node for node in module.body
        if isinstance(node, cst.FunctionDef) and node.name.value == name
    ]
    if not definitions:
        return _refuse(f"Could not resolve post_model_hook '{name}' in this file.")
    if len(definitions) > 1:
        return _refuse(f"Multiple top-level definitions of '{name}' are ambiguous.")
    wrapper = wrapper_name(name, "after_model")
    if name_in_use(module, wrapper):
        return _refuse(f"The wrapper name '{wrapper}' is already in use.")
    # after_model runs in reverse list order, so placement would be a guess.
    if any(_is_keyword(a, "middleware") for a in call.args):
        return _refuse("The agent has existing middleware, so hook order is unclear.")
    if _binds_after_model(module):
        return _refuse("The name after_model is already bound in this file.")

    reason = _unsupported_shape(definitions[0])
    if reason:
        return _refuse(reason, AnalysisOutcome.UNSUPPORTED)
    return PostModelHookFinding(
        AnalysisResult(AnalysisOutcome.MIGRATION_REQUIRED, migration_unit_id="R005"), name
    )


def apply_post_model_hook(
    module: cst.Module, hook_name: str, imported_names: dict[str, str]
) -> cst.Module:
    """Apply the fixed edit. Works before or after R004 has edited the module."""
    module = module.visit(_Transformer(hook_name, imported_names))
    module = add_wrapper(module, hook_name, "after_model")
    statement = cst.parse_statement("from langchain.agents.middleware import after_model\n")
    body = list(module.body)
    index = 0
    while index < len(body) and _must_stay_first(body[index], index):
        index += 1
    body.insert(index, statement)
    return module.with_changes(body=body)


class _Transformer(cst.CSTTransformer):
    def __init__(self, hook_name: str, imported_names: dict[str, str]) -> None:
        self.hook_name = hook_name
        self.imported_names = imported_names

    def leave_Call(self, original_node, updated_node):
        if not (isinstance(updated_node.func, cst.Name)
                and updated_node.func.value in self.imported_names):
            return updated_node
        arguments = list(updated_node.args)
        hook = next((a for a in arguments if _is_keyword(a, "post_model_hook")), None)
        if hook is None:
            return updated_node
        element = cst.Element(cst.Name(wrapper_name(self.hook_name, "after_model")))
        middleware = next((a for a in arguments if _is_keyword(a, "middleware")), None)
        if middleware is None:
            # Rename in place so the call keeps its layout.
            arguments[arguments.index(hook)] = hook.with_changes(
                keyword=cst.Name("middleware"), value=cst.List([element])
            )
        else:
            # Added by R004 for the pre-model hook on the same agent.
            arguments[arguments.index(middleware)] = middleware.with_changes(
                value=middleware.value.with_changes(
                    elements=(*middleware.value.elements, element)
                )
            )
            position = arguments.index(hook)
            arguments.pop(position)
            if position == len(arguments):
                # Removing the last argument: keep its trailing comma and spacing.
                arguments[-1] = arguments[-1].with_changes(comma=hook.comma)
        return updated_node.with_changes(args=arguments)


def _refuse(
    reason: str, outcome: AnalysisOutcome = AnalysisOutcome.ANALYSIS_INCONCLUSIVE
) -> PostModelHookFinding:
    return PostModelHookFinding(AnalysisResult(
        outcome, [f"R005: {reason} The post_model_hook was left unchanged."], "R005"
    ))


def _agent_calls(module: cst.Module, imported_names: dict[str, str]) -> list[cst.Call]:
    return [
        call for call in m.findall(module, m.Call(func=m.Name()))
        if call.func.value in imported_names
    ]


def _is_keyword(argument: cst.Arg, name: str) -> bool:
    return argument.keyword is not None and argument.keyword.value == name


def _binds_after_model(module: cst.Module) -> bool:
    """True if after_model already means something other than the v1 decorator."""
    for statement in module.body:
        if isinstance(statement, cst.SimpleStatementLine):
            for small in statement.body:
                if (isinstance(small, cst.ImportFrom)
                        and dotted_name(small.module) == "langchain.agents.middleware"):
                    return False
    return bool(m.findall(module, m.Name("after_model")))


def _unsupported_shape(function: cst.FunctionDef) -> str | None:
    if function.decorators:
        return "Decorated post_model_hook functions are not supported."
    params = function.params
    positional = (*params.posonly_params, *params.params)
    if (len(positional) != 1 or positional[0].default is not None
            or isinstance(params.star_arg, (cst.Param, cst.ParamStar))
            or params.kwonly_params or params.star_kwarg is not None):
        return "The hook must accept exactly one state argument."
    if m.findall(function.body, m.Yield()):
        return "A generator hook has no after_model equivalent; it must return."
    for statement in m.findall(function.body, m.Return()):
        if not _is_state_update(statement.value):
            return ("Every return must be None or a literal dict of state keys "
                    "without jump_to.")
    return None


def _is_state_update(value: cst.BaseExpression | None) -> bool:
    if value is None or (isinstance(value, cst.Name) and value.value == "None"):
        return True
    return isinstance(value, cst.Dict) and all(
        isinstance(element, cst.DictElement)
        and isinstance(element.key, cst.SimpleString)
        and element.key.evaluated_value != "jump_to"
        for element in value.elements
    )


def _must_stay_first(statement: cst.BaseStatement, index: int) -> bool:
    """Module docstring and __future__ imports must precede other imports."""
    if m.matches(statement, m.SimpleStatementLine(body=[m.ImportFrom(module=m.Name("__future__"))])):
        return True
    return index == 0 and m.matches(
        statement, m.SimpleStatementLine(body=[m.Expr(value=m.SimpleString())])
    )
