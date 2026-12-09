#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT_DIR="${1:-.}"
PROJECT_DIR="$(cd "$PROJECT_DIR" && pwd)"

# Defaults as of Dec 10, 2026. Override these to test other supported versions.
PYTHON_BIN="${PYTHON_BIN:-python3}"
LANGCHAIN_VERSION="${LANGCHAIN_VERSION:-1.5.3}"
LANGGRAPH_VERSION="${LANGGRAPH_VERSION:-1.3.0}"
VENV_DIR="${VENV_DIR:-$PROJECT_DIR/.venv}"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "ERROR: $PYTHON_BIN was not found. Install Python 3.11+ or set PYTHON_BIN." >&2
  exit 1
fi

"$PYTHON_BIN" - <<'PY'
import sys
if sys.version_info < (3, 11):
    raise SystemExit("ERROR: Python 3.11 or newer is required.")
print(f"Using Python {sys.version.split()[0]}")
PY

if [[ ! -x "$VENV_DIR/bin/python" ]]; then
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

PY="$VENV_DIR/bin/python"

"$PY" -m pip install --upgrade pip
"$PY" -m pip install \
  "langchain==$LANGCHAIN_VERSION" \
  "langgraph==$LANGGRAPH_VERSION"

"$PY" -m pip check

"$PY" - <<'PY'
import langchain
from importlib.metadata import version
from langchain.agents import create_agent
from langchain.agents.middleware import before_model
from langchain_core.messages import RemoveMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES

print(f"langchain {version('langchain')}")
print(f"langgraph {version('langgraph')}")
print("Required migration API imports succeeded.")
PY

echo "Syntax checking project Python files..."
"$PY" - "$PROJECT_DIR" "$VENV_DIR" <<'PY'
import ast
from importlib import import_module
from pathlib import Path
import sys

project_dir = Path(sys.argv[1]).resolve()
venv_dir = Path(sys.argv[2]).resolve()
files = sorted(project_dir.rglob("*.py"))
checked = 0
for file in files:
    if venv_dir == file or venv_dir in file.parents:
        continue
    tree = ast.parse(file.read_text(encoding="utf-8"), filename=str(file))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
            names = []
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            modules = [node.module]
            names = [alias.name for alias in node.names if alias.name != "*"]
        else:
            continue

        for module_name in modules:
            if not module_name.startswith(("langchain", "langgraph")):
                continue
            try:
                imported_module = import_module(module_name)
            except ImportError as error:
                raise SystemExit(
                    f"Framework import failed in {file}:{node.lineno}: "
                    f"cannot import {module_name}: {error}"
                ) from error
            for name in names:
                if not hasattr(imported_module, name):
                    raise SystemExit(
                        f"Framework import failed in {file}:{node.lineno}: "
                        f"{module_name}.{name} is unavailable in the selected versions"
                    )
    checked += 1
print(f"Syntax checked {checked} Python files.")
print("LangChain/LangGraph imports resolved.")
PY

echo "Environment and syntax checks passed."
echo "This does not yet prove that your agent modules build or run."
