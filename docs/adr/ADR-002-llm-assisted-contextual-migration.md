# ADR-002: LLM-Assisted Contextual Migration for Phase 2

**Status:** Accepted — R004 (`pre_model_hook`) direct and opt-in proposal routes and R005 (`post_model_hook`) deterministic route implemented; callable `prompt`, HITL and the remaining controls are in progress
**Date:** 8 December 2026  
**Decision:** Introduce an LLM-assisted migration proposal workflow for contextual LangGraph v1 migrations while retaining the deterministic Phase 1 engine as the foundation.

## 1. Context

Phase 1 established a deterministic migration workflow using LibCST and a limited set of documented rules (ADR-001). Deterministic transformations are predictable and testable, but they cannot safely cover migration patterns whose target implementation depends on surrounding code, callback behavior, graph structure, or human intent.

Phase 2 will extend the migration agent to handle contextual migration scenarios. The project must remain suitable for enterprise use: changes must be inspectable, validated, traceable, and subject to human review. An LLM suggestion must not be treated as proof of behavioral equivalence.

Phase 2 covers these four migration scenarios:

1. `pre_model_hook` to `@before_model` middleware.
2. `post_model_hook` to `@after_model` middleware.
3. Callable `prompt` to `@dynamic_prompt` middleware.
4. Human-in-the-loop (HITL) schemas and decision contracts.

The exact HITL mappings must be established from authoritative LangGraph v1 migration documentation before implementation. The agent must not infer that similarly named types or contracts are interchangeable.

## 2. Decision

We will add an LLM-assisted contextual migration path that produces migration proposals rather than directly modifying source files in place.

The Phase 2 workflow will:

1. Identify candidate migration patterns and collect the relevant source context.
2. Construct a bounded, scenario-specific migration request.
3. Ask a configured LLM to produce a structured migration proposal.
4. Parse and validate the proposal against a defined schema.
5. Materialize the proposed change into an isolated candidate output.
6. Run applicable structural, syntax, and migration validations.
7. Produce diagnostics, a diff, and review metadata.
8. Require human review before a proposal is accepted or applied to the user's source.

Phase 1 deterministic rules remain available and unchanged. The contextual path must integrate with the existing migration pipeline rather than bypassing its output, validation, and review responsibilities.

## 3. Architectural Principles

### 3.1 Proposal-first; no autonomous source rewrite

LLM-generated changes are proposals. The system must not silently overwrite original files or automatically declare a migration complete.

### 3.2 Structured output

The LLM response must conform to a versioned, machine-readable proposal contract. Unstructured free-form output must not be applied as a source transformation.

At minimum, a proposal should identify:

- Scenario/rule identifier.
- Target file and relevant source range or edit representation.
- Proposed change.
- Rationale and assumptions.
- Confidence or uncertainty signal, where supported.
- Validation status and diagnostics.
- Review status.

The concrete schema and edit representation are implementation decisions to be specified during design and must support deterministic parsing and validation.

### 3.3 Bounded context

Only the source and project context needed for the candidate migration should be provided to the model. Context selection must be explicit and reproducible where practical.

### 3.4 Validation is independent of model output

A model's claims about correctness must not be trusted as validation results. The application must independently parse and validate the candidate output. Syntax validity alone does not establish semantic or behavioral equivalence.

### 3.5 Human review and traceability

The candidate diff, scenario identifier, model/provider configuration, proposal, validation findings, and reviewer disposition must be available for audit and troubleshooting, subject to the project's data-handling policy.

### 3.6 Fail safely

If model invocation, structured parsing, candidate generation, or validation fails, the original source remains unchanged. The failure is surfaced as a diagnostic or an unsuccessful proposal state; it must not be silently discarded.

### 3.7 Scenario-specific instructions

Each migration scenario must have its own documented prompt/instruction set, eligibility criteria, known limitations, and tests. A generic prompt must not assume all four migrations are equivalent.

## 4. Scope

### In scope

- An extensible contextual migration proposal workflow.
- Structured proposal representation and validation.
- Isolated candidate generation and diff presentation.
- Integration with the existing migration coordinator/pipeline.
- Scenario-specific migration instructions for the four scenarios listed in Section 1.
- Human-review disposition and diagnostics.
- Tests for successful proposals, malformed model output, ambiguity, validation failures, and preservation of original source.

### Out of scope

