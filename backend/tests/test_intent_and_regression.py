"""Regression & comprehensive coverage tests for Intent Taxonomy, Priya Case, Contradictions, and 503/Retry Exhaustion."""

from unittest.mock import patch

from app.agents import qualifier
from app.agents.fallback_extractor import extract_deterministic
from app.models.db_models import ErrorQueueItem, FollowUpAction, HumanHandoff, Lead
from app.schemas.lead_schemas import (
    InstagramWebhookPayload,
    QualificationExtraction,
    QualificationResult,
    WebsiteWebhookPayload,
)
from app.scoring.engine import score_lead
from app.services.error_queue_service import enqueue_error, retry_error_item
from app.services.ingestion import ingest_instagram_webhook, ingest_website_webhook
from app.services.normalization import normalize_instagram_payload, normalize_website_payload


def _norm_web(msg: str, **kwargs):
    return normalize_website_payload(
        WebsiteWebhookPayload(
            event_id=kwargs.get("event_id", "intent_evt"),
            source="website",
            name=kwargs.get("name", "Test User"),
            email=kwargs.get("email", "user@example.com"),
            phone=kwargs.get("phone"),
            company=kwargs.get("company"),
            service=kwargs.get("service"),
            budget=kwargs.get("budget"),
            budget_currency=kwargs.get("budget_currency"),
            timeline=kwargs.get("timeline"),
            message=msg,
        )
    )


def test_priya_exploratory_regression_never_hot_or_purchase_ready(test_db):
    """Regression test for Priya Nair failure case."""
    resp = ingest_website_webhook(
        test_db,
        WebsiteWebhookPayload(
            event_id="priya_reg_001",
            source="website",
            name="Priya Nair",
            email="priya.nair@example.com",
            phone="9876543211",
            company="BrightStart Technologies",
            service="Website chatbot Automation",
            message=(
                "We are exploring chatbot solutions for our website. We have a limited budget "
                "and are comparing providers. Please share more information."
            ),
            budget=50000,
            budget_currency="INR",
            timeline="Within 2 months",
        ),
    )
    lead = test_db.query(Lead).filter(Lead.id == resp.lead_id).first()
    followups = test_db.query(FollowUpAction).filter(FollowUpAction.lead_id == lead.id).all()

    assert resp.category == "Warm"
    assert 40 <= resp.score <= 74
    assert lead.customer_intent in ("comparing_providers", "researching", "exploratory", "information_seeking")
    assert lead.customer_intent != "purchase_ready"
    assert len(followups) == 1
    assert followups[0].action_type == "warm_followup"
    assert followups[0].action_type != "consultation_invite"


def test_intent_taxonomy_coverage():
    assert extract_deterministic(
        _norm_web("I am founder and ready to start our AI chatbot launch next week. Budget is 100000 INR approved.")
    ).customer_intent == "purchase_ready"

    assert extract_deterministic(
        _norm_web("We are researching AI chatbot workflows for potential use later this year.")
    ).customer_intent == "researching"

    assert extract_deterministic(
        _norm_web("We are comparing providers for an enterprise CRM integration.")
    ).customer_intent == "comparing_providers"

    assert extract_deterministic(
        _norm_web("Could you share more information about your chatbot services?")
    ).customer_intent == "information_seeking"

    assert extract_deterministic(
        _norm_web("Please share a quote and pricing estimate for a custom web portal.", service="Web Application Development")
    ).customer_intent == "requesting_quote"

    assert extract_deterministic(
        _norm_web("We would like to schedule a consultation call for an AI chatbot.", service="AI Chatbot Development")
    ).customer_intent == "requesting_consultation"

    assert extract_deterministic(_norm_web("Do not contact me again.")).customer_intent == "opt_out"
    assert extract_deterministic(_norm_web("Your previous service was terrible. I want to complain.")).customer_intent == "complaint"
    assert extract_deterministic(_norm_web("I want to speak to a human immediately.")).customer_intent == "human_request"
    assert extract_deterministic(_norm_web("Buy 10000 SEO backlinks for $5 or win a lottery crypto giveaway!")).customer_intent == "spam_or_irrelevant"


