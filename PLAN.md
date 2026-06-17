# Phone Validation + AI Calling — Build Plan & Claude Code Prompt Pack

**Goal:** ship a working proof-of-concept by EOD that (1) validates phone numbers typed manually or imported from Excel/CSV, and (2) places AI-driven outbound calls with two modes — *screen-and-hang-up-on-human* and *scripted-AI-conversation-with-live-transcript* — all built with **Python + React/TypeScript + a CLI**, and structured so it scales past the POC.

This plan extends your existing *"Phone Validation Plan — Tiered Lookup + Lovable App"* spec. The validation tiers (0–2) and dispositions carry over unchanged; we swap the Lovable/Supabase frontend for a Python backend + React-TS frontend + CLI, and we add the calling layer your original doc intentionally left on the shelf.

---

## 0. How to use this document

This is written to be fed to **Claude Code** in phases. Each phase in Section 12 (the Prompt Pack) is a self-contained, copy-paste prompt with acceptance criteria. Run them in order; each builds on the last. Sections 1–11 are the context Claude Code needs — drop this whole file into your repo as `PLAN.md` (or `CLAUDE.md`) so the agent can reference it throughout.

Suggested EOD path: Phases P0–P4 give you a fully working **validation** product (web + CLI) in the first half of the day. Phases P5–P8 add calling and compliance in the second half. If you run short on time, P0–P4 alone is a shippable POC.

---

## 1. What we're building (POC scope)

In scope for the EOD proof-of-concept:

- **Validation**: single number, or Excel/CSV upload of a column of numbers → each row classified into a disposition, exportable back to Excel. Offline validation is free and instant; Twilio Lookup tiers are opt-in.
- **CLI**: same validation engine from the terminal, plus a guarded `call` command.
- **AI calling — Mode 1 (Screen)**: place a call, detect whether a human or a machine answered (AMD). The operator pre-configures the action on human pickup: *hang up* (just confirm a live human exists) or *connect/transcribe*.
- **AI calling — Mode 2 (Converse)**: operator writes a system prompt + opening line; the AI conducts the call and we see both sides of the conversation transcribed live in the UI and stored.
- **Compliance spine**: consent ledger, do-not-call suppression, mandatory AI self-disclosure, calling-window enforcement, recording-consent gating, audit log. Dialing is blocked unless these checks pass.

Explicitly deferred (post-POC, noted in Section 11): predictive dialing, multi-tenant auth, full Postgres migration, Zoho write-back automation, horizontal call concurrency at scale.

---

## 2. Architecture (one page)

```
                         ┌───────────────────────────────┐
                         │   React + TypeScript (Vite)    │
                         │  • Single-number check         │
                         │  • Excel/CSV drop + table      │
                         │  • Call console + live          │
                         │    transcript (WebSocket)      │
                         └───────────────┬───────────────┘
                                         │ HTTPS / WSS
                                         ▼
        ┌────────────────────────────────────────────────────────────┐
        │                 FastAPI backend (Python)                    │
        │  REST:  /validate  /validate/batch  /calls  /export         │
        │  WS:    /ws/calls/{id}    (live transcript + status)        │
        │  Webhooks: /twilio/voice  /twilio/status  /twilio/relay     │
        └───────┬───────────────────────┬───────────────────┬────────┘
                │                       │                   │
                ▼                       ▼                   ▼
       ┌────────────────┐     ┌──────────────────┐  ┌────────────────┐
       │  core (shared) │     │   DB (SQLite →    │  │   Compliance   │
       │  • validation  │     │   Postgres)       │  │  • consent     │
       │  • lookup tiers│     │  contacts, calls, │  │  • DNC check   │
       │  • disposition │     │  transcripts,     │  │  • call window │
       │  • calling     │     │  consent, audit   │  │  • AI disclose │
       └───────┬────────┘     └──────────────────┘  └────────────────┘
               │ (same package imported by CLI)
               ▼
       ┌────────────────┐                    ┌──────────────────────────┐
       │  CLI (Typer)   │                    │   Twilio                 │
       │  pn validate   │                    │  • Lookup v2 (tiers 0–2) │
       │  pn validate-  │                    │  • Programmable Voice    │
       │     file       │                    │  • AMD (human/machine)   │
       │  pn call       │                    │  • ConversationRelay     │
       └────────────────┘                    │    (STT+TTS) ── LLM ─────┤
                                             └──────────┬───────────────┘
                                                        ▼
                                              ┌──────────────────┐
                                              │  LLM (Claude)    │
                                              │  drives Mode 2   │
                                              │  conversation    │
                                              └──────────────────┘
```