- Guaranteeing behavioral equivalence or automatically proving semantic correctness.
- Automatically applying LLM proposals to original source files without review.
- Expanding the Phase 1 deterministic rules as part of this ADR.
- Unbounded repository-wide context ingestion.
- Automatic resolution of ambiguous migration intent.
- Finalizing HITL mappings without documentation-based verification.
- Introducing unrelated migration scenarios.

## 5. Migration Scenario Boundaries

### 5.1 `pre_model_hook` → `@before_model`

The proposal must account for the legacy hook's behavior and the target middleware contract. It must identify relevant inputs, state/message handling, and return behavior from the available code. Ambiguous or unsupported behavior must be flagged for review.

### 5.2 `post_model_hook` → `@after_model`

The proposal must account for the legacy hook's behavior and the target middleware contract, including relevant model-response handling. It must not assume a direct textual rename is sufficient.

**Implemented as R005, deterministic only.** For the supported shape the mapping is mechanical, so there is no judgement for a model to make and no scenario instruction set. A hook qualifies when it is one top-level, undecorated function taking a single state argument, on one agent with no existing `middleware`, and every `return` is `None` or a literal dict without `jump_to`. Source: "Post-model hook" in the LangChain v1 migration guide.

### 5.3 Callable `prompt` → `@dynamic_prompt`

The proposal must inspect the callable's behavior and required context to suggest a dynamic-prompt middleware implementation. Nontrivial dependencies, side effects, or unresolved inputs must be reported as assumptions or review findings.

### 5.4 HITL schemas and decision contracts

This scenario covers migration of legacy HITL schemas and decision contracts to their documented v1 equivalents. Exact source-to-target mappings, compatibility conditions, and transformations must be verified against the official migration documentation and recorded in scenario-specific design notes before implementation. The LLM must not invent mappings.

## 6. Error and Review Outcomes

A proposal should be distinguishable at least as:

- **Proposed:** structured candidate generated; not yet validated.
- **Validated:** candidate passed the applicable automated checks; not yet approved.
- **Needs review:** ambiguity, unsupported constructs, or validation findings require a reviewer.
- **Rejected:** reviewer declined the proposal.
- **Accepted:** reviewer approved the candidate.
- **Failed:** proposal generation or processing could not complete.

The implementation may refine these statuses, but must preserve the distinction between model generation, automated validation, and human acceptance.

## 7. Security and Operational Considerations

- Model/provider credentials must be supplied through the application's configured secret-management mechanism, not embedded in source or migration artifacts.
- Source code sent to a model is a data boundary; provider selection, data handling, and logging must follow the project's policy.
- Logs must avoid unnecessarily duplicating sensitive source code or secrets.
- Model calls should have explicit timeout and failure handling.
- Reproducibility metadata should record the provider/model identifier and relevant prompt/schema versions where feasible.
- The workflow must not execute migrated code as part of proposal generation or validation unless a separately approved sandboxed test design exists.

## 8. Consequences

### Positive

- Enables migrations that require code context and structural reasoning.
- Keeps deterministic Phase 1 behavior stable.
- Makes model-generated changes reviewable and auditable.
- Provides an extensible foundation for additional contextual migration scenarios.

### Negative

- Model output can be incorrect, incomplete, or non-deterministic.
- The workflow adds latency, provider costs, and operational configuration.
- Validation and review are more complex than deterministic source rewriting.
- Behavioral equivalence cannot be guaranteed by this workflow alone.

### Risks and mitigations

| Risk | Mitigation |
|---|---|
| LLM proposes an incorrect migration | Isolated candidate, independent validation, mandatory human review |
| Output does not match the proposal schema | Strict parsing; reject or mark failed; preserve original source |
| Insufficient or excessive source context | Explicit bounded context construction; scenario-specific requirements |
| HITL mapping is hallucinated or inaccurate | Verify exact mappings against authoritative documentation before implementation |
| Candidate is syntactically valid but behaviorally wrong | Clearly communicate validation limits; require reviewer assessment and appropriate tests |
| Provider failure or timeout | Fail safely and emit actionable diagnostics |

## 9. Acceptance Criteria

Phase 2 is considered ready for implementation completion when:

- The contextual proposal workflow is integrated without regressing Phase 1 deterministic migrations.
- Proposals are structured, versioned, and validated before candidate materialization.
- Candidate output is isolated from original source files.
- The four agreed scenarios are represented by scenario-specific eligibility rules and instructions.
- HITL mappings are documented with authoritative references before their transformer/proposal behavior is finalized.
- Validation findings, diffs, and review disposition are surfaced.
- Automated tests cover happy paths, malformed outputs, ambiguity, failures, and source preservation.
- Documentation explicitly states that automated checks do not guarantee behavioral equivalence.


