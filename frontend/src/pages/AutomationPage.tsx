import { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { Card, DeliveryBadge, ErrorBanner, formatDate, LoadingState } from '../components/Badges';
import { api } from '../services/api';
import type { ErrorQueueItem, FollowUpRecord, WebhookEventItem } from '../types';

export function AutomationPage({ onOpenLead }: { onOpenLead: (id: string) => void }) {
  const [webhooks, setWebhooks] = useState<WebhookEventItem[]>([]);
  const [followups, setFollowups] = useState<FollowUpRecord[]>([]);
  const [errors, setErrors] = useState<ErrorQueueItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [retryingId, setRetryingId] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [wh, fu, eq] = await Promise.all([
        api.getWebhookEvents(),
        api.getFollowUps(),
        api.getErrors(),
      ]);
      setWebhooks(wh.items);
      setFollowups(fu.items);
      setErrors(eq.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load automation logs');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleRetry = async (id: string) => {
    setRetryingId(id);
    setError(null);
    setActionMessage(null);
    try {
      const res = (await api.retryError(id)) as { status: string; retry_count: number };
      setActionMessage(`Error item ${id} retried: status=${res.status} (attempt ${res.retry_count}).`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Retry failed');
    } finally {
      setRetryingId(null);
    }
  };

  if (loading) return <LoadingState label="Loading automation & error queues..." />;

  return (
    <div className="space-y-6">
      {error && <ErrorBanner message={error} onRetry={load} />}
      {actionMessage && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
          {actionMessage}
        </div>
      )}

      <Card
        title={`Error & Dead-Letter Queue (${errors.length})`}
        subtitle="Failed deliveries and processing errors captured for retry — never silently discarded"
      >
        {errors.length === 0 ? (
          <p className="py-4 text-xs text-slate-400">No errors in queue.</p>
        ) : (
          <div className="space-y-3">
            {errors.map((item) => (
              <div
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-navy-950 p-4"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-rose-300">
                      [{item.stage}] {item.error_type}
                    </span>
                    <DeliveryBadge status={item.status} />
                    <span className="text-xs text-slate-400">
                      Retries: {item.retry_count} / {item.max_retries}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-300">{item.error_message}</p>
                  <div className="mt-1 text-[11px] text-slate-500">
                    {item.lead_id && (
                      <button onClick={() => onOpenLead(item.lead_id!)} className="mr-3 text-blue-400 hover:underline">
                        Lead {item.lead_id}
                      </button>
                    )}
                    Created {formatDate(item.created_at)}
                  </div>
                </div>
                {item.status !== 'resolved' && item.status !== 'dead_letter' && (
                  <button
                    disabled={retryingId === item.id}
                    onClick={() => handleRetry(item.id)}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${retryingId === item.id ? 'animate-spin' : ''}`} />
                    Retry Now
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>

      <Card
        title={`Automated Follow-up Messages (${followups.length})`}
        subtitle="Simulated outbound email, WhatsApp, Instagram DM, and consultation invitations (logged in SQLite)"
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="pb-2.5 pr-4">Action</th>
                <th className="pb-2.5 pr-4">Channel &amp; Recipient</th>
                <th className="pb-2.5 pr-4">Subject</th>
                <th className="pb-2.5 pr-4">Status</th>
                <th className="pb-2.5 pr-4">Retries</th>
                <th className="pb-2.5">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {followups.map((f) => (
                <tr key={f.id}>
                  <td className="py-3 pr-4 font-medium text-slate-200">{f.action_type}</td>
                  <td className="py-3 pr-4 text-slate-300">
                    {f.channel} • <span className="font-mono text-slate-400">{f.recipient_masked}</span>
                  </td>
                  <td className="py-3 pr-4 text-slate-200">
                    <div>{f.subject}</div>
                    {f.lead_id && (
                      <button onClick={() => onOpenLead(f.lead_id)} className="text-[11px] text-blue-400 hover:underline">
                        {f.lead_id}
                      </button>
                    )}
                  </td>
                  <td className="py-3 pr-4">
                    <DeliveryBadge status={f.delivery_status} />
                  </td>
                  <td className="py-3 pr-4 font-mono text-slate-300">{f.retry_count}</td>
                  <td className="py-3 text-slate-400">{formatDate(f.sent_at || f.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title={`Incoming Webhook Events (${webhooks.length})`} subtitle="Idempotent event registry (simulated payloads)">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="pb-2.5 pr-4">Event ID</th>
                <th className="pb-2.5 pr-4">Source</th>
                <th className="pb-2.5 pr-4">Status</th>
                <th className="pb-2.5 pr-4">Lead</th>
                <th className="pb-2.5">Received</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {webhooks.map((w) => (
                <tr key={w.id}>
                  <td className="py-2.5 pr-4 font-mono text-slate-200">{w.event_id}</td>
                  <td className="py-2.5 pr-4 capitalize text-slate-300">{w.source}</td>
                  <td className="py-2.5 pr-4">
                    <DeliveryBadge status={w.status === 'processed' ? 'sent' : w.status} />
                  </td>
                  <td className="py-2.5 pr-4">
                    {w.lead_id ? (
                      <button onClick={() => onOpenLead(w.lead_id!)} className="text-blue-400 hover:underline">
                        {w.lead_id}
                      </button>
                    ) : (
                      '—'
                    )}
                  </td>
                  <td className="py-2.5 text-slate-400">{formatDate(w.received_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
