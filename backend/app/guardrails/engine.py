"""Module H: Confidence and Risk Guardrail Engine."""

from dataclasses import dataclass, field

from app.schemas.lead_schemas import QualificationExtraction, QualificationResult

ESCALATION_INDICATORS = {
    "legal_threat",
    "complaint",
    "abusive_content",
    "human_request",
}
EXPLORATORY_INTENTS = {
    "researching",
    "exploratory",
    "comparing_providers",
    "information_seeking",
    "spam_or_irrelevant",
    "opt_out",
}


@dataclass
class GuardrailEvaluation:
    risk_flags: list[str]
    requires_human_review: bool
    immediate_handover: bool
    suppress_automation: bool
    handover_reason: str | None = None
    priority: str = "normal"
    contradictions: list[str] = field(default_factory=list)


def detect_contradictions(
    ext: QualificationExtraction,
    original_message: str = "",
) -> list[str]:
    """Detect contradictory extraction signals that warrant human verification."""
    contradictions: list[str] = []
    lower = (original_message or "").lower()

    if ext.purchase_readiness_confirmed and ext.customer_intent in EXPLORATORY_INTENTS:
        contradictions.append(
            f"purchase_readiness_confirmed=true conflicts with customer_intent='{ext.customer_intent}'"
        )

    if ext.budget_readiness_status == "approved" and any(
        kw in lower for kw in ("limited budget", "tight budget", "not sure", "comparing providers", "no budget")
    ):
        contradictions.append(
            "budget_readiness_status='approved' conflicts with exploratory or limited-budget phrasing"
        )

    if ext.budget_readiness_status == "approved" and ext.budget is None:
        contradictions.append("budget_readiness_status='approved' without a stated numeric budget")

    if ext.opt_out_indicators and ext.purchase_readiness_confirmed:
        contradictions.append("opt_out_indicators present alongside purchase_readiness_confirmed=true")

    return contradictions


def evaluate_guardrails(
    *,
    ext: QualificationExtraction,
    qual_result: QualificationResult,
    confidence: float,
    confidence_threshold: float = 0.55,
    original_message: str = "",
) -> GuardrailEvaluation:
    """
    Deterministic guardrail engine enforcing opt-out suppression, sensitive-case escalation,
    prompt-injection isolation, contradiction checks, and low-confidence human review.
    """
    risk_flags: list[str] = list(dict.fromkeys(ext.sensitive_case_indicators))
    immediate_handover = False
    requires_human_review = False
    suppress_automation = False
    reasons: list[str] = []
    priority = "normal"

    # 1. Opt-out enforcement
    if ext.opt_out_indicators or ext.customer_intent == "opt_out":
        if "opt_out_requested" not in risk_flags:
            risk_flags.append("opt_out_requested")
        suppress_automation = True

    # 2. Sensitive cases (complaints, legal threats, abuse, explicit human request)
    intent_escalation_map = {
        "legal_threat": "legal_threat",
        "complaint": "complaint",
        "human_request": "human_request",
        "support_or_complaint": "complaint",
    }
    if ext.customer_intent in intent_escalation_map:
        mapped_flag = intent_escalation_map[ext.customer_intent]
        if mapped_flag not in risk_flags:
            risk_flags.append(mapped_flag)

    triggered_escalations = [flag for flag in risk_flags if flag in ESCALATION_INDICATORS]
    if triggered_escalations:
        immediate_handover = True
        requires_human_review = True
        suppress_automation = True
        priority = "high"
        reasons.append(f"Sensitive escalation indicator(s): {', '.join(triggered_escalations)}")

    # 3. Prompt injection isolation
    if "prompt_injection_attempt" in risk_flags:
        requires_human_review = True
        immediate_handover = True
        suppress_automation = True
        priority = "medium" if priority == "normal" else priority
        reasons.append("Prompt injection attempt detected in customer message")

    # 4. Contradictory critical extraction
    contradictions = detect_contradictions(ext, original_message)
    if contradictions:
        if "contradictory_signals" not in risk_flags:
            risk_flags.append("contradictory_signals")
        requires_human_review = True
        immediate_handover = True
        priority = "medium" if priority == "normal" else priority
        reasons.append(f"Contradictory signals: {'; '.join(contradictions)}")

    # 5. Failed qualification requiring human review
    if qual_result.qualification_status == "qualification_failed_human_review":
        if "qualification_incomplete" not in risk_flags:
            risk_flags.append("qualification_incomplete")
        requires_human_review = True
        immediate_handover = True
        reasons.append("Qualification failed to extract actionable evidence")

    # 6. Low confidence routing
    if confidence < confidence_threshold and not suppress_automation:
        if "low_confidence" not in risk_flags:
            risk_flags.append("low_confidence")
        requires_human_review = True
        reasons.append(f"Qualification confidence {confidence:.2f} below threshold {confidence_threshold:.2f}")

    # 7. Telemetry flags (distinct from critical failures)
    if qual_result.repair_applied and "schema_repair_applied" not in risk_flags:
        risk_flags.append("schema_repair_applied")
    if qual_result.qualification_status == "gemini_failed_fallback_used" and "llm_fallback_used" not in risk_flags:
        risk_flags.append("llm_fallback_used")

    return GuardrailEvaluation(
        risk_flags=risk_flags,
        requires_human_review=requires_human_review,
        immediate_handover=immediate_handover,
        suppress_automation=suppress_automation,
        handover_reason="; ".join(reasons) if reasons else None,
        priority=priority,
        contradictions=contradictions,
    )
