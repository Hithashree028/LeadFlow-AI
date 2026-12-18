# LeadFlow AI — Failure Analysis

Evaluated **36** labelled synthetic cases in `deterministic_fallback` mode.
- Category Accuracy: **97.2%**
- Hot-Lead Recall: **100.0%**
- Routing Correctness: **94.4%**
- Guardrail Correctness: **100.0%**
- Duplicate & Idempotency Correctness: **100.0% / 100.0%**

## Misclassified / Misrouted Cases (Reported Honestly)

- **eval_cold_02** (cold): expected `Cold/qualifying`, got `Cold/followup_sent` (score=20, conf=0.68, intent=exploratory, method=deterministic_fallback). Message: _Just exploring AI trends for next year, no active project or budget right now._
- **eval_ambig_04** (ambiguous_incomplete): expected `Cold/qualifying`, got `Warm/qualifying` (score=44, conf=0.77, intent=exploratory, method=deterministic_fallback). Message: _Looking for an ecommerce website. Budget is flexible, let us discuss._
- **eval_ambig_05** (ambiguous_incomplete): expected `Cold/qualifying`, got `Cold/handover` (score=18, conf=0.49, intent=information_seeking, method=deterministic_fallback). Message: _Interested! DM details please._
