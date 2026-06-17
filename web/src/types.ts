// Shared types mirroring the backend Pydantic schemas (api/schemas.py) and the
// shared disposition vocabulary (core/models.py, PLAN.md §5).

export type Tier = 0 | 1 | 2;

export type Disposition =
  | "invalid_format"
  | "landline"
  | "voip"
  | "mobile_inactive"
  | "mobile_active"
  | "unknown";

export interface ValidationResult {
  raw: string;
  e164: string | null;
  is_valid: boolean;
  region: string | null;
  line_type: string;
  carrier: string | null;
  disposition: Disposition;
}

export interface BatchResponse {
  batch_id: string;
  count: number;
  results: ValidationResult[];
}

export type CallMode = "screen" | "converse";
export type OnHumanAction = "hangup" | "connect";

export interface CallResponse {
  id: number;
  status: string;
  e164: string | null;
  mode: string | null;
  on_human_action: string | null;
  twilio_sid: string | null;
  answered_by: string | null;
  outcome: string | null;
  error: string | null;
}

/** A transcript turn returned by GET /calls/{id}/transcript. */
export interface TranscriptRow {
  speaker: string;
  text: string;
  ts: string;
}

/** Live status snapshot pushed over the call WebSocket. */
export interface CallSnapshot {
  type: "status";
  id: number;
  status: string;
  answered_by: string | null;
  outcome: string | null;
  mode: string | null;
  on_human_action: string | null;
  error: string | null;
}

/** A live transcript turn pushed over the call WebSocket. */
export interface TranscriptTurn {
  type: "transcript";
  call_id: number;
  speaker: "ai" | "human" | "system";
  text: string;
  ts: string;
}

export type CallEvent = CallSnapshot | TranscriptTurn;

export interface TierOption {
  value: Tier;
  label: string;
  description: string;
}

export interface StatusView {
  twilio_configured: boolean;
  calling_ready: boolean;
  anthropic_configured: boolean;
  require_consent: boolean;
  allowed_calling_hours_local: string;
  dial_allowlist_count: number;
}

export interface SettingsView {
  twilio_caller_id: string;
  twilio_lookup_tier2_enabled: boolean;
  public_base_url: string;
  anthropic_model: string;
  disclosure_identity: string;
  default_system_prompt: string;
  default_opening_line: string;
  allowed_calling_hours_local: string;
  require_consent: boolean;
  dial_allowlist: string;
  max_concurrent_calls: number;
  twilio_account_sid_set: boolean;
  twilio_api_key_set: boolean;
  twilio_api_secret_set: boolean;
  twilio_auth_token_set: boolean;
  anthropic_api_key_set: boolean;
}

export interface TestResult {
  ok: boolean;
  detail: string;
}

export interface DatabaseStatus {
  configured: boolean;
  connected: boolean;
  dialect: string | null;
  server: string | null;
  port: number | null;
  database: string | null;
  username: string | null;
  password_set: boolean;
}

export interface DatabaseList {
  ok: boolean;
  databases: string[];
  detail: string | null;
}

export const TIER_OPTIONS: TierOption[] = [
  {
    value: 0,
    label: "Validate only",
    description:
      "Free & instant, fully offline. Checks if the number is real, its region, " +
      "its type (mobile / landline / VoIP / toll-free), and a carrier guess.",
  },
  {
    value: 1,
    label: "+ Line type",
    description:
      "Adds a Twilio Lookup call for the authoritative line type and carrier " +
      "(~$0.008 each). Needs Twilio credentials.",
  },
  {
    value: 2,
    label: "+ Active status",
    description:
      "Also checks whether a mobile is currently active/reachable (Twilio line " +
      "status, beta). Needs Twilio credentials + Tier 2 enabled in Settings.",
  },
];
