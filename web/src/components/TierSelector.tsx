import type { Tier } from "../types";
import { TIER_OPTIONS } from "../types";

export default function TierSelector({
  tier,
  onChange,
  disabled,
}: {
  tier: Tier;
  onChange: (tier: Tier) => void;
  disabled?: boolean;
}) {
  return (
    <select
      value={tier}
      disabled={disabled}
      onChange={(e) => onChange(Number(e.target.value) as Tier)}
      className="rounded-md border border-gray-300 px-3 py-2 text-sm disabled:opacity-50"
    >
      {TIER_OPTIONS.map((opt) => (
        <option key={opt.value} value={opt.value}>
          {opt.label}
        </option>
      ))}
    </select>
  );
}
