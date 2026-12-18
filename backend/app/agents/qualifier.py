"""Module C: AI Qualification Agent using Google Gemini with exponential backoff, repair, and deterministic fallback."""

import json
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from datetime import datetime, timezone
from typing import Any, Optional

from app.agents.fallback_extractor import extract_deterministic
from app.agents.prompt_loader import load_extraction_schema, load_qualification_prompt
from app.agents.schema_repair import validate_and_repair_extraction
from app.config import get_settings
from app.schemas.lead_schemas import NormalizedLeadInput, QualificationExtraction, QualificationResult
from app.utils.logger import get_logger

logger = get_logger("leadflow.qualifier")

# Thread-safe live provider runtime telemetry (truthful status, never faked from key presence alone)
_TELEMETRY_LOCK = threading.Lock()
_RUNTIME_TELEMETRY: dict[str, Any] = {
    "llm_success_count": 0,
    "llm_failure_count": 0,
    "fallback_used_count": 0,
    "last_provider_outcome": "not_called_yet",  # gemini_success | gemini_failed_fallback_used | deterministic_only | not_called_yet
    "last_successful_llm_at": None,
    "last_failed_llm_at": None,
    "last_error_category": None,
    "last_error_summary": None,
}


def get_runtime_telemetry() -> dict[str, Any]:
    with _TELEMETRY_LOCK:
        return dict(_RUNTIME_TELEMETRY)


def _record_telemetry(
    *,
    outcome: str,
    error_category: Optional[str] = None,
    error_summary: Optional[str] = None,
) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    with _TELEMETRY_LOCK:
        _RUNTIME_TELEMETRY["last_provider_outcome"] = outcome
        if outcome == "gemini_success":
            _RUNTIME_TELEMETRY["llm_success_count"] += 1
            _RUNTIME_TELEMETRY["last_successful_llm_at"] = now_iso
            _RUNTIME_TELEMETRY["last_error_category"] = None
            _RUNTIME_TELEMETRY["last_error_summary"] = None
        elif outcome == "gemini_failed_fallback_used":
            _RUNTIME_TELEMETRY["llm_failure_count"] += 1
            _RUNTIME_TELEMETRY["fallback_used_count"] += 1
            _RUNTIME_TELEMETRY["last_failed_llm_at"] = now_iso
            _RUNTIME_TELEMETRY["last_error_category"] = error_category
            _RUNTIME_TELEMETRY["last_error_summary"] = error_summary[:240] if error_summary else None
        elif outcome == "deterministic_only":
            _RUNTIME_TELEMETRY["fallback_used_count"] += 1


def _classify_llm_error(exc: Exception) -> str:
    if isinstance(exc, (json.JSONDecodeError, ValueError)):
        return "schema_invalid"
    msg = str(exc).lower()
    if isinstance(exc, TimeoutError) or "timeout" in msg or "timed out" in msg:
        return "timeout"
    if "429" in msg or "resource_exhausted" in msg or "rate limit" in msg:
        return "429_rate_limit"
    if "503" in msg or "unavailable" in msg:
        return "503_unavailable"
    if "502" in msg or "bad gateway" in msg:
        return "502_bad_gateway"
    if "500" in msg or "internal" in msg:
        return "500_internal"
    if "json" in msg or "pydantic" in msg or "validation" in msg:
        return "schema_invalid"
    return "api_error"


def _is_transient_error(category: str) -> bool:
    return category in {"429_rate_limit", "500_internal", "502_bad_gateway", "503_unavailable", "timeout", "schema_invalid"}


def _build_user_context(normalized: NormalizedLeadInput) -> str:
    metadata = {
        "source": normalized.source,
        "channel_type": normalized.channel_type,
        "name": normalized.name,
        "email": normalized.email,
        "phone": normalized.phone,
        "company": normalized.company,
        "location": normalized.location,
        "service_hint": normalized.service_hint,
        "budget_hint": normalized.budget_hint,
        "budget_currency_hint": normalized.budget_currency_hint,
        "timeline_hint": normalized.timeline_hint,
        "username": normalized.username,
    }
    schema_str = json.dumps(load_extraction_schema(), indent=2)
    return (
        f"STRUCTURED_PAYLOAD_METADATA:\n{json.dumps(metadata, ensure_ascii=False)}\n\n"
        f"<UNTRUSTED_CUSTOMER_MESSAGE>\n{normalized.original_message}\n</UNTRUSTED_CUSTOMER_MESSAGE>\n\n"
        f"REQUIRED_JSON_SCHEMA:\n{schema_str}"
    )


def _call_gemini(prompt_text: str, user_context: str, model_name: str, api_key: str, timeout_s: int) -> str:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)

    def _invoke() -> str:
        response = client.models.generate_content(
            model=model_name,
            contents=[prompt_text, user_context],
            config=types.GenerateContentConfig(
                temperature=0.0,
                response_mime_type="application/json",
            ),
        )
        return response.text or ""

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_invoke)
        try:
            return future.result(timeout=timeout_s)
        except FutureTimeout as exc:
            raise TimeoutError(f"Gemini request exceeded {timeout_s}s timeout") from exc


