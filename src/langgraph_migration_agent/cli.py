"""Command-line interface for the LangGraph migration agent."""

import difflib
import hashlib
import json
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
from langgraph_migration_agent.reviewing.human_reviewer import HumanReviewer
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
        human_reviewer=HumanReviewer(),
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


def _snapshot_python_files(input_path: Path) -> dict[str, str]:
    return {
        path.relative_to(input_path).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(input_path.rglob("*.py"))
    }


def _python_source_diff(first_path: Path, rerun_path: Path) -> str:
    def sources(path: Path) -> dict[str, str]:
        return {
            file.relative_to(path).as_posix(): file.read_text(encoding="utf-8")
            for file in path.rglob("*.py")
        }

    first, rerun = sources(first_path), sources(rerun_path)
    chunks: list[str] = []
    for relative_path in sorted(first.keys() | rerun.keys()):
        before, after = first.get(relative_path), rerun.get(relative_path)
        if before == after:
            continue
        if before is None:
            chunks.append(f"Only in idempotency rerun: {relative_path}\n")
        elif after is None:
            chunks.append(f"Missing from idempotency rerun: {relative_path}\n")
        else:
            chunks.extend(
                difflib.unified_diff(
                    before.splitlines(keepends=True),
                    after.splitlines(keepends=True),
                    fromfile=f"first-run/{relative_path}",
                    tofile=f"idempotency-rerun/{relative_path}",
                )
            )
    return "".join(chunks)


def _report_issues(
    candidate_path: Path,
    input_path: Path,
    result: MigrationRunResult,
) -> list[str]:
    report_path = candidate_path / "migration_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    expected = {
        "input_path": str(input_path),
        "output_path": str(candidate_path),
        "processed_files": [path.as_posix() for path in result.processed_files],
        "manual_review": {
            path.as_posix(): diagnostics
            for path, diagnostics in result.manual_review.items()
        },
        "errors": {
            path.as_posix(): error for path, error in result.errors.items()
        },
        "approved_files": [path.as_posix() for path in result.approved_files],
        "rejected_files": [path.as_posix() for path in result.rejected_files],
        "provider_records": {
            path.as_posix(): record
            for path, record in result.provider_records.items()
        },
        "total_files": len(result.processed_files) + len(result.errors),
        "processed_count": len(result.processed_files),
        "manual_review_count": len(result.manual_review),
        "failed_count": len(result.errors),
        "approved_count": len(result.approved_files),
        "rejected_count": len(result.rejected_files),
        "status": (
            "completed_with_issues"
            if result.manual_review or result.errors
            else "completed"
        ),
    }
    return [
        key for key, value in expected.items()
        if report.get(key) != value
    ]


