# ADR-001: Deterministic Migration Rules for LangGraph v1

**Status:** Accepted — Phase 1 implementation in progress  
**Date:** 25 November 2026  
**Decision:** Use deterministic, rule-based transformations for the initial LangGraph v1 migration scope.

## 1. Context

LangGraph v1 introduces API changes that require existing Python applications using pre-1.0 LangGraph APIs to be migrated.

The migration agent must identify supported legacy patterns and transform them into their LangGraph v1 equivalents.

The initial implementation will use LibCST to perform deterministic Python source transformations while preserving existing code formatting, comments and structure wherever possible.

The initial scope is deliberately limited to three migration rules derived from the official LangGraph v1 migration guide.

The objective is to establish a reliable deterministic migration foundation before introducing LLM-assisted migration capabilities.

## 2. Decision

We will implement three deterministic migration rules:

- R001: Migrate `create_react_agent` imports.
- R002: Rename supported `create_react_agent()` function calls to `create_agent()`.
- R003: Rename `prompt=` to `system_prompt=` for supported string-literal arguments.

The implementation will use a two-pass analysis and transformation approach:

1. Analyze imports to identify supported migration candidates.
2. Apply deterministic transformations to the identified patterns.

LibCST will be used to preserve source formatting and comments.

## 3. In-Scope Migration Rules

### R001 — Import migration

**Objective:** Migrate supported imports from `langgraph.prebuilt` to `langchain.agents`.

Supported transformation:

Before:

```python
from langgraph.prebuilt import create_react_agent
```

After:

```python
from langchain.agents import create_agent
```

#### Mixed imports

When the import contains additional symbols, only `create_react_agent` will be moved.

Before:

```python
from langgraph.prebuilt import create_react_agent, some_other_function
```

After:

```python
from langchain.agents import create_agent
from langgraph.prebuilt import some_other_function
```

The unrelated imports must remain under their original module.

#### Parenthesized mixed imports

Parenthesized imports are also supported.

Before:

```python
from langgraph.prebuilt import (
    create_react_agent,
    some_other_function,
)
```

After:

```python
from langchain.agents import create_agent
from langgraph.prebuilt import (
    some_other_function,
)
```

#### Formatting and comments

The transformation must preserve relevant formatting and comments.

For example:

Before:

```python
# LangGraph agent import
from langgraph.prebuilt import create_react_agent, some_other_function
```

After:

```python
# LangGraph agent import
from langchain.agents import create_agent
from langgraph.prebuilt import some_other_function
```

### R002 — Function call rename

**Objective:** Rename supported calls to the migrated agent function.

Before:

```python
from langgraph.prebuilt import create_react_agent

agent = create_react_agent(
    model=model,
    tools=tools
)
```

After:

```python
from langchain.agents import create_agent

agent = create_agent(
    model=model,
    tools=tools
)
```

The function call is eligible for transformation when the corresponding supported, unaliased import is identified.

### R003 — Prompt argument rename

**Objective:** Rename the `prompt` keyword argument to `system_prompt` on supported migrated agent calls.

Before:

```python
agent = create_react_agent(
    model=model,
    tools=tools,
    prompt="You are a helpful assistant."
)
```

After:

```python
agent = create_agent(
    model=model,
    tools=tools,
    system_prompt="You are a helpful assistant."
)
```

Only simple string literals are supported in the initial implementation.

The original string value must remain unchanged.

## 4. Out-of-Scope Migration Patterns

The following scenarios will not be transformed in the initial release.

When an unsupported pattern is encountered, the migration agent must leave the relevant source unchanged. Where appropriate, it should produce a diagnostic for manual review.

### 4.1 Aliased imports

Aliased imports are not supported.

Before:

```python
from langgraph.prebuilt import create_react_agent as cra

agent = cra(model=model, tools=tools)
```

Expected behaviour:

- R001 leaves the import unchanged.
- A diagnostic is generated.
- No alias migration is attempted.
- R002 and R003 do not transform the aliased call.

