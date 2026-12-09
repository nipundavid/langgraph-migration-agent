# Migration Workflows

This document describes the shared migration lifecycle and the two execution strategies defined by [ADR-002](../adr/ADR-002-llm-assisted-contextual-migration.md), alongside the deterministic rules recorded in [ADR-001](../adr/ADR-001-deterministic-migration-rules.md). The lifecycle and LLM-assisted controls are accepted target architecture; they are not claims that these stages are implemented. Current implementation status is identified below.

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

**Implementation status:** `AnalysisOutcome`, `AnalysisResult`, and `ExecutionStrategy` are implemented contracts carried on each `MigrationResult`. The engine currently classifies the implemented M001 scope as `MIGRATION_REQUIRED`, `NO_MIGRATION_REQUIRED`, or `UNSUPPORTED`; `ANALYSIS_INCONCLUSIVE` is available for future analyzers but is not currently emitted. Eligible files use `DIRECT`. `LLM_ASSISTED` is an enum value for the accepted future design only; no router or LLM execution path exists. The coordinator remains repository-level orchestration and the engine remains the deterministic per-file executor.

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

**Implementation status:** These three focused transformations execute in the documented order after import analysis. `MigrationResult.analysis` identifies the composite migration as `M001` when supported imports require migration; the existing sequence is the logical unit, so there is no additional `MigrationUnit` class. The engine also performs the S1 pre-model-hook diagnostic inspection before R002. This inspection is diagnostic only and does not make S1 an implemented migration.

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
    Y -->|Correctable; retry budget remains| K[Bounded correction using diagnostics]
    K --> P
    Y -->|Invalid or retries exhausted| F[Record failure or uncertainty diagnostic]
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

Proposal/schema validation and policy validation are distinct gates. Checks include schema/version, target and source identity, scenario and operation allowlists, evidence/anchor correspondence, preconditions, and policy constraints. Retries are bounded, observable, and limited to correctable failures grounded in diagnostics and the same validated context. Unsupported constructs, stale source/context, policy violations, and other non-retryable failures do not trigger correction attempts. Every generated candidate goes through the same independent validation and human-review lifecycle as DIRECT output.

**Implementation status (Issue #4 first slice):** R004 now emits a separate `AnalysisResult` with `NO_MIGRATION_REQUIRED`, `MIGRATION_REQUIRED`, `UNSUPPORTED`, or `ANALYSIS_INCONCLUSIVE`. Direct transformation is limited to one resolved, undecorated hook with exactly one required state parameter, a messages return containing `RemoveMessage(id=REMOVE_ALL_MESSAGES)`, and either no `middleware` argument or a literal middleware list. It adds `@before_model`, a `runtime` parameter, and middleware registration through fixed LibCST edits. `llm_input_messages`, ambiguous registrations, unresolved hooks, and reducer shapes without explicit removal do not receive an R004 edit.

`PreModelHookContextBuilder` collects the hook, local helper functions, imports, agent call, evidence identifiers, and SHA-256 source identity. `ProposalPolicy` validates a strict versioned JSON shape, target/source identity, evidence references, and a fixed operation allowlist; application routes only those operation identifiers through the same controlled LibCST transformation. No model provider, LLM invocation, retry loop, or proposal router is implemented yet. The normal `FileProcessor` syntax validation and coordinator candidate diff/review path receive the transformed candidate and diagnostics. This is a tested first slice, not completion of the full ADR-002 LLM workflow.

## Human review and outputs for both strategies

Both execution strategies present the candidate and unified diff, diagnostics, outcome, and relevant provenance for explicit human review. Approval gates inclusion in approved output; rejection keeps the candidate out of approved output and is recorded. Candidate output and approved output remain distinct. The run record should preserve analysis evidence, strategy, validation findings, diagnostics, and reviewer disposition for traceability.

**Current implementation:** `MigrationCoordinator` reviews each successfully processed file using a unified diff and interactive approval/rejection, copies approved files to a separate output directory, and writes a report. The present review loop operates per file and does not yet persist the full ADR-002 analysis/proposal provenance model. This documents the current DIRECT path and the required shared destination for future LLM-assisted candidates.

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
            Engine->>R004: analyze_pre_model_hook(module, imports)
            R004->>R004: Classify hook and check supported shape

            alt R004 migration required
                R004->>CST: Apply controlled transform
                Note over CST: Add @before_model and runtime import<br/>Replace pre_model_hook with middleware
                CST-->>R004: Transformed module
                R004-->>Engine: Migration result + diagnostics
            else Unsupported or inconclusive
                R004-->>Engine: Original module + diagnostics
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

        Coordinator->>Reviewer: review_file(path, diff)
        Reviewer-->>Coordinator: Approved or rejected
    end

    Coordinator->>Approved: create(candidate_dir, approved_dir, decisions)
    Approved-->>Coordinator: Approved files copied

    Coordinator->>Reporter: build(run_result)
    Reporter->>Reporter: Write migration report
    Reporter-->>Coordinator: Report result

    Coordinator-->>CLI: MigrationRunResult
    CLI-->>User: Processed / approved / rejected / failed counts

```

## Harness boundary

Harness remains a future standalone project for migration evaluation and testing. It is outside this repository's implementation scope and is not a package, module, runtime dependency, or deployment component of the Migration Agent.
