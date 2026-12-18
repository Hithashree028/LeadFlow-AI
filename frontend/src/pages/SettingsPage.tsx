import { useEffect, useState } from 'react';
import { CheckCircle2, Cpu, Database, Radio, Shield } from 'lucide-react';
import { Card, ErrorBanner, formatDate, LoadingState } from '../components/Badges';
import { api } from '../services/api';
import type { SettingsData } from '../types';

export function SettingsPage() {
  const [data, setData] = useState<SettingsData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.getSettings());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load settings');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  if (loading) return <LoadingState label="Loading system configuration..." />;
  if (error || !data) return <ErrorBanner message={error || 'Settings unavailable'} onRetry={load} />;

  const rt = data.runtime_telemetry;
  const hc = data.historical_counts;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card title="LLM & Prompt Configuration" subtitle="Credentials remain strictly server-side in backend/.env">
          <div className="space-y-3 text-xs">
            <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-navy-950 p-3">
              <span className="flex items-center gap-2 text-slate-400">
                <Cpu className="h-4 w-4 text-blue-400" /> Provider Mode
              </span>
              <span className="font-semibold text-slate-100">{data.llm_provider}</span>
            </div>
            <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-navy-950 p-3">
              <span className="text-slate-400">Configured Model</span>
              <span className="font-mono text-slate-200">{data.llm_model}</span>
            </div>
            <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-navy-950 p-3">
              <span className="text-slate-400">Active Qualification Prompt</span>
              <span className="rounded bg-blue-500/15 px-2 py-0.5 font-mono text-blue-300">
                {data.active_prompt_version}
              </span>
            </div>
            <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-navy-950 p-3">
              <span className="text-slate-400">Timeout &amp; Backoff Policy</span>
              <span className="font-mono text-slate-200">
                {data.llm_timeout_seconds}s timeout • {data.llm_max_retries} retries ({data.llm_retry_base_delay_seconds ?? 0.75}s base backoff)
              </span>
            </div>
          </div>
        </Card>

        <Card title="Guardrails, Limits & System Health" subtitle="Deterministic workflow safety parameters">
          <div className="space-y-3 text-xs">
            <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-navy-950 p-3">
              <span className="flex items-center gap-2 text-slate-400">
                <Database className="h-4 w-4 text-emerald-400" /> SQLite CRM Status
              </span>
              <span className="inline-flex items-center gap-1 font-semibold text-emerald-400">
                <CheckCircle2 className="h-3.5 w-3.5" /> Connected ({data.total_audit_logs} audit events)
              </span>
            </div>
            <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-navy-950 p-3">
              <span className="flex items-center gap-2 text-slate-400">
                <Shield className="h-4 w-4 text-amber-400" /> Confidence Handover Threshold
              </span>
              <span className="font-mono text-slate-200">{data.confidence_handover_threshold}</span>
            </div>
            <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-navy-950 p-3">
              <span className="text-slate-400">Max Automated Messages / Lead</span>
              <span className="font-mono text-slate-200">{data.max_followups_per_lead}</span>
            </div>
            <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-navy-950 p-3">
              <span className="text-slate-400">Minimum Follow-up Interval</span>
              <span className="font-mono text-slate-200">{data.min_followup_interval_minutes} minutes</span>
            </div>
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card title="Truthful Runtime Provider Telemetry" subtitle="Actual execution outcomes (never inferred from API key presence)">
          <div className="space-y-2.5 text-xs">
            <div className="flex justify-between rounded-lg border border-slate-800 bg-navy-950 p-3">
              <span className="text-slate-400">Last Session Outcome</span>
              <span className="font-mono font-semibold text-blue-300">
                {rt?.last_provider_outcome || 'not_called_yet'}
              </span>
            </div>
            <div className="flex justify-between rounded-lg border border-slate-800 bg-navy-950 p-3">
              <span className="text-slate-400">Session Gemini Success / Failures</span>
              <span className="font-mono text-slate-200">
                {rt?.llm_success_count ?? 0} succeeded • {rt?.llm_failure_count ?? 0} failed
              </span>
            </div>
            <div className="flex justify-between rounded-lg border border-slate-800 bg-navy-950 p-3">
              <span className="text-slate-400">Historical DB Qualifications</span>
              <span className="font-mono text-slate-200">
                {hc?.gemini_qualifications ?? 0} Gemini • {hc?.fallback_qualifications ?? 0} Fallback
              </span>
            </div>
            <div className="flex justify-between rounded-lg border border-slate-800 bg-navy-950 p-3">
              <span className="text-slate-400">Last Successful Gemini Call</span>
              <span className="text-slate-200">
                {rt?.last_successful_llm_at ? formatDate(rt.last_successful_llm_at) : 'None in current server process'}
              </span>
            </div>
            {rt?.last_error_summary && (
              <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-amber-200">
                Last Error ({rt.last_error_category}): {rt.last_error_summary}
              </div>
            )}
          </div>
        </Card>

        <Card title="Live vs. Simulated Integrations" subtitle="Honest disclosure of external integration boundaries">
          <div className="space-y-2.5 text-xs">
            {data.integration_modes &&
              Object.entries(data.integration_modes).map(([k, v]) => {
                const isSimulated = v.includes('simulated');
                return (
                  <div
                    key={k}
                    className="flex items-center justify-between rounded-lg border border-slate-800 bg-navy-950 p-3"
                  >
                    <span className="flex items-center gap-2 capitalize text-slate-300">
                      <Radio className={`h-3.5 w-3.5 ${isSimulated ? 'text-amber-400' : 'text-emerald-400'}`} />
                      {k.replace(/_/g, ' ')}
                    </span>
                    <span
                      className={`rounded px-2 py-0.5 font-mono text-[11px] ${
                        isSimulated
                          ? 'border border-amber-500/30 bg-amber-500/10 text-amber-300'
                          : 'border border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                      }`}
                    >
                      {v.replace(/_/g, ' ')}
                    </span>
                  </div>
                );
              })}
          </div>
        </Card>
      </div>
    </div>
  );
}
