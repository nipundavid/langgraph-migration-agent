# LangGraph Migration Agent --- Roadmap

## Project context

The LangGraph Migration Agent is an enterprise-grade migration tool
designed to migrate Python applications built on pre-v1 LangGraph APIs
to LangGraph v1.

This is intended to become a production-ready, deployable engineering
product---not a demo or a one-off migration script. The project will
evolve incrementally, with deterministic transformations and explicit
validation forming the foundation before introducing LLM-assisted
reasoning and agentic orchestration.

The roadmap is organized into four phases. Each phase has a defined
scope and exit criteria so that complexity is introduced deliberately,
and the system remains testable and maintainable throughout its
development.

## Guiding principles

-   **Deterministic first:** Start with documented, predictable
    transformations before introducing probabilistic LLM-based changes.
-   **Validate every change:** Parse and validate transformed Python
    code before writing it to the candidate output.
-   **Human oversight:** Keep proposed changes reviewable, with explicit
    approval and rejection.
-   **Separate candidate from approved output:** Never treat generated
    migration output as approved merely because transformation
    succeeded.
-   **Incremental architecture:** Keep migration rules, orchestration,
    review, reporting and user interfaces separated.
-   **Production readiness:** Treat reliability, security, observability
    and operational controls as core engineering concerns---not as
    afterthoughts.

------------------------------------------------------------------------

## Phase 1 --- Deterministic Migration Engine

**Objective:** Build a rules-based migration tool using LibCST, without
LLM involvement.

### Scope

-   Repository and Python file scanning.
-   Dependency and import analysis.
-   Deterministic migration rules R001--R003.
-   Syntax validation after transformation.
-   Per-file error handling and diagnostics.
-   Candidate output generation.
-   Unified diff generation.
-   Human approval or rejection per file.
-   Separate approved-output generation.
-   JSON migration report.
-   Unit, integration, regression and end-to-end tests.
-   CLI entry point for running migrations against real projects.

### Initial migration rules

The first release is deliberately limited to three deterministic rules
derived from the agreed LangGraph v1 migration guidance.

  -----------------------------------------------------------------------------------------
  Rule                                Transformation
  ----------------------------------- -----------------------------------------------------
  R001 --- Import migration           `from langgraph.prebuilt import create_react_agent` →
                                      `from langchain.agents import create_agent`

  R002 --- Call rename                `create_react_agent(...)` → `create_agent(...)`, only
                                      in files where the documented import was identified

  R003 --- Keyword rename             `prompt=` → `system_prompt=` on the migrated call,
                                      only when the value is a string literal
  -----------------------------------------------------------------------------------------

**Transformation order:** R001 → R003 → R002.

The initial scope does not include unrelated or undocumented
transformations such as `initialize_agent`, `.run()` → `.invoke()`, or
`langchain.callbacks` → `langchain_core.callbacks`.

### Exit criteria

A user can run the CLI against a LangGraph project, inspect proposed
changes, approve or reject individual files, and receive:

-   Candidate migration output.
-   Approved output containing only approved files.
-   A migration report containing processing, diagnostic, error and
    review outcomes.

The CLI must exercise the actual migration workflow rather than
duplicate migration logic.

### Current status

Phase 1 is complete. The deterministic migration workflow,
CLI integration, human review, candidate/approved output
separation, JSON reporting, and sample-project end-to-end
workflow have been implemented.

The project owner has reported that the full test suite
passes and has exercised the CLI against a sample project.

Phase 1 establishes the deterministic foundation for
subsequent LLM-assisted migration capabilities.

### Completion status

All planned Phase 1 implementation milestones are complete.
Behavioural equivalence verification and enterprise
deployment readiness remain outside Phase 1 scope.

### Explicit exclusions from Phase 1

The following are intentionally deferred:

-   LLM integration.
-   LangGraph-based orchestration.
-   MCP integration.
-   Long-term memory.
-   Database or external workflow persistence infrastructure.
-   FastAPI.
-   Fine-tuning.
-   Evaluation dashboards.

These capabilities are intentionally deferred to subsequent
phases. They are not part of the completed Phase 1 scope and
should be introduced only according to the objectives and
exit criteria defined for their respective phases.

------------------------------------------------------------------------

## Phase 2 --- LLM-Assisted Contextual Migration

**Objective:** Introduce LLM assistance for migration cases that cannot
be safely or practically resolved through deterministic rules alone.

### Scope

-   Identify migration cases that deterministic rules cannot resolve.
-   Context-aware code analysis.
-   Context gathering across related files.
-   LLM-assisted transformation proposals.
-   Structured transformation output.
-   Validation of LLM-generated changes.
-   Retry and correction mechanisms.
-   Human review of proposed changes.

### Exit criteria

The system can handle selected complex migration cases with contextual
LLM assistance while retaining validation, diagnostics and human
oversight.

------------------------------------------------------------------------

## Phase 3 --- LangGraph Agentic Orchestration

**Objective:** Evolve the migration workflow into a stateful,
recoverable LangGraph workflow.

### Scope

-   LangGraph-based workflow orchestration.
-   Explicit workflow states and transitions.
-   Checkpointing and persistence.
-   Pause and resume.
-   Failure recovery.
-   Human-in-the-loop workflows.
-   Observability and execution tracing.
-   Migration progress and state tracking.

### Exit criteria

Migration workflows can be paused, resumed, inspected and recovered
without losing execution state.

------------------------------------------------------------------------

## Phase 4 --- Enterprise Readiness and Deployment

**Objective:** Prepare the migration agent for secure, controlled
enterprise deployment and operation.

### Scope

-   Secure code execution and sandboxing.
-   Repository and filesystem access controls.
-   Policy-driven migration controls.
-   Security and auditability.
-   Configuration management.
-   Deployment architecture.
-   Operational monitoring and logging.
-   Scalability and reliability.
-   Enterprise integration considerations.

### Exit criteria

The migration agent can be deployed and operated in an enterprise
environment with appropriate security, governance and operational
controls.

------------------------------------------------------------------------

## Phase progression

The phases represent a deliberate evolution of the system:

1.  **Rules --- Phase 1:** Deterministic code transformations with
    validation and human review.
2.  **Intelligence --- Phase 2:** Contextual, LLM-assisted
    transformation proposals.
3.  **Orchestration --- Phase 3:** Stateful, recoverable agentic
    workflows.
4.  **Enterprise --- Phase 4:** Security, governance, deployment and
    operational readiness.

Each phase builds on the capabilities established by the preceding
phase. Later-phase capabilities should not be pulled into Phase 1 unless
a concrete requirement makes them necessary.

## Immediate next milestone


Begin Phase 2: LLM-Assisted Contextual Migration.

Define the first set of migration scenarios that cannot
be safely resolved through deterministic rules alone.
Establish the contextual analysis and structured proposal
contracts before implementing LLM-assisted transformations.

## Project change-control note

Repository changes should remain under the user's control. Code and
documentation changes can be prepared as local files, patches or
commands for review and application. Do not commit, push, merge or
modify GitHub directly unless explicitly authorized by the user.
