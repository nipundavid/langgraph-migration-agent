from pathlib import Path

from langgraph_migration_agent.reviewing.human_reviewer import HumanReviewer


def test_reviewer_approves_file(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: "y")

    reviewer = HumanReviewer()

    decision = reviewer.review_file(
        file_path=Path("agents/customer_agent.py"),
        diff="-old_function()\n+new_function()\n",
    )

    assert decision.file_path == Path("agents/customer_agent.py")
    assert decision.approved is True


def test_reviewer_rejects_file(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: "n")

    reviewer = HumanReviewer()

    decision = reviewer.review_file(
        file_path=Path("agents/legacy_agent.py"),
        diff="-old_function()\n+new_function()\n",
    )

    assert decision.file_path == Path("agents/legacy_agent.py")
    assert decision.approved is False


def test_reviewer_retries_after_invalid_input(monkeypatch):
    responses = iter(["maybe", "yes"])
    monkeypatch.setattr("builtins.input", lambda _: next(responses))

    reviewer = HumanReviewer()

    decision = reviewer.review_file(
        file_path=Path("agents/customer_agent.py"),
        diff="-old_function()\n+new_function()\n",
    )

    assert decision.approved is True