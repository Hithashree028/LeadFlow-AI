"""Module J: Human Handover Service."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.models.db_models import HumanHandoff, Lead
from app.services.audit_service import new_trace_id, record_activity, record_audit
from app.services.status_manager import transition_lead_status


def create_handoff(
    db: Session,
    lead: Lead,
    *,
    reason: str,
    risk_flags: Optional[list[str]] = None,
    priority: str = "high",
    assigned_owner: Optional[str] = None,
    actor: str = "guardrail_engine",
    trace_id: Optional[str] = None,
) -> HumanHandoff:
    """Create or update an active HumanHandoff record and transition lead to 'Handed Over'."""
    existing_pending = (
        db.query(HumanHandoff)
        .filter(HumanHandoff.lead_id == lead.id, HumanHandoff.status.in_(["pending", "in_review"]))
        .first()
    )
    if existing_pending:
        merged_flags = list(dict.fromkeys((existing_pending.risk_flags or []) + (risk_flags or [])))
        existing_pending.risk_flags = merged_flags
        if reason and reason not in existing_pending.reason:
            existing_pending.reason = f"{existing_pending.reason}; {reason}"
        if assigned_owner and not existing_pending.assigned_owner:
            existing_pending.assigned_owner = assigned_owner
            lead.assigned_owner = assigned_owner
        return existing_pending

    handoff = HumanHandoff(
        lead_id=lead.id,
        reason=reason,
        risk_flags=risk_flags or list(lead.risk_flags or []),
        priority=priority,
        status="pending",
        assigned_owner=assigned_owner,
    )
    db.add(handoff)
    lead.requires_human_review = True
    if assigned_owner:
        lead.assigned_owner = assigned_owner

    if lead.status != "Opted-out":
        transition_lead_status(
            db,
            lead,
            "Handed Over",
            actor=actor,
            reason=reason,
            trace_id=trace_id,
        )

    record_activity(
        db,
        lead_id=lead.id,
        activity_type="human_handover_created",
        actor=actor,
        description=f"Escalated to Human Handover ({priority}): {reason}",
        metadata={"risk_flags": handoff.risk_flags, "priority": priority},
    )
    record_audit(
        db,
        trace_id=trace_id or new_trace_id(),
        component="human_handover",
        action="handoff_created",
        summary=f"Handover created for lead {lead.id}: {reason}",
        lead_id=lead.id,
        actor=actor,
        details={"priority": priority, "risk_flags": handoff.risk_flags},
    )
    return handoff


def assign_handoff_owner(
    db: Session, handoff: HumanHandoff, owner: str, actor: str = "operator"
) -> HumanHandoff:
    handoff.assigned_owner = owner.strip()
    if handoff.status == "pending":
        handoff.status = "in_review"
        handoff.reviewed_at = datetime.now(timezone.utc)
    if handoff.lead:
        handoff.lead.assigned_owner = handoff.assigned_owner
    record_activity(
        db,
        lead_id=handoff.lead_id,
        activity_type="handoff_assigned",
        actor=actor,
        description=f"Handover assigned to {handoff.assigned_owner}",
    )
    return handoff


def mark_handoff_reviewed(
    db: Session,
    handoff: HumanHandoff,
    *,
    notes: Optional[str] = None,
    owner: Optional[str] = None,
    actor: str = "operator",
) -> HumanHandoff:
    if owner:
        handoff.assigned_owner = owner.strip()
        if handoff.lead:
            handoff.lead.assigned_owner = handoff.assigned_owner
    handoff.status = "in_review"
    handoff.reviewed_at = datetime.now(timezone.utc)
    if notes:
        handoff.resolution_notes = notes
    record_activity(
        db,
        lead_id=handoff.lead_id,
        activity_type="handoff_reviewed",
        actor=actor,
        description=f"Handover marked as reviewed. {notes or ''}".strip(),
    )
    return handoff


def close_handoff(
    db: Session,
    handoff: HumanHandoff,
    *,
    notes: Optional[str] = None,
    actor: str = "operator",
) -> HumanHandoff:
    now = datetime.now(timezone.utc)
    handoff.status = "closed"
    handoff.closed_at = now
    if not handoff.reviewed_at:
        handoff.reviewed_at = now
    if notes:
        handoff.resolution_notes = notes
    if handoff.lead:
        handoff.lead.requires_human_review = False
        if handoff.lead.status == "Handed Over":
            transition_lead_status(
                db,
                handoff.lead,
                "Closed",
                actor=actor,
                reason=notes or "Handover resolved and closed",
            )
    record_activity(
        db,
        lead_id=handoff.lead_id,
        activity_type="handoff_closed",
        actor=actor,
        description=f"Handover case closed. {notes or ''}".strip(),
    )
    return handoff
