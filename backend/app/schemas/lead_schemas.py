"""Strict Pydantic schemas for ingestion, normalization, qualification, scoring, and API responses."""

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


VALID_STATUSES = (
    "New",
    "Qualifying",
    "Scored",
    "Follow-up Sent",
    "Handed Over",
    "Closed",
    "Opted-out",
)


# ---------------------------------------------------------------------------
# 1. Raw Webhook Input Schemas
# ---------------------------------------------------------------------------

class InstagramWebhookPayload(BaseModel):
    """Supports Instagram DM, comment, and lead-form payloads (with optional missing username)."""

    model_config = ConfigDict(extra="allow")

    event_id: str = Field(..., min_length=1, max_length=128)
    source: Literal["instagram"] = "instagram"
    channel_type: Literal["dm", "comment", "lead_form"] = "dm"
    sender_id: Optional[str] = Field(default=None, max_length=128)
    username: Optional[str] = Field(default=None, max_length=128)
    name: Optional[str] = Field(default=None, max_length=200)
    email: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=64)
    company: Optional[str] = Field(default=None, max_length=255)
    message: Optional[str] = Field(default="")
    comment_text: Optional[str] = Field(default=None)
    form_fields: Optional[dict[str, Any]] = Field(default=None)
    timestamp: Optional[str] = None

    @field_validator("event_id")
    @classmethod
    def strip_event_id(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("event_id must not be blank")
        return cleaned


class WebsiteWebhookPayload(BaseModel):
    """Website enquiry form payload."""

    model_config = ConfigDict(extra="allow")

    event_id: str = Field(..., min_length=1, max_length=128)
    source: Literal["website"] = "website"
    name: Optional[str] = Field(default=None, max_length=200)
    email: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=64)
    company: Optional[str] = Field(default=None, max_length=255)
    location: Optional[str] = Field(default=None, max_length=255)
    service: Optional[str] = Field(default=None, max_length=255)
    message: str = Field(..., min_length=1)
    budget: Optional[float | str] = None
    budget_currency: Optional[str] = Field(default=None, max_length=16)
    timeline: Optional[str] = Field(default=None, max_length=255)
    timestamp: Optional[str] = None

    @field_validator("event_id", "message")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("field must not be blank")
        return cleaned


# ---------------------------------------------------------------------------
# 2. Canonical Normalized Lead Schema
# ---------------------------------------------------------------------------

class NormalizedLeadInput(BaseModel):
    """Canonical representation produced by the Payload Normalization Service."""

    model_config = ConfigDict(extra="forbid")

    event_id: str
    source: Literal["instagram", "website"]
    channel_type: str = "message"
    sender_id: Optional[str] = None
    username: Optional[str] = None
    name: Optional[str] = None
    email: Optional[str] = None
    email_normalized: Optional[str] = None
    phone: Optional[str] = None
    phone_normalized: Optional[str] = None
    company: Optional[str] = None
    location: Optional[str] = None
    service_hint: Optional[str] = None
    budget_hint: Optional[float] = None
    budget_currency_hint: Optional[str] = None
    timeline_hint: Optional[str] = None
    original_message: str
    received_at: datetime
    raw_payload: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# 3. AI Qualification Output Schema (Strict)
# ---------------------------------------------------------------------------

DecisionMakerType = Literal["decision_maker", "influencer", "researcher", "unknown"]
ContactPrefType = Optional[Literal["email", "phone", "whatsapp", "instagram_dm", "meeting"]]
BudgetReadinessType = Literal[
    "approved",
    "stated_unconfirmed",
    "limited_or_unconfirmed",
    "not_specified",
]
IntentType = Literal[
    "purchase_ready",
    "researching",
    "exploratory",
    "comparing_providers",
    "information_seeking",
    "requesting_quote",
    "requesting_consultation",
    "evaluating",
    "support_or_complaint",
    "complaint",
    "legal_threat",
    "human_request",
    "opt_out",
    "spam_or_irrelevant",
    "unknown",
]


