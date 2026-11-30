# ADR-001: Deterministic, Review-First LangGraph v1 Migration

- **Status:** Accepted; Phase 1 implemented and verified
- **Date:** 30 November 2026
- **Scope:** Phase 1 deterministic migration workflow

## 1. Purpose

This project migrates supported pre-1.0 LangGraph Python agent code to the LangGraph v1 agent API.

Phase 1 establishes a deterministic migration foundation: scan a Python project, identify explicitly supported source patterns, transform them with LibCST, validate syntax, show per-file diffs, collect human decisions, and produce separate candidate and approved outputs.

The project roadmap owns future phases. The unaccounted-edge-cases document owns deferred edge-case examples and follow-up tests; they are intentionally not duplicated here.

## 2. Decision

Phase 1 uses deterministic, rule-based LibCST transformations derived from the official [LangGraph v1 migration guide](https://docs.langchain.com/oss/python/migrate/langgraph-v1). The supported rules are:

| Rule | Before | After | Constraint |
|---|---|---|---|
| R001 — import | `from langgraph.prebuilt import create_react_agent` | `from langchain.agents import create_agent` | Supported unaliased import |
| R002 — call | `create_react_agent(...)` | `create_agent(...)` | Only when the supported import is identified in that file |
| R003 — keyword | `prompt="..."` | `system_prompt="..."` | Only on the supported call when the value is a simple string literal |

The engine performs import analysis before transformation and applies rules in this order:

1. **R001** — migrate the import.
2. **R003** — rename eligible `prompt=` keywords while the call still has its original name.
3. **R002** — rename the call to `create_agent`.

The order is intentional. R003 depends on identifying the original `create_react_agent` call.

LibCST is used to preserve formatting, comments, and source structure where possible. Python's `ast.parse()` is used for a syntax check after transformation.

## 3. End-to-end execution

1. The CLI accepts the input project and optional candidate/approved output paths.
2. `OutputManager` prepares the candidate directory. If omitted, it defaults to `<input-name>_migration_output` beside the input directory.
3. `DirectoryScanner` recursively discovers `*.py` files and returns paths relative to the input root.
4. `FileProcessor` reads each file, invokes `MigrationEngine`, validates transformed syntax, and writes valid candidate files under the candidate root while preserving relative paths.
5. A per-file processing exception is recorded; the coordinator continues with the next file. Setup/scanning failures occur before this per-file boundary and propagate to the caller.
6. Successfully processed files are diffed against their originals and presented to `HumanReviewer` for an explicit approve/reject decision.
7. `ApprovedOutputManager` copies only explicitly approved files into the separate approved output directory.
8. `MigrationReporter` writes `migration_report.json` into the candidate output directory after review and approved-output creation.

### Output contract

| Output | Contains | Intended use |
|---|---|---|
| Candidate output | Every successfully transformed and syntax-validated file, whether later approved or rejected, plus `migration_report.json` | Review evidence and complete candidate set |
| Approved output | Only files explicitly approved in the current run | Reviewed migration deliverable |
| Original input | Original source files | Remains unchanged by the migration file processor |

A rejected file remains in candidate output and is not copied to approved output. A file with a diagnostic can still be reviewed if processing and syntax validation succeed. A failed file is recorded in `errors` and is not sent for review.

Human approval is an explicit review decision, not proof of semantic or behavioural correctness. Syntax validation proves only that the transformed source parses.

## 4. Critical code map

Paths below are relative to the repository root.

| File or package | Responsibility |
|---|---|
| `src/langgraph_migration_agent/cli.py` | Typer CLI entry point and dependency construction |
| `migration/migration_coordinator.py` | Run-level orchestration and error/result aggregation |
| `migration/output_manager.py` | Candidate output path preparation and safety checks |
| `migration/directory_scanner.py` | Recursive Python-file discovery |
| `migration/file_processor.py` | Read → migrate → syntax-validate → write for one file |
| `migration/migration_engine.py` | LibCST parse, import analysis, ordered rule execution |
| `analysis/import_analyzer.py` | Identifies supported unaliased `create_react_agent` imports |
| `rules/r001_import_migration.py` | Import migration and related diagnostics |
| `rules/r003_prompt_rename.py` | Literal `prompt=` keyword migration |
| `rules/r002_call_rename.py` | Supported function-call rename |
| `validation/` | Syntax validation |
| `migration/diff_generator.py` | Original-to-candidate unified diff |
| `reviewing/human_reviewer.py` | Per-file approve/reject interaction |
| `reviewing/approved_output_manager.py` | Copies approved files only |
| `reporting/migration_reporter.py` | Builds and persists run report |
| `tests/` | Rule, component, integration, and end-to-end tests |

## 5. Setup and run

### Requirements

- Python 3.13 or newer
- `uv`

### Install

From the repository root:

```bash
uv sync
```

### CLI

```bash
uv run langgraph-migrate migrate /path/to/your/langgraph-project
```

Optional explicit output locations:

```bash
uv run langgraph-migrate migrate /path/to/your/langgraph-project \
  --output /path/to/migration-candidates \
  --approved-output /path/to/migration-approved
```

The CLI prompts for a decision for each successfully processed file. Review the diff and answer `y` to approve or `n` to reject.

The CLI command is registered through the project script entry in `pyproject.toml`:

```toml
[project.scripts]
langgraph-migrate = "langgraph_migration_agent.cli:app"
```

### Tests

```bash
uv run pytest
```

The project owner reported all 56 tests passing after CLI integration. A separate real sample-project CLI run processed four Python files, approved all four, and reported zero rejected and zero failed files. One file produced a manual-review diagnostic because its `prompt` value was a variable rather than a string literal; R003 correctly left that keyword unchanged.

## 6. Operational invariants and safety boundaries

1. The migration file processor reads source files and writes migrated files to candidate output; it does not modify source files in place.
2. Candidate output preserves the input project's relative Python-file paths.
3. A candidate file is written only after syntax validation succeeds.
4. A per-file exception is recorded and does not stop processing of subsequent files.
5. Diagnostics do not automatically fail processing or reject a file.
6. Only successfully processed files are sent to human review.
7. Candidate output and approved output are separate directories.
8. Only explicitly approved files are copied to approved output; rejected files remain in candidate output.
9. The report is stored at `<candidate-output>/migration_report.json`.
10. Syntax validity and human approval do not guarantee runtime success or behavioural equivalence.

## 7. Phase 1 boundaries

The following are not supported as automatic migrations in Phase 1:

- Aliased imports such as `create_react_agent as cra`.
- Dynamic/non-literal `prompt` values for R003.
- Scope-aware name resolution and shadowing detection. R002/R003 may rename a same-named local call when a supported import exists in the file.
- Other LangGraph or LangChain API migrations not listed in Section 2.
- Existing target-import detection, duplicate-import prevention, and import merging.
- LLM-assisted migration, agent orchestration, checkpointing/resume, behavioural verification, sandboxing, policy enforcement, and enterprise deployment.

Detailed deferred examples and test ideas remain in the separate unaccounted-edge-cases document. Future capabilities and sequencing remain in the project roadmap.

## 8. Consequences

**Benefits**
- Reproducible, explainable transformations for the supported rules.
- Source-format preservation through LibCST.
- Explicit review before files enter the approved deliverable.
- Clear separation of processing failures, diagnostics, and reviewer decisions.
- A testable foundation for adding migration rules incrementally.

**Trade-offs**
- Unsupported patterns require manual intervention.
- Syntax validation cannot establish behavioural correctness.
- The current import analysis has a known scope-shadowing limitation.
- The two output directories intentionally retain both candidate evidence and the approved deliverable.

## 9. References

- [LangGraph v1 migration guide](https://docs.langchain.com/oss/python/migrate/langgraph-v1)
- [LibCST documentation](https://libcst.readthedocs.io/)
- Project roadmap — maintained separately; consult the existing roadmap for phase sequencing.
- Unaccounted edge cases — maintained separately; consult it for deferred examples and follow-up tests.

---

**Revision history**

| Date | Change |
|---|---|
| 25 November 2026 | Initial decision for deterministic R001–R003 migration scope |
| 29 November 2026 | Recorded Phase 1 pipeline architecture and implementation boundaries |
| 30 November 2026 | Consolidated Phase 1 implementation, review workflow, output contract, CLI usage, and verification status into this concise operational ADR |