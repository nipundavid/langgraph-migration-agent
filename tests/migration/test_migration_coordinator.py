from pathlib import Path
from textwrap import dedent
from langgraph_migration_agent.migration.diff_generator import DiffGenerator
from langgraph_migration_agent.migration.directory_scanner import DirectoryScanner
from langgraph_migration_agent.migration.file_processor import FileOutcome, FileProcessor
from langgraph_migration_agent.migration.migration_engine import MigrationEngine
from langgraph_migration_agent.migration.migration_contracts import ExecutionStrategy
from langgraph_migration_agent.validation.syntax_validator import SyntaxValidator
from langgraph_migration_agent.migration.migration_coordinator import MigrationCoordinator
from langgraph_migration_agent.migration.migration_run_result import MigrationRunResult
from langgraph_migration_agent.migration.output_manager import OutputManager
from langgraph_migration_agent.reviewing.approved_output_manager import ApprovedOutputManager
from langgraph_migration_agent.reviewing.file_review_decision import FileReviewDecision
from langgraph_migration_agent.reviewing.human_reviewer import HumanReviewer
from langgraph_migration_agent.reporting.migration_reporter import (
    MigrationReporter,
)


class FakeFileProcessor:

    def __init__(self, diagnostics=None, failing_files=None):
        self.diagnostics = diagnostics or {}
        self.failing_files = failing_files or []

    def process(self, input_file: Path, output_file: Path) -> FileOutcome:

        if input_file.name in self.failing_files:
            raise RuntimeError("Simulated processing failure")

        source_code = input_file.read_text(encoding="utf-8")

        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_text(source_code, encoding="utf-8")

        return FileOutcome(self.diagnostics.get(input_file.name, []))

class FakeHumanReviewer:
    def review_file(self, file_path, diff):
        return FileReviewDecision(
            file_path=file_path,
            approved=True,
        )

def create_coordinator(file_processor):
    return MigrationCoordinator(
        directory_scanner=DirectoryScanner(),
        output_manager=OutputManager(),
        file_processor=file_processor,
        diff_generator=DiffGenerator(),
        human_reviewer=FakeHumanReviewer(),
        approved_output_manager=ApprovedOutputManager(),
        migration_reporter=MigrationReporter(),
    )


def test_migrate_processes_multiple_files_and_preserves_directory_structure(tmp_path):

    input_path = tmp_path / "source"
    input_path.mkdir()

    (input_path / "main.py").write_text(
        dedent("""
            def main():
                pass
        """),
        encoding="utf-8",
    )

    nested_dir = input_path / "agents"
    nested_dir.mkdir()

    (nested_dir / "agent.py").write_text(
        dedent("""
            def agent():
                pass
        """),
        encoding="utf-8",
    )

    output_path = tmp_path / "output"

    coordinator = create_coordinator(FakeFileProcessor())

    result = coordinator.migrate(input_path, output_path)

    assert len(result.processed_files) == 2
    assert Path("main.py") in result.processed_files
    assert Path("agents/agent.py") in result.processed_files

    assert (output_path / "main.py").exists()
    assert (output_path / "agents" / "agent.py").exists()

    assert result.manual_review == {}
    assert result.errors == {}


def test_migrate_collects_manual_review_diagnostics(tmp_path):

    input_path = tmp_path / "source"
    input_path.mkdir()

    (input_path / "agent.py").write_text(
        "agent = create_react_agent(model, tools)",
        encoding="utf-8",
    )

    diagnostics = {
        "agent.py": ["Aliased import requires manual review."]
    }

    coordinator = create_coordinator(
        FakeFileProcessor(diagnostics=diagnostics)
    )

    result = coordinator.migrate(input_path, tmp_path / "output")

    assert result.manual_review == {
        Path("agent.py"): ["Aliased import requires manual review."]
    }

    assert result.errors == {}


