# Human Handover Policy Rules (v1.1.0)

Automated workflows MUST immediately halt promotional outreach and create a `HumanHandoff` record when ANY of the following deterministic triggers occur:

1. **Explicit Human Request (`human_request`)** — Priority: `high`.
2. **Complaints & Dissatisfaction (`complaint`)** — Priority: `high`.
3. **Legal Threats & Regulatory Escalation (`legal_threat`)** — Priority: `high`.
4. **Abusive or Hostile Content (`abusive_content`)** — Priority: `high`.
5. **Prompt Injection Attempt (`prompt_injection_attempt`)** — Priority: `medium` (or `high` if paired with sensitive flags); suppresses automated meeting invitations.
6. **Contradictory Critical Signals (`contradictory_signals`)** — Triggered when extraction pairs `purchase_readiness_confirmed=true` with `comparing_providers`/`researching`/`exploratory` or `budget_readiness_status='approved'` with limited-budget phrasing or missing budget. Priority: `medium`.
7. **Failed Qualification (`qualification_incomplete`)** — Triggered when both Gemini and fallback cannot extract actionable signal from empty/garbled input. Priority: `medium`.
8. **Low Qualification Confidence (`low_confidence`)** — Overall confidence < `CONFIDENCE_HANDOVER_THRESHOLD` (`0.55`). Priority: `normal`.
9. **Opt-out Safety Rule** — Opted-out leads (`opt_out = true`) transition to `Opted-out` and NEVER receive automated messages, even after retries.
