"""Module I: Action and Follow-up Engine with limits, opt-out suppression, retries, and error queue."""

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.agents.prompt_loader import load_followup_templates
from app.config import get_settings
from app.models.db_models import FollowUpAction, Lead
from app.services.audit_service import new_trace_id, record_activity, record_audit
from app.services.error_queue_service import enqueue_error
from app.services.status_manager import transition_lead_status
from app.utils.masking import mask_email, mask_phone


def _render_template(template_str: str, variables: dict[str, str]) -> str:
    rendered = template_str
    for key, val in variables.items():
        rendered = rendered.replace(f"{{{{{key}}}}}", val)
    return rendered


def _determine_action_type(lead: Lead, override: Optional[str] = None) -> str:
    if override:
        return override
    exploratory_intents = {"researching", "exploratory", "comparing_providers", "information_seeking"}
    if lead.category == "Warm" and lead.customer_intent in exploratory_intents:
        return "warm_followup"
    if lead.status == "Qualifying" and lead.unanswered_questions:
        return "clarification_question"
    if lead.category == "Hot":
        return "consultation_invite"
    if lead.category == "Warm":
        return "warm_followup"
    return "cold_nurture"


def _build_recipient_and_channel(lead: Lead) -> tuple[str, str]:
    if lead.email:
        return "email", mask_email(lead.email) or "***"
    if lead.phone:
        return "whatsapp_or_sms", mask_phone(lead.phone) or "****"
    if lead.primary_source == "instagram":
        return "instagram_dm", f"ig:{lead.id}"
    return "crm_note", "unlisted"


def _already_asked_questions(lead: Lead) -> set[str]:
    asked = set()
    for entry in (lead.clarification_history or []):
        if isinstance(entry, dict):
            for q in entry.get("questions", []):
                asked.add(q.strip().lower())
    return asked


