from pathlib import Path

from langgraph_migration_agent.reviewing.file_review_decision import (
    FileReviewDecision,
)


class HumanReviewer:
    """Apply an externally supplied human decision to a review request."""

    def review_file(
        self,
        file_path: Path,
        diff: str,
        approved: bool,
    ) -> FileReviewDecision:
        if not isinstance(approved, bool):
            raise TypeError("approved must be a boolean review decision")
        return FileReviewDecision(file_path=file_path, approved=approved)
