from uuid import uuid4
import json

import pytest
from langgraph.types import Command

from langgraph_migration_agent.workflow.graph import create_migration_graph, process_file

GOOD = (
    "from langgraph.prebuilt import create_react_agent\n"
    'agent = create_react_agent("model", [])\n'
)
BROKEN = "def broken(:\n"


def test_one_broken_file_does_not_stop_the_others(tmp_path):
    # Arrange: one good file and one broken file
    source = tmp_path / "project"
    source.mkdir()
    (source / "good.py").write_text(GOOD, encoding="utf-8")
    (source / "broken.py").write_text(BROKEN, encoding="utf-8")
    output = tmp_path / "output"

    config = {"configurable": {"thread_id": uuid4().hex}}
    # Act: run the graph
    result = create_migration_graph().invoke(
        {"input_path": str(source), "output_path": str(output),
         "approved_output_path": str(tmp_path / "approved")},
        config
    )

    # Assert: the good file was migrated
    assert result["processed"] == ["good.py"]
    assert "create_agent(" in (output / "good.py").read_text(encoding="utf-8")

    # Assert: the broken file was recorded, and no output was written for it
    assert list(result["errors"]) == ["broken.py"]
    assert not (output / "broken.py").exists()

    # Assert: the originals are unchanged
    assert (source / "good.py").read_text(encoding="utf-8") == GOOD
    assert (source / "broken.py").read_text(encoding="utf-8") == BROKEN


LEGACY = (
    "from langgraph.prebuilt import create_react_agent\n"
    'agent = create_react_agent("model", [], prompt="You are helpful")\n'
)

def test_graph_migrates_a_project_without_touching_the_source(tmp_path):
    # Arrange: a tiny legacy project
    source = tmp_path / "project"
    source.mkdir()
    (source / "agent.py").write_text(LEGACY, encoding="utf-8")
    output = tmp_path / "output"

    config = {"configurable": {"thread_id": uuid4().hex}}
    # Act: run the whole graph
    result = create_migration_graph().invoke(
        {"input_path": str(source), "output_path": str(output),
         "approved_output_path": str(tmp_path / "approved")},
        config
    )

    # Assert: the state
    assert result["errors"] == {}
    assert result["processed"] == ["agent.py"]

    # Assert: the files on disk
    migrated = (output / "agent.py").read_text(encoding="utf-8")
    assert "create_agent(" in migrated
    assert "system_prompt=" in migrated
    assert (source / "agent.py").read_text(encoding="utf-8") == LEGACY

    # Assert: the diff shows what was removed (-) and what was added (+)
    assert list(result["diffs"]) == ["agent.py"]
    diff = result["diffs"]["agent.py"]
    assert "-from langgraph.prebuilt import create_react_agent" in diff
    assert "+from langchain.agents import create_agent" in diff

ALIASED = (
    "from langgraph.prebuilt import create_react_agent as make\n"
    'agent = make("model", [])\n'
)


def test_graph_keeps_warnings_for_files_that_need_manual_review(tmp_path):
    # Arrange: one file the tool cannot migrate, one with nothing to flag
    source = tmp_path / "project"
    source.mkdir()
    (source / "aliased.py").write_text(ALIASED, encoding="utf-8")
    (source / "clean.py").write_text("X = 1\n", encoding="utf-8")

    config = {"configurable": {"thread_id": uuid4().hex}}
    # Act: run the graph
    result = create_migration_graph().invoke(
        {"input_path": str(source), "output_path": str(tmp_path / "output"),
         "approved_output_path": str(tmp_path / "approved")},
        config
    )

    # Assert: both files processed, but only the flagged one needs review
    assert sorted(result["processed"]) == ["aliased.py", "clean.py"]
    assert result["errors"] == {}
    assert list(result["manual_review"]) == ["aliased.py"]
    assert any("manual review" in note for note in result["manual_review"]["aliased.py"])
    # An unchanged file has an empty diff
    assert result["diffs"]["clean.py"] == ""

