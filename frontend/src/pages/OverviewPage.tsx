import { useEffect, useState } from 'react';
import {
  Activity,
  AlertOctagon,
  Clock,
  Cpu,
  Flame,
  MailCheck,
  ShieldAlert,
  Snowflake,
  Sun,
  Users,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Card, ErrorBanner, formatDate, LoadingState } from '../components/Badges';
import { api } from '../services/api';
import type { AnalyticsData, HealthResponse } from '../types';

const CATEGORY_COLORS: Record<string, string> = {
  Hot: '#f43f5e',
  Warm: '#f59e0b',
  Cold: '#38bdf8',
};

const SOURCE_COLORS = ['#6366f1', '#3b82f6'];

export function OverviewPage({ onOpenLead }: { onOpenLead: (id: string) => void }) {
  const [data, setData] = useState<AnalyticsData | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [analyticsRes, healthRes] = await Promise.all([api.getAnalytics(), api.getHealth()]);
      setData(analyticsRes);
      setHealth(healthRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load analytics');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  if (loading) return <LoadingState label="Loading overview metrics..." />;
  if (error || !data) return <ErrorBanner message={error || 'No analytics available'} onRetry={load} />;

  const k = data.kpis;
  const kpiCards = [
    { label: 'Total Leads', value: k.total_leads, icon: Users, accent: 'text-blue-400 bg-blue-500/10' },
    { label: 'Hot Leads', value: k.hot_leads, icon: Flame, accent: 'text-rose-400 bg-rose-500/10' },
    { label: 'Warm Leads', value: k.warm_leads, icon: Sun, accent: 'text-amber-400 bg-amber-500/10' },
    { label: 'Cold Leads', value: k.cold_leads, icon: Snowflake, accent: 'text-sky-400 bg-sky-500/10' },
    { label: 'Pending Qualification', value: k.pending_qualification, icon: Clock, accent: 'text-indigo-400 bg-indigo-500/10' },
    { label: 'Human Handovers', value: k.human_handovers, icon: ShieldAlert, accent: 'text-amber-300 bg-amber-500/10' },
    { label: 'Follow-ups Sent (Sim)', value: k.followups_sent, icon: MailCheck, accent: 'text-emerald-400 bg-emerald-500/10' },
    { label: 'Failed Actions', value: k.failed_actions, icon: AlertOctagon, accent: 'text-rose-400 bg-rose-500/10' },
  ];

  const extStats = data.extraction_stats;

  return (
    <div className="space-y-6">
      {health && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-navy-900/90 px-5 py-3 text-xs">
          <div className="flex items-center gap-2.5">
            <Cpu className="h-4 w-4 text-blue-400" />
            <span className="font-semibold text-slate-200">Provider Status:</span>
            <span className="rounded bg-navy-950 px-2 py-0.5 font-mono text-blue-300">
              {health.runtime_status.replace(/_/g, ' ')}
            </span>
            <span className="text-slate-400">Model: {health.model}</span>
          </div>
          {extStats && (
            <div className="flex flex-wrap items-center gap-4 text-slate-400">
              <span>
                Gemini Runs: <strong className="text-slate-200">{extStats.gemini_qualifications}</strong>
              </span>
              <span>
                Fallback Runs: <strong className="text-slate-200">{extStats.fallback_qualifications}</strong>
              </span>
              <span>
                Last Verified LLM:{' '}
                <strong className="text-slate-200">
                  {extStats.telemetry.last_successful_llm_at
                    ? formatDate(extStats.telemetry.last_successful_llm_at)
                    : 'Not called this session'}
                </strong>
              </span>
            </div>
          )}
        </div>
      )}

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        {kpiCards.map((item) => {
          const Icon = item.icon;
          return (
            <div
              key={item.label}
              className="rounded-xl border border-slate-800/90 bg-navy-900/90 p-4 shadow-sm"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-400">{item.label}</span>
                <span className={`rounded-lg p-2 ${item.accent}`}>
                  <Icon className="h-4 w-4" />
                </span>
              </div>
              <div className="mt-2 text-2xl font-bold tracking-tight text-white">{item.value}</div>
            </div>
          );
        })}
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card
          title="Lead Score Distribution"
          subtitle={`Avg Score: ${k.avg_score}/100 • Avg Confidence: ${(k.avg_confidence * 100).toFixed(0)}%`}
        >
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.category_distribution}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="name" stroke="#94a3b8" fontSize={12} />
                <YAxis stroke="#94a3b8" fontSize={12} allowDecimals={false} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#0b1220', borderColor: '#334155', borderRadius: 8 }}
                  itemStyle={{ color: '#f8fafc' }}
                />
                <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                  {data.category_distribution.map((entry) => (
                    <Cell key={entry.name} fill={CATEGORY_COLORS[entry.name] || '#3b82f6'} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card title="Lead Source Distribution" subtitle="Simulated webhook channels consolidated in SQLite CRM">
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={data.source_distribution}
                  dataKey="count"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  innerRadius={55}
                  outerRadius={88}
                  paddingAngle={4}
                  label={({ name, count }) => `${name}: ${count}`}
                >
                  {data.source_distribution.map((entry, idx) => (
                    <Cell key={entry.name} fill={SOURCE_COLORS[idx % SOURCE_COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{ backgroundColor: '#0b1220', borderColor: '#334155', borderRadius: 8 }}
                  itemStyle={{ color: '#f8fafc' }}
                />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      <Card title="Recent Workflow Activity" subtitle="Real-time audit trail from SQLite CRM">
        {data.recent_activities.length === 0 ? (
          <p className="text-sm text-slate-400">No activity recorded yet.</p>
        ) : (
          <div className="divide-y divide-slate-800/80">
            {data.recent_activities.map((act) => (
              <div key={act.id} className="flex items-start justify-between gap-4 py-3">
                <div className="flex items-start gap-3">
                  <span className="mt-0.5 rounded-lg bg-blue-500/10 p-1.5 text-blue-400">
                    <Activity className="h-3.5 w-3.5" />
                  </span>
                  <div>
                    <p className="text-sm text-slate-200">{act.description}</p>
                    <div className="mt-1 flex items-center gap-2 text-xs text-slate-400">
                      <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-300">
                        {act.activity_type}
                      </span>
                      <span>by {act.actor}</span>
                      <button onClick={() => onOpenLead(act.lead_id)} className="text-blue-400 hover:underline">
                        {act.lead_id}
                      </button>
                    </div>
                  </div>
                </div>
                <span className="shrink-0 text-xs text-slate-500">{formatDate(act.created_at)}</span>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
