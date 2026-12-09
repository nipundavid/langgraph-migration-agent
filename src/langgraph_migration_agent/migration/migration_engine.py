import libcst as cst

from langgraph_migration_agent.analysis.import_analyzer import ImportAnalyzer
from langgraph_migration_agent.migration.migration_result import MigrationResult
from langgraph_migration_agent.rules.r001_import_migration import R001ImportMigration
from langgraph_migration_agent.rules.r002_call_rename import R002CallRename
from langgraph_migration_agent.rules.r003_prompt_rename import R003PromptRename
from langgraph_migration_agent.rules.pre_model_hook_migration import (
    PreModelHookMigration,
)

class MigrationEngine:

    def migrate(self, source_code: str) -> MigrationResult:
        module = cst.parse_module(source_code)

        # Analyze imports to identify supported migration targets.
        analyzer = ImportAnalyzer()
        module.visit(analyzer)

        # Store the imported function names for R002 and R003.
        imported_names = analyzer.imported_names

        # Execute R001 to migrate the create_react_agent import.
        r001 = R001ImportMigration()
        module = module.visit(r001)

        # Execute R003 to rename prompt references.
        r003 = R003PromptRename(imported_names)
        module = module.visit(r003)

        # Execute R004 to inspect pre_model_hook registrations.
        # Must run before R002 renames the function call.
        r004 = PreModelHookMigration(imported_names)
        module.visit(r004)

        # Execute R002 to rename function calls.
        r002 = R002CallRename(imported_names)
        module = module.visit(r002)

        diagnostics = r001.diagnostics + r002.diagnostics + r003.diagnostics + r004.diagnostics

        return MigrationResult(
            code=module.code,
            diagnostics=diagnostics,
        )