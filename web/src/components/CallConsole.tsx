import { useEffect, useRef, useState } from "react";
import { callWsUrl, startCall } from "../api";
import type {
  CallEvent,
  CallMode,
  CallSnapshot,
  OnHumanAction,
  TranscriptTurn,
} from "../types";
import LiveTranscript from "./LiveTranscript";
import { useToast } from "./Toast";

export default function CallConsole() {
  const { notify } = useToast();
  const [number, setNumber] = useState("");
  const [mode, setMode] = useState<CallMode>("screen");
  const [onHumanAction, setOnHumanAction] = useState<OnHumanAction>("hangup");
  const [systemPrompt, setSystemPrompt] = useState("");
  const [openingLine, setOpeningLine] = useState("");
  const [snapshot, setSnapshot] = useState<CallSnapshot | null>(null);
  const [transcript, setTranscript] = useState<TranscriptTurn[]>([]);
  const [busy, setBusy] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => () => wsRef.current?.close(), []);

  async function start() {
    if (!number.trim()) return;
    setBusy(true);
    setSnapshot(null);
    setTranscript([]);
    wsRef.current?.close();
    try {
      const call = await startCall(number.trim(), {
        mode,
        onHumanAction,
        systemPrompt: systemPrompt.trim() || undefined,
        openingLine: openingLine.trim() || undefined,
      });
      setSnapshot({
        type: "status",
        id: call.id,
        status: call.status,
        answered_by: call.answered_by,
        outcome: call.outcome,
        mode: call.mode,
        on_human_action: call.on_human_action,
        error: call.error,
      });

      const ws = new WebSocket(callWsUrl(call.id));
      ws.onmessage = (event) => {
        const data = JSON.parse(event.data as string) as CallEvent;
        if (data.type === "transcript") {
          setTranscript((prev) => [...prev, data]);
        } else {
          setSnapshot(data);
        }
      };
      wsRef.current = ws;
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="space-y-3 rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <h2 className="text-lg font-semibold text-gray-900">📞 Place a call</h2>
      <p className="text-xs text-amber-700">
        Dialing is restricted to your allow-listed numbers (DIAL_ALLOWLIST) until
        the compliance spine is in place.
      </p>

      <div className="flex flex-wrap gap-2">
        <input
          type="text"
          value={number}
          onChange={(e) => setNumber(e.target.value)}
          placeholder="+1 415 555 2671 (must be allow-listed)"
          className="min-w-64 flex-1 rounded-md border border-gray-300 px-3 py-2 text-sm"
        />
        <select
          value={mode}
          onChange={(e) => setMode(e.target.value as CallMode)}
          className="rounded-md border border-gray-300 px-3 py-2 text-sm"
        >
          <option value="screen">Mode 1 — Screen</option>
          <option value="converse">Mode 2 — AI conversation</option>
        </select>
        {mode === "screen" && (
          <select
            value={onHumanAction}
            onChange={(e) => setOnHumanAction(e.target.value as OnHumanAction)}
            className="rounded-md border border-gray-300 px-3 py-2 text-sm"
          >
            <option value="hangup">Hang up on human</option>
            <option value="connect">Connect on human</option>
          </select>
        )}
        <button
          onClick={start}
          disabled={busy || !number.trim()}
          className="rounded-md bg-rose-600 px-4 py-2 text-sm font-medium text-white hover:bg-rose-500 disabled:opacity-50"
        >
          {busy ? "Starting…" : "Start call"}
        </button>
      </div>

      <p className="text-xs text-gray-500">
        {mode === "screen" ? (
          <>
            <span className="font-medium text-gray-700">Mode 1 — Screen:</span>{" "}
            calls the number and detects whether a <em>human</em> or a{" "}
            <em>voicemail/machine</em> answered (Twilio AMD).{" "}
            {onHumanAction === "hangup" ? (
              <>
                <span className="font-medium text-gray-700">Hang up on human</span>{" "}
                — confirm a live person, then disconnect (outcome:{" "}
                <code>human_confirmed</code>).
              </>
            ) : (
              <>
                <span className="font-medium text-gray-700">Connect on human</span>{" "}
                — keep the line open when a person answers.
              </>
            )}
          </>
        ) : (
          <>
            <span className="font-medium text-gray-700">
              Mode 2 — AI conversation:
            </span>{" "}
            an AI voice (Claude) talks with the person using your script; both
            sides transcribe live. A legally-required AI disclosure is always
            spoken first.
          </>
        )}
      </p>

      {mode === "converse" && (
        <div className="space-y-2">
          <textarea
            value={systemPrompt}
            onChange={(e) => setSystemPrompt(e.target.value)}
            placeholder="System prompt — the AI's role, goal, tone, and guardrails"
            rows={3}
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
          />
          <input
            type="text"
            value={openingLine}
            onChange={(e) => setOpeningLine(e.target.value)}
            placeholder="Opening line — the first thing the AI says (after the disclosure)"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
          />
          <p className="text-xs text-gray-400">
            A mandatory AI-disclosure line is prepended automatically.
          </p>
        </div>
      )}

      {snapshot && (
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1 rounded-lg border border-gray-200 bg-gray-50 p-4 text-sm sm:grid-cols-4">
          <Field label="Status" value={snapshot.status} />
          <Field label="Answered by" value={snapshot.answered_by} />
          <Field label="Outcome" value={snapshot.outcome} />
          <Field label="Mode" value={snapshot.mode} />
          {snapshot.error && (
            <div className="col-span-full text-red-600">{snapshot.error}</div>
          )}
        </dl>
      )}

      <LiveTranscript turns={transcript} />
    </section>
  );
}

function Field({ label, value }: { label: string; value: string | null }) {
  return (
    <div>
      <dt className="text-xs uppercase tracking-wide text-gray-400">{label}</dt>
      <dd className="font-medium text-gray-800">{value ?? "—"}</dd>
    </div>
  );
}
