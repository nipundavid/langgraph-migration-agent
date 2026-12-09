import libcst as cst


class PreModelHookMigration(cst.CSTVisitor):
    """Inspect pre_model_hook registrations for safe overwrite semantics."""

    def __init__(self, imported_names: dict[str, str]) -> None:
        self.imported_names = imported_names
        self.diagnostics: list[str] = []
        self.hook_functions: dict[str, cst.FunctionDef] = {}

    def visit_Module(self, node: cst.Module) -> None:
        # Collect top-level functions so hook references can be resolved.
        self.hook_functions = {
            statement.name.value: statement
            for statement in node.body
            if isinstance(statement, cst.FunctionDef)
        }

    def visit_Call(self, node: cst.Call) -> None:
        # Only inspect calls to the imported migration target.
        if not (
            isinstance(node.func, cst.Name)
            and node.func.value in self.imported_names
        ):
            return

        for arg in node.args:
            if (
                arg.keyword is None
                or arg.keyword.value != "pre_model_hook"
            ):
                continue

            if not isinstance(arg.value, cst.Name):
                self.diagnostics.append(
                    "R004: pre_model_hook is not a simple function reference; "
                    "manual review required."
                )
                continue

            hook_name = arg.value.value
            hook_function = self.hook_functions.get(hook_name)

            if hook_function is None:
                self.diagnostics.append(
                    f"R004: Could not resolve pre_model_hook '{hook_name}'; "
                    "manual review required."
                )
                continue

            if (
                not self._uses_explicit_overwrite(hook_function)
                and not self._returns_llm_input_messages(hook_function)
            ):
                self.diagnostics.append(
                    f"R004: pre_model_hook '{hook_name}' does not use the "
                    "explicit RemoveMessage(REMOVE_ALL_MESSAGES) overwrite "
                    "pattern; automatic migration is not supported."
                )

    @staticmethod
    def _uses_explicit_overwrite(
        function: cst.FunctionDef,
    ) -> bool:
        class OverwriteDetector(cst.CSTVisitor):
            found = False

            def visit_Return(self, node: cst.Return) -> None:
                if not isinstance(node.value, cst.Dict):
                    return

                # Inspect only the returned "messages" value.
                for dict_element in node.value.elements:
                    if not isinstance(dict_element, cst.DictElement):
                        continue

                    key = dict_element.key

                    if not (
                        isinstance(key, cst.SimpleString)
                        and key.evaluated_value == "messages"
                    ):
                        continue

                    messages_value = dict_element.value

                    if not isinstance(messages_value, cst.List):
                        continue

                    # Look for RemoveMessage directly in the returned list.
                    for list_element in messages_value.elements:
                        if not isinstance(list_element, cst.Element):
                            continue

                        call = list_element.value

                        if not (
                            isinstance(call, cst.Call)
                            and isinstance(call.func, cst.Name)
                            and call.func.value == "RemoveMessage"
                        ):
                            continue

                        for arg in call.args:
                            if (
                                arg.keyword is not None
                                and arg.keyword.value == "id"
                                and isinstance(arg.value, cst.Name)
                                and arg.value.value == "REMOVE_ALL_MESSAGES"
                            ):
                                self.found = True

        detector = OverwriteDetector()
        function.visit(detector)

        return detector.found

    @staticmethod
    def _returns_llm_input_messages(
        function: cst.FunctionDef,
    ) -> bool:
        class LLMInputMessagesDetector(cst.CSTVisitor):
            found = False

            def visit_Return(self, node: cst.Return) -> None:
                if not isinstance(node.value, cst.Dict):
                    return

                for element in node.value.elements:
                    if not isinstance(element, cst.DictElement):
                        continue

                    key = element.key

                    if (
                        isinstance(key, cst.SimpleString)
                        and key.evaluated_value == "llm_input_messages"
                    ):
                        self.found = True

        detector = LLMInputMessagesDetector()
        function.visit(detector)
        return detector.found
