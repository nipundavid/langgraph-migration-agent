
import json
from pathlib import Path

from langgraph_migration_agent.migration.diff_generator import DiffGenerator
from langgraph_migration_agent.migration.directory_scanner import DirectoryScanner
from langgraph_migration_agent.migration.file_processor import FileProcessor
from langgraph_migration_agent.migration.migration_coordinator import MigrationCoordinator
from langgraph_migration_agent.migration.migration_engine import MigrationEngine
from langgraph_migration_agent.migration.output_manager import OutputManager
from langgraph_migration_agent.reporting.migration_reporter import MigrationReporter
from langgraph_migration_agent.reviewing.approved_output_manager import ApprovedOutputManager
from langgraph_migration_agent.reviewing.file_review_decision import FileReviewDecision
from langgraph_migration_agent.validation.syntax_validator import SyntaxValidator


class FakeHumanReviewer:
    """Deterministic reviewer for the E2E test."""

    def review_file(self, file_path: Path, diff: str) -> FileReviewDecision:
        return FileReviewDecision(
            file_path=file_path,
            approved=True,
        )


def test_sample_project_migration_end_to_end(tmp_path):
    # Arrange: locate the sample project fixture.
    project_path = (
        Path(__file__).parents[1]
        / "fixtures"
        / "sample_langgraph_project"
    )

    candidate_path = tmp_path / "candidate_output"
    approved_path = tmp_path / "approved_output"

    # Build the real migration pipeline.
    file_processor = FileProcessor(
        migration_engine=MigrationEngine(),
        syntax_validator=SyntaxValidator(),
    )

    coordinator = MigrationCoordinator(
        directory_scanner=DirectoryScanner(),
        output_manager=OutputManager(),
        file_processor=file_processor,
        diff_generator=DiffGenerator(),
        human_reviewer=FakeHumanReviewer(),
        approved_output_manager=ApprovedOutputManager(),
        migration_reporter=MigrationReporter(),
    )

    # Act: execute the complete migration workflow.
    result = coordinator.migrate(
        input_path=project_path,
        output_path=candidate_path,
        approved_output_path=approved_path,
    )

    # Assert: all five Python files were processed.
    expected_files = {
        Path("agent.py"),
        Path("pre_model_hook_agent.py"),
        Path("tools.py"),
        Path("workflow.py"),
        Path("nested/another_agent.py"),
    }

    assert set(result.processed_files) == expected_files
    assert result.errors == {}

    # Assert: standard migration applied R001, R002 and R003.
    migrated_agent = (candidate_path / "agent.py").read_text(
        encoding="utf-8"
    )

    assert "from langchain.agents import create_agent" in migrated_agent
    assert "create_agent(" in migrated_agent
    assert 'system_prompt="You are a helpful assistant."' in migrated_agent
    assert "create_react_agent" not in migrated_agent

    # Assert: variable-based prompt is not automatically renamed by R003.
    migrated_workflow = (candidate_path / "workflow.py").read_text(
        encoding="utf-8"
    )

    assert "create_agent(" in migrated_workflow
    assert "prompt=SYSTEM_INSTRUCTIONS" in migrated_workflow

    # Assert: unrelated code is preserved.
    original_tools = (project_path / "tools.py").read_text(
        encoding="utf-8"
    )
    migrated_tools = (candidate_path / "tools.py").read_text(
        encoding="utf-8"
    )

    assert migrated_tools == original_tools

    # Assert: candidate output contains the complete project structure.
    for relative_path in expected_files:
        assert (candidate_path / relative_path).exists()

    # Assert: approved output contains the reviewed files.
    assert set(result.approved_files) == expected_files
    assert result.rejected_files == []

    for relative_path in expected_files:
        assert (approved_path / relative_path).exists()

    # Assert: migration report was persisted.
    report_path = candidate_path / "migration_report.json"
    assert report_path.exists()

    report = json.loads(report_path.read_text(encoding="utf-8"))

    assert report["total_files"] == 5
    assert report["processed_count"] == 5
    assert report["failed_count"] == 0
    assert report["approved_count"] == 5
    assert report["rejected_count"] == 0
