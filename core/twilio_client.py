"""Shared, lazily-built Twilio REST client (used by lookup and calling).

Credentials come from core.config (server-side only). Built with API-key auth:
Client(api_key, api_secret, account_sid).
"""

from __future__ import annotations

import threading
from typing import Any

from core.config import settings


class TwilioNotConfigured(Exception):
    """Twilio credentials are not available."""


_client: Any = None
_lock = threading.Lock()


def get_client() -> Any:
    global _client
    with _lock:
        if _client is not None:
            return _client
        from twilio.rest import Client

        creds = settings.twilio_credentials()
        if creds is not None:
            account_sid, api_key, api_secret = creds
            _client = Client(api_key, api_secret, account_sid)  # API-key auth
        elif settings.twilio_account_sid and settings.twilio_auth_token:
            # Account SID + Auth Token (HTTP basic auth).
            _client = Client(settings.twilio_account_sid, settings.twilio_auth_token)
        else:
            raise TwilioNotConfigured(
                "Twilio credentials are not configured. Provide either "
                "TWILIO_ACCOUNT_SID + TWILIO_AUTH_TOKEN, or TWILIO_ACCOUNT_SID + "
                "TWILIO_API_KEY + TWILIO_API_SECRET."
            )
        return _client


def reset_client() -> None:
    """Drop the cached client (used in tests / after credential changes)."""
    global _client
    with _lock:
        _client = None
