"""FastAPI REST endpoints for LeadFlow AI."""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.agents.qualifier import get_runtime_telemetry
from app.automation.followup_engine import trigger_followup
from app.config import EVALUATION_DIR, get_settings
from app.database import get_db
from app.models.db_models import (
    Activity,
    AuditLog,
    ErrorQueueItem,
    FollowUpAction,
    HumanHandoff,
    Lead,
    LeadSource,
    Qualification,
    ScoreRecord,
    WebhookEvent,
)
from app.schemas.lead_schemas import (
    FollowUpRequest,
    HandoverActionRequest,
    HandoverCreateRequest,
    InstagramWebhookPayload,
    OptOutRequest,
    QualifyOverrideRequest,
    WebhookProcessResponse,
    WebsiteWebhookPayload,
)
from app.scoring.engine import score_lead
from app.services.audit_service import new_trace_id, record_audit
from app.services.crm_service import apply_opt_out, serialize_lead_summary
from app.services.error_queue_service import retry_error_item
from app.services.handover_service import (
    assign_handoff_owner,
    close_handoff,
    create_handoff,
    mark_handoff_reviewed,
)
from app.services.ingestion import (
    ingest_instagram_webhook,
    ingest_website_webhook,
    run_qualification_and_scoring_for_lead,
)
from app.services.status_manager import transition_lead_status

router = APIRouter()


def _get_lead_or_404(db: Session, lead_id: str) -> Lead:
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail=f"Lead '{lead_id}' not found")
    return lead


# ---------------------------------------------------------------------------
# Health & Settings
# ---------------------------------------------------------------------------

