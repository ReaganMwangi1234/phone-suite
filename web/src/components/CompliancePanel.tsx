import { useState } from "react";
import { addToDnc, recordConsent } from "../api";
import { useToast } from "./Toast";

export default function CompliancePanel() {
  const { notify } = useToast();
  const [number, setNumber] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<void>, ok: string) {
    if (!number.trim()) return;
    setBusy(true);
    try {
      await action();
      notify(ok, "success");
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), "error");
    } finally {
      setBusy(false);
    }
  }

  const target = number.trim();

  return (
    <section className="space-y-3 rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <h2 className="text-lg font-semibold text-gray-900">🛡️ Consent &amp; Do-Not-Call</h2>
      <p className="text-xs text-gray-500">
        Grant consent so a number passes the dial gate, or add it to the
        do-not-call list.
      </p>
      <div className="flex flex-wrap gap-2">
        <input
          type="text"
          value={number}
          onChange={(e) => setNumber(e.target.value)}
          placeholder="+1 415 555 2671"
          className="min-w-64 flex-1 rounded-md border border-gray-300 px-3 py-2 text-sm"
        />
        <button
          onClick={() => void run(() => recordConsent(target), `Consent recorded for ${target}.`)}
          disabled={busy || !target}
          className="rounded-md bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
        >
          Grant consent
        </button>
        <button
          onClick={() => void run(() => addToDnc(target), `${target} added to DNC.`)}
          disabled={busy || !target}
          className="rounded-md bg-gray-700 px-4 py-2 text-sm font-medium text-white hover:bg-gray-600 disabled:opacity-50"
        >
          Add to DNC
        </button>
      </div>
    </section>
  );
}
