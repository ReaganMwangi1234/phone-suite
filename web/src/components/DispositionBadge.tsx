import type { Disposition } from "../types";

const STYLES: Record<Disposition, string> = {
  mobile_active: "bg-green-100 text-green-800 ring-green-600/20",
  mobile_inactive: "bg-amber-100 text-amber-800 ring-amber-600/20",
  landline: "bg-sky-100 text-sky-800 ring-sky-600/20",
  voip: "bg-purple-100 text-purple-800 ring-purple-600/20",
  unknown: "bg-gray-100 text-gray-700 ring-gray-500/20",
  invalid_format: "bg-red-100 text-red-800 ring-red-600/20",
};

export default function DispositionBadge({
  disposition,
}: {
  disposition: Disposition;
}) {
  const style = STYLES[disposition] ?? STYLES.unknown;
  return (
    <span
      className={`inline-flex items-center rounded-md px-2 py-1 text-xs font-medium ring-1 ring-inset ${style}`}
    >
      {disposition}
    </span>
  );
}
