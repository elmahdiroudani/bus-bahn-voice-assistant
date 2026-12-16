# Setup and configuration

Run every command from the repository root.

## Requirements

- [Git](https://git-scm.com/)
- [Docker](https://www.docker.com/products/docker-desktop/), running
- [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.8.18 or newer; it installs
  Python 3.12 if needed

## Install and run

### 1. Install the dependencies

```bash
uv sync --locked
```

### 2. Create `.env`

`.env` holds your local passwords and keys. Git ignores it; never commit it. These snippets copy
`.env.example` and fill in random database passwords. They overwrite an existing `.env`.

Linux, macOS or Git Bash:

```bash
owner_pw=$(openssl rand -hex 24); app_pw=$(openssl rand -hex 24)
sed -e "s/CHANGE_ME_owner_password/$owner_pw/g" \
    -e "s/CHANGE_ME_app_password/$app_pw/g" .env.example > .env
```

Windows PowerShell:

```powershell
function New-LocalSecret {
    $bytes = New-Object byte[] 24
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    ($bytes | ForEach-Object { $_.ToString('x2') }) -join ''
}
$ownerPassword = New-LocalSecret
$appPassword = New-LocalSecret
$utf8 = New-Object Text.UTF8Encoding $false
$content = [IO.File]::ReadAllText((Join-Path $PWD '.env.example'), $utf8) `
    -replace 'CHANGE_ME_owner_password', $ownerPassword `
    -replace 'CHANGE_ME_app_password', $appPassword
[IO.File]::WriteAllText((Join-Path $PWD '.env'), $content, $utf8)
```

### 3. Start the database and create the schema

```bash
docker compose up -d --wait db
uv run alembic upgrade head
uv run alembic current        # expected: 0002 (head)
```

### 4. Start the web app

```bash
uv run uvicorn --factory bus_bahn_hotline.api.app:create_app --host 127.0.0.1 --port 8000 --reload
```

- Page: <http://127.0.0.1:8000/>
- Readiness: <http://127.0.0.1:8000/health/ready> should report `"status":"ready"`
- API documentation: <http://127.0.0.1:8000/docs>

Without LiveKit credentials the page loads and lists the operators, but starting a conversation
reports that voice isn't configured.

## Talk to the assistant

1. Create a project at [LiveKit Cloud](https://cloud.livekit.io). Conversations use its inference
   credit, so check the current plan limits.
2. Copy the URL, API key and secret from the project settings into `.env`:

   ```
   LIVEKIT_URL=wss://<your-project>.livekit.cloud
   LIVEKIT_API_KEY=...
   LIVEKIT_API_SECRET=...
   ```

3. Restart the web app, then start the voice worker in a second terminal:

   ```bash
   uv run python -m bus_bahn_hotline.voice.worker dev
   ```

4. Open the page, pick an operator, press **Gespräch starten**, allow the microphone and ask, for
   example: *„Wann fährt die nächste Bahn ab Hauptbahnhof?"*

The stops are invented: Hauptbahnhof, Hauptbahnhof Süd, Rathaus, Universität, Musterplatz and
Am Lindenhof.

## Optional: rail departures for local tests

The code includes a client for Deutsche Bahn's OpenBoards API. **It is for local testing only**,
because permission to show the data publicly hasn't been confirmed (see
[data-sources.md](data-sources.md)). It is off by default and refused when
`BBH_APP_ENV=production`.

| Operator | Stations |
|---|---|
| BOGESTRA | Bochum Hbf, Gelsenkirchen Hbf |
| DSW21 | Dortmund Hbf |
| Ruhrbahn | Essen Hbf, Mülheim (Ruhr) Hbf |

To use it, subscribe an application to OpenBoards in the DB API Marketplace, set the following in
`.env` and restart the worker:

```
BBH_DB_OPENBOARDS_ENABLED=true
BBH_DB_CLIENT_ID=...
BBH_DB_API_KEY=...
```

It covers trains only, not trams or buses. When it is on, these stations replace the invented stops.
Departures are fetched live, not stored, and the assistant is told to name Deutsche Bahn as the
source.

## Settings

Every setting is an environment variable and can also be placed in `.env`. Invalid values stop the
application at startup.

| Variable | Purpose | Default |
|---|---|---|
| `BBH_DATABASE_URL` | Application connection as the restricted `bbh_app` role | required |
| `BBH_MIGRATION_DATABASE_URL` | Alembic connection as the owner role | required for migrations |
| `BBH_APP_ENV` | `local`, `test`, `ci` or `production` | `local` |
| `BBH_LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING` or `ERROR` | `INFO` |
| `BBH_DB_POOL_SIZE` | Connection pool size, 1 to 50 | `5` |
| `BBH_DB_READY_TIMEOUT_SECONDS` | Readiness check timeout, up to 30 | `2.0` |
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | LiveKit project; set all three or none | not set |
| `BBH_VOICE_STT_MODEL`, `BBH_VOICE_LLM_MODEL`, `BBH_VOICE_TTS_MODEL`, `BBH_VOICE_TTS_VOICE` | Voice models | see [architecture.md](architecture.md#voice-pipeline) |
| `BBH_VOICE_TOKEN_TTL_SECONDS` | Lifetime of browser tokens, 60 to 3600 | `600` |
| `BBH_DB_OPENBOARDS_ENABLED`, `BBH_DB_CLIENT_ID`, `BBH_DB_API_KEY` | Local rail test | off |
| `BBH_TEST_ADMIN_DATABASE_URL`, `BBH_TEST_APP_DB_PASSWORD` | Integration tests only | required for those tests |

Docker Compose also reads `BBH_POSTGRES_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`
and `BBH_APP_DB_PASSWORD` from `.env`.

## Troubleshooting

**Port 55432 is taken.** Change `BBH_POSTGRES_PORT` and the port in all three database URLs in
`.env`.

**The password was changed and the login now fails.** The `bbh_app` role is created only when the
database volume is empty. `docker compose down -v` deletes the local data so that the role is
created again.

**Each connection takes about two seconds on Windows.** Use `127.0.0.1` instead of `localhost` in
the database URLs. Windows tries IPv6 first, and the container listens on IPv4 only.

**`/health/ready` returns 503.** The database is down or too slow. Check `docker compose ps` and
`docker compose logs db`.

**"Der Assistent ist nicht erreichbar".** The voice worker isn't running, or it uses a different
LiveKit project from the web app.

**The worker ends the session immediately.** Look for `rejecting job with invalid or unknown tenant`
or `tenant check failed` in its log, and make sure the migrations have been applied.
