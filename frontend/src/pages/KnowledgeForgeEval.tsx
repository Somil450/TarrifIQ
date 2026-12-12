import React from 'react'
import { BarChart3, CheckCircle2, XCircle } from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { aiApi } from '../services/api'

export const KnowledgeForgeEval: React.FC = () => {
  const { data, loading, error, reload } = useAsync(() => aiApi.getBenchmarks(), [])

  if (loading) {
    return <div className="text-sm text-slate-400 py-10">Loading Knowledge Forge evaluation results...</div>
  }
  if (error || !data?.available) {
    return (
      <div className="rounded-xl bg-[#0f172a] border border-slate-800 p-6 space-y-3">
        <h1 className="text-xl font-semibold text-slate-100">Knowledge Forge Evaluation</h1>
        <p className="text-sm text-slate-400">
          {error || 'No benchmark summary file generated yet. Run benchmarks/run_knowledge_forge_eval.py to produce verified results.'}
        </p>
        <button
          onClick={() => void reload()}
          className="px-3 py-1.5 rounded-lg bg-cyan-600 text-white text-xs font-medium"
        >
          Reload
        </button>
      </div>
    )
  }

  const configs: Array<Record<string, any>> = data.configurations || []
  const ablation: Record<string, any> = data.strict_kg_ablation || {}
  const scenarios: Array<Record<string, any>> = data.scenarios || []

  const metrics = [
    { key: 'permissibility_accuracy', label: 'Trade Permissibility Accuracy' },
    { key: 'fta_accuracy', label: 'FTA Eligibility Accuracy' },
    { key: 'decision_accuracy', label: 'Final Decision Accuracy' },
    { key: 'evidence_completeness', label: 'Citation & Evidence Rate' },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-100 tracking-tight flex items-center gap-2">
            <BarChart3 className="w-6 h-6 text-cyan-400" />
            Knowledge Forge Benchmark & KG Ablation
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Controlled evaluation across {data.total_scenarios} trade scenarios · Model: {data.model_used} · Generated {data.generated_at}
          </p>
        </div>
        <button
          onClick={() => void reload()}
          className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700"
        >
          Refresh Results
        </button>
      </div>

      {/* 4-Way Configuration Comparison */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        {configs.map((cfg) => (
          <div key={cfg.config_id} className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-4 space-y-3">
            <div>
              <div className="text-[11px] uppercase tracking-wider text-cyan-400">{cfg.config_id}</div>
              <div className="text-sm font-semibold text-slate-100 mt-0.5">{cfg.label}</div>
            </div>
            <div className="space-y-2">
              {metrics.map((m) => {
                const pct = Math.round((cfg[m.key] || 0) * 100)
                return (
                  <div key={m.key} className="space-y-1">
                    <div className="flex justify-between text-[11px] text-slate-400">
                      <span>{m.label}</span>
                      <span className="font-mono text-slate-200">{pct}%</span>
                    </div>
                    <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                      <div className="h-full bg-cyan-500 rounded-full" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                )
              })}
            </div>
            <div className="text-[11px] font-mono text-slate-400 pt-1 border-t border-slate-800">
              Avg latency: {cfg.avg_latency_ms} ms · Unsupported claims: {Math.round((cfg.unsupported_claim_rate || 0) * 100)}%
            </div>
          </div>
        ))}
      </div>

      {/* Strict KG Ablation */}
      {ablation.without_kg && ablation.with_kg && (
        <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-4">
          <h2 className="text-sm font-semibold text-slate-200 uppercase tracking-wider">
            Strict KG Ablation (Identical Qwen Model, Hybrid RAG & Deterministic Tools)
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {[
              { title: 'Without Knowledge Graph (Flat Facts + RAG + Tools)', d: ablation.without_kg, color: 'bg-slate-500' },
              { title: 'With Knowledge Graph (KG Traversal + RAG + Tools)', d: ablation.with_kg, color: 'bg-teal-500' },
            ].map((side) => (
              <div key={side.title} className="rounded-lg bg-slate-900/80 border border-slate-800 p-4 space-y-2.5">
                <div className="text-xs font-semibold text-slate-100">{side.title}</div>
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="text-slate-400">Multi-hop Reasoning: <span className="font-mono text-slate-100">{Math.round((side.d.multi_hop_accuracy || 0) * 100)}%</span></div>
                  <div className="text-slate-400">Decision Accuracy: <span className="font-mono text-slate-100">{Math.round((side.d.decision_accuracy || 0) * 100)}%</span></div>
                  <div className="text-slate-400">Evidence Paths: <span className="font-mono text-slate-100">{Math.round((side.d.evidence_completeness || 0) * 100)}%</span></div>
                  <div className="text-slate-400">Avg Latency: <span className="font-mono text-slate-100">{side.d.avg_latency_ms} ms</span></div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Scenario Table */}
      <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 overflow-x-auto">
        <h2 className="text-sm font-semibold text-slate-200 uppercase tracking-wider mb-3">
          Scenario Breakdown ({scenarios.length} Verified Fixtures)
        </h2>
        <table className="w-full text-xs text-left">
          <thead>
            <tr className="border-b border-slate-800 text-slate-400 uppercase text-[11px]">
              <th className="py-2 pr-3">ID</th>
              <th className="py-2 pr-3">Category</th>
              <th className="py-2 pr-3">Expected Decision</th>
              <th className="py-2 pr-3">Config A (Direct)</th>
              <th className="py-2 pr-3">Config C (RAG+KG)</th>
              <th className="py-2 pr-3">Config D (Full)</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {scenarios.map((s) => (
              <tr key={s.id} className="text-slate-300">
                <td className="py-2 pr-3 font-mono">{s.id}</td>
                <td className="py-2 pr-3">{s.category}</td>
                <td className="py-2 pr-3 font-mono text-[11px]">{s.expected_decision}</td>
                <td className="py-2 pr-3">
                  {s.config_a_pass ? <CheckCircle2 className="w-4 h-4 text-teal-400" /> : <XCircle className="w-4 h-4 text-rose-400" />}
                </td>
                <td className="py-2 pr-3">
                  {s.config_c_pass ? <CheckCircle2 className="w-4 h-4 text-teal-400" /> : <XCircle className="w-4 h-4 text-rose-400" />}
                </td>
                <td className="py-2 pr-3">
                  {s.config_d_pass ? <CheckCircle2 className="w-4 h-4 text-teal-400" /> : <XCircle className="w-4 h-4 text-rose-400" />}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
