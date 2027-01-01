# AI booking API (`/api/v1`)

One OpenAPI 3.1 file describes the booking tools for AI agents. It is generated from FastAPI and
served publicly, with no login:

```
GET <api-url>/api/v1/openapi.json
```

`<api-url>` is the backend host (the `apiUrl` deployment output). Set `API_PUBLIC_URL` on the App
Service if the host the API sees differs from the public one; it becomes `servers[0].url`.
The full FastAPI file at `/openapi.json` also still exists and includes the admin routes.

## Tools

| operationId | Method and path | Purpose |
|---|---|---|
| `list_services` | `GET /api/v1/services` | Services, providers, allowed durations, prices |
| `list_providers` | `GET /api/v1/providers` | Providers and the services each offers |
| `get_availability` | `GET /api/v1/availability` | Open slots for a day, or the days that have any |
| `create_booking` | `POST /api/v1/bookings` | Book a slot |
| `get_booking` | `GET /api/v1/bookings/{manage_token}` | Status and whether it can be changed |
| `cancel_booking` | `POST /api/v1/bookings/{manage_token}/cancel` | Cancel |
| `reschedule_booking` | `POST /api/v1/bookings/{manage_token}/reschedule` | Move to a new slot |

To find new times for a reschedule, call `get_availability` with `manage_token`.

## Identifying the business

- `X-API-Key` header (preferred). The key is bound to one business. Create, replace or revoke it
  in the admin dashboard under Profile > AI booking access. Only a hash is stored; the key is shown
  once.
- `tenant_slug` query parameter (the public business handle), if no key is sent.
- The booking tools that take a `manage_token` need neither.

## Using it with an agent

- ChatGPT Actions: Import from URL with the OpenAPI link. Set Authentication to API key, custom
  header `X-API-Key`, or leave it off and tell the GPT the `tenant_slug`.
- OpenAI, Claude, Gemini, Grok, Mistral, LangChain, LlamaIndex, Vercel AI SDK: load the same file
  with the framework's OpenAPI tool loader, or convert each operation to a function definition.

## Errors and limits

Errors are `{"detail": "..."}` with 400 (business not identified), 401 (bad key), 404, 409 (slot
taken, too close to start, already cancelled), 422 or 429 (`Retry-After`). Limits: 120 requests per
minute per key or IP, and 30 per minute for booking, cancel and reschedule.
