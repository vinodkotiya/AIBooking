# Cosmos query_items Keyword Arguments Bugfix Design

## Overview

The async `azure-cosmos` SDK (4.17.2 verified in `backend/.venv`) implements `ContainerProxy.query_items(self, *args, **kwargs)` and calls `utils.add_args_to_kwargs(["query"], args, kwargs)`. Only `query` may be positional. Extra positional arguments raise `ValueError: Positional argument is out of range. Expected 1 arguments, but got 2 instead.`

Our code passes `parameters` (and in one place `partition_key`) positionally, so every list query fails in production. The fix passes `parameters=` and `partition_key=` as keywords at all call sites, makes the `Container` protocol and `Fake_Container` keyword-only for those arguments, makes the fake raise the SDK's `ValueError` on extra positional arguments, and pins `azure-cosmos` to a verified range.

Cross-partition behavior (verified in SDK source, `aio/_container.py`): when `partition_key` is omitted or `None`, and no `feed_range` is given, the SDK sets `enableCrossPartitionQuery = True` itself. No `enable_cross_partition_query=True` is needed on 4.17.2.

## Glossary

- **Bug_Condition (C)**: A call to `query_items` that supplies more than one positional argument.
- **Property (P)**: `query_items` calls use `query` plus keyword-only `parameters` and `partition_key`, succeed against the real SDK signature, and return the same items as before.
- **Preservation**: Query results (filtering, ordering, partition scoping, cross-partition reads), non-query operations, and recorded fake calls remain unchanged.
- **TenantScopedRepository.list**: In `backend/app/tenancy/repository.py` (about line 94). Runs a query within the tenant partition.
- **Registry.reindex**: In `backend/app/repo/registry.py` (about lines 106 and 110). Runs cross-partition queries over tenants and users.
- **Container protocol**: In `backend/app/repo/container.py`. The narrow interface the backend depends on.
- **Fake_Container**: In `backend/tests/fakes/fake_container.py`. The in-memory test double.
- **SDK strict rule**: Only `query` is positional. Everything else is keyword.

## Bug Details

### Bug Condition

The bug manifests whenever application code calls `query_items` with `parameters` or `partition_key` as positional arguments. The `Container` protocol and `Fake_Container` declare those as positional-or-keyword parameters, so the mismatch with the real SDK is invisible to tests and type checking.

**Formal Specification:**
```
FUNCTION isBugCondition(call)
  INPUT: call of type QueryItemsCall (positional args, keyword args)
  OUTPUT: boolean

  RETURN len(call.positional_args) > 1      // anything beyond `query`
END FUNCTION
```

### Examples

- `TenantScopedRepository.list`: `self.container.query_items(query, params, partition_key=self._pk)`. Actual: `ValueError` and HTTP 500 on `GET /api/admin/providers`. Expected: list of providers.
- `Registry.reindex`: `self.tenants.query_items("SELECT * FROM c", None, None)`. Actual: `ValueError`. Expected: cross-partition iteration over tenant documents.
- `test_fake_container_basic.py`: `c.query_items(q, params, partition_key="t1")` passes on the fake. Expected after fix: the fake raises, so the test is updated to `parameters=params`.
- `test_prop_registry.py`: `repos.registry.query_items("SELECT * FROM c", None, None)` is a positional call in a test helper. Expected after fix: `query_items("SELECT * FROM c")`.
- Edge case: `query_items("SELECT * FROM c")` with no other arguments is valid and runs cross-partition.

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- Partition-scoped queries return only that partition's items, with the same parameter substitution and `ORDER BY` handling.
- Cross-partition queries return items from all partitions.
- `create_item`, `read_item`, `replace_item`, `delete_item` and their 404/409/412 semantics.
- Tenant scoping in `TenantScopedRepository`.
- Fake call recording (`c.calls`) and fault injection.

**Scope:**
All inputs where `query_items` is called with at most one positional argument are unaffected. Only call sites, the protocol signature, the fake's signature and `requirements.txt` change.

## Hypothesized Root Cause

1. **Positional call style at call sites**: `repository.py` and `registry.py` were written against the fake and the protocol, which both allow positional `parameters` and `partition_key`.
2. **Fake more permissive than the SDK**: `Fake_Container.query_items(self, query, parameters=None, partition_key=None)` accepts what the real SDK rejects.
3. **Protocol mirrors the permissive fake**: `Container.query_items` has the same positional-or-keyword signature, so static checks pass.
4. **Unpinned SDK**: `azure-cosmos>=4.7` lets App Service install a newer SDK than tested. The strict `*args` handling exists in the installed version, and the dev and production environments can differ.

Confirmation comes from the exploration test (task 1), which runs the real SDK's `add_args_to_kwargs` rule against the unfixed call sites.

## Correctness Properties

Property 1: Bug Condition - query_items called with keyword-only extras

_For any_ `query_items` call made by `TenantScopedRepository.list` or `Registry.reindex` (including any query text, parameter list, and partition key or `None`), the fixed code SHALL pass at most one positional argument (`query`), SHALL pass `parameters` and `partition_key` by keyword, and SHALL be accepted by a strict container that enforces the real SDK rule (no `ValueError`), returning the matching items.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4**

Property 2: Preservation - query results and other operations unchanged

_For any_ call where the bug condition does NOT hold (at most one positional argument), the fixed code SHALL produce the same result as the original code, preserving partition scoping, cross-partition reads, filtering, ordering, tenant isolation, CRUD error semantics, and fake call recording.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**

## Fix Implementation

### Changes Required

Assuming the root cause analysis is correct:

