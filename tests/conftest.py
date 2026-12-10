import pytest


@pytest.fixture(autouse=True)
def isolate_migration_strategy(monkeypatch):
    """Do not let a developer's shell choose a different strategy for tests."""
    monkeypatch.delenv("LANGGRAPH_MIGRATION_STRATEGY", raising=False)
