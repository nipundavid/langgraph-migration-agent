from pathlib import Path

from langgraph_migration_agent.reviewing.file_review_decision import (
    FileReviewDecision,
)


def test_file_review_decision_approved():
    decision = FileReviewDecision(
        file_path=Path("agents/customer_agent.py"),
        approved=True,
    )

    assert decision.file_path == Path("agents/customer_agent.py")
    assert decision.approved is True


def test_file_review_decision_rejected():
    decision = FileReviewDecision(
        file_path=Path("agents/legacy_agent.py"),
        approved=False,
    )

    assert decision.file_path == Path("agents/legacy_agent.py")
    assert decision.approved is False