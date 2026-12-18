export type LeadCategory = 'Hot' | 'Warm' | 'Cold';
export type LeadStatus =
  | 'New'
  | 'Qualifying'
  | 'Scored'
  | 'Follow-up Sent'
  | 'Handed Over'
  | 'Closed'
  | 'Opted-out';

export interface RuntimeTelemetry {
  llm_success_count: number;
  llm_failure_count: number;
  fallback_used_count: number;
  last_provider_outcome:
    | 'gemini_success'
    | 'gemini_failed_fallback_used'
    | 'deterministic_only'
    | 'not_called_yet';
  last_successful_llm_at: string | null;
  last_failed_llm_at: string | null;
  last_error_category: string | null;
  last_error_summary: string | null;
}

export interface HealthResponse {
  status: string;
  database: string;
  llm_configured: boolean;
  runtime_status:
    | 'gemini_active_verified'
    | 'gemini_configured_verified_in_db'
    | 'gemini_configured_unverified'
    | 'gemini_degraded_using_fallback'
    | 'deterministic_fallback_only';
  extraction_mode: string;
  model: string;
  active_prompt_version: string;
  telemetry: RuntimeTelemetry;
  historical_counts: {
    gemini_qualifications: number;
    fallback_qualifications: number;
  };
  timestamp: string;
}

export interface SourceIdentifier {
  source: string;
  channel_type: string;
  event_id: string;
  sender_id?: string | null;
  username?: string | null;
}