## 10. Agreed logical migration and execution model

This section records the agreed target architecture and current implementation status. Requirements labeled as target behavior are not claims of implementation. ADR-001 remains the historical source of truth for the released Phase 1 implementation.

### 10.1 Logical migration units and scenario evidence

A logical migration unit is the user-visible, auditable migration being analyzed and reviewed. **M001** is the composite logical migration for the Phase 1 `create_react_agent` migration. M001 coordinates three focused LibCST operations:

| Operation | Responsibility | Dependency |
| --- | --- | --- |
| R001 | Migrate the supported import to `langchain.agents` | Uses import evidence collected from the original source. |
| R003 | Rename eligible `prompt=` keywords to `system_prompt=` | Runs while calls still have the original `create_react_agent` name; only string-literal values qualify. |
| R002 | Rename eligible `create_react_agent(...)` calls to `create_agent(...)` | Runs after R003; eligibility uses the original import analysis. |

M001 is a composite migration unit, not a new rule replacing R001–R003. The operations remain independently scoped, testable, and traceable. The deterministic transformer owns their ordering and passes the same original-source analysis evidence to the operations. The dependency order is **R001 → R003 → R002**; R003 must precede R002 because it matches the original call name. Import analysis occurs before any rewrite. An ineligible operation leaves source unchanged and contributes a diagnostic; it does not authorize a guessed rewrite.

Analysis is scenario-specific. Each scenario defines its own eligibility conditions and evidence requirements, such as matched imports and call arguments for M001, or hook inputs, state/message access, return shape, decorators, and surrounding agent construction for S1. The analysis record must identify the scenario and source locations/evidence that support its conclusion. Missing or conflicting evidence must be surfaced rather than filled in by assumption.

### 10.2 Analysis outcomes and execution strategies

Every analyzed logical migration resolves to one shared analysis outcome:

- **MIGRATION_REQUIRED** — evidence supports an in-scope migration.
- **NO_MIGRATION_REQUIRED** — the scenario is understood and no in-scope legacy pattern is present.
- **UNSUPPORTED** — a migration candidate is recognized, but its construct or semantics are outside the supported contract.
- **ANALYSIS_INCONCLUSIVE** — available evidence cannot determine applicability or a safe transformation.

These are analysis outcomes, not execution statuses. The shared `AnalysisOutcome`, `AnalysisResult`, and `ExecutionStrategy` contracts are now implemented in the migration package and attached to `MigrationResult`. The engine emits outcomes for M001, R004 and R005; R004 can also emit `ANALYSIS_INCONCLUSIVE` when the proposal route is unavailable or rejected. Strategy remains a separate choice:

- **DIRECT** — use the deterministic transformer for a supported, unambiguous migration such as M001.
- **LLM_ASSISTED** — request a bounded proposal for a contextual scenario such as S1. An opt-in R004 route using the configured OpenAI provider is implemented; the strategy remains unavailable for the other scenarios until their analysis and proposal contracts are implemented.

Only MIGRATION_REQUIRED proceeds to transformation. Strategy selection does not change the analysis outcome. UNSUPPORTED and ANALYSIS_INCONCLUSIVE produce actionable diagnostics and reviewable evidence without an automatic rewrite; NO_MIGRATION_REQUIRED completes without transformation. A policy may route a migration-required scenario to LLM_ASSISTED, but the model cannot override analysis eligibility or policy.

### 10.3 LLM proposal contract and controlled application

LLM-assisted work is proposal-first. A versioned proposal schema must include, at minimum:

- schema version, logical migration-unit ID, scenario ID, and target file;
- source/context identity (including a source digest or equivalent stale-context check);
- evidence references and source anchors for every proposed operation;
- a finite list of typed proposed operations and their arguments;
- rationale, assumptions, and uncertainty/diagnostics.

The model receives only bounded, scenario-specific context. Before application, the system validates schema shape and version, target path and source identity, scenario and operation allowlists, anchor/evidence correspondence, preconditions, and policy constraints. Schema-valid output is not automatically policy-valid. **Implementation status:** R004 has a versioned structured proposal contract, bounded source context, strict source/evidence/policy validation, an allowlisted operation translator to fixed LibCST edits, and an opt-in OpenAI provider route selected by validated configuration. Provider/proposal failures leave the hook unchanged and produce an inconclusive analysis. The current route does not implement bounded retry/correction or full proposal/validation/review provenance persistence.

