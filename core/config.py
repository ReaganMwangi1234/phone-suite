"""Application settings loaded from the environment / .env (PLAN.md §9).

Secrets (Twilio, Anthropic) live here and are only ever read server-side — they
must never be sent to the browser. Field names map case-insensitively to the
uppercase env vars, e.g. `twilio_account_sid` <- TWILIO_ACCOUNT_SID.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # Twilio — supports either API-Key auth (api_key + api_secret) or the
    # simpler Account SID + Auth Token. API key takes precedence if both set.
    twilio_account_sid: str = ""
    twilio_api_key: str = ""
    twilio_api_secret: str = ""
    twilio_auth_token: str = ""
    twilio_caller_id: str = ""
    twilio_lookup_tier2_enabled: bool = False

    # Public webhook base (ngrok in dev)
    public_base_url: str = ""

    # LLM
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-4-8"

    # Mode 2 conversation defaults (configurable, not hardcoded).
    disclosure_identity: str = "our team"
    default_system_prompt: str = (
        "You are on a phone call. Keep replies short, natural, and conversational."
    )
    default_opening_line: str = "Hi, how can I help you today?"

    # App
    database_url: str = "sqlite:///./phone.db"
    allowed_calling_hours_local: str = "08:00-21:00"
    require_consent: bool = True

    # P5 safety gate: until the compliance spine (P7) exists, dialing is
    # restricted to this comma-separated allow-list of numbers you own.
    dial_allowlist: str = ""

    # Hardening (P8).
    max_concurrent_calls: int = 5
    relay_ws_idle_timeout: int = 600  # seconds; drop a stalled relay socket
    log_level: str = "INFO"

    # Secret used to encrypt appinfo.log (the saved DB connection string).
    # Set a strong value in production; the default is for local dev only.
    app_secret: str = "phone-suite-dev-secret-change-me"

    # CORS: comma-separated allowed origins, or "*" for any (dev default).
    # Restrict to your web app's origin(s) in production.
    allowed_origins: str = "*"

    # Let the web app open a local CLI terminal (handy for local use; disable
    # in any shared/hosted deployment — it spawns a process on the host).
    enable_cli_launch: bool = True

    def cors_origins(self) -> list[str]:
        value = self.allowed_origins.strip()
        if value == "*":
            return ["*"]
        return [o.strip() for o in value.split(",") if o.strip()]

    def twilio_credentials(self) -> tuple[str, str, str] | None:
        """Return (account_sid, api_key, api_secret) if all are set, else None."""
        if self.twilio_account_sid and self.twilio_api_key and self.twilio_api_secret:
            return (
                self.twilio_account_sid,
                self.twilio_api_key,
                self.twilio_api_secret,
            )
        return None

    def has_twilio_auth(self) -> bool:
        """True if Twilio can authenticate via API key OR Account SID + token."""
        if self.twilio_credentials() is not None:
            return True
        return bool(self.twilio_account_sid and self.twilio_auth_token)

    def allowlist(self) -> set[str]:
        """E.164 numbers cleared for dialing (P5 safety gate)."""
        return {n.strip() for n in self.dial_allowlist.split(",") if n.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
