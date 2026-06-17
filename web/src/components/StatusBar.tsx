import type { DatabaseStatus, StatusView } from "../types";

function Pill({ ok, warn, label }: { ok: boolean; warn?: boolean; label: string }) {
  const tone = ok
    ? "bg-emerald-400/20 text-emerald-50 ring-emerald-300/40"
    : warn
      ? "bg-amber-400/20 text-amber-50 ring-amber-300/40"
      : "bg-rose-400/20 text-rose-50 ring-rose-300/40";
  const dot = ok ? "bg-emerald-300" : warn ? "bg-amber-300" : "bg-rose-300";
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ring-1 ring-inset ${tone}`}
    >
      <span className={`h-2 w-2 rounded-full ${dot}`} />
      {label}
    </span>
  );
}

export default function StatusBar({
  status,
  db,
}: {
  status: StatusView | null;
  db: DatabaseStatus | null;
}) {
  if (!status) {
    return <Pill ok={false} warn label="Connecting to backend…" />;
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Pill ok label="Backend online" />
      <Pill
        ok={status.calling_ready}
        warn={status.twilio_configured && !status.calling_ready}
        label={
          status.calling_ready
            ? "Twilio ready"
            : status.twilio_configured
              ? "Twilio: needs caller ID / URL"
              : "Twilio not set up"
        }
      />
      <Pill
        ok={status.anthropic_configured}
        label={status.anthropic_configured ? "Claude ready" : "Claude not set up"}
      />
      <Pill
        ok={Boolean(db?.configured)}
        label={db?.configured ? `DB: ${db.dialect}` : "DB not set up"}
      />
    </div>
  );
}
