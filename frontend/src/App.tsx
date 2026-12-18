import React, { useEffect, useState } from 'react';
import {
  Activity,
  BarChart3,
  Bot,
  LayoutDashboard,
  Plus,
  Settings,
  ShieldAlert,
  Users,
} from 'lucide-react';
import { SimulateWebhookModal } from './components/SimulateWebhookModal';
import { AutomationPage } from './pages/AutomationPage';
import { EvaluationPage } from './pages/EvaluationPage';
import { HandoverPage } from './pages/HandoverPage';
import { LeadDetailPage } from './pages/LeadDetailPage';
import { LeadsPage } from './pages/LeadsPage';
import { OverviewPage } from './pages/OverviewPage';
import { SettingsPage } from './pages/SettingsPage';
import { api } from './services/api';
import type { HealthResponse } from './types';

type NavKey = 'overview' | 'leads' | 'handover' | 'automation' | 'evaluation' | 'settings';

function formatRuntimeBadge(health: HealthResponse | null): { label: string; sub: string; tone: string } {
  if (!health) {
    return { label: 'Backend Unreachable', sub: 'Start FastAPI on :8000', tone: 'text-rose-300' };
  }
  switch (health.runtime_status) {
    case 'gemini_active_verified':
      return {
        label: `Gemini Verified (${health.model})`,
        sub: `Fallback used ${health.telemetry.fallback_used_count}x`,
        tone: 'text-emerald-300',
      };
    case 'gemini_degraded_using_fallback':
      return {
        label: 'Gemini Failed → Fallback',
        sub: health.telemetry.last_error_category || 'Deterministic safety active',
        tone: 'text-amber-300',
      };
    case 'gemini_configured_verified_in_db':
      return {
        label: `Gemini Ready (${health.model})`,
        sub: `${health.historical_counts.gemini_qualifications} LLM / ${health.historical_counts.fallback_qualifications} fallback runs`,
        tone: 'text-blue-300',
      };
    case 'gemini_configured_unverified':
      return {
        label: `Gemini Configured (${health.model})`,
        sub: 'Unverified this session until called',
        tone: 'text-amber-200',
      };
    default:
      return {
        label: 'Deterministic Fallback Mode',
        sub: 'No Gemini API key configured',
        tone: 'text-slate-300',
      };
  }
}

export function App() {
  const [activeNav, setActiveNav] = useState<NavKey>('overview');
  const [selectedLeadId, setSelectedLeadId] = useState<string | null>(null);
  const [simulateOpen, setSimulateOpen] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);
  const [health, setHealth] = useState<HealthResponse | null>(null);

  useEffect(() => {
    api
      .getHealth()
      .then((h) => setHealth(h))
      .catch(() => setHealth(null));
  }, [refreshTick]);

  const openLead = (id: string) => {
    setSelectedLeadId(id);
    setActiveNav('leads');
  };

  const navItems: Array<{ key: NavKey; label: string; icon: React.ComponentType<{ className?: string }> }> = [
    { key: 'overview', label: 'Overview', icon: LayoutDashboard },
    { key: 'leads', label: 'Lead Management', icon: Users },
    { key: 'handover', label: 'Human Handover', icon: ShieldAlert },
    { key: 'automation', label: 'Automation & Errors', icon: Activity },
    { key: 'evaluation', label: 'Evaluation Center', icon: BarChart3 },
    { key: 'settings', label: 'Settings', icon: Settings },
  ];

  const pageTitle = selectedLeadId
    ? 'Lead Dossier'
    : navItems.find((n) => n.key === activeNav)?.label || 'Overview';
  const runtimeInfo = formatRuntimeBadge(health);

  return (
    <div className="flex min-h-screen bg-navy-950 text-slate-100">
      {/* Sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-800/90 bg-navy-900/95 md:flex">
        <div className="flex items-center gap-2.5 border-b border-slate-800/80 px-5 py-4">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-600/20 text-blue-400 ring-1 ring-blue-500/40">
            <Bot className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white">LeadFlow AI</div>
            <div className="text-[11px] text-slate-400">Prewise Digital CRM</div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = activeNav === item.key;
            return (
              <button
                key={item.key}
                onClick={() => {
                  setActiveNav(item.key);
                  setSelectedLeadId(null);
                }}
                className={`flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-left text-xs font-medium transition ${
                  active
                    ? 'bg-blue-600/15 text-blue-300 ring-1 ring-blue-500/30'
                    : 'text-slate-400 hover:bg-navy-800 hover:text-slate-200'
                }`}
              >
                <Icon className="h-4 w-4" />
                {item.label}
              </button>
            );
          })}
        </nav>

        <div className="space-y-2 border-t border-slate-800/80 p-4">
          <div className="rounded-xl border border-slate-800 bg-navy-950 p-3 text-[11px]">
            <div className="text-slate-400">Runtime Engine</div>
            <div className={`mt-0.5 font-semibold ${runtimeInfo.tone}`}>{runtimeInfo.label}</div>
            <div className="mt-1 text-[10px] text-slate-500">{runtimeInfo.sub}</div>
          </div>
          <div className="rounded-xl border border-slate-800/80 bg-navy-950/60 px-3 py-2 text-[10px] text-slate-400">
            Webhooks, emails &amp; bookings are <span className="font-semibold text-slate-300">simulated</span> locally; SQLite CRM is live.
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/90 bg-navy-900/70 px-6 py-4 backdrop-blur">
          <div className="flex items-center gap-3">
            <h1 className="text-lg font-semibold text-white">{pageTitle}</h1>
            <select
              aria-label="Mobile Navigation"
              value={activeNav}
              onChange={(e) => {
                setActiveNav(e.target.value as NavKey);
                setSelectedLeadId(null);
              }}
              className="rounded-lg border border-slate-700 bg-navy-950 px-2.5 py-1 text-xs text-slate-200 md:hidden"
            >
              {navItems.map((n) => (
                <option key={n.key} value={n.key}>
                  {n.label}
                </option>
              ))}
            </select>
          </div>

          <button
            onClick={() => setSimulateOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white shadow-sm hover:bg-blue-500"
          >
            <Plus className="h-3.5 w-3.5" /> Simulate Webhook
          </button>
        </header>

        <main className="flex-1 p-6" key={`${activeNav}-${selectedLeadId || ''}-${refreshTick}`}>
          {activeNav === 'overview' && <OverviewPage onOpenLead={openLead} />}
          {activeNav === 'leads' && !selectedLeadId && <LeadsPage onSelectLead={(id) => setSelectedLeadId(id)} />}
          {activeNav === 'leads' && selectedLeadId && (
            <LeadDetailPage
              leadId={selectedLeadId}
              onBack={() => setSelectedLeadId(null)}
              onMutated={() => setRefreshTick((t) => t + 1)}
            />
          )}
          {activeNav === 'handover' && <HandoverPage onOpenLead={openLead} />}
          {activeNav === 'automation' && <AutomationPage onOpenLead={openLead} />}
          {activeNav === 'evaluation' && <EvaluationPage />}
          {activeNav === 'settings' && <SettingsPage />}
        </main>
      </div>

      <SimulateWebhookModal
        open={simulateOpen}
        onClose={() => setSimulateOpen(false)}
        onSuccess={() => setRefreshTick((t) => t + 1)}
      />
    </div>
  );
}

export default App;
