"""Tests for AI qualification, malformed JSON repair, retries, and deterministic fallback."""

import json
from unittest.mock import patch

from app.agents import qualifier
from app.agents.schema_repair import validate_and_repair_extraction
from app.schemas.lead_schemas import WebsiteWebhookPayload
from app.services.normalization import normalize_website_payload


def test_malformed_llm_json_repair_and_reject_invented_fields():
    malformed = """Here is the extraction:
    ```json
    {
      "customer_name": "Riya",
      "email": "riya@example.com",
      "source": "website",
      "service_required": "AI Chatbot Development",
      "budget": "50000",
      "decision_maker_status": "boss",
      "customer_intent": "purchase_ready",
      "clarifying_questions": ["Q1?", "Q2?", "Q3?"],
      "invented_score_override": 999,
    }
    ```"""
    ext, repaired, errors = validate_and_repair_extraction(malformed, fallback_source="website")
    assert repaired is True
    assert ext.budget == 50000.0
    assert ext.decision_maker_status == "unknown"
    assert len(ext.clarifying_questions) == 2
    assert any("invented" in e.lower() for e in errors)


def test_llm_retry_and_fallback_on_failure(monkeypatch):
    payload = WebsiteWebhookPayload(
        event_id="llm_fb_1",
        source="website",
        name="Fallback User",
        email="fb@example.com",
        message="I am the owner needing an AI chatbot with 60000 INR budget next week.",
    )
    norm = normalize_website_payload(payload)

    # Simulate configured key where Gemini raises timeouts -> must fallback cleanly
    monkeypatch.setenv("GEMINI_API_KEY", "fake_test_key_for_mock")
    from app.config import get_settings
    get_settings.cache_clear()

    try:
        with patch("app.agents.qualifier._call_gemini", side_effect=TimeoutError("Simulated timeout")):
            res = qualifier.qualify_lead(norm)
        assert res.extraction_method == "deterministic_fallback"
        assert res.extraction.service_required == "AI Chatbot Development"
        assert res.extraction.budget == 60000.0
        assert len(res.validation_errors) >= 1
    finally:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        get_settings.cache_clear()


def test_llm_malformed_then_valid_retry(monkeypatch):
    payload = WebsiteWebhookPayload(
        event_id="llm_retry_1",
        source="website",
        name="Retry User",
        email="retry@example.com",
        message="Need workflow automation in 15 days.",
    )
    norm = normalize_website_payload(payload)

    valid_json = json.dumps({
        "customer_name": "Retry User",
        "email": "retry@example.com",
        "phone": None,
        "company_name": None,
        "location": None,
        "source": "website",
        "service_required": "AI Workflow Automation",
        "business_problem": "Need workflow automation",
        "budget": None,
        "budget_currency": None,
        "timeline": "15 days",
        "decision_maker_status": "unknown",
        "contact_preference": "email",
        "customer_intent": "evaluating",
        "missing_information": ["budget"],
        "clarifying_questions": ["What is your estimated budget?"],
        "sensitive_case_indicators": [],
        "opt_out_indicators": [],
    })

    monkeypatch.setenv("GEMINI_API_KEY", "fake_test_key_for_mock")
    from app.config import get_settings
    get_settings.cache_clear()

    try:
        with patch("app.agents.qualifier._call_gemini", side_effect=["NOT JSON AT ALL", valid_json]) as mock_call:
            res = qualifier.qualify_lead(norm)
        assert mock_call.call_count == 2
        assert res.extraction_method == "llm_gemini"
        assert res.extraction.service_required == "AI Workflow Automation"
    finally:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        get_settings.cache_clear()
