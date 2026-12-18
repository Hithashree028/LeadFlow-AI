"""Module A: Lead Ingestion Service & End-to-End Agentic Workflow Orchestrator."""

import hashlib
import json
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.agents.qualifier import qualify_lead
from app.automation.followup_engine import trigger_followup
from app.config import get_settings
from app.models.db_models import Lead, WebhookEvent
from app.schemas.lead_schemas import (
    InstagramWebhookPayload,
    LeadScoreResult,
    NormalizedLeadInput,
    QualificationResult,
    WebhookProcessResponse,
    WebsiteWebhookPayload,
)
from app.scoring.engine import score_lead
from app.services.audit_service import new_trace_id, record_activity, record_audit
from app.services.crm_service import (
    apply_opt_out,
    attach_lead_source,
    create_lead_from_normalized,
    merge_existing_lead,
    persist_qualification,
    persist_score,
)
from app.services.deduplication import find_matching_lead
from app.services.error_queue_service import enqueue_error
from app.services.handover_service import create_handoff
from app.services.normalization import normalize_instagram_payload, normalize_website_payload
from app.services.status_manager import transition_lead_status


def _compute_payload_hash(raw_payload: dict) -> str:
    canonical = json.dumps(raw_payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def run_qualification_and_scoring_for_lead(
    db: Session,
    lead: Lead,
    *,
    prompt_version: Optional[str] = None,
    force_fallback: bool = False,
    trace_id: Optional[str] = None,
) -> tuple[QualificationResult, LeadScoreResult]:
    """Re-run qualification & deterministic scoring on an existing CRM lead."""
    settings = get_settings()
    trace = trace_id or new_trace_id()
    normalized = NormalizedLeadInput(
        event_id=f"requal_{lead.id}_{int(datetime.now(timezone.utc).timestamp())}",
        source=lead.primary_source if lead.primary_source in ("instagram", "website") else "website",
        channel_type="manual_requalify",
        name=lead.name,
        email=lead.email,
        email_normalized=lead.email_normalized,
        phone=lead.phone,
        phone_normalized=lead.phone_normalized,
        company=lead.company,
        location=lead.location,
        service_hint=lead.service_required,
        budget_hint=lead.budget,
        budget_currency_hint=lead.budget_currency,
        timeline_hint=lead.timeline,
        original_message=lead.original_message or "",
        received_at=lead.created_at or datetime.now(timezone.utc),
        raw_payload={},
    )
    qual_result = qualify_lead(normalized, prompt_version=prompt_version, force_fallback=force_fallback)
    persist_qualification(db, lead, normalized, qual_result, trace_id=trace)

    has_social = any(s.get("source") == "instagram" for s in (lead.source_identifiers or []))
    score_result = score_lead(
        qual_result,
        original_message=lead.original_message or "",
        has_social_identity=has_social,
        confidence_threshold=settings.CONFIDENCE_HANDOVER_THRESHOLD,
    )
    persist_score(db, lead, score_result, trace_id=trace)
    return qual_result, score_result


def process_normalized_event(
    db: Session,
    normalized: NormalizedLeadInput,
    *,
    prompt_version: Optional[str] = None,
    simulate_followup_failure: bool = False,
) -> WebhookProcessResponse:
    """
    Execute complete CAPTURE -> QUALIFY -> STORE -> SCORE -> ACT pipeline
    with idempotency, cross-channel deduplication, guardrails, and auditability.
    """
    settings = get_settings()
    trace_id = new_trace_id()
    payload_hash = _compute_payload_hash(normalized.raw_payload)

    # 1. Idempotent webhook event check
    existing_wh = db.query(WebhookEvent).filter(WebhookEvent.event_id == normalized.event_id).first()
    if existing_wh:
        existing_wh_lead = db.query(Lead).filter(Lead.id == existing_wh.lead_id).first() if existing_wh.lead_id else None
        record_audit(
            db,
            trace_id=trace_id,
            component="ingestion_service",
            action="duplicate_webhook_ignored",
            summary=f"Duplicate webhook event '{normalized.event_id}' ignored idempotently.",
            lead_id=existing_wh.lead_id,
            event_id=normalized.event_id,
        )
        db.commit()
        return WebhookProcessResponse(
            status="duplicate_ignored",
            duplicate_event=True,
            lead_id=existing_wh.lead_id,
            category=existing_wh_lead.category if existing_wh_lead else None,
            score=existing_wh_lead.score if existing_wh_lead else None,
            confidence=existing_wh_lead.confidence if existing_wh_lead else None,
            lead_status=existing_wh_lead.status if existing_wh_lead else None,
            action_taken="none_idempotent_duplicate",
            requires_human_review=existing_wh_lead.requires_human_review if existing_wh_lead else False,
            message=f"Duplicate event '{normalized.event_id}' ignored; no duplicate lead or action created.",
        )

    webhook_rec = WebhookEvent(
        event_id=normalized.event_id,
        source=normalized.source,
        payload_hash=payload_hash,
        raw_payload=normalized.raw_payload,
        status="received",
    )
    db.add(webhook_rec)
    db.flush()

    try:
        # 2. AI / Fallback Qualification
        qual_result = qualify_lead(normalized, prompt_version=prompt_version)
        ext = qual_result.extraction

        # 3. Cross-channel Deduplication & CRM Store
        matched_lead, match_key = find_matching_lead(db, normalized, ext)
        merged = False
        if matched_lead:
            lead = merge_existing_lead(db, matched_lead, normalized, qual_result, match_key or "identity", trace_id=trace_id)
            merged = True
        else:
            lead = create_lead_from_normalized(db, normalized, qual_result)
            attach_lead_source(db, lead, normalized)
            record_activity(
                db,
                lead_id=lead.id,
                activity_type="lead_captured",
                actor="ingestion_service",
                description=f"Captured new lead via {normalized.source} ({normalized.channel_type}).",
                to_status="New",
            )

        webhook_rec.lead_id = lead.id
        persist_qualification(db, lead, normalized, qual_result, trace_id=trace_id)

        # 4. Deterministic Scoring & Guardrails
        has_social = normalized.source == "instagram" or any(
            s.get("source") == "instagram" for s in (lead.source_identifiers or [])
        )
        # Score using merged lead attributes + latest qualification so cross-channel merges get enriched score!
        merged_ext = ext.model_copy(
            update={
                "customer_name": lead.name,
                "email": lead.email,
                "phone": lead.phone,
                "company_name": lead.company,
                "location": lead.location,
                "service_required": lead.service_required,
                "business_problem": lead.business_problem,
                "budget": lead.budget,
                "budget_currency": lead.budget_currency,
                "timeline": lead.timeline,
                "decision_maker_status": lead.decision_maker_status or ext.decision_maker_status,
            }
        )
        merged_qual = qual_result.model_copy(update={"extraction": merged_ext})
        score_result = score_lead(
            merged_qual,
            original_message=lead.original_message or normalized.original_message,
            has_social_identity=has_social,
            confidence_threshold=settings.CONFIDENCE_HANDOVER_THRESHOLD,
        )
        persist_score(db, lead, score_result, trace_id=trace_id)

        # 5. Deterministic Routing, Status Transitions & Actions
        action_taken = "scored_only"

        # Case A: Opt-out (highest priority compliance rule; also log handover if sensitive threat present)
        if ext.opt_out_indicators or ext.customer_intent == "opt_out" or lead.opt_out:
            apply_opt_out(
                db,
                lead,
                reason="Opt-out indicator detected in customer message",
                actor="guardrail_engine",
                trace_id=trace_id,
            )
            if score_result.requires_human_review and any(
                f in score_result.risk_flags for f in ("legal_threat", "complaint", "abusive_content", "human_request")
            ):
                create_handoff(
                    db,
                    lead,
                    reason=f"Opt-out combined with sensitive escalation: {', '.join(score_result.risk_flags)}",
                    risk_flags=score_result.risk_flags,
                    priority="high",
                    trace_id=trace_id,
                )
            action_taken = "opt_out_suppressed"

        # Case B: Sensitive / Human Request / Prompt Injection / Contradictions / Low Confidence Handover
        elif score_result.requires_human_review:
            reasons = []
            for flag in score_result.risk_flags:
                if flag in ("legal_threat", "complaint", "abusive_content", "human_request"):
                    reasons.append(f"Sensitive escalation: {flag}")
                elif flag == "prompt_injection_attempt":
                    reasons.append("Prompt injection attempt detected")
                elif flag == "contradictory_signals":
                    reasons.append(f"Contradictory signals ({'; '.join(score_result.contradictions)})")
                elif flag == "qualification_incomplete":
                    reasons.append("Qualification failed to extract actionable evidence")
                elif flag == "low_confidence":
                    reasons.append(f"Low confidence ({score_result.confidence:.2f})")
            handover_reason = "; ".join(reasons) or "Requires human review per guardrail policy"
            priority = "high" if any(f in score_result.risk_flags for f in ("legal_threat", "complaint", "abusive_content", "human_request")) else "medium"
            create_handoff(
                db,
                lead,
                reason=handover_reason,
                risk_flags=score_result.risk_flags,
                priority=priority,
                trace_id=trace_id,
            )
            action_taken = "human_handover_created"

        # Case C: Warm exploratory/comparing/info-seeking with baseline budget or timeline -> Educational follow-up
        elif (
            score_result.category == "Warm"
            and ext.customer_intent in ("researching", "exploratory", "comparing_providers", "information_seeking")
            and (ext.budget is not None or ext.timeline is not None or lead.budget is not None or lead.timeline is not None)
        ):
            if lead.status in ("New", "Qualifying", "Follow-up Sent"):
                transition_lead_status(
                    db,
                    lead,
                    "Scored",
                    actor="scoring_engine",
                    reason=f"Classified as Warm ({score_result.score}/100, intent={ext.customer_intent})",
                    trace_id=trace_id,
                )
            fu = trigger_followup(
                db,
                lead,
                action_type_override="warm_followup",
                idempotency_key=f"{normalized.event_id}:followup",
                simulate_failure=simulate_followup_failure,
                bypass_interval_check=merged,
                trace_id=trace_id,
            )
            action_taken = f"{fu.action_type}_{fu.delivery_status}"

        # Case D: Missing critical info -> Save as Qualifying & ask up to 2 clarifying questions (never for spam/out-of-scope)
        elif (
            ext.missing_information
            and ext.clarifying_questions
            and score_result.category != "Hot"
            and "out_of_scope" not in score_result.risk_flags
            and ext.customer_intent != "spam_or_irrelevant"
        ):
            if lead.status in ("New", "Scored", "Follow-up Sent", "Qualifying"):
                transition_lead_status(
                    db,
                    lead,
                    "Qualifying",
                    actor="workflow_orchestrator",
                    reason=f"Missing details: {', '.join(ext.missing_information)}",
                    trace_id=trace_id,
                )
            fu = trigger_followup(
                db,
                lead,
                action_type_override="clarification_question",
                idempotency_key=f"{normalized.event_id}:clarify",
                simulate_failure=simulate_followup_failure,
                bypass_interval_check=merged,
                trace_id=trace_id,
            )
            # Keep status as Qualifying while waiting for customer's missing info
            if lead.status == "Follow-up Sent":
                transition_lead_status(
                    db,
                    lead,
                    "Qualifying",
                    actor="workflow_orchestrator",
                    reason="Awaiting customer answers to clarifying questions",
                    trace_id=trace_id,
                )
            action_taken = f"clarification_{fu.delivery_status}"

        # Case E: Complete enough to score and route by Hot / Warm / Cold
        else:
            if lead.status in ("New", "Qualifying", "Follow-up Sent"):
                transition_lead_status(
                    db,
                    lead,
                    "Scored",
                    actor="scoring_engine",
                    reason=f"Classified as {score_result.category} ({score_result.score}/100)",
                    trace_id=trace_id,
                )
            fu = trigger_followup(
                db,
                lead,
                idempotency_key=f"{normalized.event_id}:followup",
                simulate_failure=simulate_followup_failure,
                bypass_interval_check=merged,
                trace_id=trace_id,
            )
            action_taken = f"{fu.action_type}_{fu.delivery_status}"

        webhook_rec.status = "processed"
        webhook_rec.processed_at = datetime.now(timezone.utc)
        db.commit()

        return WebhookProcessResponse(
            status="processed",
            duplicate_event=False,
            merged_into_existing_lead=merged,
            lead_id=lead.id,
            category=lead.category,
            score=lead.score,
            confidence=lead.confidence,
            lead_status=lead.status,
            customer_intent=lead.customer_intent,
            extraction_method=qual_result.extraction_method,
            qualification_status=qual_result.qualification_status,
            action_taken=action_taken,
            requires_human_review=lead.requires_human_review,
            simulated=True,
            message=f"Processed {normalized.source} event '{normalized.event_id}' successfully.",
        )

    except Exception as exc:
        db.rollback()
        # Re-open minimal error log so failure is never silently discarded
        wh = db.query(WebhookEvent).filter(WebhookEvent.event_id == normalized.event_id).first()
        if wh:
            wh.status = "failed"
            wh.error_message = str(exc)[:1000]
        enqueue_error(
            db,
            stage="ingestion",
            error_type=type(exc).__name__,
            error_message=str(exc),
            payload=normalized.raw_payload,
            event_id=normalized.event_id,
            trace_id=trace_id,
        )
        db.commit()
        raise


def ingest_instagram_webhook(
    db: Session,
    payload: InstagramWebhookPayload,
    *,
    prompt_version: Optional[str] = None,
    simulate_followup_failure: bool = False,
) -> WebhookProcessResponse:
    normalized = normalize_instagram_payload(payload)
    return process_normalized_event(
        db,
        normalized,
        prompt_version=prompt_version,
        simulate_followup_failure=simulate_followup_failure,
    )


def ingest_website_webhook(
    db: Session,
    payload: WebsiteWebhookPayload,
    *,
    prompt_version: Optional[str] = None,
    simulate_followup_failure: bool = False,
) -> WebhookProcessResponse:
    normalized = normalize_website_payload(payload)
    return process_normalized_event(
        db,
        normalized,
        prompt_version=prompt_version,
        simulate_followup_failure=simulate_followup_failure,
    )
