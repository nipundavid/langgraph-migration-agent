# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Project

A review-first CLI that migrates pre-1.0 LangGraph Python code to the LangGraph v1 agent API using LibCST. Phase 1 (deterministic R001–R003) is released as `v0.1.0`; `v0.2.0` adds R004 (`pre_model_hook` → `@before_model`) and R005 (`post_model_hook` → `@after_model`, deterministic). Phase 3 (LangGraph orchestration) is in progress; the current milestone is Issue #19, routing and human review. Phase 2 core work (R004 evals, retry, report provenance) is still open: the owner parked it to build the workflow first.

Python 3.13+, `uv`, `libcst`, `langgraph`, `typer`, `PyYAML`, `python-dotenv`. No linter, type checker or CI is configured.

## Goal

This is a learning and portfolio project built to production standards. The migration tool is the vehicle; the aim is to:

1. Learn to build an agentic system with guardrails, evals and deterministic workflows.
2. Later, build from scratch a reusable harness that can enclose this or any other agentic service.
3. Produce a credible portfolio project.

In practice: prefer depth on one agentic path (R004) over more migration rules, explain design trade-offs, and leave evidence (eval results, failures and what changed because of them, decision records). Extract the harness only once a second service shows what is actually shared; until then keep clean seams such as `ProposalProvider`.

## Commands

```bash
uv sync

# Full suite, offline. Use this form (see "Live provider calls" below).
OPENAI_API_KEY=dummy LANGGRAPH_MIGRATION_LLM_BASE_URL=http://127.0.0.1:9 uv run pytest

# One area or one test (add the same variables)
uv run pytest tests/migration/
uv run pytest tests/workflow/
uv run pytest tests/test_r003_prompt_rename.py -k <name>

# Run the tool (prompts y/n for each file)
uv run langgraph-migrate migrate <project> --strategy DIRECT
uv run langgraph-migrate smoke-test <project> --runs 3 --strategy DIRECT

# Write the workflow diagram to migration_graph.mmd
uv run python src/langgraph_migration_agent/scripts/draw_graph.py

# Optional: check migrated output against real LangChain/LangGraph packages
cd <migrated-project> && <this-repo>/validate-langgraph.sh .
```

## Live provider calls

The checked-in `migration-agent.yml` sets `strategy: DIRECT`, but `load_settings()` also reads `.env` and the process environment from the current directory, and both override the YAML. If either selects `LLM_ASSISTED`, a `MigrationEngine()` built without an explicit strategy (as in `tests/e2e/`) will call OpenAI when a key is available. `tests/conftest.py` only clears the strategy environment variable, which does not override `.env`.

- In tests, pass `strategy=ExecutionStrategy.DIRECT`, or inject a fake `ProposalProvider`.
- An empty `OPENAI_API_KEY` falls back to `.env`, so use a dummy value plus an unreachable base URL.
- `logging.level: DEBUG` logs raw model proposals; the checked-in YAML uses `INFO`.
- Never read out, print or commit `.env`.

## Architecture

Package root: `src/langgraph_migration_agent/`

| Path | Role |
| --- | --- |
| `cli.py` | `migrate` and `smoke-test` commands, dependency wiring, interactive review |
| `smoke_test.py` | Repeated runs, report verification, source preservation and rerun diffs |
| `config.py` | Settings. Precedence: process env, `.env`, YAML, defaults |
| `migration/migration_coordinator.py` | Run lifecycle: scan, process, persist state, pause, then `resume()` with decisions (the only approval path), report |
| `migration/migration_run_state.py` | `migration_run_state.json`, written to the candidate directory |
| `migration/file_processor.py` | Read, migrate, syntax-check, write candidate |
| `migration/migration_engine.py` | Per-file analysis, strategy routing, rule order |
| `migration/contextual_proposals.py` | R004 bounded context, proposal schema and policy |
| `migration/llm_provider.py` | `ProposalProvider` protocol and OpenAI-compatible client (stdlib `urllib`) |
| `analysis/import_analyzer.py` | Detects the supported unaliased import |
| `rules/` | R001–R003 transformers; R004 analysis and transform in `pre_model_hook_migration.py`; R005 in `post_model_hook_migration.py`; message import fixes in `message_imports.py`, run for every M001 file |
| `validation/`, `reviewing/`, `reporting/` | `ast.parse` check, review decisions and approved output, JSON report |
| `workflow/graph.py` | LangGraph version of the run lifecycle (in progress, not used by the CLI) |
| `scripts/draw_graph.py` | Writes the workflow diagram |

Flow per file: parse → `ImportAnalyzer` → R004 analysis on the **original** module → R005 analysis on the original module → R004 edit (direct, or after a validated proposal) → R005 edit → **R001 → R003 → R002** → syntax check → candidate file → diff → human review → approved output.

