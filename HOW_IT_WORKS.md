# How phone-suite actually works (the nitty-gritty)

This explains, page by page and feature by feature, exactly what happens inside
the app — the data flow, the endpoints, the code paths, and the tricky details.
For a user-facing "how do I use it" guide, see `GUIDE.md`. For the build plan,
see `PLAN.md`.

---

## 0. The shape of the system

Three processes:

- **Backend** — FastAPI (`api/main.py`) on `:8000`. Holds all logic, the database,
  and the external integrations. Sync endpoints run in a threadpool; async ones
  (WebSockets) run on the event loop.
- **Frontend** — React + Vite (`web/`) on `:5173`. A thin client that calls the
  backend over HTTP/WebSocket.
- **CLI** — Typer (`cli/pn.py`), the `pn` command. Validation runs locally in the
  shared `core` package; calling/compliance commands call the backend's HTTP API.

The golden rule: **one engine, two front-ends.** Validation/lookup/calling/
compliance logic lives once in `core/`, imported by both the API and the CLI.

### Request lifecycle (a single `/validate` call)
1. Browser `fetch("/validate", {number, tier})` → CORS middleware → FastAPI router.
2. `api/routes_validate.py:validate()` (a sync `def`, so FastAPI runs it in a
   worker thread — it never blocks the event loop).
3. It calls `core.validation.classify(number)` (pure CPU, offline) and, for tier
   1–2, `core.lookup.enrich(result, tier)` (network, cached).
4. The result is written as a `Contact` row via the SQLAlchemy session
   (`api/db.py:get_db` dependency), then returned as JSON (`ResultSchema`).

### Startup (`api/main.py:lifespan`)
1. `configure_logging()` — structured JSON logs.
2. `_restore_database()` — if `appinfo.log` exists, decrypt it, point the engine
   at that database, and **connection-test it**; if unreachable, fall back to the
   default `DATABASE_URL` so the app always boots.
3. `db.init_db()` — `create_all()` (idempotent) on the active engine.
4. `settings_store.load_persisted()` — load settings from the DB `app_settings`
   table into the in-memory `settings` object.

---

## 1. Validate one number

**UI:** `web/src/components/SingleCheck.tsx` → `api.validateOne()` → `POST /validate`.
**Code:** `core/validation.py`.

Nitty-gritty:
- `phonenumbers.parse(raw, default_region="US")` — US is the default region, so a
  national-format number like `(415) 555-2671` parses without a country code.
- `is_valid_number()`, `number_type()`, `region_code_for_number()`, and
  `carrier.name_for_number()` produce validity/type/region/carrier.
- **The mapping that matters** (`_TYPE_TO_LINE` + `_disposition`): US numbers
  almost always come back as `FIXED_LINE_OR_MOBILE` because the NANP shares ranges
  — we map that to `mobile` → disposition `mobile_active` (an optimistic guess
  Tier 1 can correct). `FIXED_LINE` → `landline`; `VOIP` → `voip`; `TOLL_FREE`
  and anything uncategorizable → `unknown`; unparseable → `invalid_format`.
- The disposition vocabulary (`core/models.py:Disposition`) is the single source
  of truth shared by the API, CLI, web, and export.

---

## 2. Validate a file + export

**UI:** `web/src/components/FileDrop.tsx`. **Code:** `core/ingest.py`,
`core/export.py`, `api/routes_validate.py`.

Nitty-gritty:
- The browser parses the spreadsheet **client-side** with SheetJS
  (`web/src/parse.ts`), which is **lazy-loaded** (`await import("xlsx")`) so the
  429 KB library isn't in the initial page bundle. It reads the first sheet's
  first column and skips row 0 (the header).
- It splits numbers into chunks of 50 and uploads them **4 in parallel**
  (bounded concurrency, results kept in input order via indexed slots) to
  `POST /validate/batch` as tiny CSV files, all sharing one `batch_id`.
- Server side: `read_numbers_from_bytes()` re-parses each chunk (pandas), each
  number is validated + persisted as a `Contact` with the shared `batch_id`.
  A guard rejects any single request over `MAX_BATCH_NUMBERS` (5000) with 413.
- **Export:** `GET /export/{batch_id}` reconstructs `Result`s from the persisted
  `Contact` rows and streams an `.xlsx` (`write_results_to_buffer`, openpyxl) with
  a `Content-Disposition` attachment header.
- The results table renders only the first 500 rows (the export has them all) so
  a 10k-row upload stays responsive.

---

## 3. Lookup tiers (Twilio)

**Code:** `core/lookup.py`, `core/twilio_client.py`.

