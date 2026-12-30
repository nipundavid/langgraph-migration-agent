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

```python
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

```python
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

```python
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

## Phase 2 hook rules (R004, R005)

The hook rules are an MVP. They migrate one simple, unambiguous shape.
Cases below are not handled for now: the hook is left as written and
flagged for manual review, unless a section says otherwise.

## 2. R004, R005 --- Hook used elsewhere (handled)

```python
def trim(state):
    ...

agent = create_react_agent(model=model, pre_model_hook=trim)
preview = trim(sample_state)  # also imported or called elsewhere
```

**Behavior:** migrated. `trim` is left unchanged and a
`trim_before_model` wrapper is registered, so callers in this or any other
file keep working.

## 3. R004, R005 --- Hook name rebound after its definition

```python
def trim(state):
    ...

agent = create_react_agent(model=model, pre_model_hook=trim)
trim = something_else
```

**Behavior:** migrated and **nothing is flagged**. The old agent kept the
original function; the wrapper looks `trim` up when it runs, so it would
call the new value.

## 4. R005 --- Return value is not a literal dict

```python
def check(state):
    update = {"checked": True}
    return update
```

**Behavior:** not migrated, although this one would be safe. The rule does
not follow variables, so it cannot rule out `jump_to`. The same applies to
`Command`, a `jump_to` key, `**` unpacking and generator hooks.

## 5. R005 --- Agent already has middleware

```python
agent = create_react_agent(model=model, middleware=[log], post_model_hook=check)
```

**Behavior:** not migrated. `after_model` hooks run in reverse list order,
so where to place `check` would be a guess. A `pre_model_hook` on the same
agent is fine.

## 6. R004, R005 --- Hook reference is not one local function

```python
create_react_agent(model=model, post_model_hook=lambda state: None)

from hooks import check
create_react_agent(model=model, post_model_hook=check)
```

**Behavior:** not migrated. Also covers several registrations of the same
kind, duplicate definitions, decorated hooks and extra parameters.

## 7. R004, R005 --- Wrapper name already taken

```python
trim_before_model = 1  # the name the wrapper needs

def trim(state):
    ...
```

**Behavior:** not migrated. No alternative name is chosen.

## 8. LangGraph workflow --- Project with no Python files

```text
empty_project/
└── README.md     # no *.py files
```

**Behavior:** the run ends after `scan`, because there is no file to fan out
to. No approved folder and no `migration_report.json` are created.