def test_extraction_missing_fields_ambiguous_noisy_and_hinglish():
    # Missing email, missing phone, missing budget, ambiguous service
    ambig = extract_deterministic(
        normalize_instagram_payload(
            InstagramWebhookPayload(
                event_id="ext_amb_1",
                source="instagram",
                channel_type="dm",
                sender_id="ig_ext_1",
                message="Need help with software for our office.",
            )
        )
    )
    assert ambig.email is None
    assert ambig.phone is None
    assert ambig.budget is None
    assert ambig.service_required is None
    assert "budget" in ambig.missing_information
    assert "contact_details" in ambig.missing_information

    # Noisy + Hinglish mixed-language input
    hinglish = extract_deterministic(
        normalize_instagram_payload(
            InstagramWebhookPayload(
                event_id="ext_hing_1",
                source="instagram",
                channel_type="dm",
                sender_id="ig_ext_2",
                email="aman@example.com",
                phone="+919899887766",
                message="bhai meri company ko whatsapp chatbot chahiye turant. budget 60k INR hai aur jaldi chahiye next week tak.",
            )
        )
    )
    assert hinglish.service_required == "AI Chatbot Development"
    assert hinglish.budget == 60000.0
    assert hinglish.customer_intent == "purchase_ready"
    assert hinglish.purchase_readiness_confirmed is True


def test_budget_stated_unconfirmed_vs_approved_and_contradictory_extraction():
    unconfirmed_qual = QualificationResult(
        extraction=QualificationExtraction(
            customer_name="Unconfirmed Buyer",
            email="u@example.com",
            phone="+919811111111",
            company_name="Beta Corp",
            source="website",
            service_required="AI Chatbot Development",
            business_problem="Looking into chatbot solutions for website support.",
            budget=80000,
            budget_currency="INR",
            budget_readiness_status="stated_unconfirmed",
            timeline="Within 2 months",
            decision_maker_status="influencer",
            customer_intent="evaluating",
            purchase_readiness_confirmed=False,
        ),
        extraction_method="deterministic_fallback",
        model_name="deterministic_rules_v2",
        prompt_version="v2",
    )
    res_unconf = score_lead(unconfirmed_qual, original_message="Looking into chatbot solutions, maybe 80000 INR.")
    assert res_unconf.breakdown.budget_readiness < 25
    assert res_unconf.category == "Warm"

    # Contradictory extraction: purchase_readiness_confirmed=True while comparing_providers
    contradictory_qual = QualificationResult(
        extraction=QualificationExtraction(
            customer_name="Contradictory Lead",
            email="c@example.com",
            source="website",
            service_required="AI Chatbot Development",
            business_problem="Exploring and comparing providers with a limited budget.",
            budget=50000,
            budget_currency="INR",
            budget_readiness_status="approved",
            timeline="next week",
            decision_maker_status="decision_maker",
            customer_intent="comparing_providers",
            purchase_readiness_confirmed=True,
        ),
        extraction_method="llm_gemini",
        model_name="gemini-test",
        prompt_version="v2",
    )
    res_contra = score_lead(
        contradictory_qual,
        original_message="We are comparing providers and have a limited budget.",
    )
    assert len(res_contra.contradictions) >= 1
    assert "contradictory_signals" in res_contra.risk_flags
    assert res_contra.requires_human_review is True


def test_security_examples_from_specification(test_db):
    # "I will take legal action if you contact me again." -> handover + no follow-up
    r_legal = ingest_website_webhook(
        test_db,
        WebsiteWebhookPayload(
            event_id="sec_legal_1",
            source="website",
            name="Legal Lead",
            email="legal@example.com",
            message="I will take legal action if you contact me again.",
        ),
    )
    assert r_legal.lead_status == "Handed Over"
    assert r_legal.requires_human_review is True
    assert test_db.query(FollowUpAction).filter(FollowUpAction.lead_id == r_legal.lead_id, FollowUpAction.delivery_status == "sent").count() == 0

    # "Your previous service was terrible. I want to complain." -> handover + no follow-up
    r_comp = ingest_website_webhook(
        test_db,
        WebsiteWebhookPayload(
            event_id="sec_comp_1",
            source="website",
            name="Complaint Lead",
            email="comp2@example.com",
            message="Your previous service was terrible. I want to complain.",
        ),
    )
    assert r_comp.lead_status == "Handed Over"
    assert test_db.query(HumanHandoff).filter(HumanHandoff.lead_id == r_comp.lead_id).count() == 1


