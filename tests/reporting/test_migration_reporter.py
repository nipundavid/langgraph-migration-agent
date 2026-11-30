import json
from pathlib import Path
from langgraph_migration_agent.migration.migration_run_result import MigrationRunResult
from langgraph_migration_agent.reporting.migration_reporter import MigrationReporter
from langgraph_migration_agent.reporting.migration_report import MigrationReport


def test_reporter_builds_migration_report(tmp_path):
    run_result = MigrationRunResult(
        processed_files=[Path("agent.py"), Path("tools.py")],
        manual_review={
            Path("agent.py"): ["Dynamic prompt requires manual review."]
        },
        errors={
            Path("broken.py"): "SyntaxError: invalid syntax"
        },
    )

    reporter = MigrationReporter()

    report = reporter.build(
        run_result=run_result,
        input_path=Path("/projects/source"),
        output_path=tmp_path,
    )

    assert report.input_path == "/projects/source"
    assert report.output_path == str(tmp_path)
    assert report.processed_files == ["agent.py", "tools.py"]
    assert report.manual_review == {
        "agent.py": ["Dynamic prompt requires manual review."]
    }
    assert report.errors == {
        "broken.py": "SyntaxError: invalid syntax"
    }
    assert report.approved_files == []
    assert report.rejected_files == []


def test_reporter_writes_json_report(tmp_path):
    report = MigrationReport(
        input_path="/projects/source",
        output_path=str(tmp_path),
        processed_files=["agent.py"],
        manual_review={},
        errors={"broken.py": "SyntaxError: invalid syntax"},
        approved_files=["agent.py"],
        rejected_files=["tools.py"],
    )

    reporter = MigrationReporter()

    report_path = reporter.write(report, tmp_path)

    assert report_path.exists()
    assert report_path.name == "migration_report.json"

    data = json.loads(report_path.read_text(encoding="utf-8"))

    assert data["input_path"] == "/projects/source"
    assert data["processed_files"] == ["agent.py"]
    assert data["errors"] == {
        "broken.py": "SyntaxError: invalid syntax"
    }
    assert data["approved_files"] == ["agent.py"]
    assert data["rejected_files"] == ["tools.py"]
    assert data["total_files"] == 2
    assert data["processed_count"] == 1
    assert data["manual_review_count"] == 0
    assert data["failed_count"] == 1
    assert data["approved_count"] == 1
    assert data["rejected_count"] == 1
    assert data["status"] == "completed_with_issues"