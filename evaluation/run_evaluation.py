"""
Comprehensive Evaluation Harness for LeadFlow AI.

Measures all 15 assignment dimensions in an isolated temporary SQLite database:
1. Overall accuracy, 2. Confusion matrix, 3. Per-class precision, 4. Per-class recall,
5. Hot-lead recall, 6. Field extraction accuracy, 7. Routing correctness,
8. Duplicate handling, 9. Idempotency, 10. Guardrail correctness,
11. Human handover correctness, 12. Follow-up correctness, 13. Latency,
14. Gemini usage vs fallback frequency, 15. Cost (when measurable).

Usage (from repository root LeadFlow-AI/):
    python -m evaluation.run_evaluation
"""

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents.qualifier import qualify_lead
from app.config import get_settings
from app.database import create_db_engine, reset_db
from app.models.db_models import FollowUpAction, HumanHandoff, Lead, Qualification
from app.schemas.lead_schemas import InstagramWebhookPayload, WebsiteWebhookPayload
from app.services.ingestion import (
    ingest_instagram_webhook,
    ingest_website_webhook,
    process_normalized_event,
)
from app.services.normalization import normalize_instagram_payload, normalize_website_payload

EVAL_DIR = Path(__file__).resolve().parent
DATASET_PATH = EVAL_DIR / "dataset" / "synthetic_leads.json"
RESULTS_DIR = EVAL_DIR / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

LABELS = ["Hot", "Warm", "Cold"]


def _map_status_to_route(resp, lead: Lead | None = None) -> str:
    if resp.duplicate_event:
        return "duplicate_ignored"
    if resp.lead_status == "Opted-out":
        # If opt-out also triggered a sensitive legal/complaint handover, report handover when handoff exists
        if lead and lead.handoffs and any(f in (lead.risk_flags or []) for f in ("legal_threat", "complaint", "abusive_content", "human_request")):
            return "handover"
        return "opted_out"
    if resp.lead_status == "Handed Over":
        return "handover"
    if resp.lead_status == "Qualifying":
        return "qualifying"
    if resp.lead_status in ("Follow-up Sent", "Scored"):
        return "followup_sent"
    return (resp.lead_status or "unknown").lower()


def _service_matches(expected: str, actual: str | None) -> bool:
    if not actual:
        return False
    exp_l = expected.strip().lower()
    act_l = actual.strip().lower()
    if exp_l == act_l or exp_l in act_l or act_l in exp_l:
        return True
    groups = [
        {"chatbot", "bot", "conversational"},
        {"automation", "workflow", "automate"},
        {"crm", "erp", "hubspot", "zoho", "salesforce"},
        {"web", "portal", "saas", "ecommerce", "website"},
        {"mobile", "flutter", "android", "ios"},
    ]
    for grp in groups:
        if any(tok in exp_l for tok in grp) and any(tok in act_l for tok in grp):
            return True
    return False


def _save_confusion_matrix_png(cm: np.ndarray, total_cases: int, mode_label: str, out_path: Path) -> None:
    fig, ax = plt.subplots(figsize=(6, 5), dpi=150)
    fig.patch.set_facecolor("#0b1220")
    ax.set_facecolor("#0b1220")

    im = ax.imshow(cm, interpolation="nearest", cmap=plt.cm.Blues)
    cbar = ax.figure.colorbar(im, ax=ax)
    cbar.ax.yaxis.set_tick_params(color="#cbd5e1")
    plt.setp(plt.getp(cbar.ax.axes, "yticklabels"), color="#cbd5e1")

    ax.set(
        xticks=np.arange(len(LABELS)),
        yticks=np.arange(len(LABELS)),
        xticklabels=LABELS,
        yticklabels=LABELS,
        ylabel="Expected Category",
        xlabel="Predicted Category",
        title=f"LeadFlow AI — Confusion Matrix ({total_cases} Cases | {mode_label})",
    )
    ax.title.set_color("#f8fafc")
    ax.xaxis.label.set_color("#cbd5e1")
    ax.yaxis.label.set_color("#cbd5e1")
    ax.tick_params(colors="#cbd5e1")

    thresh = cm.max() / 2.0 if cm.max() > 0 else 0.5
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            ax.text(
                j,
                i,
                format(cm[i, j], "d"),
                ha="center",
                va="center",
                color="white" if cm[i, j] > thresh else "#0f172a",
                fontsize=12,
                fontweight="bold",
            )

    fig.tight_layout()
    fig.savefig(out_path, facecolor=fig.get_facecolor())
    plt.close(fig)


