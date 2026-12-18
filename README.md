# LeadFlow AI — Agentic AI Lead Automation Platform

**LeadFlow AI** is an end-to-end agentic AI lead management platform built for a technology-services business (AI chatbots, workflow automation, custom web/mobile software, and CRM integrations). It automates the complete inbound lifecycle:

**CAPTURE → QUALIFY → STORE → SCORE → ACT**

across simulated **Instagram** (DMs, comments, lead forms) and **Website** enquiry webhooks, while strictly separating probabilistic LLM extraction from deterministic Python scoring, compliance guardrails, status transitions, and deduplication.

---

## Key Features

- **Multi-Channel Webhook Ingestion & Normalization**: Separate Instagram and Website FastAPI adapters normalized into a single strict Pydantic schema (`NormalizedLeadInput`).
- **AI Qualification Agent + Safe Fallback**: Uses the configured Google Gemini model (`GEMINI_MODEL` via `google-genai`) when `GEMINI_API_KEY` is configured, with configurable timeout, bounded retries with exponential backoff + jitter (`429`, `500`, `502`, `503`, `timeout`), strict schema validation & repair (`SchemaRepair`), and a conservative deterministic rule-based extractor fallback. Truthful runtime telemetry distinguishes `gemini_success`, `gemini_failed_fallback_used`, and `deterministic_fallback_used`.
- **Transparent 100-Point Deterministic Scoring**: Evaluates Requirement Clarity (25), Budget Readiness (25 — distinguishing approved vs. stated unconfirmed vs. limited/unconfirmed budgets), Timeline Urgency (20), Decision-Making Authority (15), and Engagement & Contact Readiness (15) into **Hot (75–100)**, **Warm (40–74)**, or **Cold (0–39)** — with an exploratory-intent Hot cap, per-category evidence, missing evidence, contradiction checks, and quality-weighted **Confidence** (`0.15–0.98`).
- **Cross-Channel Deduplication & Idempotency**: Consolidates matching leads across Instagram and Website (normalized email → normalized phone → Instagram sender ID → username) without losing channel provenance, and ignores repeated `event_id` webhooks idempotently.
- **Security & Compliance Guardrails**:
  - **Prompt Injection Isolation**: Treats customer text as untrusted data; prevents injected commands from altering scores or triggering meeting links.
  - **Opt-Out Enforcement**: Immediately transitions to `Opted-out` and suppresses all automated messages.
  - **Sensitive Escalation**: Complaints, legal threats, abusive messages, explicit human requests, and low-confidence leads route immediately to the **Human Handover Center**.
  - **PII Masking**: Emails and phone numbers are masked in application logs and audit summaries.
- **Action & Follow-up Engine**: Sends score-appropriate simulated follow-ups (Teams/Google Meet booking invitation without fabricating live calendar slots, Warm/Clarification questions without repeating already-asked questions, Cold low-touch nurture) with a max-3 message cap, minimum interval, delivery retries, and a persistent **Error Queue**.
- **Enterprise React + TypeScript Dashboard**: 7 views (Overview, Lead Management, Lead Details, Human Handover Center, Automation & Errors, Evaluation Center, Settings) backed by live SQLite data.

---

## Architecture

LeadFlow AI is organized into cleanly separated modules (detailed diagram in [`docs/workflow_diagram.md`](docs/workflow_diagram.md)):

1. **Lead Ingestion Service** (`backend/app/services/ingestion.py`)
2. **Payload Normalization Service** (`backend/app/services/normalization.py`)
3. **AI Qualification Agent & Fallback** (`backend/app/agents/qualifier.py`, `fallback_extractor.py`)
4. **Schema Validation & Repair Service** (`backend/app/agents/schema_repair.py`)
5. **Lead Deduplication Service** (`backend/app/services/deduplication.py`)
6. **SQLite CRM Service** (`backend/app/services/crm_service.py`)
7. **Lead Scoring Engine** (`backend/app/scoring/engine.py`)
8. **Confidence & Risk Guardrail Engine** (`backend/app/guardrails/engine.py`)
9. **Action & Follow-up Engine** (`backend/app/automation/followup_engine.py`)
10. **Human Handover Service** (`backend/app/services/handover_service.py`)
11. **Retry & Error Queue Service** (`backend/app/services/error_queue_service.py`)
12. **Audit Logging Service** (`backend/app/services/audit_service.py`)
13. **Evaluation Harness** (`evaluation/run_evaluation.py`)
14. **React SaaS Dashboard** (`frontend/src/`)

