
from pathlib import Path
from textwrap import dedent

import pytest

from langgraph_migration_agent.migration.file_processor import FileProcessor
from langgraph_migration_agent.migration.migration_contracts import (
    AnalysisOutcome,
    AnalysisResult,
    ExecutionStrategy,
)
from langgraph_migration_agent.migration.migration_result import MigrationResult
from langgraph_migration_agent.validation.syntax_validator import SyntaxValidator


class FakeMigrationEngine:

    def __init__(self, result: MigrationResult):
        self.result = result
        self.received_source = None

    def migrate(self, source_code: str, target_file: str = "<memory>") -> MigrationResult:
        self.received_source = source_code
        self.received_target_file = target_file
        return self.result


def file_result(code, diagnostics, outcome=AnalysisOutcome.NO_MIGRATION_REQUIRED):
    strategy = (
        ExecutionStrategy.DIRECT
        if outcome is AnalysisOutcome.MIGRATION_REQUIRED
        else None
    )
    return MigrationResult(
        code=code,
        diagnostics=diagnostics,
        analysis=AnalysisResult(outcome),
        strategy=strategy,
    )


def create_file_processor(engine):
    return FileProcessor(
        migration_engine=engine,
        syntax_validator=SyntaxValidator(),
    )


def test_file_processor_migrates_file(tmp_path: Path):
    """Verify that source code is migrated and written to the output file."""

    input_file = tmp_path / "input" / "agent.py"
    output_file = tmp_path / "output" / "agent.py"

    input_file.parent.mkdir(parents=True)

    source_code = dedent("""\
        from langgraph.prebuilt import create_react_agent

        agent = create_react_agent(model=model, tools=tools)
    """)

    migrated_code = dedent("""\
        from langchain.agents import create_agent

        agent = create_agent(model=model, tools=tools)
    """)

    input_file.write_text(source_code, encoding="utf-8")

    engine = FakeMigrationEngine(
        file_result(
            code=migrated_code,
            diagnostics=[],
            outcome=AnalysisOutcome.MIGRATION_REQUIRED,
        )
    )
    processor = create_file_processor(engine)

    processor.process(input_file, output_file)

    assert output_file.read_text(encoding="utf-8") == migrated_code
    assert engine.received_source == source_code


def test_file_processor_creates_nested_output_directories(tmp_path: Path):
    """Verify that parent directories are created for nested output files."""

    input_file = tmp_path / "input" / "agent.py"
    output_file = tmp_path / "output" / "agents" / "customer" / "agent.py"

    input_file.parent.mkdir(parents=True)
    input_file.write_text("print('hello')\n", encoding="utf-8")

    engine = FakeMigrationEngine(
        file_result(code="print('hello')\n", diagnostics=[])
    )
    processor = create_file_processor(engine)

    processor.process(input_file, output_file)

    assert output_file.exists()
    assert output_file.read_text(encoding="utf-8") == "print('hello')\n"


def test_file_processor_returns_migration_diagnostics(tmp_path: Path):
    """Verify that migration diagnostics are returned to the caller."""

    input_file = tmp_path / "input.py"
    output_file = tmp_path / "output.py"

    input_file.write_text("print('hello')\n", encoding="utf-8")

    expected_diagnostics = [
        "R001: Aliased create_react_agent import found. Manual review required."
    ]

    engine = FakeMigrationEngine(
        file_result(
            code="print('hello')\n",
            diagnostics=expected_diagnostics,
        )
    )
    processor = create_file_processor(engine)

    diagnostics = processor.process(input_file, output_file).diagnostics

    assert diagnostics == expected_diagnostics


def test_file_processor_does_not_modify_source_file(tmp_path: Path):
    """Verify that processing never modifies the original source file."""

    input_file = tmp_path / "input.py"
    output_file = tmp_path / "output.py"

    source_code = "print('original source')\n"
    input_file.write_text(source_code, encoding="utf-8")

    engine = FakeMigrationEngine(
        file_result(
            code="print('migrated source')\n",
            diagnostics=[],
        )
    )
    processor = create_file_processor(engine)

    processor.process(input_file, output_file)

    assert input_file.read_text(encoding="utf-8") == source_code


def test_file_processor_rejects_invalid_migrated_code(tmp_path: Path):
    """Verify that invalid migrated code raises a SyntaxError."""

    input_file = tmp_path / "input.py"
    output_file = tmp_path / "output.py"

    input_file.write_text("print('hello')\n", encoding="utf-8")

    engine = FakeMigrationEngine(
        file_result(
            code=dedent("""\
                def hello(
                    print("invalid")
            """),
            diagnostics=[],
        )
    )
    processor = create_file_processor(engine)

    with pytest.raises(SyntaxError, match="Syntax validation failed"):
        processor.process(input_file, output_file)


def test_file_processor_does_not_write_invalid_migrated_code(tmp_path: Path):
    """Verify that invalid migrated code is not written to the output file."""

    input_file = tmp_path / "input.py"
    output_file = tmp_path / "output.py"

    input_file.write_text("print('hello')\n", encoding="utf-8")

    engine = FakeMigrationEngine(
        file_result(
            code="def broken(\n",
            diagnostics=[],
        )
    )
    processor = create_file_processor(engine)

    with pytest.raises(SyntaxError):
        processor.process(input_file, output_file)

    assert not output_file.exists()
