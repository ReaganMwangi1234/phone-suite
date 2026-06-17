import { useCallback, useEffect, useState } from "react";
import { getTranscript, listCalls } from "../api";
import type { CallResponse, TranscriptRow } from "../types";
import { useToast } from "./Toast";

export default function CallHistory() {
  const { notify } = useToast();
  const [calls, setCalls] = useState<CallResponse[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [transcript, setTranscript] = useState<TranscriptRow[]>([]);

  const refresh = useCallback(async () => {
    try {
      setCalls(await listCalls());
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), "error");
    }
  }, [notify]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function viewTranscript(id: number) {
    setSelected(id);
    try {
      setTranscript(await getTranscript(id));
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), "error");
    }
  }

  return (
    <section className="space-y-3 rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold text-gray-900">🕑 Call history</h2>
        <button
          onClick={() => void refresh()}
          className="rounded-md border border-gray-300 px-3 py-1 text-sm hover:bg-gray-50"
        >
          Refresh
        </button>
      </div>

      {calls.length === 0 ? (
        <p className="text-sm text-gray-400">No calls yet.</p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-gray-200">
          <table className="min-w-full divide-y divide-gray-200 text-sm">
            <thead className="bg-gray-50 text-left text-gray-600">
              <tr>
                <th className="px-4 py-2 font-medium">Number</th>
                <th className="px-4 py-2 font-medium">Mode</th>
                <th className="px-4 py-2 font-medium">Status</th>
                <th className="px-4 py-2 font-medium">Answered by</th>
                <th className="px-4 py-2 font-medium">Disposition</th>
                <th className="px-4 py-2 font-medium"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100 bg-white">
              {calls.map((c) => (
                <tr key={c.id} className="text-gray-800">
                  <td className="px-4 py-2 font-mono">{c.e164 ?? "—"}</td>
                  <td className="px-4 py-2">{c.mode ?? "—"}</td>
                  <td className="px-4 py-2">{c.status}</td>
                  <td className="px-4 py-2">{c.answered_by ?? "—"}</td>
                  <td className="px-4 py-2">{c.outcome ?? "—"}</td>
                  <td className="px-4 py-2">
                    <button
                      onClick={() => void viewTranscript(c.id)}
                      className="text-indigo-600 hover:underline"
                    >
                      Transcript
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {selected !== null && (
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-4">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="font-medium text-gray-800">Transcript — call #{selected}</h3>
            <button
              onClick={() => setSelected(null)}
              className="text-sm text-gray-500 hover:underline"
            >
              Close
            </button>
          </div>
          {transcript.length === 0 ? (
            <p className="text-sm text-gray-400">
              No stored transcript (recording consent may not have been set).
            </p>
          ) : (
            <div className="space-y-1">
              {transcript.map((t, i) => (
                <p key={`${t.ts}-${i}`} className="text-sm">
                  <span className="font-medium uppercase text-gray-500">
                    {t.speaker}:
                  </span>{" "}
                  {t.text}
                </p>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