Key idea: **one shared `core` Python package** holds validation, lookup, disposition, and calling logic. The FastAPI backend and the CLI both import it, so there is exactly one implementation and the CLI is never a second-class citizen.

---

## 3. Tech stack and why

| Layer | Choice | Why |
|---|---|---|
| Shared core | Python package (`core/`) | One engine for API + CLI. No duplicated logic. |
| Offline validation | `phonenumbers` (Google libphonenumber port) | Free, instant, offline E.164 normalization, validity, region, line type, carrier. Handles ~90% of junk before any paid call. |
| Online validation | Twilio Lookup v2 | Tiers 0–2 from your existing plan: line type intelligence, line status. |
| Spreadsheets | `pandas` + `openpyxl` (backend), SheetJS/`xlsx` (browser) | Read first column, ignore header, export results with disposition. |
| Backend | FastAPI + Uvicorn | Async, first-class WebSockets (live transcript), trivial webhook handling for Twilio. |
| CLI | Typer + Rich | Type-hinted commands, pretty tables, progress bars. |
| Frontend | React + TypeScript + Vite + Tailwind | Fast POC, type safety, easy table + drop-zone + live console. |
| DB | SQLite (POC) → Postgres (scale) | SQLAlchemy models so the swap is a connection-string change. |
| Voice pipeline | Twilio **ConversationRelay** (primary) | Twilio handles speech-to-text + text-to-speech; you supply LLM text over a WebSocket. Fastest path to a talking agent with transcripts. Keeps you in the Twilio account you already need for Lookup. |
| LLM | Claude (Anthropic API) | Drives Mode 2 conversation from the operator's system prompt. |
| Async/queue (scale) | Redis + RQ/Celery (deferred) | For batched calls and concurrency past the POC. |

Alternatives noted inline in the prompts: a managed voice-agent provider (Vapi / Bland / Retell) if you'd rather not run the media loop yourself, or raw Twilio Media Streams + Deepgram (STT) + ElevenLabs/Cartesia (TTS) if you want full control. ConversationRelay is the recommended POC default because it removes the STT/TTS plumbing while still giving you the transcript.

---

## 4. Repository layout (monorepo)

```
phone-suite/
├── PLAN.md                  # this file
├── README.md
├── .env.example
├── docker-compose.yml
├── pyproject.toml           # uv/poetry: core + api + cli
├── core/
│   ├── __init__.py
│   ├── models.py            # Disposition enum, dataclasses
│   ├── validation.py        # offline phonenumbers logic
│   ├── lookup.py            # Twilio Lookup tiers 0–2
│   ├── ingest.py            # Excel/CSV → list[str]
│   ├── export.py            # results → xlsx
│   ├── calling.py           # Twilio Voice, AMD, ConversationRelay TwiML
│   ├── compliance.py        # consent, DNC, call windows, disclosure
│   └── llm.py               # Claude conversation driver (Mode 2)
├── api/
│   ├── main.py              # FastAPI app
│   ├── routes_validate.py
│   ├── routes_calls.py
│   ├── routes_twilio.py     # voice/status/relay webhooks + WS
│   ├── db.py                # SQLAlchemy engine/session
│   └── schemas.py           # Pydantic request/response
├── cli/
│   └── pn.py                # Typer entrypoint
├── web/
│   ├── index.html
│   ├── package.json
│   └── src/
│       ├── App.tsx
│       ├── api.ts
│       ├── components/
│       │   ├── SingleCheck.tsx
│       │   ├── FileDrop.tsx
│       │   ├── ResultsTable.tsx
│       │   ├── CallConsole.tsx
│       │   └── LiveTranscript.tsx
│       └── types.ts
└── tests/
    ├── test_validation.py
    ├── test_ingest.py
    └── test_compliance.py
```