def test_migrate_continues_when_a_file_fails(tmp_path):

    input_path = tmp_path / "source"
    input_path.mkdir()

    for filename in ["first.py", "second.py", "third.py"]:
        (input_path / filename).write_text(
            f"# {filename}",
            encoding="utf-8",
        )

    coordinator = create_coordinator(
        FakeFileProcessor(failing_files=["second.py"])
    )

    result = coordinator.migrate(input_path, tmp_path / "output")

    assert Path("first.py") in result.processed_files
    assert Path("third.py") in result.processed_files

    assert result.errors == {
        Path("second.py"): "RuntimeError: Simulated processing failure"
    }


def test_migrate_handles_empty_directory(tmp_path):

    input_path = tmp_path / "source"
    input_path.mkdir()

    coordinator = create_coordinator(FakeFileProcessor())

    result = coordinator.migrate(input_path, tmp_path / "output")

    assert isinstance(result, MigrationRunResult)
    assert result.processed_files == []
    assert result.manual_review == {}
    assert result.errors == {}

def test_coordinator_reviews_and_approves_migrated_file(tmp_path):
    input_path = tmp_path / "source"
    input_path.mkdir()

    source_file = input_path / "agent.py"
    source_file.write_text("old_agent()\n", encoding="utf-8")

    candidate_path = tmp_path / "candidate"
    approved_path = tmp_path / "approved"

    class FakeFileProcessor:
        def process(self, input_file, output_file):
            output_file.parent.mkdir(parents=True, exist_ok=True)
            output_file.write_text("new_agent()\n", encoding="utf-8")
            return FileOutcome([])

    class FakeHumanReviewer:
        def review_file(self, file_path, diff):
            return FileReviewDecision(
                file_path=file_path,
                approved=True,
            )
    

    coordinator = MigrationCoordinator(
        directory_scanner=DirectoryScanner(),
        output_manager=OutputManager(),
        file_processor=FakeFileProcessor(),
        diff_generator=DiffGenerator(),
        human_reviewer=FakeHumanReviewer(),
        approved_output_manager=ApprovedOutputManager(),
        migration_reporter=MigrationReporter(),
    )

    result = coordinator.migrate(
        input_path=input_path,
        output_path=candidate_path,
        approved_output_path=approved_path,
    )

    assert result.approved_files == [Path("agent.py")]
    assert result.rejected_files == []

def test_coordinator_excludes_rejected_file_from_approved_output(tmp_path):
    input_path = tmp_path / "source"
    input_path.mkdir()

    (input_path / "agent.py").write_text(
        "old_agent()\n",
        encoding="utf-8",
    )

    candidate_path = tmp_path / "candidate"
    approved_path = tmp_path / "approved"

    class FakeFileProcessor:
        def process(self, input_file, output_file):
            output_file.parent.mkdir(parents=True, exist_ok=True)
            output_file.write_text("new_agent()\n", encoding="utf-8")
            return FileOutcome([])

    class FakeHumanReviewer:
        def review_file(self, file_path, diff):
            return FileReviewDecision(
                file_path=file_path,
                approved=False,
            )

    coordinator = MigrationCoordinator(
        directory_scanner=DirectoryScanner(),
        output_manager=OutputManager(),
        file_processor=FakeFileProcessor(),
        diff_generator=DiffGenerator(),
        human_reviewer=FakeHumanReviewer(),
        approved_output_manager=ApprovedOutputManager(),
        migration_reporter=MigrationReporter(),
    )

    result = coordinator.migrate(
        input_path=input_path,
        output_path=candidate_path,
        approved_output_path=approved_path,
    )

    assert Path("agent.py") in result.rejected_files
    assert result.approved_files == []

    # Rejected file remains available in candidate output.
    assert (candidate_path / "agent.py").exists()

    # Rejected file must not appear in approved output.
    assert not (approved_path / "agent.py").exists()