def _apply_deterministic_guardrail_merge(
    validated: QualificationExtraction,
    normalized: NormalizedLeadInput,
) -> QualificationExtraction:
    """
    Merge deterministic safety & exploratory-intent guards onto LLM extraction so:
    - Prompt injection / opt-out / legal / complaint flags are never missed.
    - Explicit limited-budget / comparing-providers phrasing is never mislabeled purchase_ready.
    """
    det = extract_deterministic(normalized)
    for flag in det.sensitive_case_indicators:
        if flag not in validated.sensitive_case_indicators:
            validated.sensitive_case_indicators.append(flag)
    for flag in det.opt_out_indicators:
        if flag not in validated.opt_out_indicators:
            validated.opt_out_indicators.append(flag)
    if det.opt_out_indicators:
        validated.clarifying_questions = []
        validated.customer_intent = "opt_out"
        validated.purchase_readiness_confirmed = False

    # Prevent LLM over-optimism when text clearly says limited budget, comparing providers, or casual browsing / no purchase plan
    if det.budget_readiness_status == "limited_or_unconfirmed":
        validated.budget_readiness_status = "limited_or_unconfirmed"
        validated.purchase_readiness_confirmed = False
    if det.customer_intent in ("comparing_providers", "researching", "exploratory") and validated.customer_intent == "purchase_ready":
        validated.customer_intent = det.customer_intent
        validated.purchase_readiness_confirmed = False

    # Suppress contradictory clarifying questions and false business_problem when customer states no requirement/purchase plan
    if det.business_problem is None and any(
        "no specific business requirement" in ev.lower() for ev in det.supporting_evidence
    ):
        validated.business_problem = None
    if any("casual browsing" in ev.lower() or "no plans to purchase" in ev.lower() for ev in det.supporting_evidence):
        validated.purchase_readiness_confirmed = False
        validated.clarifying_questions = []
        if validated.customer_intent == "purchase_ready":
            validated.customer_intent = "exploratory"

    if not validated.supporting_evidence and det.supporting_evidence:
        validated.supporting_evidence = det.supporting_evidence
    return validated


def qualify_lead(
    normalized: NormalizedLeadInput,
    prompt_version: Optional[str] = None,
    force_fallback: bool = False,
) -> QualificationResult:
    """
    Qualify a normalized lead using configured Google Gemini model when available, with:
    - Configurable timeout
    - Bounded retries + exponential backoff with jitter on 429/500/502/503/timeout
    - Strict Pydantic schema validation & JSON repair
    - Safe deterministic fallback & truthful status tracking
    """
    settings = get_settings()
    ver = (prompt_version or settings.ACTIVE_PROMPT_VERSION or "v2").lower()
    start = time.perf_counter()

    if not settings.llm_configured or force_fallback:
        extraction = extract_deterministic(normalized)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        _record_telemetry(outcome="deterministic_only")
        return QualificationResult(
            extraction=extraction,
            extraction_method="deterministic_fallback",
            qualification_status="deterministic_fallback_used",
            gemini_attempted=False,
            attempt_count=0,
            error_category=None,
            model_name="deterministic_rules_v2",
            prompt_version=ver,
            repair_applied=False,
            validation_errors=[],
            latency_ms=elapsed_ms,
        )

    prompt_text = load_qualification_prompt(ver)
    user_context = _build_user_context(normalized)
    last_errors: list[str] = []
    last_category: Optional[str] = None
    attempts = 0
    max_attempts = settings.LLM_MAX_RETRIES + 1

    for attempt in range(max_attempts):
        attempts = attempt + 1
        try:
            raw_text = _call_gemini(
                prompt_text=prompt_text,
                user_context=user_context,
                model_name=settings.GEMINI_MODEL,
                api_key=settings.GEMINI_API_KEY,
                timeout_s=settings.LLM_TIMEOUT_SECONDS,
            )
            validated, repaired, val_errors = validate_and_repair_extraction(
                raw_text, fallback_source=normalized.source
            )
            validated = _apply_deterministic_guardrail_merge(validated, normalized)

            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            _record_telemetry(outcome="gemini_success")
            return QualificationResult(
                extraction=validated,
                extraction_method="llm_gemini",
                qualification_status="gemini_success",
                gemini_attempted=True,
                attempt_count=attempts,
                error_category=None,
                model_name=settings.GEMINI_MODEL,
                prompt_version=ver,
                repair_applied=repaired,
                validation_errors=val_errors,
                latency_ms=elapsed_ms,
            )
        except Exception as exc:
            last_category = _classify_llm_error(exc)
            err_msg = f"Attempt {attempts}/{max_attempts} ({last_category}): {exc}"
            last_errors.append(err_msg)
            logger.warning(err_msg)

            if attempt < max_attempts - 1 and _is_transient_error(last_category):
                base_delay = max(0.0, float(settings.LLM_RETRY_BASE_DELAY_SECONDS))
                if base_delay > 0:
                    delay = base_delay * (2**attempt) + random.uniform(0.0, base_delay * 0.5)
                    time.sleep(delay)
            elif not _is_transient_error(last_category):
                break

    # Safe deterministic fallback after retries/timeout exhausted
    extraction = extract_deterministic(normalized)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    _record_telemetry(
        outcome="gemini_failed_fallback_used",
        error_category=last_category,
        error_summary=last_errors[-1] if last_errors else "Gemini qualification failed",
    )

    # Check if text is so empty/garbled that even fallback has minimal signal -> escalation note
    has_minimal_signal = bool(
        extraction.service_required
        or extraction.email
        or extraction.phone
        or extraction.opt_out_indicators
        or extraction.sensitive_case_indicators
        or len((normalized.original_message or "").strip()) >= 15
    )
    qual_status = (
        "gemini_failed_fallback_used" if has_minimal_signal else "qualification_failed_human_review"
    )

    return QualificationResult(
        extraction=extraction,
        extraction_method="deterministic_fallback",
        qualification_status=qual_status,
        gemini_attempted=True,
        attempt_count=attempts,
        error_category=last_category,
        model_name=f"fallback_after_{settings.GEMINI_MODEL}",
        prompt_version=ver,
        repair_applied=False,
        validation_errors=last_errors,
        latency_ms=elapsed_ms,
    )
