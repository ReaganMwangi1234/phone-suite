import type { ValidationResult } from "../types";
import DispositionBadge from "./DispositionBadge";

// Cap rendered rows so a huge upload stays snappy (the export has everything).
const MAX_ROWS = 500;

export default function ResultsTable({
  results,
}: {
  results: ValidationResult[];
}) {
  if (results.length === 0) return null;

  const shown = results.slice(0, MAX_ROWS);

  return (
    <div className="space-y-2">
    <div className="overflow-x-auto rounded-lg border border-gray-200">
      <table className="min-w-full divide-y divide-gray-200 text-sm">
        <thead className="bg-gray-50 text-left text-gray-600">
          <tr>
            <th className="px-4 py-2 font-medium">Number</th>
            <th className="px-4 py-2 font-medium">Valid</th>
            <th className="px-4 py-2 font-medium">Line type</th>
            <th className="px-4 py-2 font-medium">Carrier</th>
            <th className="px-4 py-2 font-medium">Disposition</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-100 bg-white">
          {shown.map((r, i) => (
            <tr key={`${r.raw}-${i}`} className="text-gray-800">
              <td className="px-4 py-2 font-mono">{r.e164 ?? r.raw}</td>
              <td className="px-4 py-2">
                {r.is_valid ? (
                  <span className="text-green-600">✓</span>
                ) : (
                  <span className="text-red-500">✗</span>
                )}
              </td>
              <td className="px-4 py-2">{r.line_type}</td>
              <td className="px-4 py-2">{r.carrier ?? "—"}</td>
              <td className="px-4 py-2">
                <DispositionBadge disposition={r.disposition} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
      {results.length > MAX_ROWS && (
        <p className="text-xs text-gray-500">
          Showing the first {MAX_ROWS} of {results.length} rows. Use{" "}
          <strong>Export .xlsx</strong> to get them all.
        </p>
      )}
    </div>
  );
}