Nitty-gritty:
- Tier 0 is offline (§1). Tier 1 calls Twilio Lookup v2 with
  `fields="line_type_intelligence"`; Tier 2 adds `line_status` (gated behind
  `TWILIO_LOOKUP_TIER2_ENABLED`).
- The Twilio client is built lazily with **API-key auth**
  (`Client(api_key, api_secret, account_sid)`); if creds are missing it raises
  `LookupNotConfigured` so callers can fall back (CLI) or 503 (API).
- **Caching + rate limiting:** results are cached per `(e164, tier)` in-process;
  a token-bucket-ish limiter caps real calls at ~15/sec (`_RateLimiter`). Calls
  are wrapped in `with_retry` (`core/retry.py`) that retries only transient 5xx/
  network errors.
- **Mapping:** Twilio's `line_type_intelligence.type` (`mobile`/`landline`/
  `voip`/`tollFree`…) overrides the offline guess; Tier 2's `line_status` can
  downgrade a mobile to `mobile_inactive`. Nested keys are snake_case
  (`carrier_name`, `type`) — read directly.

---

## 4. Compliance gate (enforced before every dial)

**Code:** `core/compliance.py` (pure logic) + `api/compliance_store.py` (DB).
**Endpoints:** `/consent`, `/dnc`, `/audit`.

This is the most important safety code. `check_dialable(e164, store)` runs three
gates **in order** and raises `CallBlocked` (→ HTTP 403) on the first failure,
writing an audit row each time:

1. **Consent** — `consent_ok`: true only if a `ConsentRecord` exists (and isn't
   expired) **or** the number is on `DIAL_ALLOWLIST`. Controlled by
   `REQUIRE_CONSENT` (default true).
