"""The report must say whether R004 called the model, and if not, why."""

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from langgraph_migration_agent import cli
from langgraph_migration_agent.config import LLMSettings, Settings
from langgraph_migration_agent.migration.diff_generator import DiffGenerator
from langgraph_migration_agent.migration.directory_scanner import DirectoryScanner
from langgraph_migration_agent.migration.file_processor import FileProcessor
from langgraph_migration_agent.migration.migration_contracts import ExecutionStrategy
from langgraph_migration_agent.migration.migration_coordinator import MigrationCoordinator
from langgraph_migration_agent.migration.migration_engine import MigrationEngine
from langgraph_migration_agent.migration.migration_run_result import MigrationRunResult
from langgraph_migration_agent.migration.output_manager import OutputManager
from langgraph_migration_agent.reporting.migration_reporter import MigrationReporter
from langgraph_migration_agent.reviewing.approved_output_manager import ApprovedOutputManager
from langgraph_migration_agent.validation.syntax_validator import SyntaxValidator
from test_llm_integration import SOURCE, MockProvider, proposal_for


NO_HOOK = (
    "from langgraph.prebuilt import create_react_agent\n"
    "agent = create_react_agent(model=model, tools=tools)\n"
)
UNSUPPORTED_HOOK = SOURCE.replace("def trim_messages(state):", "def trim_messages(state, other):")


class FailingProvider(MockProvider):
    def propose(self, *, instructions, context):
        raise RuntimeError("private provider detail")


def record_for(source, provider=None, strategy=ExecutionStrategy.LLM_ASSISTED):
    settings = Settings(strategy=strategy, llm=LLMSettings())
    engine = MigrationEngine(provider, strategy, settings=settings)
    return engine.migrate(source, "agent.py").provider_record


@pytest.mark.parametrize(
    ("source", "strategy", "skip_reason"),
    [
        ("print('hi')\n", ExecutionStrategy.LLM_ASSISTED, "no_migration_unit"),
        (NO_HOOK, ExecutionStrategy.LLM_ASSISTED, "no_hook"),
        (UNSUPPORTED_HOOK, ExecutionStrategy.LLM_ASSISTED, "hook_not_eligible"),
        (SOURCE, ExecutionStrategy.DIRECT, "direct_strategy"),
    ],
)
def test_skipped_call_records_reason(source, strategy, skip_reason):
    provider = MockProvider("")

    record = record_for(source, provider, strategy)

    assert provider.calls == 0
    assert record.provider_called is False
    assert record.skip_reason == skip_reason
    assert record.proposal_status is None
    assert record.provider_id is None


def test_missing_provider_is_recorded_as_skipped():
    record = record_for(SOURCE)

    assert record.provider_called is False
    assert record.skip_reason == "provider_not_configured"


@pytest.mark.parametrize(
    ("provider", "status"),
    [
        (MockProvider(proposal_for()), "accepted"),
        (MockProvider("{}"), "rejected"),
        (FailingProvider(""), "provider_error"),
    ],
)
def test_call_records_provider_and_proposal_status(provider, status):
    record = record_for(SOURCE, provider)

    assert record.provider_called is True
    assert record.skip_reason is None
    assert record.proposal_status == status
    assert record.provider_id == "mock:test-model"


def test_report_keeps_record_across_resume(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "agent.py").write_text(SOURCE, encoding="utf-8")
    candidate, approved = tmp_path / "candidate", tmp_path / "approved"

    def coordinator(provider):
        engine = MigrationEngine(provider, ExecutionStrategy.LLM_ASSISTED)
        return MigrationCoordinator(
            DirectoryScanner(), OutputManager(), FileProcessor(engine, SyntaxValidator()),
            DiffGenerator(), ApprovedOutputManager(), MigrationReporter(),
        )

    coordinator(MockProvider(proposal_for())).migrate(source, candidate, approved)
    coordinator(MockProvider("")).resume(candidate, {Path("agent.py"): True})

    report = json.loads((candidate / "migration_report.json").read_text(encoding="utf-8"))
    assert report["provider_records"] == {
        "agent.py": {
            "provider_called": True,
            "skip_reason": None,
            "proposal_status": "accepted",
            "provider_id": "mock:test-model",
            "risk_flags": ["Review behavior against deployed LangGraph versions."],
        }
    }


def test_risk_flags_of_an_accepted_proposal_are_recorded():
    record = record_for(SOURCE, MockProvider(proposal_for()))

    assert list(record.risk_flags) == ["Review behavior against deployed LangGraph versions."]


def test_reviewer_sees_risk_flags_before_being_asked(monkeypatch, capsys):
    """Model text is untrusted: it is labelled, and cannot drive the terminal."""
    flags = ["Ordering may change.", "Erase\x1b[2J screen\nApproved: yes"]
    proposal = json.loads(proposal_for())
    proposal["risk_flags"] = flags
    record = record_for(SOURCE, MockProvider(json.dumps(proposal)))
    pending = MigrationRunResult(
        processed_files=[], manual_review={}, errors={}, approved_files=[], rejected_files=[],
        pending_reviews={Path("agent.py"): "DIFF"}, run_id="r", status="pending_review",
        candidate_path=Path("c"), provider_records={Path("agent.py"): asdict(record)},
    )

    class Coordinator:
        def resume(self, candidate_path, decisions):
            return pending

    def answer(text):
        print("PROMPT")
        return "y"

    monkeypatch.setattr(cli.typer, "prompt", answer)

    cli._review_pending(Coordinator(), pending)

    shown = capsys.readouterr().out
    assert "Model-reported risks (not verified):" in shown
    assert "  - Ordering may change.\n" in shown
    assert "  - Erase[2J screen Approved: yes\n" in shown
    assert "\x1b" not in shown
    assert shown.index("Ordering may change.") < shown.index("PROMPT")
