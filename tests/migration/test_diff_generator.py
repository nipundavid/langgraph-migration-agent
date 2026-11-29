import difflib
from pathlib import Path

from langgraph_migration_agent.migration.diff_generator import DiffGenerator


def test_generates_unified_diff():
    original = "from langgraph.prebuilt import create_react_agent\n"
    migrated = "from langchain.agents import create_agent\n"

    generator = DiffGenerator()

    diff = generator.generate(
        original_code=original,
        migrated_code=migrated,
        original_path=Path("agent.py"),
        migrated_path=Path("agent.py"),
    )

    expected = list(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            migrated.splitlines(keepends=True),
            fromfile="agent.py",
            tofile="agent.py",
        )
    )

    assert diff == "".join(expected)
    assert "-from langgraph.prebuilt import create_react_agent" in diff
    assert "+from langchain.agents import create_agent" in diff

def test_generates_empty_diff_when_code_is_identical():
    code = "agent = create_agent(model=model)\n"

    generator = DiffGenerator()

    diff = generator.generate(
        original_code=code,
        migrated_code=code,
        original_path=Path("agent.py"),
        migrated_path=Path("agent.py"),
    )

    assert diff == ""

def test_generates_diff_for_multiple_changes():
    original = "line one\nline two\nline three\n"
    migrated = "line one\nupdated line two\nline four\n"

    generator = DiffGenerator()

    diff = generator.generate(
        original_code=original,
        migrated_code=migrated,
        original_path=Path("agent.py"),
        migrated_path=Path("agent.py"),
    )

    assert "-line two" in diff
    assert "+updated line two" in diff
    assert "-line three" in diff
    assert "+line four" in diff