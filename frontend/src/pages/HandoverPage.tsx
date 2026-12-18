import { useEffect, useState } from 'react';
import { CheckCircle, Eye, UserCheck } from 'lucide-react';
import {
  Card,
  ErrorBanner,
  formatDate,
  LoadingState,
  RiskBadge,
  StatusBadge,
} from '../components/Badges';
import { api } from '../services/api';
import type { HandoverItem } from '../types';

export function HandoverPage({ onOpenLead }: { onOpenLead: (id: string) => void }) {
  const [items, setItems] = useState<HandoverItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [ownerInputs, setOwnerInputs] = useState<Record<string, string>>({});

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getHandovers();
      setItems(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load handovers');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const runHandoverAction = async (id: string, fn: () => Promise<unknown>, msg: string) => {
    setBusyId(id);
    setError(null);
    setFeedback(null);
    try {
      await fn();
      setFeedback(msg);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Handover action failed');
    } finally {
      setBusyId(null);
    }
  };

  if (loading) return <LoadingState label="Loading human handover queue..." />;

  return (
    <div className="space-y-4">
      {error && <ErrorBanner message={error} onRetry={load} />}
      {feedback && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
          {feedback}
        </div>
      )}
      <Card
        title={`Human Handover Queue (${items.length})`}
        subtitle="Complaints, legal threats, human requests, prompt injections, contradictions, and low-confidence leads routed away from automation"
      >
        {items.length === 0 ? (
          <p className="py-8 text-center text-sm text-slate-400">No handover cases currently queued.</p>
        ) : (
          <div className="space-y-4">
            {items.map((h) => (
              <div key={h.id} className="rounded-xl border border-slate-800 bg-navy-950/80 p-4">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-semibold text-white">
                        {h.lead?.name || 'Unnamed Lead'}
                      </span>
                      <span
                        className={`rounded px-2 py-0.5 text-[11px] font-semibold uppercase ${
                          h.priority === 'high'
                            ? 'bg-rose-500/20 text-rose-300'
                            : 'bg-amber-500/20 text-amber-300'
                        }`}
                      >
                        {h.priority} priority
                      </span>
                      <StatusBadge status={h.status} />
                    </div>
                    <p className="mt-1.5 text-xs text-slate-300">
                      <span className="font-semibold text-slate-200">Escalation Reason:</span> {h.reason}
                    </p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {h.risk_flags.map((rf) => (
                        <RiskBadge key={rf} flag={rf} />
                      ))}
                    </div>
                    <div className="mt-2 text-xs text-slate-400">
                      Contact: {h.lead?.email || h.lead?.phone || 'Unavailable'} • Owner:{' '}
                      <span className="text-slate-200">{h.assigned_owner || 'Unassigned'}</span> • Created{' '}
                      {formatDate(h.created_at)}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      onClick={() => onOpenLead(h.lead_id)}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs text-slate-200 hover:border-blue-500"
                    >
                      <Eye className="h-3.5 w-3.5" /> Lead Profile
                    </button>

                    {h.status !== 'closed' && (
                      <>
                        <div className="flex items-center gap-1">
                          <input
                            value={ownerInputs[h.id] ?? h.assigned_owner ?? ''}
                            onChange={(e) => setOwnerInputs({ ...ownerInputs, [h.id]: e.target.value })}
                            placeholder="Assign owner..."
                            className="w-32 rounded-lg border border-slate-700 bg-navy-900 px-2.5 py-1.5 text-xs text-slate-100 focus:border-blue-500 focus:outline-none"
                          />
                          <button
                            disabled={busyId === h.id}
                            onClick={() => {
                              const owner = (ownerInputs[h.id] || 'Solutions Lead').trim();
                              runHandoverAction(
                                h.id,
                                () => api.assignHandover(h.id, owner),
                                `Assigned handover ${h.id} to ${owner}.`,
                              );
                            }}
                            className="inline-flex items-center gap-1 rounded-lg bg-slate-800 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-50"
                          >
                            <UserCheck className="h-3.5 w-3.5" /> Assign
                          </button>
                        </div>
                        {h.status === 'pending' && (
                          <button
                            disabled={busyId === h.id}
                            onClick={() =>
                              runHandoverAction(
                                h.id,
                                () => api.reviewHandover(h.id, 'Reviewed by human specialist in Handover Center'),
                                `Marked handover ${h.id} as reviewed.`,
                              )
                            }
                            className="rounded-lg border border-blue-500/40 bg-blue-500/15 px-3 py-1.5 text-xs font-medium text-blue-300 hover:bg-blue-500/25 disabled:opacity-50"
                          >
                            Mark Reviewed
                          </button>
                        )}
                        <button
                          disabled={busyId === h.id}
                          onClick={() =>
                            runHandoverAction(
                              h.id,
                              () => api.closeHandover(h.id, 'Case resolved and closed by human team'),
                              `Closed handover case ${h.id}.`,
                            )
                          }
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                        >
                          <CheckCircle className="h-3.5 w-3.5" /> Close Case
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