def _smoke_run_summary(
    run_number: int,
    input_path: Path,
    candidate_path: Path,
    approved_path: Path,
    result: MigrationRunResult,
    report_issues: list[str],
    diff_path: Path | None = None,
) -> dict[str, object]:
    summary: dict[str, object] = {
        "run_number": run_number,
        "input_path": str(input_path),
        "candidate_path": str(candidate_path),
        "approved_output_path": str(approved_path),
        "processed_count": len(result.processed_files),
        "approved_files": [path.as_posix() for path in result.approved_files],
        "rejected_files": [path.as_posix() for path in result.rejected_files],
        "errors": {
            path.as_posix(): error for path, error in result.errors.items()
        },
        "report_path": str(candidate_path / "migration_report.json"),
        "report_issues": report_issues,
    }
    if diff_path is not None:
        summary["diff_path"] = str(diff_path)
    return summary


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
    if not input_path.is_dir():
        typer.secho("Input path must be a directory.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)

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

    try:
        effective_strategy = strategy or load_settings().strategy
        typer.echo(f"Migration strategy: {effective_strategy.value}")
        source_before = _snapshot_python_files(input_path)
        output_root.mkdir(parents=True, exist_ok=False)

        first_candidate = output_root / "first-run-candidates"
        first_approved = output_root / "first-run-approved"
        first_coordinator = build_coordinator(strategy)
        first_result = first_coordinator.migrate(
            input_path,
            output_path=first_candidate,
            approved_output_path=first_approved,
        )
        first_result = _review_pending(first_coordinator, first_result)
        _print_run_summary(first_result)
        if first_result.candidate_path is None:
            raise RuntimeError("First migration run has no candidate output path.")
        first_report_issues = _report_issues(
            first_candidate,
            input_path,
            first_result,
        )
        run_results = [first_result]
        run_records = [
            _smoke_run_summary(
                1,
                input_path,
                first_candidate,
                first_approved,
                first_result,
                first_report_issues,
            )
        ]
        report_issues_by_run = {1: first_report_issues}
        idempotency_checks = []
        diffs_to_print = []
        previous_candidate = first_candidate

        for run_number in range(2, runs + 1):
            run_input = previous_candidate
            run_name = (
                "idempotency-rerun"
                if run_number == 2
                else f"idempotency-rerun-{run_number}"
            )
            candidate_path = output_root / f"{run_name}-candidates"
            approved_path = output_root / f"{run_name}-approved"
            coordinator = build_coordinator(strategy)
            result = coordinator.migrate(
                run_input,
                output_path=candidate_path,
                approved_output_path=approved_path,
            )
            result = _review_pending(coordinator, result)
            _print_run_summary(result)
            if result.candidate_path is None:
                raise RuntimeError(
                    f"Migration run {run_number} has no candidate output path."
                )

            report_issues = _report_issues(
                candidate_path,
                run_input,
                result,
            )
            diff = _python_source_diff(previous_candidate, candidate_path)
            diff_path = output_root / (
                "idempotency.diff"
                if run_number == 2
                else f"{run_name}.diff"
            )
            diff_path.write_text(diff, encoding="utf-8")
            check_passed = (
                not diff
                and not run_results[-1].errors
                and not result.errors
            )
            idempotency_checks.append(
                {
                    "from_run": run_number - 1,
                    "to_run": run_number,
                    "passed": check_passed,
                    "diff_path": str(diff_path),
                }
            )
            diffs_to_print.append((run_number - 1, run_number, diff, diff_path))
            report_issues_by_run[run_number] = report_issues
            run_records.append(
                _smoke_run_summary(
                    run_number,
                    run_input,
                    candidate_path,
                    approved_path,
                    result,
                    report_issues,
                    diff_path,
                )
            )
            run_results.append(result)
            previous_candidate = candidate_path

        source_preserved = source_before == _snapshot_python_files(input_path)
        idempotent = all(check["passed"] for check in idempotency_checks)
        reports_verified = all(not issues for issues in report_issues_by_run.values())
        passed = source_preserved and idempotent and reports_verified

        summary = {
            "status": "passed" if passed else "failed",
            "source_path": str(input_path),
            "strategy": effective_strategy.value,
            "run_count": runs,
            "source_python_files_preserved": source_preserved,
            "reports_verified": reports_verified,
            "idempotent": idempotent,
            "report_issues": report_issues_by_run,
            "runs": run_records,
            "idempotency_checks": idempotency_checks,
        }
        summary_path = output_root / "summary.json"
        summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    except (RuntimeError, ValueError, OSError) as exc:
        typer.secho(f"Smoke test failed: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    for from_run, to_run, diff, diff_path in diffs_to_print:
        typer.echo(f"\nIdempotency diff (run {from_run} -> run {to_run}):")
        typer.echo(diff if diff else "No Python source differences.")
        typer.echo(f"Diff: {diff_path}")
    typer.echo(f"Source preservation: {'PASS' if source_preserved else 'FAIL'}")
    typer.echo(f"Report verification: {'PASS' if reports_verified else 'FAIL'}")
    typer.echo(f"Idempotency: {'PASS' if idempotent else 'FAIL'}")
    typer.echo(f"Smoke test status: {'PASS' if passed else 'FAIL'}")
    typer.echo(f"Summary: {summary_path}")
    if not passed:
        raise typer.Exit(code=1)

@app.callback()
def main():
    """LangGraph migration CLI."""
    pass


if __name__ == "__main__":
    app()
