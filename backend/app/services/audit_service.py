"""Module L: Audit Logging Service — persistent immutable trail with PII masking."""

import uuid
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.db_models import Activity, AuditLog
from app.utils.logger import get_logger
from app.utils.masking import mask_pii_in_text

logger = get_logger("leadflow.audit")


def new_trace_id() -> str:
    return f"tr_{uuid.uuid4().hex[:12]}"


def _sanitize_dict(data: dict[str, Any]) -> dict[str, Any]:
    sanitized: dict[str, Any] = {}
    for k, v in data.items():
        if isinstance(v, str):
            sanitized[k] = mask_pii_in_text(v)
        elif isinstance(v, dict):
            sanitized[k] = _sanitize_dict(v)
        elif isinstance(v, list):
            sanitized[k] = [mask_pii_in_text(x) if isinstance(x, str) else x for x in v]
        else:
            sanitized[k] = v
    return sanitized


def record_audit(
    db: Session,
    *,
    trace_id: str,
    component: str,
    action: str,
    summary: str,
    lead_id: Optional[str] = None,
    event_id: Optional[str] = None,
    actor: str = "system",
    model_name: Optional[str] = None,
    prompt_version: Optional[str] = None,
    extraction_method: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
) -> AuditLog:
    """Persist a structured audit log entry and emit a masked application log."""
    masked_summary = mask_pii_in_text(summary)
    safe_details = _sanitize_dict(details or {})

    entry = AuditLog(
        trace_id=trace_id,
        lead_id=lead_id,
        event_id=event_id,
        component=component,
        action=action,
        actor=actor,
        model_name=model_name,
        prompt_version=prompt_version,
        extraction_method=extraction_method,
        details=safe_details,
        masked_summary=masked_summary,
    )
    db.add(entry)
    logger.info(
        f"[{component}] {action}: {masked_summary}",
        extra={"extra_data": {"trace_id": trace_id, "lead_id": lead_id, "event_id": event_id}},
    )
    return entry


def record_activity(
    db: Session,
    *,
    lead_id: str,
    activity_type: str,
    description: str,
    actor: str = "system",
    from_status: Optional[str] = None,
    to_status: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> Activity:
    """Record a lead-level CRM activity entry."""
    act = Activity(
        lead_id=lead_id,
        activity_type=activity_type,
        actor=actor,
        description=mask_pii_in_text(description),
        from_status=from_status,
        to_status=to_status,
        metadata_json=_sanitize_dict(metadata or {}),
    )
    db.add(act)
    return act
