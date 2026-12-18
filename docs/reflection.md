# Engineering Reflection — LeadFlow AI

## Limitations
- **Simulated Channel & Messaging Integrations**: Instagram webhooks, outbound emails, and Google Meet/Microsoft Teams booking invitations are simulated locally in SQLite rather than connected to live Meta Graph API webhooks or an external SMTP/calendar server.
- **Free-Tier LLM Rate Limits & Transient Outages**: During live evaluation against the configured Gemini model (`gemini-3.5-flash-lite`), the provider's 15 RPM free-tier ceiling and occasional `503 UNAVAILABLE` spikes caused latency variance and triggered retries/fallback when unpaced.
- **Synthetic Evaluation Scale**: The evaluation harness uses 36 labelled synthetic cases rather than historical production CRM tickets.

## Design Decisions, Failures & Improvements
1. **Separating Extraction from Deterministic Rules**: When Gemini or the fallback previously inferred `purchase_ready` solely because a numeric budget (`₹50,000`), phone, and service existed (the Priya Nair failure case), the lead was misclassified as Hot (`82/100`) and routed to a consultation invite. We fixed this by introducing `budget_readiness_status` (`approved`, `stated_unconfirmed`, `limited_or_unconfirmed`, `not_specified`), `purchase_readiness_confirmed`, an expanded 15-value intent taxonomy, partial budget scoring, and an exploratory Hot cap (`<= 74` Warm) routed to educational `warm_followup`.
2. **Gemini Resilience & Truthful Telemetry**: We added bounded retries with exponential backoff + jitter (`429`, `500`, `502`, `503`, `timeout`, `schema_invalid`), strict Pydantic `extra="forbid"` repair, and thread-safe runtime telemetry so the UI never claims "Gemini Live" merely from an API key's presence.
3. **Reliability & Latency Trade-offs**: Deterministic fallback completes in ~9–21 ms per lead with zero external cost, while live Gemini calls average ~5–6 s including network/retry overhead. Pairing both guarantees zero dropped leads during LLM outages.

## Future Improvements
- Connect live Meta Instagram Graph API webhook signature verification (`X-Hub-Signature-256`) and OAuth SMTP/Calendar providers.
- Add Alembic migrations for PostgreSQL production deployment.
- Track token usage headers where provider tiers expose exact USD billing metrics.
