# LangGraph Migration Agent — Roadmap

## Project context

The LangGraph Migration Agent is an enterprise-grade migration tool designed to migrate Python applications built on pre-v1 LangGraph APIs to LangGraph v1.

This is intended to become a production-ready, deployable engineering product—not a demo or a one-off migration script. The project evolves incrementally: deterministic transformations and explicit validation establish the foundation before contextual LLM assistance, stateful orchestration, and enterprise deployment capabilities are introduced.

The roadmap has four phases. Each phase has core objectives and exit criteria. **Migration-rule expansion is deliberately scheduled only after the core tasks of the relevant phase have been completed.** This prevents rule growth from distracting from the architectural objectives of each phase.

## Source of truth for migration changes

The primary reference for identifying LangGraph v1 migration changes is the official [LangGraph v1 migration guide](https://docs.langchain.com/oss/python/migrate/langgraph-v1).

The guide must be reviewed as the migration agent evolves. Every proposed rule must record its source documentation, source pattern, target behaviour, safety classification, transformation conditions, diagnostics, and tests.

The presence of a change in the guide does not mean it is safe to automate. Each candidate must be classified as:

1. **Deterministic:** A narrowly defined transformation can be made safely from syntax or statically available evidence.
2. **Context-dependent:** The correct transformation depends on surrounding code, graph structure, types, or runtime intent.
3. **Manual migration:** Application-specific decisions are required; the tool should explain the issue rather than guess.
4. **Environment/dependency change:** The migration concerns package versions, Python versions, configuration, or runtime setup rather than a source-code rewrite.

Rules must not be invented from assumptions or unrelated migration advice. If the official guide links to another authoritative document for a specific change, record that reference explicitly.

The model hook changes (R004, R005) are documented in the [LangChain v1 migration guide](https://docs.langchain.com/oss/python/migrate/langchain-v1).

## Guiding principles

- **Deterministic first:** Prefer predictable transformations for unambiguous documented changes.
- **Validate every change:** Parse and validate transformed Python code before writing it to candidate output.
- **Human oversight:** Keep proposed changes reviewable, with explicit approval and rejection.
- **Separate candidate from approved output:** Transformation success must never imply approval.
- **Documentation traceability:** Every migration rule must link to its authoritative source and tests.
- **Incremental architecture:** Keep rule discovery, analysis, transformation, orchestration, review, reporting, and user interfaces separated.
- **Phase discipline:** Complete each phase's core objectives before expanding migration-rule coverage within that phase.
- **Production readiness:** Treat reliability, security, observability, and operational controls as core engineering concerns—not afterthoughts.

---



## Shared migration model — agreed architecture, implementation pending

ADR-002 records the accepted architecture direction. This section clarifies the terms used across phases; it does not change Phase 1's completed implementation record.

- A **logical migration unit** is the auditable migration analyzed and reviewed as a whole. M001 is the composite unit for the existing R001–R003 import/call/keyword transformations.
- The M001 deterministic operations share evidence from original-source analysis and run R001 → R003 → R002. R003 must see the original call name before R002 renames it; focused operations remain separately traceable.
- Shared analysis outcomes are MIGRATION_REQUIRED, NO_MIGRATION_REQUIRED, UNSUPPORTED, and ANALYSIS_INCONCLUSIVE.
- DIRECT and LLM_ASSISTED are execution strategies, not analysis outcomes. Scenario-specific eligibility and evidence inform both analysis and routing.
- Both paths converge on independent validation, diff/diagnostics, and mandatory human review before approved output.
- LLM-assisted scenarios require bounded context, a versioned proposal contract, context/schema and policy validation, controlled allowlisted CST transformation, and bounded, observable retry/correction for eligible failures.
- Harness remains a future standalone project, outside Migration Agent. It is not to be built as part of this project scope.

The workflows and controls above are architecture requirements. Update implementation status only when code and verification support the claim.

## Phase 1 — Deterministic Migration Engine

**Objective:** Build and release a rules-based migration tool using LibCST, without LLM involvement.

### Core scope

- Repository and Python file scanning.
- Import analysis.
- Deterministic migration rules R001–R003.
- Syntax validation after transformation.
- Per-file error handling and diagnostics.
- Candidate output generation.
- Unified diff generation.
- Human approval or rejection per file.
- Separate approved-output generation.
- JSON migration report.
- Unit, integration, regression, and end-to-end tests.
- CLI entry point for running migrations against real projects.

### Released migration rules

| Rule | Transformation |
| --- | --- |
| R001 — Import migration | `from langgraph.prebuilt import create_react_agent` → `from langchain.agents import create_agent` |
| R002 — Call rename | `create_react_agent(...)` → `create_agent(...)`, only in files where the documented import was identified |
| R003 — Keyword rename | `prompt=` → `system_prompt=` on the migrated call, only when the value is a string literal |

**Transformation order:** R001 → R003 → R002.

The initial scope intentionally excluded unrelated or unsupported transformations such as `initialize_agent`, `.run()` → `.invoke()`, and `langchain.callbacks` → `langchain_core.callbacks`.

### Exit criteria and status

Phase 1 is complete and was published as the `v0.1.0` milestone. The deterministic workflow, CLI, review flow, candidate/approved output separation, JSON reporting, and sample-project end-to-end workflow have been implemented. The project owner reported the full test suite passing and exercised the CLI against a sample project.

Phase 1 does not claim behavioural equivalence or enterprise deployment readiness. Syntax validation establishes syntactic validity only.

---

## Phase 2 — LLM-Assisted Contextual Migration

**Objective:** Introduce controlled LLM assistance for migration scenarios that cannot be safely or practically resolved through deterministic rules alone.

### Current status

Two of the four ADR-002 scenarios have a first slice:

- **R004,** `pre_model_hook` → `@before_model`: deterministic and opt-in `LLM_ASSISTED` routes. The model returns a validated proposal and the repository applies fixed LibCST edits.
- **R005,** `post_model_hook` → `@after_model`: deterministic under both strategies.

Both leave the hook function unchanged and register a wrapper around it (ADR-002, section 10.10). Unsupported shapes are flagged, and known gaps are recorded in `UNACCOUNTED_EDGE_CASES.md`.

For Issue [#11](https://github.com/nipundavid/langgraph-migration-agent/issues/11), automated three-run coverage with a fake provider, provider call/skip records, and rejection and error assertions are in place. CI is not configured, so CI verification is pending. The fake-provider tests do not show how a real model behaves; the wrapper proposal (schema 2.0) still needs a live smoke run.

### Core scope

- Identify migration cases that deterministic rules cannot resolve safely.
- Context-aware code analysis.
- Context gathering across related files.
- Structured migration proposal contracts.
- LLM-assisted transformation proposals.
- Validation of LLM-generated changes.
- Retry and correction mechanisms with bounded execution.
- Human review of proposed changes.
- Clear separation between deterministic transformations and LLM-proposed changes.
- Tests for proposal validity, validation failures, retries, and review outcomes.

### Rule expansion — only after Phase 2 core scope is complete

After the Phase 2 core capabilities and their exit criteria are complete, add **three additional migration rules** selected from the official LangGraph v1 migration guide.

The three rules must be selected through documented rule discovery and safety classification. Do not pre-commit to specific API transformations before reviewing their exact documented behaviour and implementation risks.

For each selected rule:

- assign a unique rule identifier;
- link the exact official documentation section;
- define supported and unsupported source patterns;
- determine whether it is genuinely deterministic or requires contextual assistance;
- implement the appropriate transformation or diagnostic;
- add focused, regression, integration, and end-to-end tests.

### Exit criteria

- Selected complex migration cases can be analyzed with contextual LLM assistance.
- LLM proposals use a defined, validated structure.
- Invalid or unsafe proposals cannot bypass validation or human review.
- Retries are bounded and observable.
- Three additional migration rules have been documented, implemented or explicitly classified as requiring a different handling path, and tested.
- Existing Phase 1 rules remain regression-tested.

---

## Phase 3 — LangGraph Agentic Orchestration

**Objective:** Evolve the migration workflow into a stateful, recoverable LangGraph workflow.

### Core scope

- LangGraph-based workflow orchestration.
- Explicit workflow state and transitions.
- Checkpointing and persistence.
- Pause and resume.
- Failure recovery.
- Human-in-the-loop workflow nodes.
- Observability and execution tracing.
- Migration progress and state tracking.
- Idempotent and recoverable workflow execution.
- Tests for interruption, resume, recovery, and state consistency.

### Rule expansion — only after Phase 3 core scope is complete

After the orchestration capabilities and their exit criteria are complete, add **one additional migration rule** selected from the official LangGraph v1 migration guide.

Select the rule through the same documented discovery and safety-classification process. Its implementation must integrate with the established migration workflow without bypassing validation, review, diagnostics, or reporting.

### Exit criteria

- Migration workflows can be paused, resumed, inspected, and recovered without losing execution state.
- Checkpoint and recovery behaviour is tested.
- Human approval and rejection are represented as explicit workflow state.
- One additional migration rule has been documented, implemented or explicitly classified, and tested.
- Existing migration rules and contextual migration behaviour remain regression-tested.

---

## Phase 4 — Enterprise Readiness and Deployment

**Objective:** Prepare the migration agent for secure, governed, controlled enterprise deployment and operation.

### Core scope

- Secure code execution and sandboxing.
- Repository and filesystem access controls.
- Policy-driven migration controls.
- Security and auditability.
- Configuration and secrets management.
- Deployment architecture.
- Operational monitoring and logging.
- Scalability and reliability.
- Enterprise integration considerations.
- Operational runbooks and supportability.
- Security, failure, and deployment testing.

### Rule expansion — only after Phase 4 core scope is complete

After the enterprise-readiness core capabilities and their exit criteria are complete, review the remaining migration changes inventoried from the official LangGraph v1 migration guide.

Add the remaining rules only where they can be implemented safely and supported operationally. Context-dependent, manual, or environment/dependency changes must remain clearly classified and must not be forced into automatic source transformations.

### Exit criteria

- The migration agent can be deployed and operated in an enterprise environment with appropriate security, governance, and operational controls.
- Remaining in-scope migration changes from the official guide have been assessed and either implemented with tests or explicitly documented as manual, context-dependent, or environment/dependency work.
- Rule execution, review decisions, and migration outcomes are auditable.
- Security, reliability, and deployment controls have been validated.

---

## Phase progression

The phases represent a deliberate evolution:

1. **Deterministic foundation — Phase 1:** Initial source transformations, validation, review, reporting, and CLI.
2. **Contextual intelligence — Phase 2:** LLM-assisted migration, followed by three additional documented migration rules.
3. **Stateful orchestration — Phase 3:** Recoverable LangGraph workflows, followed by one additional documented migration rule.
4. **Enterprise operation — Phase 4:** Security, governance, and deployment, followed by assessment and implementation of the remaining suitable migration rules.

The order is intentional: complete the core engineering objectives of a phase before expanding its migration-rule catalogue.

## Immediate next milestone

1. Run one `LLM_ASSISTED` smoke test against the real model with proposal schema 2.0, and check the migrated output against the installed packages.
2. Set up CI and verify the Issue #11 acceptance criteria.
3. Continue Phase 2 core work: labelled R004 evaluation cases, proposal, validation and review provenance in reports, and bounded, observable retry for eligible proposal failures.

The callable `prompt` and HITL scenarios remain unimplemented. Do not begin the three additional Phase 2 rules until the Phase 2 core exit criteria are met.

## Project change-control note

Repository changes remain under the project owner's control. Documentation and code changes should be prepared for review and applied only with explicit authorization. Do not commit, push, merge, tag, or publish releases without explicit authorization.

