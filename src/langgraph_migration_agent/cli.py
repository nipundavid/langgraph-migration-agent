"""Command-line interface for the LangGraph migration agent."""

import logging
from pathlib import Path

import typer

from langgraph_migration_agent.config import load_settings

from langgraph_migration_agent.migration.diff_generator import DiffGenerator
from langgraph_migration_agent.migration.directory_scanner import DirectoryScanner
from langgraph_migration_agent.migration.file_processor import FileProcessor
from langgraph_migration_agent.migration.migration_coordinator import MigrationCoordinator
from langgraph_migration_agent.migration.migration_engine import MigrationEngine
from langgraph_migration_agent.migration.output_manager import OutputManager
from langgraph_migration_agent.reporting.migration_reporter import MigrationReporter
from langgraph_migration_agent.reviewing.approved_output_manager import ApprovedOutputManager
from langgraph_migration_agent.reviewing.human_reviewer import HumanReviewer
from langgraph_migration_agent.validation.syntax_validator import SyntaxValidator

app = typer.Typer(
    name="langgraph-migrate",
    help="Migrate Python projects from pre-v1 LangGraph APIs to LangGraph v1.",
    no_args_is_help=True,
    invoke_without_command=False,
)


def build_coordinator() -> MigrationCoordinator:
    """Construct the application dependencies in one place."""
    settings = load_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level),
        format="%(levelname)s %(name)s: %(message)s",
    )
    migration_engine = MigrationEngine(settings=settings)
    syntax_validator = SyntaxValidator()

    return MigrationCoordinator(
        directory_scanner=DirectoryScanner(),
        output_manager=OutputManager(),
        file_processor=FileProcessor(migration_engine, syntax_validator),
        diff_generator=DiffGenerator(),
        human_reviewer=HumanReviewer(),
        approved_output_manager=ApprovedOutputManager(),
        migration_reporter=MigrationReporter(),
    )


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
) -> None:
    """Migrate a project, review each candidate file, and write approved files."""
    if not input_path.is_dir():
        typer.secho("Input path must be a directory.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)

    try:
        coordinator = build_coordinator()
        result = coordinator.migrate(
            input_path=input_path,
            output_path=output_path,
            approved_output_path=approved_output_path,
        )
        if result.status == "pending_review":
            decisions = {}
            for file_path, diff in result.pending_reviews.items():
                typer.echo(f"\nReviewing: {file_path}")
                typer.echo(diff or "No changes detected.")
                while True:
                    answer = typer.prompt("Approve this file? [y/n]").strip().lower()
                    if answer in {"y", "yes"}:
                        decisions[file_path] = True
                        break
                    if answer in {"n", "no"}:
                        decisions[file_path] = False
                        break
                    typer.echo("Invalid input. Please enter y or n.")
            result = coordinator.resume(result.candidate_path, decisions)
    except (RuntimeError, ValueError, OSError) as exc:
        typer.secho(f"Migration failed: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    typer.echo("\nMigration completed.")
    typer.echo(f"Processed: {len(result.processed_files)}")
    typer.echo(f"Approved:  {len(result.approved_files)}")
    typer.echo(f"Rejected:  {len(result.rejected_files)}")
    typer.echo(f"Failed:    {len(result.errors)}")
    typer.echo(f"Manual review required: {len(result.manual_review)}")

@app.callback()
def main():
    """LangGraph migration CLI."""
    pass


if __name__ == "__main__":
    app()