### 4.2 Dynamic prompt expressions

Dynamic prompt expressions are not supported by R003.

Before:

```python
agent = create_react_agent(
    model=model,
    tools=tools,
    prompt=build_system_prompt(config)
)
```

Expected behaviour:

The `prompt` argument remains unchanged because its value is not a simple string literal.

This avoids making assumptions about dynamic expressions.

### 4.3 Non-target imports

Imports unrelated to `create_react_agent` are not migrated by R001.

Before:

```python
from langgraph.prebuilt import some_other_function
```

Expected behaviour:

The import remains unchanged.

### 4.4 Wildcard imports

Wildcard imports are outside the initial migration scope.

Before:

```python
from langgraph.prebuilt import *
```

Expected behaviour:

The import remains unchanged.

### 4.5 Other legacy LangChain and LangGraph APIs

The initial implementation is limited to the three documented migration rules in this ADR.

Other API changes, deprecated modules and legacy patterns are not automatically migrated by this release.

They require separate migration rules and corresponding decisions.


### 4.6 Scope-aware name resolution and shadowing

The initial implementation does not perform scope-aware name resolution.

ImportAnalyzer identifies supported imports at the syntax level. R002 and R003 use the collected imported names to identify eligible function calls.

They do not currently determine whether a local variable, function parameter, or another declaration shadows an imported name.

Before:

```python
from langgraph.prebuilt import create_react_agent

def my_function(create_react_agent):
    return create_react_agent(model, tools)
```

In this example, the function parameter shadows the imported
`create_react_agent` name inside `my_function`.

Expected behaviour in a scope-aware implementation:

- The imported function should be migrated.
- The shadowed function parameter and its invocation should remain unchanged.

Current implementation limitation:

R002 may rename the invocation inside `my_function` because it
matches the imported name collected by ImportAnalyzer.

R003 has the same limitation for matching calls.

Scope-aware name resolution and shadowing detection are deferred
to a future enhancement.

This limitation must be documented and considered when evaluating
migration results.

## 5. Explicitly Deferred Backlog Items

These are potential enhancements, not part of the current implementation scope.

| Item | Description | Priority |
|---|---|---|
| Existing target import detection | Detect whether `create_agent` is already imported | Medium |
| Duplicate import prevention | Avoid introducing duplicate `create_agent` imports | Medium |
| Import merging | Merge compatible imports where appropriate | Low |

These enhancements will be considered separately after the initial migration pipeline is established.

## 6. Migration Execution Requirements

The migration implementation must satisfy the following requirements:

1. **Deterministic:** The same source code and migration rules must produce the same output.
2. **Conservative:** Unsupported patterns must remain unchanged.
3. **Formatting preservation:** Existing formatting and comments should be preserved wherever possible.
4. **Traceability:** Each migration rule must be independently identifiable.
5. **Diagnostics:** Unsupported patterns requiring manual review should produce meaningful diagnostics.
6. **Testability:** Each rule must have independent tests covering supported and unsupported patterns.
7. **No silent assumptions:** Dynamic expressions and unsupported patterns must not be rewritten based on guesses.

## 7. Alternatives Considered

### LLM-only migration

Rejected for the initial implementation because transformations should be deterministic and predictable wherever the migration pattern is explicitly known.

### AST-based transformation

LibCST was selected over Python's built-in AST because it preserves comments, whitespace and other formatting details that are important when modifying existing source files.

### Broad migration scope

Rejected for the initial implementation. Additional migration rules will be introduced incrementally with their own documented scope and tests.

## 8. Consequences

### Positive

- Predictable and reproducible transformations.
- Clear separation between supported and unsupported migration patterns.
- Easier testing and debugging.
- Better source-code preservation.
- A foundation for introducing more migration rules incrementally.

### Trade-offs

- Some valid legacy patterns will require manual migration.
- Aliased imports are not automatically supported.
- Dynamic prompt expressions require manual review.
- Import deduplication and merging are deferred.

## 9. References

