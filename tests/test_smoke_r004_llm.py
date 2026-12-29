"""Three-run smoke coverage for LLM-assisted R004, with a fake provider (Issue #11).

Each rerun takes the previous candidate as input, so these check that migrating
again changes nothing. They say nothing about how consistently a model answers.
"""

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from langgraph_migration_agent.cli import app
from langgraph_migration_agent.migration import migration_engine
from langgraph_migration_agent.migration.directory_scanner import DirectoryScanner
from migration.test_llm_integration import MockProvider, proposal_for


FIXTURE = Path(__file__).parent / "fixtures" / "sample_langgraph_project"
HOOK_FILE = "pre_model_hook_agent.py"
# The fixture's two hooks that are eligible for a proposal.
ELIGIBLE = (HOOK_FILE, "hooks/existing_middleware_agent.py")


class FailingProvider(MockProvider):
    def propose(self, *, instructions, context):
        self.calls += 1
        raise RuntimeError("private provider detail")


@pytest.fixture
def project(tmp_path, monkeypatch):
    # Keep the repository's YAML and .env out of the run.
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "project"
    shutil.copytree(FIXTURE, path, ignore=shutil.ignore_patterns("__pycache__", ".venv"))
    return path


class PerFileProvider(MockProvider):
    """Answer with the proposal that matches the file being migrated."""

    def propose(self, *, instructions, context):
        self.response = self.responses[context["target_file"]]
        return super().propose(instructions=instructions, context=context)


def accepting_provider(project):
    provider = PerFileProvider("")
    # The engine identifies a target by file name only.
    provider.responses = {
        Path(name).name: proposal_for(
            (project / name).read_text(encoding="utf-8"), target_file=Path(name).name
        )
        for name in ELIGIBLE
    }
    return provider


def smoke(monkeypatch, project, provider, reject=()):
    """Run three reviewed migrations and return exit code, summary and reports."""
    monkeypatch.setattr(migration_engine, "configured_provider", lambda settings: provider)
    # Answers must follow the order in which the CLI asks, which is scan order.
    files = [p.as_posix() for p in DirectoryScanner().scan(project)]
    # One answer per reviewable file per run; files that fail are never reviewed.
    answers = []
    for path in files:
        if path != "broken.py":
            answers.append("n" if path in reject else "y")
    output = project.parent / "results"

    result = CliRunner().invoke(
        app,
        ["smoke-test", str(project), "--output-root", str(output),
         "--runs", "3", "--strategy", "LLM_ASSISTED"],
        input="".join(f"{a}\n" for a in answers) * 3,
    )

    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    reports = [
        json.loads(Path(run["report_path"]).read_text(encoding="utf-8"))
        for run in summary["runs"]
    ]
    return result.exit_code, summary, reports


def calls_made(report):
    return {
        path: record["proposal_status"]
        for path, record in report["provider_records"].items()
        if record["provider_called"]
    }


def test_three_runs_call_the_provider_only_in_the_first_run(monkeypatch, project):
    provider = accepting_provider(project)

    exit_code, summary, reports = smoke(monkeypatch, project, provider)

    assert exit_code == 0
    assert summary["status"] == "passed"
    assert summary["source_python_files_preserved"] is True
    assert summary["reports_verified"] is True
    assert [(c["from_run"], c["to_run"], c["passed"]) for c in summary["idempotency_checks"]] == [
        (1, 2, True), (2, 3, True),
    ]
    assert provider.calls == len(ELIGIBLE)
    assert calls_made(reports[0]) == dict.fromkeys(ELIGIBLE, "accepted")
    for report in reports[1:]:
        assert calls_made(report) == {}
        assert {r["skip_reason"] for r in report["provider_records"].values()} == {
            "no_migration_unit"
        }


def test_rejected_file_is_reported_and_not_approved(monkeypatch, project):
    exit_code, summary, reports = smoke(
        monkeypatch, project, accepting_provider(project), reject={HOOK_FILE}
    )

    assert exit_code == 0
    for run, report in zip(summary["runs"], reports):
        assert report["rejected_files"] == [HOOK_FILE]
        assert not (Path(run["approved_output_path"]) / HOOK_FILE).exists()


def test_provider_failure_leaves_hook_and_reruns_keep_flagging_it(monkeypatch, project):
    """The smoke test still passes: a flag is not an error."""
    provider = FailingProvider("")

    exit_code, summary, reports = smoke(monkeypatch, project, provider)

    assert exit_code == 0
    assert summary["status"] == "passed"
    assert provider.calls == len(ELIGIBLE)
    assert calls_made(reports[0]) == dict.fromkeys(ELIGIBLE, "provider_error")
    assert any("R004" in d for d in reports[0]["manual_review"][HOOK_FILE])
    assert "private provider detail" not in json.dumps(reports)

    last = Path(summary["runs"][-1]["candidate_path"]) / HOOK_FILE
    migrated = last.read_text(encoding="utf-8")
    assert "create_agent(" in migrated
    assert "pre_model_hook=" in migrated
    for report in reports[1:]:
        assert any("R004" in d for d in report["manual_review"][HOOK_FILE])


def test_file_error_is_reported_and_fails_the_smoke_test(monkeypatch, project):
    (project / "broken.py").write_text("def broken(:\n", encoding="utf-8")

    exit_code, summary, reports = smoke(monkeypatch, project, accepting_provider(project))

    assert exit_code == 1
    assert summary["status"] == "failed"
    assert "broken.py" in reports[0]["errors"]
    assert summary["idempotency_checks"][0]["passed"] is False
