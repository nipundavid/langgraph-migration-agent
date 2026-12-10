from pathlib import Path

import pytest

from langgraph_migration_agent.reviewing.human_reviewer import HumanReviewer


def test_reviewer_applies_supplied_approval():
    decision = HumanReviewer().review_file(Path("agents/agent.py"), "diff", True)
    assert decision.file_path == Path("agents/agent.py")
    assert decision.approved is True


def test_reviewer_applies_supplied_rejection():
    decision = HumanReviewer().review_file(Path("agents/agent.py"), "diff", False)
    assert decision.approved is False


def test_reviewer_rejects_missing_or_invalid_decision():
    with pytest.raises(TypeError):
        HumanReviewer().review_file(Path("agent.py"), "diff", None)
