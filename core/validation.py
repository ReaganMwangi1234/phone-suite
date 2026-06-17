"""Offline phone validation via the `phonenumbers` library (Tier 0, free).

This runs fully offline before any paid Twilio Lookup. It normalizes to E.164,
determines validity, region, line type, and carrier, and maps the result onto
the shared `Disposition` enum. Tier 1/2 lookups (core/lookup.py) refine the
offline guess later — notably resolving mobile_active vs mobile_inactive.
"""

from __future__ import annotations

import phonenumbers
from phonenumbers import PhoneNumberFormat, PhoneNumberType, carrier

from core.models import Disposition, LineType, Result

# Map libphonenumber's number type onto our coarse LineType. US numbers almost
# always come back as FIXED_LINE_OR_MOBILE because the NANP shares ranges between
# landline and mobile; offline we treat that as mobile and let Tier 1 line-type
# intelligence correct it (PLAN.md §5).
_TYPE_TO_LINE: dict[int, LineType] = {
    PhoneNumberType.MOBILE: LineType.MOBILE,
    PhoneNumberType.FIXED_LINE: LineType.FIXED_LINE,
    PhoneNumberType.FIXED_LINE_OR_MOBILE: LineType.MOBILE,
    PhoneNumberType.VOIP: LineType.VOIP,
    PhoneNumberType.TOLL_FREE: LineType.TOLL_FREE,
}


def normalize(raw: str, default_region: str = "US") -> str | None:
    """Return the E.164 form of `raw`, or None if it isn't a valid number."""
    try:
        parsed = phonenumbers.parse(raw, default_region)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(parsed):
        return None
    return phonenumbers.format_number(parsed, PhoneNumberFormat.E164)


def _line_type(number_type: int) -> LineType:
    return _TYPE_TO_LINE.get(number_type, LineType.UNKNOWN)


def _disposition(is_valid: bool, line_type: LineType) -> Disposition:
    """Map validity + line type onto the shared disposition vocabulary.

    Offline cannot tell active from inactive, so mobiles resolve to
    `mobile_active` (a Tier 1/2 lookup may downgrade to `mobile_inactive`).
    Toll-free and anything we can't categorize fall through to `unknown`.
    """
    if not is_valid:
        return Disposition.INVALID_FORMAT
    if line_type is LineType.FIXED_LINE:
        return Disposition.LANDLINE
    if line_type is LineType.VOIP:
        return Disposition.VOIP
    if line_type is LineType.MOBILE:
        return Disposition.MOBILE_ACTIVE
    return Disposition.UNKNOWN


def classify(raw: str, default_region: str = "US") -> Result:
    """Validate and classify a single raw number into a `Result`."""
    try:
        parsed = phonenumbers.parse(raw, default_region)
    except phonenumbers.NumberParseException:
        return Result(
            raw=raw,
            e164=None,
            is_valid=False,
            region=None,
            line_type=LineType.UNKNOWN,
            carrier=None,
            disposition=Disposition.INVALID_FORMAT,
        )

    is_valid = phonenumbers.is_valid_number(parsed)
    line_type = _line_type(phonenumbers.number_type(parsed))
    region = phonenumbers.region_code_for_number(parsed)
    carrier_name = carrier.name_for_number(parsed, "en") or None
    e164 = (
        phonenumbers.format_number(parsed, PhoneNumberFormat.E164) if is_valid else None
    )

    return Result(
        raw=raw,
        e164=e164,
        is_valid=is_valid,
        region=region,
        line_type=line_type,
        carrier=carrier_name,
        disposition=_disposition(is_valid, line_type),
    )