def test_process_file_reports_only_processed_for_a_clean_file(tmp_path):
    # Arrange: one file with nothing to migrate or flag
    source = tmp_path / "project"
    source.mkdir()
    (source / "clean.py").write_text("X = 1\n", encoding="utf-8")
    task = {
        "input_path": str(source),
        "output_path": str(tmp_path / "output"),
        "name": "clean.py",
    }

    # Act: call the node on its own, without the graph
    update = process_file(task)

    # Assert: exactly this, with no errors and no manual_review
    assert update == {"processed": ["clean.py"]}


def test_process_file_returns_errors_instead_of_raising_for_a_broken_file(tmp_path):
    # Arrange: one file that cannot be parsed
    source = tmp_path / "project"
    source.mkdir()
    (source / "broken.py").write_text(BROKEN, encoding="utf-8")
    task = {
        "input_path": str(source),
        "output_path": str(tmp_path / "output"),
        "name": "broken.py",
    }

    # Act: call the node on its own; a raised error would fail the test here
    update = process_file(task)

    # Assert: only errors comes back, for this file
    assert list(update) == ["errors"]
    assert list(update["errors"]) == ["broken.py"]


def test_review_pauses_for_each_file_and_records_only_real_decisions(tmp_path):
    # Arrange: two files to review
    source = tmp_path / "project"
    source.mkdir()
    (source / "first.py").write_text(LEGACY, encoding="utf-8")
    (source / "second.py").write_text(LEGACY, encoding="utf-8")
    # One graph for every call: its memory holds the paused run
    graph = create_migration_graph()
    config = {"configurable": {"thread_id": uuid4().hex}}

    # Act and assert: run until the first pause
    result = graph.invoke(
        {"input_path": str(source), "output_path": str(tmp_path / "output"),
         "approved_output_path": str(tmp_path / "approved")}, config
    )
    first = result["__interrupt__"][0].value["file"]

    # A string is not a decision: the same file is asked about again
    result = graph.invoke(Command(resume="n"), config)
    assert result["__interrupt__"][0].value["file"] == first

    result = graph.invoke(Command(resume=False), config)
    second = result["__interrupt__"][0].value["file"]
    assert second != first

    result = graph.invoke(Command(resume=True), config)

    # Assert: finished, with each answer recorded against its own file
    assert "__interrupt__" not in result
    assert result["decisions"] == {first: False, second: True}
    
    approved = tmp_path / "approved"
    # The approved file is the migrated version; the rejected one is not copied.
    assert "create_agent" in (approved / second).read_text(encoding="utf-8")
    assert not (approved / first).exists()
    # The report matches the answers given during review.
    report = json.loads((tmp_path / "output" / "migration_report.json").read_text(encoding="utf-8"))
    assert report["approved_files"] == [second]
    assert report["rejected_files"] == [first]


@pytest.mark.parametrize("approved", ["project", "project/approved", "."],
                         ids=["same_folder", "inside_source", "contains_source"])
def test_graph_refuses_an_approved_folder_that_overlaps_the_source(tmp_path, approved):
    # Arrange: approved output that would overwrite, or sit inside, the source
    source = tmp_path / "project"
    source.mkdir()
    (source / "agent.py").write_text(LEGACY, encoding="utf-8")
    output = tmp_path / "output"
    inputs = {"input_path": str(source), "output_path": str(output),
              "approved_output_path": str(tmp_path / approved)}
    config = {"configurable": {"thread_id": uuid4().hex}}

    # Act and assert: the run stops before anything is created or changed
    with pytest.raises(ValueError, match="Approved output"):
        create_migration_graph().invoke(inputs, config)
    assert not output.exists()
    assert (source / "agent.py").read_text(encoding="utf-8") == LEGACY
    


def test_graph_writes_an_empty_report_for_a_project_without_python_files(tmp_path):
    # Arrange: a project with nothing to migrate
    source = tmp_path / "project"
    source.mkdir()
    (source / "README.md").write_text("no code here", encoding="utf-8")
    output = tmp_path / "output"
    config = {"configurable": {"thread_id": uuid4().hex}}

    # Act: run the graph
    result = create_migration_graph().invoke(
        {"input_path": str(source), "output_path": str(output),
         "approved_output_path": str(tmp_path / "approved")},
        config
    )

    # Assert: no review to do, and the run still ends with a report
    assert "__interrupt__" not in result
    report = json.loads((output / "migration_report.json").read_text(encoding="utf-8"))
    assert report["total_files"] == 0
