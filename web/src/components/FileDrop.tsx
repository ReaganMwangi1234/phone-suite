import { useRef, useState } from "react";
import { validateBatchChunk } from "../api";
import { chunk, parseFirstColumn } from "../parse";
import type { Tier, ValidationResult } from "../types";
import { TIER_OPTIONS } from "../types";
import TierSelector from "./TierSelector";
import { useToast } from "./Toast";

const CHUNK_SIZE = 50;
const CONCURRENCY = 4; // chunks uploaded in parallel

function makeBatchId(): string {
  // crypto.randomUUID exists only in secure contexts; fall back otherwise.
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `b-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

interface Progress {
  done: number;
  total: number;
}

export default function FileDrop({
  tier,
  onTierChange,
  onComplete,
}: {
  tier: Tier;
  onTierChange: (tier: Tier) => void;
  onComplete: (results: ValidationResult[], batchId: string) => void;
}) {
  const { notify } = useToast();
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState<Progress | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  async function handleFile(file: File) {
    setBusy(true);
    setProgress(null);
    try {
      const numbers = await parseFirstColumn(file);
      if (numbers.length === 0) {
        notify("No numbers found in the first column.", "error");
        return;
      }

      const batchId = makeBatchId();
      const chunks = chunk(numbers, CHUNK_SIZE);
      const slots: ValidationResult[][] = new Array(chunks.length);
      setProgress({ done: 0, total: numbers.length });

      // Upload a few chunks at a time (faster than one-by-one) while keeping
      // results in input order via indexed slots.
      let done = 0;
      let next = 0;
      const worker = async () => {
        while (next < chunks.length) {
          const i = next++;
          const resp = await validateBatchChunk(chunks[i], tier, batchId);
          slots[i] = resp.results;
          done += chunks[i].length;
          setProgress({ done, total: numbers.length });
        }
      };
      const pool = Math.min(CONCURRENCY, chunks.length);
      await Promise.all(Array.from({ length: pool }, () => worker()));

      const all = slots.flat();
      onComplete(all, batchId);
      notify(`Validated ${all.length} numbers.`, "success");
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), "error");
    } finally {
      setBusy(false);
    }
  }

  const pct = progress
    ? Math.round((progress.done / progress.total) * 100)
    : 0;

  return (
    <section className="space-y-3 rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <h2 className="text-lg font-semibold text-gray-900">📂 Upload a spreadsheet</h2>

      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium text-gray-700">Validation depth:</span>
        <TierSelector tier={tier} onChange={onTierChange} disabled={busy} />
      </div>
      <p className="text-xs text-gray-500">
        <span className="font-medium text-gray-700">
          Tier {tier} — {TIER_OPTIONS[tier].label}:
        </span>{" "}
        {TIER_OPTIONS[tier].description}
      </p>
      {tier === 0 && (
        <p className="text-xs text-amber-700">
          ⚠️ Tier 0 only checks the number's <strong>format</strong> — every
          well-formed US number shows as <code>mobile_active</code>. To find
          landlines, VoIP, and the real carrier, choose <strong>+ Line type</strong>
          (needs Twilio).
        </p>
      )}

      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          const file = e.dataTransfer.files[0];
          if (file) void handleFile(file);
        }}
        onClick={() => inputRef.current?.click()}
        className={`cursor-pointer rounded-lg border-2 border-dashed p-8 text-center text-sm ${
          dragging
            ? "border-indigo-500 bg-indigo-50"
            : "border-gray-300 bg-gray-50"
        }`}
      >
        <p className="text-gray-600">
          Drag &amp; drop an .xlsx or .csv here, or click to choose.
        </p>
        <p className="mt-1 text-xs text-gray-400">
          First column only; the header row is skipped.
        </p>
        <input
          ref={inputRef}
          type="file"
          accept=".xlsx,.xls,.csv"
          className="hidden"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) void handleFile(file);
            e.target.value = "";
          }}
        />
      </div>

      {progress && (
        <div className="space-y-1">
          <div className="h-2 w-full overflow-hidden rounded-full bg-gray-200">
            <div
              className="h-full bg-indigo-600 transition-all"
              style={{ width: `${pct}%` }}
            />
          </div>
          <p className="text-xs text-gray-500">
            {progress.done} / {progress.total} validated
            {busy ? "…" : " — done"}
          </p>
        </div>
      )}
    </section>
  );
}
