# LeadFlow AI — End-to-End Agentic Workflow Diagram

```mermaid
flowchart TD
    IG["Simulated Instagram Webhook<br/>(DM / Comment / Lead Form)"] --> ING["Lead Ingestion Service<br/>(POST /webhooks/instagram)"]
    WEB["Website Lead Form Webhook<br/>(POST /webhooks/website)"] --> ING2["Lead Ingestion Service"]

    ING --> NORM["Payload Normalization Service<br/>(Canonical NormalizedLeadInput)"]
    ING2 --> NORM

    NORM --> IDEM{"Duplicate event_id<br/>in webhook_events?"}
    IDEM -- "Yes" --> IGN["Ignore Idempotently<br/>+ Audit Log"]
    IDEM -- "No" --> QUAL["AI Qualification Agent<br/>(Configured Gemini Model)"]

    QUAL --> VAL{"Pydantic Validation<br/>& JSON Repair"}
    VAL -- "Transient 429/500/502/503/<br/>Timeout / Invalid JSON" --> RETRY["Bounded Retries +<br/>Exponential Backoff w/ Jitter"]
    RETRY -- "Exhausted / Key Missing" --> FB["Conservative Deterministic Fallback<br/>(Truthful Telemetry Logged)"]
    VAL -- "Valid" --> MERGE_GUARD["Merge Deterministic Safety<br/>& Anti-Injection Guards"]
    MERGE_GUARD --> DEDUP
    FB --> DEDUP

    DEDUP["Lead Deduplication Service<br/>(Email -> Phone -> IG Sender/Username)"] --> CRM["SQLite CRM Persistence<br/>(leads, lead_sources, qualifications)"]

    CRM --> SCORE["Deterministic 100-Pt Scoring Engine<br/>(Approved vs Stated vs Limited Budget + Intent Cap)"]
    SCORE --> GUARD["Confidence & Risk Guardrail Engine<br/>(Opt-out, Injection, Complaints, Contradictions, Low Conf)"]

    GUARD -- "Opt-out Detected" --> OPT["Status: Opted-out<br/>Suppress All Automated Outreach"]
    GUARD -- "Sensitive / Human Req /<br/>Injection / Contradiction / Low Conf" --> HO["Human Handover Service<br/>Status: Handed Over -> Dashboard Queue"]
    GUARD -- "Warm Exploratory / Comparing" --> EDU["Status: Follow-up Sent<br/>[SIMULATED] Educational Follow-up"]
    GUARD -- "Missing Core Info & Not Hot" --> CLAR["Status: Qualifying<br/>Ask <=2 Non-Repeating Questions"]
    GUARD -- "Qualified & Safe" --> ACT["Action & Follow-up Engine<br/>(Hot: [SIMULATED] Meet/Teams Invite | Cold: Nurture)"]

    EDU --> DELIV{"Simulated Delivery<br/>(Max 3 msgs, Min Interval, Idempotency)"}
    ACT --> DELIV
    CLAR --> DELIV
    DELIV -- "Success" --> SENT["Update Activity & Masked Audit Logs"]
    DELIV -- "Failure after Retries" --> ERRQ["Error Queue (error_queue table)<br/>Retryable -> Dead-Letter on Exhaustion"]

    CRM -. "Unhandled Stage Exception" .-> ERRQ
```
