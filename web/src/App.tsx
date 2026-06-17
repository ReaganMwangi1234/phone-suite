import { useCallback, useEffect, useState, type ReactNode } from "react";
import { exportUrl, getDatabaseStatus, getStatus } from "./api";
import CallConsole from "./components/CallConsole";
import CallHistory from "./components/CallHistory";
import CompliancePanel from "./components/CompliancePanel";
import DatabaseSettings from "./components/DatabaseSettings";
import DevPanel from "./components/DevPanel";
import FileDrop from "./components/FileDrop";
import ResultsTable from "./components/ResultsTable";
import Settings from "./components/Settings";
import SingleCheck from "./components/SingleCheck";
import StatusBar from "./components/StatusBar";
import type {
  DatabaseStatus,
  StatusView,
  Tier,
  ValidationResult,
} from "./types";

type TabId = "validate" | "calling" | "database" | "settings";

const TABS: { id: TabId; label: string; icon: string }[] = [
  { id: "validate", label: "Validate numbers", icon: "🔎" },
  { id: "calling", label: "Make calls", icon: "📞" },
  { id: "database", label: "Database", icon: "🗄️" },
  { id: "settings", label: "Settings", icon: "⚙️" },
];

export default function App() {
  const [tab, setTab] = useState<TabId>("validate");
  const [status, setStatus] = useState<StatusView | null>(null);
  const [dbStatus, setDbStatus] = useState<DatabaseStatus | null>(null);
  const [devOpen, setDevOpen] = useState(true);

  const [tier, setTier] = useState<Tier>(0);
  const [results, setResults] = useState<ValidationResult[]>([]);
  const [batchId, setBatchId] = useState<string | null>(null);

  const refreshStatus = useCallback(() => {
    getStatus()
      .then(setStatus)
      .catch(() => setStatus(null));
    getDatabaseStatus()
      .then(setDbStatus)
      .catch(() => setDbStatus(null));
  }, []);

  useEffect(() => {
    refreshStatus();
  }, [refreshStatus]);

  return (
    <div className="min-h-screen bg-gradient-to-b from-slate-50 to-indigo-50">
      {/* Header */}
      <header className="bg-gradient-to-r from-indigo-600 to-violet-600 text-white shadow-md">
        <div className="mx-auto max-w-7xl px-6 py-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 className="text-2xl font-bold">📞 phone-suite</h1>
              <p className="text-sm text-white/80">
                Validate phone numbers and place AI-powered calls — safely.
              </p>
            </div>
            <StatusBar status={status} db={dbStatus} />
          </div>

          {/* Tabs */}
          <nav className="mt-5 flex items-center justify-between gap-2">
            <div className="flex gap-1">
              {TABS.map((t) => (
                <button
                  key={t.id}
                  onClick={() => setTab(t.id)}
                  className={`rounded-t-lg px-4 py-2 text-sm font-medium transition ${
                    tab === t.id
                      ? "bg-slate-50 text-indigo-700"
                      : "text-white/80 hover:bg-white/10"
                  }`}
                >
                  <span className="mr-1">{t.icon}</span>
                  {t.label}
                </button>
              ))}
            </div>
            <button
              onClick={() => setDevOpen((v) => !v)}
              className="rounded-md px-3 py-1.5 text-xs font-medium text-white/80 hover:bg-white/10"
              title="Show/hide the developer 'how it works' panel"
            >
              {devOpen ? "Hide dev info" : "📖 Dev info"}
            </button>
          </nav>
        </div>
      </header>

      {/* Content + developer side panel */}
      <div className="mx-auto max-w-7xl gap-6 px-6 py-8 lg:flex">
        <main className="flex-1 space-y-6">
        {tab === "validate" && (
          <>
            <Intro
              title="Validate numbers"
              text="Check a single number or drop a spreadsheet. Tier 0 is free and instant — no setup needed."
            />
            <SingleCheck
              tier={tier}
              onTierChange={setTier}
              onResult={(r) => {
                setResults([r]);
                setBatchId(null);
              }}
            />
            <FileDrop
              tier={tier}
              onTierChange={setTier}
              onComplete={(rows, id) => {
                setResults(rows);
                setBatchId(id);
              }}
            />
            {results.length > 0 && (
              <section className="space-y-3 rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
                <div className="flex items-center justify-between">
                  <h2 className="text-lg font-semibold text-gray-900">
                    Results ({results.length})
                  </h2>
                  {batchId && (
                    <a
                      href={exportUrl(batchId)}
                      className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-500"
                    >
                      ⬇ Export .xlsx
                    </a>
                  )}
                </div>
                <ResultsTable results={results} />
              </section>
            )}
          </>
        )}

        {tab === "calling" && (
          <>
            <Intro
              title="Make calls"
              text="First grant consent for a number, then place a call. Every call passes the compliance gate (consent · do-not-call · calling hours)."
            />
            {status && !status.calling_ready && (
              <Banner>
                Calling isn't fully set up yet. Add your Twilio keys, caller ID,
                and public URL in <strong>Settings</strong> to place real calls.
              </Banner>
            )}
            <CompliancePanel />
            <CallConsole />
            <CallHistory />
          </>
        )}

        {tab === "database" && (
          <>
            <Intro
              title="Database"
              text="Point the whole app at your own SQL Server / PostgreSQL database — everything is stored there. We verify it, create the tables, and remember it (encrypted)."
            />
            <DatabaseSettings onSaved={refreshStatus} />
          </>
        )}

        {tab === "settings" && (
          <>
            <Intro
              title="Settings"
              text="Enter your Twilio and Claude keys here — no code or .env editing needed. Use the test buttons to confirm they work."
            />
            <Settings onSaved={refreshStatus} />
          </>
        )}
        </main>

        {devOpen && <DevPanel tab={tab} />}
      </div>

      <footer className="mx-auto max-w-7xl px-6 pb-8 text-center text-xs text-gray-400">
        phone-suite POC · validation is free &amp; offline · calling needs Twilio
        (+ Claude for AI mode)
      </footer>
    </div>
  );
}

function Intro({ title, text }: { title: string; text: string }) {
  return (
    <div>
      <h2 className="text-xl font-bold text-gray-900">{title}</h2>
      <p className="text-sm text-gray-500">{text}</p>
    </div>
  );
}

function Banner({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
      ⚠️ {children}
    </div>
  );
}