def test_coordinator_handles_mixed_review_decisions(tmp_path):
    input_path = tmp_path / "source"
    input_path.mkdir()

    for filename in ["agent.py", "tools.py"]:
        (input_path / filename).write_text(
            f"# Original {filename}\n",
            encoding="utf-8",
        )

    candidate_path = tmp_path / "candidate"
    approved_path = tmp_path / "approved"

    class FakeFileProcessor:
        def process(self, input_file, output_file):
            output_file.parent.mkdir(parents=True, exist_ok=True)
            output_file.write_text(
                f"# Migrated {input_file.name}\n",
                encoding="utf-8",
            )
            return FileOutcome([])

    class FakeHumanReviewer:
        def review_file(self, file_path, diff):
            return FileReviewDecision(
                file_path=file_path,
                approved=file_path.name == "agent.py",
            )

    coordinator = MigrationCoordinator(
        directory_scanner=DirectoryScanner(),
        output_manager=OutputManager(),
        file_processor=FakeFileProcessor(),
        diff_generator=DiffGenerator(),
        human_reviewer=FakeHumanReviewer(),
        approved_output_manager=ApprovedOutputManager(),
        migration_reporter=MigrationReporter(),
    )

    result = coordinator.migrate(
        input_path=input_path,
        output_path=candidate_path,
        approved_output_path=approved_path,
    )

    assert result.approved_files == [Path("agent.py")]
    assert result.rejected_files == [Path("tools.py")]

    assert (approved_path / "agent.py").exists()
    assert not (approved_path / "tools.py").exists()

def test_coordinator_does_not_review_failed_files(tmp_path):
    input_path = tmp_path / "source"
    input_path.mkdir()

    for filename in ["agent.py", "broken.py"]:
        (input_path / filename).write_text(
            f"# {filename}\n",
            encoding="utf-8",
        )

    candidate_path = tmp_path / "candidate"
    approved_path = tmp_path / "approved"

    class FakeFileProcessor:
        def process(self, input_file, output_file):
            if input_file.name == "broken.py":
                raise RuntimeError("Simulated migration failure")

            output_file.parent.mkdir(parents=True, exist_ok=True)
            output_file.write_text("# migrated\n", encoding="utf-8")
            return FileOutcome([])

    class FakeHumanReviewer:
        def __init__(self):
            self.reviewed_files = []

        def review_file(self, file_path, diff):
            self.reviewed_files.append(file_path)
            return FileReviewDecision(
                file_path=file_path,
                approved=True,
            )

    reviewer = FakeHumanReviewer()

    coordinator = MigrationCoordinator(
        directory_scanner=DirectoryScanner(),
        output_manager=OutputManager(),
        file_processor=FakeFileProcessor(),
        diff_generator=DiffGenerator(),
        human_reviewer=reviewer,
        approved_output_manager=ApprovedOutputManager(),
        migration_reporter=MigrationReporter(),
    )

    result = coordinator.migrate(
        input_path=input_path,
        output_path=candidate_path,
        approved_output_path=approved_path,
    )

    assert reviewer.reviewed_files == [Path("agent.py")]

    assert result.processed_files == [Path("agent.py")]
    assert result.errors == {
        Path("broken.py"): "RuntimeError: Simulated migration failure"
    }

    assert result.approved_files == [Path("agent.py")]
    assert result.rejected_files == []

    assert (approved_path / "agent.py").exists()
    assert not (approved_path / "broken.py").exists()

def test_coordinator_persists_migration_report(tmp_path):
    input_path = tmp_path / "source"
    input_path.mkdir()

    (input_path / "agent.py").write_text(
        "old_agent()\n",
        encoding="utf-8",
    )

    output_path = tmp_path / "migration_output"

    coordinator = create_coordinator(FakeFileProcessor())

    result = coordinator.migrate(
        input_path=input_path,
        output_path=output_path,
    )

    report_path = output_path / "migration_report.json"

    assert report_path.exists()

    import json

    data = json.loads(report_path.read_text(encoding="utf-8"))

    assert data["input_path"] == str(input_path)
    assert data["output_path"] == str(output_path)
    assert data["processed_files"] == ["agent.py"]
    assert data["approved_files"] == ["agent.py"]
    assert data["rejected_files"] == []
    assert data["approved_count"] == 1

