"""LangGraph workflow for the migration: scan, migrate, diff, review, approve, report.

scan -> process_file (one task per file) -> prepare_review -> human_review
-> approve -> report

The graph only orchestrates. The migration work stays in the existing classes.
Approved files are copied to the approved folder, then a report is written to
the candidate folder.

Log messages carry file names and counts only, never source code or diffs.
"""

import logging
import operator
from pathlib import Path
from typing import TypedDict, Annotated

from langgraph.graph import StateGraph, START, END
from langgraph.types import Send, interrupt
from langgraph.graph.state import CompiledStateGraph
from langgraph.checkpoint.memory import InMemorySaver

from langgraph_migration_agent.migration.diff_generator import DiffGenerator
from langgraph_migration_agent.migration.directory_scanner import DirectoryScanner
from langgraph_migration_agent.migration.file_processor import FileProcessor
from langgraph_migration_agent.migration.migration_contracts import ExecutionStrategy
from langgraph_migration_agent.migration.migration_engine import MigrationEngine
from langgraph_migration_agent.migration.output_manager import OutputManager
from langgraph_migration_agent.validation.syntax_validator import SyntaxValidator
from langgraph_migration_agent.reviewing.approved_output_manager import ApprovedOutputManager
from langgraph_migration_agent.reviewing.human_reviewer import HumanReviewer
from langgraph_migration_agent.migration.migration_run_result import MigrationRunResult
from langgraph_migration_agent.reporting.migration_reporter import MigrationReporter

logger = logging.getLogger(__name__)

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
    # Written once by ``prepare_review``, so no reducer is needed.
    diffs: dict[str, str]
    # True means approved, False rejected. Written once by ``human_review``.
    decisions: dict[str, bool]
    # Given by the caller. Approved files are copied here.
    approved_output_path: str

class DispatchFilesData(TypedDict):
    """Data passed to the process_file function."""
    input_path: str
    output_path: str
    name: str

class ScanUpdate(TypedDict):
    """What ``scan`` adds to the state."""

    files: list[str]

class PreviewUpdate(TypedDict):
    """What ``prepare_review`` adds to the state."""

    diffs: dict[str, str]


class FileUpdate(TypedDict, total=False):
    """What ``process_file`` adds to the state.

    Every key is optional: a failed file returns only ``errors``; a successful
    one returns ``processed``, plus ``manual_review`` if it was flagged.
    """

    processed: list[str]
    errors: dict[str, str]
    manual_review: dict[str, list[str]]

class ReviewUpdate(TypedDict):
    """What ``human_review`` adds to the state."""

    decisions: dict[str, bool]

def scan(state: MigrationState) -> ScanUpdate:
    """Create a fresh output folder and list the project's Python files."""
    input_path = Path(state["input_path"])
    approved_output_path = Path(state["approved_output_path"])
    # Refuse overlapping folders before anything is created: approved files must
    # never be written over the source. ``resolve`` catches "a/../a" and relative paths.
    input_path, approved_output_path = input_path.resolve(), approved_output_path.resolve()
    if (input_path == approved_output_path
            or input_path.is_relative_to(approved_output_path)
            or approved_output_path.is_relative_to(input_path)):
        raise ValueError("Approved output must be separate from the input path.")

    OutputManager().prepare(input_path, Path(state["output_path"]))
    files = DirectoryScanner().scan(input_path)
    logger.info("Found %d Python file(s)", len(files))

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
        # Only the error type is logged, because messages can quote source code.
        logger.warning("Failed to migrate %s (%s)", name, type(exc).__name__)
        return {"errors": {name: f"{type(exc).__name__}: {exc}"}}

    update: FileUpdate = {"processed": [name]}
    # Only flagged files appear, as in MigrationCoordinator.
    if outcome.diagnostics:
        update["manual_review"] = {name: outcome.diagnostics}
        logger.warning("%s needs manual review", name)
    logger.info("Processed %s", name)
    return update

