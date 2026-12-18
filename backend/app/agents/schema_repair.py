"""Module D: Schema Validation and Safe JSON Repair Service."""

import json
import re
from typing import Any, Tuple

from pydantic import ValidationError

from app.schemas.lead_schemas import QualificationExtraction

ALLOWED_FIELDS = set(QualificationExtraction.model_fields.keys())
VALID_DECISION_MAKERS = {"decision_maker", "influencer", "researcher", "unknown"}
VALID_CONTACT_PREFS = {"email", "phone", "whatsapp", "instagram_dm", "meeting", None}
VALID_BUDGET_READINESS = {
    "approved",
    "stated_unconfirmed",
    "limited_or_unconfirmed",
    "not_specified",
}
VALID_INTENTS = {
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
}

FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")


def _extract_json_substring(raw_text: str) -> str:
    text = raw_text.strip()
    fence_match = FENCE_RE.search(text)
    if fence_match:
        text = fence_match.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


def _safe_parse_json(raw_text: str) -> Tuple[dict[str, Any], bool, list[str]]:
    """Parse JSON with safe repair attempts for fences, trailing commas, and Python literals."""
    errors: list[str] = []
    repaired = False

    try:
        parsed = json.loads(raw_text)
        if isinstance(parsed, dict):
            return parsed, False, errors
    except json.JSONDecodeError as exc:
        errors.append(f"Initial JSON parse failed: {exc.msg}")

    candidate = _extract_json_substring(raw_text)
    if candidate != raw_text.strip():
        repaired = True

    cleaned = TRAILING_COMMA_RE.sub(r"\1", candidate)
    if cleaned != candidate:
        repaired = True
        candidate = cleaned

    try:
        parsed = json.loads(candidate)
        if isinstance(parsed, dict):
            return parsed, repaired, errors
    except json.JSONDecodeError:
        py_fixed = re.sub(r"\bNone\b", "null", candidate)
        py_fixed = re.sub(r"\bTrue\b", "true", py_fixed)
        py_fixed = re.sub(r"\bFalse\b", "false", py_fixed)
        if py_fixed != candidate:
            repaired = True
        parsed = json.loads(py_fixed)
        if not isinstance(parsed, dict):
            raise ValueError("Repaired JSON root is not an object")
        return parsed, repaired, errors

    raise ValueError("Could not parse JSON object from LLM output")


def validate_and_repair_extraction(
    raw_output: str | dict[str, Any],
    fallback_source: str,
) -> Tuple[QualificationExtraction, bool, list[str]]:
    """
    Validate raw LLM JSON output against QualificationExtraction.
    Strips invented keys, normalizes malformed fields safely, and enforces strict schema.
    """
    validation_errors: list[str] = []
    repair_applied = False

    if isinstance(raw_output, str):
        data, repair_applied, parse_errors = _safe_parse_json(raw_output)
        validation_errors.extend(parse_errors)
    elif isinstance(raw_output, dict):
        data = dict(raw_output)
    else:
        raise ValueError("LLM output must be JSON string or dict")

    # Reject / strip unknown or invented fields
    extra_keys = set(data.keys()) - ALLOWED_FIELDS
    if extra_keys:
        repair_applied = True
        validation_errors.append(f"Rejected invented fields: {sorted(extra_keys)}")
        for k in extra_keys:
            data.pop(k, None)

    # Ensure source is valid
    if data.get("source") not in ("instagram", "website"):
        data["source"] = fallback_source if fallback_source in ("instagram", "website") else "website"
        repair_applied = True
        validation_errors.append("Repaired invalid/missing source field")

    # Repair budget strings into float or None
    budget_val = data.get("budget")
    if isinstance(budget_val, str):
        repair_applied = True
        digits = re.sub(r"[^\d.]", "", budget_val)
        if digits:
            try:
                data["budget"] = float(digits)
            except ValueError:
                data["budget"] = None
                validation_errors.append("Reset non-numeric budget string to null")
        else:
            data["budget"] = None

    if isinstance(data.get("budget"), (int, float)) and data["budget"] < 0:
        data["budget"] = None
        repair_applied = True
        validation_errors.append("Reset negative budget to null")

    # Normalize budget_readiness_status
    raw_brs = data.get("budget_readiness_status")
    if raw_brs not in VALID_BUDGET_READINESS:
        if data.get("budget") is not None:
            data["budget_readiness_status"] = "stated_unconfirmed"
        else:
            data["budget_readiness_status"] = "not_specified"
        if raw_brs is not None:
            repair_applied = True
            validation_errors.append("Normalized invalid budget_readiness_status")

    # Normalize purchase_readiness_confirmed
    raw_prc = data.get("purchase_readiness_confirmed")
    if not isinstance(raw_prc, bool):
        if isinstance(raw_prc, str):
            data["purchase_readiness_confirmed"] = raw_prc.strip().lower() == "true"
            repair_applied = True
        else:
            data["purchase_readiness_confirmed"] = False

    # Normalize enums safely
    if data.get("decision_maker_status") not in VALID_DECISION_MAKERS:
        data["decision_maker_status"] = "unknown"
        repair_applied = True
        validation_errors.append("Normalized invalid decision_maker_status to 'unknown'")

    if data.get("contact_preference") not in VALID_CONTACT_PREFS:
        data["contact_preference"] = None
        repair_applied = True
        validation_errors.append("Normalized invalid contact_preference to null")

    raw_intent = data.get("customer_intent")
    if raw_intent not in VALID_INTENTS:
        data["customer_intent"] = "unknown"
        repair_applied = True
        validation_errors.append("Normalized invalid customer_intent to 'unknown'")

    # Ensure list fields are lists of strings and cap clarifying_questions to 2
    for list_field in (
        "supporting_evidence",
        "missing_information",
        "clarifying_questions",
        "sensitive_case_indicators",
        "opt_out_indicators",
    ):
        val = data.get(list_field)
        if val is None:
            data[list_field] = []
        elif not isinstance(val, list):
            data[list_field] = [str(val)]
            repair_applied = True
        else:
            data[list_field] = [str(x).strip() for x in val if x is not None and str(x).strip()]

    if len(data.get("clarifying_questions", [])) > 2:
        data["clarifying_questions"] = data["clarifying_questions"][:2]
        repair_applied = True
        validation_errors.append("Truncated clarifying_questions to maximum of 2")

    # Clean blank strings to None for optional text fields
    for str_field in (
        "customer_name",
        "email",
        "phone",
        "company_name",
        "location",
        "service_required",
        "business_problem",
        "budget_currency",
        "timeline",
    ):
        val = data.get(str_field)
        if isinstance(val, str):
            stripped = val.strip()
            data[str_field] = None if stripped.lower() in ("", "null", "none", "n/a", "unknown") else stripped

    try:
        validated = QualificationExtraction.model_validate(data)
    except ValidationError as exc:
        raise ValueError(f"Pydantic validation failed after repair: {exc}") from exc

    return validated, repair_applied, validation_errors
