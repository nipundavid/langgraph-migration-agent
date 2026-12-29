# Migration Workflows

This document describes the shared migration lifecycle and the two execution strategies defined by [ADR-002](../adr/ADR-002-llm-assisted-contextual-migration.md), alongside the deterministic rules recorded in [ADR-001](../adr/ADR-001-deterministic-migration-rules.md). The lifecycle is the accepted target architecture. The implementation-status notes identify which parts are currently supported; future controls and scenarios remain design requirements, not product capabilities.

## Shared lifecycle and analysis outcomes

Analysis outcomes describe what the source evidence establishes. They are separate from execution strategy, proposal status, validation, and human review.

```mermaid
flowchart TD
    A[Discover source and logical migration units] --> B[Run scenario-specific static analysis]
    B --> C{Analysis outcome}
    C -->|NO_MIGRATION_REQUIRED| N[Record evidence; finish unchanged]
    C -->|UNSUPPORTED| U[Record unsupported diagnostic and evidence]
    C -->|ANALYSIS_INCONCLUSIVE| I[Record uncertainty or missing evidence]
    C -->|MIGRATION_REQUIRED| D{Select execution strategy}
    D -->|DIRECT| T[Run deterministic migration unit]
    D -->|LLM_ASSISTED| L[Build bounded context and request proposal]
    T --> V[Shared independent validation]
    L --> V
    V --> P[Produce candidate, diff, diagnostics, and provenance]
    N --> R[Record outcome in run report]
    U --> R
    I --> R
    P --> H[Mandatory human review]
    H -->|Approve| O[Write approved output]
    H -->|Reject| X[Retain candidate; record rejection]
    O --> R
    X --> R
```

- **MIGRATION_REQUIRED** — evidence supports an in-scope migration. It proceeds to the selected strategy.
- **NO_MIGRATION_REQUIRED** — the scenario is understood and no in-scope legacy pattern is present; no transformation runs.
- **UNSUPPORTED** — a candidate is recognized, but its construct or semantics fall outside the supported contract. Emit an actionable diagnostic and do not automatically rewrite it.
- **ANALYSIS_INCONCLUSIVE** — the available evidence cannot establish applicability or a safe transformation. Record what is missing or conflicting; do not guess.

Only `MIGRATION_REQUIRED` reaches transformation. `DIRECT` and `LLM_ASSISTED` are execution strategies, not outcomes. All successful candidate transformations converge on independent validation, review artifacts, and a human decision before approved output. A validation pass is not approval, and approval does not prove behavioral equivalence.

**Implementation status:** `AnalysisOutcome`, `AnalysisResult`, and `ExecutionStrategy` are carried on each `MigrationResult`. The engine supports `DIRECT` and opt-in `LLM_ASSISTED` execution for supported R004 findings; R005 is deterministic under both. The latter constructs bounded context, invokes a configured provider, enforces the strict proposal schema plus evidence and confidence thresholds, then applies the same fixed LibCST transform. Provider or proposal failures leave the hook unchanged and mark R004 inconclusive; R001–R003 continue deterministically. The coordinator remains repository-level orchestration and the engine remains the per-file executor.

## DIRECT strategy: composite logical migration M001

M001 is the auditable logical migration unit for the `create_react_agent` migration. It coordinates the focused R001–R003 operations; it does not replace their identifiers or individual responsibilities. Analysis evidence is collected from the original source before transformations and shared with eligible operations.

```mermaid
flowchart TD
    S[Original Python source] --> P[Parse with LibCST]
    P --> A[Analyze original imports and candidate calls]
    A --> M[M001 logical migration]
    M --> R1[R001: migrate supported import]
    R1 --> R3[R003: rename eligible prompt keyword]
    R3 --> R2[R002: rename supported call]
    A -. original-source evidence .-> R1
    A -. original-source evidence .-> R3
    A -. original-source evidence .-> R2
    R2 --> C[Candidate source and diagnostics]
    C --> V[Shared validation, diff, and mandatory review]
```

The order is **R001 → R003 → R002**. R003 runs while the call still has its original name; R002 runs afterward. R001 migrates the supported import, R003 renames `prompt=` to `system_prompt=` for supported string-literal values, and R002 renames eligible calls. Unsupported or ineligible operations leave source unchanged and provide diagnostics where appropriate. See ADR-001 for supported patterns and limits.

