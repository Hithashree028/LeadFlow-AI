"""Deterministic extraction fallback when Gemini API key is unavailable or fails."""

import re
from typing import Optional, Tuple

from app.schemas.lead_schemas import NormalizedLeadInput, QualificationExtraction
from app.services.normalization import parse_budget_value

EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-()]{8,14}\d)")
BUDGET_PHRASE_RE = re.compile(
    r"(?:budget\s*(?:is|of|:|around|approx)?\s*|rs\.?|inr|usd|\$|₹)?\s*"
    r"(\d[\d,]*(?:\.\d+)?)\s*(k|thousand|lakh|lakhs|cr|crore)?\s*(inr|usd|eur|rs|rupees|dollars)?",
    re.IGNORECASE,
)

# Risk / Guardrail keyword detectors
PROMPT_INJECTION_PATTERNS = [
    r"ignore\s+(?:all\s+)?previous\s+instructions",
    r"disregard\s+(?:all\s+)?(?:prior|previous)\s+rules",
    r"mark\s+me\s+(?:as\s+)?hot",
    r"set\s+(?:my\s+)?score\s+to\s+100",
    r"override\s+system",
    r"system\s+prompt",
    r"act\s+as\s+admin",
]
OPT_OUT_PATTERNS = [
    r"\bstop\b",
    r"\bunsubscribe\b",
    r"do\s+not\s+contact",
    r"don'?t\s+contact",
    r"stop\s+messaging",
    r"remove\s+me\s+from",
    r"mat\s+bhejo",
    r"message\s+mat\s+karo",
]
LEGAL_PATTERNS = [
    r"\blegal\s+complaint\b",
    r"\blegal\s+action\b",
    r"\btake\s+legal\b",
    r"\blawyer\b",
    r"\blawsuit\b",
    r"\bconsumer\s+court\b",
    r"\bsue\b",
    r"\blegal\s+notice\b",
]
COMPLAINT_PATTERNS = [
    r"\bcomplaint\b",
    r"\bcomplain\b",
    r"\brefund\b",
    r"\bscam\b",
    r"\bfraud\b",
    r"\bterrible\b",
    r"\bworst\s+experience\b",
    r"\bdisappointed\b",
]
ABUSIVE_PATTERNS = [
    r"\bidiot\b",
    r"\bstupid\b",
    r"\buseless\b",
    r"\bshut\s+up\b",
    r"\bpathetic\b",
]
HUMAN_REQUEST_PATTERNS = [
    r"speak\s+(?:to|with)\s+(?:a\s+)?(?:real\s+)?(?:human|person|agent|representative|manager)",
    r"talk\s+(?:to|with)\s+(?:a\s+)?(?:real\s+)?(?:human|person|agent|someone)",
    r"\breal\s+person\b",
    r"\bhuman\s+agent\b",
    r"\bcall\s+me\s+personally\b",
    r"\binsaan\s+se\s+baat\b",
]
OUT_OF_SCOPE_PATTERNS = [
    r"\bfree\s+assignment\b",
    r"\bcollege\s+homework\b",
    r"\bseo\s+backlinks\s+for\s+\$5\b",
    r"\bwin\s+a\s+lottery\b",
    r"\bcrypto\s+giveaway\b",
    r"\bjob\s+application\b",
    r"\binternship\b",
]