The application layer translates only allowlisted operations into controlled LibCST transformations. It must not execute model output or apply arbitrary model-authored source text as a patch. The transformed candidate then enters the same independent validation, diff/diagnostic, and mandatory human-review lifecycle as DIRECT output. Model claims do not count as validation evidence.

Retries are bounded and observable. Retry transient provider failures and correctable schema or transformation-validation failures only when a correction can be grounded in returned diagnostics and the same validated context. Revalidate the full proposal and candidate after each attempt. Do not retry policy violations, unsupported constructs, stale source/context, or other non-retryable failures. Exhaustion yields ANALYSIS_INCONCLUSIVE or a failed execution diagnostic as appropriate; it never bypasses validation or review.

### 10.4 Shared lifecycle

The following is the target lifecycle for both execution strategies. The analysis outcomes are deliberately distinct from strategy and proposal/validation/review states.

```mermaid
flowchart TD
    A[Discover source and logical migration units] --> B[Run scenario-specific analysis]
    B --> C{Analysis outcome}
    C -->|NO_MIGRATION_REQUIRED| N[Record evidence and finish unchanged]
    C -->|UNSUPPORTED| U[Record unsupported diagnostic]
    C -->|ANALYSIS_INCONCLUSIVE| I[Record uncertainty and missing evidence]
    C -->|MIGRATION_REQUIRED| D{Select execution strategy}
    D -->|DIRECT| T[Composite deterministic transformer]
    D -->|LLM_ASSISTED| L[Bounded proposal and policy validation]
    T --> V[Shared independent validation]
    L --> V
    V --> G[Generate candidate, diff, diagnostics, provenance]
    U --> E[Record outcome and evidence]
    I --> E
    N --> E
    E --> P[Write run report]
    G --> H[Mandatory human review]
    H -->|Approve| O[Write approved output]
    H -->|Reject| R[Retain candidate and record rejection]
    O --> P
    R --> P
```

### 10.5 DIRECT path: composite M001

```mermaid
flowchart TD
    S[Original Python source] --> A[Parse with LibCST]
    A --> E[Analyze original imports and candidate calls]
    E --> M[M001 logical migration]
    M --> R1[R001 import CST operation]
    R1 --> R3[R003 keyword CST operation]
    R3 --> R2[R002 call CST operation]
    E -. shared original evidence .-> R1
    E -. shared original evidence .-> R3
    E -. shared original evidence .-> R2
    R2 --> C[Candidate source plus diagnostics]
    C --> V[Shared validation, diff, and review]
```

The diagram describes the composite design contract. It does not change ADR-001's record of the Phase 1 implementation or claim that a new M001 abstraction exists in code.

### 10.6 LLM_ASSISTED path: S1 hook migration

S1 covers `pre_model_hook` → `@before_model` middleware. The proposal (schema version 2.0) authorizes exactly two operations, `add_before_model_wrapper` and `register_as_middleware`; see section 10.10. Analysis collects scenario-specific evidence about the legacy hook's inputs, state/message handling, return behavior, and the target agent construction. The model proposes typed operations against this bounded context; application and acceptance remain controlled by the host.

```mermaid
flowchart TD
    S[Source with pre_model_hook candidate] --> A[Analyze S1 eligibility and collect code evidence]
    A --> Q{Analysis outcome}
    Q -->|NO_MIGRATION_REQUIRED| N[Record no-op outcome]
    Q -->|UNSUPPORTED| U[Emit supported-boundary diagnostic]
    Q -->|ANALYSIS_INCONCLUSIVE| I[Record missing or conflicting evidence]
    Q -->|MIGRATION_REQUIRED| C[Build bounded S1 context]
    C --> P[Request versioned structured proposal]
    P --> X[Validate schema, source identity, anchors, and context]
    X --> Y[Validate policy and allowlisted operations]
    Y -->|Invalid and correctable, retries remain| K[Bounded correction with diagnostics]
    K --> P
    Y -->|Invalid or retries exhausted| F[Record failure/uncertainty diagnostic]
    Y -->|Valid| T[Apply typed operations through controlled LibCST transformer]
    T --> V[Shared validation]
    V --> D[Diff and diagnostics]
    D --> H[Mandatory human review]
    H --> O[Approved output or recorded rejection]
    N --> Z[Record no-op and diagnostics]
    U --> Z
    I --> Z
    F --> Z
```