**Implementation status:** These three focused transformations execute in the documented order after import analysis. `MigrationResult.analysis` identifies the composite migration as `M001` when supported imports require migration; the existing sequence is the logical unit, so there is no additional `MigrationUnit` class. R004 and R005 are analyzed on the original module and their edits are applied before R001. Both run only when M001 applies. A final check flags `prompt`, `pre_model_hook` or `post_model_hook` left on `create_agent`.

## LLM_ASSISTED strategy: S1 `pre_model_hook` to `@before_model`

S1 is the contextual migration scenario defined by ADR-002. Static analysis gathers evidence about the hook registration and function reference, inputs, state/message handling, return shape, decorators, and surrounding agent construction. The model receives only bounded, scenario-specific context and proposes typed operations. The host validates and applies only policy-allowed operations through a controlled LibCST transformer; model-authored source text is never treated as an arbitrary patch.

```mermaid
flowchart TD
    S[Source with pre_model_hook candidate] --> A[Static S1 analysis and evidence]
    A --> Q{Analysis outcome}
    Q -->|NO_MIGRATION_REQUIRED| N[Record no-op]
    Q -->|UNSUPPORTED| U[Record boundary diagnostic]
    Q -->|ANALYSIS_INCONCLUSIVE| I[Record missing or conflicting evidence]
    Q -->|MIGRATION_REQUIRED| C[Build bounded S1 context]
    C --> P[Request versioned structured proposal]
    P --> X[Validate schema, source identity, anchors, and evidence]
    X --> Y[Validate policy and allowlisted operations]
    Y -->|Invalid, unavailable, or insufficient| F[Record uncertainty diagnostic]
    Y -->|Valid| T[Controlled LibCST transformer]
    T --> V[Shared independent validation]
    V --> D[Generate candidate, diff, and diagnostics]
    D --> H[Mandatory human review]
    H --> O[Approved output or recorded rejection]
    N --> Z[Record outcome]
    U --> Z
    I --> Z
    F --> Z
```

Proposal validation checks schema/version, target and source identity, scenario and operation allowlists, evidence correspondence, and policy constraints. Bounded retry/correction remains a separate milestone. Unsupported constructs, stale source/context, provider failures, and invalid or insufficient proposals fail closed. Every generated candidate goes through the same independent syntax validation and human-review lifecycle as DIRECT output. The current run report does not yet persist the complete analysis, proposal, validation, and review provenance model described by the target architecture.