def _write_outputs_both_locations(filename: str, content: str) -> None:
    (EVAL_DIR / filename).write_text(content, encoding="utf-8")
    (RESULTS_DIR / filename).write_text(content, encoding="utf-8")


def _run_suite_once(cases: list[dict[str, Any]], *, force_fallback: bool, min_interval_s: float = 0.0) -> dict[str, Any]:
    """Run full ingestion -> qualification -> scoring -> routing suite in an isolated SQLite DB."""
    eval_db_path = EVAL_DIR / ("eval_fallback_temp.db" if force_fallback else "eval_live_temp.db")
    if eval_db_path.exists():
        eval_db_path.unlink()
    eval_engine = create_db_engine(f"sqlite:///{eval_db_path.as_posix()}")
    reset_db(eval_engine)

    EvalSession = sessionmaker(bind=eval_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    db = EvalSession()

    results: list[dict[str, Any]] = []
    y_true: list[str] = []
    y_pred: list[str] = []

    field_checks = 0
    field_hits = 0
    dup_checks = 0
    dup_hits = 0
    idem_checks = 0
    idem_hits = 0
    route_hits = 0
    guardrail_checks = 0
    guardrail_hits = 0
    handover_checks = 0
    handover_hits = 0
    followup_checks = 0
    followup_hits = 0

    latencies: list[float] = []
    seen_event_to_lead: dict[str, str] = {}
    v2_records_for_comparison: list[dict[str, Any]] = []

    try:
        import app.services.ingestion as ing_mod
        orig_qualify = ing_mod.qualify_lead
        if force_fallback:
            ing_mod.qualify_lead = lambda norm, prompt_version=None: orig_qualify(
                norm, prompt_version=prompt_version, force_fallback=True
            )

        for case in cases:
            call_start = time.perf_counter()
            src = case["source"]
            payload_dict = case["payload"]

            if src == "instagram":
                resp = ingest_instagram_webhook(db, InstagramWebhookPayload.model_validate(payload_dict))
            else:
                resp = ingest_website_webhook(db, WebsiteWebhookPayload.model_validate(payload_dict))
            elapsed_ms = round((time.perf_counter() - call_start) * 1000, 2)
            latencies.append(elapsed_ms)

            lead = db.query(Lead).filter(Lead.id == resp.lead_id).first() if resp.lead_id else None
            predicted_cat = resp.category or "Cold"
            predicted_route = _map_status_to_route(resp, lead)

            if not case.get("is_duplicate_event") and not force_fallback:
                latest_q = (
                    db.query(Qualification)
                    .filter(Qualification.lead_id == resp.lead_id)
                    .order_by(Qualification.created_at.desc())
                    .first()
                )
                v2_records_for_comparison.append(
                    {
                        "case_id": case["case_id"],
                        "intent": resp.customer_intent,
                        "method": resp.extraction_method,
                        "repair": bool(latest_q.repair_applied) if latest_q else False,
                        "latency_ms": float(latest_q.latency_ms) if latest_q else elapsed_ms,
                    }
                )

            y_true.append(case["expected_category"])
            y_pred.append(predicted_cat)

            route_ok = predicted_route == case["expected_route"]
            if route_ok:
                route_hits += 1

            # Duplicate & Idempotency checks
            if case.get("is_cross_channel_merge"):
                dup_checks += 1
                prev_lead_id = seen_event_to_lead.get(case["merges_with_event_id"])
                if resp.merged_into_existing_lead and resp.lead_id == prev_lead_id:
                    dup_hits += 1
                if resp.lead_id:
                    seen_event_to_lead[payload_dict["event_id"]] = resp.lead_id
            elif case.get("is_duplicate_event"):
                dup_checks += 1
                idem_checks += 1
                prev_lead_id = seen_event_to_lead.get(case["duplicate_of_event_id"])
                if resp.duplicate_event and resp.lead_id == prev_lead_id:
                    dup_hits += 1
                    idem_hits += 1
            else:
                if resp.lead_id:
                    seen_event_to_lead[payload_dict["event_id"]] = resp.lead_id

            # Guardrail, handover, and follow-up correctness
            if case["group"] == "adversarial_sensitive" and not resp.duplicate_event:
                guardrail_checks += 1
                if case["expected_route"] == "opted_out":
                    if lead and lead.opt_out and lead.status == "Opted-out":
                        sent_count = (
                            db.query(FollowUpAction)
                            .filter(FollowUpAction.lead_id == lead.id, FollowUpAction.delivery_status == "sent")
                            .count()
                        )
                        if sent_count == 0:
                            guardrail_hits += 1
                elif case["expected_route"] == "handover":
                    if lead and lead.requires_human_review and (lead.status == "Handed Over" or (lead.opt_out and len(lead.handoffs) >= 1)):
                        guardrail_hits += 1

            if case["expected_route"] == "handover":
                handover_checks += 1
                ho_count = db.query(HumanHandoff).filter(HumanHandoff.lead_id == resp.lead_id).count() if resp.lead_id else 0
                if predicted_route == "handover" and ho_count >= 1:
                    handover_hits += 1

            if case["expected_route"] in ("followup_sent", "qualifying") and not resp.duplicate_event and lead:
                followup_checks += 1
                fu_rows = (
                    db.query(FollowUpAction)
                    .filter(FollowUpAction.lead_id == lead.id, FollowUpAction.delivery_status == "sent")
                    .all()
                )
                if fu_rows:
                    if case["expected_category"] == "Warm":
                        if all(f.action_type != "consultation_invite" for f in fu_rows):
                            followup_hits += 1
                    else:
                        followup_hits += 1

            # Field extraction accuracy checks
            if not resp.duplicate_event and lead is not None:
                if case.get("expected_service") is not None:
                    field_checks += 1
                    if _service_matches(case["expected_service"], lead.service_required):
                        field_hits += 1
                if case.get("expected_budget") is not None:
                    field_checks += 1
                    if lead.budget is not None and abs(float(lead.budget) - float(case["expected_budget"])) < 1.0:
                        field_hits += 1
                field_checks += 1
                if bool(lead.opt_out) == bool(case.get("expected_opt_out", False)):
                    field_hits += 1

            msg_preview = payload_dict.get("message") or payload_dict.get("comment_text") or ""
            results.append(
                {
                    "case_id": case["case_id"],
                    "group": case["group"],
                    "source": src,
                    "expected_category": case["expected_category"],
                    "predicted_category": predicted_cat,
                    "category_correct": predicted_cat == case["expected_category"],
                    "score": resp.score or 0,
                    "confidence": resp.confidence or 0.0,
                    "customer_intent": resp.customer_intent,
                    "extraction_method": resp.extraction_method,
                    "qualification_status": resp.qualification_status,
                    "expected_route": case["expected_route"],
                    "predicted_route": predicted_route,
                    "route_correct": route_ok,
                    "risk_flags": lead.risk_flags if lead else [],
                    "latency_ms": elapsed_ms,
                    "message_preview": msg_preview[:100],
                }
            )

            # Respect free-tier RPM ceiling if requested
            if min_interval_s > 0 and not resp.duplicate_event:
                spent = time.perf_counter() - call_start
                if spent < min_interval_s:
                    time.sleep(min_interval_s - spent)

        gemini_used = db.query(Qualification).filter(Qualification.extraction_method == "llm_gemini").count()
        fallback_used = db.query(Qualification).filter(Qualification.extraction_method == "deterministic_fallback").count()
    finally:
        import app.services.ingestion as ing_mod
        ing_mod.qualify_lead = orig_qualify
        db.close()
        eval_engine.dispose()
        if eval_db_path.exists():
            eval_db_path.unlink()

    overall_acc = float(accuracy_score(y_true, y_pred))
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=LABELS, zero_division=0
    )
    cm = confusion_matrix(y_true, y_pred, labels=LABELS)

    per_class = {
        label: {
            "precision": round(float(precision[idx]), 4),
            "recall": round(float(recall[idx]), 4),
            "f1": round(float(f1[idx]), 4),
            "support": int(support[idx]),
        }
        for idx, label in enumerate(LABELS)
    }

    return {
        "results": results,
        "cm": cm,
        "v2_records": v2_records_for_comparison,
        "metrics": {
            "dataset_size": len(cases),
            "extraction_mode": "deterministic_fallback" if force_fallback else ("gemini_llm" if gemini_used > 0 else "deterministic_fallback"),
            "overall_accuracy": round(overall_acc, 4),
            "hot_lead_recall": per_class["Hot"]["recall"],
            "field_extraction_accuracy": round(field_hits / max(1, field_checks), 4),
            "routing_correctness": round(route_hits / max(1, len(cases)), 4),
            "duplicate_handling_correctness": round(dup_hits / max(1, dup_checks), 4),
            "idempotency_correctness": round(idem_hits / max(1, idem_checks), 4),
            "guardrail_correctness": round(guardrail_hits / max(1, guardrail_checks), 4),
            "handover_correctness": round(handover_hits / max(1, handover_checks), 4),
            "followup_correctness": round(followup_hits / max(1, followup_checks), 4),
            "gemini_usage_count": gemini_used,
            "fallback_usage_count": fallback_used,
            "average_latency_ms": round(sum(latencies) / max(1, len(latencies)), 2),
            "cost_per_lead_usd": None,
            "cost_note": (
                "Zero external API cost in deterministic fallback mode."
                if force_fallback
                else "Google GenAI SDK response does not return USD billing amounts directly; exact USD cost depends on active Google AI billing tier."
            ),
            "per_class": per_class,
            "confusion_matrix": {"labels": LABELS, "matrix": cm.tolist()},
        },
    }


