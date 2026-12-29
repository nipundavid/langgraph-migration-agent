from pathlib import Path
from dataclasses import dataclass, field

from langgraph_migration_agent.reviewing.file_review_decision import (
    FileReviewDecision,
)


@dataclass
class MigrationRunResult:
    processed_files: list[Path]
    manual_review: dict[Path, list[str]]
    errors: dict[Path, str]

    # Human review outcomes
    review_decisions: list[FileReviewDecision] = field(default_factory=list)
    approved_files: list[Path] = field(default_factory=list)
    rejected_files: list[Path] = field(default_factory=list)
    pending_reviews: dict[Path, str] = field(default_factory=dict)
    run_id: str | None = None
    status: str = "completed"
    candidate_path: Path | None = None
    provider_records: dict[Path, dict] = field(default_factory=dict)
