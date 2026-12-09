import libcst as cst

from langgraph_migration_agent.analysis.import_analyzer import ImportAnalyzer
from langgraph_migration_agent.migration.migration_contracts import (
    AnalysisOutcome,
    AnalysisResult,
    ExecutionStrategy,
)
from langgraph_migration_agent.migration.migration_result import MigrationResult
from langgraph_migration_agent.rules.r001_import_migration import R001ImportMigration
from langgraph_migration_agent.rules.r002_call_rename import R002CallRename
from langgraph_migration_agent.rules.r003_prompt_rename import R003PromptRename
from langgraph_migration_agent.rules.pre_model_hook_migration import (
    PreModelHookFinding,
    analyze_pre_model_hook,
)


class MigrationEngine:
    """Analyze a file and execute deterministic migrations with explicit evidence."""

    def migrate(self, source_code: str) -> MigrationResult:
        module = cst.parse_module(source_code)
        analyzer = ImportAnalyzer()
        module.visit(analyzer)

        if analyzer.has_unsupported_target_import:
            analysis = AnalysisResult(
                outcome=AnalysisOutcome.UNSUPPORTED,
                diagnostics=[
                    "M001: Aliased or wildcard create_react_agent imports are "
                    "outside the supported migration contract."
                ],
                migration_unit_id="M001",
            )
        elif analyzer.imported_names:
            analysis = AnalysisResult(
                outcome=AnalysisOutcome.MIGRATION_REQUIRED,
                migration_unit_id="M001",
            )
        else:
            analysis = AnalysisResult(
                outcome=AnalysisOutcome.NO_MIGRATION_REQUIRED,
            )

        if analysis.outcome is not AnalysisOutcome.MIGRATION_REQUIRED:
            r001 = R001ImportMigration()
            module.visit(r001)
            diagnostics = analysis.diagnostics + r001.diagnostics
            return MigrationResult(
                code=source_code,
                diagnostics=diagnostics,
                analysis=analysis,
            )

        # Analyze R004 on original syntax and retain its independent outcome. Only
        # MIGRATION_REQUIRED produces the narrowly allowlisted LibCST edits.
        r004_finding, module = analyze_pre_model_hook(module, analyzer.imported_names)
        r001 = R001ImportMigration()
        module = module.visit(r001)
        r003 = R003PromptRename(analyzer.imported_names)
        module = module.visit(r003)
        r002 = R002CallRename(analyzer.imported_names)
        module = module.visit(r002)

        diagnostics = (
            r001.diagnostics + r002.diagnostics + r003.diagnostics
            + r004_finding.analysis.diagnostics
        )
        return MigrationResult(
            code=module.code,
            diagnostics=diagnostics,
            analysis=analysis,
            strategy=ExecutionStrategy.DIRECT,
            scenario_analyses={"R004": r004_finding.analysis},
        )