- Official LangGraph v1 migration guide: https://docs.langchain.com/oss/python/migrate/langgraph-v1
- LibCST documentation: https://libcst.readthedocs.io/

---

**End of ADR-001**

## 10. Phase 1 Implementation Architecture

This section records the architecture implemented for the deterministic Phase 1 migration pipeline. It is an implementation record, not a declaration that every planned Phase 1 capability is complete.

### 10.1 Component responsibilities

| Component | Responsibility |
|---|---|
| **MigrationCoordinator** | Orchestrates a repository migration run, delegates setup and file processing, isolates per-file failures, and aggregates the run result. |
| **OutputManager** | Prepares the destination directory, chooses the default destination when none is supplied, protects the input directory from being selected as the output, and asks before replacing an existing output directory. |
| **DirectoryScanner** | Recursively discovers Python files matching *.py and returns paths relative to the input root. |
| **FileProcessor** | Reads one source file, invokes the migration engine, validates transformed source, writes valid output, and returns migration diagnostics. |
| **MigrationEngine** | Parses source with LibCST, performs import analysis, applies R001, R003, and R002 in the required order, and returns transformed code with diagnostics. |
| **ImportAnalyzer** | Identifies supported, unaliased create_react_agent imports from langgraph.prebuilt. |
| **R001ImportMigration** | Migrates the supported import to langchain.agents, preserves unrelated imports in mixed import statements, and reports aliased imports for manual review. |
| **R003PromptRename** | Renames prompt= to system_prompt= on supported create_react_agent calls only when the value is a simple string literal. |
| **R002CallRename** | Renames supported create_react_agent(...) calls to create_agent(...). |
| **SyntaxValidator** | Uses Python ast.parse() to verify that transformed source is syntactically valid before it is written. |
| **MigrationResult** | Carries transformed source code and diagnostics for one file. |
| **MigrationRunResult** | Carries successfully processed relative paths, manual-review diagnostics, and per-file errors for the run. |

### 10.2 Architecture diagram

The following diagram describes the current component boundaries and dependencies used by the Phase 1 execution path.

~~~mermaid
flowchart TD
    Caller["Migration caller"] --> Coordinator["MigrationCoordinator"]

    Coordinator --> OutputManager["OutputManager"]
    Coordinator --> Scanner["DirectoryScanner"]
    Coordinator --> FileLoop["Process discovered files"]

    OutputManager --> OutputDir["Prepared output directory"]
    Scanner --> FileLoop

    FileLoop --> FileProcessor["FileProcessor"]

    subgraph PerFile["Per-file processing"]
        FileProcessor --> Read["Read source file"]
        Read --> Engine["MigrationEngine"]
        Engine --> MigrationResult["MigrationResult<br/>code + diagnostics"]
        MigrationResult --> Validator["SyntaxValidator"]
        Validator -->|Valid| Write["Write migrated file"]
        Validator -->|Invalid| SyntaxError["Raise SyntaxError"]
        Write --> Diagnostics["Return diagnostics"]
    end

    Diagnostics --> Coordinator
    SyntaxError --> Coordinator
    FileProcessor -->|Other per-file exception| Coordinator

    Coordinator --> RunResult["MigrationRunResult<br/>processed_files<br/>manual_review<br/>errors"]
~~~

### 10.3 Repository and output handling

1. The coordinator asks OutputManager to prepare the destination.
2. If no destination is supplied, the default destination is <input-directory-name>_migration_output beside the input directory.
3. The output directory must not be the input directory or a parent directory of the input directory.
4. If the destination already exists, the output manager asks for confirmation before deleting and recreating it.
5. The scanner recursively discovers Python files matching *.py.
6. Scanner results are relative paths. The coordinator uses those relative paths under both the input and output roots, preserving the source directory structure in the output.

### 10.4 Per-file processing flow

For each discovered Python file:

