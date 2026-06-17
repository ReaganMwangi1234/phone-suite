// Typed API client for the phone-suite backend.
import type {
  BatchResponse,
  CallMode,
  CallResponse,
  DatabaseList,
  DatabaseStatus,
  OnHumanAction,
  SettingsView,
  StatusView,
  TestResult,
  Tier,
  TranscriptRow,
  ValidationResult,
} from "./types";

const BASE = (
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000"
).replace(/\/$/, "");

async function errorText(resp: Response): Promise<string> {
  try {
    const body = (await resp.json()) as { detail?: string };
    return body.detail ?? resp.statusText;
  } catch {
    return resp.statusText;
  }
}

/** Validate a single number at the given tier. */
export async function validateOne(
  number: string,
  tier: Tier,
): Promise<ValidationResult> {
  const resp = await fetch(`${BASE}/validate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ number, tier }),
  });
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as ValidationResult;
}

/** Send one chunk of numbers as a CSV upload, sharing a batch id. */
export async function validateBatchChunk(
  numbers: string[],
  tier: Tier,
  batchId: string,
): Promise<BatchResponse> {
  // Quote each value so a stray comma/quote can't break the CSV column.
  const csv =
    "phone\n" +
    numbers.map((n) => `"${n.replace(/"/g, '""')}"`).join("\n");
  const file = new File([csv], "chunk.csv", { type: "text/csv" });

  const form = new FormData();
  form.append("file", file);
  form.append("tier", String(tier));
  form.append("batch_id", batchId);

  const resp = await fetch(`${BASE}/validate/batch`, {
    method: "POST",
    body: form,
  });
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as BatchResponse;
}

/** URL to download the .xlsx export for a batch. */
export function exportUrl(batchId: string): string {
  return `${BASE}/export/${batchId}`;
}

export interface StartCallOptions {
  mode: CallMode;
  onHumanAction?: OnHumanAction;
  systemPrompt?: string;
  openingLine?: string;
}

/** Start an outbound call (Mode 1 screen or Mode 2 converse). */
export async function startCall(
  number: string,
  opts: StartCallOptions,
): Promise<CallResponse> {
  const resp = await fetch(`${BASE}/calls`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      number,
      mode: opts.mode,
      on_human_action: opts.onHumanAction ?? "hangup",
      system_prompt: opts.systemPrompt ?? null,
      opening_line: opts.openingLine ?? null,
    }),
  });
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as CallResponse;
}

/** WebSocket URL for live status of a call. */
export function callWsUrl(id: number): string {
  return `${BASE.replace(/^http/, "ws")}/ws/calls/${id}`;
}

/** List recent calls for the history view. */
export async function listCalls(limit = 50): Promise<CallResponse[]> {
  const resp = await fetch(`${BASE}/calls?limit=${limit}`);
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as CallResponse[];
}

/** Fetch a call's stored transcript. */
export async function getTranscript(id: number): Promise<TranscriptRow[]> {
  const resp = await fetch(`${BASE}/calls/${id}/transcript`);
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as TranscriptRow[];
}

/** Record dialing consent for a number (so the compliance gate allows it). */
export async function recordConsent(
  number: string,
  basis = "prior_express",
): Promise<void> {
  const resp = await fetch(`${BASE}/consent`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ number, basis }),
  });
  if (!resp.ok) throw new Error(await errorText(resp));
}

/** Add a number to the do-not-call list. */
export async function addToDnc(number: string, reason = "manual"): Promise<void> {
  const resp = await fetch(`${BASE}/dnc`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ number, reason }),
  });
  if (!resp.ok) throw new Error(await errorText(resp));
}

// --- settings & status ----------------------------------------------------

/** Which integrations are configured / call-ready. */
export async function getStatus(): Promise<StatusView> {
  const resp = await fetch(`${BASE}/status`);
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as StatusView;
}

/** Current settings (secrets surface only as `*_set` booleans). */
export async function getSettings(): Promise<SettingsView> {
  const resp = await fetch(`${BASE}/settings`);
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as SettingsView;
}

/** Update settings. Omit/blank a secret to leave it unchanged. */
export async function updateSettings(
  payload: Record<string, unknown>,
): Promise<SettingsView> {
  const resp = await fetch(`${BASE}/settings`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as SettingsView;
}

export async function testTwilio(): Promise<TestResult> {
  const resp = await fetch(`${BASE}/settings/test/twilio`, { method: "POST" });
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as TestResult;
}

export async function testAnthropic(): Promise<TestResult> {
  const resp = await fetch(`${BASE}/settings/test/anthropic`, { method: "POST" });
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as TestResult;
}

/** Open the `pn` CLI in a terminal on the machine running the backend. */
export async function launchCli(): Promise<void> {
  const resp = await fetch(`${BASE}/cli/launch`, { method: "POST" });
  if (!resp.ok) throw new Error(await errorText(resp));
}

// --- external database ----------------------------------------------------

export async function getDatabaseStatus(): Promise<DatabaseStatus> {
  const resp = await fetch(`${BASE}/database`);
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as DatabaseStatus;
}

export async function testDatabase(
  cfg: Record<string, unknown>,
): Promise<TestResult> {
  const resp = await fetch(`${BASE}/database/test`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(cfg),
  });
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as TestResult;
}

/** Installed ODBC drivers + the SQL Server driver the backend will use. */
export async function getDbDrivers(): Promise<{
  drivers: string[];
  mssql_driver: string;
}> {
  const resp = await fetch(`${BASE}/database/drivers`);
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as { drivers: string[]; mssql_driver: string };
}

/** Connect to a server and list its databases (for the picker). */
export async function listDatabases(
  cfg: Record<string, unknown>,
): Promise<DatabaseList> {
  const resp = await fetch(`${BASE}/database/databases`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(cfg),
  });
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as DatabaseList;
}

export async function saveDatabase(
  cfg: Record<string, unknown>,
): Promise<DatabaseStatus> {
  const resp = await fetch(`${BASE}/database`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(cfg),
  });
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as DatabaseStatus;
}

export async function forgetDatabase(): Promise<DatabaseStatus> {
  const resp = await fetch(`${BASE}/database`, { method: "DELETE" });
  if (!resp.ok) throw new Error(await errorText(resp));
  return (await resp.json()) as DatabaseStatus;
}