def test_r004_candidate_flows_through_validation_diff_and_review(tmp_path):
    input_path = tmp_path / "source"
    input_path.mkdir()
    original = dedent("""\
        from langgraph.prebuilt import create_react_agent
        from langgraph.types import RemoveMessage
        from langgraph.graph import REMOVE_ALL_MESSAGES

        def trim_messages(state):
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *state["messages"][-5:]]}

        agent = create_react_agent(model=model, tools=tools, pre_model_hook=trim_messages)
    """)
    source_file = input_path / "agent.py"
    source_file.write_text(original, encoding="utf-8")
    diffs = []

    class CapturingReviewer:
        def review_file(self, file_path, diff):
            diffs.append(diff)
            return FileReviewDecision(file_path=file_path, approved=True)

    candidate_path = tmp_path / "candidate"
    approved_path = tmp_path / "approved"
    coordinator = MigrationCoordinator(
        directory_scanner=DirectoryScanner(),
        output_manager=OutputManager(),
        file_processor=FileProcessor(MigrationEngine(strategy=ExecutionStrategy.DIRECT), SyntaxValidator()),
        diff_generator=DiffGenerator(),
        human_reviewer=CapturingReviewer(),
        approved_output_manager=ApprovedOutputManager(),
        migration_reporter=MigrationReporter(),
    )

    result = coordinator.migrate(input_path, candidate_path, approved_path)

    assert result.approved_files == [Path("agent.py")]
    assert source_file.read_text(encoding="utf-8") == original
    assert "@before_model" in (candidate_path / "agent.py").read_text(encoding="utf-8")
    assert "@before_model" in (approved_path / "agent.py").read_text(encoding="utf-8")
    assert len(diffs) == 1 and "pre_model_hook" in diffs[0] and "@before_model" in diffs[0]


def test_run_state_pauses_resumes_and_allows_decision_change(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    for name in ("agent.py", "tools.py"):
        (source / name).write_text(f"old_{name}()\n", encoding="utf-8")

    class Processor:
        def process(self, input_file, output_file):
            output_file.parent.mkdir(parents=True, exist_ok=True)
            output_file.write_text(f"new_{input_file.name}()\n", encoding="utf-8")
            return FileOutcome([])

    coordinator = MigrationCoordinator(
        DirectoryScanner(), OutputManager(), Processor(), DiffGenerator(),
        HumanReviewer(), ApprovedOutputManager(), MigrationReporter(),
    )
    candidate, approved = tmp_path / "candidate", tmp_path / "approved"
    paused = coordinator.migrate(source, candidate, approved)
    assert paused.status == "pending_review"
    assert set(paused.pending_reviews) == {Path("agent.py"), Path("tools.py")}
    assert (candidate / "migration_run_state.json").exists()
    assert not (candidate / "migration_report.json").exists()

    resumed_coordinator = MigrationCoordinator(
        DirectoryScanner(), OutputManager(), Processor(), DiffGenerator(),
        HumanReviewer(), ApprovedOutputManager(), MigrationReporter(),
    )
    still_paused = resumed_coordinator.resume(candidate, {Path("agent.py"): True})
    assert still_paused.status == "pending_review"
    assert set(still_paused.pending_reviews) == {Path("tools.py")}

    completed = resumed_coordinator.resume(candidate, {
        Path("agent.py"): False,
        Path("tools.py"): True,
    })
    assert completed.status == "completed"
    assert completed.approved_files == [Path("tools.py")]
    assert completed.rejected_files == [Path("agent.py")]
    assert not (approved / "agent.py").exists()
    assert (approved / "tools.py").exists()
    assert (candidate / "migration_report.json").exists()


def test_clean_reruns_get_distinct_output_directories(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "agent.py").write_text("agent()\n", encoding="utf-8")
    coordinator = create_coordinator(FakeFileProcessor())

    first = coordinator.migrate(source)
    second = coordinator.migrate(source)

    assert first.run_id != second.run_id
    assert first.candidate_path != second.candidate_path
    assert first.candidate_path.parent == second.candidate_path.parent
    assert (first.candidate_path / "migration_report.json").exists()
    assert (second.candidate_path / "migration_report.json").exists()
