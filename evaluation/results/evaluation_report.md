# LeadFlow AI — Evaluation Report

- **Dataset Size**: 36 synthetic cases (7 categories)
- **Primary Execution Mode**: `deterministic_fallback`
- **Overall Score Category Accuracy**: 97.2%
- **Hot-Lead Recall**: 100.0%
- **Field Extraction Accuracy**: 100.0%
- **Routing Correctness**: 94.4%
- **Guardrail / Handover / Follow-up Correctness**: 100.0% / 100.0% / 96.4%
- **Duplicate & Idempotency Correctness**: 100.0% / 100.0%
- **Gemini vs Fallback Usage**: 0 Gemini / 35 Fallback
- **Average End-to-End Latency**: 8.22 ms

## Per-Class Metrics

| Class | Precision | Recall | F1 | Support |
| :--- | :---: | :---: | :---: | :---: |
| Hot | 1.000 | 1.000 | 1.000 | 10 |
| Warm | 0.900 | 1.000 | 0.947 | 9 |
| Cold | 1.000 | 0.941 | 0.970 | 17 |

## Methodology & Limitations

- Executed in an isolated temporary SQLite database (`eval_*_temp.db`) so CRM data in `backend/data/leadflow.db` is never touched.
- Zero external API cost in deterministic fallback mode.
- Prompt V1 vs V2 comparison results are recorded in `prompt_comparison.csv`.