export interface LeadSummary {
  id: string;
  name: string | null;
  email: string | null;
  phone: string | null;
  company: string | null;
  location: string | null;
  primary_source: 'instagram' | 'website';
  source_identifiers: SourceIdentifier[];
  service_required: string | null;
  budget: number | null;
  budget_currency: string | null;
  timeline: string | null;
  decision_maker_status: string | null;
  customer_intent: string | null;
  score: number | null;
  category: LeadCategory | null;
  score_reason: string | null;
  confidence: number | null;
  signals: string[];
  risk_flags: string[];
  requires_human_review: boolean;
  status: LeadStatus;
  assigned_owner: string | null;
  opt_out: boolean;
  followup_count: number;
  clarification_attempts: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface ScoreBreakdown {
  requirement_clarity: number;
  budget_readiness: number;
  timeline_urgency: number;
  decision_authority: number;
  engagement_contact: number;
}

export interface FollowUpRecord {
  id: string;
  lead_id: string;
  action_type: string;
  channel: string;
  recipient_masked: string | null;
  subject: string;
  message_body: string;
  meeting_offer: Record<string, unknown> | null;
  delivery_status: 'pending' | 'sent' | 'failed' | 'suppressed';
  retry_count: number;
  error_message: string | null;
  sent_at: string | null;
  created_at: string;
}

export interface ActivityRecord {
  id: string;
  lead_id: string;
  activity_type: string;
  actor: string;
  description: string;
  from_status?: string | null;
  to_status?: string | null;
  created_at: string;
}

export interface LeadDetail extends LeadSummary {
  original_message: string;
  business_problem: string | null;
  contact_preference: string | null;
  budget_readiness_status: string;
  purchase_readiness_confirmed: boolean;
  supporting_evidence: string[];
  missing_information: string[];
  clarifying_questions: string[];
  unanswered_questions: string[];
  clarification_history: Array<{ attempt: number; questions: string[]; sent_at: string }>;
  latest_qualification: {
    id: string;
    extraction_method: string;
    qualification_status: string;
    gemini_attempted: boolean;
    attempt_count: number;
    error_category: string | null;
    model_name: string;
    prompt_version: string;
    extracted_data: Record<string, unknown>;
    sensitive_indicators: string[];
    opt_out_indicators: string[];
    repair_applied: boolean;
    validation_errors: string[];
    latency_ms: number;
    created_at: string;
  } | null;
  score_breakdown: ScoreBreakdown | null;
  category_evidence: Record<string, string[]>;
  missing_evidence: string[];
  contradictions: string[];
  recommended_next_action: string;
  sources: Array<{
    id: string;
    source: string;
    channel_type: string;
    event_id: string;
    sender_id: string | null;
    username: string | null;
    created_at: string;
  }>;
  follow_ups: FollowUpRecord[];
  handoffs: Array<{
    id: string;
    reason: string;
    risk_flags: string[];
    priority: string;
    status: string;
    assigned_owner: string | null;
    resolution_notes: string | null;
    created_at: string;
  }>;
  activities: ActivityRecord[];
}

export interface HandoverItem {
  id: string;
  lead_id: string;
  reason: string;
  risk_flags: string[];
  priority: string;
  status: string;
  assigned_owner: string | null;
  resolution_notes: string | null;
  created_at: string;
  reviewed_at: string | null;
  closed_at: string | null;
  lead: LeadSummary | null;
}

export interface WebhookEventItem {
  id: string;
  event_id: string;
  source: string;
  status: string;
  lead_id: string | null;
  error_message: string | null;
  received_at: string | null;
  processed_at: string | null;
}

export interface ErrorQueueItem {
  id: string;
  event_id: string | null;
  lead_id: string | null;
  stage: string;
  error_type: string;
  error_message: string;
  retry_count: number;
  max_retries: number;
  status: string;
  created_at: string;
  last_retry_at: string | null;
  resolved_at: string | null;
}

export interface AnalyticsData {
  kpis: {
    total_leads: number;
    hot_leads: number;
    warm_leads: number;
    cold_leads: number;
    pending_qualification: number;
    human_handovers: number;
    followups_sent: number;
    failed_actions: number;
    opted_out_leads: number;
    avg_score: number;
    avg_confidence: number;
  };
  extraction_stats?: {
    gemini_qualifications: number;
    fallback_qualifications: number;
    telemetry: RuntimeTelemetry;
  };
  category_distribution: Array<{ name: string; count: number }>;
  source_distribution: Array<{ name: string; count: number }>;
  recent_activities: ActivityRecord[];
}

export interface SettingsData {
  app_name: string;
  environment: string;
  llm_configured: boolean;
  llm_provider: string;
  llm_model: string;
  llm_timeout_seconds: number;
  llm_max_retries: number;
  llm_retry_base_delay_seconds?: number;
  active_prompt_version: string;
  max_followups_per_lead: number;
  min_followup_interval_minutes: number;
  followup_retry_limit: number;
  confidence_handover_threshold: number;
  database_connected: boolean;
  total_audit_logs: number;
  runtime_telemetry?: RuntimeTelemetry;
  historical_counts?: {
    gemini_qualifications: number;
    fallback_qualifications: number;
  };
  integration_modes?: Record<string, string>;
}

export interface EvaluationData {
  available: boolean;
  message?: string;
  metrics?: {
    dataset_size: number;
    overall_accuracy: number;
    hot_lead_recall: number;
    field_extraction_accuracy: number;
    routing_correctness: number;
    duplicate_handling_correctness: number;
    guardrail_correctness?: number;
    handover_correctness?: number;
    followup_correctness?: number;
    idempotency_correctness?: number;
    gemini_usage_count?: number;
    fallback_usage_count?: number;
    average_latency_ms: number;
    cost_per_lead_usd: number | null;
    cost_note: string;
    extraction_mode: string;
    per_class: Record<string, { precision: number; recall: number; f1: number; support: number }>;
    confusion_matrix: { labels: string[]; matrix: number[][] };
  };
  results?: Array<{
    case_id: string;
    group: string;
    source: string;
    expected_category: string;
    predicted_category: string;
    score: number;
    confidence: number;
    expected_route: string;
    predicted_route: string;
    route_correct: boolean;
    risk_flags: string[];
    latency_ms: number;
    message_preview: string;
  }>;
  prompt_comparison?: Array<Record<string, string>>;
  report_markdown?: string;
  failure_analysis_markdown?: string;
}
