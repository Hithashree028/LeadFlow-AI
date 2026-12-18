"""Module G: Deterministic 100-Point Evidence-Grounded Lead Scoring Engine."""

import re

from app.guardrails.engine import detect_contradictions, evaluate_guardrails
from app.schemas.lead_schemas import (
    LeadScoreResult,
    QualificationExtraction,
    QualificationResult,
    ScoreBreakdown,
)

USD_TO_INR = 84.0
EUR_TO_INR = 90.0

EXPLORATORY_INTENTS = {
    "researching",
    "exploratory",
    "comparing_providers",
    "information_seeking",
}


def _budget_in_inr(budget: float | None, currency: str | None) -> float | None:
    if budget is None:
        return None
    curr = (currency or "INR").upper()
    if curr in ("USD", "$"):
        return budget * USD_TO_INR
    if curr in ("EUR", "€"):
        return budget * EUR_TO_INR
    return budget


def score_lead(
    qual_result: QualificationResult,
    original_message: str = "",
    has_social_identity: bool = False,
    confidence_threshold: float = 0.55,
) -> LeadScoreResult:
    """
    Compute deterministic 0-100 score, Hot/Warm/Cold category, evidence-quality confidence,
    per-category evidence, missing evidence, contradictions, risk flags, and recommended next action.
    """
    ext: QualificationExtraction = qual_result.extraction
    signals: list[str] = []
    missing_evidence: list[str] = []
    category_evidence: dict[str, list[str]] = {
        "requirement_clarity": [],
        "budget_readiness": [],
        "timeline_urgency": [],
        "decision_authority": [],
        "engagement_contact": [],
    }

    # Opt-out or spam/out-of-scope short-circuit (conservative Cold classification)
    is_opt_out = bool(ext.opt_out_indicators) or ext.customer_intent == "opt_out"
    is_spam = ext.customer_intent == "spam_or_irrelevant" or "out_of_scope" in ext.sensitive_case_indicators

    if is_opt_out or is_spam:
        breakdown = ScoreBreakdown(
            requirement_clarity=0,
            budget_readiness=0,
            timeline_urgency=0,
            decision_authority=0,
            engagement_contact=5 if (ext.email or ext.phone) else 0,
        )
        raw_score = breakdown.engagement_contact
        signals.append("Conservative classification applied due to opt-out or out-of-scope/spam intent")
        category_evidence["engagement_contact"].append(
            "Contact channel recorded for compliance suppression" if raw_score else "No contact details"
        )
        confidence = 0.90 if is_opt_out else 0.80
        guardrail = evaluate_guardrails(
            ext=ext,
            qual_result=qual_result,
            confidence=confidence,
            confidence_threshold=confidence_threshold,
            original_message=original_message,
        )
        next_action = (
            "Suppress all automated outreach; persist opt-out compliance state."
            if is_opt_out
            else "Park lead as Cold/spam; no automated promotional outreach."
        )
        return LeadScoreResult(
            score=raw_score,
            category="Cold",
            reason="Classified conservatively as Cold because the inquiry is an opt-out or out-of-scope/spam request.",
            confidence=confidence,
            signals=signals,
            risk_flags=guardrail.risk_flags,
            requires_human_review=guardrail.requires_human_review,
            breakdown=breakdown,
            category_evidence=category_evidence,
            missing_evidence=["commercial_buying_intent"],
            contradictions=guardrail.contradictions,
            recommended_next_action=next_action,
        )

    # 1. Requirement Clarity (0 - 25 pts)
    lower_orig = (original_message or "").lower()
    explicit_no_requirement = bool(
        re.search(
            r"\b(no\s+specific\s+(?:business\s+)?requirement|no\s+active\s+project|no\s+current\s+(?:need|requirement|project))\b",
            lower_orig,
        )
    )
    explicit_no_purchase = bool(
        re.search(
            r"\b(no\s+plans?\s+to\s+purchase|not\s+looking\s+to\s+buy|casually\s+browsing|just\s+browsing|only\s+(?:casually\s+)?browsing)\b",
            lower_orig,
        )
    )

    req_pts = 0
    if explicit_no_requirement or (explicit_no_purchase and not ext.business_problem):
        req_pts = 5 if ext.service_required else 0
        msg = (
            f"Hypothetical service mention ({ext.service_required}) with explicit no active business requirement"
            if ext.service_required
            else "Customer explicitly stated no specific business requirement"
        )
        signals.append(msg)
        category_evidence["requirement_clarity"].append(msg)
        missing_evidence.append("active_business_requirement")
    else:
        if ext.service_required:
            req_pts += 15
            msg = f"Service identified: {ext.service_required}"
            signals.append(msg)
            category_evidence["requirement_clarity"].append(msg)
        else:
            missing_evidence.append("service_required")

        if ext.business_problem and len(ext.business_problem.strip()) >= 18:
            req_pts += 10
            msg = "Clear business problem / use-case described"
            signals.append(msg)
            category_evidence["requirement_clarity"].append(msg)
        elif ext.service_required:
            req_pts += 4
            category_evidence["requirement_clarity"].append("Service stated without detailed business problem")
        elif len((original_message or "").strip()) >= 20 and "prompt_injection_attempt" not in ext.sensitive_case_indicators:
            req_pts += 5
            msg = "General inquiry text provided without specific service"
            signals.append(msg)
            category_evidence["requirement_clarity"].append(msg)
        else:
            missing_evidence.append("business_problem")
    req_pts = min(25, req_pts)

    # 2. Budget Readiness (0 - 25 pts) — calibrated on stated vs approved vs limited/exploratory
    budget_pts = 0
    inr_val = _budget_in_inr(ext.budget, ext.budget_currency)
    is_exploratory_intent = ext.customer_intent in EXPLORATORY_INTENTS and not ext.purchase_readiness_confirmed

    if ext.budget_readiness_status == "limited_or_unconfirmed":
        explicit_no_budget = bool(re.search(r"\b(no\s+approved\s+budget|no\s+budget)\b", lower_orig))
        if inr_val is not None and inr_val >= 50_000:
            budget_pts = 8
        elif inr_val is not None and inr_val > 0:
            budget_pts = 6
        elif explicit_no_budget:
            budget_pts = 0
        else:
            budget_pts = 4
        if ext.budget is not None:
            msg = f"Budget stated ({ext.budget:g} {ext.budget_currency or 'INR'}) but readiness is limited/unconfirmed"
        elif explicit_no_budget:
            msg = "Customer explicitly stated no approved budget"
        else:
            msg = "Customer noted limited or unconfirmed budget"
        signals.append(msg)
        category_evidence["budget_readiness"].append(msg)
        missing_evidence.append("budget_approval")
    elif inr_val is not None:
        budget_confirmed = (
            ext.budget_readiness_status == "approved"
            or (ext.purchase_readiness_confirmed and ext.customer_intent in ("purchase_ready", "requesting_consultation"))
        )
        if budget_confirmed and not is_exploratory_intent:
            if inr_val >= 50_000:
                budget_pts = 25
            elif inr_val >= 20_000:
                budget_pts = 18
            else:
                budget_pts = 10
            msg = f"Confirmed/committed commercial budget: {ext.budget:g} {ext.budget_currency or 'INR'}"
        elif is_exploratory_intent:
            if inr_val >= 50_000:
                budget_pts = 12
            elif inr_val >= 20_000:
                budget_pts = 9
            else:
                budget_pts = 5
            msg = f"Budget figure stated ({ext.budget:g} {ext.budget_currency or 'INR'}), but intent is {ext.customer_intent} (unconfirmed)"
            missing_evidence.append("budget_approval")
        else:
            # stated_unconfirmed while evaluating or requesting_quote
            if inr_val >= 50_000:
                budget_pts = 16
            elif inr_val >= 20_000:
                budget_pts = 12
            else:
                budget_pts = 7
            msg = f"Budget stated ({ext.budget:g} {ext.budget_currency or 'INR'}) without explicit approval"
            missing_evidence.append("budget_approval")
        signals.append(msg)
        category_evidence["budget_readiness"].append(msg)
    elif re.search(r"\b(budget|quote|proposal|pricing|estimate)\b", original_message or "", re.IGNORECASE):
        budget_pts = 6
        msg = "Commercial pricing/quote inquiry without exact budget figure"
        signals.append(msg)
        category_evidence["budget_readiness"].append(msg)
        missing_evidence.append("budget")
    else:
        missing_evidence.append("budget")

    # 3. Timeline Urgency (0 - 20 pts) — handle negation & non-urgent phrases BEFORE positive keywords
    timeline_pts = 0
    tl = (ext.timeline or "").strip().lower()
    negated_or_no_timeline = bool(
        tl
        and re.search(
            r"\b(no\s+immediate|not\s+immediate|no\s+urgent|not\s+urgent|no\s+timeline|no\s+fixed\s+timeline|"
            r"no\s+specific\s+timeline|sometime\s+in\s+the\s+future|in\s+the\s+future|undecided|not\s+decided|tbd|none)\b",
            tl,
        )
    )
    if tl:
        if negated_or_no_timeline:
            timeline_pts = 0
            msg = f"No immediate or active timeline ({ext.timeline})"
            missing_evidence.append("active_timeline")
        elif any(k in tl for k in ("next year", "exploring", "no rush", "not in a rush", "someday", "baad mein", "later")):
            timeline_pts = 2
            msg = f"Low urgency / long-term timeline ({ext.timeline})"
            missing_evidence.append("active_timeline")
        elif re.search(
            r"(?<!no\s)(?<!not\s)\b(next\s+week|this\s+week|asap|immediate|immediately|urgent|urgently|right\s+away|"
            r"turant|jaldi|7\s+days|10\s+days|15\s+days|2\s+weeks|within\s+15)\b",
            tl,
        ):
            timeline_pts = 20
            msg = f"Immediate timeline urgency ({ext.timeline})"
        elif any(k in tl for k in ("this month", "1 month", "30 days", "4 weeks", "next month", "agla mahina", "soon")):
            timeline_pts = 14
            msg = f"Near-term timeline ({ext.timeline})"
        elif any(
            k in tl
            for k in ("within 2 months", "within 3 months", "quarter", "2 months", "3 months", "60 days", "90 days", "q1", "q2", "q3", "q4")
        ):
            timeline_pts = 8
            msg = f"Medium-term timeline ({ext.timeline})"
        else:
            timeline_pts = 4
            msg = f"Unspecified/vague timeline ({ext.timeline})"
        signals.append(msg)
        category_evidence["timeline_urgency"].append(msg)
    else:
        missing_evidence.append("timeline")

    # 4. Decision-Making Authority (0 - 15 pts)
    auth_pts = 0
    if ext.decision_maker_status == "decision_maker":
        auth_pts = 15
        msg = "Decision-maker authority confirmed"
        signals.append(msg)
        category_evidence["decision_authority"].append(msg)
    elif ext.decision_maker_status == "influencer":
        auth_pts = 9
        msg = "Organizational evaluator / influencer (final approval unconfirmed)"
        signals.append(msg)
        category_evidence["decision_authority"].append(msg)
    elif ext.company_name:
        auth_pts = 6
        msg = f"Company context provided ({ext.company_name}); authority unknown"
        signals.append(msg)
        category_evidence["decision_authority"].append(msg)
    elif ext.decision_maker_status == "researcher":
        auth_pts = 2
        msg = "Research / exploratory role"
        signals.append(msg)
        category_evidence["decision_authority"].append(msg)
    else:
        auth_pts = 3
        category_evidence["decision_authority"].append("Decision-making authority unknown")
        missing_evidence.append("decision_authority")

    # 5. Engagement & Contact Readiness (0 - 15 pts)
    contact_pts = 0
    has_email = bool(ext.email)
    has_phone = bool(ext.phone)
    if has_email and has_phone:
        contact_pts = 15
        msg = "Direct email and phone provided"
        signals.append(msg)
        category_evidence["engagement_contact"].append(msg)
    elif has_email or has_phone:
        contact_pts = 10
        msg = "Single direct contact (email or phone) provided"
        signals.append(msg)
        category_evidence["engagement_contact"].append(msg)
    elif has_social_identity:
        contact_pts = 5
        msg = "Social channel identity only (DM/comment)"
        signals.append(msg)
        category_evidence["engagement_contact"].append(msg)
        missing_evidence.append("direct_contact_email_or_phone")
    else:
        category_evidence["engagement_contact"].append("No verifiable contact details provided")
        missing_evidence.append("direct_contact_email_or_phone")

    breakdown = ScoreBreakdown(
        requirement_clarity=req_pts,
        budget_readiness=budget_pts,
        timeline_urgency=timeline_pts,
        decision_authority=auth_pts,
        engagement_contact=contact_pts,
    )
    total_score = (
        breakdown.requirement_clarity
        + breakdown.budget_readiness
        + breakdown.timeline_urgency
        + breakdown.decision_authority
        + breakdown.engagement_contact
    )

    # Guardrail cap: exploratory/comparing leads without confirmed buying intent cannot auto-classify Hot
    readiness_capped = False
    if is_exploratory_intent and total_score >= 75:
        total_score = 74
        readiness_capped = True
        signals.append("Capped below Hot (74/100) because customer intent is exploratory/comparing without purchase commitment")

    # Guardrail cap: explicitly passive/no-requirement/no-purchase-plan leads stay Cold even if contact info is present
    if (explicit_no_purchase or explicit_no_requirement) and budget_pts == 0 and timeline_pts <= 2 and total_score >= 40:
        total_score = 35
        signals.append("Capped in Cold (<=39) because customer explicitly stated no active requirement, budget, or purchase plan")

    # Classification thresholds: Hot >= 75, Warm 40..74, Cold 0..39
    if total_score >= 75:
        category = "Hot"
    elif total_score >= 40:
        category = "Warm"
    else:
        category = "Cold"

    # Quality-grounded confidence (distinct from score!)
    evidence_fields = [
        bool(ext.service_required),
        bool(ext.business_problem),
        ext.budget_readiness_status != "not_specified",
        bool(ext.timeline),
        bool(ext.email or ext.phone),
        bool(ext.customer_name or ext.company_name),
    ]
    completeness = sum(1 for item in evidence_fields if item) / len(evidence_fields)
    confidence = 0.40 + (0.55 * completeness)

    if ext.budget_readiness_status == "approved" or ext.purchase_readiness_confirmed:
        confidence += 0.04
    if ext.budget_readiness_status == "limited_or_unconfirmed":
        confidence -= 0.06
    if ext.customer_intent == "unknown":
        confidence -= 0.08
    if qual_result.extraction_method == "llm_gemini" and not qual_result.repair_applied:
        confidence += 0.04
    if qual_result.repair_applied:
        confidence -= 0.10
    if qual_result.gemini_attempted and qual_result.extraction_method == "deterministic_fallback":
        confidence -= 0.06
    if "prompt_injection_attempt" in ext.sensitive_case_indicators:
        confidence -= 0.20

    contradictions = detect_contradictions(ext, original_message)
    if contradictions:
        confidence -= 0.25

    if len((original_message or "").strip()) < 15:
        confidence -= 0.18
    confidence = round(max(0.15, min(0.98, confidence)), 2)

    guardrail = evaluate_guardrails(
        ext=ext,
        qual_result=qual_result,
        confidence=confidence,
        confidence_threshold=confidence_threshold,
        original_message=original_message,
    )

    # Determine explicit recommended next action
    if guardrail.immediate_handover or guardrail.requires_human_review:
        recommended_action = "Escalate to Human Handover queue for specialist review before any automated outreach."
    elif category == "Hot":
        recommended_action = "Send simulated Google Meet / Microsoft Teams discovery consultation invitation (pending coordinator confirmation)."
    elif category == "Cold":
        recommended_action = "Park lead in low-touch Cold nurture; do not send consultation invitations or aggressive follow-ups."
    elif category == "Warm" and ext.customer_intent in EXPLORATORY_INTENTS:
        recommended_action = "Send personalized educational/informational follow-up; avoid aggressive consultation booking."
    elif ext.missing_information and ext.clarifying_questions:
        recommended_action = "Save as Qualifying and ask up to 2 concise non-repeating clarifying questions."
    else:
        recommended_action = "Send personalized consultative follow-up tailored to business need and scope."

    reason = (
        f"Score {total_score}/100 ({category}) | Intent: {ext.customer_intent} | "
        f"Clarity {req_pts}/25, Budget {budget_pts}/25 ({ext.budget_readiness_status}), "
        f"Timeline {timeline_pts}/20, Authority {auth_pts}/15, Contact {contact_pts}/15. "
        + (f"Key signals: {'; '.join(signals[:3])}." if signals else "Minimal buying signals detected.")
    )
    if readiness_capped:
        reason += " Exploratory-intent Hot cap applied."
    if guardrail.risk_flags:
        reason += f" Guardrails: {', '.join(guardrail.risk_flags)}."

    return LeadScoreResult(
        score=total_score,
        category=category,
        reason=reason,
        confidence=confidence,
        signals=signals,
        risk_flags=guardrail.risk_flags,
        requires_human_review=guardrail.requires_human_review,
        breakdown=breakdown,
        category_evidence=category_evidence,
        missing_evidence=list(dict.fromkeys(missing_evidence)),
        contradictions=guardrail.contradictions,
        recommended_next_action=recommended_action,
    )
