import { useEffect, useState } from 'react';
import { ArrowLeft, Ban, RefreshCw, Send, ShieldAlert } from 'lucide-react';
import {
  Card,
  CategoryBadge,
  DeliveryBadge,
  ErrorBanner,
  formatDate,
  LoadingState,
  RiskBadge,
  StatusBadge,
} from '../components/Badges';
import { api } from '../services/api';
import type { LeadDetail } from '../types';

export function LeadDetailPage({
  leadId,
  onBack,
  onMutated,
}: {
  leadId: string;
  onBack: () => void;
  onMutated?: () => void;
}) {
  const [lead, setLead] = useState<LeadDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setLead(await api.getLeadDetail(leadId));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load lead');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [leadId]);

  const runAction = async (fn: () => Promise<unknown>, successMsg: string) => {
    setBusy(true);
    setActionMsg(null);
    setError(null);
    try {
      await fn();
      setActionMsg(successMsg);
      await load();
      onMutated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Action failed');
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <LoadingState label="Loading lead dossier..." />;
  if (error && !lead) return <ErrorBanner message={error} onRetry={load} />;
  if (!lead) return null;

  const breakdownRows = lead.score_breakdown
    ? [
        {
          key: 'requirement_clarity',
          label: 'Requirement Clarity',
          val: lead.score_breakdown.requirement_clarity,
          max: 25,
        },
        {
          key: 'budget_readiness',
          label: 'Budget Readiness',
          val: lead.score_breakdown.budget_readiness,
          max: 25,
        },
        {
          key: 'timeline_urgency',
          label: 'Timeline Urgency',
          val: lead.score_breakdown.timeline_urgency,
          max: 20,
        },
        {
          key: 'decision_authority',
          label: 'Decision Authority',
          val: lead.score_breakdown.decision_authority,
          max: 15,
        },
        {
          key: 'engagement_contact',
          label: 'Engagement & Contact',
          val: lead.score_breakdown.engagement_contact,
          max: 15,
        },
      ]
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <button
            onClick={onBack}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-navy-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Leads
          </button>
          <div>
            <div className="flex items-center gap-2.5">
              <h2 className="text-lg font-bold text-white">{lead.name || 'Unnamed Prospect'}</h2>
              <CategoryBadge category={lead.category} />
              <StatusBadge status={lead.status} />
            </div>
            <p className="text-xs text-slate-400">
              ID: {lead.id} • Primary Source: <span className="capitalize">{lead.primary_source}</span> • Updated{' '}
              {formatDate(lead.updated_at)}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            disabled={busy}
            onClick={() => runAction(() => api.qualifyLead(lead.id), 'Re-qualified & re-scored lead.')}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-navy-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-blue-500 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${busy ? 'animate-spin' : ''}`} /> Re-qualify &amp; Score
          </button>
          <button
            disabled={busy || lead.opt_out}
            onClick={() =>
              runAction(() => api.triggerFollowUp(lead.id), 'Simulated follow-up workflow executed and logged.')
            }
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-40"
          >
            <Send className="h-3.5 w-3.5" /> Trigger Simulated Follow-up
          </button>
          <button
            disabled={busy || lead.status === 'Handed Over'}
            onClick={() =>
              runAction(
                () => api.createHandover(lead.id, 'Manual escalation from Lead Details view'),
                'Lead escalated to Human Handover Center.',
              )
            }
            className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-xs font-medium text-amber-300 hover:bg-amber-500/20 disabled:opacity-40"
          >
            <ShieldAlert className="h-3.5 w-3.5" /> Handover
          </button>
          <button
            disabled={busy || lead.opt_out}
            onClick={() => runAction(() => api.optOutLead(lead.id), 'Opt-out enforced; automated messages suppressed.')}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/20 disabled:opacity-40"
          >
            <Ban className="h-3.5 w-3.5" /> Opt-out
          </button>
        </div>
      </div>

      {error && <ErrorBanner message={error} />}
      {actionMsg && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
          {actionMsg}
        </div>
      )}

      {lead.recommended_next_action && (
        <div className="rounded-xl border border-blue-500/30 bg-blue-500/10 px-4 py-3 text-xs text-blue-200">
          <span className="font-semibold text-blue-100">Recommended Next Action: </span>
          {lead.recommended_next_action}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card title="Customer Profile & Sources" className="lg:col-span-1">
          <dl className="space-y-2.5 text-xs">
            <div className="flex justify-between gap-2">
              <dt className="text-slate-400">Email</dt>
              <dd className="font-medium text-slate-100">{lead.email || '—'}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-400">Phone</dt>
              <dd className="font-medium text-slate-100">{lead.phone || '—'}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-400">Company</dt>
              <dd className="font-medium text-slate-100">{lead.company || '—'}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-400">Location</dt>
              <dd className="font-medium text-slate-100">{lead.location || '—'}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-400">Owner</dt>
              <dd className="font-medium text-slate-100">{lead.assigned_owner || 'Unassigned'}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-400">Follow-ups Sent</dt>
              <dd className="font-medium text-slate-100">{lead.followup_count} / 3</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-400">Opt-out Status</dt>
              <dd className={lead.opt_out ? 'font-semibold text-rose-400' : 'text-emerald-400'}>
                {lead.opt_out ? 'Opted-out (Suppressed)' : 'Active'}
              </dd>
            </div>
          </dl>

          <div className="mt-4 border-t border-slate-800 pt-3">
            <div className="mb-2 text-xs font-semibold text-slate-300">Channel Provenance ({lead.sources.length})</div>
            <div className="space-y-1.5">
              {lead.sources.map((s) => (
                <div key={s.id} className="rounded-lg border border-slate-800 bg-navy-950 px-3 py-2 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-medium capitalize text-blue-300">
                      {s.source} ({s.channel_type})
                    </span>
                    <span className="font-mono text-[11px] text-slate-500">{s.event_id}</span>
                  </div>
                  {(s.username || s.sender_id) && (
                    <div className="mt-0.5 text-[11px] text-slate-400">
                      {s.username ? `@${s.username}` : ''} {s.sender_id ? `(${s.sender_id})` : ''}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </Card>

        <Card title="100-Point Explainable Score Breakdown" className="lg:col-span-2">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-navy-950 p-4">
            <div>
              <div className="text-xs text-slate-400">Final Score</div>
              <div className="text-3xl font-bold text-white">
                {lead.score ?? 0} <span className="text-sm font-normal text-slate-400">/ 100</span>
              </div>
            </div>
            <div>
              <div className="text-xs text-slate-400">Evidence Confidence</div>
              <div className="text-2xl font-bold text-blue-400">
                {lead.confidence !== null ? `${Math.round(lead.confidence * 100)}%` : '—'}
              </div>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {lead.risk_flags.length === 0 ? (
                <span className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-xs text-emerald-300">
                  No risk flags
                </span>
              ) : (
                lead.risk_flags.map((rf) => <RiskBadge key={rf} flag={rf} />)
              )}
            </div>
          </div>

          <div className="space-y-3">
            {breakdownRows.map((row) => {
              const evList = lead.category_evidence?.[row.key] || [];
              return (
                <div key={row.label}>
                  <div className="mb-1 flex justify-between text-xs">
                    <span className="text-slate-300">{row.label}</span>
                    <span className="font-mono font-semibold text-slate-200">
                      {row.val} / {row.max}
                    </span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
                    <div
                      className="h-full rounded-full bg-blue-500"
                      style={{ width: `${Math.round((row.val / row.max) * 100)}%` }}
                    />
                  </div>
                  {evList.length > 0 && (
                    <p className="mt-1 text-[11px] text-slate-400">{evList.join(' • ')}</p>
                  )}
                </div>
              );
            })}
          </div>

          {lead.contradictions && lead.contradictions.length > 0 && (
            <div className="mt-4 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
              <span className="font-semibold">Contradictions Detected: </span>
              {lead.contradictions.join('; ')}
            </div>
          )}

          {lead.missing_evidence && lead.missing_evidence.length > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
              <span className="text-slate-400">Missing Evidence:</span>
              {lead.missing_evidence.map((m) => (
                <span key={m} className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300">
                  {m}
                </span>
              ))}
            </div>
          )}

          {lead.score_reason && (
            <div className="mt-4 rounded-lg border border-slate-800 bg-navy-950/70 p-3 text-xs text-slate-300">
              <span className="font-semibold text-slate-200">Explanation: </span>
              {lead.score_reason}
            </div>
          )}
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card title="Original Message & AI Qualification">
          <div className="mb-4 rounded-lg border border-slate-800 bg-navy-950 p-3.5 text-xs leading-relaxed text-slate-200 whitespace-pre-wrap">
            {lead.original_message}
          </div>
          <div className="grid grid-cols-2 gap-3 text-xs">
            <div className="rounded-lg border border-slate-800/80 bg-navy-950/50 p-3">
              <div className="text-slate-400">Service Required</div>
              <div className="mt-0.5 font-medium text-slate-100">{lead.service_required || 'null'}</div>
            </div>
            <div className="rounded-lg border border-slate-800/80 bg-navy-950/50 p-3">
              <div className="text-slate-400">Budget &amp; Readiness</div>
              <div className="mt-0.5 font-medium text-slate-100">
                {lead.budget ? `${lead.budget.toLocaleString()} ${lead.budget_currency || 'INR'}` : 'null'} (
                {lead.budget_readiness_status?.replace(/_/g, ' ') || 'not specified'})
              </div>
              <div className="mt-0.5 text-[11px] text-slate-400">Timeline: {lead.timeline || 'null'}</div>
            </div>
            <div className="rounded-lg border border-slate-800/80 bg-navy-950/50 p-3">
              <div className="text-slate-400">Authority &amp; Intent</div>
              <div className="mt-0.5 font-medium text-slate-100">
                {lead.decision_maker_status || 'unknown'} • {lead.customer_intent || '—'}
              </div>
              <div className="mt-0.5 text-[11px] text-slate-400">
                Purchase Readiness: {lead.purchase_readiness_confirmed ? 'Confirmed' : 'Not Confirmed'}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800/80 bg-navy-950/50 p-3">
              <div className="text-slate-400">Qualification Provenance</div>
              <div className="mt-0.5 font-medium text-blue-300">
                {lead.latest_qualification
                  ? `${lead.latest_qualification.qualification_status.replace(/_/g, ' ')} (${lead.latest_qualification.prompt_version})`
                  : '—'}
              </div>
              {lead.latest_qualification && (
                <div className="mt-0.5 text-[11px] text-slate-400">
                  {lead.latest_qualification.model_name} • {lead.latest_qualification.latency_ms} ms
                </div>
              )}
            </div>
          </div>

          {lead.supporting_evidence && lead.supporting_evidence.length > 0 && (
            <div className="mt-4">
              <div className="mb-1 text-xs font-semibold text-slate-300">Supporting Evidence</div>
              <ul className="space-y-1 text-xs text-slate-400">
                {lead.supporting_evidence.map((ev, idx) => (
                  <li key={idx}>• {ev}</li>
                ))}
              </ul>
            </div>
          )}

          {lead.missing_information.length > 0 && (
            <div className="mt-4">
              <div className="mb-1.5 text-xs font-semibold text-slate-300">Missing Information &amp; Clarifying Questions</div>
              <div className="mb-2 flex flex-wrap gap-1.5">
                {lead.missing_information.map((m) => (
                  <span key={m} className="rounded bg-amber-500/15 px-2 py-0.5 text-[11px] text-amber-300">
                    {m}
                  </span>
                ))}
              </div>
              {lead.clarifying_questions.map((q, idx) => (
                <p key={idx} className="text-xs text-slate-300">
                  • {q}
                </p>
              ))}
            </div>
          )}
        </Card>

        <Card
          title={`Follow-up History (${lead.follow_ups.length})`}
          subtitle="Simulated outbound communications logged in SQLite (no live external emails sent)"
        >
          {lead.follow_ups.length === 0 ? (
            <p className="text-xs text-slate-400">No follow-up messages generated for this lead.</p>
          ) : (
            <div className="space-y-3">
              {lead.follow_ups.map((f) => (
                <div key={f.id} className="rounded-lg border border-slate-800 bg-navy-950 p-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-100">{f.subject}</span>
                    <div className="flex items-center gap-1.5">
                      <span className="rounded border border-slate-700 bg-navy-900 px-1.5 py-0.5 text-[10px] text-slate-400">
                        SIMULATED
                      </span>
                      <DeliveryBadge status={f.delivery_status} />
                    </div>
                  </div>
                  <div className="mt-1 text-[11px] text-slate-400">
                    Type: {f.action_type} • Channel: {f.channel} • Recipient: {f.recipient_masked || '—'}
                  </div>
                  <p className="mt-2 whitespace-pre-wrap text-xs text-slate-300">{f.message_body}</p>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <Card title={`Activity & Audit Timeline (${lead.activities.length})`}>
        <div className="space-y-2.5">
          {lead.activities.map((a) => (
            <div
              key={a.id}
              className="flex items-start justify-between gap-4 rounded-lg border border-slate-800/70 bg-navy-950/60 px-3.5 py-2.5 text-xs"
            >
              <div>
                <span className="font-medium text-slate-200">{a.description}</span>
                <span className="ml-2 text-slate-500">({a.actor})</span>
              </div>
              <span className="shrink-0 text-slate-500">{formatDate(a.created_at)}</span>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