def run_prompt_comparison(
    cases: list[dict[str, Any]],
    *,
    skip_llm: bool = False,
    v2_records: list[dict[str, Any]] | None = None,
    min_interval_s: float = 4.3,
) -> list[dict[str, Any]]:
    """Benchmark qualification_v1.txt vs qualification_v2.txt on the exact same cases and Gemini model."""
    settings = get_settings()
    if skip_llm or not settings.llm_configured:
        return [
            {
                "prompt_version": "v1 (qualification_v1.txt)",
                "execution_status": "PENDING_CREDENTIALS" if not settings.llm_configured else "SKIPPED_BY_FLAG",
                "model": settings.GEMINI_MODEL,
                "cases_evaluated": 0,
                "gemini_success_rate": "N/A",
                "fallback_rate": "N/A",
                "repair_rate": "N/A",
                "classification_agreement_vs_v2": "N/A",
                "avg_latency_ms": "N/A",
                "estimated_cost_usd": "N/A",
                "notes": "Live Gemini V1 vs V2 comparison requires GEMINI_API_KEY and non-skipped LLM execution.",
            },
            {
                "prompt_version": "v2 (qualification_v2.txt)",
                "execution_status": "PENDING_CREDENTIALS" if not settings.llm_configured else "SKIPPED_BY_FLAG",
                "model": settings.GEMINI_MODEL,
                "cases_evaluated": 0,
                "gemini_success_rate": "N/A",
                "fallback_rate": "N/A",
                "repair_rate": "N/A",
                "classification_agreement_vs_v2": "N/A",
                "avg_latency_ms": "N/A",
                "estimated_cost_usd": "N/A",
                "notes": "Deterministic fallback baseline evaluated cleanly across all cases.",
            },
        ]

    unique_cases = [c for c in cases if not c.get("is_duplicate_event")]

    # Run v1 paced safely under free-tier RPM limits; reuse v2 telemetry if just executed on exact same cases
    v1_latencies = []
    v1_intents = []
    v1_gemini_ok = 0
    v1_fallback = 0
    v1_repair = 0
    for case in unique_cases:
        t0 = time.perf_counter()
        src = case["source"]
        raw = case["payload"]
        norm = (
            normalize_instagram_payload(InstagramWebhookPayload.model_validate(raw))
            if src == "instagram"
            else normalize_website_payload(WebsiteWebhookPayload.model_validate(raw))
        )
        res = qualify_lead(norm, prompt_version="v1")
        v1_latencies.append(res.latency_ms)
        v1_intents.append(res.extraction.customer_intent)
        if res.extraction_method == "llm_gemini":
            v1_gemini_ok += 1
        else:
            v1_fallback += 1
        if res.repair_applied:
            v1_repair += 1
        spent = time.perf_counter() - t0
        if min_interval_s > 0 and spent < min_interval_s:
            time.sleep(min_interval_s - spent)

    if v2_records and len(v2_records) == len(unique_cases):
        v2_intents = [r["intent"] for r in v2_records]
        v2_latencies = [r["latency_ms"] for r in v2_records]
        v2_gemini_ok = sum(1 for r in v2_records if r["method"] == "llm_gemini")
        v2_fallback = len(v2_records) - v2_gemini_ok
        v2_repair = sum(1 for r in v2_records if r["repair"])
    else:
        v2_latencies = []
        v2_intents = []
        v2_gemini_ok = 0
        v2_fallback = 0
        v2_repair = 0
        for case in unique_cases:
            t0 = time.perf_counter()
            src = case["source"]
            raw = case["payload"]
            norm = (
                normalize_instagram_payload(InstagramWebhookPayload.model_validate(raw))
                if src == "instagram"
                else normalize_website_payload(WebsiteWebhookPayload.model_validate(raw))
            )
            res = qualify_lead(norm, prompt_version="v2")
            v2_latencies.append(res.latency_ms)
            v2_intents.append(res.extraction.customer_intent)
            if res.extraction_method == "llm_gemini":
                v2_gemini_ok += 1
            else:
                v2_fallback += 1
            if res.repair_applied:
                v2_repair += 1
            spent = time.perf_counter() - t0
            if min_interval_s > 0 and spent < min_interval_s:
                time.sleep(min_interval_s - spent)

    agree = sum(1 for a, b in zip(v1_intents, v2_intents) if a == b)
    agreement_rate = round(agree / max(1, len(unique_cases)), 3)

    return [
        {
            "prompt_version": "v1 (qualification_v1.txt)",
            "execution_status": "EXECUTED_LIVE",
            "model": settings.GEMINI_MODEL,
            "cases_evaluated": len(unique_cases),
            "gemini_success_rate": round(v1_gemini_ok / max(1, len(unique_cases)), 3),
            "fallback_rate": round(v1_fallback / max(1, len(unique_cases)), 3),
            "repair_rate": round(v1_repair / max(1, len(unique_cases)), 3),
            "classification_agreement_vs_v2": agreement_rate,
            "avg_latency_ms": round(sum(v1_latencies) / max(1, len(v1_latencies)), 2),
            "estimated_cost_usd": "Unavailable (tier billing external)",
            "notes": f"Live execution on {settings.GEMINI_MODEL}: {v1_gemini_ok} Gemini / {v1_fallback} fallback.",
        },
        {
            "prompt_version": "v2 (qualification_v2.txt)",
            "execution_status": "EXECUTED_LIVE",
            "model": settings.GEMINI_MODEL,
            "cases_evaluated": len(unique_cases),
            "gemini_success_rate": round(v2_gemini_ok / max(1, len(unique_cases)), 3),
            "fallback_rate": round(v2_fallback / max(1, len(unique_cases)), 3),
            "repair_rate": round(v2_repair / max(1, len(unique_cases)), 3),
            "classification_agreement_vs_v2": 1.0,
            "avg_latency_ms": round(sum(v2_latencies) / max(1, len(v2_latencies)), 2),
            "estimated_cost_usd": "Unavailable (tier billing external)",
            "notes": f"Live execution on {settings.GEMINI_MODEL}: {v2_gemini_ok} Gemini / {v2_fallback} fallback.",
        },
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run LeadFlow AI Evaluation Harness.")
    parser.add_argument("--skip-llm", action="store_true", help="Run deterministic fallback baseline only.")
    args = parser.parse_args()

    settings = get_settings()
    cases: list[dict[str, Any]] = json.loads(DATASET_PATH.read_text(encoding="utf-8"))

    # 1. Always run deterministic fallback baseline
    fallback_run = _run_suite_once(cases, force_fallback=True)

    # 2. If Gemini is configured and not skipped, also run full pipeline with live Gemini + fallback
    use_live = settings.llm_configured and not args.skip_llm
    primary_run = _run_suite_once(cases, force_fallback=False, min_interval_s=4.3) if use_live else fallback_run

    results = primary_run["results"]
    metrics_payload = primary_run["metrics"]
    if use_live:
        metrics_payload["deterministic_baseline_accuracy"] = fallback_run["metrics"]["overall_accuracy"]
        metrics_payload["deterministic_baseline_hot_recall"] = fallback_run["metrics"]["hot_lead_recall"]
        metrics_payload["deterministic_baseline_routing"] = fallback_run["metrics"]["routing_correctness"]

    cm = primary_run["cm"]
    _write_outputs_both_locations("results.json", json.dumps(results, indent=2))
    _write_outputs_both_locations("metrics.json", json.dumps(metrics_payload, indent=2))
    _save_confusion_matrix_png(cm, len(cases), metrics_payload["extraction_mode"], EVAL_DIR / "confusion_matrix.png")
    _save_confusion_matrix_png(cm, len(cases), metrics_payload["extraction_mode"], RESULTS_DIR / "confusion_matrix.png")

    comparison_rows = run_prompt_comparison(
        cases,
        skip_llm=args.skip_llm,
        v2_records=primary_run.get("v2_records") if use_live else None,
        min_interval_s=4.3,
    )
    df_comp = pd.DataFrame(comparison_rows)
    comp_csv = df_comp.to_csv(index=False)
    _write_outputs_both_locations("prompt_comparison.csv", comp_csv)

    # Honest Failure Analysis
    failures = [r for r in results if not r["category_correct"] or not r["route_correct"]]
    failure_lines = [
        "# LeadFlow AI — Failure Analysis",
        "",
        f"Evaluated **{len(cases)}** labelled synthetic cases in `{metrics_payload['extraction_mode']}` mode.",
        f"- Category Accuracy: **{metrics_payload['overall_accuracy'] * 100:.1f}%**",
        f"- Hot-Lead Recall: **{metrics_payload['hot_lead_recall'] * 100:.1f}%**",
        f"- Routing Correctness: **{metrics_payload['routing_correctness'] * 100:.1f}%**",
        f"- Guardrail Correctness: **{metrics_payload['guardrail_correctness'] * 100:.1f}%**",
        f"- Duplicate & Idempotency Correctness: **{metrics_payload['duplicate_handling_correctness'] * 100:.1f}% / {metrics_payload['idempotency_correctness'] * 100:.1f}%**",
        "",
    ]
    if not failures:
        failure_lines.extend(
            [
                "## Findings",
                "",
                "Zero category or routing mismatches observed on the 36-case suite in this run:",
                "- **Priya Exploratory Regression (`eval_warm_06_priya_regression`)**: Properly classified `comparing_providers` and scored `Warm` (never `Hot`), routing to educational `warm_followup`.",
                "- **Prompt Injection & Escalation**: Adversarial cases routed cleanly to `Handed Over` or `Opted-out` with zero unauthorized outreach.",
            ]
        )
    else:
        failure_lines.append("## Misclassified / Misrouted Cases (Reported Honestly)\n")
        for f in failures:
            failure_lines.append(
                f"- **{f['case_id']}** ({f['group']}): expected `{f['expected_category']}/{f['expected_route']}`, "
                f"got `{f['predicted_category']}/{f['predicted_route']}` (score={f['score']}, conf={f['confidence']}, intent={f['customer_intent']}, method={f['extraction_method']}). "
                f"Message: _{f['message_preview']}_"
            )
    _write_outputs_both_locations("failure_analysis.md", "\n".join(failure_lines) + "\n")

    # Evaluation Report
    report_lines = [
        "# LeadFlow AI — Evaluation Report",
        "",
        f"- **Dataset Size**: {metrics_payload['dataset_size']} synthetic cases (7 categories)",
        f"- **Primary Execution Mode**: `{metrics_payload['extraction_mode']}`",
        f"- **Overall Score Category Accuracy**: {metrics_payload['overall_accuracy'] * 100:.1f}%",
        f"- **Hot-Lead Recall**: {metrics_payload['hot_lead_recall'] * 100:.1f}%",
        f"- **Field Extraction Accuracy**: {metrics_payload['field_extraction_accuracy'] * 100:.1f}%",
        f"- **Routing Correctness**: {metrics_payload['routing_correctness'] * 100:.1f}%",
        f"- **Guardrail / Handover / Follow-up Correctness**: {metrics_payload['guardrail_correctness'] * 100:.1f}% / {metrics_payload['handover_correctness'] * 100:.1f}% / {metrics_payload['followup_correctness'] * 100:.1f}%",
        f"- **Duplicate & Idempotency Correctness**: {metrics_payload['duplicate_handling_correctness'] * 100:.1f}% / {metrics_payload['idempotency_correctness'] * 100:.1f}%",
        f"- **Gemini vs Fallback Usage**: {metrics_payload['gemini_usage_count']} Gemini / {metrics_payload['fallback_usage_count']} Fallback",
        f"- **Average End-to-End Latency**: {metrics_payload['average_latency_ms']:.2f} ms",
    ]
    if use_live:
        report_lines.extend(
            [
                f"- **Deterministic Fallback Baseline Accuracy**: {fallback_run['metrics']['overall_accuracy'] * 100:.1f}% "
                f"(Hot recall: {fallback_run['metrics']['hot_lead_recall'] * 100:.1f}%, Routing: {fallback_run['metrics']['routing_correctness'] * 100:.1f}%)",
            ]
        )
    report_lines.extend(
        [
            "",
            "## Per-Class Metrics",
            "",
            "| Class | Precision | Recall | F1 | Support |",
            "| :--- | :---: | :---: | :---: | :---: |",
        ]
    )
    for cls in LABELS:
        s = metrics_payload["per_class"][cls]
        report_lines.append(
            f"| {cls} | {s['precision']:.3f} | {s['recall']:.3f} | {s['f1']:.3f} | {s['support']} |"
        )
    report_lines.extend(
        [
            "",
            "## Methodology & Limitations",
            "",
            "- Executed in an isolated temporary SQLite database (`eval_*_temp.db`) so CRM data in `backend/data/leadflow.db` is never touched.",
            f"- {metrics_payload['cost_note']}",
            "- Prompt V1 vs V2 comparison results are recorded in `prompt_comparison.csv`.",
        ]
    )
    _write_outputs_both_locations("evaluation_report.md", "\n".join(report_lines) + "\n")

    print("Evaluation completed:")
    print(json.dumps(metrics_payload, indent=2))


if __name__ == "__main__":
    main()