1. The coordinator constructs input and output paths using the relative path.
2. FileProcessor reads the source file as UTF-8.
3. MigrationEngine transforms the source and returns a MigrationResult.
4. SyntaxValidator validates the transformed code.
5. If validation succeeds, FileProcessor creates any required output subdirectories and writes the transformed code as UTF-8.
6. FileProcessor returns migration diagnostics to the coordinator.
7. The coordinator records the file in processed_files. If diagnostics are present, it also records them in manual_review.
8. If processing raises an exception, the coordinator records the exception type and message in errors and continues with the next discovered file.

A file can be successfully processed and also appear in manual_review: diagnostics do not, by themselves, prevent valid transformed code from being written.

A syntax validation failure raises SyntaxError. The invalid transformed code is not written by FileProcessor; the coordinator records that file under errors.

### 10.5 Migration engine transformation order

The engine uses the following order:

1. Parse the source into a LibCST module.
2. Run ImportAnalyzer and capture supported imported names from the original source.
3. Apply R001 — migrate the import.
4. Apply R003 — rename eligible prompt= keyword arguments while calls still use the original create_react_agent name.
5. Apply R002 — rename function calls to create_agent.
6. Collect diagnostics from the rule transformers and return MigrationResult.

**The order R001 → R003 → R002 is intentional.** R003 identifies calls by the original imported function name. R002 changes that call name, so R003 must run first. Import analysis also occurs before transformations so the rules share the original import evidence.

~~~mermaid
flowchart TD
    Source["Python source string"] --> Parse["LibCST parse_module"]
    Parse --> Analyze["ImportAnalyzer<br/>collect supported imports"]
    Analyze --> R001["R001<br/>import migration"]
    R001 --> R003["R003<br/>prompt to system_prompt<br/>string literals only"]
    R003 --> R002["R002<br/>create_react_agent to create_agent"]
    R002 --> Collect["Collect rule diagnostics"]
    Collect --> Result["MigrationResult<br/>transformed code + diagnostics"]
~~~

### 10.6 Migration engine sequence diagram

~~~mermaid
sequenceDiagram
    participant FP as FileProcessor
    participant ME as MigrationEngine
    participant CST as LibCST
    participant IA as ImportAnalyzer
    participant R1 as R001
    participant R3 as R003
    participant R2 as R002

    FP->>ME: migrate(source_code)
    ME->>CST: parse_module(source_code)
    CST-->>ME: Module
    ME->>IA: visit(Module)
    IA-->>ME: imported_names
    ME->>R1: visit(Module)
    R1-->>ME: Module with migrated imports
    Note over ME,R3: Calls still use create_react_agent
    ME->>R3: visit(Module, imported_names)
    R3-->>ME: Module with eligible prompt keywords renamed
    ME->>R2: visit(Module, imported_names)
    R2-->>ME: Module with eligible calls renamed
    ME->>ME: Collect R001, R002, R003 diagnostics
    ME-->>FP: MigrationResult(code, diagnostics)
~~~

### 10.7 End-to-end migration sequence diagram

~~~mermaid
sequenceDiagram
    participant Caller
    participant MC as MigrationCoordinator
    participant OM as OutputManager
    participant DS as DirectoryScanner
    participant FP as FileProcessor
    participant ME as MigrationEngine
    participant SV as SyntaxValidator
    participant FS as File system

    Caller->>MC: migrate(input_path, output_path)
    MC->>OM: prepare(input_path, output_path)
    OM->>FS: Check and prepare output directory
    OM-->>MC: prepared_output_path
    MC->>DS: scan(input_path)
    DS->>FS: Discover recursive *.py files
    FS-->>DS: Source file paths
    DS-->>MC: Relative file paths

    loop For each discovered Python file
        MC->>FP: process(input_file, output_file)
        FP->>FS: read_text(input_file)
        FS-->>FP: source_code
        FP->>ME: migrate(source_code)
        ME-->>FP: MigrationResult(code, diagnostics)
        FP->>SV: validate(migrated_code)

        alt Syntax is valid
            SV-->>FP: (True, None)
            FP->>FS: Create output parents and write migrated code
            FS-->>FP: Write completed
            FP-->>MC: diagnostics
            MC->>MC: Add path to processed_files
            opt Diagnostics are present
                MC->>MC: Add diagnostics to manual_review
            end
        else Syntax is invalid
            SV-->>FP: (False, syntax_error)
            FP-->>MC: Raise SyntaxError
            MC->>MC: Record file error and continue
        end
    end

    MC-->>Caller: MigrationRunResult
