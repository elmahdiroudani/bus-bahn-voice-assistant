# Bus & Bahn Hotline

[![Python 3.12](https://img.shields.io/badge/python-3.12-blue)](.python-version)
[![Type checked: Pyright strict](https://img.shields.io/badge/pyright-strict-blue)](pyproject.toml)
[![Linted with Ruff](https://img.shields.io/badge/lint-ruff-blue)](pyproject.toml)

A German-speaking voice assistant for public transport in the Ruhr area. You open a web page, pick
a transport operator, and ask out loud when the next train leaves. The assistant works out which
stop you mean, reads it back to you, and only answers with departure times that come from a real
data source. If it has no such source, it says so.

> **Not an official service.** This is an independent portfolio project. It is not operated by,
> affiliated with, or endorsed by BOGESTRA, DSW21, Ruhrbahn or VRR. The stops in the demo are
> invented.

![Demo page with the operator picker, the start button and the privacy notice](docs/images/demo-page.png)

**Kurz auf Deutsch:** Ein deutschsprachiger Sprachassistent für den Nahverkehr im Ruhrgebiet, der im
Browser läuft. Er klärt, welche Haltestelle gemeint ist, lässt sie bestätigen und nennt nur
Abfahrtszeiten aus einer echten Datenquelle. Unabhängige Portfolio-Demo, kein offizieller Dienst.

## What a conversation looks like

The assistant chooses its own wording, so this is an illustration, not a recording:

> **Caller:** Wann fährt die nächste Bahn ab Hauptbahnhof?
>
> **Assistant:** Meinen Sie Hauptbahnhof oder Hauptbahnhof Süd?
>
> **Caller:** Hauptbahnhof.
>
> **Assistant:** Hauptbahnhof, ist das richtig?
>
> **Caller:** Ja.
>
> **Assistant:** Für diese Haltestelle ist noch keine autorisierte Echtzeitquelle angebunden.
> Deshalb kann ich Ihnen keine Abfahrten ansagen.

That last answer is deliberate. A voice assistant that makes up a plausible departure time is worse
than one that admits it doesn't know.

## What is interesting about it

- **The language model doesn't make the rules.** It interprets what the caller says and phrases the
  reply. Ordinary Python code decides which stops were offered, whether the caller has confirmed
  one, and whether departures may be returned at all.
- **Confirmation can't be skipped.** A stop is only accepted in a *later* caller turn than the one
  in which it was offered. If the model tries to confirm on the caller's behalf, the tool refuses.
- **Callers can't switch operator by talking.** The operator (tenant) is signed into the session
  token on the server, and the worker checks it again against an allowlist and the database.
- **Tenants are isolated in the database.** PostgreSQL row-level security applies to a
  non-owner role. If no tenant is set, the application sees no rows.
- **Failures stay visible.** Timeouts, rate limits and malformed responses become explicit error
  states. They never turn into an empty or invented timetable.
- **Privacy by default.** The app stores no audio or transcripts, and logs are redacted for
  credentials and phone numbers.

## How it works

```mermaid
flowchart LR
    UI["Browser page<br/>livekit-client"]
    API["FastAPI app<br/>page, tokens, health"]
    LK["LiveKit Cloud<br/>WebRTC + model inference"]
    W["Voice worker<br/>LiveKit Agents"]
    R["Departure rules<br/>search, confirm, answer"]
    DB[("PostgreSQL 18<br/>row-level security")]

    UI -->|"operator name"| API
    API -->|"signed token"| UI
    UI <-->|"audio + transcript"| LK
    LK <-->|"job + audio"| W
    W --> R
    W -->|"tenant check"| DB
    API -->|"readiness"| DB
```

Speech runs through a streaming pipeline of speech-to-text, a language model with tools, and
text-to-speech. Each stage can be swapped in the settings. The web app and the voice worker are two
processes built from one Python package.

| Area | Technology |
|---|---|
| Voice | LiveKit Agents; Deepgram Flux (speech-to-text), Gemma 4 31B (language model), Gradium (text-to-speech) |
| Backend | Python 3.12, FastAPI, Pydantic, async SQLAlchemy 2, asyncpg |
| Database | PostgreSQL 18 with row-level security, Alembic; pgvector installed for the planned knowledge search |
| Frontend | Plain HTML, CSS and JavaScript; no build step |
| Quality | pytest, Ruff, Pyright in strict mode, GitHub Actions |

## Status

| Milestone | State |
|---|---|
| 1. Foundation: database, migrations, tenant isolation, logging, health checks, CI | Done |
| 2. Browser voice demo with invented stops | Done |
| 3. Real stops and licensed live departures | Waiting for a data licence; a local-only rail test exists |
| 4. Answers about tickets and fares from licensed sources, with citations | Planned |
| 5. Lost-item reports against a simulated ticket service | Planned |
| 6. Provider benchmarks, hardening, full evaluation | Planned |

Not measured yet: speech recognition accuracy on Ruhr-area stop names, and end-to-end latency. This
README therefore makes no claims about either.

## Quick start

You need [Git](https://git-scm.com/), [Docker](https://www.docker.com/products/docker-desktop/) and
[uv](https://docs.astral.sh/uv/getting-started/installation/) 0.8.18 or newer. uv installs
Python 3.12 if it is missing.

```bash
git clone https://github.com/elmahdiroudani/bus-bahn-voice-assistant.git
cd bus-bahn-voice-assistant
uv sync --locked

# Create .env with random local database passwords (PowerShell version: docs/setup.md)
owner_pw=$(openssl rand -hex 24); app_pw=$(openssl rand -hex 24)
sed -e "s/CHANGE_ME_owner_password/$owner_pw/g" \
    -e "s/CHANGE_ME_app_password/$app_pw/g" .env.example > .env

docker compose up -d --wait db
uv run alembic upgrade head
uv run uvicorn --factory bus_bahn_hotline.api.app:create_app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000/>. The page works without any accounts. To actually talk to the
assistant, add credentials for a LiveKit Cloud project and start the voice worker, as described in
[docs/setup.md](docs/setup.md#talk-to-the-assistant).

## Tests

```bash
uv run pytest                                         # default run; needs the database
uv run pytest -m "not integration and not livekit and not dbapi"   # no database needed
uv run ruff check . && uv run ruff format --check . && uv run pyright
```

The default run has 179 tests and calls no external service. Seven more talk to real models or a
live API and have to be started explicitly. [docs/testing.md](docs/testing.md) explains what each
layer proves and what it doesn't.

## Project layout

```
src/bus_bahn_hotline/
  api/               FastAPI app: page, voice tokens, health checks
  voice/             LiveKit worker, agent tools, German prompts
  transit/           stop matching and departure rules (no LiveKit code)
  tenancy/           operator allowlist and database check
  db/                engine, models, tenant context
  web/static/        the browser page
  config.py          validated settings
  logging_setup.py   JSON logs with redaction
migrations/          Alembic migrations, including the security policies
docker/postgres/     creates the restricted database role
tests/               unit, integration and agent tests
```

## Documentation

- [Architecture](docs/architecture.md): components, a session step by step, tenant isolation, HTTP API
- [Design decisions](docs/decisions.md): what was chosen, what was rejected, and why
- [Setup and configuration](docs/setup.md): full installation, voice, settings, troubleshooting
- [Testing](docs/testing.md): test layers and how to run them
- [Data sources and licences](docs/data-sources.md): why live departures are switched off

## Licence

No open-source licence has been chosen yet, so the usual copyright rules apply. Operator names are
used only to describe the demo scenario.
