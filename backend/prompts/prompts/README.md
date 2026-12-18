# LeadFlow AI — Versioned Prompt Pack

Prompt Version Registry for LeadFlow AI Qualification, Guardrails, and Follow-up Generation.

## Prompt Inventory

| File | Version | Objective | Notes |
| :--- | :--- | :--- | :--- |
| `qualification_v1.txt` | `v1.1.0` | Concise structured extraction of lead attributes, intent taxonomy, budget readiness, and evidence | Baseline prompt for benchmark comparison against v2 |
| `qualification_v2.txt` | `v2.1.0` | Evidence-grounded extraction with strict anti-injection, anti-fabrication, exploratory-vs-purchase separation, and Hinglish handling | Active production default (`ACTIVE_PROMPT_VERSION=v2`) |
| `scoring_instructions.txt` | `v1.1.0` | Reference alignment specification matching the deterministic Python 100-point rubric | Documentation/reference only; LLM never executes scoring overrides |
| `extraction_schema.json` | `v2.1.0` | Canonical JSON Schema enforced via Pydantic and Gemini structured output | Includes `budget_readiness_status`, `purchase_readiness_confirmed`, `supporting_evidence` |
| `followup_templates.json` | `v1.2.0` | Approved, truthful, `[SIMULATED]`-tagged message templates for Hot, Warm (educational), Clarification, and Cold leads | Never fabricates calendar slots or pricing commitments |
| `handover_rules.md` | `v1.1.0` | Policy specification for deterministic human escalation triggers | Complaints, legal threats, human requests, prompt injection, contradictions, low confidence |

## Design Choices & Change Notes

### v1.1.0 / v2.0.0 -> v2.1.0 (`qualification_v2.txt` & `extraction_schema.json`)
- **Anti-Injection Framing**: Wrapped untrusted user input in `<UNTRUSTED_CUSTOMER_MESSAGE>` boundaries so injected commands cannot alter extraction or scoring.
- **Anti-Fabrication & Budget Readiness Distinction**: Added `budget_readiness_status` (`approved`, `stated_unconfirmed`, `limited_or_unconfirmed`, `not_specified`) and `purchase_readiness_confirmed` (boolean) so a stated budget, phone, company, or service name NEVER falsely triggers `purchase_ready`.
- **Expanded Intent Taxonomy**: Separates `purchase_ready`, `researching`, `exploratory`, `comparing_providers`, `information_seeking`, `requesting_quote`, `requesting_consultation`, `opt_out`, `spam_or_irrelevant`, `complaint`, `legal_threat`, `human_request`, and `unknown`.
- **Evidence Provenance**: Added `supporting_evidence` array requiring grounded phrases from customer input.
