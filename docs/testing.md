# Testing

A voice assistant mixes predictable code with an unpredictable model, so the tests are layered.
Rules are tested without a model. The model is tested separately and on request.

| Layer | Location | Tests | Needs | Runs in CI |
|---|---|---|---|---|
| Unit tests and offline agent tests | `tests/unit`, `tests/agent/test_agent_scripted.py` | 152 | nothing | yes |
| Database integration | `tests/integration` | 27 | Docker database | yes |
| Real model, in German | `tests/agent/test_agent_live.py` | 5 | LiveKit credentials, uses credit | no |
| Live rail API | `tests/agent/test_openboards_live.py`, `test_agent_db_live.py` | 2 | DB API key; one also needs LiveKit | no |

## Running them

```bash
uv run pytest                      # unit, offline agent and integration tests
uv run pytest -m "not integration and not livekit and not dbapi"   # without a database
uv run pytest -m "livekit and not dbapi"   # real model
uv run pytest -m dbapi             # live rail API, including the combined model test
```

Integration tests drop and recreate a separate database called `bbh_test`. They don't touch the
development database. If their configuration is missing they fail with a message instead of being
skipped, so a green run means they really ran.

## What each layer proves

**Unit tests** cover the rules: an ambiguous name leads to several candidates, a stop can't be
confirmed in the turn in which it was offered, another operator's stop is rejected, and a failing
data source is reported as an error. They also cover token permissions, settings validation and log
redaction.

**Offline agent tests** run the real LiveKit session with a scripted model. They prove that tools
are called and their results passed on. They say nothing about how well a model understands German.

**Integration tests** use a real PostgreSQL and the restricted application role. They check that one
tenant can't see another, that nothing is visible without a tenant, that the setting doesn't survive
its transaction, and that migrations work in both directions.

**Real-model tests** hold short German conversations. They first check hard facts: which tools were
called, and that no clock time appears in a reply that has no data behind it. A second model call
then judges the wording. The combined rail test checks that every time the assistant mentions occurs
in the data it received.

## Not covered yet

- Speech recognition quality, in particular for local stop names
- Latency from the end of a question to the first audio
- The browser page beyond being served with its disclaimer

## Static checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run pyright            # strict mode, including tests and migrations
uv run alembic check      # models and migrations agree
```

## Continuous integration

[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) runs linting, type checks and the default
test run on every pull request and every push to `main`. Database passwords are generated for each
run and masked in the log, so the workflow needs no repository secrets.
