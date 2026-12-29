"""Shared LibCST name helpers."""

import libcst as cst


def dotted_name(node: cst.BaseExpression | None) -> str:
    """Return ``a.b.c`` for a name or attribute chain, else an empty string."""
    if isinstance(node, cst.Name):
        return node.value
    if isinstance(node, cst.Attribute):
        prefix = dotted_name(node.value)
        return f"{prefix}.{node.attr.value}" if prefix else node.attr.value
    return ""