The order is required: R003 matches the original call name, which R002 then renames. R001–R003 together form the logical unit M001. R004 and R005 run only when M001 applies.

Analysis outcomes (`MIGRATION_REQUIRED`, `NO_MIGRATION_REQUIRED`, `UNSUPPORTED`, `ANALYSIS_INCONCLUSIVE`) are separate from the execution strategy (`DIRECT`, `LLM_ASSISTED`). Only `MIGRATION_REQUIRED` is transformed.

## LangGraph workflow

`scan` → one `process_file` task per file (`Send`) → `prepare_review` → `human_review` → `approve` → `report` → end. A project with no Python files goes from `scan` straight to `prepare_review`, so it still gets a report.

- Nodes only orchestrate: they call the existing classes and do not copy their logic.
- Keys written by parallel tasks (`processed`, `errors`, `manual_review`) need a reducer; keys written by one node do not.
- `process_file` returns a file's error instead of raising, so one bad file does not stop the run. It is fixed to `DIRECT`.
- `human_review` interrupts once per file with `{"file", "diff"}`; the caller resumes with `True` or `False`. Anything else asks again. Do not raise on a bad answer: it is saved and replayed, which leaves the run stuck.
- A resumed node runs again from the top, so keep side effects (including logging) out of the code before an `interrupt()`.
- The checkpointer is `InMemorySaver`: every `invoke` needs a `thread_id`, and a paused run is lost when the process exits.
- `scan` refuses an `approved_output_path` that overlaps the input.
- `approve` copies only approved files, through `ApprovedOutputManager`, so the approved folder must be fresh or empty.
- `report` runs last and writes `migration_report.json` to the candidate directory through `MigrationReporter`. Its `provider_records` is always empty: `process_file` does not keep them yet.
- Not built yet: disk checkpoints (#20), tracing (#21) and CLI wiring. The CLI still runs `migration_coordinator.py`.
- Log file names, counts and error types only; never source code, diffs or error messages.

## Invariants

- Never modify the input tree. Candidate and approved directories stay separate from it and from each other, must be fresh, and existing data is never deleted.
- Hook rules (R004, R005) never edit the user's hook function; they add a wrapper that calls it.
- Human review is mandatory. Successful transformation never implies approval.
- When evidence is unclear, leave the source unchanged and add a diagnostic. Do not guess.
- The model never supplies source code or patches. It returns a strict JSON proposal that only authorizes the fixed LibCST edit. Provider or proposal failures fail closed, and M001 still runs.
- Every migration rule traces to a section of the [LangGraph v1 migration guide](https://docs.langchain.com/oss/python/migrate/langgraph-v1) and has tests, including for unsupported shapes.
- Do not add new rules until the current phase's core objectives and exit criteria are met (see `ROADMAP.md`).
- R004 evals (labelled cases, including ones that must be refused, and their scoring) are in scope here. The reusable harness is a separate future project; do not build it in this repository. Repeatable output across smoke-test runs is not evidence of correctness.
- Claim something is implemented only when code and tests support it.

## Working conventions

- MVP first: support the simple, unambiguous shape. For an edge case, leave the source unchanged, flag it, and record it with an example in `UNACCOUNTED_EDGE_CASES.md`; do not build handling for it yet.
- Test first: write the expected input and output, see it fail, make the smallest change, run the full suite.
- Do not commit, push, merge, tag or release without explicit authorization.
- Prefer LibCST edits that preserve formatting and comments.
- Branches are named after the GitHub issue.

## Known limitations and gotchas

- Name matching is not scope-aware, so a local function shadowing `create_react_agent` is renamed too (`UNACCOUNTED_EDGE_CASES.md`).
- Aliased and wildcard imports are unsupported; R003 only handles string-literal `prompt=`.
- `DirectoryScanner` takes every `*.py` under the input, including `.venv/`. `validate-langgraph.sh` creates a `.venv` in its target, so remove it before migrating that directory again.
- Human review, syntax validation and the 0.8 confidence threshold (in `ProposalPolicy`) are fixed in code. Retries are not implemented.
- Reports record per file whether the R004 provider was called (`provider_records`), and an accepted proposal's `risk_flags` (shown to the reviewer), but not the rest of the proposal, its confidence or rejection detail. Files that fail processing have no record.

Where docs and code disagree, trust the code:

- `README.md`, `ROADMAP.md` and ADR-002 still place all migration evaluation in the future harness. The R004 eval scope above supersedes that.

## References

`README.md`, `ROADMAP.md`, `docs/adr/ADR-001-*.md`, `docs/adr/ADR-002-*.md`, `docs/architecture/migration-workflows.md`, `UNACCOUNTED_EDGE_CASES.md`.