---

## 5. Phone validation design

Reuse your existing tier model exactly. The only change is that **Tier 0 now runs fully offline** via `phonenumbers` before you ever touch Twilio — cheaper and faster than calling Lookup Basic.

- **Tier 0 (offline, free):** `phonenumbers.parse` → `is_valid_number`, `number_type` (mobile / fixed line / VoIP / toll-free), region, `carrier.name_for_number`. Kills malformed/impossible numbers and flags landline/VoIP for "don't SMS."
- **Tier 1 (Twilio Lookup, ~$0.008):** `Fields=line_type_intelligence` for authoritative carrier line type when offline type is ambiguous.
- **Tier 2 (Twilio Lookup, beta/quote):** `Fields=line_status` for active/inactive/unreachable on mobile.

Disposition labels stay identical to your spec: `invalid_format`, `landline`, `voip`, `mobile_inactive`, `mobile_active`, `unknown`. The CLI, API, and export all emit this same `Disposition` column.

Tier control is an explicit choice in both UI and CLI ("validate only / + line type / + active status"), so free passes run first and paid lookups only hit surviving numbers.

---

## 6. AI calling design

### 6.1 Mode 1 — Screen (human vs machine, optional hang-up)

Place an outbound call with Twilio Answering Machine Detection enabled (`MachineDetection=Enable`). Twilio's status callback returns `AnsweredBy` = `human`, `machine_start`, `machine_end_beep`, `fax`, `unknown`, etc. The operator pre-selects the on-human action:

- **Hang up on human** → call's only purpose is to confirm a real person answers; record disposition `human_confirmed`, then disconnect. (Use this only where a live-answer signal is genuinely needed and consent exists — see compliance.)
- **Connect / transcribe** → keep the line and proceed to Mode 2's pipeline.

On machine → optionally leave a pre-recorded message or just disconnect with disposition `voicemail`.

State machine: `queued → dialing → in-progress → (answered_by branch) → completed/failed`, persisted on the `Call` row and pushed to the UI over the WebSocket.

### 6.2 Mode 2 — Converse (scripted AI + live transcript)