**File**: `backend/app/tenancy/repository.py`, **Function**: `TenantScopedRepository.list`
1. Change to `self.container.query_items(query=query, parameters=params, partition_key=self._pk)`.

**File**: `backend/app/repo/registry.py`, **Function**: `Registry.reindex`
2. Change both calls to `query_items(query="SELECT * FROM c")`. Omitting `partition_key` triggers the SDK's cross-partition path on 4.17.2. Do not pass `enable_cross_partition_query` unless verification against the pinned minimum (4.9) shows it is required; if so, add it as a keyword and allow it in the protocol and fake.

**File**: `backend/app/repo/container.py`
3. Change the protocol to `def query_items(self, query: str, *, parameters: list[dict] | None = None, partition_key: str | None = None) -> AsyncIterator[dict]`.

**File**: `backend/tests/fakes/fake_container.py`
4. Change the signature to `query_items(self, query, *, parameters=None, partition_key=None)`. A bare Python `TypeError` for extra positionals is the minimum. To reproduce production exactly, accept `*args` and raise `ValueError("Positional argument is out of range. Expected 1 arguments, but got N instead. ...")` via a shared helper that mirrors `azure.cosmos._utils.add_args_to_kwargs` for `["query"]`. Keep `calls` recording and the `NotImplementedError` behavior for unsupported queries.

**Files**: `backend/tests/test_fake_container_basic.py`, `backend/tests/test_prop_registry.py`
5. Update positional `query_items` calls to keyword form. Test `test_prop_tenant_scope.py` and `test_prop_fake_partition.py` already use keywords.

**File**: `backend/requirements.txt`
6. Replace `azure-cosmos>=4.7` with `azure-cosmos>=4.9,<5`. Verify the lower bound works with keyword calls (read SDK 4.9 source or run the exploration test against it in a scratch venv). If 4.9 fails, raise the lower bound to the lowest verified version.

**Other call sites**
7. Grep found `query_items` only in the files above (non-test: `repository.py`, `registry.py`, `container.py`). Re-run the grep before finishing, to catch anything added meanwhile.

## Testing Strategy

### Validation Approach

First surface the bug on unfixed code using a strict container that enforces the real SDK rule, then verify the fix and preservation.

### Exploratory Bug Condition Checking

**Goal**: Show that unfixed call sites violate the real SDK rule, and confirm the root cause.

**Test Plan**: Add `backend/tests/test_cosmos_query_signature.py`. It defines a `StrictContainer` wrapper around `Fake_Container` whose `query_items(*args, **kwargs)` calls the real `azure.cosmos._utils.add_args_to_kwargs(["query"], args, kwargs)` (with an `inspect.signature` check on the real `azure.cosmos.aio.ContainerProxy.query_items` as a secondary guard) before delegating to the fake with keyword arguments. Because the fake itself is lenient on unfixed code, the wrapper alone provides the failure. Run on UNFIXED code.

**Test Cases**:
1. **Repository list**: `TenantScopedRepository.list` on a `StrictContainer` (will fail on unfixed code with `ValueError`).
2. **Registry reindex**: `Registry.reindex()` on `StrictContainer` tenants and users containers (will fail on unfixed code).
3. **Property test**: for generated filters, parameters and tenant ids, `list` never raises (will fail on unfixed code).
4. **Fake strictness**: `Fake_Container.query_items("q", [], "pk")` raises (will fail on unfixed code, since the fake accepts it).

**Expected Counterexamples**:
- `ValueError: Positional argument is out of range. Expected 1 arguments, but got 2 instead.` from `list`, and `got 3` from `reindex`.
- Cause: positional `parameters`/`partition_key` at call sites.

### Fix Checking

**Goal**: Verify that for all inputs where the bug condition holds, the fixed code behaves correctly.

**Pseudocode:**
```
FOR ALL call WHERE isBugCondition(call) DO
  result := callSiteFixed(call)
  ASSERT no_value_error(result) AND positional_args(result) <= 1
         AND items(result) = expectedItems(call)
END FOR
```

### Preservation Checking

**Goal**: Verify that for all inputs where the bug condition does NOT hold, behavior is unchanged.

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  ASSERT original(input) = fixed(input)
END FOR
```

**Testing Approach**: Property-based testing (Hypothesis, already in use under `backend/.hypothesis`) for query results over generated documents and partitions.

**Test Plan**: Observe results of keyword-form `query_items` on the unfixed fake (partition-scoped, cross-partition, ordered, parameterized), then assert them after the fix.

**Test Cases**:
1. **Partition scoping**: `partition_key=p` returns only partition `p` (existing `test_prop_fake_partition.py`).
2. **Cross-partition**: `partition_key=None` or omitted returns all items.
3. **Tenant isolation**: existing `test_prop_tenant_scope.py`.
4. **Full suite**: all 201 existing tests pass.

### Unit Tests

- Fake raises `ValueError` for more than one positional argument; accepts keyword form.
- `list` and `reindex` call `query_items` with keywords (via the strict wrapper).
- Protocol signature is keyword-only for `parameters` and `partition_key` (`inspect.signature`).

### Property-Based Tests

- Generated tenants, documents and filters: strict `list` equals expected filtered, ordered items.
- Generated partitions: cross-partition `reindex` recreates registry docs for all valid tenants and users.
- Existing property tests continue to pass.

### Integration Tests

- API-level tests (existing FastAPI test client over the fake) for providers, services, availability, bookings and slots, now using the strict container.
- Post-deploy manual check: signed-in admin `GET /api/admin/providers` returns 200 and the created provider appears; the public slots endpoint returns 200.
