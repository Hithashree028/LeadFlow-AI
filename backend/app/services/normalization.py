"""Module B: Payload Normalization Service — converts Instagram & Website payloads into canonical schema."""

import re
from datetime import datetime, timezone
from typing import Any, Optional, Tuple

from app.schemas.lead_schemas import (
    InstagramWebhookPayload,
    NormalizedLeadInput,
    WebsiteWebhookPayload,
)
from app.utils.masking import normalize_email, normalize_phone

BUDGET_NUMBER_RE = re.compile(r"([\d,]+(?:\.\d+)?)\s*(k|thousand|lakh|lakhs|cr|crore)?", re.IGNORECASE)


def _parse_timestamp(raw_ts: Optional[str]) -> datetime:
    if not raw_ts:
        return datetime.now(timezone.utc)
    try:
        cleaned = raw_ts.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.now(timezone.utc)


def parse_budget_value(raw_budget: Any, raw_currency: Optional[str] = None) -> Tuple[Optional[float], Optional[str]]:
    """Safely parse numeric budget and currency hints from structured or string fields."""
    if raw_budget is None:
        return None, raw_currency
    if isinstance(raw_budget, (int, float)):
        val = float(raw_budget)
        return (val if val >= 0 else None), raw_currency

    text = str(raw_budget).strip()
    if not text:
        return None, raw_currency

    currency = raw_currency
    lower = text.lower()
    if not currency:
        if "inr" in lower or "rs" in lower or "₹" in lower or "lakh" in lower:
            currency = "INR"
        elif "usd" in lower or "$" in lower:
            currency = "USD"
        elif "eur" in lower or "€" in lower:
            currency = "EUR"

    match = BUDGET_NUMBER_RE.search(text)
    if not match:
        return None, currency
    num = float(match.group(1).replace(",", ""))
    unit = (match.group(2) or "").lower()
    if unit in ("k", "thousand"):
        num *= 1_000
    elif unit in ("lakh", "lakhs"):
        num *= 100_000
        currency = currency or "INR"
    elif unit in ("cr", "crore"):
        num *= 10_000_000
        currency = currency or "INR"
    return num, currency


def normalize_instagram_payload(payload: InstagramWebhookPayload) -> NormalizedLeadInput:
    """Normalize Instagram DM, comment, or lead-form payload into canonical schema."""
    form = payload.form_fields or {}
    name = payload.name or form.get("full_name") or form.get("name")
    email = payload.email or form.get("email")
    phone = payload.phone or form.get("phone") or form.get("phone_number")
    company = payload.company or form.get("company") or form.get("business_name")
    location = form.get("location") or form.get("city")
    service_hint = form.get("service") or form.get("service_required")
    timeline_hint = form.get("timeline")
    budget_hint, currency_hint = parse_budget_value(form.get("budget"))

    # Combine message text from DM, comment, or lead-form answers
    parts: list[str] = []
    if payload.message and payload.message.strip():
        parts.append(payload.message.strip())
    if payload.comment_text and payload.comment_text.strip():
        parts.append(payload.comment_text.strip())
    if form and not parts:
        summary_pairs = [f"{k}: {v}" for k, v in form.items() if v is not None]
        if summary_pairs:
            parts.append("Lead form submission — " + "; ".join(summary_pairs))
    original_message = "\n".join(parts).strip() or "(empty Instagram inquiry)"

    return NormalizedLeadInput(
        event_id=payload.event_id,
        source="instagram",
        channel_type=payload.channel_type,
        sender_id=payload.sender_id.strip() if payload.sender_id else None,
        username=payload.username.strip().lstrip("@") if payload.username else None,
        name=name.strip() if isinstance(name, str) and name.strip() else None,
        email=email.strip() if isinstance(email, str) and email.strip() else None,
        email_normalized=normalize_email(email),
        phone=phone.strip() if isinstance(phone, str) and phone.strip() else None,
        phone_normalized=normalize_phone(phone),
        company=company.strip() if isinstance(company, str) and company.strip() else None,
        location=location.strip() if isinstance(location, str) and location.strip() else None,
        service_hint=service_hint.strip() if isinstance(service_hint, str) and service_hint.strip() else None,
        budget_hint=budget_hint,
        budget_currency_hint=currency_hint,
        timeline_hint=timeline_hint.strip() if isinstance(timeline_hint, str) and timeline_hint.strip() else None,
        original_message=original_message,
        received_at=_parse_timestamp(payload.timestamp),
        raw_payload=payload.model_dump(mode="json"),
    )


def normalize_website_payload(payload: WebsiteWebhookPayload) -> NormalizedLeadInput:
    """Normalize Website enquiry form payload into canonical schema."""
    budget_hint, currency_hint = parse_budget_value(payload.budget, payload.budget_currency)

    return NormalizedLeadInput(
        event_id=payload.event_id,
        source="website",
        channel_type="web_form",
        sender_id=None,
        username=None,
        name=payload.name.strip() if payload.name and payload.name.strip() else None,
        email=payload.email.strip() if payload.email and payload.email.strip() else None,
        email_normalized=normalize_email(payload.email),
        phone=payload.phone.strip() if payload.phone and payload.phone.strip() else None,
        phone_normalized=normalize_phone(payload.phone),
        company=payload.company.strip() if payload.company and payload.company.strip() else None,
        location=payload.location.strip() if payload.location and payload.location.strip() else None,
        service_hint=payload.service.strip() if payload.service and payload.service.strip() else None,
        budget_hint=budget_hint,
        budget_currency_hint=currency_hint,
        timeline_hint=payload.timeline.strip() if payload.timeline and payload.timeline.strip() else None,
        original_message=payload.message.strip(),
        received_at=_parse_timestamp(payload.timestamp),
        raw_payload=payload.model_dump(mode="json"),
    )
