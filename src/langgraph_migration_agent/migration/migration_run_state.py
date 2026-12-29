"""Durable, deliberately small state for a migration awaiting review."""

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path


@dataclass
class PendingReview:
    file_path: str
    diff: str


@dataclass
class MigrationRunState:
    run_id: str
    status: str
    input_path: str
    candidate_path: str
    approved_path: str
    processed_files: list[str] = field(default_factory=list)
    manual_review: dict[str, list[str]] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    pending_reviews: list[PendingReview] = field(default_factory=list)
    decisions: dict[str, bool] = field(default_factory=dict)
    provider_records: dict[str, dict] = field(default_factory=dict)


class MigrationRunStore:
    """Persist run state as an atomic JSON document in the candidate output."""

    filename = "migration_run_state.json"

    def save(self, state: MigrationRunState) -> Path:
        path = Path(state.candidate_path) / self.filename
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(asdict(state), indent=2), encoding="utf-8")
        temporary.replace(path)
        return path

    def load(self, candidate_path: Path) -> MigrationRunState:
        data = json.loads((candidate_path / self.filename).read_text(encoding="utf-8"))
        data["pending_reviews"] = [PendingReview(**item) for item in data["pending_reviews"]]
        return MigrationRunState(**data)
