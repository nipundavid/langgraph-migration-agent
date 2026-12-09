# LangGraph Migration Agent

A deterministic, review-first migration tool for moving supported pre-1.0 LangGraph Python code to the LangGraph v1 agent API.

**Phase 1 status:** Complete for the explicitly documented R001–R003 migration scope. Phase 1 does not claim behavioural equivalence or enterprise deployment readiness.

## What it does

The tool scans a Python project, identifies supported legacy agent patterns, applies deterministic LibCST transformations, validates the resulting Python syntax, and presents per-file diffs for human approval.

It keeps generated candidates separate from approved deliverables:

- **Candidate output** contains every successfully transformed and syntax-validated file, including files later rejected during review.
- **Approved output** contains only files explicitly approved by the reviewer.
- `migration_report.json` is written to the candidate output directory and records processing, diagnostics, errors, and review outcomes.

The input project is read; migrated files are written to output directories rather than modifying source files in place.

## Migration guide and rule provenance

The **official LangGraph v1 migration guide** is the authoritative starting point for identifying migration changes:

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

## Phase 1 migration rules — released baseline

| Rule | Transformation | Boundary |
| --- | --- | --- |
| R001 | `from langgraph.prebuilt import create_react_agent` → `from langchain.agents import create_agent` | Supported unaliased import; unrelated symbols in mixed imports are retained in their original module |
| R002 | `create_react_agent(...)` → `create_agent(...)` | Only when the supported import was identified in that file |
| R003 | `prompt=` → `system_prompt=` | Only on the supported call and only when the value is a simple string literal |

The engine analyzes imports first, then applies **R001 → R003 → R002**. This order is intentional: R003 identifies the original call name, which R002 subsequently renames.

Unsupported patterns are not guessed at. See [ADR-001](docs/adr/ADR-001-deterministic-migration-rules.md) for the decision, detailed boundaries, and known limitations.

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
uv run langgraph-migrate migrate /path/to/your/langgraph-project
```

The command prompts for approval or rejection of each successfully processed Python file.

Optional explicit destinations:

```bash
uv run langgraph-migrate migrate /path/to/your/langgraph-project \
  --output /path/to/migration-candidates \
  --approved-output /path/to/migration-approved