Operator writes two things in the UI:
1. A **system prompt** (the AI's role, goal, tone, guardrails).
2. An **opening line** (the first thing said when the call connects).

Flow:
1. Backend places the call. TwiML returns `<Connect><ConversationRelay url="wss://.../twilio/relay" .../>`.
2. **ConversationRelay** does speech-to-text on the human and text-to-speech on the AI; your WebSocket handler receives the human's transcribed turns and sends back the AI's text.
3. Each human turn → appended to the conversation → sent to **Claude** with the operator's system prompt → Claude's reply streamed back to ConversationRelay to be spoken, and simultaneously written to the DB and pushed to the frontend's live transcript.
4. Both sides (AI + person) are stored as `TranscriptTurn` rows (`speaker`, `text`, `timestamp`) and rendered live in the Call Console.

The **first AI utterance must be the disclosure line** (Section 8) — this is enforced in code, prepended ahead of the operator's opening line, not left to the prompt.

Pipeline alternatives if ConversationRelay doesn't fit:
- **Managed** (fastest, least control): Vapi / Bland / Retell — pass system prompt + first message, receive transcript via webhook. Swap `core/calling.py` for the provider SDK; everything else (DB, UI, compliance) is unchanged.
- **DIY** (most control): Twilio Media Streams (raw audio WS) → Deepgram/AssemblyAI STT → Claude → ElevenLabs/Cartesia TTS → back to Twilio. More moving parts; choose only if you need custom voices/barge-in tuning.

---

## 7. Data model

```
Contact      (id, raw_input, e164, region, line_type, carrier,
              disposition, source_file, created_at)

Call         (id, contact_id, mode, twilio_sid, status, answered_by,
              on_human_action, system_prompt, opening_line,
              recording_consent, consent_ref, started_at, ended_at,
              outcome, error)

TranscriptTurn (id, call_id, speaker['ai'|'human'|'system'],
                text, ts, is_final)

ConsentRecord (id, e164, basis['prior_express'|'prior_written'|...],
               source, captured_at, expires_at, evidence_uri)

DNCEntry      (id, e164, reason, added_at)        # suppression list

AuditLog      (id, actor, action, target_e164, call_id, meta_json, ts)
```

All call-related writes also append to `AuditLog` so you can reconstruct who dialed whom, when, with what consent basis.

---

## 8. Compliance & safety — build requirements (not optional)

These are enforced in `core/compliance.py` and checked **before any dial**. A call that fails any gate is blocked and logged, never placed.

1. **Consent gate.** A number is dialable only if it has a valid `ConsentRecord` (or is on an explicit allow-list for a lawful basis you've documented). No consent → no dial. AI-voice calls to US wireless numbers generally require *prior express consent* under TCPA; the FCC's Feb-2024 declaratory ruling treats AI-generated voices as "artificial," so this applies to your Mode 2 calls.
2. **DNC suppression.** Check the number against your internal `DNCEntry` list (and your process for the national/state Do-Not-Call registries) before dialing. Provide an in-call and post-call opt-out path that writes to `DNCEntry`.
3. **Mandatory AI self-disclosure.** The first thing the AI says on every Mode 2 call is a disclosure that the caller is an automated/AI system, plus who's calling and why. Enforced in code, prepended before the operator's opening line. Several states (e.g. California's bot-disclosure law) require this; treat it as universal.
4. **Recording/transcription consent.** Transcribing is recording. In all-party-consent states you must get consent before capturing the conversation. Gate transcription on `recording_consent`; in two-party states, the disclosure line includes the recording notice and you proceed only on agreement.
5. **Calling-window enforcement.** Block dials outside permitted local hours for the called number's timezone (commonly 8am–9pm local). Derive timezone from area code / Lookup region.
6. **Caller ID & identification.** Use a registered caller ID you own; identify the calling party. Don't spoof.
7. **Audit everything.** Every dial attempt, consent check, opt-out, and transcript is written to `AuditLog`.

> These are engineering guardrails, not legal advice. Outbound AI calling is regulated differently by jurisdiction and changes frequently — have your own counsel confirm your consent basis, disclosure wording, and recording obligations before you dial real people. The validation half of this product (Sections 5, P1–P4) carries none of this risk and can ship freely.

---

## 9. Environment & accounts checklist

Put these in `.env` (and `.env.example` with blanks). Never ship secrets to the browser — all Twilio/LLM calls happen server-side.

```
# Twilio
TWILIO_ACCOUNT_SID=
TWILIO_API_KEY=
TWILIO_API_SECRET=
TWILIO_CALLER_ID=            # an owned, verified number
TWILIO_LOOKUP_TIER2_ENABLED=false   # line_status is beta/quote-based

# Public webhook base (ngrok in dev)
PUBLIC_BASE_URL=https://<your-ngrok-or-host>

# LLM
ANTHROPIC_API_KEY=

# App
DATABASE_URL=sqlite:///./phone.db
ALLOWED_CALLING_HOURS_LOCAL=08:00-21:00
REQUIRE_CONSENT=true
```

Accounts to set up: Twilio (billing + an owned phone number + API key/secret; request Lookup Line-Status beta if you want Tier 2; ConversationRelay enabled), Anthropic API key, and ngrok (or any public URL) so Twilio can reach your webhooks in dev.

---

## 10. POC milestones (EOD timeline)

| Block | Phases | Outcome |
|---|---|---|
| Morning | P0–P2 | Scaffold + validation core + CLI. `pn validate` and `pn validate-file` work end to end. |
| Midday | P3–P4 | FastAPI + React UI. Upload Excel, see disposition table, export. **Shippable validation POC.** |
| Afternoon | P5–P6 | Twilio voice wired. Mode 1 (screen/hang-up) and Mode 2 (AI convo + live transcript) working on test numbers you own. |
| Late | P7–P8 | Compliance gates enforced; polish, error handling, docker-compose up. |

Hard fallback: if calling integration stalls, P0–P4 is a complete, valuable product on its own — exactly your original plan, now in Python + React instead of Lovable.

---

## 11. Scaling path (after the POC)

- DB: flip `DATABASE_URL` to Postgres (Supabase works; mirrors your original plan). Models are already SQLAlchemy.
- Throughput: move batch validation and call placement onto Redis + RQ/Celery workers; cap concurrent calls; add retry/backoff.
- Caching: cache Lookup results per E.164 (they rarely change) to avoid re-paying.
- Auth/multi-tenant: add org accounts + role-based access; per-org Twilio subaccounts.
- Observability: structured logs, call dashboards, cost-per-tier reporting.
- Zoho write-back: replace manual CSV import with the Zoho API, writing the `phone_status` field directly.

---

## 12. The Claude Code Prompt Pack

Run these in order. Paste one phase at a time. Each ends with **acceptance criteria** — don't move on until they pass.

---

### P0 — Scaffold & tooling

```
Create a monorepo named phone-suite with this layout: a shared Python package `core/`,
a FastAPI app in `api/`, a Typer CLI in `cli/`, a React+TypeScript+Vite app in `web/`,
and a `tests/` dir. Use a single pyproject.toml (uv-managed) that exposes `core`, `api`,
and `cli`. Configure ruff + mypy + pytest. Add `.env.example` with the variables listed
in PLAN.md §9, a docker-compose.yml that runs the api and web, and a README with run
instructions. Add a `pn` console-script entry point for the CLI. Do not write feature
logic yet — just the skeleton, configs, and a passing smoke test.

Acceptance: `uv run pytest` passes (one trivial test), `uv run pn --help` prints,
`uvicorn api.main:app` boots a healthcheck at GET /health, and `pnpm --dir web dev` serves a blank page.
```

### P1 — Validation core (offline, free)

```
Implement `core/validation.py` using the `phonenumbers` library. Provide:
- normalize(raw, default_region="US") -> E.164 string or None
- classify(raw) -> a Result dataclass with: e164, is_valid, region, line_type
  (mobile/fixed_line/voip/toll_free/unknown), carrier, and a `disposition` field using
  this exact enum: invalid_format, landline, voip, mobile_inactive, mobile_active, unknown.
  (Offline can't determine active/inactive, so mobiles resolve to mobile_active here unless
  Tier 1/2 overrides later.)
Implement `core/ingest.py`: read an .xlsx or .csv, take the FIRST column, skip the header
row, return a clean list[str]. Implement `core/export.py`: write a list of Results to .xlsx
including the Disposition column. Write thorough unit tests in tests/ with known good mobile,
known landline, malformed, and international examples.

Acceptance: `uv run pytest tests/test_validation.py tests/test_ingest.py` passes;
classify() returns correct dispositions for the test set.
```

### P2 — CLI

```
Build the Typer CLI in cli/pn.py with Rich output:
- `pn validate <number>`: prints a one-row table with e164, line_type, carrier, disposition.
- `pn validate-file <path> --tier {0,1,2} --out results.xlsx`: ingests the file, runs the
  selected tier(s) via core, shows a progress bar, prints a summary count per disposition,
  and writes results.xlsx.
Tier 0 is the default and fully offline. Wire tiers 1–2 to call into core/lookup.py
(stubbed for now if not yet built). Handle bad input gracefully.

Acceptance: `pn validate +14155552671` prints a correct row; `pn validate-file sample.xlsx
--out out.xlsx` produces an xlsx whose Disposition column matches expectations.
```

### P3 — Twilio Lookup tiers + backend API

```
Implement `core/lookup.py`: thin wrappers over Twilio Lookup v2 — Tier 0 (Basic, free),
Tier 1 (Fields=line_type_intelligence), Tier 2 (Fields=line_status, gated behind
TWILIO_LOOKUP_TIER2_ENABLED). Add per-number caching and a ~15 req/sec rate limit. Map
results onto the disposition enum, with Tier 1/2 overriding the offline guess.

Build the FastAPI backend (api/):
- SQLAlchemy models per PLAN.md §7 (SQLite via DATABASE_URL), with create-all on startup.
- POST /validate {number, tier} -> Result, persisted as a Contact.
- POST /validate/batch (multipart file upload, tier) -> array of Results, persisted.
- GET /export/{batch_id} -> streams an .xlsx.
- GET /health.
Keep Twilio/LLM keys server-side only.

Acceptance: with valid Twilio creds, POST /validate returns correct line_type for a known
mobile and landline; batch upload persists Contacts and /export returns a valid xlsx.
Without creds, Tier 0 still works offline.
```

### P4 — React + TypeScript frontend (validation UI)

```
Build the web/ React+TS app (Vite + Tailwind):
- SingleCheck: input + tier selector (Validate only / +Line type / +Active status) -> calls
  POST /validate, shows the result.
- FileDrop: drag-drop .xlsx/.csv, parse the first column in-browser with the `xlsx` (SheetJS)
  library (skip header), send to POST /validate/batch in batches of 50 with a progress bar.
- ResultsTable: number, valid, line_type, carrier, Disposition (color-coded).
- Export button -> GET /export.
Typed API client in src/api.ts and shared types in src/types.ts mirroring the backend schemas.

Acceptance: I can check one number, drop a sample Excel of mixed numbers, watch progress,
see a correct color-coded disposition table, and download an xlsx. This is the shippable
validation POC.
```

### P5 — Voice infrastructure + Mode 1 (Screen / hang-up-on-human)

```
Implement outbound calling in core/calling.py using Twilio Programmable Voice:
- place_call(e164, mode, on_human_action) creating a call with MachineDetection=Enable and
  status/AMD callbacks to /twilio/status.
- A Call state machine persisted on the Call row: queued->dialing->in-progress->completed/failed,
  recording answered_by.
Add api/routes_twilio.py:
- POST /twilio/voice: returns TwiML for the chosen mode.
- POST /twilio/status: updates Call.answered_by; for Mode 1, branch on AnsweredBy: if 'human'
  and on_human_action=='hangup' -> disposition human_confirmed + hang up; if 'connect' -> proceed;
  if machine -> disposition voicemail.
- WS /ws/calls/{id}: pushes live call status to the frontend.
Add a CallConsole component in web/ to start a Mode 1 call and watch status update live.
Use ngrok/PUBLIC_BASE_URL for webhooks.

IMPORTANT: do not place any real call unless core/compliance.py gates (P7) pass; until P7 is
built, restrict dialing to a hardcoded ALLOWLIST of numbers I own (read from env).

Acceptance: a Mode 1 call to my own phone reports human vs voicemail correctly and, with
hangup selected, disconnects on human answer and records human_confirmed.
```

### P6 — Mode 2 (AI scripted conversation + live transcript)

```
Implement Mode 2 using Twilio ConversationRelay:
- /twilio/voice returns <Connect><ConversationRelay url="wss://PUBLIC_BASE_URL/twilio/relay" .../>.
- WS /twilio/relay handler: receive human transcribed turns from ConversationRelay; maintain the
  conversation; call Claude (core/llm.py) with the operator's system_prompt; stream Claude's reply
  text back to ConversationRelay to be spoken.
- The FIRST AI utterance is always the compliance disclosure line (from core/compliance.py),
  prepended before the operator's opening_line — enforced in code, not the prompt.
- Persist every turn as TranscriptTurn (speaker ai/human, text, ts) and push each turn over
  WS /ws/calls/{id} to the frontend.
core/llm.py: a conversation driver that takes system_prompt + running history -> next AI line.
web/: add a CallConsole form (system prompt textarea + opening line + "Start call") and a
LiveTranscript component that renders both sides in real time.

Acceptance: I enter a system prompt + opening line, call my own phone, hear the disclosure then
the AI conversation, and watch both sides transcribe live in the UI; the full transcript persists.
```

### P7 — Compliance spine (enforced before every dial)

```
Implement core/compliance.py and wire it as a hard gate in place_call():
- consent_ok(e164): true only if a valid ConsentRecord exists (or e164 is on a documented
  allow-list). REQUIRE_CONSENT defaults true.
- dnc_ok(e164): false if the number is in DNCEntry. Provide add_to_dnc() for opt-outs, callable
  in-call (a detected opt-out phrase) and via an API endpoint.
- within_calling_window(e164): derive timezone from region/area code; block outside
  ALLOWED_CALLING_HOURS_LOCAL.
- recording_consent gate: only create/store TranscriptTurns when recording_consent is set; in
  two-party-consent regions, include the recording notice in the disclosure line and require
  agreement.
- disclosure_line(context): returns the mandatory AI + identity + (where needed) recording notice.
Every dial attempt, consent check, opt-out, and block writes to AuditLog. If any gate fails,
raise and refuse the call with a clear reason; never place it.
Add tests for each gate (blocked-by-DNC, outside-window, no-consent, recording-gated transcript).

Acceptance: tests/test_compliance.py passes; a dial to a non-consented or DNC or out-of-window
number is refused and audit-logged; transcripts only persist when recording consent is present.
```

### P8 — Hardening & scale-readiness

```
Polish for a robust POC:
- Consistent error handling + user-facing error toasts in web/.
- Retry/backoff on Twilio + LLM calls; timeouts on the relay WS.
- Concurrency cap on simultaneous calls (env MAX_CONCURRENT_CALLS).
- Structured logging; a /calls list endpoint + a simple call-history view in the UI showing
  status, answered_by, disposition, and a transcript viewer.
- docker-compose up brings up api + web; document the ngrok step for webhooks in README.
- Leave clear TODO markers and a "Scaling" README section for: Postgres swap (DATABASE_URL),
  Redis/RQ workers for batch jobs, Lookup result caching, and Zoho write-back.

Acceptance: `docker-compose up` runs the whole stack; I can validate a batch, place both call
modes against my own numbers with all compliance gates active, view call history with transcripts,
and the code is organized for the documented scale-up.
```

---

## 13. Appendix — quick references

**Disposition enum (shared everywhere):**
`invalid_format`, `landline`, `voip`, `mobile_inactive`, `mobile_active`, `unknown`, plus call dispositions `human_confirmed`, `voicemail`, `no_answer`, `failed`.

**Twilio AnsweredBy values to branch on (Mode 1):**
`human`, `machine_start`, `machine_end_beep`, `machine_end_silence`, `machine_end_other`, `fax`, `unknown`.

**Test-first principle:** every `core/` module ships with unit tests. Calling tests run against numbers you own only.

**Single source of truth:** keep this file in the repo. When Claude Code is unsure of scope, dispositions, compliance rules, or the architecture, it should re-read PLAN.md rather than guess.
