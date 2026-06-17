"""Shared domain models: dispositions, line types, and the validation Result.

These are imported across core, the API, and the CLI so there is one source of
truth for the disposition vocabulary. See PLAN.md §5 and §13.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Disposition(StrEnum):
    """Validation disposition — the exact enum used everywhere (PLAN.md §5)."""

    INVALID_FORMAT = "invalid_format"
    LANDLINE = "landline"
    VOIP = "voip"
    MOBILE_INACTIVE = "mobile_inactive"
    MOBILE_ACTIVE = "mobile_active"
    UNKNOWN = "unknown"


class LineType(StrEnum):
    """Coarse line type derived from offline metadata."""

    MOBILE = "mobile"
    FIXED_LINE = "fixed_line"
    VOIP = "voip"
    TOLL_FREE = "toll_free"
    UNKNOWN = "unknown"


class CallMode(StrEnum):
    """How a call is conducted (PLAN.md §6)."""

    SCREEN = "screen"  # Mode 1: detect human vs machine, optional hang-up
    CONVERSE = "converse"  # Mode 2: scripted AI conversation (P6)


class OnHumanAction(StrEnum):
    """What to do when a human answers a screen-mode call."""

    HANGUP = "hangup"  # confirm a live human, then disconnect
    CONNECT = "connect"  # keep the line and proceed (to Mode 2)


class CallStatus(StrEnum):
    """Call state machine persisted on the Call row (PLAN.md §6.1)."""

    QUEUED = "queued"
    DIALING = "dialing"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class CallOutcome(StrEnum):
    """Terminal call disposition (PLAN.md §13)."""

    HUMAN_CONFIRMED = "human_confirmed"
    VOICEMAIL = "voicemail"
    NO_ANSWER = "no_answer"
    FAILED = "failed"
    CONNECTED = "connected"  # human answered and we kept the line (Mode 2)


@dataclass(frozen=True)
class Result:
    """Outcome of validating a single phone number.

    `raw` keeps the original input so batch results can be mapped back to their
    source row. Offline validation cannot determine active/inactive status, so
    mobiles resolve to `mobile_active` here unless a Tier 1/2 lookup overrides it.
    """

    raw: str
    e164: str | None
    is_valid: bool
    region: str | None
    line_type: LineType
    carrier: str | None
    disposition: Disposition
