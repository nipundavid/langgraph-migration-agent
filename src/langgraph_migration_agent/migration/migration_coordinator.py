from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from langgraph_migration_agent.migration.directory_scanner import DirectoryScanner
from langgraph_migration_agent.migration.file_processor import FileProcessor
from langgraph_migration_agent.migration.migration_run_result import MigrationRunResult
from langgraph_migration_agent.migration.migration_run_state import (
    MigrationRunState,
    MigrationRunStore,
    PendingReview,
)
from langgraph_migration_agent.migration.output_manager import OutputManager
from langgraph_migration_agent.migration.diff_generator import DiffGenerator
from langgraph_migration_agent.reviewing.human_reviewer import HumanReviewer
from langgraph_migration_agent.reviewing.approved_output_manager import ApprovedOutputManager
from langgraph_migration_agent.reporting.migration_reporter import MigrationReporter


class MigrationCoordinator:
    def __init__(self, directory_scanner: DirectoryScanner,
                 output_manager: OutputManager, file_processor: FileProcessor,
                 diff_generator: DiffGenerator, human_reviewer: HumanReviewer,
                 approved_output_manager: ApprovedOutputManager,
                 migration_reporter: MigrationReporter,
                 run_store: MigrationRunStore | None = None):
        self.directory_scanner = directory_scanner
        self.output_manager = output_manager
        self.file_processor = file_processor
        self.diff_generator = diff_generator
        self.human_reviewer = human_reviewer
        self.approved_output_manager = approved_output_manager
        self.migration_reporter = migration_reporter
        self.run_store = run_store or MigrationRunStore()

    def migrate(self, input_path: Path, output_path: Path | None = None,
                approved_output_path: Path | None = None,
                decisions: dict[Path, bool] | None = None) -> MigrationRunResult:
        run_id = uuid4().hex
        if output_path is None:
            output_path = input_path.parent / f"{input_path.name}_migration_output" / run_id
        prepared = self.output_manager.prepare(input_path, output_path)
        approved = approved_output_path or (
            input_path.parent / f"{input_path.name}_approved_output" / run_id
        )
        source_resolved, approved_resolved = input_path.resolve(), approved.resolve()
        if (source_resolved == approved_resolved
                or source_resolved.is_relative_to(approved_resolved)
                or approved_resolved.is_relative_to(source_resolved)):
            raise ValueError("Approved output must be separate from the input path.")
        state = MigrationRunState(run_id, "processing", str(input_path), str(prepared),
                                  str(approved))
        for relative_path in self.directory_scanner.scan(input_path):
            source, candidate = input_path / relative_path, prepared / relative_path
            try:
                outcome = self.file_processor.process(source, candidate)
                state.processed_files.append(relative_path.as_posix())
                if outcome.diagnostics:
                    state.manual_review[relative_path.as_posix()] = outcome.diagnostics
                if outcome.provider_record:
                    state.provider_records[relative_path.as_posix()] = asdict(outcome.provider_record)
            except Exception as exc:
                state.errors[relative_path.as_posix()] = f"{type(exc).__name__}: {exc}"
        for item in state.processed_files:
            relative_path = Path(item)
            diff = self.diff_generator.generate(
                original_code=input_path.joinpath(relative_path).read_text(encoding="utf-8"),
                migrated_code=prepared.joinpath(relative_path).read_text(encoding="utf-8"),
                original_path=relative_path, migrated_path=relative_path)
            state.pending_reviews.append(PendingReview(item, diff))
        state.status = "pending_review"
        self.run_store.save(state)
        if decisions is None:
            # Injected policy adapters can resolve reviews without a terminal;
            # the production HumanReviewer intentionally leaves them pending.
            if not isinstance(self.human_reviewer, HumanReviewer):
                decisions = {
                    Path(item.file_path): self.human_reviewer.review_file(
                        Path(item.file_path), item.diff).approved
                    for item in state.pending_reviews
                }
                return self.resume(prepared, decisions)
            return self._result(state)
        return self.resume(prepared, decisions)

    def resume(self, candidate_path: Path, decisions: dict[Path, bool]) -> MigrationRunResult:
        state = self.run_store.load(candidate_path)
        if Path(state.candidate_path).resolve() != candidate_path.resolve():
            raise ValueError("Persisted candidate path does not match the selected run directory")
        source = Path(state.input_path).resolve()
        approved = Path(state.approved_path).resolve()
        if (source == approved or source.is_relative_to(approved)
                or approved.is_relative_to(source)):
            raise ValueError("Persisted approved output overlaps the input path")
        if state.status != "pending_review":
            raise ValueError(f"Run {state.run_id} is not awaiting review")
        pending = {Path(item.file_path) for item in state.pending_reviews}
        known = pending | {Path(item) for item in state.decisions}
        unknown = set(decisions) - known
        if unknown:
            raise ValueError(f"Review decisions contain unknown files: {sorted(map(str, unknown))}")
        for path, approved in decisions.items():
            if path.is_absolute() or ".." in path.parts:
                raise ValueError(f"Review path must be relative to the repository: {path}")
            if not isinstance(approved, bool):
                raise TypeError("review decisions must be boolean")
            state.decisions[path.as_posix()] = approved
        state.pending_reviews = [item for item in state.pending_reviews
                                 if item.file_path not in state.decisions]
        if state.pending_reviews:
            self.run_store.save(state)
            return self._result(state)
        all_decisions = [HumanReviewer().review_file(Path(name), "", approved)
                         for name, approved in state.decisions.items()]
        approved_files = [item.file_path for item in all_decisions if item.approved]
        rejected_files = [item.file_path for item in all_decisions if not item.approved]
        self.approved_output_manager.create(Path(state.candidate_path), Path(state.approved_path), all_decisions)
        state.status = "completed"
        result = self._result(state, approved_files, rejected_files)
        self.run_store.save(state)
        report = self.migration_reporter.build(result, Path(state.input_path), Path(state.candidate_path))
        self.migration_reporter.write(report, Path(state.candidate_path))
        return result

    @staticmethod
    def _result(state: MigrationRunState, approved=None, rejected=None) -> MigrationRunResult:
        return MigrationRunResult(
            processed_files=[Path(item) for item in state.processed_files],
            manual_review={Path(k): v for k, v in state.manual_review.items()},
            errors={Path(k): v for k, v in state.errors.items()},
            review_decisions=[],
            approved_files=approved or [], rejected_files=rejected or [],
            pending_reviews={Path(item.file_path): item.diff for item in state.pending_reviews},
            run_id=state.run_id, status=state.status,
            candidate_path=Path(state.candidate_path),
            provider_records={Path(k): v for k, v in state.provider_records.items()})
