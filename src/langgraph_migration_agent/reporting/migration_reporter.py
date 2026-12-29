import json
from pathlib import Path
from langgraph_migration_agent.reporting.migration_report import MigrationReport
from langgraph_migration_agent.migration.migration_run_result import MigrationRunResult

class MigrationReporter:

    def build(
        self,
        run_result: MigrationRunResult,
        input_path: Path,
        output_path: Path,
    ) -> MigrationReport:

        return MigrationReport(
            input_path=str(input_path),
            output_path=str(output_path),
            processed_files=[str(path) for path in run_result.processed_files],
            manual_review={
                str(path): diagnostics
                for path, diagnostics in run_result.manual_review.items()
            },
            errors={
                str(path): error
                for path, error in run_result.errors.items()
            },
            approved_files=[
                str(path) for path in run_result.approved_files
            ],
            rejected_files=[
                str(path) for path in run_result.rejected_files
            ],
            provider_records={
                str(path): record
                for path, record in run_result.provider_records.items()
            },
        )
    
    def write(
        self,
        report: MigrationReport,
        output_path: Path,
    ) -> Path:
        # Store the report alongside the candidate migrated files.
        output_path.mkdir(parents=True, exist_ok=True)
        report_path = output_path / "migration_report.json"

        report_path.write_text(
            json.dumps(report.to_dict(), indent=4),
            encoding="utf-8",
        )

        return report_path