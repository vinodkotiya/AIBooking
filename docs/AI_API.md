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

## Chat booking agent (`/api/v1/agent`)

`POST /api/v1/agent/chat` is a booking assistant built on Azure OpenAI function calling. It calls
the same seven tools in-process, so all booking rules stay in one place.

```
POST /api/v1/agent/chat?tenant_slug=acme      (or send X-API-Key instead of tenant_slug)
{"message": "Book me 30 minutes this Thursday morning.", "conversation_id": "<from last reply>"}
-> {"reply": "...", "conversation_id": "...", "tools_used": ["list_services", "get_availability"]}
```

- Use `tenant_slug` for a public chat page (no secret in the browser). Use `X-API-Key` for
  server-to-server calls.
- State is kept in memory for one hour and bound to the business. If the server restarted or runs
  on several instances, send `history` (up to 20 earlier `{role, content}` turns) instead.
- Cost and abuse limits (all overridable with App Service settings): 500 characters per message,
  20 messages per minute and 60 per hour per key or IP (`AGENT_HOURLY_MESSAGES_PER_CALLER`), 30
  customer messages and 120000 model tokens per conversation (`AGENT_CONVERSATION_MAX_TURNS`,
  `AGENT_CONVERSATION_TOKEN_BUDGET`), 1000000 tokens per business per UTC day
  (`AGENT_TENANT_DAILY_TOKEN_BUDGET`, 0 turns a budget off), replies capped at 350 tokens
  (`AGENT_MAX_OUTPUT_TOKENS`) and at most 5 tool rounds per message. When a limit is hit the reply
  says so, with `ended: true`, and no further model call is made. Token counts come from the usage
  Azure reports and are kept in memory per process.
- `GET /api/v1/agent/health` reports whether Azure OpenAI is configured (no model call).
- The agent is off (503) until these App Service settings exist: `AZURE_OPENAI_ENDPOINT`,
  `AZURE_OPENAI_DEPLOYMENT`, and either `AZURE_OPENAI_API_KEY` or a managed identity with the
  "Cognitive Services OpenAI User" role. Optional: `AZURE_OPENAI_API_VERSION`.