**Implementation status (Issue #4):** R004 now emits a separate `AnalysisResult` with `NO_MIGRATION_REQUIRED`, `MIGRATION_REQUIRED`, `UNSUPPORTED`, or `ANALYSIS_INCONCLUSIVE`. Direct transformation is limited to one resolved, undecorated hook with exactly one required state parameter, a messages return containing `RemoveMessage(id=REMOVE_ALL_MESSAGES)`, and either no `middleware` argument or a literal middleware list. It leaves the hook unchanged, adds a `<hook>_before_model` wrapper decorated with `@before_model` that calls it, and registers the wrapper as middleware through fixed LibCST edits. `llm_input_messages`, ambiguous registrations, unresolved hooks, and reducer shapes without explicit removal do not receive an R004 edit.

`PreModelHookContextBuilder` collects the hook, local helper functions, imports, agent call, evidence identifiers, and SHA-256 source identity. `ProposalPolicy` validates a strict versioned JSON shape, target/source identity, exact evidence, minimum confidence, bounded response size, and a fixed operation allowlist; application routes only those operation identifiers through the same controlled LibCST transformation. The opt-in provider route is configured by environment and provider failures leave the R004 hook unchanged with an inconclusive result. The normal `FileProcessor` syntax validation and coordinator candidate diff/review path receive successful candidates and diagnostics. Bounded retry/correction, full provenance persistence, and broader hook semantics remain separate work.

## Deterministic R005: `post_model_hook` to `@after_model`

R005 follows "Post-model hook" in the [LangChain v1 migration guide](https://docs.langchain.com/oss/python/migrate/langchain-v1). It does not use a model: for the supported shape the edit is mechanical.

The hook function is left unchanged. A `<hook>_after_model` wrapper calls it and is registered as middleware. The hook must be one top-level, undecorated function taking a single state argument, on one agent with no existing `middleware`, and every `return` must be `None` or a literal dict without `jump_to`. Anything else is left as written and flagged. Known gaps are in [UNACCOUNTED_EDGE_CASES.md](../../UNACCOUNTED_EDGE_CASES.md).

## Human review and outputs for both strategies

The target architecture calls for review of candidate diffs, diagnostics, outcomes, and provenance. Approval gates inclusion in approved output; rejection keeps the candidate out of approved output and is recorded. Candidate output and approved output remain distinct. The run record should preserve analysis evidence, strategy, validation findings, diagnostics, and reviewer disposition for traceability.

**Current implementation:** `MigrationCoordinator.migrate()` writes candidates and diffs, saves the run state and pauses. The CLI asks for a decision on each file and passes them to `resume()`, the only approval path, which copies approved files to a separate output directory and writes a report. The per-file review path is shared by DIRECT and LLM_ASSISTED candidates. The JSON report records per file whether the R004 provider was called, and why not (`provider_records`); it does not yet persist full analysis, proposal, and validation provenance. The R004 LLM route is opt-in and limited to the one supported hook shape described above.

```mermaid

sequenceDiagram
    actor User
    participant CLI
    participant Coordinator as MigrationCoordinator
    participant Scanner as DirectoryScanner
    participant Processor as FileProcessor
    participant Engine as MigrationEngine
    participant Analyzer as ImportAnalyzer
    participant R004 as PreModelHookMigration
    participant R005 as PostModelHookMigration
    participant CST as LibCST Transformer
    participant Validator as SyntaxValidator
    participant Diff as DiffGenerator
    participant Reviewer as HumanReviewer
    participant Approved as ApprovedOutputManager
    participant Reporter as MigrationReporter

    User->>CLI: langgraph-migrate migrate <input>
    CLI->>Coordinator: migrate(input_path, output_path)

    Coordinator->>Scanner: scan(input_path)
    Scanner-->>Coordinator: Python file paths

    loop For each Python file
        Coordinator->>Processor: process(input_file, candidate_file)
        Processor->>Engine: migrate(source_code)

        Engine->>Analyzer: analyze imports
        Analyzer-->>Engine: Import analysis result

        alt Migration required
            Engine->>R005: analyze_post_model_hook(original_module, imports)
            R005-->>Engine: Finding + diagnostics
            Engine->>R004: analyze_pre_model_hook(module, imports)
            R004->>R004: Classify hook and check supported shape

            alt R004 migration required
                R004->>CST: Apply controlled transform
                Note over CST: Add @before_model wrapper and import<br/>Replace pre_model_hook with middleware
                CST-->>R004: Transformed module
                R004-->>Engine: Migration result + diagnostics
            else Unsupported or inconclusive
                R004-->>Engine: Original module + diagnostics
            end

            opt R005 migration required
                Engine->>R005: apply_post_model_hook(module)
                R005-->>Engine: Module with after_model wrapper
            end

            Engine->>Engine: Apply R001, R003, and R002
        else No migration required or unsupported imports
            Engine->>Engine: Preserve original source + diagnostics
        end

        Engine-->>Processor: MigrationResult

        Processor->>Validator: validate(candidate_code)
        Validator-->>Processor: Validation result

        alt Syntax valid
            Processor->>Processor: Write candidate file
            Processor-->>Coordinator: Processing result
        else Syntax invalid
            Processor-->>Coordinator: Processing failure
        end
    end

    loop For each successfully processed file
        Coordinator->>Diff: generate(original, candidate)
        Diff-->>Coordinator: Unified diff
    end

    Coordinator-->>CLI: Paused, pending reviews
    CLI->>User: Show each diff
    User-->>CLI: Approve or reject
    CLI->>Coordinator: resume(candidate_dir, decisions)
    Coordinator->>Reviewer: review_file(path, diff, approved)
    Reviewer-->>Coordinator: Review decision

    Coordinator->>Approved: create(candidate_dir, approved_dir, decisions)
    Approved-->>Coordinator: Approved files copied

    Coordinator->>Reporter: build(run_result)
    Reporter-->>Coordinator: MigrationReport
    Coordinator->>Reporter: write(report, candidate_dir)

    Coordinator-->>CLI: MigrationRunResult
    CLI-->>User: Processed / approved / rejected / failed counts

```

## Harness boundary

Labelled R004 evaluation cases and their scoring belong in this repository (none exist yet). The reusable harness remains a future standalone project. It is outside this repository's implementation scope and is not a package, module, runtime dependency, or deployment component of the Migration Agent.
