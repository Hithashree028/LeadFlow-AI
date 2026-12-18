"""Tests for Instagram/Website ingestion, normalization, deduplication, and webhook idempotency."""

import pytest
from pydantic import ValidationError

from app.models.db_models import FollowUpAction, Lead, LeadSource, WebhookEvent
from app.schemas.lead_schemas import InstagramWebhookPayload, WebsiteWebhookPayload
from app.services.ingestion import ingest_instagram_webhook, ingest_website_webhook
from app.services.normalization import normalize_instagram_payload, normalize_website_payload


def test_instagram_dm_comment_lead_form_and_missing_username(test_db):
    dm = InstagramWebhookPayload(
        event_id="ig_dm_1",
        source="instagram",
        channel_type="dm",
        sender_id="ig_u1",
        username=None,
        message="I need an AI chatbot for my business. Budget is 50000 INR. Need it next week.",
        timestamp="2026-12-16T10:30:00Z",
    )
    resp = ingest_instagram_webhook(test_db, dm)
    assert resp.status == "processed"
    assert resp.lead_id is not None

    comment = InstagramWebhookPayload(
        event_id="ig_cmt_1",
        source="instagram",
        channel_type="comment",
        sender_id="ig_u2",
        username="comment_lead",
        comment_text="Interested in CRM integration for our sales team",
    )
    resp2 = ingest_instagram_webhook(test_db, comment)
    assert resp2.status == "processed"

    lead_form = InstagramWebhookPayload(
        event_id="ig_form_1",
        source="instagram",
        channel_type="lead_form",
        sender_id="ig_u3",
        form_fields={
            "full_name": "Meera Shah",
            "email": "meera.shah@example.com",
            "service": "Web Application Development",
            "budget": "90000 INR",
            "timeline": "next week",
        },
        message="",
    )
    resp3 = ingest_instagram_webhook(test_db, lead_form)
    assert resp3.status == "processed"
    lead3 = test_db.query(Lead).filter(Lead.id == resp3.lead_id).first()
    assert lead3.name == "Meera Shah"
    assert lead3.email_normalized == "meera.shah@example.com"


def test_website_ingestion_and_normalization(test_db):
    payload = WebsiteWebhookPayload(
        event_id="web_001",
        source="website",
        name="Rahul Sharma",
        email="Rahul@Example.com",
        phone="9876543210",
        company="Example Technologies",
        service="AI chatbot development",
        message="Need a chatbot for customer support. Budget is 50000 INR.",
        budget=50000,
        timeline="15 days",
    )
    norm = normalize_website_payload(payload)
    assert norm.email_normalized == "rahul@example.com"
    assert norm.phone_normalized == "+919876543210"
    assert norm.budget_hint == 50000.0

    resp = ingest_website_webhook(test_db, payload)
    assert resp.status == "processed"
    assert resp.category == "Hot"
    assert resp.score >= 75


def test_pydantic_validation_rejects_blank_event_id():
    with pytest.raises(ValidationError):
        WebsiteWebhookPayload(event_id="   ", source="website", message="Hello")


def test_cross_channel_deduplication_preserves_sources(test_db):
    ig_payload = InstagramWebhookPayload(
        event_id="dup_ig_1",
        source="instagram",
        channel_type="dm",
        sender_id="ig_dup_sender",
        username="rahul_biz",
        email="rahul.dup@example.com",
        message="Hi, I run an e-commerce store and want an AI chatbot.",
    )
    res1 = ingest_instagram_webhook(test_db, ig_payload)

    web_payload = WebsiteWebhookPayload(
        event_id="dup_web_2",
        source="website",
        name="Rahul Dup",
        email="RAHUL.DUP@example.com",
        phone="+919876501234",
        company="Dup Tech Pvt Ltd",
        service="AI Chatbot Development",
        message="As the founder, budget is 75000 INR and timeline is next week.",
        budget=75000,
        timeline="next week",
    )
    res2 = ingest_website_webhook(test_db, web_payload)

    assert res2.merged_into_existing_lead is True
    assert res2.lead_id == res1.lead_id
    assert test_db.query(Lead).count() == 1
    sources = test_db.query(LeadSource).filter(LeadSource.lead_id == res1.lead_id).all()
    assert {s.source for s in sources} == {"instagram", "website"}


def test_repeated_webhook_idempotency(test_db):
    payload = WebsiteWebhookPayload(
        event_id="idem_evt_1",
        source="website",
        name="Idempotent User",
        email="idem@example.com",
        service="AI Chatbot Development",
        message="Founder needing AI chatbot, budget is 80000 INR approved, go live next week.",
        budget=80000,
        timeline="next week",
    )
    first = ingest_website_webhook(test_db, payload)
    second = ingest_website_webhook(test_db, payload)

    assert first.duplicate_event is False
    assert second.duplicate_event is True
    assert second.status == "duplicate_ignored"
    assert test_db.query(Lead).count() == 1
    assert test_db.query(WebhookEvent).count() == 1
    # Follow-up sent only once!
    assert test_db.query(FollowUpAction).filter(FollowUpAction.lead_id == first.lead_id).count() == 1


def test_duplicate_website_webhook_with_different_event_id_merges_by_email(test_db):
    first = ingest_website_webhook(
        test_db,
        WebsiteWebhookPayload(
            event_id="web_dup_a",
            source="website",
            name="Same Person",
            email="same.person@example.com",
            message="Exploring chatbot solutions.",
        ),
    )
    second = ingest_website_webhook(
        test_db,
        WebsiteWebhookPayload(
            event_id="web_dup_b",
            source="website",
            name="Same Person",
            email="SAME.PERSON@example.com",
            phone="+919800112233",
            service="AI Chatbot Development",
            budget=90000,
            timeline="next week",
            message="I am the owner and budget is 90000 INR approved, ready to start next week.",
        ),
    )
    assert second.merged_into_existing_lead is True
    assert second.lead_id == first.lead_id
    assert test_db.query(Lead).count() == 1
