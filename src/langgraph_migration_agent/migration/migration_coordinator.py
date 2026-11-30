from pathlib import Path

from langgraph_migration_agent.migration.directory_scanner import DirectoryScanner
from langgraph_migration_agent.migration.file_processor import FileProcessor
from langgraph_migration_agent.migration.migration_run_result import MigrationRunResult
from langgraph_migration_agent.migration.output_manager import OutputManager
from langgraph_migration_agent.migration.diff_generator import DiffGenerator
from langgraph_migration_agent.reviewing.human_reviewer import HumanReviewer
from langgraph_migration_agent.reviewing.approved_output_manager import (
    ApprovedOutputManager,
)
from langgraph_migration_agent.reporting.migration_reporter import (
    MigrationReporter,
)


class MigrationCoordinator:

    def __init__(
        self,
        directory_scanner: DirectoryScanner,
        output_manager: OutputManager,
        file_processor: FileProcessor,
        diff_generator: DiffGenerator,
        human_reviewer: HumanReviewer,
        approved_output_manager: ApprovedOutputManager,
        migration_reporter: MigrationReporter,
    ):
        # Dependencies responsible for individual migration operations.
        self.directory_scanner = directory_scanner
        self.output_manager = output_manager
        self.file_processor = file_processor

        # Dependencies responsible for human review and approval.
        self.diff_generator = diff_generator
        self.human_reviewer = human_reviewer
        self.approved_output_manager = approved_output_manager

        # Dependency responsible for generating and writing migration reports.
        self.migration_reporter = migration_reporter

    def migrate(
        self,
        input_path: Path,
        output_path: Path | None = None,
        approved_output_path: Path | None = None,
    ) -> MigrationRunResult:

        # Prepare the candidate output directory before migration.
        prepared_output_path = self.output_manager.prepare(
            input_path,
            output_path,
        )

        # Discover all Python files recursively.
        files = self.directory_scanner.scan(input_path)

        # Initialize collections for migration execution results.
        processed_files = []
        manual_review = {}
        errors = {}

        # Process each discovered Python file independently.
        for relative_path in files:

            # Construct source and candidate file paths.
            input_file = input_path / relative_path
            output_file = prepared_output_path / relative_path

            try:
                # Execute migration and collect rule diagnostics.
                diagnostics = self.file_processor.process(
                    input_file,
                    output_file,
                )

                # Record successfully migrated files.
                processed_files.append(relative_path)

                # Record files containing migration diagnostics.
                if diagnostics:
                    manual_review[relative_path] = diagnostics

            except Exception as exc:
                # Record the failure without stopping other files.
                errors[relative_path] = f"{type(exc).__name__}: {exc}"

        # Initialize collections for human review outcomes.
        review_decisions = []
        approved_files = []
        rejected_files = []

        # Review only files that were successfully migrated.
        for relative_path in processed_files:

            # Locate the original source and migrated candidate.
            original_file = input_path / relative_path
            migrated_file = prepared_output_path / relative_path

            # Generate a unified diff for human inspection.
            diff = self.diff_generator.generate(
                original_code=original_file.read_text(encoding="utf-8"),
                migrated_code=migrated_file.read_text(encoding="utf-8"),
                original_path=relative_path,
                migrated_path=relative_path,
            )

            # Ask the human reviewer to approve or reject the file.
            decision = self.human_reviewer.review_file(
                file_path=relative_path,
                diff=diff,
            )

            # Preserve the complete review decision.
            review_decisions.append(decision)

            # Separate approved and rejected files.
            if decision.approved:
                approved_files.append(relative_path)
            else:
                rejected_files.append(relative_path)

        # Generate a default approved output directory if none was supplied.
        if approved_output_path is None:
            approved_output_path = (
                input_path.parent / f"{input_path.name}_approved_output"
            )

        # Copy only approved candidate files into the final output.
        self.approved_output_manager.create(
            candidate_path=prepared_output_path,
            approved_path=approved_output_path,
            decisions=review_decisions,
        )

        run_result = MigrationRunResult(
            processed_files=processed_files,
            manual_review=manual_review,
            errors=errors,
            review_decisions=review_decisions,
            approved_files=approved_files,
            rejected_files=rejected_files,
        )

        # Build the extended report from migration and review outcomes.
        report = self.migration_reporter.build(
        run_result=run_result,
        input_path=input_path,
        output_path=prepared_output_path,
    )

        # Persist the report alongside candidate migrated files.
        self.migration_reporter.write(
            report=report,
            output_path=prepared_output_path,
        )

        return run_result
