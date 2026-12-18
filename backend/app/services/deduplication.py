"""Module E: Lead Deduplication Service — cross-channel identity resolution & merge without losing history."""

from typing import Optional, Tuple

from sqlalchemy.orm import Session

from app.models.db_models import Lead, LeadSource
from app.schemas.lead_schemas import NormalizedLeadInput, QualificationExtraction
from app.utils.masking import normalize_email, normalize_phone


def find_matching_lead(
    db: Session,
    normalized: NormalizedLeadInput,
    extracted: Optional[QualificationExtraction] = None,
) -> Tuple[Optional[Lead], Optional[str]]:
    """
    Resolve an existing CRM lead across channels using deterministic priority:
    1. Normalized email (from payload or extracted text)
    2. Normalized phone (from payload or extracted text)
    3. Instagram sender_id
    4. Instagram username (within instagram source)
    """
    cand_email = normalized.email_normalized or normalize_email(extracted.email if extracted else None)
    cand_phone = normalized.phone_normalized or normalize_phone(extracted.phone if extracted else None)

    if cand_email:
        lead = db.query(Lead).filter(Lead.email_normalized == cand_email).first()
        if lead:
            return lead, "email"

    if cand_phone:
        lead = db.query(Lead).filter(Lead.phone_normalized == cand_phone).first()
        if lead:
            return lead, "phone"

    if normalized.sender_id:
        src = (
            db.query(LeadSource)
            .filter(LeadSource.source == normalized.source, LeadSource.sender_id == normalized.sender_id)
            .first()
        )
        if src and src.lead:
            return src.lead, "sender_id"

    if normalized.username:
        src = (
            db.query(LeadSource)
            .filter(LeadSource.source == normalized.source, LeadSource.username == normalized.username)
            .first()
        )
        if src and src.lead:
            return src.lead, "username"

    return None, None


def merge_lead_details(
    lead: Lead,
    normalized: NormalizedLeadInput,
    extracted: QualificationExtraction,
) -> bool:
    """
    Merge newly discovered fields into an existing lead without overwriting existing verified contact info
    or losing source history. Returns True if any field was enriched.
    """
    changed = False

    def _fill_if_missing(attr: str, value):
        nonlocal changed
        if value is not None and value != "" and getattr(lead, attr) in (None, "", "unknown"):
            setattr(lead, attr, value)
            changed = True

    cand_email = normalized.email or extracted.email
    cand_phone = normalized.phone or extracted.phone

    _fill_if_missing("name", normalized.name or extracted.customer_name)
    _fill_if_missing("email", cand_email)
    _fill_if_missing("email_normalized", normalize_email(cand_email))
    _fill_if_missing("phone", cand_phone)
    _fill_if_missing("phone_normalized", normalize_phone(cand_phone))
    _fill_if_missing("company", normalized.company or extracted.company_name)
    _fill_if_missing("location", normalized.location or extracted.location)
    _fill_if_missing("service_required", extracted.service_required or normalized.service_hint)
    _fill_if_missing("business_problem", extracted.business_problem)
    _fill_if_missing("budget", extracted.budget if extracted.budget is not None else normalized.budget_hint)
    _fill_if_missing("budget_currency", extracted.budget_currency or normalized.budget_currency_hint)
    _fill_if_missing("timeline", extracted.timeline or normalized.timeline_hint)
    _fill_if_missing("contact_preference", extracted.contact_preference)

    if extracted.decision_maker_status and extracted.decision_maker_status != "unknown":
        if lead.decision_maker_status in (None, "unknown"):
            lead.decision_maker_status = extracted.decision_maker_status
            changed = True

    # Append new message context rather than erasing prior messages
    if normalized.original_message and normalized.original_message not in (lead.original_message or ""):
        separator = f"\n\n--- [{normalized.source.upper()} | {normalized.event_id}] ---\n"
        lead.original_message = (lead.original_message or "") + separator + normalized.original_message
        changed = True

    # Track all source identifiers without losing previous channels
    identifiers = list(lead.source_identifiers or [])
    new_ident = {
        "source": normalized.source,
        "channel_type": normalized.channel_type,
        "event_id": normalized.event_id,
        "sender_id": normalized.sender_id,
        "username": normalized.username,
    }
    if new_ident not in identifiers:
        identifiers.append(new_ident)
        lead.source_identifiers = identifiers
        changed = True

    return changed
