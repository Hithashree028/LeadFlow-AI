"""Module F: SQLite CRM Service — persistence helpers for leads, sources, qualifications, scores, and opt-outs."""

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.db_models import (
    Lead,
    LeadSource,
    Qualification,
    ScoreRecord,
)
from app.schemas.lead_schemas import (
    LeadScoreResult,
    NormalizedLeadInput,
    QualificationResult,
)
from app.services.audit_service import new_trace_id, record_activity, record_audit
from app.services.deduplication import merge_lead_details
from app.services.status_manager import transition_lead_status
from app.utils.masking import normalize_email, normalize_phone


def create_lead_from_normalized(
    db: Session,
    normalized: NormalizedLeadInput,
    qual_result: QualificationResult,
) -> Lead:
    """Create a new CRM Lead row from normalized payload and qualification extraction."""
    ext = qual_result.extraction
    email = normalized.email or ext.email
    phone = normalized.phone or ext.phone

    lead = Lead(
        name=normalized.name or ext.customer_name,
        email=email,
        email_normalized=normalize_email(email),
        phone=phone,
        phone_normalized=normalize_phone(phone),
        company=normalized.company or ext.company_name,
        location=normalized.location or ext.location,
        primary_source=normalized.source,
        source_identifiers=[
            {
                "source": normalized.source,
                "channel_type": normalized.channel_type,
                "event_id": normalized.event_id,
                "sender_id": normalized.sender_id,
                "username": normalized.username,
            }
        ],
        service_required=ext.service_required or normalized.service_hint,
        business_problem=ext.business_problem,
        original_message=normalized.original_message,
        budget=ext.budget if ext.budget is not None else normalized.budget_hint,
        budget_currency=ext.budget_currency or normalized.budget_currency_hint,
        timeline=ext.timeline or normalized.timeline_hint,
        decision_maker_status=ext.decision_maker_status,
        contact_preference=ext.contact_preference,
        customer_intent=ext.customer_intent,
        missing_information=ext.missing_information,
        clarifying_questions=ext.clarifying_questions,
        unanswered_questions=ext.clarifying_questions,
        status="New",
    )
    db.add(lead)
    db.flush()
    return lead


def attach_lead_source(db: Session, lead: Lead, normalized: NormalizedLeadInput) -> LeadSource:
    """Persist incoming channel provenance without overwriting prior sources."""
    src = LeadSource(
        lead_id=lead.id,
        source=normalized.source,
        channel_type=normalized.channel_type,
        event_id=normalized.event_id,
        sender_id=normalized.sender_id,
        username=normalized.username,
        raw_payload=normalized.raw_payload,
    )
    db.add(src)
    return src


def persist_qualification(
    db: Session,
    lead: Lead,
    normalized: NormalizedLeadInput,
    qual_result: QualificationResult,
    *,
    trace_id: str,
) -> Qualification:
    """Save AI/fallback qualification details and audit model/prompt version."""
    ext = qual_result.extraction
    qual = Qualification(
        lead_id=lead.id,
        event_id=normalized.event_id,
        extraction_method=qual_result.extraction_method,
        model_name=qual_result.model_name,
        prompt_version=qual_result.prompt_version,
        raw_customer_text=normalized.original_message,
        extracted_data=ext.model_dump(mode="json"),
        missing_information=ext.missing_information,
        clarifying_questions=ext.clarifying_questions,
        sensitive_indicators=ext.sensitive_case_indicators,
        opt_out_indicators=ext.opt_out_indicators,
        repair_applied=qual_result.repair_applied,
        validation_errors=qual_result.validation_errors,
        latency_ms=qual_result.latency_ms,
    )
    db.add(qual)

    # Sync lead-level extracted attributes
    if ext.service_required:
        lead.service_required = ext.service_required
    if ext.business_problem:
        lead.business_problem = ext.business_problem
    if ext.budget is not None:
        lead.budget = ext.budget
    if ext.budget_currency:
        lead.budget_currency = ext.budget_currency
    if ext.timeline:
        lead.timeline = ext.timeline
    if ext.decision_maker_status and ext.decision_maker_status != "unknown":
        lead.decision_maker_status = ext.decision_maker_status
    if ext.contact_preference:
        lead.contact_preference = ext.contact_preference

    lead.missing_information = ext.missing_information
    lead.clarifying_questions = ext.clarifying_questions
    if ext.clarifying_questions:
        existing_unanswered = list(lead.unanswered_questions or [])
        for q in ext.clarifying_questions:
            if q not in existing_unanswered:
                existing_unanswered.append(q)
        lead.unanswered_questions = existing_unanswered
    lead.customer_intent = ext.customer_intent

    record_audit(
        db,
        trace_id=trace_id,
        component="qualification_agent",
        action="lead_qualified",
        summary=(
            f"Qualified lead {lead.id} via {qual_result.extraction_method} "
            f"[{qual_result.qualification_status}] (prompt {qual_result.prompt_version})"
        ),
        lead_id=lead.id,
        event_id=normalized.event_id,
        model_name=qual_result.model_name,
        prompt_version=qual_result.prompt_version,
        extraction_method=qual_result.extraction_method,
        details={
            "qualification_status": qual_result.qualification_status,
            "gemini_attempted": qual_result.gemini_attempted,
            "attempt_count": qual_result.attempt_count,
            "error_category": qual_result.error_category,
            "repair_applied": qual_result.repair_applied,
            "latency_ms": qual_result.latency_ms,
            "missing_information": ext.missing_information,
            "budget_readiness_status": ext.budget_readiness_status,
            "purchase_readiness_confirmed": ext.purchase_readiness_confirmed,
            "supporting_evidence": ext.supporting_evidence,
        },
    )
    return qual


