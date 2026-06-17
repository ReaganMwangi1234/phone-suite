import { useEffect, useState, type ReactNode } from "react";
import {
  getSettings,
  launchCli,
  testAnthropic,
  testTwilio,
  updateSettings,
} from "../api";
import type { SettingsView } from "../types";
import { useToast } from "./Toast";

interface Plain {
  twilio_caller_id: string;
  public_base_url: string;
  anthropic_model: string;
  disclosure_identity: string;
  default_system_prompt: string;
  default_opening_line: string;
  allowed_calling_hours_local: string;
  dial_allowlist: string;
  max_concurrent_calls: number;
  twilio_lookup_tier2_enabled: boolean;
  require_consent: boolean;
}

const EMPTY_SECRETS = {
  twilio_account_sid: "",
  twilio_api_key: "",
  twilio_api_secret: "",
  twilio_auth_token: "",
  anthropic_api_key: "",
};

function SavedChip({ set }: { set: boolean }) {
  return set ? (
    <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium text-emerald-700">
      ✓ saved
    </span>
  ) : (
    <span className="rounded-full bg-gray-100 px-2 py-0.5 text-xs text-gray-500">
      not set
    </span>
  );
}

const inputCls =
  "w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500";

export default function Settings({ onSaved }: { onSaved: () => void }) {
  const { notify } = useToast();
  const [view, setView] = useState<SettingsView | null>(null);
  const [plain, setPlain] = useState<Plain | null>(null);
  const [secrets, setSecrets] = useState({ ...EMPTY_SECRETS });
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    getSettings()
      .then((s) => {
        setView(s);
        setPlain({
          twilio_caller_id: s.twilio_caller_id,
          public_base_url: s.public_base_url,
          anthropic_model: s.anthropic_model,
          disclosure_identity: s.disclosure_identity,
          default_system_prompt: s.default_system_prompt,
          default_opening_line: s.default_opening_line,
          allowed_calling_hours_local: s.allowed_calling_hours_local,
          dial_allowlist: s.dial_allowlist,
          max_concurrent_calls: s.max_concurrent_calls,
          twilio_lookup_tier2_enabled: s.twilio_lookup_tier2_enabled,
          require_consent: s.require_consent,
        });
      })
      .catch((e) => notify(e instanceof Error ? e.message : String(e), "error"));
  }, [notify]);

  function setField<K extends keyof Plain>(key: K, value: Plain[K]) {
    setPlain((p) => (p ? { ...p, [key]: value } : p));
  }

  /** Apply the currently-entered form (plain fields + any typed secrets) to the
   *  backend and refresh the view. Shared by Save and the Test buttons so that
   *  testing always checks what you just typed. */
  async function persist(): Promise<void> {
    if (!plain) return;
    const payload: Record<string, unknown> = { ...plain };
    for (const [k, v] of Object.entries(secrets)) {
      if (v.trim()) payload[k] = v.trim();
    }
    const updated = await updateSettings(payload);
    setView(updated);
    setSecrets({ ...EMPTY_SECRETS });
  }

  async function save() {
    setBusy(true);
    try {
      await persist();
      notify("Settings saved ✓", "success");
      onSaved();
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), "error");
    } finally {
      setBusy(false);
    }
  }

  async function runTest(fn: () => Promise<{ ok: boolean; detail: string }>) {
    setBusy(true);
    try {
      await persist(); // save what's typed first, then test it
      const r = await fn();
      notify(r.detail, r.ok ? "success" : "error");
      onSaved();
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), "error");
    } finally {
      setBusy(false);
    }
  }

  if (!plain || !view) {
    return <p className="text-sm text-gray-400">Loading settings…</p>;
  }

  return (
    <div className="space-y-6">
      {/* Twilio */}
      <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
        <h3 className="text-base font-semibold text-gray-900">📡 Twilio (calling & lookups)</h3>
        <p className="mb-4 text-xs text-gray-500">
          From the Twilio Console. Use the quick way — <strong>Account SID +
          Auth Token</strong> — or, for finer-grained access, an API Key SID +
          Secret (leave the Auth Token blank then).
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Secret label="Account SID" value={secrets.twilio_account_sid} set={view.twilio_account_sid_set} onChange={(v) => setSecrets((s) => ({ ...s, twilio_account_sid: v }))} />
          <Secret label="Auth Token" value={secrets.twilio_auth_token} set={view.twilio_auth_token_set} onChange={(v) => setSecrets((s) => ({ ...s, twilio_auth_token: v }))} />
          <Secret label="API Key SID (optional)" value={secrets.twilio_api_key} set={view.twilio_api_key_set} onChange={(v) => setSecrets((s) => ({ ...s, twilio_api_key: v }))} />
          <Secret label="API Secret (optional)" value={secrets.twilio_api_secret} set={view.twilio_api_secret_set} onChange={(v) => setSecrets((s) => ({ ...s, twilio_api_secret: v }))} />
          <Field label="Caller ID (your Twilio number)">
            <input className={inputCls} placeholder="+15551234567" value={plain.twilio_caller_id} onChange={(e) => setField("twilio_caller_id", e.target.value)} />
          </Field>
          <Field label="Public webhook URL (ngrok)">
            <input className={inputCls} placeholder="https://xxxx.ngrok.app" value={plain.public_base_url} onChange={(e) => setField("public_base_url", e.target.value)} />
          </Field>
          <label className="flex items-center gap-2 self-end text-sm text-gray-700">
            <input type="checkbox" checked={plain.twilio_lookup_tier2_enabled} onChange={(e) => setField("twilio_lookup_tier2_enabled", e.target.checked)} />
            Enable Tier 2 lookup (line status)
          </label>
        </div>
        <button onClick={() => void runTest(testTwilio)} disabled={busy} className="mt-4 rounded-lg bg-indigo-50 px-3 py-1.5 text-sm font-medium text-indigo-700 hover:bg-indigo-100 disabled:opacity-50">
          Test Twilio connection
        </button>
      </div>

      {/* Claude */}
      <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
        <h3 className="text-base font-semibold text-gray-900">🤖 Claude (AI conversation)</h3>
        <p className="mb-4 text-xs text-gray-500">
          Needed only for Mode 2 (AI talks on the call). Get a key at
          console.anthropic.com → API Keys.
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Secret label="Anthropic API key" value={secrets.anthropic_api_key} set={view.anthropic_api_key_set} onChange={(v) => setSecrets((s) => ({ ...s, anthropic_api_key: v }))} />
          <Field label="Model">
            <input className={inputCls} value={plain.anthropic_model} onChange={(e) => setField("anthropic_model", e.target.value)} />
          </Field>
        </div>
        <button onClick={() => void runTest(testAnthropic)} disabled={busy} className="mt-4 rounded-lg bg-indigo-50 px-3 py-1.5 text-sm font-medium text-indigo-700 hover:bg-indigo-100 disabled:opacity-50">
          Test Claude connection
        </button>
      </div>

      {/* Conversation defaults */}
      <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
        <h3 className="text-base font-semibold text-gray-900">🗣️ Conversation defaults</h3>
        <p className="mb-4 text-xs text-gray-500">
          Used for AI calls. The disclosure line ("this is an automated AI…") is
          always spoken first and includes this identity.
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Who is calling (disclosure identity)">
            <input className={inputCls} value={plain.disclosure_identity} onChange={(e) => setField("disclosure_identity", e.target.value)} />
          </Field>
          <Field label="Default opening line">
            <input className={inputCls} value={plain.default_opening_line} onChange={(e) => setField("default_opening_line", e.target.value)} />
          </Field>
          <div className="sm:col-span-2">
            <Field label="Default system prompt">
              <textarea className={inputCls} rows={2} value={plain.default_system_prompt} onChange={(e) => setField("default_system_prompt", e.target.value)} />
            </Field>
          </div>
        </div>
      </div>

      {/* Calling rules */}
      <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
        <h3 className="text-base font-semibold text-gray-900">🛡️ Calling rules</h3>
        <p className="mb-4 text-xs text-gray-500">
          Safety guardrails applied before every call.
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Allowed calling hours (local)">
            <input className={inputCls} placeholder="08:00-21:00" value={plain.allowed_calling_hours_local} onChange={(e) => setField("allowed_calling_hours_local", e.target.value)} />
          </Field>
          <Field label="Max concurrent calls">
            <input type="number" min={1} className={inputCls} value={plain.max_concurrent_calls} onChange={(e) => setField("max_concurrent_calls", Number(e.target.value))} />
          </Field>
          <Field label="Dial allow-list (comma-separated)">
            <input className={inputCls} placeholder="+1555…,+1555…" value={plain.dial_allowlist} onChange={(e) => setField("dial_allowlist", e.target.value)} />
          </Field>
          <label className="flex items-center gap-2 self-end text-sm text-gray-700">
            <input type="checkbox" checked={plain.require_consent} onChange={(e) => setField("require_consent", e.target.checked)} />
            Require consent before dialing
          </label>
        </div>
      </div>

      <button onClick={() => void save()} disabled={busy} className="rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow hover:bg-indigo-500 disabled:opacity-50">
        {busy ? "Saving…" : "Save settings"}
      </button>

      {/* Command line */}
      <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-base font-semibold text-gray-900">🖥️ Command line (pn)</h3>
          <button
            onClick={async () => {
              try {
                await launchCli();
                notify("Opening a CLI terminal on the server machine…", "success");
              } catch (e) {
                notify(e instanceof Error ? e.message : String(e), "error");
              }
            }}
            className="rounded-lg bg-gray-800 px-3 py-1.5 text-sm font-medium text-white hover:bg-gray-700"
          >
            Open CLI window
          </button>
        </div>
        <p className="mb-3 text-xs text-gray-500">
          Opens a terminal on the machine running the backend. Everything in the
          app is also scriptable from the <code>pn</code> command:
        </p>
        <ul className="grid gap-1 text-xs text-gray-600 sm:grid-cols-2">
          <li><code>pn validate &lt;number&gt;</code> — check one number</li>
          <li><code>pn validate-file &lt;path&gt;</code> — bulk validate a file</li>
          <li><code>pn status</code> — integration status</li>
          <li><code>pn call &lt;number&gt;</code> — place a guarded call</li>
          <li><code>pn calls</code> — list recent calls</li>
          <li><code>pn call-get &lt;id&gt;</code> — one call's status</li>
          <li><code>pn transcript &lt;id&gt;</code> — a call's transcript</li>
          <li><code>pn consent &lt;number&gt;</code> — record consent</li>
          <li><code>pn consent-status &lt;number&gt;</code> — check consent</li>
          <li><code>pn dnc &lt;number&gt;</code> — add to do-not-call</li>
          <li><code>pn dnc-list</code> — list do-not-call</li>
          <li><code>pn audit</code> — compliance audit log</li>
        </ul>
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <label className="mb-1 block text-xs font-medium text-gray-600">{label}</label>
      {children}
    </div>
  );
}

function Secret({
  label,
  value,
  set,
  onChange,
}: {
  label: string;
  value: string;
  set: boolean;
  onChange: (v: string) => void;
}) {
  return (
    <div>
      <div className="mb-1 flex items-center justify-between">
        <label className="text-xs font-medium text-gray-600">{label}</label>
        <SavedChip set={set} />
      </div>
      <input
        type="password"
        className={inputCls}
        placeholder={set ? "•••••• (leave blank to keep)" : "paste value"}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </div>
  );
}
