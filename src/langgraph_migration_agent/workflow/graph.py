from pathlib import Path
from typing import TypedDict

from langgraph.graph import StateGraph, START, END
from langgraph.graph.state import CompiledStateGraph

from langgraph_migration_agent.migration.directory_scanner import DirectoryScanner
from langgraph_migration_agent.migration.file_processor import FileProcessor
from langgraph_migration_agent.migration.migration_contracts import ExecutionStrategy
from langgraph_migration_agent.migration.migration_engine import MigrationEngine
from langgraph_migration_agent.migration.output_manager import OutputManager
from langgraph_migration_agent.validation.syntax_validator import SyntaxValidator

class MigrationState(TypedDict):
    input_path: str
    output_path: str
    files: list[str]
    processed: list[str]
    errors: dict[str, str]


def scan(state: MigrationState) -> dict:
    input_path = Path(state["input_path"])

    OutputManager().prepare(input_path, Path(state["output_path"]))
    files = DirectoryScanner().scan(input_path)

    return {"files": [path.as_posix() for path in files]}

def process_files(state: MigrationState) -> dict:
    input_path = Path(state["input_path"])
    output_path = Path(state["output_path"])
    file_processor = FileProcessor(
        MigrationEngine(strategy=ExecutionStrategy.DIRECT),
        SyntaxValidator(),
    )

    processed: list[str] = []
    errors: dict[str, str] = {}
    for name in state["files"]:
        try:
            file_processor.process(input_path / name, output_path / name)
            processed.append(name)
        except Exception as exc:
            errors[name] = f"{type(exc).__name__}: {exc}"

    return {"processed": processed, "errors": errors}


def create_migration_graph() -> CompiledStateGraph:
    builder = StateGraph(MigrationState)

    builder.add_node("scan", scan)
    builder.add_node("process_files", process_files)

    builder.add_edge(START, "scan")
    builder.add_edge("scan", "process_files")
    builder.add_edge("process_files", END)

    return builder.compile()
