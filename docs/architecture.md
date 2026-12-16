# Architecture

How the parts of Bus & Bahn Hotline fit together. For the reasons behind these choices, see
[decisions.md](decisions.md).

## Overview

The project is a modular monolith: one repository, one Python package, two processes.

| Process | Entry point | Responsibility |
|---|---|---|
| Web app | `bus_bahn_hotline.api.app:create_app` | Serves the page, lists operators, issues session tokens, reports health |
| Voice worker | `bus_bahn_hotline.voice.worker` | Runs the live conversation and exposes tools to the language model |

Both share the settings, the database access and the domain rules. The web app never handles audio,
and the worker contains no business rules.

```mermaid
flowchart TB
    subgraph web["Web app process"]
        health["api/health.py"]
        voiceapi["api/voice.py"]
    end
    subgraph worker["Voice worker process"]
        entry["voice/worker.py"]
        job["voice/job.py"]
        agent["voice/agent.py"]
    end
    subgraph shared["Shared modules"]
        tenancy["tenancy/<br/>allowlist + database check"]
        inquiry["transit/inquiry.py<br/>conversation state and rules"]
        stops["transit/synthetic_stops.py<br/>stop matching"]
        boards["transit/openboards.py<br/>rail departures, local test only"]
        db["db/<br/>engine, tenant context"]
    end
    voiceapi --> tenancy
    health --> db
    entry --> job --> tenancy --> db
    entry --> agent --> inquiry
    inquiry --> stops
    inquiry -.->|"only if enabled"| boards
```

## One session, step by step

```mermaid
sequenceDiagram
    actor Caller
    participant Page as Browser page
    participant API as FastAPI app
    participant LK as LiveKit Cloud
    participant Worker as Voice worker
    participant DB as PostgreSQL

    Caller->>Page: picks an operator, presses start
    Page->>API: POST /api/voice/session (tenant slug)
    API->>API: maps the slug to a fixed tenant ID
    API-->>Page: token for one new room
    Page->>LK: joins the room, publishes the microphone
    LK->>Worker: dispatches a job with the tenant ID
    Worker->>DB: does this tenant exist? (restricted role)
    DB-->>Worker: yes
    Worker->>Caller: greets the caller in German
    Caller->>Worker: "Wann fährt die nächste Bahn ab Hauptbahnhof?"
    Worker->>Worker: search_stop finds two candidates
    Worker->>Caller: asks which one is meant
    Caller->>Worker: names it, then confirms the read-back
    Worker->>Worker: confirm_stop, then get_departures
    Worker->>Caller: departures, or a clear "not available"
```

If the metadata is malformed, the tenant is unknown or the database can't be reached, the worker
ends the job instead of continuing with a guess. If no assistant joins within 20 seconds, the page
shows an error and disconnects.

## Conversation rules

The language model gets three tools. They are thin wrappers around `DepartureInquiry`, which holds
the state of a single session.

| Tool | Returns | Rule enforced in code |
|---|---|---|
| `search_stop(name)` | `single_match`, `ambiguous` or `no_match` | Searches only this operator's stops; a new search clears any earlier confirmation |
| `confirm_stop(stop_id)` | `confirmed`, `not_offered` or `needs_readback` | Accepts only a stop offered by the latest search, and only in a later caller turn |
| `get_departures()` | `available`, `no_departures`, `unavailable`, `source_error` or `needs_confirmation` | Needs a confirmed stop; returns times only if a data source delivered them |

The tenant is not a tool argument, so the model has no way to change it.

There are two levels of protection against invented times. The code guarantees that a *tool* never
returns a time without a source. What the model then *says* is steered by the prompt and checked by
tests with the real model, which is strong evidence but not a guarantee.

Stop names are matched after lower-casing, replacing umlauts and expanding "Hbf". Exact matches rank
first, then the same words in a different order, then partial and fuzzy matches.

## Tenant isolation

Each operator is a tenant. Isolation is layered, so that one mistake isn't enough to leak data:

1. **Trusted origin.** The browser sends only a name from a fixed list. The server turns it into an
   ID and signs it into the token.
2. **Second check.** The worker accepts only metadata with exactly the expected shape and checks the
   ID against the allowlist and the database.
3. **Explicit filters.** Queries on tenant data filter by tenant ID.
4. **Row-level security.** PostgreSQL applies the same filter again, independently of the
   application code.

The database uses two roles. Migrations run as the owner. The application connects as `bbh_app`,
which owns no tables, can't bypass row-level security and may only read the tenant registry.

The active tenant is set with `set_config('app.tenant_id', …, true)`. It lasts for one transaction,
so it can't leak to the next user of a pooled connection. With no tenant set, the policy matches
nothing.

Today the tenant registry is the only table. The extension for vector search is installed, but there
are no vector columns until an embedding model has been chosen.

## Voice pipeline

| Stage | Default model | Setting |
|---|---|---|
| Speech-to-text | `deepgram/flux-general-multi` | `BBH_VOICE_STT_MODEL` |
| Language model | `google/gemma-4-31b-it` | `BBH_VOICE_LLM_MODEL` |
| Text-to-speech | `gradium/default`, German voice "Lorena" | `BBH_VOICE_TTS_MODEL`, `BBH_VOICE_TTS_VOICE` |

All three run through LiveKit Inference, so one set of credentials is enough. LiveKit's turn
detector decides when the caller has finished speaking.

## HTTP API

| Method and path | Purpose | Responses |
|---|---|---|
| `GET /` | Demo page | 200 |
| `GET /health/live` | The process is running; doesn't touch the database | 200 |
| `GET /health/ready` | The database answers within the timeout | 200, or 503 with `"database": "unavailable"` |
| `GET /api/voice/tenants` | Operators for the picker | 200 |
| `POST /api/voice/session` | Creates a room and a token | 200, 404 `unknown_tenant`, 422, 503 `voice_not_configured` |

Example:

```http
POST /api/voice/session
Content-Type: application/json

{"tenant": "bogestra"}
```

```json
{
  "server_url": "wss://<your-project>.livekit.cloud",
  "participant_token": "<signed token>",
  "room_name": "bbh-<random id>",
  "tenant": {"slug": "bogestra", "display_name": "BOGESTRA (Demo)"}
}
```

The token is valid for one room, allows publishing only a microphone and expires after ten minutes
by default. Unknown fields in the request are rejected. Interactive API documentation is at `/docs`
and is switched off in production mode.

## Privacy and logging

- The app stores no audio or transcripts. The page shows the transcript in the browser tab only.
- Sessions start with `record=False`, so no recordings, transcripts or traces are uploaded to
  LiveKit's observability service.
- Speech is still streamed live through LiveKit Cloud to the model providers. The page says so
  before the microphone is switched on.
- Logs are JSON lines. Credentials in URLs, phone-number-like digits and fields with sensitive names
  are redacted. That is a safety net; the code also avoids logging what callers say.

None of this is a claim of legal compliance. That would need a review of the providers' data
processing terms.

## Known limitations

- The demo has no login and no rate limiting of its own. It is meant to run locally.
- The browser library is loaded from a CDN with a pinned version and an integrity hash, so the page
  needs internet access.
- Local migrations run as the database superuser. A real deployment should use a restricted owner
  role.
- GitHub Actions and the database image are pinned by version tag, not by commit or digest.
- Uvicorn's access logs contain IP addresses and should be shortened or disabled before any public
  deployment.
