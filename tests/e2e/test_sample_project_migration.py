
import ast
import json
from pathlib import Path

from langgraph_migration_agent.migration.diff_generator import DiffGenerator
from langgraph_migration_agent.migration.directory_scanner import DirectoryScanner
from langgraph_migration_agent.migration.file_processor import FileProcessor
from langgraph_migration_agent.migration.migration_contracts import ExecutionStrategy
from langgraph_migration_agent.migration.migration_coordinator import MigrationCoordinator
from langgraph_migration_agent.migration.migration_engine import MigrationEngine
from langgraph_migration_agent.migration.output_manager import OutputManager
from langgraph_migration_agent.reporting.migration_reporter import MigrationReporter
from langgraph_migration_agent.reviewing.approved_output_manager import ApprovedOutputManager
from langgraph_migration_agent.validation.syntax_validator import SyntaxValidator
from review_helpers import migrate_and_review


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
        # Explicit, so the repository YAML cannot select a live model.
        migration_engine=MigrationEngine(strategy=ExecutionStrategy.DIRECT),
        syntax_validator=SyntaxValidator(),
    )

    coordinator = MigrationCoordinator(
        directory_scanner=DirectoryScanner(),
        output_manager=OutputManager(),
        file_processor=file_processor,
        diff_generator=DiffGenerator(),
        approved_output_manager=ApprovedOutputManager(),
        migration_reporter=MigrationReporter(),
    )

    # Act: execute the complete migration workflow.
    result = migrate_and_review(
        coordinator, input_path=project_path,
        output_path=candidate_path,
        approved_output_path=approved_path,
    )

    # Assert: every Python file was processed.
    expected_files = {
        Path("agent.py"),
        Path("pre_model_hook_agent.py"),
        Path("tools.py"),
        Path("workflow.py"),
        Path("nested/another_agent.py"),
        Path("mixed_import_agent.py"),
        Path("wildcard_import_agent.py"),
        Path("hooks/llm_input_hook_agent.py"),
        Path("hooks/lambda_hook_agent.py"),
        Path("hooks/multiple_hooks_agent.py"),
        Path("hooks/existing_middleware_agent.py"),
        Path("hooks/post_model_hook_agent.py"),
        Path("hooks/routing_post_model_hook_agent.py"),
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

    # Assert: R004 turned the hook into registered middleware.
    migrated_hook = (candidate_path / "pre_model_hook_agent.py").read_text(
        encoding="utf-8"
    )

    assert "from langchain.agents.middleware import before_model" in migrated_hook
    assert "@before_model\ndef trim_messages_before_model(state, runtime):" in migrated_hook
    assert "middleware=[trim_messages_before_model]" in migrated_hook
    assert "pre_model_hook=" not in migrated_hook

    # Assert: every output file is still valid Python.
    for relative_path in expected_files:
        ast.parse((candidate_path / relative_path).read_text(encoding="utf-8"))

    def migrated(name):
        return (candidate_path / name).read_text(encoding="utf-8")

    # Assert: a mixed import is split, keeping the unrelated name in place.
    mixed = migrated("mixed_import_agent.py")
    assert "from langchain.agents import create_agent\n" in mixed
    assert "from langgraph.prebuilt import ToolNode\n" in mixed
    assert "create_react_agent" not in mixed

    # Assert: the hook joins middleware that was already there, after it.
    existing = migrated("hooks/existing_middleware_agent.py")
    assert "@before_model\ndef trim_messages_before_model(state, runtime):" in existing
    assert "middleware=[log_calls, trim_messages_before_model]" in existing
    assert "pre_model_hook=" not in existing

    # Assert: R005 turned the post-model hook into registered middleware.
    post = migrated("hooks/post_model_hook_agent.py")
    assert "@after_model\ndef mark_checked_after_model(state, runtime):" in post
    assert "middleware=[mark_checked_after_model]" in post
    assert "post_model_hook=" not in post

    # Assert: a routing post-model hook is kept as written.
    routing = migrated("hooks/routing_post_model_hook_agent.py")
    assert "post_model_hook=route_reply" in routing
    assert "after_model" not in routing

    # Assert: a wildcard import leaves the whole file untouched.
    wildcard = "wildcard_import_agent.py"
    assert migrated(wildcard) == (project_path / wildcard).read_text(encoding="utf-8")

    # Assert: refused hooks stay as written, with no middleware added.
    for name, hook in (
        ("hooks/llm_input_hook_agent.py", "pre_model_hook=shorten_input"),
        ("hooks/lambda_hook_agent.py", "pre_model_hook=lambda state: state"),
        ("hooks/multiple_hooks_agent.py", "pre_model_hook=trim_messages"),
    ):
        refused = migrated(name)
        assert hook in refused
        assert "before_model" not in refused
        assert "middleware=" not in refused

    # Assert: no migrated file keeps an import that v1 does not provide,
    # including the files whose hooks were refused.
    for relative_path in expected_files:
        code = migrated(relative_path)
        assert "from langgraph.types import RemoveMessage" not in code, relative_path
        assert "from langgraph.graph import REMOVE_ALL_MESSAGES" not in code, relative_path

    # Assert: whatever was left unmigrated is flagged for the right reason,
    # and nothing else is.
    expected_flags = {
        "workflow.py": "prompt is left on create_agent",
        "nested/another_agent.py": "Aliased",
        "wildcard_import_agent.py": "wildcard",
        "hooks/llm_input_hook_agent.py": "llm_input_messages",
        "hooks/lambda_hook_agent.py": "not a simple function reference",
        "hooks/multiple_hooks_agent.py": "Multiple pre_model_hook registrations",
        "hooks/routing_post_model_hook_agent.py": "Every return must be None",
    }
    assert set(result.manual_review) == {Path(name) for name in expected_flags}
    for name, reason in expected_flags.items():
        assert any(reason in d for d in result.manual_review[Path(name)]), name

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

    assert report["total_files"] == 13
    assert report["processed_count"] == 13
    assert report["failed_count"] == 0
    assert report["approved_count"] == 13
    assert report["rejected_count"] == 0
