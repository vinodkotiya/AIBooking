# Bugfix Requirements Document

## Introduction

In production (Azure App Service, Cosmos DB NoSQL), every call to the async `azure.cosmos.aio.ContainerProxy.query_items` fails with `ValueError: Positional argument is out of range. Expected 1 arguments, but got 2 instead.` The installed SDK (`azure-cosmos` 4.17.2 in `backend/.venv`; `requirements.txt` lists `azure-cosmos>=4.7` unpinned) accepts only `query` as a positional argument. `TenantScopedRepository.list` calls `query_items(query, params, partition_key=...)` and `Registry.reindex` calls `query_items("SELECT * FROM c", None, None)`, both passing extra arguments positionally.

Every list endpoint therefore returns HTTP 500: `GET /api/admin/services`, `/api/admin/providers`, `/api/admin/availability`, `/api/admin/bookings`, the public service listing, slot loading, the provider-delete reference check, and the service names in admin bookings. The user-visible symptom is "data is not getting saved": a created provider is written, but the list reload fails, so it appears missing. The backend tests did not catch this because `Fake_Container.query_items` accepts positional arguments.

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN `TenantScopedRepository.list` runs a query against the real async Cosmos SDK THEN the system raises `ValueError: Positional argument is out of range` because `parameters` is passed positionally, and the calling endpoint returns HTTP 500.

1.2 WHEN `Registry.reindex()` queries the tenants or users container THEN the system raises the same `ValueError` because `parameters` and `partition_key` are passed positionally as `None, None`.

1.3 WHEN an admin or public endpoint depends on a repository list (services, providers, availability, bookings, slots, provider-delete reference check, admin booking service names) THEN the system returns HTTP 500 instead of data, and newly saved records appear not to persist.

1.4 WHEN `Fake_Container.query_items` receives `parameters` or `partition_key` positionally THEN the fake silently accepts them, so tests pass while production fails.

1.5 WHEN dependencies are installed from `requirements.txt` THEN the system installs whichever `azure-cosmos>=4.7` is newest, so SDK call-signature behavior can change without any change in this repository.

### Expected Behavior (Correct)

2.1 WHEN `TenantScopedRepository.list` runs a query THEN the system SHALL call `query_items(query=..., parameters=..., partition_key=...)` with keyword arguments only and SHALL return the matching items.

2.2 WHEN `Registry.reindex()` queries the tenants or users container THEN the system SHALL call `query_items` with `query=` as the only positional or keyword query argument and SHALL NOT pass extra positional arguments. It SHALL perform a cross-partition query by omitting `partition_key` (or passing `partition_key=None`), which the installed SDK treats as cross-partition.

2.3 WHEN any endpoint depends on a repository list THEN the system SHALL return HTTP 200 with the correct data, and `GET /api/admin/providers` SHALL return the provider just created.

2.4 WHEN `query_items` is called on `Fake_Container` or on a type that satisfies the `Container` protocol with more than the `query` positional argument THEN the fake SHALL raise the same `ValueError` the real SDK raises, so such calls fail in tests. The signature SHALL be `query_items(self, query, *, parameters=None, partition_key=None)`.

2.5 WHEN dependencies are installed from `requirements.txt` THEN the system SHALL install an `azure-cosmos` version within a verified range (`>=4.9,<5`, verified against the 4.17.2 installed in `backend/.venv`).

### Unchanged Behavior (Regression Prevention)

3.1 WHEN a query is run with a partition key THEN the system SHALL CONTINUE TO return only items in that partition, with the same filtering, parameters and ordering.

3.2 WHEN a query is run without a partition key (cross-partition) THEN the system SHALL CONTINUE TO return items across all partitions.

3.3 WHEN create, read, replace and delete operations run THEN the system SHALL CONTINUE TO behave exactly as before, including 404, 409 and 412 error semantics.

3.4 WHEN tenant isolation is applied THEN the system SHALL CONTINUE TO scope every `TenantScopedRepository` query to its tenant partition.

3.5 WHEN the existing backend test suite (201 tests) runs THEN every test SHALL CONTINUE TO pass, apart from tests that deliberately called `query_items` positionally and are updated to use keywords.

3.6 WHEN the fake records calls (`c.calls`, `("query_items", pk)`) and fault injection hooks are used THEN they SHALL CONTINUE TO work as before.