@router.get("/health", tags=["System"])
def health_check(db: Session = Depends(get_db)):
    settings = get_settings()
    telemetry = get_runtime_telemetry()
    db_ok = True
    gemini_total = 0
    fallback_total = 0
    last_qual = None
    try:
        db.query(func.count(Lead.id)).scalar()
        gemini_total = (
            db.query(func.count(Qualification.id))
            .filter(Qualification.extraction_method == "llm_gemini")
            .scalar()
            or 0
        )
        fallback_total = (
            db.query(func.count(Qualification.id))
            .filter(Qualification.extraction_method == "deterministic_fallback")
            .scalar()
            or 0
        )
        last_qual = db.query(Qualification).order_by(Qualification.created_at.desc()).first()
    except Exception:
        db_ok = False

    if not settings.llm_configured:
        runtime_status = "deterministic_fallback_only"
    elif telemetry["last_provider_outcome"] == "gemini_success":
        runtime_status = "gemini_active_verified"
    elif telemetry["last_provider_outcome"] == "gemini_failed_fallback_used":
        runtime_status = "gemini_degraded_using_fallback"
    elif last_qual and last_qual.extraction_method == "llm_gemini":
        runtime_status = "gemini_configured_verified_in_db"
    else:
        runtime_status = "gemini_configured_unverified"

    return {
        "status": "healthy" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "llm_configured": settings.llm_configured,
        "runtime_status": runtime_status,
        "extraction_mode": "gemini_llm_with_fallback" if settings.llm_configured else "deterministic_fallback",
        "model": settings.GEMINI_MODEL if settings.llm_configured else "deterministic_rules_v2",
        "active_prompt_version": settings.ACTIVE_PROMPT_VERSION,
        "telemetry": telemetry,
        "historical_counts": {
            "gemini_qualifications": gemini_total,
            "fallback_qualifications": fallback_total,
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/settings", tags=["System"])
def get_safe_settings(db: Session = Depends(get_db)):
    settings = get_settings()
    telemetry = get_runtime_telemetry()
    gemini_total = (
        db.query(func.count(Qualification.id))
        .filter(Qualification.extraction_method == "llm_gemini")
        .scalar()
        or 0
    )
    fallback_total = (
        db.query(func.count(Qualification.id))
        .filter(Qualification.extraction_method == "deterministic_fallback")
        .scalar()
        or 0
    )
    return {
        "app_name": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "llm_configured": settings.llm_configured,
        "llm_provider": "Google Gemini (with Deterministic Fallback)" if settings.llm_configured else "Deterministic Fallback (No API Key)",
        "llm_model": settings.GEMINI_MODEL,
        "llm_timeout_seconds": settings.LLM_TIMEOUT_SECONDS,
        "llm_max_retries": settings.LLM_MAX_RETRIES,
        "llm_retry_base_delay_seconds": settings.LLM_RETRY_BASE_DELAY_SECONDS,
        "active_prompt_version": settings.ACTIVE_PROMPT_VERSION,
        "max_followups_per_lead": settings.MAX_FOLLOWUPS_PER_LEAD,
        "min_followup_interval_minutes": settings.MIN_FOLLOWUP_INTERVAL_MINUTES,
        "followup_retry_limit": settings.FOLLOWUP_RETRY_LIMIT,
        "confidence_handover_threshold": settings.CONFIDENCE_HANDOVER_THRESHOLD,
        "database_connected": True,
        "total_audit_logs": db.query(func.count(AuditLog.id)).scalar() or 0,
        "runtime_telemetry": telemetry,
        "historical_counts": {
            "gemini_qualifications": gemini_total,
            "fallback_qualifications": fallback_total,
        },
        "integration_modes": {
            "gemini_ai_qualification": "live_api_when_configured_with_fallback" if settings.llm_configured else "deterministic_fallback",
            "sqlite_crm": "live_persistent",
            "instagram_webhook": "simulated_payload_adapter",
            "website_webhook": "simulated_or_rest_payload_adapter",
            "email_and_meeting_booking": "simulated_and_logged",
        },
    }


# ---------------------------------------------------------------------------
# Webhooks (Capture -> Normalize -> Qualify -> Store -> Score -> Act)
# ---------------------------------------------------------------------------

@router.post("/webhooks/instagram", response_model=WebhookProcessResponse, tags=["Webhooks"])
def webhook_instagram(
    payload: InstagramWebhookPayload,
    simulate_failure: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    return ingest_instagram_webhook(db, payload, simulate_followup_failure=simulate_failure)


@router.post("/webhooks/website", response_model=WebhookProcessResponse, tags=["Webhooks"])
def webhook_website(
    payload: WebsiteWebhookPayload,
    simulate_failure: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    return ingest_website_webhook(db, payload, simulate_followup_failure=simulate_failure)


@router.get("/webhooks/events", tags=["Automation"])
def list_webhook_events(limit: int = Query(default=50, le=200), db: Session = Depends(get_db)):
    events = db.query(WebhookEvent).order_by(WebhookEvent.received_at.desc()).limit(limit).all()
    return {
        "items": [
            {
                "id": ev.id,
                "event_id": ev.event_id,
                "source": ev.source,
                "status": ev.status,
                "lead_id": ev.lead_id,
                "error_message": ev.error_message,
                "received_at": ev.received_at.isoformat() if ev.received_at else None,
                "processed_at": ev.processed_at.isoformat() if ev.processed_at else None,
            }
            for ev in events
        ]
    }


@router.get("/followups", tags=["Automation"])
def list_followups(limit: int = Query(default=50, le=200), db: Session = Depends(get_db)):
    rows = db.query(FollowUpAction).order_by(FollowUpAction.created_at.desc()).limit(limit).all()
    return {
        "items": [
            {
                "id": f.id,
                "lead_id": f.lead_id,
                "action_type": f.action_type,
                "channel": f.channel,
                "recipient_masked": f.recipient_masked,
                "subject": f.subject,
                "message_body": f.message_body,
                "meeting_offer": f.meeting_offer,
                "delivery_status": f.delivery_status,
                "retry_count": f.retry_count,
                "error_message": f.error_message,
                "sent_at": f.sent_at.isoformat() if f.sent_at else None,
                "created_at": f.created_at.isoformat() if f.created_at else None,
            }
            for f in rows
        ]
    }


# ---------------------------------------------------------------------------
# Leads CRUD & Workflow Actions
# ---------------------------------------------------------------------------

@router.get("/leads", tags=["Leads"])
def list_leads(
    search: Optional[str] = None,
    category: Optional[str] = None,
    source: Optional[str] = None,
    lead_status: Optional[str] = Query(default=None, alias="status"),
    sort_by: str = Query(default="created_at", pattern="^(created_at|updated_at|score)$"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    db: Session = Depends(get_db),
):
    query = db.query(Lead)
    if category:
        query = query.filter(Lead.category == category)
    if source:
        query = query.filter(Lead.primary_source == source)
    if lead_status:
        query = query.filter(Lead.status == lead_status)
    if search:
        term = f"%{search.strip()}%"
        query = query.filter(
            (Lead.name.ilike(term))
            | (Lead.email.ilike(term))
            | (Lead.company.ilike(term))
            | (Lead.service_required.ilike(term))
            | (Lead.original_message.ilike(term))
        )

    order_col = getattr(Lead, sort_by)
    query = query.order_by(order_col.asc() if sort_dir == "asc" else order_col.desc())
    leads = query.all()
    return {"total": len(leads), "items": [serialize_lead_summary(lead) for lead in leads]}


@router.get("/leads/{lead_id}", tags=["Leads"])
def get_lead_detail(lead_id: str, db: Session = Depends(get_db)):
    lead = _get_lead_or_404(db, lead_id)
    latest_qual = (
        db.query(Qualification)
        .filter(Qualification.lead_id == lead.id)
        .order_by(Qualification.created_at.desc())
        .first()
    )
    latest_score = (
        db.query(ScoreRecord)
        .filter(ScoreRecord.lead_id == lead.id)
        .order_by(ScoreRecord.created_at.desc())
        .first()
    )
    sources = (
        db.query(LeadSource)
        .filter(LeadSource.lead_id == lead.id)
        .order_by(LeadSource.created_at.asc())
        .all()
    )
    activities = (
        db.query(Activity)
        .filter(Activity.lead_id == lead.id)
        .order_by(Activity.created_at.desc())
        .all()
    )
    followups = (
        db.query(FollowUpAction)
        .filter(FollowUpAction.lead_id == lead.id)
        .order_by(FollowUpAction.created_at.desc())
        .all()
    )
    handoffs = (
        db.query(HumanHandoff)
        .filter(HumanHandoff.lead_id == lead.id)
        .order_by(HumanHandoff.created_at.desc())
        .all()
    )
    latest_score_audit = (
        db.query(AuditLog)
        .filter(AuditLog.lead_id == lead.id, AuditLog.component == "scoring_engine", AuditLog.action == "lead_scored")
        .order_by(AuditLog.created_at.desc())
        .first()
    )
    latest_qual_audit = (
        db.query(AuditLog)
        .filter(AuditLog.lead_id == lead.id, AuditLog.component == "qualification_agent", AuditLog.action == "lead_qualified")
        .order_by(AuditLog.created_at.desc())
        .first()
    )

    score_details = latest_score_audit.details if latest_score_audit and isinstance(latest_score_audit.details, dict) else {}
    qual_details = latest_qual_audit.details if latest_qual_audit and isinstance(latest_qual_audit.details, dict) else {}
    ext_data = latest_qual.extracted_data if latest_qual and isinstance(latest_qual.extracted_data, dict) else {}

    detail = serialize_lead_summary(lead)
    detail.update(
        {
            "original_message": lead.original_message,
            "business_problem": lead.business_problem,
            "contact_preference": lead.contact_preference,
            "budget_readiness_status": ext_data.get("budget_readiness_status", "not_specified"),
            "purchase_readiness_confirmed": bool(ext_data.get("purchase_readiness_confirmed", False)),
            "supporting_evidence": ext_data.get("supporting_evidence", []),
            "missing_information": lead.missing_information or [],
            "clarifying_questions": lead.clarifying_questions or [],
            "unanswered_questions": lead.unanswered_questions or [],
            "clarification_history": lead.clarification_history or [],
            "opt_out_at": lead.opt_out_at.isoformat() if lead.opt_out_at else None,
            "last_followup_at": lead.last_followup_at.isoformat() if lead.last_followup_at else None,
            "latest_qualification": {
                "id": latest_qual.id,
                "extraction_method": latest_qual.extraction_method,
                "qualification_status": qual_details.get(
                    "qualification_status",
                    "gemini_success" if latest_qual.extraction_method == "llm_gemini" else "deterministic_fallback_used",
                ),
                "gemini_attempted": qual_details.get("gemini_attempted", latest_qual.extraction_method == "llm_gemini"),
                "attempt_count": qual_details.get("attempt_count", 1),
                "error_category": qual_details.get("error_category"),
                "model_name": latest_qual.model_name,
                "prompt_version": latest_qual.prompt_version,
                "extracted_data": latest_qual.extracted_data,
                "sensitive_indicators": latest_qual.sensitive_indicators,
                "opt_out_indicators": latest_qual.opt_out_indicators,
                "repair_applied": latest_qual.repair_applied,
                "validation_errors": latest_qual.validation_errors,
                "latency_ms": latest_qual.latency_ms,
                "created_at": latest_qual.created_at.isoformat(),
            }
            if latest_qual
            else None,
            "score_breakdown": latest_score.breakdown if latest_score else None,
            "category_evidence": score_details.get("category_evidence", {}),
            "missing_evidence": score_details.get("missing_evidence", []),
            "contradictions": score_details.get("contradictions", []),
            "recommended_next_action": score_details.get("recommended_next_action", ""),
            "sources": [
                {
                    "id": s.id,
                    "source": s.source,
                    "channel_type": s.channel_type,
                    "event_id": s.event_id,
                    "sender_id": s.sender_id,
                    "username": s.username,
                    "created_at": s.created_at.isoformat(),
                }
                for s in sources
            ],
            "follow_ups": [
                {
                    "id": f.id,
                    "action_type": f.action_type,
                    "channel": f.channel,
                    "recipient_masked": f.recipient_masked,
                    "subject": f.subject,
                    "message_body": f.message_body,
                    "meeting_offer": f.meeting_offer,
                    "delivery_status": f.delivery_status,
                    "retry_count": f.retry_count,
                    "error_message": f.error_message,
                    "sent_at": f.sent_at.isoformat() if f.sent_at else None,
                    "created_at": f.created_at.isoformat(),
                }
                for f in followups
            ],
            "handoffs": [
                {
                    "id": h.id,
                    "reason": h.reason,
                    "risk_flags": h.risk_flags,
                    "priority": h.priority,
                    "status": h.status,
                    "assigned_owner": h.assigned_owner,
                    "resolution_notes": h.resolution_notes,
                    "created_at": h.created_at.isoformat(),
                }
                for h in handoffs
            ],
            "activities": [
                {
                    "id": a.id,
                    "activity_type": a.activity_type,
                    "actor": a.actor,
                    "description": a.description,
                    "from_status": a.from_status,
                    "to_status": a.to_status,
                    "metadata": a.metadata_json,
                    "created_at": a.created_at.isoformat(),
                }
                for a in activities
            ],
        }
    )
    return detail


@router.post("/leads/{lead_id}/qualify", tags=["Leads"])
def qualify_existing_lead(
    lead_id: str,
    body: Optional[QualifyOverrideRequest] = None,
    db: Session = Depends(get_db),
):
    lead = _get_lead_or_404(db, lead_id)
    qual_result, score_result = run_qualification_and_scoring_for_lead(
        db, lead, prompt_version=body.prompt_version if body else None
    )
    if lead.status == "New":
        transition_lead_status(db, lead, "Qualifying", actor="api", reason="Manual qualification executed")
    db.commit()
    return {
        "lead_id": lead.id,
        "extraction_method": qual_result.extraction_method,
        "qualification_status": qual_result.qualification_status,
        "gemini_attempted": qual_result.gemini_attempted,
        "error_category": qual_result.error_category,
        "prompt_version": qual_result.prompt_version,
        "qualification": qual_result.extraction.model_dump(mode="json"),
        "score": score_result.model_dump(mode="json"),
    }


@router.post("/leads/{lead_id}/score", tags=["Leads"])
def score_existing_lead(lead_id: str, db: Session = Depends(get_db)):
    lead = _get_lead_or_404(db, lead_id)
    _, score_result = run_qualification_and_scoring_for_lead(db, lead)
    if lead.status in ("New", "Qualifying") and not lead.opt_out and not score_result.requires_human_review:
        transition_lead_status(db, lead, "Scored", actor="api", reason="Manual scoring executed")
    db.commit()
    return {"lead_id": lead.id, "score_result": score_result.model_dump(mode="json")}


@router.post("/leads/{lead_id}/follow-up", tags=["Leads"])
def trigger_lead_followup(
    lead_id: str,
    body: Optional[FollowUpRequest] = None,
    db: Session = Depends(get_db),
):
    lead = _get_lead_or_404(db, lead_id)
    req = body or FollowUpRequest()
    try:
        action = trigger_followup(
            db,
            lead,
            action_type_override=req.action_type,
            idempotency_key=f"manual:{lead.id}:{int(datetime.now(timezone.utc).timestamp() * 1000)}",
            simulate_failure=req.simulate_failure,
            actor="operator_api",
        )
        db.commit()
        return {
            "id": action.id,
            "lead_id": lead.id,
            "action_type": action.action_type,
            "delivery_status": action.delivery_status,
            "retry_count": action.retry_count,
            "subject": action.subject,
            "message_body": action.message_body,
        }
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/leads/{lead_id}/opt-out", tags=["Leads"])
def opt_out_lead(
    lead_id: str,
    body: Optional[OptOutRequest] = None,
    db: Session = Depends(get_db),
):
    lead = _get_lead_or_404(db, lead_id)
    reason = body.reason if body and body.reason else "Manual opt-out recorded via API"
    apply_opt_out(db, lead, reason=reason, actor="operator_api")
    db.commit()
    return {"lead_id": lead.id, "status": lead.status, "opt_out": lead.opt_out}


@router.post("/leads/{lead_id}/handover", tags=["Leads"])
def create_lead_handover(
    lead_id: str,
    body: HandoverCreateRequest,
    db: Session = Depends(get_db),
):
    lead = _get_lead_or_404(db, lead_id)
    handoff = create_handoff(
        db,
        lead,
        reason=body.reason,
        assigned_owner=body.assigned_owner,
        priority=body.priority,
        actor="operator_api",
    )
    db.commit()
    return {
        "id": handoff.id,
        "lead_id": handoff.lead_id,
        "status": handoff.status,
        "priority": handoff.priority,
        "assigned_owner": handoff.assigned_owner,
        "reason": handoff.reason,
    }


# ---------------------------------------------------------------------------
# Human Handover Center
# ---------------------------------------------------------------------------

@router.get("/handover", tags=["Handover"])
def list_handovers(status_filter: Optional[str] = Query(default=None, alias="status"), db: Session = Depends(get_db)):
    q = db.query(HumanHandoff).order_by(HumanHandoff.created_at.desc())
    if status_filter:
        q = q.filter(HumanHandoff.status == status_filter)
    rows = q.all()
    items = []
    for h in rows:
        lead = h.lead
        items.append(
            {
                "id": h.id,
                "lead_id": h.lead_id,
                "reason": h.reason,
                "risk_flags": h.risk_flags or [],
                "priority": h.priority,
                "status": h.status,
                "assigned_owner": h.assigned_owner,
                "resolution_notes": h.resolution_notes,
                "created_at": h.created_at.isoformat(),
                "reviewed_at": h.reviewed_at.isoformat() if h.reviewed_at else None,
                "closed_at": h.closed_at.isoformat() if h.closed_at else None,
                "lead": serialize_lead_summary(lead) if lead else None,
            }
        )
    return {"total": len(items), "items": items}


@router.post("/handover/{handoff_id}/assign", tags=["Handover"])
def assign_handover(handoff_id: str, body: HandoverActionRequest, db: Session = Depends(get_db)):
    handoff = db.query(HumanHandoff).filter(HumanHandoff.id == handoff_id).first()
    if not handoff:
        raise HTTPException(status_code=404, detail="Handover record not found")
    if not body.assigned_owner:
        raise HTTPException(status_code=400, detail="assigned_owner is required")
    assign_handoff_owner(db, handoff, body.assigned_owner)
    db.commit()
    return {"id": handoff.id, "status": handoff.status, "assigned_owner": handoff.assigned_owner}


@router.post("/handover/{handoff_id}/review", tags=["Handover"])
def review_handover(handoff_id: str, body: Optional[HandoverActionRequest] = None, db: Session = Depends(get_db)):
    handoff = db.query(HumanHandoff).filter(HumanHandoff.id == handoff_id).first()
    if not handoff:
        raise HTTPException(status_code=404, detail="Handover record not found")
    mark_handoff_reviewed(
        db,
        handoff,
        notes=body.resolution_notes if body else None,
        owner=body.assigned_owner if body else None,
    )
    db.commit()
    return {"id": handoff.id, "status": handoff.status, "assigned_owner": handoff.assigned_owner}


@router.post("/handover/{handoff_id}/close", tags=["Handover"])
def close_handover_case(handoff_id: str, body: Optional[HandoverActionRequest] = None, db: Session = Depends(get_db)):
    handoff = db.query(HumanHandoff).filter(HumanHandoff.id == handoff_id).first()
    if not handoff:
        raise HTTPException(status_code=404, detail="Handover record not found")
    close_handoff(db, handoff, notes=body.resolution_notes if body else None)
    db.commit()
    return {"id": handoff.id, "status": handoff.status, "lead_status": handoff.lead.status if handoff.lead else None}


# ---------------------------------------------------------------------------
# Activities, Errors, Analytics & Evaluation
# ---------------------------------------------------------------------------

@router.get("/activities", tags=["Audit & Activity"])
def list_activities(limit: int = Query(default=40, le=200), db: Session = Depends(get_db)):
    rows = db.query(Activity).order_by(Activity.created_at.desc()).limit(limit).all()
    return {
        "items": [
            {
                "id": a.id,
                "lead_id": a.lead_id,
                "activity_type": a.activity_type,
                "actor": a.actor,
                "description": a.description,
                "from_status": a.from_status,
                "to_status": a.to_status,
                "metadata": a.metadata_json,
                "created_at": a.created_at.isoformat(),
            }
            for a in rows
        ]
    }


@router.get("/errors", tags=["Reliability"])
def list_errors(db: Session = Depends(get_db)):
    rows = db.query(ErrorQueueItem).order_by(ErrorQueueItem.created_at.desc()).all()
    return {
        "total": len(rows),
        "items": [
            {
                "id": e.id,
                "event_id": e.event_id,
                "lead_id": e.lead_id,
                "stage": e.stage,
                "error_type": e.error_type,
                "error_message": e.error_message,
                "retry_count": e.retry_count,
                "max_retries": e.max_retries,
                "status": e.status,
                "created_at": e.created_at.isoformat(),
                "last_retry_at": e.last_retry_at.isoformat() if e.last_retry_at else None,
                "resolved_at": e.resolved_at.isoformat() if e.resolved_at else None,
            }
            for e in rows
        ],
    }


@router.post("/errors/{error_id}/retry", tags=["Reliability"])
def retry_queued_error(error_id: str, db: Session = Depends(get_db)):
    item = db.query(ErrorQueueItem).filter(ErrorQueueItem.id == error_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Error queue item not found")

    def _retry_handler(err_item: ErrorQueueItem) -> bool:
        if err_item.stage == "followup" and err_item.lead_id:
            lead = db.query(Lead).filter(Lead.id == err_item.lead_id).first()
            if lead and not lead.opt_out:
                fu = trigger_followup(
                    db,
                    lead,
                    idempotency_key=f"retry:{err_item.id}:{err_item.retry_count}",
                    bypass_interval_check=True,
                    actor="error_retry_worker",
                )
                return fu.delivery_status == "sent"
        return True

    updated = retry_error_item(db, item, handler=_retry_handler)
    record_audit(
        db,
        trace_id=new_trace_id(),
        component="error_queue",
        action="error_retried",
        summary=f"Retried error {updated.id}: status={updated.status}",
        lead_id=updated.lead_id,
        event_id=updated.event_id,
    )
    db.commit()
    return {"id": updated.id, "status": updated.status, "retry_count": updated.retry_count}


@router.get("/analytics", tags=["Analytics"])
def get_analytics(db: Session = Depends(get_db)):
    leads = db.query(Lead).all()
    total_leads = len(leads)
    hot_leads = sum(1 for l in leads if l.category == "Hot")
    warm_leads = sum(1 for l in leads if l.category == "Warm")
    cold_leads = sum(1 for l in leads if l.category == "Cold")
    pending_qualification = sum(1 for l in leads if l.status == "Qualifying")
    opted_out_leads = sum(1 for l in leads if l.opt_out or l.status == "Opted-out")

    human_handovers = (
        db.query(func.count(HumanHandoff.id))
        .filter(HumanHandoff.status.in_(["pending", "in_review"]))
        .scalar()
        or 0
    )
    followups_sent = (
        db.query(func.count(FollowUpAction.id))
        .filter(FollowUpAction.delivery_status == "sent")
        .scalar()
        or 0
    )
    failed_actions = (
        db.query(func.count(ErrorQueueItem.id))
        .filter(ErrorQueueItem.status.in_(["pending", "retrying", "dead_letter"]))
        .scalar()
        or 0
    )

    instagram_count = sum(1 for l in leads if l.primary_source == "instagram")
    website_count = sum(1 for l in leads if l.primary_source == "website")
    avg_score = round(sum(l.score for l in leads if l.score is not None) / max(1, sum(1 for l in leads if l.score is not None)), 1)
    avg_confidence = round(sum(l.confidence for l in leads if l.confidence is not None) / max(1, sum(1 for l in leads if l.confidence is not None)), 2)

    recent_activities = db.query(Activity).order_by(Activity.created_at.desc()).limit(12).all()
    gemini_total = (
        db.query(func.count(Qualification.id))
        .filter(Qualification.extraction_method == "llm_gemini")
        .scalar()
        or 0
    )
    fallback_total = (
        db.query(func.count(Qualification.id))
        .filter(Qualification.extraction_method == "deterministic_fallback")
        .scalar()
        or 0
    )
    telemetry = get_runtime_telemetry()

    return {
        "kpis": {
            "total_leads": total_leads,
            "hot_leads": hot_leads,
            "warm_leads": warm_leads,
            "cold_leads": cold_leads,
            "pending_qualification": pending_qualification,
            "human_handovers": human_handovers,
            "followups_sent": followups_sent,
            "failed_actions": failed_actions,
            "opted_out_leads": opted_out_leads,
            "avg_score": avg_score,
            "avg_confidence": avg_confidence,
        },
        "extraction_stats": {
            "gemini_qualifications": gemini_total,
            "fallback_qualifications": fallback_total,
            "telemetry": telemetry,
        },
        "category_distribution": [
            {"name": "Hot", "count": hot_leads},
            {"name": "Warm", "count": warm_leads},
            {"name": "Cold", "count": cold_leads},
        ],
        "source_distribution": [
            {"name": "Instagram", "count": instagram_count},
            {"name": "Website", "count": website_count},
        ],
        "recent_activities": [
            {
                "id": a.id,
                "lead_id": a.lead_id,
                "activity_type": a.activity_type,
                "actor": a.actor,
                "description": a.description,
                "created_at": a.created_at.isoformat(),
            }
            for a in recent_activities
        ],
    }


@router.get("/evaluation/results", tags=["Evaluation"])
def get_evaluation_results():
    """Return actual evaluation artifacts generated by `python -m evaluation.run_evaluation`."""
    # Support both evaluation/ and evaluation/results/ paths
    eval_root = EVALUATION_DIR
    metrics_path = _find_eval_file(eval_root, "metrics.json")
    results_path = _find_eval_file(eval_root, "results.json")
    comparison_path = _find_eval_file(eval_root, "prompt_comparison.csv")
    report_path = _find_eval_file(eval_root, "evaluation_report.md")
    failure_path = _find_eval_file(eval_root, "failure_analysis.md")

    if not metrics_path or not results_path:
        return {
            "available": False,
            "message": "Evaluation has not been executed yet. Run `python -m evaluation.run_evaluation`.",
        }

    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    results = json.loads(results_path.read_text(encoding="utf-8"))

    comparison_rows = []
    if comparison_path and comparison_path.exists():
        with comparison_path.open("r", encoding="utf-8") as fh:
            comparison_rows = list(csv.DictReader(fh))

    return {
        "available": True,
        "metrics": metrics,
        "results": results,
        "prompt_comparison": comparison_rows,
        "report_markdown": report_path.read_text(encoding="utf-8") if report_path else "",
        "failure_analysis_markdown": failure_path.read_text(encoding="utf-8") if failure_path else "",
    }


def _find_eval_file(eval_root: Path, filename: str) -> Optional[Path]:
    direct = eval_root / filename
    if direct.exists():
        return direct
    nested = eval_root / "results" / filename
    if nested.exists():
        return nested
    return None
