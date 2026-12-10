import json
from pathlib import Path

from typer.testing import CliRunner

from langgraph_migration_agent.cli import app
from langgraph_migration_agent.config import Settings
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
    assert "smoke-test" in result.stdout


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
    def build_fake_coordinator(strategy=None):
        assert strategy is ExecutionStrategy.DIRECT
        return FakeCoordinator()

    monkeypatch.setattr(cli_module, "build_coordinator", build_fake_coordinator)

    result = runner.invoke(
        app,
        [
            "migrate",
            str(input_path),
            "--output",
            str(candidate_path),
            "--approved-output",
            str(approved_path),
            "--strategy",
            "DIRECT",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "Migration strategy: DIRECT" in result.output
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
    monkeypatch.setattr(
        cli_module,
        "build_coordinator",
        lambda strategy=None: coordinator,
    )

    result = runner.invoke(
        app,
        [
            "migrate",
            str(source),
            "--output",
            str(candidate),
            "--approved-output",
            str(approved),
            "--strategy",
            "DIRECT",
        ],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    assert "Migration strategy: DIRECT" in result.output
    assert "Migration completed." in result.output
    assert "Approved:  1" in result.output
    assert "create_agent(" in (candidate / "agent.py").read_text(encoding="utf-8")
    assert (approved / "agent.py").exists()
    report = json.loads((candidate / "migration_report.json").read_text(encoding="utf-8"))
    assert report["status"] == "completed"
    assert report["approved_files"] == ["agent.py"]


def test_build_coordinator_uses_explicit_strategy_over_config(monkeypatch):
    settings = Settings(strategy=ExecutionStrategy.LLM_ASSISTED)
    monkeypatch.setattr(cli_module, "load_settings", lambda: settings)

    coordinator = cli_module.build_coordinator(ExecutionStrategy.DIRECT)

    assert coordinator.file_processor.migration_engine.strategy is ExecutionStrategy.DIRECT


def test_smoke_test_reviews_twice_and_reports_idempotency_diff(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    original = (
        "from langgraph.prebuilt import create_react_agent\n"
        "agent = create_react_agent(model=model, tools=tools, prompt='help')\n"
    )
    (source / "agent.py").write_text(original, encoding="utf-8")
    output_root = tmp_path / "smoke-results"

    def build_test_coordinator(strategy=None):
        assert strategy is ExecutionStrategy.DIRECT
        return MigrationCoordinator(
            directory_scanner=DirectoryScanner(),
            output_manager=OutputManager(),
            file_processor=FileProcessor(
                MigrationEngine(strategy=ExecutionStrategy.DIRECT),
                SyntaxValidator(),
            ),
            diff_generator=DiffGenerator(),
            human_reviewer=HumanReviewer(),
            approved_output_manager=ApprovedOutputManager(),
            migration_reporter=MigrationReporter(),
        )

    monkeypatch.setattr(
        cli_module,
        "build_coordinator",
        build_test_coordinator,
    )

    result = runner.invoke(
        app,
        [
            "smoke-test",
            str(source),
            "--output-root",
            str(output_root),
            "--strategy",
            "DIRECT",
        ],
        input="n\ny\n",
    )

    assert result.exit_code == 0, result.output
    assert "No Python source differences." in result.output
    assert "Migration strategy: DIRECT" in result.output
    assert "Idempotency diff (run 1 -> run 2):" in result.output
    assert "Source preservation: PASS" in result.output
    assert "Idempotency: PASS" in result.output
    assert (source / "agent.py").read_text(encoding="utf-8") == original

    summary = json.loads((output_root / "summary.json").read_text(encoding="utf-8"))
    assert summary["status"] == "passed"
    assert summary["run_count"] == 2
    assert summary["strategy"] == "DIRECT"
    assert summary["source_python_files_preserved"] is True
    assert summary["reports_verified"] is True
    assert summary["idempotent"] is True
    assert summary["runs"][0]["rejected_files"] == ["agent.py"]
    assert summary["runs"][0]["approved_files"] == []
    assert summary["runs"][1]["approved_files"] == ["agent.py"]
    assert summary["idempotency_checks"] == [
        {
            "from_run": 1,
            "to_run": 2,
            "passed": True,
            "diff_path": str(output_root / "idempotency.diff"),
        }
    ]
    assert (output_root / "first-run-candidates" / "agent.py").exists()
    assert not (output_root / "first-run-approved" / "agent.py").exists()
    assert (output_root / "idempotency-rerun-approved" / "agent.py").exists()
    assert (output_root / "idempotency.diff").read_text(encoding="utf-8") == ""
    assert (output_root / "first-run-candidates" / "migration_report.json").exists()
    assert (output_root / "idempotency-rerun-candidates" / "migration_report.json").exists()


def test_smoke_test_runs_requested_number_of_migrations(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "agent.py").write_text(
        "from langgraph.prebuilt import create_react_agent\n"
        "agent = create_react_agent(model=model, tools=tools)\n",
        encoding="utf-8",
    )
    output_root = tmp_path / "smoke-results"

    def build_test_coordinator(strategy=None):
        assert strategy is ExecutionStrategy.DIRECT
        return MigrationCoordinator(
            directory_scanner=DirectoryScanner(),
            output_manager=OutputManager(),
            file_processor=FileProcessor(
                MigrationEngine(strategy=ExecutionStrategy.DIRECT),
                SyntaxValidator(),
            ),
            diff_generator=DiffGenerator(),
            human_reviewer=HumanReviewer(),
            approved_output_manager=ApprovedOutputManager(),
            migration_reporter=MigrationReporter(),
        )

    monkeypatch.setattr(cli_module, "build_coordinator", build_test_coordinator)
    result = runner.invoke(
        app,
        [
            "smoke-test",
            str(source),
            "--output-root",
            str(output_root),
            "--runs",
            "3",
            "--strategy",
            "DIRECT",
        ],
        input="y\ny\ny\n",
    )

    assert result.exit_code == 0, result.output
    assert "Migration strategy: DIRECT" in result.output
    assert "Idempotency diff (run 1 -> run 2):" in result.output
    assert "Idempotency diff (run 2 -> run 3):" in result.output
    summary = json.loads((output_root / "summary.json").read_text(encoding="utf-8"))
    assert summary["status"] == "passed"
    assert summary["run_count"] == 3
    assert [run["run_number"] for run in summary["runs"]] == [1, 2, 3]
    assert [check["passed"] for check in summary["idempotency_checks"]] == [True, True]
    assert (output_root / "idempotency-rerun-3-candidates" / "migration_report.json").exists()
    assert (output_root / "idempotency-rerun-3.diff").read_text(encoding="utf-8") == ""


def test_python_source_diff_shows_changed_and_missing_files(tmp_path):
    first = tmp_path / "first"
    rerun = tmp_path / "rerun"
    first.mkdir()
    rerun.mkdir()
    (first / "agent.py").write_text("value = 1\n", encoding="utf-8")
    (rerun / "agent.py").write_text("value = 2\n", encoding="utf-8")
    (first / "removed.py").write_text("legacy()\n", encoding="utf-8")
    (rerun / "added.py").write_text("new()\n", encoding="utf-8")

    diff = cli_module._python_source_diff(first, rerun)

    assert "--- first-run/agent.py" in diff
    assert "+++ idempotency-rerun/agent.py" in diff
    assert "-value = 1" in diff
    assert "+value = 2" in diff
    assert "Missing from idempotency rerun: removed.py" in diff
    assert "Only in idempotency rerun: added.py" in diff
