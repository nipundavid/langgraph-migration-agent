"""Move message helper imports to the packages that provide them.

Part of every M001 migration: the legacy paths fail to import in v1, whether or
not a hook in the same file could be migrated. Checked against LangGraph 1.3.0.
"""

import libcst as cst

from langgraph_migration_agent.analysis.names import dotted_name


def rewrite_message_imports(module: cst.Module) -> cst.Module:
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
            old_module = dotted_name(small.module)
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
                updated_small.append(small.with_changes(names=_without_dangling_comma(small, remaining)))
            destinations_to_aliases: dict[str, list[cst.ImportAlias]] = {}
            for alias in matching:
                destination = rewrites[(old_module, alias.name.value)]
                destinations_to_aliases.setdefault(destination, []).append(alias)
            additions.extend(
                cst.SimpleStatementLine(body=(cst.ImportFrom(
                    module=cst.parse_expression(destination),
                    names=_without_dangling_comma(None, aliases),
                ),))
                for destination, aliases in destinations_to_aliases.items()
            )

        body.append(statement.with_changes(body=tuple(updated_small)))
        body.extend(additions)
    return module.with_changes(body=tuple(body))


def _without_dangling_comma(original, aliases) -> tuple[cst.ImportAlias, ...]:
    """A trailing comma is only valid inside parentheses."""
    aliases = tuple(aliases)
    if original is not None and original.lpar is not None:
        return aliases
    return (*aliases[:-1], aliases[-1].with_changes(comma=cst.MaybeSentinel.DEFAULT))