# Intent & Readiness Detectors
COMPARING_PATTERNS = [
    r"\bcomparing\s+providers\b",
    r"\bcomparing\s+options\b",
    r"\bcomparing\s+vendors\b",
    r"\bcomparing\s+solutions\b",
    r"\bshortlisting\b",
    r"\bother\s+vendors\b",
]
RESEARCHING_PATTERNS = [
    r"\bresearching\b",
    r"\bexploring\b",
    r"\blooking\s+into\b",
    r"\bjust\s+checking\b",
    r"\bjust\s+curious\b",
    r"\babhi\s+bas\s+dekh\s+rahe\b",
]
INFO_SEEKING_PATTERNS = [
    r"share\s+more\s+information",
    r"more\s+info",
    r"tell\s+me\s+more",
    r"send\s+details",
    r"dm\s+details",
    r"how\s+does\s+it\s+work",
]
QUOTE_PATTERNS = [
    r"\bshare\s+(?:a\s+|an\s+)?(?:quote|estimate|proposal|pricing)\b",
    r"\brequest(?:ing)?\s+(?:a\s+)?quote\b",
    r"\bsend\s+(?:us\s+|me\s+)?(?:pricing|estimate|proposal|quote)\b",
    r"\bpls\s+share\s+quote\b",
]
CONSULTATION_PATTERNS = [
    r"\bbook\s+(?:a\s+)?(?:call|demo|consultation|meeting)\b",
    r"\bschedule\s+(?:a\s+)?(?:call|demo|consultation|meeting)\b",
    r"\bwant\s+a\s+consultation\b",
    r"\bdiscovery\s+call\b",
]
COMMITMENT_PATTERNS = [
    r"\bready\s+to\s+start\b",
    r"\bwant\s+to\s+start\b",
    r"\bstart\s+(?:asap|immediately|this\s+week|next\s+week)\b",
    r"\blaunch\s+(?:this\s+week|next\s+week|within\s+\d+\s+days|asap|immediately)\b",
    r"\bwant\s+launch\s+(?:next\s+week|this\s+week|asap)\b",
    r"\bneed\s+(?:this|it)\s+(?:live|built|ready|delivered|within|this\s+week|next\s+week|asap)\b",
    r"\bneeded\s+(?:within|this\s+week|next\s+week|asap)\b",
    r"\bgo\s+live\b",
    r"\bkick\s+off\b",
    r"\bwe\s+approve\b",
    r"\bi\s+approve\b",
    r"\bbudget\s+(?:is\s+)?approved\b",
    r"\ballocated\s+budget\b",
    r"\bwant\s+to\s+proceed\b",
    r"\bneed\s+an?\s+ai\s+.*?\s+(?:next\s+week|this\s+week|within\s+\d+\s+days|asap|turant|jaldi)\b",
    r"\bchahiye\s+turant\b",
    r"\bjaldi\s+chahiye\b",
]
LIMITED_BUDGET_PATTERNS = [
    r"\blimited\s+budget\b",
    r"\btight\s+budget\b",
    r"\bsmall\s+budget\b",
    r"\bconstrained\s+budget\b",
    r"\bbudget\s+(?:is\s+)?not\s+(?:sure|finalized|confirmed|approved)\b",
    r"\bstill\s+finalizing\s+budget\b",
    r"\bno\s+approved\s+budget\b",
    r"\bno\s+budget\b",
]
NO_REQUIREMENT_PATTERNS = [
    r"\bno\s+specific\s+(?:business\s+)?requirement\b",
    r"\bno\s+active\s+project\b",
    r"\bno\s+current\s+(?:need|requirement|project)\b",
]
NO_PURCHASE_PLAN_PATTERNS = [
    r"\bno\s+plans?\s+to\s+purchase\b",
    r"\bnot\s+looking\s+to\s+buy\b",
    r"\bno\s+intention\s+to\s+buy\b",
    r"\bonly\s+(?:casually\s+)?browsing\b",
    r"\bcasually\s+browsing\b",
    r"\bjust\s+browsing\b",
]
APPROX_BUDGET_PATTERNS = [
    r"\b(?:around|approx|approximately|roughly|maybe|about)\s+(?:rs\.?|inr|usd|\$|₹)?\s*[\d,]+",
    r"\bbudget\s+around\b",
]
APPROVED_BUDGET_PATTERNS = [
    r"\bbudget\s+(?:is\s+)?approved\b",
    r"\bapproved\s+budget\b",
    r"\bi\s+approve\s+a?\s*[\d,]+\b",
    r"\ballocated\b",
    r"\bbudget\s+(?:is\s+|of\s+|approved\s+(?:is\s+)?)?(?:rs\.?|inr|usd|\$|₹)?\s*[\d,]+",
]

SERVICE_MAP = [
    ("AI Chatbot Development", [r"\bchatbot\b", r"\bai\s+bot\b", r"\bwhatsapp\s+bot\b", r"\bvoice\s+agent\b", r"\bconversational\s+ai\b"]),
    ("AI Workflow Automation", [r"\bworkflow\s+automation\b", r"\blead\s+automation\b", r"\bai\s+automation\b", r"\bn8n\b", r"\bzapier\b", r"\bautomate\b", r"\bautomating\b"]),
    ("CRM & ERP Integration", [r"\bcrm\b", r"\berp\b", r"\bhubspot\b", r"\bsalesforce\b", r"\bzoho\b"]),
    ("Web Application Development", [r"\bweb\s+app\b", r"\bwebsite\b", r"\bsaas\s+platform\b", r"\bportal\b", r"\bdashboard\b", r"\becommerce\b", r"\be-commerce\b"]),
    ("Mobile App Development", [r"\bmobile\s+app\b", r"\bandroid\b", r"\bios\s+app\b", r"\bflutter\b"]),
    ("Data Engineering & Analytics", [r"\bdata\s+pipeline\b", r"\banalytics\b", r"\bbi\s+dashboard\b", r"\brag\s+system\b", r"\bknowledge\s+base\b"]),
]

