import type {
  AnalyticsData,
  ErrorQueueItem,
  EvaluationData,
  FollowUpRecord,
  HandoverItem,
  HealthResponse,
  LeadDetail,
  LeadSummary,
  SettingsData,
  WebhookEventItem,
} from '../types';

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options?.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    const text = await res.text();
    let detail = text;
    try {
      const parsed = JSON.parse(text);
      detail = parsed.detail || text;
    } catch {
      // keep raw text
    }
    throw new Error(detail || `Request failed with status ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () => request<HealthResponse>('/health'),
  getAnalytics: () => request<AnalyticsData>('/analytics'),
  getLeads: (params?: {
    search?: string;
    category?: string;
    source?: string;
    status?: string;
    sort_by?: string;
    sort_dir?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params) {
      Object.entries(params).forEach(([k, v]) => {
        if (v) qs.set(k, v);
      });
    }
    const query = qs.toString() ? `?${qs.toString()}` : '';
    return request<{ total: number; items: LeadSummary[] }>(`/leads${query}`);
  },
  getLeadDetail: (leadId: string) => request<LeadDetail>(`/leads/${leadId}`),
  qualifyLead: (leadId: string) => request(`/leads/${leadId}/qualify`, { method: 'POST', body: '{}' }),
  scoreLead: (leadId: string) => request(`/leads/${leadId}/score`, { method: 'POST' }),
  triggerFollowUp: (leadId: string, simulateFailure = false) =>
    request(`/leads/${leadId}/follow-up`, {
      method: 'POST',
      body: JSON.stringify({ simulate_failure: simulateFailure }),
    }),
  optOutLead: (leadId: string) => request(`/leads/${leadId}/opt-out`, { method: 'POST', body: '{}' }),
  createHandover: (leadId: string, reason: string) =>
    request(`/leads/${leadId}/handover`, {
      method: 'POST',
      body: JSON.stringify({ reason, priority: 'high' }),
    }),
  ingestInstagram: (payload: Record<string, unknown>) =>
    request('/webhooks/instagram', { method: 'POST', body: JSON.stringify(payload) }),
  ingestWebsite: (payload: Record<string, unknown>) =>
    request('/webhooks/website', { method: 'POST', body: JSON.stringify(payload) }),
  getHandovers: (status?: string) =>
    request<{ total: number; items: HandoverItem[] }>(`/handover${status ? `?status=${status}` : ''}`),
  assignHandover: (id: string, assigned_owner: string) =>
    request(`/handover/${id}/assign`, { method: 'POST', body: JSON.stringify({ assigned_owner }) }),
  reviewHandover: (id: string, resolution_notes?: string) =>
    request(`/handover/${id}/review`, { method: 'POST', body: JSON.stringify({ resolution_notes }) }),
  closeHandover: (id: string, resolution_notes?: string) =>
    request(`/handover/${id}/close`, { method: 'POST', body: JSON.stringify({ resolution_notes }) }),
  getWebhookEvents: () => request<{ items: WebhookEventItem[] }>('/webhooks/events'),
  getFollowUps: () => request<{ items: FollowUpRecord[] }>('/followups'),
  getErrors: () => request<{ total: number; items: ErrorQueueItem[] }>('/errors'),
  retryError: (errorId: string) => request(`/errors/${errorId}/retry`, { method: 'POST' }),
  getEvaluation: () => request<EvaluationData>('/evaluation/results'),
  getSettings: () => request<SettingsData>('/settings'),
};