```

If `--output` is omitted, the candidate directory is created beside the input directory using the name:

```text
<input-directory-name>_migration_output
```

If `--approved-output` is omitted, the approved directory is created beside the input directory using the name:

```text
<input-directory-name>_approved_output
```

The output manager protects the input tree from being selected as the candidate output and asks before replacing an existing candidate output directory. Review the prompt carefully before confirming replacement.

## Understand the outputs

For an input directory named `sample_langgraph_project`, the default layout is:

```text
parent/
├── sample_langgraph_project/                       # Original source; not modified in place
├── sample_langgraph_project_migration_output/      # Candidate output + migration_report.json
└── sample_langgraph_project_approved_output/       # Explicitly approved files only
```

A file can be present in candidate output but absent from approved output if it was rejected. A file with a manual-review diagnostic can still be processed and offered for review if the transformed source passes syntax validation. A failed file is recorded in the report and is not sent for review.

**Use the approved output as the reviewed deliverable.** Do not treat approval as proof of behavioural equivalence: the current validator checks Python syntax, not application runtime behaviour.

## Validate the migrated output against LangChain and LangGraph

For a second check against the target framework packages, keep `validate-langgraph.sh` at the root of the migrated project directory. For the current approved sample on this machine, run:

```bash
cd /Users/nipundavid/workspace/projects/migration-test/approved-after-cert
chmod +x validate-langgraph.sh
./validate-langgraph.sh .
```

The script creates or reuses a `.venv` inside that migrated project directory. It installs the versions pinned in the script by default (`langchain==1.5.3` and `langgraph==1.3.0`), checks their dependency consistency with `pip check`, and verifies imports used by the migration, including `create_agent`, `before_model`, `RemoveMessage`, and `REMOVE_ALL_MESSAGES`. It then parses every project Python file and checks its LangChain/LangGraph imports against the installed packages. This makes stale or unavailable framework imports visible before you try to run the application.

Set `LANGCHAIN_VERSION` and `LANGGRAPH_VERSION` to test another supported pair. `PYTHON_BIN` and `VENV_DIR` can also be set when your Python executable or virtual-environment location differs from the defaults.

This is an environment, syntax, and framework-import check. It does not import or build each application module, call a model, or prove behavioural equivalence. The migrated files may still depend on project-specific `model`, `tools`, credentials, or runtime configuration; validate those with a separate test harness using a stub model before making any live-provider call. Keep this check separate from the Migration Agent's own test suite: it validates the generated application against target dependencies, while `uv run pytest` validates the migration tool.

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
│       └── cli.py
├── tests/
│   ├── e2e/
│   ├── fixtures/
│   ├── migration/
│   ├── reporting/
│   ├── reviewing/
│   ├── validation/
│   ├── test_cli.py
│   ├── test_r002_call_rename.py
│   └── test_r003_prompt_rename.py
├── docs/
│   └── adr/
│       └── ADR-001-deterministic-migration-rules.md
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

The project owner reported all 56 tests passing after CLI integration. A separate real sample-project CLI run processed four Python files, approved all four, and reported zero rejected and zero failed files.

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
- Phase 1 does not include LLM-assisted migration, agent orchestration, resumable workflows, sandboxing, policy enforcement, or enterprise deployment controls.

See ADR-001 and the roadmap before extending the migration scope.


## Target migration architecture and status

The released Phase 1 workflow remains as documented above. The following terms describe the agreed architecture direction; they are not a claim that the Phase 2 workflow is implemented. See [ADR-002](docs/adr/ADR-002-llm-assisted-contextual-migration.md) for the full lifecycle and workflow diagrams.

- **Logical migration unit:** M001 groups the deterministic `create_react_agent` migration and coordinates R001 import, R003 keyword, and R002 call CST operations. The dependency order is R001 → R003 → R002, based on analysis of the original source.
- **Analysis outcome:** MIGRATION_REQUIRED, NO_MIGRATION_REQUIRED, UNSUPPORTED, or ANALYSIS_INCONCLUSIVE.
- **Execution strategy:** DIRECT or LLM_ASSISTED is selected separately from analysis outcome. Scenario-specific evidence determines whether a migration is eligible and safe to propose.
- **Shared completion path:** Both strategies use independent validation, candidate diff and diagnostics, and mandatory human review before approved output.
- **S1 / R004 first slice:** The engine classifies `pre_model_hook` cases and applies fixed LibCST edits only for a narrow explicit message-overwrite pattern. Bounded context and strict proposal/source/evidence/policy validation are implemented. An OpenAI provider adapter is wired through validated settings; retries remain disabled. Model output cannot supply source text or arbitrary edits.
- **Harness:** A future standalone project for migration evaluation/testing, outside this repository and not part of the Migration Agent runtime.

ADR-002 records the accepted architecture direction and the implementation boundary for the current R004 slice. The full Phase 2 LLM workflow remains in progress.


### Optional R004 LLM-assisted proposals

The default execution strategy remains deterministic (`DIRECT`). Set `migration.strategy: LLM_ASSISTED` in `migration-agent.yml` to request the bounded LLM proposal path for supported `pre_model_hook` findings. Configure `llm.provider`, `llm.model`, `llm.base_url`, and `llm.timeout_seconds` there; nested proposal, retry, review, and validation settings are reserved for compatible future configuration. The only provider currently supported is `openai`. Put its credential in `OPENAI_API_KEY` in the environment or a local `.env` file (copy `.env.template` to get started). The settings loader applies process environment overrides over `.env`, then YAML, then defaults. Supported overrides are `LANGGRAPH_MIGRATION_STRATEGY`, `LANGGRAPH_MIGRATION_LLM_PROVIDER`, `LANGGRAPH_MIGRATION_LLM_MODEL`, `LANGGRAPH_MIGRATION_LLM_BASE_URL`, and `LANGGRAPH_MIGRATION_LLM_TIMEOUT_SECONDS`.

Only bounded hook context is sent. The response must satisfy the R004 schema, cite all supplied evidence, and report confidence of at least 0.8. The provider cannot supply source patches: validated proposals authorize only the existing fixed LibCST transformation. Missing provider configuration or rejected/failed proposals leave the R004 hook unchanged and report an inconclusive analysis; deterministic R001–R003 operations still run. Every candidate continues through syntax validation, diff generation, and human review.
