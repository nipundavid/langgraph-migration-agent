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

        approved_path.mkdir(parents=True, exist_ok=True)

        for decision in decisions:
            if not decision.approved:
                continue

            source_file = candidate_path / decision.file_path
            destination_file = approved_path / decision.file_path

            destination_file.parent.mkdir(parents=True, exist_ok=True)

            shutil.copy2(source_file, destination_file)

        return approved_path