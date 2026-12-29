"""Run a reviewed migration repeatedly and check that reruns change nothing."""

import difflib
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from langgraph_migration_agent.migration.migration_run_result import MigrationRunResult
from langgraph_migration_agent.reporting.migration_reporter import MigrationReporter


# Migrates input into the candidate and approved directories, including review.
MigrateOnce = Callable[[Path, Path, Path], MigrationRunResult]


@dataclass
class SmokeTestOutcome:
    passed: bool
    source_preserved: bool
    reports_verified: bool
    idempotent: bool
    # (from_run, to_run, diff, diff_path)
    diffs: list[tuple[int, int, str, Path]]
    summary_path: Path


def run_smoke_test(
    input_path: Path,
    output_root: Path,
    runs: int,
    strategy_name: str,
    migrate_once: MigrateOnce,
) -> SmokeTestOutcome:
    """Run ``runs`` migrations, each rerun taking the previous candidate as input."""
    source_before = _snapshot_python_files(input_path)
    output_root.mkdir(parents=True, exist_ok=False)

    run_records: list[dict[str, object]] = []
    report_issues_by_run: dict[int, list[str]] = {}
    idempotency_checks: list[dict[str, object]] = []
    diffs: list[tuple[int, int, str, Path]] = []
    run_input = input_path
    previous_result: MigrationRunResult | None = None

    for run_number in range(1, runs + 1):
        run_name = f"run-{run_number}"
        candidate_path = output_root / f"{run_name}-candidates"
        approved_path = output_root / f"{run_name}-approved"

        result = migrate_once(run_input, candidate_path, approved_path)
        if result.candidate_path is None:
            raise RuntimeError(f"Migration run {run_number} has no candidate output path.")
        report_issues = _report_issues(candidate_path, run_input, result)
        report_issues_by_run[run_number] = report_issues
        record = _run_record(
            run_number, run_input, candidate_path, approved_path, result, report_issues
        )

        if previous_result is not None:
            diff = _python_source_diff(
                run_input, candidate_path, f"run-{run_number - 1}", run_name
            )
            diff_path = output_root / f"run-{run_number - 1}-to-{run_number}.diff"
            diff_path.write_text(diff, encoding="utf-8")
            idempotency_checks.append({
                "from_run": run_number - 1,
                "to_run": run_number,
                "passed": not diff and not previous_result.errors and not result.errors,
                "diff_path": str(diff_path),
            })
            diffs.append((run_number - 1, run_number, diff, diff_path))
            record["diff_path"] = str(diff_path)

        run_records.append(record)
        previous_result = result
        run_input = candidate_path

    source_preserved = source_before == _snapshot_python_files(input_path)
    idempotent = all(check["passed"] for check in idempotency_checks)
    reports_verified = all(not issues for issues in report_issues_by_run.values())
    passed = source_preserved and idempotent and reports_verified

    summary = {
        "status": "passed" if passed else "failed",
        "source_path": str(input_path),
        "strategy": strategy_name,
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
    return SmokeTestOutcome(
        passed, source_preserved, reports_verified, idempotent, diffs, summary_path
    )


def _snapshot_python_files(input_path: Path) -> dict[str, str]:
    return {
        path.relative_to(input_path).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(input_path.rglob("*.py"))
    }


def _python_source_diff(
    before_path: Path, after_path: Path, before_label: str, after_label: str
) -> str:
    def sources(path: Path) -> dict[str, str]:
        return {
            file.relative_to(path).as_posix(): file.read_text(encoding="utf-8")
            for file in path.rglob("*.py")
        }

    first, second = sources(before_path), sources(after_path)
    chunks: list[str] = []
    for relative_path in sorted(first.keys() | second.keys()):
        before, after = first.get(relative_path), second.get(relative_path)
        if before == after:
            continue
        if before is None:
            chunks.append(f"Only in {after_label}: {relative_path}\n")
        elif after is None:
            chunks.append(f"Missing from {after_label}: {relative_path}\n")
        else:
            chunks.extend(
                difflib.unified_diff(
                    before.splitlines(keepends=True),
                    after.splitlines(keepends=True),
                    fromfile=f"{before_label}/{relative_path}",
                    tofile=f"{after_label}/{relative_path}",
                )
            )
    return "".join(chunks)


def _report_issues(
    candidate_path: Path, input_path: Path, result: MigrationRunResult
) -> list[str]:
    """Name the report fields that disagree with the run result."""
    report = json.loads(
        (candidate_path / "migration_report.json").read_text(encoding="utf-8")
    )
    expected = MigrationReporter().build(result, input_path, candidate_path).to_dict()
    return [key for key, value in expected.items() if report.get(key) != value]


def _run_record(
    run_number: int,
    input_path: Path,
    candidate_path: Path,
    approved_path: Path,
    result: MigrationRunResult,
    report_issues: list[str],
) -> dict[str, object]:
    return {
        "run_number": run_number,
        "input_path": str(input_path),
        "candidate_path": str(candidate_path),
        "approved_output_path": str(approved_path),
        "processed_count": len(result.processed_files),
        "approved_files": [path.as_posix() for path in result.approved_files],
        "rejected_files": [path.as_posix() for path in result.rejected_files],
        "errors": {path.as_posix(): error for path, error in result.errors.items()},
        "report_path": str(candidate_path / "migration_report.json"),
        "report_issues": report_issues,
    }
