"""Deterministic Lead Status State Machine (LLM never directly updates statuses)."""

from sqlalchemy.orm import Session

from app.models.db_models import Lead
from app.schemas.lead_schemas import VALID_STATUSES
from app.services.audit_service import new_trace_id, record_activity, record_audit

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "New": {"Qualifying", "Scored", "Handed Over", "Opted-out", "Closed"},
    "Qualifying": {"Qualifying", "Scored", "Follow-up Sent", "Handed Over", "Opted-out", "Closed"},
    "Scored": {"Qualifying", "Scored", "Follow-up Sent", "Handed Over", "Opted-out", "Closed"},
    "Follow-up Sent": {"Qualifying", "Scored", "Follow-up Sent", "Handed Over", "Opted-out", "Closed"},
    "Handed Over": {"Qualifying", "Scored", "Handed Over", "Closed", "Opted-out"},
    "Closed": {"Qualifying", "Closed", "Opted-out"},
    "Opted-out": {"Opted-out"},  # Terminal unless explicit compliance override
}


class InvalidStatusTransitionError(ValueError):
    """Raised when an invalid workflow status transition is attempted."""


def transition_lead_status(
    db: Session,
    lead: Lead,
    target_status: str,
    *,
    actor: str = "system",
    reason: str = "",
    trace_id: str | None = None,
) -> Lead:
    """Validate and apply a status transition, recording both activity and audit logs."""
    if target_status not in VALID_STATUSES:
        raise InvalidStatusTransitionError(f"Unsupported lead status: '{target_status}'")

    current = lead.status or "New"
    allowed = ALLOWED_TRANSITIONS.get(current, set())
    if target_status not in allowed:
        raise InvalidStatusTransitionError(
            f"Transition from '{current}' to '{target_status}' is not permitted."
        )

    if current == target_status:
        return lead

    lead.status = target_status
    desc = f"Status transitioned from '{current}' to '{target_status}'"
    if reason:
        desc += f" ({reason})"

    record_activity(
        db,
        lead_id=lead.id,
        activity_type="status_transition",
        actor=actor,
        description=desc,
        from_status=current,
        to_status=target_status,
    )
    record_audit(
        db,
        trace_id=trace_id or new_trace_id(),
        component="status_manager",
        action="status_transition",
        summary=desc,
        lead_id=lead.id,
        actor=actor,
        details={"from_status": current, "to_status": target_status},
    )
    return lead
