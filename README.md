# LangGraph Migration Agent

A deterministic, review-first migration tool for moving supported pre-1.0 LangGraph Python code to the LangGraph v1 agent API.

**Current status:** Phase 1 is complete. Phase 2 is in progress: R004 covers a narrow `pre_model_hook` to `@before_model` middleware migration with a deterministic transform and an optional, guarded LLM proposal route, and R005 covers a narrow `post_model_hook` to `@after_model` migration deterministically. The callable `prompt` and human-in-the-loop migration scenarios, bounded retries, full provenance reporting, and enterprise deployment controls are not implemented. Phase 3, a [LangGraph workflow](#langgraph-workflow-in-progress) for orchestrating a run, has started.

## What it does

The tool scans a Python project, classifies supported legacy agent patterns, applies deterministic LibCST transformations or—when explicitly configured—uses a bounded LLM proposal to authorize a fixed transformation, validates resulting Python syntax, and presents per-file diffs for human approval.

It keeps generated candidates separate from approved deliverables:

- **Candidate output** contains every successfully transformed and syntax-validated file, including files later rejected during review.
- **Approved output** contains only files explicitly approved by the reviewer.
- `migration_report.json` is written to the candidate output directory and records processing, diagnostics, errors, and review outcomes.

The input project is read; migrated files are written to output directories rather than modifying source files in place.

## Migration guide and rule provenance

The **official LangGraph v1 migration guide** is the authoritative starting point for identifying migration changes. The implementation covers only the rule boundaries listed here; it does not claim general coverage of that guide:

[LangGraph v1 migration guide](https://docs.langchain.com/oss/python/migrate/langgraph-v1)

Every migration rule added to this project must be traceable to the relevant section of this guide (or to another explicitly approved official source where the guide refers elsewhere). The guide is reviewed phase by phase; its entire contents are not assumed to be safely automatable.

Each candidate rule must be assessed for:

- the source API or pattern and its recommended target;
- the exact documentation reference;
- whether it is deterministic, context-dependent, manual, or an environment/dependency change;
- the conditions under which an automated transformation is safe;
- diagnostics for unsupported or ambiguous cases;
- implementation and regression-test coverage.

A documented migration change is not automatically a safe codemod. Complex graph restructuring, behavioural changes, and environment updates must not be rewritten as simple syntax substitutions.

## Supported migration scope

| Rule | Transformation | Boundary |
| --- | --- | --- |
| R001 | `from langgraph.prebuilt import create_react_agent` → `from langchain.agents import create_agent` | Supported unaliased import; unrelated symbols in mixed imports are retained in their original module |
| R002 | `create_react_agent(...)` → `create_agent(...)` | Only when the supported import was identified in that file |
| R003 | `prompt=` → `system_prompt=` | Only on the supported call and only when the value is a simple string literal |

The engine analyzes imports first, then applies **R001 → R003 → R002**. This order is intentional: R003 identifies the original call name, which R002 subsequently renames.

### R004 — `pre_model_hook` to `@before_model`

R004 is an in-progress Phase 2 slice. It classifies hook findings and transforms only the documented narrow contract: one resolved, undecorated hook, exactly one required state parameter, a return shape that explicitly removes messages with `RemoveMessage(id=REMOVE_ALL_MESSAGES)`, and either no existing `middleware` argument or a literal middleware list. The hook function is left exactly as written, so code that calls or imports it keeps working. The transform adds a `<hook>_before_model(state, runtime)` wrapper decorated with `@before_model`, which calls the hook, and registers the wrapper as middleware using fixed LibCST edits. It refuses if that name is already in use. Unsupported or inconclusive shapes are left unchanged and reported diagnostically.

The default strategy is `DIRECT`. An optional `LLM_ASSISTED` strategy can be configured for supported findings; it sends bounded context to the configured OpenAI provider and requires a strict, evidence-backed proposal before authorizing the same fixed transform. The model does not provide source patches. Provider or proposal failures leave the hook unchanged; R001–R003 still run. See [ADR-002](docs/adr/ADR-002-llm-assisted-contextual-migration.md) and [migration workflow documentation](docs/architecture/migration-workflows.md) for boundaries and limitations.

The callable `prompt` and human-in-the-loop scenarios in ADR-002 are not implemented. Unsupported patterns are not guessed at; known gaps are listed in [UNACCOUNTED_EDGE_CASES.md](UNACCOUNTED_EDGE_CASES.md).

### Message helper imports

In every file that gets the `create_react_agent` migration, `RemoveMessage` imported from `langgraph.types` moves to `langchain_core.messages`, and `REMOVE_ALL_MESSAGES` imported from `langgraph.graph` moves to `langgraph.graph.message`. This happens whether or not a hook in the file can be migrated, because the old paths do not import with LangGraph 1.3.0.

### R005 — `post_model_hook` to `@after_model`

Follows "Post-model hook" in the [LangChain v1 migration guide](https://docs.langchain.com/oss/python/migrate/langchain-v1). It is deterministic under both strategies. The hook function is left as written; a `<hook>_after_model(state, runtime)` wrapper decorated with `@after_model` calls it and is registered as middleware.

It applies only when the hook is one top-level, undecorated function taking a single state argument, on one agent with no existing `middleware`, and every `return` is `None` or a literal dict without `jump_to`. Anything else is left unchanged and flagged for manual review.

## Requirements

- Python 3.13 or newer
- [uv](https://docs.astral.sh/uv/)

## Setup

From the repository root:

```bash
uv sync
```

This installs project and development dependencies from `pyproject.toml` and `uv.lock`.

## Run a migration

```bash
uv run langgraph-migrate migrate /path/to/your/langgraph-project \
  --strategy DIRECT
```

The command prompts for approval or rejection of each successfully processed Python file. `--strategy` accepts `DIRECT` or `LLM_ASSISTED`; if omitted, the configured strategy is used. It overrides the configured strategy for this invocation.

Optional explicit destinations:

```bash
uv run langgraph-migrate migrate /path/to/your/langgraph-project \
  --output /path/to/migration-candidates \
  --approved-output /path/to/migration-approved
```

If `--output` is omitted, the candidate directory is created beside the input directory using the name:

```text
<input-directory-name>_migration_output/<run_id>/
```

If `--approved-output` is omitted, the approved directory is created beside the input directory using the name:

```text
<input-directory-name>_approved_output/<run_id>/
```

`<run_id>` is generated for each run, so repeated runs do not collide. Both destinations must be separate from the input. Existing data is never replaced or deleted: the command fails if the candidate path already exists, or if the approved directory exists and is not empty. Choose a fresh directory and run again.

The strategy setting does not make every rule use an LLM. R001–R003 are deterministic under both strategies; `LLM_ASSISTED` applies only to eligible R004 findings and requires a configured provider.

## Understand the outputs

For an input directory named `sample_langgraph_project`, the default layout is:

```text
parent/
├── sample_langgraph_project/                       # Original source; not modified in place
├── sample_langgraph_project_migration_output/
│   └── <run_id>/                                   # Candidate output + migration_report.json
└── sample_langgraph_project_approved_output/
    └── <run_id>/                                   # Explicitly approved files only
```

A file can be present in candidate output but absent from approved output if it was rejected. A file with a manual-review diagnostic can still be processed and offered for review if the transformed source passes syntax validation. A failed file is recorded in the report and is not sent for review.

**Use the approved output as the reviewed deliverable.** Do not treat approval as proof of behavioural equivalence: the current validator checks Python syntax, not application runtime behaviour.

## Validate the migrated output against LangChain and LangGraph

For an optional second check against target framework packages, copy `validate-langgraph.sh` into the migrated project directory and run it against that directory:

```bash
cd /path/to/migrated-project
/path/to/langgraph-migration-agent/validate-langgraph.sh .
```

The script creates or reuses a `.venv` inside the target project. By default it installs the versions pinned in the script and checks dependency consistency with `pip check`. It verifies the target APIs used by supported migrations, parses project Python files, and checks their LangChain/LangGraph imports against the installed packages. Set `LANGCHAIN_VERSION` and `LANGGRAPH_VERSION` to select another package pair.

`PYTHON_BIN` and `VENV_DIR` can also be set when your Python executable or virtual-environment location differs from the defaults.

This is an environment, syntax, and framework-import check. It does not import or build each application module, call a model, or prove behavioural equivalence. The migrated files may still depend on project-specific `model`, `tools`, credentials, or runtime configuration; validate those with a separate test harness using a stub model before making any live-provider call. Keep this check separate from the Migration Agent's own test suite: it validates the generated application against target dependencies, while `uv run pytest` validates the migration tool.

## Run a migration smoke test

The `smoke-test` command runs the normal migration and review workflow, then reruns the previous candidate up to the requested run count. It prompts for human approval or rejection on every run, checks each report against its run results, verifies that the input Python files were not changed, compares adjacent candidate outputs, and prints a unified diff for each rerun.

```bash
uv run langgraph-migrate smoke-test /path/to/your/langgraph-project \
  --output-root /path/to/new-smoke-test-results \
  --runs 3 \
  --strategy LLM_ASSISTED
```

`--runs` is the total number of migrations, including the initial run. It defaults to 2, the minimum needed to check idempotency; every run prompts for human review. Each rerun uses the previous candidate as input, and its diff compares adjacent runs.

The output root must not already exist and must be separate from the input. If omitted, a unique output directory is created beside the input. It contains `run-<n>-candidates` (with that run's `migration_report.json`) and `run-<n>-approved` directories, a `run-<n>-to-<n+1>.diff` for each pair of adjacent runs, and a `summary.json`. Empty diffs mean no further Python source changes. The command exits unsuccessfully if the original Python sources changed, a report is inconsistent, any run has file errors, or any rerun diff is non-empty.

### What to expect

Each run takes the previous run's candidate output as its input, not the approved output, so a file you reject still reaches the next run:

```text
your project ──run 1──▶ run-1-candidates ──run 2──▶ run-2-candidates ──run 3──▶ run-3-candidates
```

- You are asked to approve every processed file on every run. The sample project has 13 files, so three runs means 39 prompts.
- Run 1 does the migration. Later runs should change nothing and show `No changes detected.`
- With `LLM_ASSISTED`, the model is normally called only in run 1, once per eligible hook. After that there is no `create_react_agent` left to migrate, so the reruns do not show how consistently the model answers.
- A model call that fails or is rejected leaves the hook unchanged. It is flagged for manual review, and the test can still pass.

### Reading the console output

Each run ends with its own counts:

| Line | Meaning |
| --- | --- |
| `Processed` | Files read and written to the candidate directory |
| `Approved` / `Rejected` | Your answers |
| `Failed` | Files that could not be processed. Any failure fails the smoke test |
| `Manual review required` | Files with a diagnostic, meaning something was left for you to fix. This does **not** fail the smoke test |

The final lines cover all runs together:

| Line | `PASS` means | If `FAIL` |
| --- | --- | --- |
| `Source preservation` | No Python file in your project was changed, added or removed | Something wrote to the input tree |
| `Report verification` | Each `migration_report.json` matches its run's results | See `report_issues` in `summary.json` for the fields that differ |
| `Idempotency` | No Python differences between adjacent runs, and no failed files | Read the diffs, then each run's `errors` in `summary.json` |
| `Smoke test status` | All three checks above passed | The command exits with code 1 |

**`PASS` does not mean the migrated code is correct.** It does not import or run your code. Check the files listed under manual review, and review the run 1 diffs carefully.

### Reading the output files

| Path | What it holds |
| --- | --- |
| `run-<n>-candidates/` | Everything run `n` produced, plus `migration_report.json` and `migration_run_state.json` |
| `run-<n>-approved/` | Only the files you approved in run `n` |
| `run-<n>-to-<n+1>.diff` | Python changes between two adjacent runs. An empty file is the expected result |
| `summary.json` | Overall `status`, the three checks, and details of each run |

Start with `summary.json`. Then open `run-1-candidates/migration_report.json`:

- `manual_review` lists what still needs your attention, file by file.
- `errors` lists files that could not be processed.
- `provider_records` shows whether the model was called for each processed file. If it was, `proposal_status` is `accepted`, `rejected` or `provider_error`. An accepted proposal also carries `risk_flags`, the model's own unverified warnings. They are shown under the diff when you review the file. If no call was made, `skip_reason` says why:

| `skip_reason` | Meaning |
| --- | --- |
| `no_migration_unit` | No supported `create_react_agent` import, which is normal on reruns |
| `no_hook` | The file has no `pre_model_hook` |
| `hook_not_eligible` | The hook's shape is unsupported or unclear |
| `direct_strategy` | The hook was eligible and `DIRECT` migrated it without a model |
| `provider_not_configured` | `LLM_ASSISTED` was selected without a usable provider |
| `context_error` | The context for the model could not be built |

## LangGraph workflow (in progress)

`src/langgraph_migration_agent/workflow/graph.py` rebuilds the run lifecycle as a LangGraph graph. **The CLI does not use it yet**; `migrate` and `smoke-test` still run through `MigrationCoordinator`.

```mermaid
flowchart LR
    scan -. one task per file .-> process_file
    scan -. no Python files .-> prepare_review
    process_file --> prepare_review
    prepare_review --> human_review
    human_review --> approve
    approve --> report
```

| Node | Does |
| --- | --- |
| `scan` | Checks that the approved folder does not overlap the source, creates the candidate folder and lists Python files |
| `process_file` | Migrates one file; a failure is recorded without stopping the others. `DIRECT` strategy only |
| `prepare_review` | Creates a diff for each migrated file |
| `human_review` | Pauses once per file and records `True` (approve) or `False` (reject) |
| `approve` | Copies only approved files to the approved folder, which must be fresh or empty |
| `report` | Writes `migration_report.json` to the candidate folder |

A run is started with `input_path`, `output_path` and `approved_output_path`, plus a `thread_id` in the config. At each pause the graph returns the file name and its diff under `__interrupt__`; resume with `Command(resume=True)` or `Command(resume=False)`. See [`tests/workflow/test_graph.py`](tests/workflow/test_graph.py) for a complete example.

Not built yet: saving checkpoints to disk (a paused run is lost when the process exits), tracing, and CLI integration. The graph's report does not yet include `provider_records`.

To write the graph diagram to `migration_graph.mmd`:

```bash
uv run python src/langgraph_migration_agent/scripts/draw_graph.py
```

## Architecture at a glance

The implementation is intentionally layered:

- **CLI layer** — accepts user input and wires the migration workflow.
- **Orchestration layer** — coordinates scanning, per-file processing, review, output creation, and reporting.
- **Analysis and rule layer** — uses LibCST to identify supported imports and apply the three deterministic transformations.
- **Validation layer** — checks transformed Python syntax before candidate files are written.
- **Review and reporting layers** — expose diffs, capture human decisions, create approved output, and persist the run report.

### End-to-end migration sequence

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant CLI
    participant Coordinator
    participant Output as OutputManager
    participant Scanner as DirectoryScanner
    participant Processor as FileProcessor
    participant Engine as MigrationEngine
    participant Validator as SyntaxValidator
    participant Reviewer as HumanReviewer
    participant Approved as ApprovedOutputManager
    participant Reporter as MigrationReporter

    User->>CLI: migrate(input, candidate, approved)
    CLI->>Coordinator: migrate(...)
    Coordinator->>Output: prepare candidate directory
    Output-->>Coordinator: candidate path
    Coordinator->>Scanner: scan input recursively
    Scanner-->>Coordinator: relative Python file paths

    loop Each discovered Python file
        Coordinator->>Processor: process(source, candidate)
        Processor->>Engine: migrate(source code)
        Engine->>Engine: Parse + analyze imports
        Engine->>Engine: Apply R001 → R003 → R002
        Engine-->>Processor: migrated code + diagnostics
        Processor->>Validator: validate migrated code
        alt Syntax valid
            Validator-->>Processor: valid
            Processor->>Processor: Write candidate file
            Processor-->>Coordinator: diagnostics / success
        else Syntax invalid or processing exception
            Validator-->>Processor: validation failure
            Processor-->>Coordinator: file error
        end
    end

    loop Each successfully processed file
        Coordinator->>Reviewer: show unified diff
        Reviewer-->>Coordinator: approve / reject
    end

    Coordinator->>Approved: copy explicitly approved files
    Approved-->>Coordinator: approved output prepared
    Coordinator->>Reporter: build and write run report
    Reporter-->>Coordinator: migration_report.json
    Coordinator-->>CLI: MigrationRunResult
    CLI-->>User: summary and output locations
```

The candidate directory retains all successfully transformed, syntax-valid files. The approved directory receives only files explicitly approved during review. Per-file failures are recorded and do not prevent later files from being attempted.

## Project structure

```text
langgraph-migration-agent/
├── src/
│   └── langgraph_migration_agent/
│       ├── analysis/
│       │   └── import_analyzer.py
│       ├── migration/
│       │   ├── directory_scanner.py
│       │   ├── diff_generator.py
│       │   ├── file_processor.py
│       │   ├── migration_coordinator.py
│       │   ├── migration_engine.py
│       │   ├── migration_result.py
│       │   ├── migration_run_result.py
│       │   └── output_manager.py
│       ├── reporting/
│       │   ├── migration_report.py
│       │   └── migration_reporter.py
│       ├── reviewing/
│       │   ├── approved_output_manager.py
│       │   ├── file_review_decision.py
│       │   └── human_reviewer.py
│       ├── rules/
│       │   ├── r001_import_migration.py
│       │   ├── r002_call_rename.py
│       │   └── r003_prompt_rename.py
│       ├── validation/
│       ├── workflow/
│       │   └── graph.py
│       ├── scripts/
│       │   └── draw_graph.py
│       └── cli.py
├── tests/
│   ├── e2e/
│   ├── fixtures/
│   ├── migration/
│   ├── reporting/
│   ├── reviewing/
│   ├── validation/
│   ├── workflow/
│   ├── test_cli.py
│   ├── test_r002_call_rename.py
│   └── test_r003_prompt_rename.py
├── docs/
│   ├── architecture/
│   │   └── migration-workflows.md
│   └── adr/
│       ├── ADR-001-deterministic-migration-rules.md
│       └── ADR-002-llm-assisted-contextual-migration.md
├── pyproject.toml
├── uv.lock
├── ROADMAP.md
└── README.md
```

**How the code is organized:** `MigrationCoordinator` is the run-level orchestrator. It delegates file discovery and per-file transformation to the migration package. `MigrationEngine` uses `ImportAnalyzer` and the rule transformers. Review and reporting are separate packages so that migration, approval, and run evidence remain distinct responsibilities.

## Development and tests

Install the project and development dependencies:

```bash
uv sync
```

Run the complete test suite:

```bash
uv run pytest
```

Run tests by area when iterating:

```bash
uv run pytest tests/test_r002_call_rename.py
uv run pytest tests/test_r003_prompt_rename.py
uv run pytest tests/migration/
uv run pytest tests/reviewing/
uv run pytest tests/reporting/
uv run pytest tests/validation/
uv run pytest tests/workflow/
uv run pytest tests/e2e/
```

### Why test-driven development (TDD)?

This project performs automated source-code transformations. A small incorrect rewrite can silently alter application behaviour or produce a migration that looks plausible but is wrong. We therefore emphasize a test-first workflow:

1. **Define the expected source transformation** — write the input and expected output for a migration rule or edge case.
2. **Prove the current implementation fails that expectation** — establish that the test detects the missing behaviour.
3. **Implement the smallest deterministic change** — keep the transformation narrow and aligned with the documented rule.
4. **Run focused tests, then the full suite** — catch both local regressions and interactions with the rest of the pipeline.

TDD is especially valuable here because it gives each migration rule an executable contract, protects previously supported syntax patterns as new cases are added, and makes deterministic behaviour repeatable. Tests also document what the tool intentionally does not transform.

The test strategy is layered: rule-level tests validate exact code rewrites; component tests validate scanning, processing, validation, review, and reporting; integration/E2E tests validate the complete migration workflow across a sample project.

Historical baseline: the project owner reported all 56 tests passing after CLI integration and a sample-project run processing four Python files. Consult the current test suite and report from each run for current verification results.

## Code map

| Area | Important files | Responsibility |
| --- | --- | --- |
| CLI | `src/langgraph_migration_agent/cli.py` | Typer command and dependency wiring |
| Migration orchestration | `migration/migration_coordinator.py` | Coordinates scanning, per-file processing, review, approved output, and reporting |
| Output safety | `migration/output_manager.py` | Prepares candidate output and applies path/replacement safeguards |
| Discovery and file processing | `migration/directory_scanner.py`, `migration/file_processor.py` | Recursively discovers Python files and processes each file |
| Migration engine | `migration/migration_engine.py`, `migration/migration_result.py` | LibCST parse/analyze/transform pipeline and per-file result |
| Import analysis | `analysis/import_analyzer.py` | Identifies supported unaliased imports |
| Rules | `rules/r001_import_migration.py`, `rules/r002_call_rename.py`, `rules/r003_prompt_rename.py` | Deterministic source transformations |
| Syntax validation | `validation/` | Validates transformed Python syntax before writing |
| Review | `migration/diff_generator.py`, `reviewing/` | Generates diffs, captures decisions, and creates approved output |
| Reporting | `reporting/` | Builds and writes `migration_report.json` |
| LangGraph workflow | `workflow/graph.py` | Graph version of the run lifecycle; not yet used by the CLI |
| Tests | `tests/` | Rule, component, integration, and E2E coverage |

## Documentation

- [Official LangGraph v1 migration guide](https://docs.langchain.com/oss/python/migrate/langgraph-v1) — upstream reference used to inventory and validate migration-rule candidates.
- [ADR-001: Phase 1 architecture and migration decision](docs/adr/ADR-001-deterministic-migration-rules.md) — Phase 1 architecture, deterministic migration decisions, execution workflow, and operational boundaries.
- [ADR-002: LLM-assisted contextual migration](docs/adr/ADR-002-llm-assisted-contextual-migration.md) — accepted target architecture and Phase 2 implementation boundaries.
- [Project roadmap](ROADMAP.md) — phase objectives, core deliverables, deferred rule-expansion milestones, and exit criteria.
- [Unaccounted edge cases](UNACCOUNTED_EDGE_CASES.md) — known deferred cases and follow-up test ideas.

## Current limitations

- Aliased `create_react_agent` imports are not migrated.
- R003 does not rename `prompt=` when its value is a variable, call, or other non-string-literal expression.
- Import analysis is not scope-aware; a local parameter or declaration shadowing `create_react_agent` can be incorrectly treated as the imported function by R002/R003. This is documented and deferred.
- Existing target-import detection, duplicate-import prevention, and import merging are deferred.
- Syntax validation does not establish runtime or behavioural correctness.
- Phase 2 currently supports only the R004 `pre_model_hook` and R005 `post_model_hook` slices described above. R004 proposal and validation provenance is not fully persisted in the JSON report; retries, the callable `prompt` and human-in-the-loop scenarios, resumable agent orchestration (the LangGraph workflow is partial and keeps checkpoints in memory only), sandboxing, policy enforcement, and enterprise deployment controls are not implemented.

See ADR-001 and the roadmap before extending the migration scope.


## Target migration architecture and status

Phase 1 remains the released deterministic baseline. R004 is the implemented first slice of Phase 2; the full Phase 2 scope remains in progress. See [ADR-002](docs/adr/ADR-002-llm-assisted-contextual-migration.md) and [migration workflow documentation](docs/architecture/migration-workflows.md) for current behavior and target lifecycle.

- **Logical migration unit:** M001 groups the deterministic `create_react_agent` migration and coordinates R001 import, R003 keyword, and R002 call CST operations. The dependency order is R001 → R003 → R002, based on analysis of the original source.
- **Analysis outcome:** MIGRATION_REQUIRED, NO_MIGRATION_REQUIRED, UNSUPPORTED, or ANALYSIS_INCONCLUSIVE.
- **Execution strategy:** DIRECT or LLM_ASSISTED is selected separately from analysis outcome. Scenario-specific evidence determines whether a migration is eligible and safe to propose.
- **Shared completion path:** Both strategies use independent validation, candidate diff and diagnostics, and mandatory human review before approved output.
- **S1 / R004 first slice:** The engine classifies `pre_model_hook` cases and applies fixed LibCST edits only for a narrow explicit message-overwrite pattern. Bounded context and strict proposal/source/evidence/policy validation are implemented. An OpenAI provider adapter is wired through validated settings; retries remain disabled. Model output cannot supply source text or arbitrary edits.
- **Harness:** A future standalone project for migration evaluation/testing, outside this repository and not part of the Migration Agent runtime.

ADR-002 records the accepted architecture direction and the implementation boundary for the current R004 slice. Only `pre_model_hook` to `@before_model` is currently supported among the Phase 2 scenarios; bounded retries, full proposal/validation/review provenance persistence, and the other scenarios remain future work.


### Optional R004 LLM-assisted proposals

The default execution strategy remains deterministic (`DIRECT`). Set `migration.strategy: LLM_ASSISTED` in `migration-agent.yml` to request the bounded LLM proposal path for supported `pre_model_hook` findings. Configure `llm.provider`, `llm.model`, `llm.base_url`, and `llm.timeout_seconds` there; Human review, syntax validation and the 0.8 proposal confidence threshold are fixed in code and not configurable. The only provider currently supported is `openai`. Put its credential in `OPENAI_API_KEY` in the environment or a local `.env` file (copy `.env.template` to get started). The settings loader applies process environment overrides over `.env`, then YAML, then defaults. Supported overrides are `LANGGRAPH_MIGRATION_STRATEGY`, `LANGGRAPH_MIGRATION_LLM_PROVIDER`, `LANGGRAPH_MIGRATION_LLM_MODEL`, `LANGGRAPH_MIGRATION_LLM_BASE_URL`, and `LANGGRAPH_MIGRATION_LLM_TIMEOUT_SECONDS`.

Only bounded hook context is sent. The response must satisfy the R004 schema, cite all supplied evidence, and report confidence of at least 0.8. The provider cannot supply source patches: validated proposals authorize only the existing fixed LibCST transformation. Missing provider configuration or rejected/failed proposals leave the R004 hook unchanged and report an inconclusive analysis; deterministic R001–R003 operations still run. Every candidate continues through syntax validation, diff generation, and human review.
