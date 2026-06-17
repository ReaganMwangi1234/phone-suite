import { useEffect, useState, type ReactNode } from "react";
import {
  forgetDatabase,
  getDatabaseStatus,
  getDbDrivers,
  listDatabases,
  saveDatabase,
} from "../api";
import type { DatabaseStatus } from "../types";
import { useToast } from "./Toast";

const inputCls =
  "w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500";

interface Form {
  dialect: string;
  server: string;
  port: string;
  database: string;
  username: string;
  password: string;
  encrypt: boolean;
}

const BLANK: Form = {
  dialect: "mssql",
  server: "",
  port: "",
  database: "",
  username: "",
  password: "",
  encrypt: true,
};

export default function DatabaseSettings({ onSaved }: { onSaved: () => void }) {
  const { notify } = useToast();
  const [form, setForm] = useState<Form>(BLANK);
  const [databases, setDatabases] = useState<string[]>([]);
  const [verified, setVerified] = useState(false);
  const [status, setStatus] = useState<DatabaseStatus | null>(null);
  const [drivers, setDrivers] = useState<string[]>([]);
  const [mssqlDriver, setMssqlDriver] = useState("");
  const [busy, setBusy] = useState(false);

  function applyStatus(s: DatabaseStatus) {
    setStatus(s);
    if (s.configured) {
      setForm((f) => ({
        ...f,
        dialect: s.dialect ?? f.dialect,
        server: s.server ?? "",
        port: s.port != null ? String(s.port) : "",
        database: s.database ?? "",
        username: s.username ?? "",
        password: "",
      }));
      if (s.database) setDatabases([s.database]);
    }
  }

  useEffect(() => {
    getDatabaseStatus()
      .then(applyStatus)
      .catch((e) => notify(e instanceof Error ? e.message : String(e), "error"));
    getDbDrivers()
      .then((d) => {
        setDrivers(d.drivers);
        setMssqlDriver(d.mssql_driver);
      })
      .catch(() => setDrivers([]));
  }, [notify]);

  function set<K extends keyof Form>(key: K, value: Form[K]) {
    setForm((f) => ({ ...f, [key]: value }));
    // Server/credential changes invalidate a previous verify.
    if (key === "server" || key === "port" || key === "username" || key === "password" || key === "dialect") {
      setVerified(false);
      setDatabases([]);
    }
  }

  function payload(): Record<string, unknown> {
    return {
      dialect: form.dialect,
      server: form.server,
      port: form.port ? Number(form.port) : null,
      database: form.database,
      username: form.username,
      password: form.password || undefined, // blank keeps stored password
      encrypt: form.encrypt,
    };
  }

  const isSqlite = form.dialect === "sqlite";
  const hasSqlServerDriver = drivers.some((d) =>
    d.toLowerCase().includes("sql server"),
  );

  async function verify() {
    setBusy(true);
    try {
      const r = await listDatabases(payload());
      if (!r.ok) {
        notify(r.detail ?? "Could not connect.", "error");
        return;
      }
      setDatabases(r.databases);
      setVerified(true);
      if (r.databases.length === 0) {
        notify("Connected, but no databases were found on this server.", "info");
      } else {
        notify(`Connected — ${r.databases.length} databases found. Pick one.`, "success");
        if (!r.databases.includes(form.database)) {
          setForm((f) => ({ ...f, database: r.databases[0] }));
        }
      }
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), "error");
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    if (!form.database) {
      notify("Choose a database first.", "error");
      return;
    }
    setBusy(true);
    try {
      applyStatus(await saveDatabase(payload()));
      notify("Database connected & tables ready ✓", "success");
      onSaved();
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), "error");
    } finally {
      setBusy(false);
    }
  }

  async function forget() {
    setBusy(true);
    try {
      applyStatus(await forgetDatabase());
      setForm(BLANK);
      setDatabases([]);
      setVerified(false);
      notify("Database connection removed.", "info");
      onSaved();
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <div className="mb-3 flex items-center justify-between">
        <h3 className="text-base font-semibold text-gray-900">🗄️ Results database</h3>
        {status?.configured ? (
          <span className="rounded-full bg-emerald-100 px-2.5 py-1 text-xs font-medium text-emerald-700">
            ● Connected · {status.dialect} · {status.database}
          </span>
        ) : (
          <span className="rounded-full bg-gray-100 px-2.5 py-1 text-xs text-gray-500">
            ○ Not connected
          </span>
        )}
      </div>
      <p className="mb-4 text-xs text-gray-500">
        Point the whole app at your own database. Enter the server and sign-in,
        click <strong>Verify &amp; list databases</strong>, pick one, then{" "}
        <strong>Save</strong>. The connection is stored encrypted in{" "}
        <code>appinfo.log</code>.
      </p>

      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Database type">
          <select className={inputCls} value={form.dialect} onChange={(e) => set("dialect", e.target.value)}>
            <option value="mssql">Microsoft SQL Server</option>
            <option value="postgresql">PostgreSQL</option>
            <option value="sqlite">SQLite (local file)</option>
          </select>
        </Field>

        {isSqlite ? (
          <Field label="Database file path">
            <input className={inputCls} placeholder="C:\\data\\calls.db" value={form.database} onChange={(e) => set("database", e.target.value)} />
          </Field>
        ) : (
          <>
            <Field label="Server / host">
              <input className={inputCls} placeholder="db.example.com" value={form.server} onChange={(e) => set("server", e.target.value)} />
            </Field>
            <Field label="Port">
              <input className={inputCls} placeholder={form.dialect === "mssql" ? "1433" : "5432"} value={form.port} onChange={(e) => set("port", e.target.value)} />
            </Field>
            <Field label="Username">
              <input className={inputCls} placeholder="sa (blank = Windows auth)" value={form.username} onChange={(e) => set("username", e.target.value)} />
            </Field>
            <Field label="Password">
              <input type="password" className={inputCls} placeholder={status?.password_set ? "•••••• (leave blank to keep)" : "password"} value={form.password} onChange={(e) => set("password", e.target.value)} />
            </Field>
            {form.dialect === "mssql" && (
              <label className="flex items-center gap-2 self-end text-sm text-gray-700">
                <input type="checkbox" checked={form.encrypt} onChange={(e) => set("encrypt", e.target.checked)} />
                Encrypt connection (TLS)
              </label>
            )}
          </>
        )}
      </div>

      {form.dialect === "mssql" && (
        <p className="mt-2 text-xs">
          {hasSqlServerDriver ? (
            <span className="text-gray-500">
              ODBC driver in use: <code>{mssqlDriver}</code>. Leave{" "}
              <strong>Username</strong> blank to use Windows authentication; for a
              named instance enter <code>HOST\INSTANCE</code> and leave Port empty.
            </span>
          ) : (
            <span className="text-amber-700">
              ⚠️ No SQL Server ODBC driver detected on this machine. Install{" "}
              <strong>“ODBC Driver 18 for SQL Server”</strong> (SSMS does not
              include it), then reload this page.
            </span>
          )}
        </p>
      )}

      {/* Step 2: pick a database (server DBs only, after verify) */}
      {!isSqlite && verified && (
        <div className="mt-3">
          <Field label="Database">
            {databases.length > 0 ? (
              <select className={inputCls} value={form.database} onChange={(e) => setForm((f) => ({ ...f, database: e.target.value }))}>
                {databases.map((d) => (
                  <option key={d} value={d}>{d}</option>
                ))}
              </select>
            ) : (
              <p className="text-xs text-gray-500">No databases found on this server.</p>
            )}
          </Field>
        </div>
      )}

      <div className="mt-4 flex flex-wrap gap-2">
        {!isSqlite && (
          <button onClick={() => void verify()} disabled={busy || !form.server} className="rounded-lg bg-indigo-50 px-3 py-1.5 text-sm font-medium text-indigo-700 hover:bg-indigo-100 disabled:opacity-50">
            {busy ? "Verifying…" : "Verify & list databases"}
          </button>
        )}
        <button
          onClick={() => void save()}
          disabled={busy || !form.database || (!isSqlite && !verified)}
          className="rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          Save &amp; create tables
        </button>
        {status?.configured && (
          <button onClick={() => void forget()} disabled={busy} className="rounded-lg border border-gray-300 px-3 py-1.5 text-sm text-gray-600 hover:bg-gray-50 disabled:opacity-50">
            Disconnect
          </button>
        )}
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
