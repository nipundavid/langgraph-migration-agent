from dataclasses import dataclass
from pathlib import Path

from langgraph_migration_agent.migration.migration_contracts import ProviderRecord
from langgraph_migration_agent.migration.migration_engine import MigrationEngine
from langgraph_migration_agent.validation.syntax_validator import SyntaxValidator


@dataclass(frozen=True)
class FileOutcome:
    """What the coordinator needs to know about one processed file."""

    diagnostics: list[str]
    provider_record: ProviderRecord | None = None


class FileProcessor:

    def __init__(
        self,
        migration_engine: MigrationEngine,
        syntax_validator: SyntaxValidator,
    ):
        # Store the components responsible for migration and validation.
        self.migration_engine = migration_engine
        self.syntax_validator = syntax_validator

    def process(
        self,
        input_file: Path,
        output_file: Path,
    ) -> FileOutcome:

        # Read the original Python source file.
        source_code = input_file.read_text(encoding="utf-8")

        # Pass the source code to MigrationEngine for transformation.
        migration_result = self.migration_engine.migrate(source_code, target_file=input_file.name)

        # Validate the migrated Python source code.
        is_valid, error = self.syntax_validator.validate(
            migration_result.code
        )

        if not is_valid:
            raise SyntaxError(
                f"Syntax validation failed for '{input_file}': {error}"
            )

        # Create parent directories if the output file is nested.
        output_file.parent.mkdir(parents=True, exist_ok=True)

        # Write the validated migrated source code.
        output_file.write_text(
            migration_result.code,
            encoding="utf-8",
        )

        # Return diagnostics so the caller can include them in the migration report.
        return FileOutcome(migration_result.diagnostics, migration_result.provider_record)
