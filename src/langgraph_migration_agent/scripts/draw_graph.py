"""Save the workflow diagram to migration_graph.mmd in the current directory.

Usage: uv run python src/langgraph_migration_agent/scripts/draw_graph.py
"""

from pathlib import Path

from langgraph_migration_agent.workflow.graph import create_migration_graph

mermaid = create_migration_graph().get_graph().draw_mermaid()
Path("migration_graph.mmd").write_text(mermaid, encoding="utf-8")