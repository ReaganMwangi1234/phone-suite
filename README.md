# phone-suite

Phone validation + AI calling POC. A single monorepo with one shared Python
`core` package imported by both a FastAPI backend and a Typer CLI, plus a
React + TypeScript (Vite) web app. See [PLAN.md](PLAN.md) for the full design
and the phased build plan.

> **Status:** P0–P8 complete — the full POC. Phone validation (offline + Twilio
> Lookup tiers) across CLI, API, and web; Mode 1 (screen / hang-up-on-human) and
> Mode 2 (AI conversation with live transcript via Twilio ConversationRelay +
> Claude); the compliance spine (consent / DNC / calling-window gates,
> recording-consent transcript gating, audit log); plus hardening — structured
> logging, concurrency cap, retry/backoff, relay timeouts, call-history UI, and
> a one-command Docker stack. See **Scaling** below for the documented scale-up.

## Layout

```text
phone-suite/
├── core/    # shared Python package (validation, lookup, calling, compliance…)
├── api/     # FastAPI backend (api.main:app)
├── cli/     # Typer CLI — the `pn` command
├── web/     # React + TypeScript + Vite app
├── tests/   # pytest suite
├── pyproject.toml      # single uv-managed project: core + api + cli
├── docker-compose.yml  # runs api + web
└── .env.example        # required environment variables (PLAN.md §9)
```

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (Python toolchain & runner)
- Node.js 20+ and [pnpm](https://pnpm.io/)
- Docker + Docker Compose (optional, for the containerized stack)

## Setup (Windows — dead simple)

After cloning, just **double-click `scripts\setup.bat`** (or run the line below).
It installs Python/Node (via winget) if missing, installs uv + pnpm, installs all
dependencies, and creates `.env` — safe to re-run.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

Then **double-click `scripts\start.bat`** to launch the backend + frontend and open
the app, or start them manually:

```powershell
uv run uvicorn api.main:app --reload   # backend  -> http://localhost:8000
pnpm --dir web dev                     # frontend -> http://localhost:5173
```

### Manual setup (macOS / Linux, or if you prefer)

```bash
uv sync                 # Python deps (core/api/cli + dev tools)
cp .env.example .env     # then fill in values (or use the Settings page)
pnpm --dir web install   # web deps
```

## Run

### Tests

```bash
uv run pytest
```

### CLI (`pn`)

```bash
uv run pn --help
uv run pn validate +14155552671                 # single number
uv run pn validate-file numbers.xlsx --out out.xlsx   # bulk; --tier {0,1,2}
```

Tier 0 is offline and free. Tiers 1–2 use Twilio Lookup and fall back to Tier 0
with a warning when credentials are absent.

The calling/compliance commands talk to the running API
(`PHONE_SUITE_API_URL`, default `http://localhost:8000`):

```bash
uv run pn consent +14155552671        # record dialing consent
uv run pn call +14155552671           # place a guarded call (Mode 1)
uv run pn call +1... --mode converse --system-prompt "..." --opening-line "..."
uv run pn calls                       # list recent calls
uv run pn dnc +14155550123            # add to the do-not-call list
```

### API

```bash
uv run uvicorn api.main:app --reload
curl http://localhost:8000/health   # -> {"status":"ok"}
```

Endpoints: `POST /validate`, `POST /validate/batch` (file upload),
`GET /export/{batch_id}`, `POST /calls`, `GET /calls`, `GET /calls/{id}`,
`GET /calls/{id}/transcript`, `WS /ws/calls/{id}`; compliance —
`POST /consent`, `GET /consent/{e164}`, `POST /dnc`, `GET /dnc`, `GET /audit`;
and the Twilio webhooks `POST /twilio/voice`, `POST /twilio/status`, and
`WS /twilio/relay`.

### Web

```bash
pnpm --dir web dev        # serves http://localhost:5173
```

### Voice calling (Mode 1 — screen)

Outbound calling needs Twilio reachable webhooks and is gated for safety:

1. Set Twilio creds + a verified caller ID in `.env`
   (`TWILIO_ACCOUNT_SID`, `TWILIO_API_KEY`, `TWILIO_API_SECRET`,
   `TWILIO_CALLER_ID`).
2. Expose the API so Twilio can call back, and set `PUBLIC_BASE_URL`:

   ```bash
   ngrok http 8000          # copy the https URL into PUBLIC_BASE_URL
   ```

3. **Safety gate:** until the compliance spine (P7) lands, dialing is refused
   for any number not in `DIAL_ALLOWLIST` (comma-separated E.164 numbers you
   own). Calls to anything else return HTTP 403.

Then use the Call console in the web app (or `POST /calls`) to place a screen
call; with "hang up on human" it confirms a live human (`human_confirmed`) and
disconnects, and reports `voicemail` on a machine. Live status streams over
`WS /ws/calls/{id}`.

**Mode 2 (AI conversation)** additionally needs `ANTHROPIC_API_KEY`. Pick
"Mode 2" in the Call console, enter a system prompt + opening line, and place
the call: Twilio ConversationRelay handles speech-to-text/text-to-speech and
bridges to `WS /twilio/relay`, where Claude drives the conversation. A mandatory
AI-disclosure line is always spoken first (enforced in code). Both sides
transcribe live in the UI; transcript turns persist only when the call has
recording consent.

### Compliance (enforced before every dial)

`core/compliance.py` gates every call and refuses (HTTP 403) + audit-logs any
that fail — these are mandatory, not optional (PLAN.md §8):

- **Consent** — a valid `ConsentRecord`, or the number on the documented
  `DIAL_ALLOWLIST` (`REQUIRE_CONSENT` defaults true).
- **Do-not-call** — blocked if on the `DNCEntry` list. Callers opt out in-call
  (a detected opt-out phrase ends the call and adds them) or via `POST /dnc`.
- **Calling window** — timezone is derived from the number; dials outside
  `ALLOWED_CALLING_HOURS_LOCAL` are blocked.
- **Recording consent** — transcripts persist only when set; the disclosure
  line includes the recording notice when recording.

Every check, block, and opt-out is written to `AuditLog`.

### Everything via Docker

```bash
cp .env.example .env      # compose reads .env — fill in values
docker compose up --build # API on :8000, web on :5173
```

Validation works out of the box. For **outbound calling**, Twilio must be able
to reach the API's webhooks, so run ngrok against the API port and set
`PUBLIC_BASE_URL` in `.env` to the ngrok URL before `docker compose up`:

```bash
ngrok http 8000   # then PUBLIC_BASE_URL=https://<id>.ngrok.app in .env
```

## Tooling

- **ruff** — `uv run ruff check .`
- **mypy** — `uv run mypy core api cli`
- **pytest** — `uv run pytest`

## Scaling

The POC is organized so each scale-up is a contained change. Look for
`TODO(scale)` markers in the code at each integration point.

- **Postgres** ([api/db.py](api/db.py)) — set `DATABASE_URL=postgresql+psycopg://…`.
  The SQLAlchemy models are backend-agnostic; add Alembic migrations in place of
  `create_all()`.
- **Redis/RQ (or Celery) workers** ([api/routes_validate.py](api/routes_validate.py))
  — batch validation and call placement run inline today. Push chunks/calls onto
  a queue and validate/dial from workers; cap concurrency and add retry/backoff
  (a `with_retry` helper already exists in [core/retry.py](core/retry.py)).
- **Lookup result caching** ([core/lookup.py](core/lookup.py)) — the per-number
  cache is in-process; back it with Redis or a `lookups` table so paid results
  (which rarely change) are shared across workers and survive restarts.
- **Zoho write-back** ([core/export.py](core/export.py)) — replace the manual
  CSV/Excel round-trip by writing each disposition to the contact's
  `phone_status` field via the Zoho CRM API.

Other production hardening already wired: structured JSON logging
(`LOG_LEVEL`), a concurrency cap (`MAX_CONCURRENT_CALLS`), relay WebSocket idle
timeout (`RELAY_WS_IDLE_TIMEOUT`), and SDK-level retry/backoff on Twilio + Claude
calls.

## Roadmap

The build proceeds in phases P0–P8 (see [PLAN.md](PLAN.md) §12): validation core,
CLI, Twilio Lookup + API, React UI, voice (screen + AI conversation), the
compliance spine, and hardening. Compliance gates in `core/compliance.py` block
any dial that fails consent / DNC / calling-window / disclosure checks — these
are mandatory, not optional (PLAN.md §8).
