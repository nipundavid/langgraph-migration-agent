import libcst as cst


class ImportAnalyzer(cst.CSTVisitor):
    """Find supported and unsupported create_react_agent import forms."""

    def __init__(self) -> None:
        self.imported_names: dict[str, str] = {}
        self.has_unsupported_target_import = False

    def visit_ImportFrom(self, node: cst.ImportFrom) -> None:
        if not (
            isinstance(node.module, cst.Attribute)
            and isinstance(node.module.value, cst.Name)
            and node.module.value.value == "langgraph"
            and node.module.attr.value == "prebuilt"
        ):
            return

        if not isinstance(node.names, tuple):
            self.has_unsupported_target_import = True
            return

        for imported in node.names:
            if not isinstance(imported, cst.ImportAlias):
                continue
            if not isinstance(imported.name, cst.Name):
                continue
            if imported.name.value != "create_react_agent":
                continue
            if imported.asname is not None:
                self.has_unsupported_target_import = True
            else:
                self.imported_names["create_react_agent"] = "create_react_agent"
