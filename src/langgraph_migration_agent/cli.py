"""Command-line interface for the LangGraph migration agent."""

import logging
from pathlib import Path
from uuid import uuid4

import typer

from langgraph_migration_agent.config import load_settings

from langgraph_migration_agent.migration.diff_generator import DiffGenerator
from langgraph_migration_agent.migration.directory_scanner import DirectoryScanner
from langgraph_migration_agent.migration.file_processor import FileProcessor
from langgraph_migration_agent.migration.migration_coordinator import MigrationCoordinator
from langgraph_migration_agent.migration.migration_contracts import ExecutionStrategy
from langgraph_migration_agent.migration.migration_engine import MigrationEngine
from langgraph_migration_agent.migration.migration_run_result import MigrationRunResult
from langgraph_migration_agent.migration.output_manager import OutputManager
from langgraph_migration_agent.reporting.migration_reporter import MigrationReporter
from langgraph_migration_agent.reviewing.approved_output_manager import ApprovedOutputManager
from langgraph_migration_agent.smoke_test import run_smoke_test
from langgraph_migration_agent.validation.syntax_validator import SyntaxValidator

app = typer.Typer(
    name="langgraph-migrate",
    help="Migrate Python projects from pre-v1 LangGraph APIs to LangGraph v1.",
    no_args_is_help=True,
    invoke_without_command=False,
)


def build_coordinator(
    strategy: ExecutionStrategy | None = None,
) -> MigrationCoordinator:
    """Construct the application dependencies in one place."""
    settings = load_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level),
        format="%(levelname)s %(name)s: %(message)s",
    )
    migration_engine = MigrationEngine(settings=settings, strategy=strategy)
    syntax_validator = SyntaxValidator()

    return MigrationCoordinator(
        directory_scanner=DirectoryScanner(),
        output_manager=OutputManager(),
        file_processor=FileProcessor(migration_engine, syntax_validator),
        diff_generator=DiffGenerator(),
        approved_output_manager=ApprovedOutputManager(),
        migration_reporter=MigrationReporter(),
    )


def _review_pending(
    coordinator: MigrationCoordinator,
    result: MigrationRunResult,
) -> MigrationRunResult:
    if result.status != "pending_review":
        return result
    if result.candidate_path is None:
        raise RuntimeError("Pending migration review has no candidate output path.")

    decisions = {}
    for file_path, diff in result.pending_reviews.items():
        typer.echo(f"\nReviewing: {file_path}")
        typer.echo(diff or "No changes detected.")
        _print_risk_flags(result.provider_records.get(file_path, {}).get("risk_flags", ()))
        while True:
            answer = typer.prompt("Approve this file? [y/n]").strip().lower()
            if answer in {"y", "yes"}:
                decisions[file_path] = True
                break
            if answer in {"n", "no"}:
                decisions[file_path] = False
                break
            typer.echo("Invalid input. Please enter y or n.")
    return coordinator.resume(result.candidate_path, decisions)


def _print_risk_flags(risk_flags) -> None:
    if not risk_flags:
        return
    typer.echo("Model-reported risks (not verified):")
    for flag in risk_flags:
        # Model output is untrusted: one line each, no terminal control characters.
        printable = "".join(c for c in " ".join(flag.split()) if c.isprintable())
        typer.echo(f"  - {printable}")


def _print_run_summary(result: MigrationRunResult) -> None:
    typer.echo("\nMigration completed.")
    typer.echo(f"Processed: {len(result.processed_files)}")
    typer.echo(f"Approved:  {len(result.approved_files)}")
    typer.echo(f"Rejected:  {len(result.rejected_files)}")
    typer.echo(f"Failed:    {len(result.errors)}")
    typer.echo(f"Manual review required: {len(result.manual_review)}")


