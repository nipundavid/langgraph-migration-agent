from pathlib import Path

from langgraph_migration_agent.migration.directory_scanner import DirectoryScanner
from langgraph_migration_agent.migration.file_processor import FileProcessor
from langgraph_migration_agent.migration.migration_run_result import MigrationRunResult
from langgraph_migration_agent.migration.output_manager import OutputManager


class MigrationCoordinator:

    def __init__(
        self,
        directory_scanner: DirectoryScanner,
        output_manager: OutputManager,
        file_processor: FileProcessor,
    ):
        # Store the components responsible for each migration task.
        self.directory_scanner = directory_scanner
        self.output_manager = output_manager
        self.file_processor = file_processor

    def migrate(
        self,
        input_path: Path,
        output_path: Path | None = None,
    ) -> MigrationRunResult:

        # Prepare the output directory before starting migration.
        prepared_output_path = self.output_manager.prepare(
            input_path,
            output_path,
        )

        # Discover all Python files recursively.
        files = self.directory_scanner.scan(input_path)

        # Initialize the result collections.
        processed_files = []
        manual_review = {}
        errors = {}

        # Process each discovered Python file independently.
        for relative_path in files:

            # Construct the source and destination file paths.
            input_file = input_path / relative_path
            output_file = prepared_output_path / relative_path

            try:
                # Process the file and collect migration diagnostics.
                diagnostics = self.file_processor.process(
                    input_file,
                    output_file,
                )

                # Record the successfully processed file.
                processed_files.append(relative_path)

                # Record files that require manual review.
                if diagnostics:
                    manual_review[relative_path] = diagnostics

            except Exception as exc:
                # Record the failure and continue processing other files.
                errors[relative_path] = f"{type(exc).__name__}: {exc}"

        # Return the consolidated results of the migration run.
        return MigrationRunResult(
            processed_files=processed_files,
            manual_review=manual_review,
            errors=errors,
        )