from pathlib import Path

from langgraph_migration_agent.reviewing.file_review_decision import (
    FileReviewDecision,
)
from langgraph_migration_agent.reviewing.approved_output_manager import (
    ApprovedOutputManager,
)


def test_copies_approved_files_only(tmp_path):
    candidate_path = tmp_path / "candidate"
    approved_path = tmp_path / "approved"

    (candidate_path / "agents").mkdir(parents=True)
    (candidate_path / "agents" / "agent.py").write_text(
        "agent = create_agent()\n",
        encoding="utf-8",
    )
    (candidate_path / "agents" / "legacy.py").write_text(
        "legacy_agent()\n",
        encoding="utf-8",
    )

    decisions = [
        FileReviewDecision(Path("agents/agent.py"), True),
        FileReviewDecision(Path("agents/legacy.py"), False),
    ]

    manager = ApprovedOutputManager()

    manager.create(
        candidate_path=candidate_path,
        approved_path=approved_path,
        decisions=decisions,
    )

    assert (approved_path / "agents" / "agent.py").exists()
    assert not (approved_path / "agents" / "legacy.py").exists()


def test_preserves_nested_directory_structure(tmp_path):
    candidate_path = tmp_path / "candidate"
    approved_path = tmp_path / "approved"

    nested_file = candidate_path / "src" / "agents" / "customer.py"
    nested_file.parent.mkdir(parents=True)
    nested_file.write_text("customer_agent()\n", encoding="utf-8")

    decisions = [
        FileReviewDecision(Path("src/agents/customer.py"), True)
    ]

    manager = ApprovedOutputManager()

    manager.create(
        candidate_path=candidate_path,
        approved_path=approved_path,
        decisions=decisions,
    )

    assert (approved_path / "src" / "agents" / "customer.py").exists()