class QualificationExtraction(BaseModel):
    """Strict schema validated against every LLM response and deterministic fallback."""

    model_config = ConfigDict(extra="forbid")

    customer_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    company_name: Optional[str] = None
    location: Optional[str] = None
    source: Literal["instagram", "website"]
    service_required: Optional[str] = None
    business_problem: Optional[str] = None
    budget: Optional[float] = Field(default=None, ge=0)
    budget_currency: Optional[str] = None
    budget_readiness_status: BudgetReadinessType = "not_specified"
    timeline: Optional[str] = None
    decision_maker_status: DecisionMakerType = "unknown"
    contact_preference: ContactPrefType = None
    customer_intent: IntentType = "unknown"
    purchase_readiness_confirmed: bool = False
    supporting_evidence: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    clarifying_questions: list[str] = Field(default_factory=list, max_length=2)
    sensitive_case_indicators: list[str] = Field(default_factory=list)
    opt_out_indicators: list[str] = Field(default_factory=list)


QualificationStatusType = Literal[
    "gemini_success",
    "gemini_failed_fallback_used",
    "deterministic_fallback_used",
    "qualification_failed_human_review",
]


class QualificationResult(BaseModel):
    """Qualification output enriched with truthful execution provenance & repair telemetry."""

    extraction: QualificationExtraction
    extraction_method: Literal["llm_gemini", "deterministic_fallback"]
    qualification_status: QualificationStatusType = "deterministic_fallback_used"
    gemini_attempted: bool = False
    attempt_count: int = 0
    error_category: Optional[str] = None
    model_name: str
    prompt_version: str
    repair_applied: bool = False
    validation_errors: list[str] = Field(default_factory=list)
    latency_ms: float = 0.0


# ---------------------------------------------------------------------------
# 4. Deterministic Scoring & Guardrail Output Schemas
# ---------------------------------------------------------------------------

class ScoreBreakdown(BaseModel):
    requirement_clarity: int = Field(ge=0, le=25)
    budget_readiness: int = Field(ge=0, le=25)
    timeline_urgency: int = Field(ge=0, le=20)
    decision_authority: int = Field(ge=0, le=15)
    engagement_contact: int = Field(ge=0, le=15)


class LeadScoreResult(BaseModel):
    """Mandatory scored-lead schema enriched with explainable per-category evidence."""

    score: int = Field(ge=0, le=100)
    category: Literal["Hot", "Warm", "Cold"]
    reason: str
    confidence: float = Field(ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)
    requires_human_review: bool = False
    breakdown: ScoreBreakdown
    category_evidence: dict[str, list[str]] = Field(default_factory=dict)
    missing_evidence: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    recommended_next_action: str = ""


# ---------------------------------------------------------------------------
# 5. API Request / Response Schemas
# ---------------------------------------------------------------------------

class FollowUpRequest(BaseModel):
    action_type: Optional[Literal["consultation_invite", "warm_followup", "clarification_question", "cold_nurture"]] = None
    simulate_failure: bool = False


class HandoverCreateRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)
    assigned_owner: Optional[str] = Field(default=None, max_length=128)
    priority: Literal["high", "medium", "normal"] = "high"


class HandoverActionRequest(BaseModel):
    assigned_owner: Optional[str] = Field(default=None, max_length=128)
    resolution_notes: Optional[str] = Field(default=None, max_length=1000)


class OptOutRequest(BaseModel):
    reason: Optional[str] = Field(default="Customer requested opt-out", max_length=500)


class QualifyOverrideRequest(BaseModel):
    prompt_version: Optional[Literal["v1", "v2"]] = None


class WebhookProcessResponse(BaseModel):
    status: str
    duplicate_event: bool = False
    merged_into_existing_lead: bool = False
    lead_id: Optional[str] = None
    category: Optional[str] = None
    score: Optional[int] = None
    confidence: Optional[float] = None
    lead_status: Optional[str] = None
    customer_intent: Optional[str] = None
    extraction_method: Optional[str] = None
    qualification_status: Optional[str] = None
    action_taken: Optional[str] = None
    requires_human_review: bool = False
    simulated: bool = True
    message: str
