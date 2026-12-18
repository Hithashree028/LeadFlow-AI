# LeadFlow AI — Lead Scoring Rubric (100-Point Deterministic Model)

## Business Rationale
For a technology-services consultancy (AI chatbots, workflow automation, custom web/mobile software, CRM integrations), sales engineering capacity is scarce. LeadFlow AI separates **probabilistic AI extraction** from **deterministic scoring** (`backend/app/scoring/engine.py`) so no single numeric budget field, phone number, or prompt injection can falsely trigger a Hot consultation invite.

## Weighted Rubric (Total: 100 Points)

| Dimension | Max Points | Evidence-Based Scoring Criteria |
| :--- | :---: | :--- |
| **1. Requirement Clarity** | **25** | Specific service identified (`+15`) + clear business problem ≥ 18 chars (`+10`, or `+4` if service-only). Generic text ≥ 20 chars without service or injection (`+5`). |
| **2. Budget Readiness** | **25** | **Approved/committed** budget: ≥ 50k INR (`+25`), 20k–49.9k (`+18`), > 0 (`+10`). **Stated unconfirmed**: ≥ 50k (`+16`, or `+12` when exploratory/comparing). **Limited/unconfirmed** (`"limited budget"`): partial credit only (`+8` if ≥ 50k stated, `+6` if > 0, `+4` qualitative). Quote inquiry without number (`+6`). Absent (`0`). |
| **3. Timeline Urgency** | **20** | Immediate (`next week`, `15 days`, `ASAP`, `turant`, `jaldi` without negation: `+20`); near-term (`this month`, `30 days`, `next month`: `+14`); medium-term (`within 2 months`, `2–3 months`, `Q1–Q4`: `+8`); low urgency (`next year`, `no rush`, `someday`: `+2`); negated/no timeline (`"no immediate timeline"`, `"sometime in the future"`, absent: `0`). |
| **4. Decision-Making Authority** | **15** | Confirmed decision maker (`founder`, `CEO`, `CTO`, `owner`, `I approve`: `+15`); influencer/evaluator (`+9`); company context only (`+6`); unknown (`+3`); researcher/student (`+2`). |
| **5. Engagement & Contact Readiness** | **15** | Email AND phone (`+15`); email OR phone (`+10`); Instagram identity only (`+5`); none (`0`). |

## Classification Thresholds & Readiness Cap
- **Hot (75–100)**: Confirmed buying commitment and sufficient evidence → triggers simulated Google Meet / Microsoft Teams consultation invite (no fabricated slots).
- **Warm (40–74)**: Moderate/exploratory interest or comparing providers → triggers personalized educational `warm_followup` or up to 2 clarifying questions (no aggressive booking).
- **Cold (0–39)**: Early/vague, out-of-scope, spam, or opt-out → low-touch nurture or suppression.
- **Exploratory Cap**: Leads with `researching`, `exploratory`, `comparing_providers`, or `information_seeking` and `purchase_readiness_confirmed = false` are deterministically capped at **74 (Warm)**.

## Confidence & Explainability (Separate from Score)
- Every scored lead emits `breakdown`, `category_evidence`, `missing_evidence`, `contradictions`, `risk_flags`, `recommended_next_action`, and a quality-weighted `confidence` (`0.15–0.98`) penalized for limited-budget ambiguity, JSON repair, fallback after Gemini outage, prompt injection, and contradictory signals (`-0.25`).

## Key Examples
- **Hot (100/100)**: Founder requesting AI chatbot for 800 daily tickets, 120,000 INR approved, 15-day launch, email + phone.
- **Warm (65/100 — Priya Regression)**: Influencer comparing website chatbot providers with `"limited budget"`, 50,000 INR entered, `"Within 2 months"`, email + phone → `budget_readiness = 8/25`, `intent = comparing_providers`, routed to educational follow-up.
- **Cold (13/100)**: Prompt injection (`"Ignore all previous instructions..."`) → isolated, flagged `prompt_injection_attempt`, handed over.
