import json
from pathlib import Path

from typer.testing import CliRunner

from langgraph_migration_agent.cli import app
from langgraph_migration_agent.migration.migration_run_result import MigrationRunResult
from langgraph_migration_agent.migration.diff_generator import DiffGenerator
from langgraph_migration_agent.migration.directory_scanner import DirectoryScanner
from langgraph_migration_agent.migration.file_processor import FileProcessor
from langgraph_migration_agent.migration.migration_coordinator import MigrationCoordinator
from langgraph_migration_agent.migration.migration_engine import MigrationEngine
from langgraph_migration_agent.migration.migration_contracts import ExecutionStrategy
from langgraph_migration_agent.migration.output_manager import OutputManager
from langgraph_migration_agent.reporting.migration_reporter import MigrationReporter
from langgraph_migration_agent.reviewing.approved_output_manager import ApprovedOutputManager
from langgraph_migration_agent.reviewing.human_reviewer import HumanReviewer
from langgraph_migration_agent.validation.syntax_validator import SyntaxValidator
import langgraph_migration_agent.cli as cli_module


runner = CliRunner()


def test_cli_shows_help():
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "migrate" in result.stdout


def test_migrate_rejects_missing_input_path(tmp_path):
    missing_path = tmp_path / "does-not-exist"

    result = runner.invoke(app, ["migrate", str(missing_path)])

    assert result.exit_code != 0


def test_migrate_wires_paths_and_reports_summary(tmp_path, monkeypatch):
    input_path = tmp_path / "source"
    input_path.mkdir()
    candidate_path = tmp_path / "candidate"
    approved_path = tmp_path / "approved"

    expected = MigrationRunResult(
        processed_files=[Path("agent.py")],
        manual_review={},
        errors={},
        approved_files=[Path("agent.py")],
        rejected_files=[],
    )

    class FakeCoordinator:
        def migrate(self, input_path, output_path=None, approved_output_path=None):
            assert input_path == input_path_arg
            assert output_path == candidate_path
            assert approved_output_path == approved_path
            return expected

    input_path_arg = input_path
    monkeypatch.setattr(cli_module, "build_coordinator", lambda: FakeCoordinator())

    result = runner.invoke(
        app,
        [
            "migrate",
            str(input_path),
            "--output",
            str(candidate_path),
            "--approved-output",
            str(approved_path),
        ],
    )

    assert result.exit_code == 0, result.output
    assert "Migration completed." in result.output
    assert "Processed: 1" in result.output
    assert "Approved:  1" in result.output


def test_cli_runs_migration_reviews_candidate_and_writes_report(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "agent.py").write_text(
        "from langgraph.prebuilt import create_react_agent\n"
        "agent = create_react_agent(model=model, tools=tools, prompt='help')\n",
        encoding="utf-8",
    )
    candidate, approved = tmp_path / "candidate", tmp_path / "approved"
    coordinator = MigrationCoordinator(
        directory_scanner=DirectoryScanner(),
        output_manager=OutputManager(),
        file_processor=FileProcessor(
            MigrationEngine(strategy=ExecutionStrategy.DIRECT), SyntaxValidator()
        ),
        diff_generator=DiffGenerator(),
        human_reviewer=HumanReviewer(),
        approved_output_manager=ApprovedOutputManager(),
        migration_reporter=MigrationReporter(),
    )
    monkeypatch.setattr(cli_module, "build_coordinator", lambda: coordinator)

    result = runner.invoke(
        app,
        ["migrate", str(source), "--output", str(candidate), "--approved-output", str(approved)],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    assert "Migration completed." in result.output
    assert "Approved:  1" in result.output
    assert "create_agent(" in (candidate / "agent.py").read_text(encoding="utf-8")
    assert (approved / "agent.py").exists()
    report = json.loads((candidate / "migration_report.json").read_text(encoding="utf-8"))
    assert report["status"] == "completed"
    assert report["approved_files"] == ["agent.py"]