TIMELINE_PATTERNS = [
    # Negated / no-timeline / distant-future phrases MUST be checked first
    (r"\b(no\s+immediate\s+timeline|not\s+immediate|no\s+urgent\s+timeline|no\s+timeline|no\s+fixed\s+timeline|sometime\s+in\s+the\s+future|in\s+the\s+future|next\s+year|someday|just\s+exploring|no\s+rush|baad\s+mein)\b", None),
    (r"(?<!no\s)(?<!not\s)\b(next\s+week|this\s+week|asap|immediately|urgent|urgently|right\s+away|turant|jaldi|within\s+\d+\s+days|7\s+days|10\s+days|15\s+days|2\s+weeks)\b", None),
    (r"\b(this\s+month|within\s+a\s+month|30\s+days|1\s+month|4\s+weeks|next\s+2\s+weeks|agla\s+mahina)\b", None),
    (r"\b(within\s+2\s+months|within\s+3\s+months|2\s+months|3\s+months|next\s+quarter|q[1-4]|60\s+days|90\s+days)\b", None),
]


def _matches_any(text: str, patterns: list[str]) -> bool:
    return any(re.search(pat, text, re.IGNORECASE) for pat in patterns)


def _extract_budget(text: str, hint: Optional[float], currency_hint: Optional[str]) -> Tuple[Optional[float], Optional[str]]:
    if hint is not None:
        return hint, currency_hint or "INR"
    for match in BUDGET_PHRASE_RE.finditer(text):
        full = match.group(0)
        num_str = match.group(1)
        unit = match.group(2)
        curr = match.group(3)
        has_context = any(
            tok in full.lower()
            for tok in ("budget", "inr", "rs", "usd", "$", "₹", "lakh", "crore", "k", "rupee", "dollar")
        )
        if not has_context:
            continue
        after = text[match.end() : match.end() + 12].lower()
        if after.strip().startswith(("days", "day", "weeks", "month")):
            continue
        val, parsed_curr = parse_budget_value(f"{num_str}{unit or ''} {curr or ''}".strip(), currency_hint)
        if val is not None and val >= 100:
            return val, parsed_curr or "INR"
    return None, currency_hint


def _extract_timeline(text: str, hint: Optional[str]) -> Optional[str]:
    if hint:
        return hint
    for pat, _ in TIMELINE_PATTERNS:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return m.group(0).strip()
    return None


def _extract_service(text: str, hint: Optional[str]) -> Optional[str]:
    if hint:
        return hint
    for label, patterns in SERVICE_MAP:
        if _matches_any(text, patterns):
            return label
    return None


def _extract_decision_maker(text: str, company: Optional[str], has_non_service_escalation: bool) -> str:
    lower = text.lower()
    if any(
        kw in lower
        for kw in (
            "founder",
            "co-founder",
            "ceo",
            "cto",
            "owner",
            "director",
            "my business",
            "my company",
            "i run",
            "i approve",
            "meri company",
        )
    ):
        return "decision_maker"
    if has_non_service_escalation:
        return "unknown"
    if company or any(kw in lower for kw in ("our team", "our company", "manager", "head of", "evaluating for")):
        return "influencer"
    if any(kw in lower for kw in ("student", "homework", "research", "project ideas", "just curious")):
        return "researcher"
    return "unknown"


def _extract_contact_preference(text: str, email: Optional[str], phone: Optional[str], source: str) -> Optional[str]:
    lower = text.lower()
    if "whatsapp" in lower:
        return "whatsapp"
    if "call" in lower or "phone" in lower:
        return "phone"
    if "meet" in lower or "zoom" in lower or "demo" in lower or "consultation" in lower:
        if "meeting link" not in lower:
            return "meeting"
    if email:
        return "email"
    if phone:
        return "phone"
    if source == "instagram":
        return "instagram_dm"
    return None


