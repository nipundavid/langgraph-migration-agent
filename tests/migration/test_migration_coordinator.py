from pathlib import Path
from textwrap import dedent

import pytest

from langgraph_migration_agent.migration.directory_scanner import DirectoryScanner
from langgraph_migration_agent.migration.file_processor import FileProcessor
from langgraph_migration_agent.migration.migration_coordinator import MigrationCoordinator
from langgraph_migration_agent.migration.migration_run_result import MigrationRunResult
from langgraph_migration_agent.migration.output_manager import OutputManager


class FakeFileProcessor:

    def __init__(self, diagnostics=None, failing_files=None):
        self.diagnostics = diagnostics or {}
        self.failing_files = failing_files or []

    def process(self, input_file: Path, output_file: Path) -> list[str]:

        if input_file.name in self.failing_files:
            raise RuntimeError("Simulated processing failure")

        source_code = input_file.read_text(encoding="utf-8")

        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_text(source_code, encoding="utf-8")

        return self.diagnostics.get(input_file.name, [])


def create_coordinator(file_processor):
    return MigrationCoordinator(
        directory_scanner=DirectoryScanner(),
        output_manager=OutputManager(),
        file_processor=file_processor,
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