---

## Technology Stack & Justification

| Layer | Choice | Rationale |
| :--- | :--- | :--- |
| **Backend API** | Python + FastAPI | High-performance async-ready REST API with automatic OpenAPI docs and native Pydantic v2 validation. |
| **Validation** | Pydantic v2 + Pydantic Settings | Enforces strict `extra="forbid"` schemas on untrusted webhooks and LLM JSON outputs. |
| **Database** | SQLite + SQLAlchemy 2.0 | Zero-setup persistent relational CRM across 10 normalized tables with WAL mode and foreign keys. |
| **AI Model** | Google Gemini (`google-genai`) + Deterministic Fallback | Real structured extraction via `GEMINI_API_KEY`, paired with a zero-cost, offline-ready fallback. |
| **Frontend** | React + TypeScript + Vite + Tailwind + Recharts + Lucide | Crisp, type-safe enterprise SaaS UI with responsive charts and clean icon vocabulary. |
| **Testing & Eval** | `pytest`, `scikit-learn`, `pandas`, `matplotlib` | Automated unit/integration coverage plus reproducible precision/recall and confusion-matrix reporting. |

---

## Windows Setup Instructions

### Prerequisites
- Python **3.11+** (tested on Python 3.14.3)
- Node.js **20+** & npm (tested on Node v24.15.0 / npm 11.12.1)

### 1. Backend Setup
```powershell
cd LeadFlow-AI
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
copy backend\.env.example backend\.env
```
*(Optional)* Edit `backend\.env` and add your `GEMINI_API_KEY` if you want live Google Gemini extraction. Leave it empty to run in deterministic fallback mode.

### 2. Initialize & Seed SQLite Database
```powershell
backend\.venv\Scripts\python.exe backend\seed_data.py
```
To reset the demo database cleanly at any time, run `backend\.venv\Scripts\python.exe backend\seed_data.py` again (it drops and recreates tables before seeding synthetic data).

### 3. Run Backend Server
```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```
Open interactive Swagger docs at `http://127.0.0.1:8000/docs`.

### 4. Frontend Setup & Run
```powershell
cd LeadFlow-AI\frontend
npm install
npm run dev
```
Open the dashboard at `http://localhost:5173`.

### 5. Frontend Production Build
```powershell
cd LeadFlow-AI\frontend
npm run build
```

---

## Environment Variables

See `backend/.env.example`. Key variables:
- `DATABASE_URL`: SQLite path (defaults to `sqlite:///./data/leadflow.db` relative to `backend/`).
- `GEMINI_API_KEY`: Optional Google Gemini API key. **Never commit `.env`**.
- `GEMINI_MODEL`: Defaults to `gemini-2.5-flash`.
- `ACTIVE_PROMPT_VERSION`: `v1` or `v2` (default `v2`).
- `MAX_FOLLOWUPS_PER_LEAD`: Default `3`.
- `MIN_FOLLOWUP_INTERVAL_MINUTES`: Default `60`.
- `CONFIDENCE_HANDOVER_THRESHOLD`: Default `0.55`.

---

## Database Design

SQLite stores 10 relational tables defined in `backend/app/models/db_models.py`:
`leads`, `lead_sources`, `qualifications`, `scores`, `activities`, `webhook_events`, `follow_up_actions`, `human_handoffs`, `error_queue`, and `audit_logs`.

---

## API Endpoints