def dispatch_files(state: MigrationState) -> list[Send] | str:
    """Start one ``process_file`` task for each file found by ``scan``."""
    # With no tasks the run would end here, without a report. Go straight on instead.
    if not state["files"]:
        return "prepare_review"
    return [
        Send("process_file", {
            "input_path": state["input_path"],
            "output_path": state["output_path"],
            "name": name,
        })
        for name in state["files"]
    ]

def prepare_review(state: MigrationState) -> PreviewUpdate:
    """Create a diff for each migrated file, ready for human review."""
    input_path = Path(state["input_path"])
    output_path = Path(state["output_path"])
    diff_generator = DiffGenerator()

    diffs: dict[str, str] = {}
    # Failed files have no migrated copy, so loop over ``processed`` only.
    for name in state["processed"]:
        diffs[name] = diff_generator.generate(
            original_code=(input_path / name).read_text(encoding="utf-8"),
            migrated_code=(output_path / name).read_text(encoding="utf-8"),
            original_path=Path(name),
            migrated_path=Path(name),
        )
    logger.info("Prepared %d diff(s) for review", len(diffs))
    return {"diffs": diffs}

def human_review(state: MigrationState) -> ReviewUpdate:
    """Pause for a human to approve or reject each migrated file, one at a time.

    Resume once per file with ``True`` or ``False``.
    """
    decisions: dict[str, bool] = {}
    for name, diff in state["diffs"].items():
        # Data only: the caller decides how to word the question.
        payload = {"file": name, "diff": diff}
        decision = interrupt(payload)
        # Ask again for anything but a real bool. Raising would leave the run
        # stuck, and a string such as "n" would count as approval.
        while not isinstance(decision, bool):
            decision = interrupt(payload)
        decisions[name] = decision
    # Logged after the loop: code before a pause runs again on every resume.
    approved = sum(decisions.values())
    logger.info("Review finished: %d approved, %d rejected", approved, len(decisions) - approved)
    return {"decisions": decisions}

def approve(state: MigrationState) -> None:
    """Copy the approved files from the candidate folder to the approved folder."""
    reviewer = HumanReviewer()
    # The manager expects decision objects, not a dictionary. The diff is not needed here.
    decisions = [
        reviewer.review_file(Path(name), "", approved)
        for name, approved in state["decisions"].items()
    ]
    # Copies only approved files, and refuses a folder that already has files in it.
    ApprovedOutputManager().create(
        Path(state["output_path"]),
        Path(state["approved_output_path"]),
        decisions,
    )
    logger.info("Approved output ready: %d file(s)", sum(state["decisions"].values()))

def report(state: MigrationState) -> None:
    """Write migration_report.json into the candidate folder."""
    decisions = state["decisions"]

    # Put what the graph already knows into the shape the reporter expects.
    result = MigrationRunResult(
        processed_files=state["processed"],
        manual_review=state["manual_review"],
        errors=state["errors"],
        approved_files=[name for name, approved in decisions.items() if approved],
        rejected_files=[name for name, approved in decisions.items() if not approved],
    )

    output_path = Path(state["output_path"])
    reporter = MigrationReporter()
    migration_report = reporter.build(result, Path(state["input_path"]), output_path)
    reporter.write(migration_report, output_path)
    logger.info("Report written")

def create_migration_graph() -> CompiledStateGraph:
    """Build and compile the workflow. Each call has its own checkpoint memory."""
    builder = StateGraph(MigrationState)

    builder.add_node("scan", scan)
    builder.add_node("process_file", process_file)
    builder.add_node("prepare_review", prepare_review)
    builder.add_node("human_review", human_review)
    builder.add_node("approve", approve)
    builder.add_node("report", report)

    builder.add_edge(START, "scan")
    builder.add_conditional_edges(
        source="scan",
        path=dispatch_files,
        path_map=["process_file", "prepare_review"],
    )
    builder.add_edge("process_file", "prepare_review")
    builder.add_edge("prepare_review", "human_review")
    builder.add_edge("human_review", "approve")
    builder.add_edge("approve", "report")
    builder.add_edge("report", END)

    # Needed to pause for review. In memory only, so a paused run is lost on exit;
    # every invoke must pass a thread_id.
    graph = builder.compile(checkpointer=InMemorySaver())

    return graph
