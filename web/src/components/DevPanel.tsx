import type { ReactNode } from "react";

export type DevTab = "validate" | "calling" | "database" | "settings";

interface Block {
  h: string;
  items: string[];
}

// Developer-facing explanation of how each page works (backend, AI, Twilio, DB).
const INFO: Record<DevTab, Block[]> = {
  validate: [
    {
      h: "Request flow",
      items: [
        "Single check → `POST /validate`; file → `POST /validate/batch`. These are sync FastAPI handlers, so they run in a threadpool and never block the event loop.",
        "Each validated number is stored as a `Contact` row in the active database.",
        "`GET /export/{batch_id}` streams an .xlsx rebuilt from those rows (openpyxl).",
      ],
    },
    {
      h: "How validation works",
      items: [
        "Tier 0: `core.validation.classify()` uses Google's libphonenumber (offline) for validity, region, line type, carrier.",
        "US numbers come back as FIXED_LINE_OR_MOBILE (shared NANP ranges) → mapped optimistically to `mobile_active`; Tier 1 can correct it.",
        "Tier 1/2: `core.lookup.enrich()` → Twilio Lookup v2 (`line_type_intelligence`, `line_status`), cached per number, ~15 req/s rate-limited, retried on transient errors.",
      ],
    },
    {
      h: "Frontend",
      items: [
        "The spreadsheet is parsed in the browser with SheetJS (lazy-loaded so it's not in the initial bundle).",
        "Numbers upload in chunks of 50, 4 in parallel, sharing one batch id; the table renders the first 500 rows for speed.",
      ],
    },
    { h: "External services", items: ["Twilio Lookup v2 for Tiers 1–2. Tier 0 is fully offline/free."] },
  ],
  calling: [
    {
      h: "Placing a call",
      items: [
        "`POST /calls` runs the compliance gate, then `core.calling.place_call()` creates a Twilio Programmable Voice call with AMD enabled and status callbacks to `POST /twilio/status`.",
        "A concurrency cap (`MAX_CONCURRENT_CALLS`) returns 429 when too many calls are active.",
        "Call state (`queued→dialing→in_progress→completed/failed`), `answered_by`, and outcome are saved to the `calls` table on every callback.",
      ],
    },
    {
      h: "Mode 1 — Screen",
      items: [
        "Twilio Answering Machine Detection posts `AnsweredBy`; `decide_mode1()` maps it: human + hang-up → `human_confirmed` (REST hangup); human + connect → `connected`; machine → `voicemail`.",
      ],
    },
    {
      h: "Mode 2 — AI conversation",
      items: [
        "`POST /twilio/voice` returns `<Connect><ConversationRelay url=\"wss://…/twilio/relay\"/>`. Twilio does speech-to-text + text-to-speech.",
        "The `WS /twilio/relay` handler receives the human's turns, calls Claude (`claude-opus-4-8`) via `core/llm.py`, and streams replies back as `{type:text, token, last}`.",
        "The AI disclosure line is spoken first — enforced in code, not the prompt. Claude runs off the event loop (`asyncio.to_thread`).",
      ],
    },
    {
      h: "Compliance gate (every dial)",
      items: [
        "consent (`ConsentRecord` or allow-list) · do-not-call (`DNCEntry`) · calling window (timezone derived from the number's area code). Any failure → 403, audited to `AuditLog`.",
      ],
    },
    {
      h: "External services",
      items: [
        "Twilio Voice + AMD + ConversationRelay; Claude (Anthropic) for Mode 2.",
        "Needs Twilio creds + a caller ID + a public `PUBLIC_BASE_URL` (ngrok) so Twilio can reach the webhooks.",
        "Live status + transcript stream to this page over `WS /ws/calls/{id}`.",
      ],
    },
  ],
  database: [
    {
      h: "One engine, everything",
      items: [
        "The whole app shares one SQLAlchemy engine (`api/db.py`), rebindable at runtime via `configure_database()` — contacts, calls, transcripts, consent, DNC, audit, and settings all live in it.",
      ],
    },
    {
      h: "Configuring it",
      items: [
        "`PUT /database` builds a URL (`mssql+pyodbc` / `postgresql+psycopg` / `sqlite`), verifies it with `SELECT 1`, switches the engine, creates all tables, then saves the connection encrypted (Fernet/AES) to `appinfo.log`.",
        "On startup the saved DB is restored and connection-tested; if it's unreachable the app falls back to the default so it still boots (status then shows disconnected).",
      ],
    },
    {
      h: "Load & SQL Server notes",
      items: [
        "Server DBs use a pooled connection (pre-ping + recycle); SQLite uses WAL mode to avoid lock errors.",
        "Every string column has an explicit length so the schema is index-safe on SQL Server. MSSQL needs the ODBC Driver 18 installed on the host.",
      ],
    },
  ],
  settings: [
    {
      h: "Where settings live",
      items: [
        "Settings are stored in the DB `app_settings` table (`api/settings_store.py`), loaded on startup into the in-memory `settings` object, and re-applied on save.",
        "Changing a credential or the model resets the cached Twilio/LLM clients so the next call uses the new value.",
      ],
    },
    {
      h: "Secrets & verification",
      items: [
        "Secrets are write-only: `GET /settings` returns `<secret>_set` booleans, never the value; a blank field on save means 'leave unchanged'.",
        "Twilio auth: Account SID + Auth Token, or API Key SID + Secret. `POST /settings/test/twilio` and `/test/anthropic` verify the keys live.",
      ],
    },
    {
      h: "Ops",
      items: [
        "Structured JSON logging (`LOG_LEVEL`), configurable CORS (`ALLOWED_ORIGINS`), and the CLI launcher (`POST /cli/launch`, gated by `ENABLE_CLI_LAUNCH`).",
      ],
    },
  ],
};

function inline(text: string): ReactNode[] {
  // Render `backtick` segments as <code>.
  return text.split("`").map((seg, i) =>
    i % 2 === 1 ? (
      <code key={i} className="rounded bg-indigo-50 px-1 text-[11px] text-indigo-700">
        {seg}
      </code>
    ) : (
      <span key={i}>{seg}</span>
    ),
  );
}

export default function DevPanel({ tab }: { tab: DevTab }) {
  return (
    <aside className="w-full shrink-0 space-y-4 rounded-xl border border-slate-200 bg-slate-900 p-5 text-slate-100 shadow-sm lg:w-80">
      <div>
        <h3 className="text-sm font-semibold text-white">⚙️ How it works (developer)</h3>
        <p className="text-xs text-slate-400">
          Technical view of this page — backend, AI, Twilio, and the database.
        </p>
      </div>
      {INFO[tab].map((block) => (
        <div key={block.h}>
          <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-indigo-300">
            {block.h}
          </h4>
          <ul className="space-y-1.5">
            {block.items.map((item, i) => (
              <li key={i} className="text-xs leading-relaxed text-slate-300">
                {inline(item)}
              </li>
            ))}
          </ul>
        </div>
      ))}
      <p className="border-t border-slate-700 pt-3 text-[11px] text-slate-500">
        Full internals: <code className="text-slate-300">HOW_IT_WORKS.md</code>
      </p>
    </aside>
  );
}
