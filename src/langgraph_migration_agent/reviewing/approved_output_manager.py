import shutil
from pathlib import Path

from langgraph_migration_agent.reviewing.file_review_decision import (
    FileReviewDecision,
)


class ApprovedOutputManager:

    def create(
        self,
        candidate_path: Path,
        approved_path: Path,
        decisions: list[FileReviewDecision],
    ) -> Path:

        candidate_resolved = candidate_path.resolve()
        approved_resolved = approved_path.resolve()
        if (candidate_resolved == approved_resolved
                or candidate_resolved.is_relative_to(approved_resolved)
                or approved_resolved.is_relative_to(candidate_resolved)):
            raise ValueError("Approved output must be separate from candidate output.")

        if approved_path.exists():
            if not approved_path.is_dir():
                raise ValueError(f"Approved output path {approved_path} is not a directory.")
            if any(approved_path.iterdir()):
                raise FileExistsError(
                    f"Approved output already exists: {approved_path}. Choose a fresh run directory."
                )

        approved_path.mkdir(parents=True, exist_ok=True)

        for decision in decisions:
            if not decision.approved:
                continue

            source_file = candidate_path / decision.file_path
            destination_file = approved_path / decision.file_path

            destination_file.parent.mkdir(parents=True, exist_ok=True)

            shutil.copy2(source_file, destination_file)

        return approved_path
