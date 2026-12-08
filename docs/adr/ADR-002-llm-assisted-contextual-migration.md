# ADR-002: LLM-Assisted Contextual Migration for Phase 2

**Status:** Proposed  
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

## 10. References

- ADR-001: Deterministic Migration Rules for LangGraph v1 — `docs/adr/ADR-001-deterministic-migration-rules.md`
- Official LangGraph v1 migration guide: https://docs.langchain.com/oss/python/migrate/langgraph-v1