2. **DNC** — `dnc_ok`: false if the number is in `DNCEntry`.
3. **Calling window** — `within_calling_window`: the number's **timezone is
   derived from its area code** via `phonenumbers.timezone.time_zones_for_number`,
   then the current local time is checked against `ALLOWED_CALLING_HOURS_LOCAL`
   (default `08:00–21:00`). If the timezone can't be determined, it's lenient
   (doesn't block).

Layering trick: `core/compliance.py` can't import `api/` (the DB layer), so the
gates take a `ComplianceStore` **Protocol**; `api/compliance_store.py` implements
it with SQLAlchemy. Every check, block, opt-out, and dial writes to `AuditLog`.

In-call opt-out: if a caller says "stop"/"remove me"/etc. (`is_opt_out`), the
relay adds them to DNC and ends the call.

---

## 5. Mode 1 calling — Screen (human vs machine)

**UI:** `web/src/components/CallConsole.tsx`. **Code:** `core/calling.py`,
`api/routes_calls.py`, `api/routes_twilio.py`.

Nitty-gritty:
- `POST /calls` enforces the concurrency cap (`MAX_CONCURRENT_CALLS`, → 429),
  persists a `Call` row, then `place_call()` runs the compliance gate and creates
  the Twilio call with `machine_detection="Enable"`, `async_amd="true"`, and
  status/AMD callbacks pointing at `/twilio/status?call_id=…` (URL built from
  `PUBLIC_BASE_URL`).
- **State machine** (`Call.status`): Twilio's lifecycle callbacks hit
  `/twilio/status`, mapped by `map_twilio_status` to
  `queued → dialing → in_progress → completed/failed`.
- **The decision** (`decide_mode1`): when AMD posts `AnsweredBy`, a human + "hang
  up" → outcome `human_confirmed` and we hang up via the REST API
  (`client.calls(sid).update(status="completed")`, best-effort); a human +
  "connect" → `connected`; a machine → `voicemail`. `fax`/`unknown` → wait.
- The webhook returns 204 and broadcasts the new state to the browser over
  `WS /ws/calls/{id}` (a `ConnectionManager` keyed by call id).

---

## 6. Mode 2 calling — AI conversation (ConversationRelay)

**Code:** `core/calling.py:voice_twiml`, `api/routes_twilio.py:twilio_relay`,
`core/llm.py`, `core/compliance.py:disclosure_line`.

Nitty-gritty:
- `POST /twilio/voice` returns `<Connect><ConversationRelay url="wss://…/twilio/
  relay?call_id=…"/></Connect>`. Twilio handles speech-to-text and text-to-speech;
  we only exchange text over the WebSocket.
- **The WS protocol** (verified against Twilio docs): Twilio sends `setup`
  (includes `from`/`to`), `prompt` (with `voicePrompt` + `last`), `interrupt`,
  `dtmf`, `error`. We send `{"type":"text","token":"…","last":true}` to be spoken.
- **Disclosure is enforced in code**, not the prompt: on `setup` we speak
  `disclosure_line(...) + opening_line` first ("this is an automated AI…"), using
  the configurable `disclosure_identity`.
- Each final `prompt` → append to history → `core/llm.py:next_reply()` calls
  Claude (`claude-opus-4-8`, official SDK, built-in retry) with the operator's
  system prompt → reply spoken back + persisted.
- **Performance:** the blocking Claude call runs via `asyncio.to_thread`, and so
  do the transcript DB writes (`_persist_turn_sync`), so many concurrent calls
  don't stall the event loop. The socket has an idle timeout
  (`RELAY_WS_IDLE_TIMEOUT`).
- **Recording-consent gate:** `TranscriptTurn` rows are only persisted when
  `recording_consent` is set; the live operator view streams regardless.

---

## 7. Settings (stored in the database)

**UI:** `web/src/components/Settings.tsx`. **Code:** `api/settings_store.py`,
`api/routes_settings.py`.

Nitty-gritty:
- Settings live in the DB `app_settings` table (key/value), not a file. On
  startup `load_persisted()` reads them; `save()` writes them. `apply_overrides`
  coerces stored strings back to the field's native type (bool/int) and resets
  the cached Twilio/LLM clients when a credential or model changes.
- **Secrets are write-only:** `GET /settings` returns plain fields plus a
  `<secret>_set` boolean — never the secret value. On `PUT`, a blank secret means
  "leave unchanged".
- **Verify buttons:** `POST /settings/test/twilio` fetches the Twilio account;
  `POST /settings/test/anthropic` sends a 5-token "ping" to Claude. Both return
  `{ok, detail}` and never throw.

---

## 8. Database (MSSQL primary; the whole app)

**UI:** `web/src/components/DatabaseSettings.tsx`. **Code:** `api/external_db.py`,
`api/crypto_store.py`, `api/db.py`, `api/routes_database.py`.

Nitty-gritty:
- `api/db.py` holds a **rebindable** engine: `SessionLocal` is one object;
  `configure_database(url)` swaps the bound engine, so `get_db()` always uses the
  current one. Every string column has an explicit length so the DDL is valid on
  SQL Server (un-bounded `NVARCHAR(MAX)` can't be indexed).
- `PUT /database` builds a SQLAlchemy URL from your fields (`build_url`:
  `mssql+pyodbc://…?driver=ODBC+Driver+18…` / `postgresql+psycopg://…` /
  `sqlite:///…`), **verifies** it (`SELECT 1`), switches the app's engine to it,
  `create_all()` the tables, then encrypts the connection into `appinfo.log`
  (Fernet/AES, key derived from `APP_SECRET`) and migrates settings into it.
- `GET /database` reports `connected: true` only when the app is *actually* on the
  saved DB (`_active_matches`) and it answers — so a boot-time fallback is shown
  honestly as disconnected.
- **Pooling/locking:** server DBs get a connection pool with pre-ping + recycle;
  SQLite gets WAL mode + `busy_timeout` to avoid "database is locked" under load.

---

## 9. The CLI (`pn`)

**Code:** `cli/pn.py`. Validation runs locally via `core`; calling/compliance
commands hit the API at `PHONE_SUITE_API_URL` (default `http://localhost:8000`)
using stdlib `urllib` (no extra deps), with friendly errors if the API is down.

Commands: `validate`, `validate-file`, `status`, `call`, `calls`, `call-get`,
`transcript`, `consent`, `consent-status`, `dnc`, `dnc-list`, `audit`, `version`.

**Launch from the UI:** Settings → "Open CLI window" → `POST /cli/launch` →
`_open_cli_terminal()` spawns a terminal on the host (PowerShell on Windows)
running `uv run pn --help`. Gated by `ENABLE_CLI_LAUNCH` (disable in hosted
deployments — it starts a process on the server machine).

---

## 10. How it stays fast and doesn't break under load

- **Sync endpoints run in a threadpool**; the only async paths (WebSockets)
  offload all blocking DB and LLM work via `asyncio.to_thread`.
- **DB:** pooled connections (pre-ping/recycle) for servers; WAL for SQLite.
- **Batch cap** (5000/request) and **client-side chunking** keep any one request
  small; uploads run 4-in-parallel.
- **Frontend:** lazy-loaded Excel lib (small initial bundle), capped table
  rendering, toasts instead of blocking dialogs.
- **Safety caps:** `MAX_CONCURRENT_CALLS` (429 when exceeded), relay idle timeout.
- **Resilience:** the app always boots even if the configured external DB is
  down, and external-service failures degrade gracefully (503/502 with clear
  messages, never a crash).

For the documented scale-up (Postgres/MSSQL, Redis/RQ workers, shared lookup
cache, Zoho write-back), see the "Scaling" section of `README.md` and the
`TODO(scale)` markers in the code.
