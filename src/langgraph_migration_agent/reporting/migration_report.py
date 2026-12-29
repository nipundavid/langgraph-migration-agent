from dataclasses import dataclass, field


@dataclass
class MigrationReport:

    # Repository paths used for this migration run.
    input_path: str
    output_path: str

    # Files successfully processed.
    processed_files: list[str]

    # Files requiring manual review, with their diagnostics.
    manual_review: dict[str, list[str]]

    # Files that failed processing, with their error messages.
    errors: dict[str, str]

    # Human review outcomes.
    approved_files: list[str]
    rejected_files: list[str]

    # Per file: whether the proposal provider was called, and if not, why.
    provider_records: dict[str, dict] = field(default_factory=dict)

    @property
    def total_files(self) -> int:
        return len(self.processed_files) + len(self.errors)

    @property
    def processed_count(self) -> int:
        return len(self.processed_files)

    @property
    def manual_review_count(self) -> int:
        return len(self.manual_review)

    @property
    def failed_count(self) -> int:
        return len(self.errors)

    @property
    def status(self) -> str:
        if self.manual_review or self.errors:
            return "completed_with_issues"

        return "completed"

    @property
    def approved_count(self) -> int:
        return len(self.approved_files)

    @property
    def rejected_count(self) -> int:
        return len(self.rejected_files)