### 10.7 Review and output lifecycle

```mermaid
sequenceDiagram
    actor Reviewer
    participant Path as DIRECT or LLM_ASSISTED path
    participant Validator as Shared validator
    participant Diff as Diff and diagnostics
    participant Review as Human review
    participant Output as Candidate/approved output
    participant Report as Run report

    Path->>Validator: Candidate source + provenance
    Validator-->>Path: Validation findings (independent of model)
    Path->>Diff: Candidate + analysis evidence + findings
    Diff-->>Review: Unified diff, diagnostics, outcome, strategy
    Review->>Review: Inspect every candidate, including LLM-assisted changes
    alt Explicit approval
        Review->>Output: Write approved candidate
        Output->>Report: Record approved file and evidence references
    else Rejection
        Review->>Output: Keep candidate out of approved output
        Output->>Report: Record rejection and diagnostics
    end
```

Both strategies require the same human decision before a candidate enters approved output. A validation pass is not an approval, and reviewer approval is not a claim of proven behavioural equivalence.

### 10.8 Harness boundary

Harness is a distinct, future standalone project for migration evaluation/testing. It is not a package, module, runtime dependency, or deployment component inside LangGraph Migration Agent. This ADR only records the boundary; it does not authorize or describe building Harness.

### 10.9 Implementation status

R004 implements scenario analysis outcomes, bounded context construction, a configured provider abstraction, opt-in strategy routing, strict structured proposal/source/evidence/confidence/policy validation, and a fixed-operation LibCST transformer. The default deterministic engine remains available. Provider failures, invalid proposals, and insufficient confidence or evidence mark R004 inconclusive and leave its hook unchanged while the independent R001–R003 migrations continue. Successful candidates flow through syntax validation, candidate output, diff, and human review. R005 implements deterministic analysis and transformation for `post_model_hook`. Run reports record whether the R004 provider was called and why not. Bounded retry/correction, full provenance persistence, and broader hook semantics remain unimplemented. ADR-001's completed Phase 1 facts remain historical and unchanged. Mandatory human review and shared validation remain requirements for both execution paths.

### 10.10 Decision: wrap legacy hooks instead of decorating them

**Context.** Decorating a hook turns the function into middleware. Any other code that calls or imports it could break. Analysis reads one file at a time, so a caller in another file cannot be detected.

**Decision.** R004 and R005 leave the hook function unchanged. They add `<hook>_before_model` or `<hook>_after_model`, a wrapper that carries the decorator and the `runtime` parameter and calls the hook, and register the wrapper as middleware. An async hook gets an async wrapper. Every supported hook is wrapped, so there is one code path.

**Alternatives.**

- Decorate the hook and refuse when it is used elsewhere in the file: simple, but silently misses callers in other files.
- Wrap only when another use is found: smaller diffs, with the same blind spot.
- Find and rewrite every caller: needs project-wide analysis and can still miss indirect uses.

**Consequences.** Callers keep working. Each migrated hook adds one function, even when nothing else uses it. A rule refuses if the wrapper name is already taken. The wrapper looks the hook up when it runs, so rebinding the name later changes behaviour, which the legacy code did not do; this is not detected (see `UNACCOUNTED_EDGE_CASES.md`). The output has not been run against the installed LangChain packages.

### 10.11 Revision history

| Date | Revision |
| --- | --- |
| 9 December 2026 | Accepted and documented the shared analysis/execution model, logical migration unit M001, scenario-specific evidence, proposal/policy/CST controls, common review lifecycle, S1 workflow, and standalone Harness boundary. Implementation remains pending. |
| 29 December 2026 | Recorded R005 as a deterministic rule for `post_model_hook`. Hooks are now wrapped rather than decorated (10.10), and the R004 proposal schema moved to version 2.0 with two operations. |

## 11. References

- ADR-001: Deterministic Migration Rules for LangGraph v1 — `docs/adr/ADR-001-deterministic-migration-rules.md`
- Official LangGraph v1 migration guide: https://docs.langchain.com/oss/python/migrate/langgraph-v1
- LangChain v1 migration guide (model hooks): https://docs.langchain.com/oss/python/migrate/langchain-v1