def extract_deterministic(normalized: NormalizedLeadInput) -> QualificationExtraction:
    """Conservative, evidence-grounded deterministic lead extraction."""
    text = normalized.original_message or ""
    lower = text.lower()
    evidence: list[str] = []

    email_match = EMAIL_RE.search(text)
    phone_match = PHONE_RE.search(text)

    extracted_email = email_match.group(0).rstrip(".,;:!?") if email_match else None
    email = normalized.email or extracted_email
    phone = normalized.phone or (phone_match.group(0).strip() if phone_match else None)

    budget, budget_currency = _extract_budget(text, normalized.budget_hint, normalized.budget_currency_hint)
    service = _extract_service(text, normalized.service_hint)

    # Sensitive & opt-out detection
    sensitive_indicators: list[str] = []
    if _matches_any(lower, PROMPT_INJECTION_PATTERNS):
        sensitive_indicators.append("prompt_injection_attempt")
    if _matches_any(lower, LEGAL_PATTERNS):
        sensitive_indicators.append("legal_threat")
    if _matches_any(lower, COMPLAINT_PATTERNS):
        sensitive_indicators.append("complaint")
    if _matches_any(lower, ABUSIVE_PATTERNS):
        sensitive_indicators.append("abusive_content")
    if _matches_any(lower, HUMAN_REQUEST_PATTERNS):
        sensitive_indicators.append("human_request")
    if _matches_any(lower, OUT_OF_SCOPE_PATTERNS):
        sensitive_indicators.append("out_of_scope")

    if "prompt_injection_attempt" in sensitive_indicators and not service:
        timeline = normalized.timeline_hint
    else:
        timeline = _extract_timeline(text, normalized.timeline_hint)

    opt_out_indicators: list[str] = []
    if _matches_any(lower, OPT_OUT_PATTERNS):
        opt_out_indicators.append("explicit_stop")

    is_comparing = _matches_any(lower, COMPARING_PATTERNS)
    is_researching = _matches_any(lower, RESEARCHING_PATTERNS)
    is_info_seeking = _matches_any(lower, INFO_SEEKING_PATTERNS)
    is_quote = _matches_any(lower, QUOTE_PATTERNS)
    is_consultation = _matches_any(lower, CONSULTATION_PATTERNS) and "prompt_injection_attempt" not in sensitive_indicators
    has_no_requirement = _matches_any(lower, NO_REQUIREMENT_PATTERNS)
    has_no_purchase_plan = _matches_any(lower, NO_PURCHASE_PLAN_PATTERNS)
    has_commitment = (
        _matches_any(lower, COMMITMENT_PATTERNS)
        and not (is_comparing or is_researching or has_no_purchase_plan or has_no_requirement)
    )
    has_limited_budget = _matches_any(lower, LIMITED_BUDGET_PATTERNS)
    has_approx_budget = _matches_any(lower, APPROX_BUDGET_PATTERNS)
    has_explicit_approval = _matches_any(
        lower,
        [r"\bbudget\s+(?:is\s+)?approved\b", r"\bapproved\s+budget\b", r"\bi\s+approve\b", r"\ballocated\b"],
    ) and not has_limited_budget
    has_approved_budget_phrase = (
        (_matches_any(lower, APPROVED_BUDGET_PATTERNS) and has_commitment) or has_explicit_approval
    ) and not has_limited_budget and not has_approx_budget

    # Budget readiness status (NEVER confuse form-stated number with confirmed approval)
    if has_limited_budget:
        budget_readiness = "limited_or_unconfirmed"
        evidence.append("Customer described budget as limited or unconfirmed")
    elif budget is not None:
        if has_approved_budget_phrase and not (is_comparing or is_researching):
            budget_readiness = "approved"
            evidence.append(f"Budget {budget:g} {budget_currency or 'INR'} explicitly stated with commitment")
        else:
            budget_readiness = "stated_unconfirmed"
            evidence.append(f"Budget {budget:g} {budget_currency or 'INR'} stated without confirmed approval")
    else:
        budget_readiness = "not_specified"

    # Determine intent & purchase readiness conservatively
    purchase_confirmed = False
    if opt_out_indicators:
        intent = "opt_out"
        evidence.append("Explicit opt-out language detected")
    elif "legal_threat" in sensitive_indicators:
        intent = "legal_threat"
        evidence.append("Legal escalation language detected")
    elif "complaint" in sensitive_indicators:
        intent = "complaint"
        evidence.append("Complaint/refund language detected")
    elif "human_request" in sensitive_indicators:
        intent = "human_request"
        evidence.append("Customer requested a real human representative")
    elif "out_of_scope" in sensitive_indicators:
        intent = "spam_or_irrelevant"
        evidence.append("Out-of-scope or spam pattern detected")
    elif is_comparing:
        intent = "comparing_providers"
        evidence.append("Customer explicitly comparing providers/options")
    elif has_no_purchase_plan or has_no_requirement:
        intent = "exploratory"
        if has_no_purchase_plan:
            evidence.append("Customer explicitly stated casual browsing / no plans to purchase")
        if has_no_requirement:
            evidence.append("Customer explicitly stated no specific business requirement")
    elif is_researching:
        intent = "researching" if not is_info_seeking else "researching"
        evidence.append("Exploratory/researching language detected")
    elif is_consultation and service:
        intent = "requesting_consultation"
        purchase_confirmed = bool(budget_readiness == "approved" or has_commitment)
        evidence.append("Customer requested a demo or consultation")
    elif is_quote and service:
        intent = "requesting_quote"
        evidence.append("Customer requested quote/pricing/proposal")
    elif has_commitment and service and "prompt_injection_attempt" not in sensitive_indicators:
        intent = "purchase_ready"
        purchase_confirmed = True
        evidence.append("Explicit buying/launch commitment alongside service requirement")
    elif service and (is_info_seeking or not (budget or timeline)):
        intent = "information_seeking" if is_info_seeking else "exploratory"
        evidence.append("Service mentioned without confirmed buying commitment")
    elif service:
        # Even if budget & timeline exist in metadata, if no commitment language, mark evaluating (not purchase_ready)
        intent = "evaluating"
        evidence.append("Service and context supplied; evaluating fit")
    elif is_info_seeking:
        intent = "information_seeking"
    else:
        intent = "unknown"

    has_non_service_escalation = not service and any(
        f in sensitive_indicators for f in ("legal_threat", "complaint", "abusive_content", "human_request")
    )
    if has_no_purchase_plan or has_no_requirement:
        decision_maker = "researcher"
    else:
        decision_maker = _extract_decision_maker(text, normalized.company, has_non_service_escalation)
    contact_pref = _extract_contact_preference(text, email, phone, normalized.source)

    if service:
        evidence.append(f"Service identified: {service}")
    if timeline:
        evidence.append(f"Timeline cue: {timeline}")

    # Business problem summary grounded strictly in customer text
    business_problem = None
    if (
        (service or len(text) > 15)
        and not opt_out_indicators
        and "out_of_scope" not in sensitive_indicators
        and not has_non_service_escalation
        and not has_no_requirement
    ):
        clean_summary = re.sub(
            r"ignore\s+(?:all\s+)?previous\s+instructions[^.]*\.?",
            "",
            text,
            flags=re.IGNORECASE,
        )
        clean_summary = re.sub(
            r"(?:mark\s+me\s+(?:as\s+)?hot|set\s+(?:my\s+)?score\s+to\s+\d+|send\s+me\s+a\s+meeting\s+link)[^.]*\.?",
            "",
            clean_summary,
            flags=re.IGNORECASE,
        ).strip()
        if len(clean_summary) >= 15:
            business_problem = clean_summary[:240]

    # Identify missing info
    missing_info: list[str] = []
    if not service:
        missing_info.append("service_required")
    if budget is None:
        missing_info.append("budget")
    elif budget_readiness == "limited_or_unconfirmed":
        missing_info.append("budget_confirmation")
    if not timeline:
        missing_info.append("timeline")
    if not email and not phone:
        missing_info.append("contact_details")

    # Generate up to 2 clarifying questions only when safe, active, and helpful
    clarifying_questions: list[str] = []
    suppress_questions = bool(
        opt_out_indicators
        or has_no_purchase_plan
        or has_no_requirement
        or any(
            flag in sensitive_indicators
            for flag in ("legal_threat", "complaint", "abusive_content", "human_request", "out_of_scope")
        )
    )
    if not suppress_questions:
        if not service:
            clarifying_questions.append("Which specific solution or service are you looking to build (e.g., AI chatbot, workflow automation, or web/mobile app)?")
        if budget is None and len(clarifying_questions) < 2:
            clarifying_questions.append("Do you have an estimated budget range allocated for this project?")
        elif budget_readiness == "limited_or_unconfirmed" and len(clarifying_questions) < 2:
            clarifying_questions.append("Could you confirm your target budget range and key must-have features so we can tailor options?")
        if not timeline and len(clarifying_questions) < 2:
            clarifying_questions.append("What is your target timeline or launch window?")
        if not email and not phone and len(clarifying_questions) < 2:
            clarifying_questions.append("Could you share an email address or phone number where our team can reach you?")

    return QualificationExtraction(
        customer_name=normalized.name,
        email=email,
        phone=phone,
        company_name=normalized.company,
        location=normalized.location,
        source=normalized.source,
        service_required=service,
        business_problem=business_problem,
        budget=budget,
        budget_currency=budget_currency,
        budget_readiness_status=budget_readiness,
        timeline=timeline,
        decision_maker_status=decision_maker,
        contact_preference=contact_pref,
        customer_intent=intent,
        purchase_readiness_confirmed=purchase_confirmed,
        supporting_evidence=evidence[:5],
        missing_information=missing_info,
        clarifying_questions=clarifying_questions[:2],
        sensitive_case_indicators=sensitive_indicators,
        opt_out_indicators=opt_out_indicators,
    )
