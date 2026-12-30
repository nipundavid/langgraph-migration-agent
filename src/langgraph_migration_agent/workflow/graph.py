"""LangGraph workflow for the migration: scan, then one task per file.

The graph only orchestrates. The migration work stays in the existing classes.
Review and approval are not part of the graph yet.
"""

import operator
from pathlib import Path
from typing import TypedDict, Annotated

from langgraph.graph import StateGraph, START, END
from langgraph.types import Send
from langgraph.graph.state import CompiledStateGraph

from langgraph_migration_agent.migration.directory_scanner import DirectoryScanner
from langgraph_migration_agent.migration.file_processor import FileProcessor
from langgraph_migration_agent.migration.migration_contracts import ExecutionStrategy
from langgraph_migration_agent.migration.migration_engine import MigrationEngine
from langgraph_migration_agent.migration.output_manager import OutputManager
from langgraph_migration_agent.validation.syntax_validator import SyntaxValidator

class MigrationState(TypedDict):
    """Data shared by the whole run. Paths are kept as plain strings."""

    input_path: str
    output_path: str
    files: list[str]
    # Parallel tasks write these three, so each needs a reducer to combine results.
    processed: Annotated[list[str], operator.add]
    errors: Annotated[dict[str, str], operator.or_]
    # Warnings for a person to act on. A file can be processed and still be here.
    manual_review: Annotated[dict[str, list[str]], operator.or_]

class DispatchFilesData(TypedDict):
    """Data passed to the process_file function."""
    input_path: str
    output_path: str
    name: str

class ScanUpdate(TypedDict):
    """What ``scan`` adds to the state."""

    files: list[str]


class FileUpdate(TypedDict, total=False):
    """What ``process_file`` adds to the state.

    Every key is optional: a failed file returns only ``errors``; a successful
    one returns ``processed``, plus ``manual_review`` if it was flagged.
    """

    processed: list[str]
    errors: dict[str, str]
    manual_review: dict[str, list[str]]


def scan(state: MigrationState) -> ScanUpdate:
    """Create a fresh output folder and list the project's Python files."""
    input_path = Path(state["input_path"])

    OutputManager().prepare(input_path, Path(state["output_path"]))
    files = DirectoryScanner().scan(input_path)

    return {"files": [path.as_posix() for path in files]}

def process_file(task: DispatchFilesData) -> FileUpdate:
    """Migrate one file. ``task`` is the package built by ``dispatch_files``."""
    input_path = Path(task["input_path"])
    output_path = Path(task["output_path"])
    name = task["name"]

    file_processor = FileProcessor(
        # DIRECT: deterministic rules only, no LLM calls.
        MigrationEngine(strategy=ExecutionStrategy.DIRECT),
        SyntaxValidator(),
    )
    try:
        outcome = file_processor.process(input_path / name, output_path / name)
    except Exception as exc:
        # Return instead of raising: a raise would stop the whole run.
        return {"errors": {name: f"{type(exc).__name__}: {exc}"}}

    update: FileUpdate = {"processed": [name]}
    # Only flagged files appear, as in MigrationCoordinator.
    if outcome.diagnostics:
        update["manual_review"] = {name: outcome.diagnostics}
    return update

def dispatch_files(state: MigrationState):
    """Start one ``process_file`` task for each file found by ``scan``."""
    return [
        Send("process_file", {
            "input_path": state["input_path"],
            "output_path": state["output_path"],
            "name": name,
        })
        for name in state["files"]
    ]

def create_migration_graph() -> CompiledStateGraph:
    builder = StateGraph(MigrationState)

    builder.add_node("scan", scan)
    builder.add_node("process_file", process_file)

    builder.add_edge(START, "scan")
    builder.add_conditional_edges(
        source="scan",
        path=dispatch_files,
        path_map=["process_file"],
    )
    builder.add_edge("process_file", END)

    graph = builder.compile()

    return graph
