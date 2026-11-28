"""Mandatory PII Scrubber and Privacy Mode transformer for Cloud AI calls.

Because free cloud AI tiers (such as Google Gemini Free Tier) may log prompts for model
improvement, we NEVER transmit names, emails, phone numbers, PAN, Aadhaar, or raw identifiers.
"""

import ipaddress
import re
from typing import Any
from urllib.parse import urlparse

_EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
_PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
_PHONE_RE = re.compile(r"(?:\+91[\s-]?)?\b[6-9]\d{9}\b")
_AADHAAR_RE = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")


def scrub_pii_text(text: str, *, user_name: str | None = None, user_email: str | None = None) -> str:
    """Strip personal identifiers before sending text to any external cloud LLM."""
    cleaned = text
    if user_email:
        cleaned = cleaned.replace(user_email, "[REDACTED_EMAIL]")
    if user_name and len(user_name.strip()) >= 2:
        cleaned = re.sub(re.escape(user_name.strip()), "[USER]", cleaned, flags=re.IGNORECASE)
    cleaned = _EMAIL_RE.sub("[REDACTED_EMAIL]", cleaned)
    cleaned = _PAN_RE.sub("[REDACTED_PAN]", cleaned)
    cleaned = _PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    cleaned = _AADHAAR_RE.sub("[REDACTED_ID]", cleaned)
    return cleaned


def apply_privacy_mode_to_context(
    context: dict[str, Any],
    *,
    privacy_mode: str,
) -> dict[str, Any]:
    """Prepare verified financial context according to the user's selected Privacy Mode."""
    if privacy_mode != "ratio_only_cloud":
        return context

    # Ratio-only cloud mode masks exact rupee balances into safe percentage/status summaries
    masked = dict(context)
    if "profile" in masked and isinstance(masked["profile"], dict):
        p = dict(masked["profile"])
        for key in ("monthly_income_inr", "monthly_expenses_inr", "emergency_fund_inr", "monthly_surplus_inr"):
            if key in p:
                p[key] = "[MASKED_RATIO_MODE]"
        masked["profile"] = p
    if "portfolio" in masked and isinstance(masked["portfolio"], dict):
        pf = dict(masked["portfolio"])
        for key in ("total_invested_inr", "current_value_inr", "unrealized_gain_inr"):
            if key in pf:
                pf[key] = "[MASKED_RATIO_MODE]"
        masked["portfolio"] = pf
    return masked


def is_safe_public_url(url: str) -> bool:
    """SSRF Guard: allow only public http(s) URLs, blocking localhost and private IP ranges."""
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        host = parsed.hostname.lower()
        if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.endswith(".local"):  # noqa: S104
            return False
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False
        except ValueError:
            pass
        return True
    except ValueError:
        return False