def persist_score(
    db: Session,
    lead: Lead,
    score_result: LeadScoreResult,
    *,
    trace_id: str,
) -> ScoreRecord:
    """Save deterministic score breakdown and update lead summary columns."""
    rec = ScoreRecord(
        lead_id=lead.id,
        score=score_result.score,
        category=score_result.category,
        reason=score_result.reason,
        confidence=score_result.confidence,
        breakdown=score_result.breakdown.model_dump(mode="json"),
        signals=score_result.signals,
        risk_flags=score_result.risk_flags,
        requires_human_review=score_result.requires_human_review,
    )
    db.add(rec)

    lead.score = score_result.score
    lead.category = score_result.category
    lead.score_reason = score_result.reason
    lead.confidence = score_result.confidence
    lead.signals = score_result.signals
    lead.risk_flags = score_result.risk_flags
    lead.requires_human_review = score_result.requires_human_review

    record_activity(
        db,
        lead_id=lead.id,
        activity_type="lead_scored",
        actor="scoring_engine",
        description=f"Scored {score_result.score}/100 ({score_result.category}), confidence {score_result.confidence:.2f}",
        metadata={
            "score": score_result.score,
            "category": score_result.category,
            "confidence": score_result.confidence,
            "breakdown": rec.breakdown,
        },
    )
    record_audit(
        db,
        trace_id=trace_id,
        component="scoring_engine",
        action="lead_scored",
        summary=f"Scored lead {lead.id}: {score_result.score}/100 ({score_result.category})",
        lead_id=lead.id,
        details={
            "score": score_result.score,
            "category": score_result.category,
            "risk_flags": score_result.risk_flags,
            "category_evidence": score_result.category_evidence,
            "missing_evidence": score_result.missing_evidence,
            "contradictions": score_result.contradictions,
            "recommended_next_action": score_result.recommended_next_action,
        },
    )
    return rec


def apply_opt_out(
    db: Session,
    lead: Lead,
    *,
    reason: str = "Customer requested opt-out",
    actor: str = "guardrail_engine",
    trace_id: Optional[str] = None,
) -> Lead:
    """Mark lead as opted out, suppress future automated outreach, and log transition."""
    trace = trace_id or new_trace_id()
    lead.opt_out = True
    lead.opt_out_at = datetime.now(timezone.utc)
    if "opt_out_requested" not in (lead.risk_flags or []):
        lead.risk_flags = list(lead.risk_flags or []) + ["opt_out_requested"]
    transition_lead_status(db, lead, "Opted-out", actor=actor, reason=reason, trace_id=trace)
    record_activity(
        db,
        lead_id=lead.id,
        activity_type="opt_out_recorded",
        actor=actor,
        description=f"Opt-out enforced: {reason}. All future automated messages suppressed.",
    )
    return lead


def merge_existing_lead(
    db: Session,
    lead: Lead,
    normalized: NormalizedLeadInput,
    qual_result: QualificationResult,
    match_key: str,
    *,
    trace_id: str,
) -> Lead:
    """Merge a cross-channel submission into an existing lead and record activity."""
    merge_lead_details(lead, normalized, qual_result.extraction)
    attach_lead_source(db, lead, normalized)
    record_activity(
        db,
        lead_id=lead.id,
        activity_type="cross_channel_merge",
        actor="deduplication_service",
        description=f"Merged {normalized.source} event '{normalized.event_id}' matched by {match_key}.",
        metadata={"source": normalized.source, "event_id": normalized.event_id, "matched_by": match_key},
    )
    record_audit(
        db,
        trace_id=trace_id,
        component="deduplication_service",
        action="lead_merged",
        summary=f"Merged event {normalized.event_id} into lead {lead.id} via {match_key}",
        lead_id=lead.id,
        event_id=normalized.event_id,
    )
    return lead


def serialize_lead_summary(lead: Lead) -> dict[str, Any]:
    """Serialize lead fields for list & summary endpoints."""
    return {
        "id": lead.id,
        "name": lead.name,
        "email": lead.email,
        "phone": lead.phone,
        "company": lead.company,
        "location": lead.location,
        "primary_source": lead.primary_source,
        "source_identifiers": lead.source_identifiers or [],
        "service_required": lead.service_required,
        "budget": lead.budget,
        "budget_currency": lead.budget_currency,
        "timeline": lead.timeline,
        "decision_maker_status": lead.decision_maker_status,
        "customer_intent": lead.customer_intent,
        "score": lead.score,
        "category": lead.category,
        "score_reason": lead.score_reason,
        "confidence": lead.confidence,
        "signals": lead.signals or [],
        "risk_flags": lead.risk_flags or [],
        "requires_human_review": lead.requires_human_review,
        "status": lead.status,
        "assigned_owner": lead.assigned_owner,
        "opt_out": lead.opt_out,
        "followup_count": lead.followup_count,
        "clarification_attempts": lead.clarification_attempts,
        "created_at": lead.created_at.isoformat() if lead.created_at else None,
        "updated_at": lead.updated_at.isoformat() if lead.updated_at else None,
    }