- `GET /health` — Service & LLM mode health check
- `GET /settings` — Safe runtime & guardrail configuration (no secrets exposed)
- `POST /webhooks/instagram` — Ingest Instagram DM/comment/lead-form webhook
- `POST /webhooks/website` — Ingest Website enquiry webhook
- `GET /leads` — Search, filter, and sort leads
- `GET /leads/{lead_id}` — Detailed lead dossier, score breakdown, follow-ups, and timeline
- `POST /leads/{lead_id}/qualify` — Re-run qualification
- `POST /leads/{lead_id}/score` — Re-run deterministic scoring
- `POST /leads/{lead_id}/follow-up` — Trigger guarded follow-up action
- `POST /leads/{lead_id}/opt-out` — Enforce customer opt-out
- `POST /leads/{lead_id}/handover` — Escalate lead to Human Handover Center
- `GET /handover` (+ `/assign`, `/review`, `/close`) — Manage human escalations
- `GET /activities` — Recent CRM activity stream
- `GET /errors` (+ `POST /errors/{error_id}/retry`) — Error & retry queue
- `GET /webhooks/events` & `GET /followups` — Automation Center feeds
- `GET /analytics` — Live dashboard KPIs and distributions
- `GET /evaluation/results` — Latest evaluation metrics & confusion matrix

---

## Running Tests & Evaluation

### Run Automated Test Suite
```powershell
cd LeadFlow-AI
backend\.venv\Scripts\python.exe -m pytest backend\tests -v
```

### Run Evaluation Harness
```powershell
cd LeadFlow-AI
backend\.venv\Scripts\python.exe -m evaluation.run_evaluation
```
*(Pass `--skip-llm` to run only the deterministic fallback baseline without calling Gemini.)*
Outputs are written to `evaluation/` (and `evaluation/results/`): `results.json`, `metrics.json`, `confusion_matrix.png`, `evaluation_report.md`, `failure_analysis.md`, and `prompt_comparison.csv`.

---

## Simulated vs. Live Integrations

- **Live**: FastAPI REST API, SQLite relational CRM (`backend/data/leadflow.db`), Pydantic validation, deterministic scoring/guardrails, and Google Gemini API qualification (when `GEMINI_API_KEY` is configured and reachable).
- **Simulated**: Instagram webhooks (`DM`, `comment`, `lead_form`), Website form test payloads, outbound email/WhatsApp/IG DM deliveries (`[SIMULATED]`), and Google Meet / Microsoft Teams consultation invitations (no real emails or calendar bookings are sent).

---

## Assumptions, Limitations & Security

- **Assumptions**: Simulated webhook payloads represent Instagram Graph API and website form inputs; follow-up delivery and meeting booking requests are simulated locally.
- **Limitations**: Without `GEMINI_API_KEY`, extraction uses deterministic regex/keyword rules. Live Prompt V1 vs V2 comparison reports `PENDING_CREDENTIALS` until a Gemini key is provided.
- **Security Considerations**: Customer text is isolated as untrusted data; PII (emails/phones) is masked in application logs and audit summaries; `.env` is excluded via `.gitignore`; all seed and evaluation records are strictly synthetic.

---

## AI Coding Assistant Disclosure

This codebase, test suite, evaluation harness, and documentation were authored with the assistance of an AI coding assistant, reviewed and verified by executing the backend seed script, evaluation harness, pytest suite, and frontend TypeScript/Vite build locally.

---

## Demo Instructions

See [`docs/demo_script.md`](docs/demo_script.md) for the 3–5 minute product demonstration walkthrough and [`docs/walkthrough_guide.md`](docs/walkthrough_guide.md) for the 30-minute technical interview guide.


## 🎥 Project Demo

Watch the complete LeadFlow AI demonstration:

[**Click here to watch the demo video**](https://drive.google.com/file/d/1GjhteJ5jYwmNTAu0zr-cd6DN95HLfBgm/view?usp=drive_link)

The demo showcases lead capture, AI-powered qualification, Hot/Warm/Cold classification, human handover, automated follow-ups, and the evaluation dashboard.
