
from pathlib import Path

from langgraph_migration_agent.migration.migration_engine import MigrationEngine


class FileProcessor:

    def __init__(self, migration_engine: MigrationEngine):
        # Store the migration engine responsible for transforming source code.
        self.migration_engine = migration_engine

    def process(
        self,
        input_file: Path,
        output_file: Path,
    ) -> list[str]:

        # Read the original Python source file.
        source_code = input_file.read_text(encoding="utf-8")

        # Pass the source code to MigrationEngine for transformation.
        migration_result = self.migration_engine.migrate(source_code)

        # Create parent directories if the output file is nested.
        output_file.parent.mkdir(parents=True, exist_ok=True)

        # Write the migrated source code to the output file.
        output_file.write_text(
            migration_result.code,
            encoding="utf-8",
        )

        # Return diagnostics so the caller can include them in the migration report.
        return migration_result.diagnostics
