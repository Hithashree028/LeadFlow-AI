import { useEffect, useState } from 'react';
import { ArrowUpDown, Eye, Search } from 'lucide-react';
import {
  Card,
  CategoryBadge,
  ErrorBanner,
  formatDate,
  LoadingState,
  RiskBadge,
  StatusBadge,
} from '../components/Badges';
import { api } from '../services/api';
import type { LeadSummary } from '../types';

export function LeadsPage({ onSelectLead }: { onSelectLead: (leadId: string) => void }) {
  const [leads, setLeads] = useState<LeadSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('');
  const [source, setSource] = useState('');
  const [status, setStatus] = useState('');
  const [sortBy, setSortBy] = useState<'created_at' | 'score'>('created_at');
  const [sortDir, setSortDir] = useState<'desc' | 'asc'>('desc');

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getLeads({
        search: search || undefined,
        category: category || undefined,
        source: source || undefined,
        status: status || undefined,
        sort_by: sortBy,
        sort_dir: sortDir,
      });
      setLeads(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load leads');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [category, source, status, sortBy, sortDir]);

  const toggleSort = (col: 'created_at' | 'score') => {
    if (sortBy === col) {
      setSortDir((prev) => (prev === 'desc' ? 'asc' : 'desc'));
    } else {
      setSortBy(col);
      setSortDir('desc');
    }
  };

  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && load()}
              placeholder="Search name, email, company, service, message..."
              className="w-full rounded-lg border border-slate-700 bg-navy-950 py-2 pl-9 pr-3 text-sm text-slate-100 placeholder:text-slate-500 focus:border-blue-500 focus:outline-none"
            />
          </div>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            aria-label="Filter by category"
            className="rounded-lg border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-slate-200 focus:border-blue-500 focus:outline-none"
          >
            <option value="">All Categories</option>
            <option value="Hot">Hot</option>
            <option value="Warm">Warm</option>
            <option value="Cold">Cold</option>
          </select>
          <select
            value={source}
            onChange={(e) => setSource(e.target.value)}
            aria-label="Filter by source"
            className="rounded-lg border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-slate-200 focus:border-blue-500 focus:outline-none"
          >
            <option value="">All Sources</option>
            <option value="website">Website</option>
            <option value="instagram">Instagram</option>
          </select>
          <select
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            aria-label="Filter by status"
            className="rounded-lg border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-slate-200 focus:border-blue-500 focus:outline-none"
          >
            <option value="">All Statuses</option>
            <option value="New">New</option>
            <option value="Qualifying">Qualifying</option>
            <option value="Scored">Scored</option>
            <option value="Follow-up Sent">Follow-up Sent</option>
            <option value="Handed Over">Handed Over</option>
            <option value="Closed">Closed</option>
            <option value="Opted-out">Opted-out</option>
          </select>
          <button
            onClick={load}
            className="rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-500"
          >
            Apply
          </button>
        </div>
      </Card>

      {error && <ErrorBanner message={error} onRetry={load} />}
      {loading ? (
        <LoadingState label="Fetching CRM leads..." />
      ) : leads.length === 0 ? (
        <Card>
          <div className="py-10 text-center text-sm text-slate-400">
            No leads match the selected filters.
          </div>
        </Card>
      ) : (
        <Card title={`CRM Leads (${leads.length})`} subtitle="Click any lead to inspect full evidence, score breakdown, and audit trail">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-800 text-xs uppercase tracking-wider text-slate-400">
                  <th className="pb-3 pr-4">Lead / Contact</th>
                  <th className="pb-3 pr-4">Sources</th>
                  <th className="pb-3 pr-4">Service & Need</th>
                  <th className="pb-3 pr-4">
                    <button
                      onClick={() => toggleSort('score')}
                      className="inline-flex items-center gap-1 hover:text-white"
                    >
                      Score <ArrowUpDown className="h-3 w-3" />
                    </button>
                  </th>
                  <th className="pb-3 pr-4">Confidence</th>
                  <th className="pb-3 pr-4">Status & Risks</th>
                  <th className="pb-3 pr-4">
                    <button
                      onClick={() => toggleSort('created_at')}
                      className="inline-flex items-center gap-1 hover:text-white"
                    >
                      Created <ArrowUpDown className="h-3 w-3" />
                    </button>
                  </th>
                  <th className="pb-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {leads.map((lead) => (
                  <tr
                    key={lead.id}
                    onClick={() => onSelectLead(lead.id)}
                    className="cursor-pointer transition hover:bg-navy-800/50"
                  >
                    <td className="py-3.5 pr-4">
                      <div className="font-medium text-slate-100">{lead.name || 'Unnamed Prospect'}</div>
                      <div className="text-xs text-slate-400">
                        {lead.email || lead.phone || lead.company || lead.id}
                      </div>
                    </td>
                    <td className="py-3.5 pr-4">
                      <div className="flex flex-wrap gap-1">
                        {Array.from(new Set(lead.source_identifiers.map((s) => s.source))).map((src) => (
                          <span
                            key={src}
                            className="rounded border border-slate-700 bg-navy-950 px-2 py-0.5 text-[11px] capitalize text-slate-300"
                          >
                            {src}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="py-3.5 pr-4">
                      <div className="text-xs font-medium text-slate-200">
                        {lead.service_required || 'Unspecified'}
                      </div>
                      <div className="text-xs text-slate-400">
                        {lead.budget ? `${lead.budget.toLocaleString()} ${lead.budget_currency || 'INR'}` : 'No budget'}
                        {lead.timeline ? ` • ${lead.timeline}` : ''}
                      </div>
                    </td>
                    <td className="py-3.5 pr-4">
                      <div className="flex items-center gap-2">
                        <CategoryBadge category={lead.category} />
                        <span className="font-mono text-xs font-semibold text-slate-200">
                          {lead.score ?? '—'}
                        </span>
                      </div>
                    </td>
                    <td className="py-3.5 pr-4 font-mono text-xs text-slate-300">
                      {lead.confidence !== null ? `${Math.round(lead.confidence * 100)}%` : '—'}
                    </td>
                    <td className="py-3.5 pr-4">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <StatusBadge status={lead.status} />
                        {lead.risk_flags.slice(0, 2).map((rf) => (
                          <RiskBadge key={rf} flag={rf} />
                        ))}
                      </div>
                    </td>
                    <td className="py-3.5 pr-4 text-xs text-slate-400">{formatDate(lead.created_at)}</td>
                    <td className="py-3.5 text-right">
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          onSelectLead(lead.id);
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1 text-xs text-slate-200 hover:border-blue-500 hover:text-blue-300"
                      >
                        <Eye className="h-3.5 w-3.5" /> Inspect
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
