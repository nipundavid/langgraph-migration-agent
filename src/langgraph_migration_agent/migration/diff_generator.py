import difflib
from pathlib import Path


class DiffGenerator:

    def generate(
        self,
        original_code: str,
        migrated_code: str,
        original_path: Path,
        migrated_path: Path,
    ) -> str:

        diff = difflib.unified_diff(
            original_code.splitlines(keepends=True),
            migrated_code.splitlines(keepends=True),
            fromfile=str(original_path),
            tofile=str(migrated_path),
        )

        return "".join(diff)