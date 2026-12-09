"""Bounded, schema-checked proposals for contextual migrations (no source patches)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import libcst as cst

from langgraph_migration_agent.analysis.import_analyzer import ImportAnalyzer
from langgraph_migration_agent.migration.migration_contracts import AnalysisOutcome
from langgraph_migration_agent.rules.pre_model_hook_migration import (
    PreModelHookFinding,
    source_digest,
)


@dataclass(frozen=True)
class MigrationContext:
    migration_unit_id: str
    scenario_id: str
    target_file: str
    source_sha256: str
    evidence_ids: tuple[str, ...]
    relevant_imports: tuple[str, ...]
    hook_source: str
    helper_sources: tuple[str, ...]
    agent_call_source: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "migration_unit_id": self.migration_unit_id,
            "scenario_id": self.scenario_id,
            "target_file": self.target_file,
            "source_sha256": self.source_sha256,
            "evidence_ids": list(self.evidence_ids),
            "relevant_imports": list(self.relevant_imports),
            "hook_source": self.hook_source,
            "helper_sources": list(self.helper_sources),
            "agent_call_source": self.agent_call_source,
        }


class PreModelHookContextBuilder:
    """Collect only the registered hook, local helpers it references, imports and agent call."""

    def build(self, source: str, target_file: str, finding: PreModelHookFinding) -> MigrationContext:
        if finding.analysis.outcome is not AnalysisOutcome.MIGRATION_REQUIRED or not finding.hook_name:
            raise ValueError("R004 context requires a supported, resolved hook finding")
        module = cst.parse_module(source)
        imports = ImportAnalyzer()
        module.visit(imports)
        from langgraph_migration_agent.rules.pre_model_hook_migration import analyze_pre_model_hook
        current_finding, _ = analyze_pre_model_hook(module, imports.imported_names)
        if (current_finding.analysis.outcome is not AnalysisOutcome.MIGRATION_REQUIRED
                or current_finding.hook_name != finding.hook_name
                or current_finding.evidence_ids != finding.evidence_ids):
            raise ValueError("R004 finding is stale or does not match supplied source")
        functions = {s.name.value: s for s in module.body if isinstance(s, cst.FunctionDef)}
        hook = functions[finding.hook_name]
        hook_code = module.code_for_node(hook)
        referenced = _called_names(hook)
        helper_names: list[str] = []
        pending = [name for name in referenced if name in functions and name != finding.hook_name]
        while pending:
            name = pending.pop(0)
            if name in helper_names:
                continue
            helper_names.append(name)
            pending.extend(n for n in _called_names(functions[name]) if n in functions and n not in helper_names)
        helpers = tuple(module.code_for_node(functions[name]) for name in helper_names)
        call_finder = _RegisteredCallFinder(finding.hook_name)
        module.visit(call_finder)
        call_source = module.code_for_node(call_finder.call) if call_finder.call is not None else ""

        relevant_names = _referenced_names((hook, *(functions[name] for name in helper_names), call_finder.call))
        class Imports(cst.CSTVisitor):
            def __init__(self) -> None:
                self.nodes: list[cst.Import | cst.ImportFrom] = []
            def visit_Import(self, node: cst.Import) -> None:
                if any(_import_binding(alias) in relevant_names for alias in node.names if isinstance(alias, cst.ImportAlias)):
                    self.nodes.append(node)
            def visit_ImportFrom(self, node: cst.ImportFrom) -> None:
                if isinstance(node.names, tuple) and any(
                    _import_binding(alias) in relevant_names for alias in node.names
                    if isinstance(alias, cst.ImportAlias)
                ):
                    self.nodes.append(node)
        imports = Imports()
        module.visit(imports)
        relevant_imports = tuple(module.code_for_node(node) for node in imports.nodes)
        return MigrationContext(
            migration_unit_id="R004", scenario_id="pre_model_hook_to_before_model",
            target_file=target_file, source_sha256=source_digest(source),
            evidence_ids=finding.evidence_ids, relevant_imports=relevant_imports,
            hook_source=hook_code, helper_sources=helpers, agent_call_source=call_source,
        )


@dataclass(frozen=True)
class ProposalOperation:
    operation: str
    hook_name: str


@dataclass(frozen=True)
class MigrationProposal:
    schema_version: str
    migration_unit_id: str
    scenario_id: str
    target_file: str
    source_sha256: str
    evidence_ids: tuple[str, ...]
    operations: tuple[ProposalOperation, ...]
    rationale: str
    assumptions: tuple[str, ...]
    risk_flags: tuple[str, ...]
    confidence: float


class ProposalPolicy:
    """Strictly validate a proposal; model-provided source text is never accepted."""

    SCHEMA_VERSION = "1.0"
    SCENARIO_ID = "pre_model_hook_to_before_model"
    ALLOWED_OPERATIONS = (
        "decorate_before_model", "add_runtime_parameter", "register_as_middleware"
    )

    def validate_json(
        self, raw: str, context: MigrationContext, finding: PreModelHookFinding
    ) -> MigrationProposal:
        if finding.analysis.outcome is not AnalysisOutcome.MIGRATION_REQUIRED or not finding.hook_name:
            raise ValueError("Proposal policy rejects unsupported or inconclusive analysis")
        if (context.migration_unit_id != "R004"
                or context.scenario_id != self.SCENARIO_ID
                or context.evidence_ids != finding.evidence_ids):
            raise ValueError("Proposal context does not match the supported R004 finding")
        if not isinstance(raw, str) or len(raw.encode("utf-8")) > 32_768:
            raise ValueError("Proposal exceeds the 32 KiB response limit")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("Proposal is not valid JSON") from exc
        required = {
            "schema_version", "migration_unit_id", "scenario_id", "target_file",
            "source_sha256", "evidence_ids", "operations", "rationale",
            "assumptions", "risk_flags", "confidence",
        }
        if not isinstance(payload, dict) or set(payload) != required:
            raise ValueError("Proposal fields do not match the R004 schema")
        for key, expected in (
            ("schema_version", self.SCHEMA_VERSION),
            ("migration_unit_id", "R004"),
            ("scenario_id", context.scenario_id),
            ("target_file", context.target_file),
            ("source_sha256", context.source_sha256),
        ):
            if payload[key] != expected:
                raise ValueError(f"Proposal {key} does not match validated source context")
        evidence = payload["evidence_ids"]
        if (not isinstance(evidence, list) or not evidence
                or any(not isinstance(item, str) for item in evidence)
                or evidence != list(context.evidence_ids)):
            raise ValueError("Proposal must cite all and only evidence in the bounded context")
        raw_operations = payload["operations"]
        expected_operations = [
            {"operation": name, "hook_name": finding.hook_name}
            for name in self.ALLOWED_OPERATIONS
        ]
        if raw_operations != expected_operations:
            raise ValueError("Proposal operations violate the R004 allowlist or expected hook mapping")
        if not isinstance(payload["rationale"], str) or not payload["rationale"].strip():
            raise ValueError("Proposal rationale must be a non-empty string")
        confidence = payload["confidence"]
        if (isinstance(confidence, bool) or not isinstance(confidence, (int, float))
                or not 0.0 <= confidence <= 1.0 or confidence < 0.8):
            raise ValueError("Proposal confidence must be at least 0.8")
        for key in ("assumptions", "risk_flags"):
            if not isinstance(payload[key], list) or any(not isinstance(x, str) for x in payload[key]):
                raise ValueError(f"Proposal {key} must be a list of strings")
        return MigrationProposal(
            schema_version=self.SCHEMA_VERSION, migration_unit_id="R004",
            scenario_id=context.scenario_id, target_file=context.target_file,
            source_sha256=context.source_sha256, evidence_ids=tuple(evidence),
            operations=tuple(ProposalOperation(**op) for op in raw_operations),
            rationale=payload["rationale"], assumptions=tuple(payload["assumptions"]),
            risk_flags=tuple(payload["risk_flags"]), confidence=float(confidence),
        )


def _called_names(node: cst.CSTNode) -> set[str]:
    class Calls(cst.CSTVisitor):
        names: set[str]
        def __init__(self) -> None:
            self.names = set()
        def visit_Call(self, call: cst.Call) -> None:
            if isinstance(call.func, cst.Name):
                self.names.add(call.func.value)
    visitor = Calls()
    node.visit(visitor)
    return visitor.names


class _RegisteredCallFinder(cst.CSTVisitor):
    def __init__(self, hook_name: str) -> None:
        self.hook_name = hook_name
        self.call: cst.Call | None = None
    def visit_Call(self, node: cst.Call) -> None:
        if any(a.keyword is not None and a.keyword.value == "pre_model_hook"
               and isinstance(a.value, cst.Name) and a.value.value == self.hook_name
               for a in node.args):
            self.call = node


def apply_validated_pre_model_hook_proposal(
    source: str, raw: str, context: MigrationContext, finding: PreModelHookFinding
) -> tuple[str, MigrationProposal]:
    """Validate first, then translate allowlisted operations into fixed LibCST edits."""
    from langgraph_migration_agent.rules.pre_model_hook_migration import (
        _apply_controlled_transform,
        analyze_pre_model_hook,
    )

    if source_digest(source) != context.source_sha256:
        raise ValueError("Proposal source_sha256 is stale for the supplied source")
    proposal = ProposalPolicy().validate_json(raw, context, finding)
    module = cst.parse_module(source)
    analyzer = ImportAnalyzer()
    module.visit(analyzer)
    current_finding, _ = analyze_pre_model_hook(module, analyzer.imported_names)
    if (current_finding.analysis.outcome is not AnalysisOutcome.MIGRATION_REQUIRED
            or current_finding.hook_name != finding.hook_name
            or current_finding.evidence_ids != finding.evidence_ids):
        raise ValueError("Proposal finding is stale for the supplied source")
    candidate = _apply_controlled_transform(
        module, finding.hook_name or "", analyzer.imported_names
    )
    return candidate.code, proposal


def _referenced_names(nodes: tuple[cst.CSTNode | None, ...]) -> set[str]:
    class Names(cst.CSTVisitor):
        def __init__(self) -> None:
            self.values: set[str] = set()
        def visit_Name(self, node: cst.Name) -> None:
            self.values.add(node.value)
    collector = Names()
    for node in nodes:
        if node is not None:
            node.visit(collector)
    return collector.values


def _import_binding(alias: cst.ImportAlias) -> str:
    if alias.asname is not None and isinstance(alias.asname.name, cst.Name):
        return alias.asname.name.value
    if isinstance(alias.name, cst.Name):
        return alias.name.value
    if isinstance(alias.name, cst.Attribute) and isinstance(alias.name.value, cst.Name):
        return alias.name.value.value
    return ""
