# Mini Product Requirements Document (PRD) — LeadFlow AI

## 1. Problem Statement
Technology-services agencies receive inbound enquiries across fragmented channels (Instagram DMs, comments, lead forms, and website enquiry forms). Manual triage delays responses to purchase-ready buyers, creates duplicate CRM records when prospects message across channels, conflates stated budgets with genuine buying readiness, and creates compliance risks when opt-out or legal/complaint enquiries receive automated replies.

## 2. Target Users
- **Sales / Solutions Coordinators**: Review prioritized Hot/Warm leads, confirm consultation requests, and tailor educational follow-ups.
- **Customer Support / Escalation Leads**: Manage sensitive complaints, legal threats, human requests, contradictions, and low-confidence cases.
- **AI Operations / Engineering Leads**: Monitor Gemini vs. fallback execution telemetry, prompt versions, evaluation metrics, and error queues.

## 3. Product Goals
1. Automate **Capture → Qualify → Store → Score → Act** across simulated Instagram and Website webhooks.
2. Separate probabilistic AI extraction (`purchase_readiness_confirmed`, `budget_readiness_status`, intent taxonomy) from deterministic business rules, scoring, and compliance guardrails.
3. Consolidate cross-channel customer identities into one auditable SQLite CRM record.
4. Guarantee zero silent failures via bounded retries with exponential backoff, deterministic fallback, idempotency keys, and an Error Queue.

## 4. Functional Requirements
- Dual webhook adapters (`POST /webhooks/instagram`, `POST /webhooks/website`) normalized to `NormalizedLeadInput`.
- Configured Google Gemini qualification with strict Pydantic validation (`extra="forbid"`), JSON repair, retries (429/500/502/503/timeout), and deterministic fallback.
- Cross-channel deduplication (normalized email, phone, social IDs) without losing source provenance.
- Calibrated 100-point scoring distinguishing approved vs. unconfirmed/limited budgets + exploratory intent cap + quality-weighted confidence.
- Enforceable status state machine (`New`, `Qualifying`, `Scored`, `Follow-up Sent`, `Handed Over`, `Closed`, `Opted-out`).
- Guarded simulated follow-up engine (educational Warm follow-ups, consultation invites without fabricated calendar slots, max-3 cap, min interval, opt-out suppression, dead-letter queue).
- Enterprise React + TypeScript Dashboard clearly distinguishing live SQLite/Gemini state from simulated channel/delivery actions.

## 5. Automated vs. Human Responsibilities
| Automated (LeadFlow AI) | Human Operator |
| :--- | :--- |
| Normalization, idempotency, cross-channel merge | Confirming live Google Meet / Teams meeting availability |
| Intent, readiness, and structured evidence extraction | Resolving complaints, legal threats, and human handovers |
| Deterministic 100-pt scoring, confidence, and guardrails | Reviewing contradictory or low-confidence extractions |
| `[SIMULATED]` template outreach (capped at 3) & error queueing | Managing dead-letter items and final commercial proposals |

## 6. Success Metrics & Risk Mitigations
- **Metrics**: Hot-lead recall, overall category accuracy, routing correctness, 100% opt-out/guardrail compliance, 100% idempotency & deduplication accuracy.
- **Risks & Mitigations**: Prompt injection → untrusted-data boundaries + deterministic scoring; LLM 503/timeout → exponential backoff + deterministic fallback; exploratory budget inflation → `budget_readiness_status` calibration and exploratory cap.
