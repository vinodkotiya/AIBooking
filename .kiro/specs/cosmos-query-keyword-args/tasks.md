# Implementation Plan

- [x] 1. Write bug condition exploration test
  - **Property 1: Bug Condition** - query_items called with extra positional arguments
  - **CRITICAL**: This test MUST FAIL on unfixed code. Failure confirms the bug exists.
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior and validates the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate the bug exists
  - **Scoped PBT Approach**: The bug is deterministic, so scope the property to `TenantScopedRepository.list` (generated tenant ids, filters, parameters) and `Registry.reindex`
  - Create `backend/tests/test_cosmos_query_signature.py` with a `StrictContainer` wrapper over `Fake_Container`. Its `query_items(*args, **kwargs)` calls the real `azure.cosmos._utils.add_args_to_kwargs(["query"], args, kwargs)` (SDK 4.17.2 in `backend/.venv`), plus an `inspect.signature` sanity check on `azure.cosmos.aio.ContainerProxy.query_items`
  - Bug condition from design: `isBugCondition(call) = len(call.positional_args) > 1`
  - Assert expected behavior: `list` and `reindex` raise no `ValueError` and return the correct items
  - Also assert `Fake_Container.query_items("q", [], "pk")` raises (extra positional args rejected)
  - Run on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (this is correct)
  - Document counterexamples (e.g. `list` raises `ValueError: ... Expected 1 arguments, but got 2`; `reindex` raises `... got 3`)
  - Mark task complete when the test is written, run, and the failure is documented
  - _Requirements: 1.1, 1.2, 1.4, 2.1, 2.2, 2.4_

- [x] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Query results and other operations unchanged
  - **IMPORTANT**: Follow observation-first methodology
  - Observe on UNFIXED code, using keyword-form `query_items`, the results for: partition-scoped query, cross-partition query (`partition_key=None` and omitted), parameterized filter with `ORDER BY`, tenant-scoped list, and CRUD error semantics (404, 409, 412)
  - Write property-based tests (Hypothesis) asserting those observed results over generated documents and partitions; place them in `backend/tests/test_prop_query_preservation.py`
  - Include `Fake_Container.calls` recording (`("query_items", pk)`) in the assertions
  - Run the existing suite and the new tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

- [x] 3. Fix for positional query_items arguments

  - [x] 3.1 Implement the fix
    - `backend/app/tenancy/repository.py` `TenantScopedRepository.list`: call `query_items(query=query, parameters=params, partition_key=self._pk)`
    - `backend/app/repo/registry.py` `Registry.reindex`: call `query_items(query="SELECT * FROM c")` for tenants and users (cross-partition, because omitting `partition_key` makes the SDK set `enableCrossPartitionQuery`; verified in SDK 4.17.2 source)
    - `backend/app/repo/container.py`: protocol becomes `query_items(self, query: str, *, parameters=None, partition_key=None)`
    - `backend/tests/fakes/fake_container.py`: signature `query_items(self, query, *, parameters=None, partition_key=None)`, rejecting extra positional args with the SDK's `ValueError` message (shared helper mirroring `add_args_to_kwargs` for `["query"]`); keep call recording and `NotImplementedError` behavior
    - Update positional calls in `backend/tests/test_fake_container_basic.py` and `backend/tests/test_prop_registry.py` to keyword form
    - `backend/requirements.txt`: replace `azure-cosmos>=4.7` with `azure-cosmos>=4.9,<5`; verify the 4.9 lower bound (scratch venv or SDK source), and raise it if keyword calls or cross-partition omission fail there
    - Re-run `grep -rn query_items backend --include=*.py` (excluding `.venv`) to confirm no positional call sites remain
    - _Bug_Condition: isBugCondition(call) where len(call.positional_args) > 1_
    - _Expected_Behavior: query_items(query=..., parameters=..., partition_key=...) accepted by the strict SDK rule, correct items returned_
    - _Preservation: partition scoping, cross-partition reads, ordering, tenant isolation, CRUD semantics, fake call recording_
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

  - [x] 3.2 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - query_items called with keyword-only extras
    - **IMPORTANT**: Re-run the SAME test from task 1. Do NOT write a new test
    - The test from task 1 encodes the expected behavior
    - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed)
    - _Requirements: 2.1, 2.2, 2.3, 2.4_

  - [x] 3.3 Verify preservation tests still pass
    - **Property 2: Preservation** - Query results and other operations unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 2. Do NOT write new tests
    - Run the preservation property tests and the full backend suite (`pytest` in `backend`, all 201 existing tests)
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)

- [x] 4. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Redeploy and verify live
  - Commit the changes and push to the branch that triggers `.github/workflows/deploy.yml`; wait for the workflow to succeed
  - Confirm App Service installed the pinned `azure-cosmos` (build log or Kudu `pip list`)
  - Manual user check: sign in as an admin, `GET /api/admin/providers` returns 200; create a provider and confirm it appears in the reloaded list
  - Manual user check: `GET /api/admin/services`, `/api/admin/availability`, `/api/admin/bookings` return 200
  - Manual user check: the public service listing and the public slots endpoint return 200 with data
  - If any endpoint still returns 500, read the App Service log stream for the new traceback before changing code
  - _Requirements: 2.3, 2.5_
