"""Conservative analysis and controlled transformation for legacy pre-model hooks."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

import libcst as cst

from langgraph_migration_agent.migration.migration_contracts import (
    AnalysisOutcome,
    AnalysisResult,
)


@dataclass(frozen=True)
class PreModelHookFinding:
    analysis: AnalysisResult
    hook_name: str | None = None
    evidence_ids: tuple[str, ...] = ()


class PreModelHookMigration(cst.CSTVisitor):
    """Analyze R004 candidates using only evidence in the current module."""

    def __init__(self, imported_names: dict[str, str]) -> None:
        self.imported_names = imported_names
        self.diagnostics: list[str] = []
        self.hook_functions: dict[str, cst.FunctionDef] = {}
        self.duplicate_function_names: set[str] = set()
        self.hook_calls: list[tuple[cst.Call, cst.Name]] = []
        self.has_required_overwrite_imports = False

    def visit_Module(self, node: cst.Module) -> None:
        for statement in node.body:
            if not isinstance(statement, cst.FunctionDef):
                continue
            if statement.name.value in self.hook_functions:
                self.duplicate_function_names.add(statement.name.value)
            self.hook_functions[statement.name.value] = statement
        has_remove_message = False
        has_remove_all = False
        for line in node.body:
            if not isinstance(line, cst.SimpleStatementLine):
                continue
            for statement in line.body:
                if not isinstance(statement, cst.ImportFrom) or not isinstance(statement.names, tuple):
                    continue
                module_name = _dotted_name(statement.module)
                for alias in statement.names:
                    if not isinstance(alias, cst.ImportAlias) or alias.asname is not None:
                        continue
                    if not isinstance(alias.name, cst.Name):
                        continue
                    if alias.name.value == "RemoveMessage" and module_name in {
                        "langgraph.types", "langchain_core.messages"
                    }:
                        has_remove_message = True
                    if alias.name.value == "REMOVE_ALL_MESSAGES" and module_name in {
                        "langgraph.graph", "langgraph.graph.message"
                    }:
                        has_remove_all = True
        self.has_required_overwrite_imports = has_remove_message and has_remove_all

    def visit_Call(self, node: cst.Call) -> None:
        if not (isinstance(node.func, cst.Name) and node.func.value in self.imported_names):
            return
        for arg in node.args:
            if arg.keyword is None or arg.keyword.value != "pre_model_hook":
                continue
            if isinstance(arg.value, cst.Name):
                self.hook_calls.append((node, arg.value))
            else:
                self.diagnostics.append(
                    "R004: pre_model_hook is not a simple function reference; "
                    "analysis is inconclusive and no hook transformation was made."
                )

    def classify(self) -> PreModelHookFinding:
        if not self.hook_calls and not self.diagnostics:
            return PreModelHookFinding(AnalysisResult(
                AnalysisOutcome.NO_MIGRATION_REQUIRED, migration_unit_id="R004"
            ))
        if self.diagnostics:
            return PreModelHookFinding(AnalysisResult(
                AnalysisOutcome.ANALYSIS_INCONCLUSIVE,
                list(self.diagnostics), "R004"
            ))
        if len(self.hook_calls) != 1:
            return PreModelHookFinding(AnalysisResult(
                AnalysisOutcome.ANALYSIS_INCONCLUSIVE,
                ["R004: Multiple pre_model_hook registrations need contextual mapping; no hook transformation was made."],
                "R004",
            ))
        registered_call, hook_ref = self.hook_calls[0]
        middleware = next((a for a in registered_call.args if a.keyword is not None and a.keyword.value == "middleware"), None)
        if middleware is not None and not isinstance(middleware.value, cst.List):
            return PreModelHookFinding(AnalysisResult(
                AnalysisOutcome.ANALYSIS_INCONCLUSIVE,
                ["R004: Existing middleware is not a literal list; no hook transformation was made."],
                "R004",
            ))
        if hook_ref.value in self.duplicate_function_names:
            return PreModelHookFinding(AnalysisResult(
                AnalysisOutcome.ANALYSIS_INCONCLUSIVE,
                [f"R004: Multiple top-level definitions of '{hook_ref.value}' make the hook binding ambiguous; no hook transformation was made."],
                "R004",
            ))
        hook = self.hook_functions.get(hook_ref.value)
        if hook is None:
            return PreModelHookFinding(AnalysisResult(
                AnalysisOutcome.ANALYSIS_INCONCLUSIVE,
                [f"R004: Could not resolve pre_model_hook '{hook_ref.value}'; no hook transformation was made."],
                "R004",
            ))
        reason = self._unsupported_shape(hook)
        if reason:
            return PreModelHookFinding(AnalysisResult(
                AnalysisOutcome.UNSUPPORTED,
                [f"R004: {reason} No hook transformation was made."],
                "R004",
            ))
        if not self.has_required_overwrite_imports:
            return PreModelHookFinding(AnalysisResult(
                AnalysisOutcome.ANALYSIS_INCONCLUSIVE,
                ["R004: The message replacement symbols are not proven to be the LangGraph RemoveMessage and REMOVE_ALL_MESSAGES imports; no hook transformation was made."],
                "R004",
            ))
        return PreModelHookFinding(
            AnalysisResult(AnalysisOutcome.MIGRATION_REQUIRED, migration_unit_id="R004"),
            hook_ref.value,
            ("hook:function:" + hook_ref.value, "registration:pre_model_hook"),
        )

    @staticmethod
    def _unsupported_shape(function: cst.FunctionDef) -> str | None:
        if function.decorators:
            return "Decorated pre_model_hook functions are outside the direct migration contract."
        params = function.params
        positional = (*params.posonly_params, *params.params)
        has_vararg = isinstance(params.star_arg, (cst.Param, cst.ParamStar))
        required_kwonly = any(param.default is None for param in params.kwonly_params)
        if len(positional) != 1 or positional[0].default is not None or has_vararg or required_kwonly:
            return "The hook must accept exactly one required positional state argument."
        detector = _ReturnShapeDetector(function)
        function.visit(detector)
        if detector.llm_input:
            return "The hook returns llm_input_messages, which changes model input without updating state and has no safe direct @before_model mapping."
        if not detector.messages:
            return "The hook return shape could not be established as a messages state overwrite."
        if not detector.explicit_overwrite or detector.return_count != detector.overwrite_return_count:
            return "Every explicit hook return must replace messages with RemoveMessage(id=REMOVE_ALL_MESSAGES), so reducer behavior is unambiguous."
        if not function.body.body or not (
            isinstance(function.body.body[-1], cst.SimpleStatementLine)
            and len(function.body.body[-1].body) == 1
            and isinstance(function.body.body[-1].body[0], cst.Return)
        ):
            return "The hook may fall through without a replacement result."
        return None


def analyze_pre_model_hook(
    module: cst.Module, imported_names: dict[str, str]
) -> tuple[PreModelHookFinding, cst.Module]:
    analyzer = PreModelHookMigration(imported_names)
    module.visit(analyzer)
    finding = analyzer.classify()
    if finding.analysis.outcome is not AnalysisOutcome.MIGRATION_REQUIRED:
        return finding, module
    return finding, _apply_controlled_transform(module, finding.hook_name or "", imported_names)


class _ReturnShapeDetector(cst.CSTVisitor):
    def __init__(self, root_function: cst.FunctionDef) -> None:
        self.root_function = root_function
        self.llm_input = False
        self.messages = False
        self.explicit_overwrite = False
        self.return_count = 0
        self.overwrite_return_count = 0

    def visit_FunctionDef(self, node: cst.FunctionDef) -> bool | None:
        if node is not self.root_function:
            return False
        return True

    def visit_Return(self, node: cst.Return) -> None:
        self.return_count += 1
        if not isinstance(node.value, cst.Dict):
            return
        for pair in node.value.elements:
            if not isinstance(pair, cst.DictElement) or not isinstance(pair.key, cst.SimpleString):
                continue
            try:
                key = pair.key.evaluated_value
            except Exception:
                continue
            if key == "llm_input_messages":
                self.llm_input = True
            if key != "messages":
                continue
            self.messages = True
            value = pair.value
            if not isinstance(value, cst.List) or not value.elements:
                continue
            first = value.elements[0]
            if not isinstance(first, cst.Element) or not isinstance(first.value, cst.Call):
                continue
            call = first.value
            if not (isinstance(call.func, cst.Name) and call.func.value == "RemoveMessage"):
                continue
            has_overwrite = any(
                arg.keyword is not None and arg.keyword.value == "id"
                and isinstance(arg.value, cst.Name)
                and arg.value.value == "REMOVE_ALL_MESSAGES"
                for arg in call.args
            )
            self.explicit_overwrite = self.explicit_overwrite or has_overwrite
            if has_overwrite:
                self.overwrite_return_count += 1


class _R004Transformer(cst.CSTTransformer):
    def __init__(self, hook_function: cst.FunctionDef, hook_name: str, imported_names: dict[str, str]) -> None:
        self.hook_function = hook_function
        self.hook_name = hook_name
        self.imported_names = imported_names

    def leave_FunctionDef(self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef) -> cst.FunctionDef:
        if original_node is not self.hook_function:
            return updated_node
        params = updated_node.params
        runtime = cst.Param(name=cst.Name("runtime"))
        if params.params:
            params = params.with_changes(params=(*params.params, runtime))
        else:
            params = params.with_changes(params=(runtime,))
        return updated_node.with_changes(
            params=params,
            decorators=(cst.Decorator(decorator=cst.Name("before_model")), *updated_node.decorators),
        )

    def leave_Call(self, original_node: cst.Call, updated_node: cst.Call) -> cst.Call:
        if not (isinstance(original_node.func, cst.Name) and original_node.func.value in self.imported_names):
            return updated_node
        args = list(updated_node.args)
        hook_arg = next((a for a in args if a.keyword is not None and a.keyword.value == "pre_model_hook"), None)
        if hook_arg is None or not isinstance(hook_arg.value, cst.Name) or hook_arg.value.value != self.hook_name:
            return updated_node
        middleware = next((a for a in args if a.keyword is not None and a.keyword.value == "middleware"), None)
        args.remove(hook_arg)
        if middleware is None:
            args.append(hook_arg.with_changes(
                keyword=cst.Name("middleware"),
                value=cst.List([cst.Element(cst.Name(self.hook_name))]),
            ))
        elif isinstance(middleware.value, cst.List):
            replacement = middleware.with_changes(value=middleware.value.with_changes(
                elements=(*middleware.value.elements, cst.Element(cst.Name(self.hook_name)))
            ))
            args[args.index(middleware)] = replacement
        else:
            # This branch is rejected during preflight; retain a defensive guard.
            return original_node
        return updated_node.with_changes(args=tuple(args))


def _apply_controlled_transform(
    module: cst.Module, hook_name: str, imported_names: dict[str, str]
) -> cst.Module:
    # Middleware expressions must be literal lists so the operation is fully deterministic.
    class MiddlewarePreflight(cst.CSTVisitor):
        unsafe = False
        def visit_Call(self, node: cst.Call) -> None:
            if not (isinstance(node.func, cst.Name) and node.func.value in imported_names):
                return
            has_hook = any(a.keyword is not None and a.keyword.value == "pre_model_hook" for a in node.args)
            middleware = next((a for a in node.args if a.keyword is not None and a.keyword.value == "middleware"), None)
            if has_hook and middleware is not None and not isinstance(middleware.value, cst.List):
                self.unsafe = True
    preflight = MiddlewarePreflight()
    module.visit(preflight)
    if preflight.unsafe:
        return module
    hook_function = next((
        statement for statement in module.body
        if isinstance(statement, cst.FunctionDef) and statement.name.value == hook_name
    ), None)
    if hook_function is None:
        return module
    transformed = module.visit(_R004Transformer(hook_function, hook_name, imported_names))
    transformed = _rewrite_message_imports(transformed)
    has_import = False
    for statement in transformed.body:
        if not isinstance(statement, cst.SimpleStatementLine):
            continue
        for small in statement.body:
            if not isinstance(small, cst.ImportFrom) or not isinstance(small.module, cst.Attribute):
                continue
            module = small.module
            if not (isinstance(module.value, cst.Attribute)
                    and isinstance(module.value.value, cst.Name)
                    and module.value.value.value == "langchain"
                    and module.value.attr.value == "agents"
                    and module.attr.value == "middleware"):
                continue
            if isinstance(small.names, tuple) and any(
                isinstance(alias, cst.ImportAlias) and isinstance(alias.name, cst.Name)
                and alias.name.value == "before_model" for alias in small.names
            ):
                has_import = True
                break
        if has_import:
            break
    if has_import:
        return transformed
    body = list(transformed.body)
    insert_at = 0
    if body and _is_module_docstring(body[0]):
        insert_at = 1
    while insert_at < len(body) and _is_future_import(body[insert_at]):
        insert_at += 1
    body.insert(insert_at, cst.SimpleStatementLine(body=(cst.ImportFrom(
        module=cst.Attribute(value=cst.Attribute(value=cst.Name("langchain"), attr=cst.Name("agents")), attr=cst.Name("middleware")),
        names=(cst.ImportAlias(name=cst.Name("before_model")),),
    ),)))
    return transformed.with_changes(body=tuple(body))



def _dotted_name(node: cst.BaseExpression | None) -> str:
    if isinstance(node, cst.Name):
        return node.value
    if isinstance(node, cst.Attribute):
        prefix = _dotted_name(node.value)
        return f"{prefix}.{node.attr.value}" if prefix else node.attr.value
    return ""


def _rewrite_message_imports(module: cst.Module) -> cst.Module:
    """Move legacy message helper imports to their LangGraph v1 package paths."""
    rewrites = {
        ("langgraph.types", "RemoveMessage"): "langchain_core.messages",
        ("langgraph.graph", "REMOVE_ALL_MESSAGES"): "langgraph.graph.message",
    }
    body: list[cst.BaseStatement] = []
    for statement in module.body:
        if not isinstance(statement, cst.SimpleStatementLine):
            body.append(statement)
            continue

        updated_small: list[cst.BaseSmallStatement] = []
        additions: list[cst.BaseStatement] = []
        for small in statement.body:
            if not isinstance(small, cst.ImportFrom) or not isinstance(small.names, tuple):
                updated_small.append(small)
                continue
            old_module = _dotted_name(small.module)
            matching = [
                alias for alias in small.names
                if isinstance(alias, cst.ImportAlias)
                and isinstance(alias.name, cst.Name)
                and (old_module, alias.name.value) in rewrites
            ]
            if not matching:
                updated_small.append(small)
                continue

            destinations = {rewrites[(old_module, alias.name.value)] for alias in matching}
            if len(destinations) == 1 and len(matching) == len(small.names):
                updated_small.append(small.with_changes(module=cst.parse_expression(destinations.pop())))
                continue

            remaining = tuple(alias for alias in small.names if alias not in matching)
            if remaining:
                updated_small.append(small.with_changes(names=remaining))
            destinations_to_aliases: dict[str, list[cst.ImportAlias]] = {}
            for alias in matching:
                destination = rewrites[(old_module, alias.name.value)]
                destinations_to_aliases.setdefault(destination, []).append(alias)
            additions.extend(
                cst.SimpleStatementLine(body=(cst.ImportFrom(
                    module=cst.parse_expression(destination),
                    names=tuple(aliases),
                ),))
                for destination, aliases in destinations_to_aliases.items()
            )

        body.append(statement.with_changes(body=tuple(updated_small)))
        body.extend(additions)
    return module.with_changes(body=tuple(body))


def _is_future_import(statement: cst.BaseStatement) -> bool:
    return (
        isinstance(statement, cst.SimpleStatementLine)
        and len(statement.body) == 1
        and isinstance(statement.body[0], cst.ImportFrom)
        and isinstance(statement.body[0].module, cst.Name)
        and statement.body[0].module.value == "__future__"
    )


def _is_module_docstring(statement: cst.BaseStatement) -> bool:
    return (
        isinstance(statement, cst.SimpleStatementLine)
        and len(statement.body) == 1
        and isinstance(statement.body[0], cst.Expr)
        and isinstance(statement.body[0].value, cst.SimpleString)
    )


def source_digest(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()
