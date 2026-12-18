"""Module K: Retry and Error Queue Service."""

from datetime import datetime, timezone
from typing import Any, Callable, Optional

from sqlalchemy.orm import Session

from app.models.db_models import ErrorQueueItem
from app.services.audit_service import new_trace_id, record_audit


def enqueue_error(
    db: Session,
    *,
    stage: str,
    error_type: str,
    error_message: str,
    payload: Optional[dict[str, Any]] = None,
    event_id: Optional[str] = None,
    lead_id: Optional[str] = None,
    max_retries: int = 3,
    trace_id: Optional[str] = None,
) -> ErrorQueueItem:
    """Record a failed stage execution in the persistent error queue (never silently drop)."""
    item = ErrorQueueItem(
        event_id=event_id,
        lead_id=lead_id,
        stage=stage,
        error_type=error_type,
        error_message=error_message[:2000],
        payload=payload or {},
        retry_count=0,
        max_retries=max_retries,
        status="pending",
    )
    db.add(item)
    record_audit(
        db,
        trace_id=trace_id or new_trace_id(),
        component="error_queue",
        action="error_enqueued",
        summary=f"Stage '{stage}' failed ({error_type}): {error_message[:180]}",
        lead_id=lead_id,
        event_id=event_id,
        details={"stage": stage, "error_type": error_type},
    )
    return item


def retry_error_item(
    db: Session,
    item: ErrorQueueItem,
    handler: Optional[Callable[[ErrorQueueItem], bool]] = None,
) -> ErrorQueueItem:
    """Attempt to retry a queued error item, moving to dead_letter when max_retries exceeded."""
    now = datetime.now(timezone.utc)
    if item.status == "resolved":
        return item

    if item.retry_count >= item.max_retries:
        item.status = "dead_letter"
        item.last_retry_at = now
        return item

    item.retry_count += 1
    item.last_retry_at = now
    item.status = "retrying"

    try:
        succeeded = handler(item) if handler else True
        if succeeded:
            item.status = "resolved"
            item.resolved_at = now
        elif item.retry_count >= item.max_retries:
            item.status = "dead_letter"
        else:
            item.status = "pending"
    except Exception as exc:
        item.error_message = f"{item.error_message} | Retry #{item.retry_count}: {exc}"[:2000]
        item.status = "dead_letter" if item.retry_count >= item.max_retries else "pending"

    return item