~~~

### 10.8 Run-level and file-level error boundaries

The current implementation has two different error boundaries:

- **Run setup:** output preparation and directory scanning happen before the per-file try block. Failures in these operations propagate to the caller and prevent the run from entering file processing.
- **Per-file processing:** each FileProcessor.process() call is inside the coordinator's try block. An exception for one file is recorded in errors; processing then continues with the next discovered file.

The coordinator catches Exception for per-file failures. It does not catch BaseException.

## 11. Phase 1 Behaviour and Current Boundaries

This section distinguishes implemented behaviour from capabilities that are not yet part of the current pipeline.

### 11.1 Implemented in the current repository

- Recursive discovery of Python files.
- Output-directory preparation and basic input/output path safety checks.
- Per-file deterministic migration through R001, R002, and R003.
- Import analysis before transformations.
- Syntax validation of transformed source before writing.
- Preservation of relative directory structure in the output.
- Per-file exception isolation and run-result aggregation.
- Collection of migration diagnostics for manual review.
- Automated tests for the implemented components and their integration. The project owner reports that the full test suite passes at this checkpoint.

### 11.2 Not implemented by the flow documented here

The following must not be inferred from the current diagrams or from the manual_review result field:

- A rendered diff or side-by-side review interface.
- Interactive per-file approve/reject decisions.
- A human approval gate before output files are written.
- A formatted HTML, JSON, or terminal migration report.
- LLM-assisted migration or agent-based resolution of unsupported patterns.
- LangGraph orchestration, checkpointing, recovery, or human-in-the-loop workflow nodes.
- Enterprise deployment, sandboxing, or policy enforcement.

At this checkpoint, manual_review is a collection of diagnostics. It is not an approval workflow. Files with diagnostics can still be written when their transformed code passes syntax validation.

## 12. Phase 1 Operational Invariants

The following invariants describe the current implementation:

1. Source files are read but are not modified in place by FileProcessor.
2. Transformed files are written under the prepared output root using their original relative paths.
3. A transformed file is written only after syntax validation succeeds.
4. A syntax validation failure is recorded as a per-file processing error by the coordinator.
5. A migration diagnostic does not automatically fail processing.
6. One file's processing exception does not prevent the coordinator from attempting later files.
7. The migration engine applies transformations in the fixed order R001 → R003 → R002.
8. Unsupported patterns remain unchanged according to the rule boundaries in this ADR; aliased target imports produce an R001 diagnostic.
9. The current import analysis is not scope-aware and has the shadowing limitation documented in Section 4.6.

## 13. Phase 1 Completion Checklist

This checklist is a planning record. Items are not marked complete merely because a related component exists.

| Capability | Current state |
|---|---|
| Deterministic R001–R003 transformations | Implemented |
| Import analysis and fixed transformation order | Implemented |
| Recursive Python file scanning | Implemented |
| Output directory preparation | Implemented |
| Per-file processing | Implemented |
| Syntax validation before writing | Implemented |
| Per-file error isolation | Implemented |
| Run-level result aggregation | Implemented |
| Human-readable migration report | Not yet implemented |
| Diff generation and review presentation | Not yet implemented |
| Explicit human approve/reject workflow | Not yet implemented |
| End-to-end acceptance tests against representative repositories | Remaining validation work |

## 14. Revision History

| Date | Revision |
|---|---|
| 25 November 2026 | Initial ADR documenting the deterministic R001–R003 migration scope and boundaries. |
| 29 November 2026 | Accepted the deterministic approach and documented the implemented Phase 1 component architecture, execution flows, Mermaid diagrams, error boundaries, operational invariants, and remaining completion work. |

---

**End of ADR-001**
