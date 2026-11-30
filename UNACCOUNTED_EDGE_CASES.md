# Unaccounted Edge Cases

This document records migration edge cases that are known but are not
currently handled by the Phase 1 deterministic migration rules. They are
parked intentionally so they are not forgotten or accidentally treated
as supported behavior.

## Scope

-   Project: LangGraph Python-to-v1 Migration Agent
-   Phase: Phase 1 --- deterministic, rules-only migration
-   Relevant rules: R001 (import migration), R002 (call rename), R003
    (`prompt` keyword rename)
-   Status: Deferred / not implemented

## 1. R002 --- Local function shadows the imported function name

### Example

``` python
from langgraph.prebuilt import create_react_agent

def helper():
    def create_react_agent():
        pass

    return create_react_agent()

agent = create_react_agent()
```

### Current behavior

The current `ImportAnalyzer` records the unaliased import name
`create_react_agent`. `R002CallRename` then renames every call whose
function name matches that recorded name.

As a result, **both** calls are renamed, including the call to the
locally defined function inside `helper()`:

``` python
from langchain.agents import create_agent

def helper():
    def create_react_agent():
        pass

    return create_agent()

agent = create_agent()
```

The inner call is incorrectly changed. It refers to the local function,
not the imported LangGraph function.

### Expected behavior

Only the call that resolves to the imported
`langgraph.prebuilt.create_react_agent` should be migrated. The locally
shadowed function and its call should remain unchanged:

``` python
from langchain.agents import create_agent

def helper():
    def create_react_agent():
        pass

    return create_react_agent()

agent = create_agent()
```

### Why it is deferred

R002 currently performs a name-based match and is not scope-aware.
Scope-aware name resolution was previously deferred from the Phase 1
implementation.

### Follow-up

Before implementing a fix, decide and document the intended safety
policy:

-   **Scope-aware migration:** determine whether each call resolves to
    the imported symbol, and rename only those calls.
-   **Conservative handling:** if name resolution is ambiguous, leave
    the call unchanged and emit a diagnostic for manual review.

Add regression tests for both the shadowed local call and the imported
call at module scope when this item is brought back into scope.

## Tracking notes

-   This is a known limitation, not a newly discovered migration rule.
-   Do not silently expand Phase 1 scope to implement it.
-   Keep this item visible during future edge-case reviews and before
    declaring R002 production-ready.
-   Add further deferred edge cases to this file as they are identified.
