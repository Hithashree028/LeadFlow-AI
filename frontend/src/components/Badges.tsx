import React from 'react';
import { AlertTriangle, CheckCircle2, Flame, ShieldAlert, Snowflake, Sun } from 'lucide-react';

export function CategoryBadge({ category }: { category: string | null }) {
  if (!category) {
    return (
      <span className="inline-flex items-center rounded-full border border-slate-700 bg-slate-800/80 px-2.5 py-0.5 text-xs font-medium text-slate-300">
        Unscored
      </span>
    );
  }
  const styles: Record<string, string> = {
    Hot: 'border-rose-500/40 bg-rose-500/15 text-rose-300',
    Warm: 'border-amber-500/40 bg-amber-500/15 text-amber-300',
    Cold: 'border-sky-500/40 bg-sky-500/15 text-sky-300',
  };
  const Icon = category === 'Hot' ? Flame : category === 'Warm' ? Sun : Snowflake;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
        styles[category] || 'border-slate-700 bg-slate-800 text-slate-300'
      }`}
    >
      <Icon className="h-3 w-3" />
      {category}
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    New: 'border-slate-600 bg-slate-800 text-slate-200',
    Qualifying: 'border-indigo-500/40 bg-indigo-500/15 text-indigo-300',
    Scored: 'border-blue-500/40 bg-blue-500/15 text-blue-300',
    'Follow-up Sent': 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300',
    'Handed Over': 'border-amber-500/40 bg-amber-500/15 text-amber-300',
    Closed: 'border-slate-600 bg-slate-800/60 text-slate-400',
    'Opted-out': 'border-rose-500/40 bg-rose-500/15 text-rose-300',
  };
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium ${
        styles[status] || 'border-slate-700 bg-slate-800 text-slate-300'
      }`}
    >
      {status}
    </span>
  );
}

export function RiskBadge({ flag }: { flag: string }) {
  const isCritical = ['legal_threat', 'complaint', 'abusive_content', 'human_request', 'prompt_injection_attempt'].includes(
    flag,
  );
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium ${
        isCritical
          ? 'border-rose-500/40 bg-rose-500/15 text-rose-300'
          : 'border-amber-500/40 bg-amber-500/15 text-amber-300'
      }`}
    >
      {isCritical ? <ShieldAlert className="h-3 w-3" /> : <AlertTriangle className="h-3 w-3" />}
      {flag.replace(/_/g, ' ')}
    </span>
  );
}

export function DeliveryBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    sent: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300',
    pending: 'border-blue-500/40 bg-blue-500/15 text-blue-300',
    failed: 'border-rose-500/40 bg-rose-500/15 text-rose-300',
    suppressed: 'border-slate-600 bg-slate-800 text-slate-400',
    resolved: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300',
    dead_letter: 'border-rose-500/40 bg-rose-500/15 text-rose-300',
  };
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-medium ${
        styles[status] || 'border-slate-700 bg-slate-800 text-slate-300'
      }`}
    >
      {status === 'sent' || status === 'resolved' ? <CheckCircle2 className="h-3 w-3" /> : null}
      {status}
    </span>
  );
}

export function Card({
  title,
  subtitle,
  action,
  children,
  className = '',
}: {
  title?: string;
  subtitle?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={`rounded-xl border border-slate-800/90 bg-navy-900/90 shadow-sm ${className}`}>
      {(title || action) && (
        <div className="flex items-center justify-between border-b border-slate-800/80 px-5 py-3.5">
          <div>
            {title && <h3 className="text-sm font-semibold text-slate-100">{title}</h3>}
            {subtitle && <p className="mt-0.5 text-xs text-slate-400">{subtitle}</p>}
          </div>
          {action}
        </div>
      )}
      <div className="p-5">{children}</div>
    </div>
  );
}

export function LoadingState({ label = 'Loading data...' }: { label?: string }) {
  return (
    <div className="flex items-center justify-center rounded-xl border border-slate-800 bg-navy-900/60 p-12 text-sm text-slate-400">
      <div className="mr-3 h-4 w-4 animate-spin rounded-full border-2 border-blue-500 border-t-transparent" />
      {label}
    </div>
  );
}

export function ErrorBanner({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex items-center justify-between rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
      <span>{message}</span>
      {onRetry && (
        <button
          onClick={onRetry}
          className="rounded-lg border border-rose-400/40 bg-rose-500/20 px-3 py-1 text-xs font-medium text-rose-100 hover:bg-rose-500/30"
        >
          Retry
        </button>
      )}
    </div>
  );
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}
