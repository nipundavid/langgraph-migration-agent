from dataclasses import dataclass
from pathlib import Path


@dataclass
class MigrationRunResult:
    # Files successfully processed by the migration engine.
    processed_files: list[Path]

    # Files that were processed but contain diagnostics requiring review.
    manual_review: dict[Path, list[str]]

    # Files that could not be processed, with their error messages.
    errors: dict[Path, str]
