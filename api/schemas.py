"""Pydantic request/response schemas for the API."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from core.models import CallMode, OnHumanAction


class ValidateRequest(BaseModel):
    number: str
    tier: int = Field(0, ge=0, le=2)


class ResultSchema(BaseModel):
    raw: str
    e164: str | None
    is_valid: bool
    region: str | None
    line_type: str
    carrier: str | None
    disposition: str


class BatchResponse(BaseModel):
    batch_id: str
    count: int
    results: list[ResultSchema]


class CallRequest(BaseModel):
    number: str
    mode: CallMode = CallMode.SCREEN
    on_human_action: OnHumanAction = OnHumanAction.HANGUP
    system_prompt: str | None = None
    opening_line: str | None = None


class DncRequest(BaseModel):
    number: str
    reason: str | None = None


class CallResponse(BaseModel):
    id: int
    status: str
    e164: str | None
    mode: str | None
    on_human_action: str | None
    twilio_sid: str | None
    answered_by: str | None
    outcome: str | None
    error: str | None


class TranscriptTurnSchema(BaseModel):
    speaker: str
    text: str
    ts: str


class ConsentRequest(BaseModel):
    number: str
    basis: str = "prior_express"
    source: str | None = None
    expires_at: datetime | None = None


class ConsentRecordSchema(BaseModel):
    id: int
    e164: str
    basis: str
    source: str | None
    captured_at: str
    expires_at: str | None


class ConsentStatus(BaseModel):
    e164: str
    has_valid_consent: bool
    records: list[ConsentRecordSchema]


class DncEntrySchema(BaseModel):
    id: int
    e164: str
    reason: str | None
    added_at: str


class AuditEntrySchema(BaseModel):
    id: int
    action: str
    target_e164: str | None
    call_id: int | None
    meta_json: str | None
    ts: str


class SettingsUpdate(BaseModel):
    # Secrets — blank/omitted means "leave unchanged".
    twilio_account_sid: str | None = None
    twilio_api_key: str | None = None
    twilio_api_secret: str | None = None
    twilio_auth_token: str | None = None
    anthropic_api_key: str | None = None
    # Plain config.
    twilio_caller_id: str | None = None
    twilio_lookup_tier2_enabled: bool | None = None
    public_base_url: str | None = None
    anthropic_model: str | None = None
    disclosure_identity: str | None = None
    default_system_prompt: str | None = None
    default_opening_line: str | None = None
    allowed_calling_hours_local: str | None = None
    require_consent: bool | None = None
    dial_allowlist: str | None = None
    max_concurrent_calls: int | None = None


class SettingsView(BaseModel):
    twilio_caller_id: str
    twilio_lookup_tier2_enabled: bool
    public_base_url: str
    anthropic_model: str
    disclosure_identity: str
    default_system_prompt: str
    default_opening_line: str
    allowed_calling_hours_local: str
    require_consent: bool
    dial_allowlist: str
    max_concurrent_calls: int
    twilio_account_sid_set: bool
    twilio_api_key_set: bool
    twilio_api_secret_set: bool
    twilio_auth_token_set: bool
    anthropic_api_key_set: bool


class StatusView(BaseModel):
    twilio_configured: bool
    calling_ready: bool
    anthropic_configured: bool
    require_consent: bool
    allowed_calling_hours_local: str
    dial_allowlist_count: int


class TestResult(BaseModel):
    ok: bool
    detail: str


class DatabaseConfigRequest(BaseModel):
    dialect: str = "mssql"  # mssql | postgresql | sqlite
    server: str = ""
    port: int | None = None
    database: str = ""
    username: str = ""
    password: str | None = None  # blank on update -> keep stored password
    driver: str | None = None
    encrypt: bool = True


class DatabaseListResult(BaseModel):
    ok: bool
    databases: list[str] = []
    detail: str | None = None


class DatabaseStatus(BaseModel):
    configured: bool
    connected: bool
    dialect: str | None = None
    server: str | None = None
    port: int | None = None
    database: str | None = None
    username: str | None = None
    password_set: bool = False


class DbSettingRow(BaseModel):
    key: str
    value: str | None


class DbSettingUpsert(BaseModel):
    value: str
