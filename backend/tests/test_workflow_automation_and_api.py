"""Tests for status transitions, follow-up limits, retry/error queue, audit PII masking, and API endpoints."""

import pytest

from app.automation.followup_engine import trigger_followup
from app.models.db_models import AuditLog, ErrorQueueItem, Lead
from app.schemas.lead_schemas import WebsiteWebhookPayload
from app.services.error_queue_service import retry_error_item
from app.services.ingestion import ingest_website_webhook
from app.services.status_manager import InvalidStatusTransitionError, transition_lead_status


def test_valid_and_invalid_status_transitions(test_db):
    res = ingest_website_webhook(
        test_db,
        WebsiteWebhookPayload(
            event_id="st_1",
            source="website",
            name="Status Tester",
            email="status@example.com",
            message="STOP. Do not contact me.",
        ),
    )
    lead = test_db.query(Lead).filter(Lead.id == res.lead_id).first()
    assert lead.status == "Opted-out"

    # Opted-out -> Follow-up Sent must be rejected
    with pytest.raises(InvalidStatusTransitionError):
        transition_lead_status(test_db, lead, "Follow-up Sent")


def test_followup_limit_and_retry_error_queue(test_db):
    res = ingest_website_webhook(
        test_db,
        WebsiteWebhookPayload(
            event_id="fu_lim_1",
            source="website",
            name="Limit Tester",
            email="limit.tester@example.com",
            phone="+919800000001",
            service="AI Chatbot Development",
            message="Founder needing chatbot, budget 90000 INR, next week.",
            budget=90000,
            timeline="next week",
        ),
    )
    lead = test_db.query(Lead).filter(Lead.id == res.lead_id).first()
    assert lead.followup_count == 1

    # 2nd and 3rd follow-ups allowed when interval bypassed in test
    trigger_followup(test_db, lead, idempotency_key="k2", bypass_interval_check=True)
    trigger_followup(test_db, lead, idempotency_key="k3", bypass_interval_check=True)
    assert lead.followup_count == 3

    # 4th follow-up must fail max limit check
    with pytest.raises(ValueError, match="limit reached"):
        trigger_followup(test_db, lead, idempotency_key="k4", bypass_interval_check=True)


def test_followup_failure_queues_error_and_retries(test_db):
    res = ingest_website_webhook(
        test_db,
        WebsiteWebhookPayload(
            event_id="err_q_1",
            source="website",
            name="Error Queue User",
            email="errq@example.com",
            phone="+919800000002",
            service="AI Chatbot Development",
            message="Owner needing chatbot, budget 90000 INR, next week.",
            budget=90000,
            timeline="next week",
        ),
        simulate_followup_failure=True,
    )
    err_item = test_db.query(ErrorQueueItem).filter(ErrorQueueItem.lead_id == res.lead_id).first()
    assert err_item is not None
    assert err_item.status == "pending"

    retry_error_item(test_db, err_item, handler=lambda _item: True)
    assert err_item.status == "resolved"
    assert err_item.retry_count == 1


def test_audit_logs_mask_pii(test_db):
    ingest_website_webhook(
        test_db,
        WebsiteWebhookPayload(
            event_id="pii_1",
            source="website",
            name="PII Person",
            email="secret.person@example.com",
            phone="+919876543210",
            message="Contact me at secret.person@example.com or +919876543210 for AI automation.",
        ),
    )
    logs = test_db.query(AuditLog).all()
    assert len(logs) >= 1
    for log in logs:
        assert "secret.person@example.com" not in log.masked_summary
        assert "9876543210" not in log.masked_summary


def test_opt_out_lead_never_receives_followup_even_after_retry(test_db):
    res = ingest_website_webhook(
        test_db,
        WebsiteWebhookPayload(
            event_id="opt_retry_1",
            source="website",
            name="Opt Out Retry",
            email="optretry@example.com",
            message="Do not contact me again.",
        ),
    )
    lead = test_db.query(Lead).filter(Lead.id == res.lead_id).first()
    assert lead.opt_out is True

    # Attempt manual follow-up trigger after opt-out -> suppressed, never sent
    fu = trigger_followup(test_db, lead, idempotency_key="post_optout_retry", bypass_interval_check=True)
    assert fu.delivery_status == "suppressed"
    assert lead.followup_count == 0


def test_api_endpoints_end_to_end(api_client):
    health = api_client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"
    assert "runtime_status" in health.json()

    wh = api_client.post(
        "/webhooks/website",
        json={
            "event_id": "api_evt_1",
            "source": "website",
            "name": "API Lead",
            "email": "api.lead@example.com",
            "phone": "+919812345678",
            "company": "API Co",
            "service": "AI Chatbot Development",
            "message": "Founder of API Co, budget is 100000 INR approved, ready to start chatbot next week.",
            "budget": 100000,
            "timeline": "next week",
        },
    )
    assert wh.status_code == 200
    assert wh.json()["simulated"] is True
    lead_id = wh.json()["lead_id"]

    leads = api_client.get("/leads")
    assert leads.status_code == 200
    assert leads.json()["total"] == 1

    detail = api_client.get(f"/leads/{lead_id}")
    assert detail.status_code == 200
    assert detail.json()["category"] == "Hot"
    assert "category_evidence" in detail.json()
    assert "recommended_next_action" in detail.json()

    analytics = api_client.get("/analytics")
    assert analytics.status_code == 200
    assert analytics.json()["kpis"]["hot_leads"] == 1
