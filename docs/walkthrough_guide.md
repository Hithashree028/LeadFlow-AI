# LeadFlow AI — 30-Minute Technical Walkthrough Guide

> **Note**: This guide is for the live 30-minute engineering interview & architecture deep-dive (separate from the 3–5 minute product demo video).

## 1. Architecture & Design Philosophy (5 mins)
- **Core Principle**: Separate probabilistic AI extraction (`backend/app/agents/`) from deterministic business rules (`scoring/engine.py`, `guardrails/engine.py`, `services/status_manager.py`, `automation/followup_engine.py`, `services/deduplication.py`).
- **End-to-End Pipeline**: `POST /webhooks/{instagram|website}` → `normalization.py` → `webhook_events` idempotency check → `qualifier.py` (configured Gemini model with timeout, exponential backoff + jitter on 429/500/502/503/timeout, JSON repair, and conservative deterministic fallback) → `deduplication.py` → SQLite CRM → `scoring/engine.py` → `guardrails/engine.py` → `followup_engine.py` or `handover_service.py`.

## 2. Deep-Dive on Repaired & Hardened Modules (12 mins)
- **Qualification & Intent Taxonomy (`lead_schemas.py`, `qualifier.py`, `fallback_extractor.py`, `schema_repair.py`)**:
  - 15-value intent taxonomy distinguishing `purchase_ready` from `researching`, `exploratory`, `comparing_providers`, `information_seeking`, `requesting_quote`, `requesting_consultation`, `complaint`, `legal_threat`, `human_request`, `opt_out`, `spam_or_irrelevant`.
  - Added `budget_readiness_status` (`approved`, `stated_unconfirmed`, `limited_or_unconfirmed`, `not_specified`), `purchase_readiness_confirmed`, and `supporting_evidence`.
  - Thread-safe `_RUNTIME_TELEMETRY` tracks real `llm_success_count`, `llm_failure_count`, `fallback_used_count`, `last_provider_outcome`, and `last_error_category` — never displaying "Gemini Live" solely from key presence.
- **Evidence-Based Scoring Calibration (`scoring/engine.py`)**:
  - Fixed the critical bug where any `budget >= 50,000` gave full `25/25` budget readiness. Now `limited_or_unconfirmed` receives partial points (`8/25` max), `stated_unconfirmed` receives `12–16/25`, and `25/25` requires confirmed commercial readiness (`approved` or explicit buying commitment).
  - Exploratory-intent Hot cap (`<= 74` Warm) prevents exploratory/comparing leads from auto-routing to aggressive consultation invites.
  - Emits per-category `category_evidence`, `missing_evidence`, `contradictions`, `recommended_next_action`, and quality-weighted `confidence`.
- **Guardrails & Reliability (`guardrails/engine.py`, `followup_engine.py`, `error_queue_service.py`)**:
  - Detects contradictory extraction signals (`contradictory_signals`) and incomplete qualifications (`qualification_incomplete`), escalating to `Handed Over`.
  - Enforces opt-out suppression even across manual retries, max-3 outreach cap, minimum follow-up interval, idempotency keys, and `dead_letter` transition on retry exhaustion.

## 3. Database & Privacy (4 mins)
- 10 SQLite tables via SQLAlchemy 2.0 (`db_models.py`) with `PRAGMA foreign_keys=ON` and WAL mode.
- PII (`email`, `phone`) is masked via `utils/masking.py` in structured logs, follow-up recipient previews, and `audit_logs.masked_summary`.

## 4. Evaluation Harness & Honest Benchmarking (4 mins)
- 36 labelled synthetic test cases across all 7 categories (`evaluation/dataset/synthetic_leads.json`) evaluated in an isolated temporary SQLite database.
- Measures all 15 dimensions (category accuracy, confusion matrix, per-class precision/recall, Hot recall, extraction accuracy, routing, deduplication, idempotency, guardrails, handover, follow-ups, latency, Gemini vs fallback counts, cost notes) plus live Prompt V1 vs V2 comparison when credentials are active.

## 5. Likely Technical Interview Q&A (5 mins)
- **Q: How did you fix the exploratory-vs-purchase-ready failure case (Priya Nair)?**
  - *A*: Previously, Gemini timed out/503'd and fallback treated any service + timeline/budget hint as `purchase_ready` and `budget >= 50000` as `25/25`. We separated `budget_readiness_status` (`limited_or_unconfirmed` vs `stated_unconfirmed` vs `approved`) and `purchase_readiness_confirmed`, taught both Gemini prompts and deterministic fallback to recognize `"comparing providers"`, `"exploring"`, `"limited budget"`, and `"share more information"`, calibrated partial budget scoring, added an exploratory Hot cap, and routed Warm exploratory leads to educational `warm_followup`.
- **Q: How does your system behave during a Gemini 503 or rate limit spike?**
  - *A*: `qualifier.py` classifies transient errors (`429`, `500`, `502`, `503`, `timeout`, `schema_invalid`), executes bounded retries with exponential backoff + jitter (`LLM_RETRY_BASE_DELAY_SECONDS * 2**attempt + jitter`), and falls back cleanly to deterministic extraction while logging `gemini_failed_fallback_used` and updating runtime telemetry.
- **Q: How do you avoid merging unrelated people during cross-channel deduplication?**
  - *A*: Matching strictly follows deterministic unique identifiers in priority order: `email_normalized` -> `phone_normalized` -> `(source, sender_id)` -> `(source, username)`. It never merges on ambiguous names or company names.
