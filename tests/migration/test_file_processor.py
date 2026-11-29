
from pathlib import Path
from textwrap import dedent

from langgraph_migration_agent.migration.file_processor import FileProcessor
from langgraph_migration_agent.migration.migration_result import MigrationResult


class FakeMigrationEngine:

    def __init__(self, result: MigrationResult):
        # Store the result that the fake engine will return.
        self.result = result

        # Track whether the migration engine was invoked.
        self.received_source = None

    def migrate(self, source_code: str) -> MigrationResult:
        # Capture the source code received from FileProcessor.
        self.received_source = source_code

        return self.result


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
        MigrationResult(code=migrated_code, diagnostics=[])
    )
    processor = FileProcessor(engine)

    diagnostics = processor.process(input_file, output_file)

    assert output_file.exists()
    assert output_file.read_text(encoding="utf-8") == migrated_code
    assert engine.received_source == source_code
    assert diagnostics == []


def test_file_processor_creates_nested_output_directories(tmp_path: Path):
    """Verify that parent directories are created for nested output files."""

    input_file = tmp_path / "input" / "agent.py"
    output_file = tmp_path / "output" / "agents" / "customer" / "agent.py"

    input_file.parent.mkdir(parents=True)
    input_file.write_text("print('hello')\n", encoding="utf-8")

    engine = FakeMigrationEngine(
        MigrationResult(code="print('hello')\n", diagnostics=[])
    )
    processor = FileProcessor(engine)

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
        MigrationResult(
            code="print('hello')\n",
            diagnostics=expected_diagnostics,
        )
    )
    processor = FileProcessor(engine)

    diagnostics = processor.process(input_file, output_file)

    assert diagnostics == expected_diagnostics


def test_file_processor_does_not_modify_source_file(tmp_path: Path):
    """Verify that processing never modifies the original source file."""

    input_file = tmp_path / "input.py"
    output_file = tmp_path / "output.py"

    source_code = "print('original source')\n"
    input_file.write_text(source_code, encoding="utf-8")

    engine = FakeMigrationEngine(
        MigrationResult(
            code="print('migrated source')\n",
            diagnostics=[],
        )
    )
    processor = FileProcessor(engine)

    processor.process(input_file, output_file)

    assert input_file.read_text(encoding="utf-8") == source_code
    assert output_file.read_text(encoding="utf-8") == "print('migrated source')\n"