@app.command()
def migrate(
    input_path: Path = typer.Argument(
        ...,
        exists=True,
        file_okay=False,
        dir_okay=True,
        readable=True,
        resolve_path=True,
        help="Path to the Python project to migrate.",
    ),
    output_path: Path | None = typer.Option(
        None, "--output", "-o",
        help="Candidate migration output directory.",
    ),
    approved_output_path: Path | None = typer.Option(
        None, "--approved-output",
        help="Directory for files approved during human review.",
    ),
    strategy: ExecutionStrategy | None = typer.Option(
        None,
        "--strategy",
        help="Override the configured strategy for this migration.",
    ),
) -> None:
    """Migrate a project, review each candidate file, and write approved files."""
    try:
        effective_strategy = strategy or load_settings().strategy
        typer.echo(f"Migration strategy: {effective_strategy.value}")
        coordinator = build_coordinator(strategy)
        result = coordinator.migrate(
            input_path=input_path,
            output_path=output_path,
            approved_output_path=approved_output_path,
        )
        result = _review_pending(coordinator, result)
    except (RuntimeError, ValueError, OSError) as exc:
        typer.secho(f"Migration failed: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    _print_run_summary(result)


@app.command("smoke-test")
def smoke_test(
    input_path: Path = typer.Argument(
        ...,
        exists=True,
        file_okay=False,
        dir_okay=True,
        readable=True,
        resolve_path=True,
        help="Path to the Python project to smoke-test.",
    ),
    output_root: Path | None = typer.Option(
        None,
        "--output-root",
        help="New directory for all migration runs, reports, and idempotency diffs.",
    ),
    runs: int = typer.Option(
        2,
        "--runs",
        min=2,
        help="Total migration runs, including the initial run (minimum 2).",
    ),
    strategy: ExecutionStrategy | None = typer.Option(
        None,
        "--strategy",
        help="Override the configured strategy for every migration run.",
    ),
) -> None:
    """Run a reviewed migration repeatedly and report Python source differences."""
    input_path = input_path.resolve()
    if output_root is None:
        output_root = input_path.parent / (
            f"{input_path.name}_smoke_test_{uuid4().hex[:8]}"
        )
    output_root = output_root.expanduser().resolve()
    if (
        output_root == input_path
        or output_root.is_relative_to(input_path)
        or input_path.is_relative_to(output_root)
    ):
        typer.secho("Smoke-test output must be separate from the input project.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    if output_root.exists():
        typer.secho(
            f"Smoke-test output already exists: {output_root}. Choose a new output root.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=2)

    def migrate_once(source: Path, candidate: Path, approved: Path) -> MigrationRunResult:
        coordinator = build_coordinator(strategy)
        result = coordinator.migrate(
            source, output_path=candidate, approved_output_path=approved
        )
        result = _review_pending(coordinator, result)
        _print_run_summary(result)
        return result

    try:
        effective_strategy = strategy or load_settings().strategy
        typer.echo(f"Migration strategy: {effective_strategy.value}")
        outcome = run_smoke_test(
            input_path, output_root, runs, effective_strategy.value, migrate_once
        )
    except (RuntimeError, ValueError, OSError) as exc:
        typer.secho(f"Smoke test failed: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    for from_run, to_run, diff, diff_path in outcome.diffs:
        typer.echo(f"\nIdempotency diff (run {from_run} -> run {to_run}):")
        typer.echo(diff if diff else "No Python source differences.")
        typer.echo(f"Diff: {diff_path}")
    typer.echo(f"Source preservation: {'PASS' if outcome.source_preserved else 'FAIL'}")
    typer.echo(f"Report verification: {'PASS' if outcome.reports_verified else 'FAIL'}")
    typer.echo(f"Idempotency: {'PASS' if outcome.idempotent else 'FAIL'}")
    typer.echo(f"Smoke test status: {'PASS' if outcome.passed else 'FAIL'}")
    typer.echo(f"Summary: {outcome.summary_path}")
    if not outcome.passed:
        raise typer.Exit(code=1)


@app.callback()
def main():
    """LangGraph migration CLI."""
    pass


if __name__ == "__main__":
    app()