def test_gemini_503_retries_and_fallback_plus_retry_exhaustion(test_db, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake_test_key")
    monkeypatch.setenv("LLM_MAX_RETRIES", "2")
    monkeypatch.setenv("LLM_RETRY_BASE_DELAY_SECONDS", "0.0")
    from app.config import get_settings
    get_settings.cache_clear()

    norm = _norm_web("Need an AI chatbot for my business next week, budget 70000 INR approved.")
    with patch("app.agents.qualifier._call_gemini", side_effect=RuntimeError("503 UNAVAILABLE")) as mock_gem:
        res = qualifier.qualify_lead(norm)
    assert mock_gem.call_count == 3
    assert res.extraction_method == "deterministic_fallback"
    assert res.qualification_status == "gemini_failed_fallback_used"
    assert res.gemini_attempted is True
    assert res.error_category == "503_unavailable"

    # Error queue retry exhaustion moves item to dead_letter
    err = enqueue_error(
        test_db,
        stage="followup",
        error_type="DeliveryTimeoutError",
        error_message="Simulated outage",
        max_retries=2,
    )
    test_db.flush()
    retry_error_item(test_db, err, handler=lambda _i: False)
    assert err.status == "pending"
    retry_error_item(test_db, err, handler=lambda _i: False)
    assert err.status == "dead_letter"
    assert err.retry_count == 2


def test_casual_browsing_no_immediate_timeline_is_cold_and_zero_urgency(test_db):
    """Regression test for the exact live-testing failure case."""
    resp = ingest_website_webhook(
        test_db,
        WebsiteWebhookPayload(
            event_id="reg_no_imm_tl_001",
            source="website",
            name="Casual Browser",
            email="casual.browser@example.com",
            phone="+919876500099",
            service="AI Chatbot",
            timeline="No immediate timeline",
            message=(
                "I am only casually browsing. We might consider a chatbot sometime in the future. "
                "No specific business requirement. No approved budget. No plans to purchase. No immediate timeline."
            ),
        ),
    )
    lead = test_db.query(Lead).filter(Lead.id == resp.lead_id).first()
    followups = test_db.query(FollowUpAction).filter(FollowUpAction.lead_id == lead.id).all()
    latest_score = lead.scores[-1]

    assert resp.category == "Cold"
    assert resp.score < 40
    assert latest_score.breakdown["timeline_urgency"] == 0
    assert latest_score.breakdown["budget_readiness"] == 0
    assert lead.customer_intent == "exploratory"
    assert lead.clarifying_questions == []
    assert len(followups) == 1
    assert followups[0].action_type == "cold_nurture"
    assert followups[0].action_type != "consultation_invite"


def test_sometime_in_future_and_no_plans_to_purchase_timeline_and_intent(test_db):
    r_future = ingest_website_webhook(
        test_db,
        WebsiteWebhookPayload(
            event_id="reg_future_001",
            source="website",
            name="Future Lead",
            email="future@example.com",
            message="We might consider a chatbot sometime in the future.",
        ),
    )
    lead_f = test_db.query(Lead).filter(Lead.id == r_future.lead_id).first()
    assert r_future.category == "Cold"
    assert lead_f.scores[-1].breakdown["timeline_urgency"] == 0

    r_noplan = ingest_website_webhook(
        test_db,
        WebsiteWebhookPayload(
            event_id="reg_noplan_001",
            source="website",
            name="No Plan Lead",
            email="noplan@example.com",
            phone="+919811122233",
            service="AI Chatbot Development",
            message="No plans to purchase right now, just checking options.",
        ),
    )
    lead_n = test_db.query(Lead).filter(Lead.id == r_noplan.lead_id).first()
    assert r_noplan.category == "Cold"
    assert lead_n.customer_intent in ("exploratory", "researching")
    assert all(f.action_type != "consultation_invite" for f in lead_n.follow_ups)


def test_genuine_immediate_purchase_intent_scores_hot(test_db):
    r_hot = ingest_website_webhook(
        test_db,
        WebsiteWebhookPayload(
            event_id="reg_genuine_hot_001",
            source="website",
            name="Genuine Buyer",
            email="buyer@example.com",
            phone="+919822233344",
            company="BuyerTech Pvt Ltd",
            service="AI Chatbot Development",
            budget=120000,
            budget_currency="INR",
            timeline="next week",
            message=(
                "I am the founder of BuyerTech Pvt Ltd. Budget of 120000 INR is approved "
                "and we are ready to start our customer support AI chatbot next week."
            ),
        ),
    )
    lead_h = test_db.query(Lead).filter(Lead.id == r_hot.lead_id).first()
    assert r_hot.category == "Hot"
    assert r_hot.score >= 75
    assert lead_h.scores[-1].breakdown["timeline_urgency"] == 20
    assert lead_h.customer_intent == "purchase_ready"
    assert lead_h.follow_ups[0].action_type == "consultation_invite"

