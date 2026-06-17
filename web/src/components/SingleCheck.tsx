import { useState } from "react";
import { validateOne } from "../api";
import type { Tier, ValidationResult } from "../types";
import { TIER_OPTIONS } from "../types";
import TierSelector from "./TierSelector";
import { useToast } from "./Toast";

export default function SingleCheck({
  tier,
  onTierChange,
  onResult,
}: {
  tier: Tier;
  onTierChange: (tier: Tier) => void;
  onResult: (result: ValidationResult) => void;
}) {
  const { notify } = useToast();
  const [number, setNumber] = useState("");
  const [busy, setBusy] = useState(false);

  async function check() {
    if (!number.trim()) return;
    setBusy(true);
    try {
      onResult(await validateOne(number.trim(), tier));
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="space-y-3 rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <h2 className="text-lg font-semibold text-gray-900">🔎 Check one number</h2>
      <p className="text-xs text-gray-500">
        Type a number in any format and pick how deep to check.
      </p>
      <div className="flex flex-wrap gap-2">
        <input
          type="text"
          value={number}
          onChange={(e) => setNumber(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && check()}
          placeholder="+1 415 555 2671"
          className="min-w-64 flex-1 rounded-md border border-gray-300 px-3 py-2 text-sm"
        />
        <TierSelector tier={tier} onChange={onTierChange} disabled={busy} />
        <button
          onClick={check}
          disabled={busy || !number.trim()}
          className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          {busy ? "Checking…" : "Check"}
        </button>
      </div>
      <p className="text-xs text-gray-500">
        <span className="font-medium text-gray-700">
          Tier {tier} — {TIER_OPTIONS[tier].label}:
        </span>{" "}
        {TIER_OPTIONS[tier].description}
      </p>
    </section>
  );
}
