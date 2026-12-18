import { useEffect, useState } from 'react';
import { Card, CategoryBadge, ErrorBanner, LoadingState } from '../components/Badges';
import { api } from '../services/api';
import type { EvaluationData } from '../types';

export function EvaluationPage() {
  const [data, setData] = useState<EvaluationData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.getEvaluation());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load evaluation results');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  if (loading) return <LoadingState label="Loading evaluation harness metrics..." />;
  if (error) return <ErrorBanner message={error} onRetry={load} />;
  if (!data?.available || !data.metrics) {
    return (
      <Card title="Evaluation Center">
        <p className="text-sm text-slate-300">
          {data?.message || 'Run `python -m evaluation.run_evaluation` to populate evaluation metrics.'}
        </p>
      </Card>
    );
  }

  const m = data.metrics;
  const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

  const metricCards = [
    { label: 'Dataset Size', val: String(m.dataset_size) },
    { label: 'Overall Accuracy', val: pct(m.overall_accuracy) },
    { label: 'Hot-Lead Recall', val: pct(m.hot_lead_recall) },
    { label: 'Extraction Accuracy', val: pct(m.field_extraction_accuracy) },
    { label: 'Routing Correctness', val: pct(m.routing_correctness) },
    { label: 'Duplicate Handling', val: pct(m.duplicate_handling_correctness) },
    {
      label: 'Guardrail / Handover',
      val: m.guardrail_correctness !== undefined ? pct(m.guardrail_correctness) : 'N/A',
    },
    { label: 'Avg Latency', val: `${m.average_latency_ms.toFixed(2)} ms` },
  ];

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        {metricCards.map((c) => (
          <div key={c.label} className="rounded-xl border border-slate-800 bg-navy-900/90 p-4">
            <div className="text-xs text-slate-400">{c.label}</div>
            <div className="mt-1.5 text-xl font-bold capitalize text-white">{c.val}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card title="Per-Class Precision & Recall" subtitle="Computed via scikit-learn on synthetic evaluation dataset">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="pb-2.5">Class</th>
                <th className="pb-2.5">Precision</th>
                <th className="pb-2.5">Recall</th>
                <th className="pb-2.5">F1</th>
                <th className="pb-2.5">Support</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {Object.entries(m.per_class).map(([cls, stats]) => (
                <tr key={cls}>
                  <td className="py-3">
                    <CategoryBadge category={cls} />
                  </td>
                  <td className="py-3 font-mono text-slate-200">{pct(stats.precision)}</td>
                  <td className="py-3 font-mono text-slate-200">{pct(stats.recall)}</td>
                  <td className="py-3 font-mono text-slate-200">{pct(stats.f1)}</td>
                  <td className="py-3 font-mono text-slate-400">{stats.support}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>

        <Card title="Confusion Matrix" subtitle="Rows = Expected Category, Columns = Predicted Category">
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-center text-xs">
              <thead>
                <tr>
                  <th className="p-2 text-left text-slate-400">Actual \ Pred</th>
                  {m.confusion_matrix.labels.map((lbl) => (
                    <th key={lbl} className="p-2 font-semibold text-slate-200">
                      {lbl}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {m.confusion_matrix.matrix.map((row, rIdx) => (
                  <tr key={m.confusion_matrix.labels[rIdx]} className="border-t border-slate-800">
                    <td className="p-2 text-left font-semibold text-slate-200">
                      {m.confusion_matrix.labels[rIdx]}
                    </td>
                    {row.map((val, cIdx) => (
                      <td
                        key={cIdx}
                        className={`p-3 font-mono font-bold ${
                          rIdx === cIdx ? 'bg-blue-500/20 text-blue-200' : val > 0 ? 'bg-rose-500/15 text-rose-300' : 'text-slate-500'
                        }`}
                      >
                        {val}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-3 text-[11px] text-slate-400">{m.cost_note}</p>
        </Card>
      </div>

      {data.prompt_comparison && data.prompt_comparison.length > 0 && (
        <Card title="Prompt Comparison (V1 vs V2)" subtitle="Honest evaluation status across versioned qualification prompts">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  {Object.keys(data.prompt_comparison[0]).map((col) => (
                    <th key={col} className="pb-2.5 pr-4">
                      {col}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {data.prompt_comparison.map((row, i) => (
                  <tr key={i}>
                    {Object.values(row).map((val, j) => (
                      <td key={j} className="py-2.5 pr-4 text-slate-200">
                        {val}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {data.results && (
        <Card title={`Case-Level Evaluation Results (${data.results.length})`}>
          <div className="max-h-96 overflow-y-auto">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-navy-900">
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="pb-2.5 pr-3">ID</th>
                  <th className="pb-2.5 pr-3">Group</th>
                  <th className="pb-2.5 pr-3">Expected</th>
                  <th className="pb-2.5 pr-3">Predicted</th>
                  <th className="pb-2.5 pr-3">Score / Conf</th>
                  <th className="pb-2.5 pr-3">Route</th>
                  <th className="pb-2.5">Message Preview</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {data.results.map((r) => (
                  <tr key={r.case_id}>
                    <td className="py-2.5 pr-3 font-mono text-slate-300">{r.case_id}</td>
                    <td className="py-2.5 pr-3 text-slate-400">{r.group}</td>
                    <td className="py-2.5 pr-3">
                      <CategoryBadge category={r.expected_category} />
                    </td>
                    <td className="py-2.5 pr-3">
                      <CategoryBadge category={r.predicted_category} />
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-slate-200">
                      {r.score} ({Math.round(r.confidence * 100)}%)
                    </td>
                    <td className="py-2.5 pr-3">
                      <span className={r.route_correct ? 'text-emerald-400' : 'text-rose-400'}>
                        {r.predicted_route}
                      </span>
                    </td>
                    <td className="py-2.5 text-slate-400">{r.message_preview}</td>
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