def trigger_followup(
    db: Session,
    lead: Lead,
    *,
    action_type_override: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    simulate_failure: bool = False,
    bypass_interval_check: bool = False,
    actor: str = "automation_engine",
    trace_id: Optional[str] = None,
) -> FollowUpAction:
    """
    Execute score/status-based follow-up action under strict deterministic guardrails:
    - Suppress if opted out or handed over / sensitive
    - Enforce max 3 automated messages per lead
    - Enforce minimum follow-up interval
    - Prevent duplicate actions via idempotency key
    - Never repeat already-asked clarification questions
    - Retry failed simulated delivery and enqueue into error_queue on failure
    """
    settings = get_settings()
    trace = trace_id or new_trace_id()
    templates_doc = load_followup_templates()
    templates = templates_doc["templates"]

    action_type = _determine_action_type(lead, action_type_override)
    channel, recipient_masked = _build_recipient_and_channel(lead)
    idem_key = idempotency_key or f"{lead.id}:{action_type}:{lead.followup_count + 1}"

    # Duplicate-action prevention via idempotency key
    existing = db.query(FollowUpAction).filter(FollowUpAction.idempotency_key == idem_key).first()
    if existing:
        record_audit(
            db,
            trace_id=trace,
            component="followup_engine",
            action="duplicate_action_prevented",
            summary=f"Duplicate follow-up prevented via idempotency_key={idem_key}",
            lead_id=lead.id,
        )
        return existing

    # Guardrail 1: Opt-out or sensitive handover suppression
    if lead.opt_out or lead.status == "Opted-out":
        suppressed = FollowUpAction(
            lead_id=lead.id,
            action_type=action_type,
            channel=channel,
            recipient_masked=recipient_masked,
            subject="Suppressed — Opted Out",
            message_body="Automated outreach suppressed because customer opted out.",
            delivery_status="suppressed",
            idempotency_key=f"{idem_key}:suppressed:{datetime.now(timezone.utc).timestamp()}",
        )
        db.add(suppressed)
        record_audit(
            db,
            trace_id=trace,
            component="followup_engine",
            action="followup_suppressed_opt_out",
            summary="Follow-up suppressed due to customer opt-out",
            lead_id=lead.id,
        )
        return suppressed

    if lead.status == "Handed Over":
        suppressed = FollowUpAction(
            lead_id=lead.id,
            action_type=action_type,
            channel=channel,
            recipient_masked=recipient_masked,
            subject="Suppressed — Human Handover Active",
            message_body="Automated promotional outreach suppressed during active human handover.",
            delivery_status="suppressed",
            idempotency_key=f"{idem_key}:handover:{datetime.now(timezone.utc).timestamp()}",
        )
        db.add(suppressed)
        return suppressed

    # Guardrail 2: Max automated messages per lead
    if lead.followup_count >= settings.MAX_FOLLOWUPS_PER_LEAD:
        raise ValueError(
            f"Automated follow-up limit reached ({lead.followup_count}/{settings.MAX_FOLLOWUPS_PER_LEAD})."
        )

    # Guardrail 3: Minimum follow-up interval
    if not bypass_interval_check and lead.last_followup_at is not None:
        last_at = lead.last_followup_at
        if last_at.tzinfo is None:
            last_at = last_at.replace(tzinfo=timezone.utc)
        min_delta = timedelta(minutes=settings.MIN_FOLLOWUP_INTERVAL_MINUTES)
        if datetime.now(timezone.utc) - last_at < min_delta:
            raise ValueError(
                f"Minimum follow-up interval ({settings.MIN_FOLLOWUP_INTERVAL_MINUTES} min) not elapsed."
            )

    # Guardrail 4: Avoid repeating already asked clarification questions
    questions = list(lead.unanswered_questions or lead.clarifying_questions or [])
    already_asked = _already_asked_questions(lead)
    fresh_questions = [q for q in questions if q.strip().lower() not in already_asked]
    if action_type == "clarification_question" and not fresh_questions and questions:
        # Do not repeatedly ask the exact same question
        fresh_questions = []
        action_type = "warm_followup" if lead.category == "Warm" else "cold_nurture"

    questions_block = (
        "\n".join(f"- {q}" for q in fresh_questions)
        if fresh_questions
        else "- Your target project scope, estimated budget range, and preferred timeline."
    )

    tpl = templates[action_type]
    variables = {
        "customer_name": lead.name or "there",
        "service_required": lead.service_required or "technology solution",
        "service_clause": f" in {lead.service_required}" if lead.service_required else "",
        "company_clause": f" for {lead.company}" if lead.company else "",
        "timeline_label": lead.timeline or "your preferred schedule",
        "meeting_platform": "Google Meet / Microsoft Teams",
        "questions_block": questions_block,
    }
    subject = _render_template(tpl["subject"], variables)
    body = _render_template(tpl["body"], variables)
    meeting_offer = tpl.get("meeting_workflow") if action_type == "consultation_invite" else None

    action = FollowUpAction(
        lead_id=lead.id,
        action_type=action_type,
        channel=channel,
        recipient_masked=recipient_masked,
        subject=subject,
        message_body=body,
        meeting_offer=meeting_offer,
        delivery_status="pending",
        retry_count=0,
        idempotency_key=idem_key,
        scheduled_at=datetime.now(timezone.utc),
    )
    db.add(action)

    # Simulate delivery with retry loop
    delivered = False
    max_attempts = settings.FOLLOWUP_RETRY_LIMIT
    for attempt in range(1, max_attempts + 1):
        if simulate_failure:
            action.retry_count = attempt
            action.error_message = f"Simulated delivery gateway timeout (attempt {attempt}/{max_attempts})"
        else:
            delivered = True
            break

    if delivered:
        now = datetime.now(timezone.utc)
        action.delivery_status = "sent"
        action.sent_at = now
        lead.followup_count += 1
        lead.last_followup_at = now

        if fresh_questions:
            lead.clarification_attempts += 1
            history = list(lead.clarification_history or [])
            history.append({"attempt": lead.clarification_attempts, "questions": fresh_questions, "sent_at": now.isoformat()})
            lead.clarification_history = history

        if lead.status in ("Scored", "Qualifying", "Follow-up Sent"):
            transition_lead_status(
                db,
                lead,
                "Follow-up Sent",
                actor=actor,
                reason=f"Delivered {action_type} via {channel}",
                trace_id=trace,
            )

        record_activity(
            db,
            lead_id=lead.id,
            activity_type="followup_sent",
            actor=actor,
            description=f"[SIMULATED] Sent '{action_type}' via {channel} to {recipient_masked}",
            metadata={
                "simulated": True,
                "action_type": action_type,
                "channel": channel,
                "meeting_offer": bool(meeting_offer),
            },
        )
        record_audit(
            db,
            trace_id=trace,
            component="followup_engine",
            action="followup_delivered",
            summary=f"[SIMULATED] Delivered {action_type} for lead {lead.id} via {channel}",
            lead_id=lead.id,
            details={"simulated": True, "action_type": action_type, "channel": channel},
        )
    else:
        action.delivery_status = "failed"
        enqueue_error(
            db,
            stage="followup",
            error_type="DeliveryTimeoutError",
            error_message=action.error_message or "Follow-up delivery failed after retries",
            payload={"lead_id": lead.id, "action_type": action_type, "idempotency_key": idem_key},
            lead_id=lead.id,
            max_retries=settings.FOLLOWUP_RETRY_LIMIT,
            trace_id=trace,
        )
        record_activity(
            db,
            lead_id=lead.id,
            activity_type="followup_failed",
            actor=actor,
            description=f"Failed to deliver '{action_type}' after {max_attempts} retries; queued in error queue.",
        )

    return action
