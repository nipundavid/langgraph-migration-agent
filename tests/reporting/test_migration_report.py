from langgraph_migration_agent.reporting.migration_report import MigrationReport


def test_migration_report_calculates_summary():

    report = MigrationReport(
        input_path="/projects/source",
        output_path="/projects/output",
        processed_files=["agent.py", "tools.py"],
        manual_review={
            "agent.py": ["Aliased import requires manual review."]
        },
        errors={
            "broken.py": "SyntaxError: invalid syntax"
        },
    )

    assert report.total_files == 3
    assert report.processed_count == 2
    assert report.manual_review_count == 1
    assert report.failed_count == 1
    assert report.status == "completed_with_issues"


def test_migration_report_with_no_issues():

    report = MigrationReport(
        input_path="/projects/source",
        output_path="/projects/output",
        processed_files=["agent.py", "tools.py"],
        manual_review={},
        errors={},
    )

    assert report.total_files == 2
    assert report.status == "completed"


def test_migration_report_with_empty_input():

    report = MigrationReport(
        input_path="/projects/source",
        output_path="/projects/output",
        processed_files=[],
        manual_review={},
        errors={},
    )

    assert report.total_files == 0
    assert report.status == "completed"