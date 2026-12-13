import React from 'react'
import { Activity, BarChart3, CheckCircle2, GitBranch, RefreshCw, ShieldCheck, XCircle } from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { aiApi } from '../services/api'

export const KnowledgeForgeEval: React.FC = () => {
  const { data, loading, error, reload } = useAsync(() => aiApi.getBenchmarks(), [])

  if (loading) {
    return (
      <div className="studio-panel p-14 text-center space-y-3">
        <div className="w-7 h-7 rounded-full border-2 border-emerald-400/40 border-t-emerald-400 animate-spin mx-auto" />
        <div className="font-mono text-xs text-zinc-300">Loading Knowledge Forge benchmark &amp; ablation telemetry...</div>
      </div>
    )
  }
  if (error || !data?.available) {
    return (
      <div className="studio-panel p-8 space-y-3">
        <h1 className="font-display text-2xl font-bold text-white">Knowledge Forge Evaluation</h1>
        <p className="text-sm text-zinc-400">
          {error || 'No benchmark summary file generated yet. Run benchmarks/run_knowledge_forge_eval.py to produce verified results.'}
        </p>
        <button
          onClick={() => void reload()}
          className="px-4 py-2 rounded-lg bg-white text-zinc-950 text-xs font-semibold"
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
    { key: 'permissibility_accuracy', label: 'Permissibility Accuracy', color: '#38bdf8' },
    { key: 'fta_accuracy', label: 'FTA Eligibility Accuracy', color: '#a78bfa' },
    { key: 'decision_accuracy', label: 'Final Decision Accuracy', color: '#10b981' },
    { key: 'multi_hop_accuracy', label: 'Multi-Hop Reasoning', color: '#f59e0b' },
  ]

  const cfgShortNames: Record<string, string> = {
    Config_A_Direct_Qwen: 'A · Direct Qwen',
    Config_B_Hybrid_RAG: 'B · Hybrid RAG',
    Config_C_RAG_Plus_KG: 'C · RAG + KG',
    Config_D_Full_System: 'D · Full TarrifIQ',
  }

  return (
    <div className="space-y-7">
      {/* Studio Header */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/[0.08] pb-5">
        <div className="space-y-1.5">
          <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/25 font-mono text-[10px] uppercase tracking-[0.14em] text-emerald-300">
            <Activity className="w-3 h-3" />
            <span>Controlled Ablation · {data.total_scenarios} Validated Trade Scenarios</span>
          </div>
          <h1 className="font-display text-3xl sm:text-4xl font-bold tracking-tight hero-gradient-text flex items-center gap-3">
            <span>Knowledge Forge Benchmark</span>
          </h1>
          <p className="text-sm text-zinc-400">
            Model: <span className="font-mono text-zinc-200">{data.model_used}</span> · Generated{' '}
            <span className="font-mono text-zinc-300">{String(data.generated_at || '').slice(0, 19).replace('T', ' ')}</span>
          </p>
        </div>
        <button
          onClick={() => void reload()}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#0e1118] hover:bg-white/[0.07] text-xs font-medium text-zinc-200 border border-white/[0.1] transition-all"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh Results</span>
        </button>
      </div>

      {/* SVG Grouped Comparison Chart + Strict KG Ablation Side-by-Side */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        <div className="xl:col-span-7 studio-panel p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-zinc-400">
                4-Configuration Progressive Architecture Lift
              </div>
              <h2 className="font-display text-base font-semibold text-white">
                Accuracy Across Evaluation Configurations (%)
              </h2>
            </div>
            <div className="flex flex-wrap items-center gap-3 font-mono text-[10px] text-zinc-300">
              {metrics.map((m) => (
                <span key={m.key} className="inline-flex items-center gap-1.5">
                  <span className="w-2 h-2 rounded-sm" style={{ backgroundColor: m.color }} />
                  {m.label.split(' ')[0]}
                </span>
              ))}
            </div>
          </div>

          <div className="rounded-xl bg-gradient-to-b from-[#07112b] to-[#050a1a] border border-cyan-300/20 p-3 shadow-inner">
            <svg viewBox="0 0 640 245" className="w-full h-auto block">
              {[0, 25, 50, 75, 100].map((tick) => {
                const y = 200 - (tick / 100) * 165
                return (
                  <g key={tick}>
                    <line x1="42" y1={y} x2="620" y2={y} stroke="rgba(255,255,255,0.07)" strokeDasharray="3 4" />
                    <text x="34" y={y + 3} textAnchor="end" fill="#9ca3af" fontSize="9" fontFamily="JetBrains Mono, monospace">
                      {tick}%
                    </text>
                  </g>
                )
              })}

              {configs.map((cfg, groupIdx) => {
                const groupX = 72 + groupIdx * 138
                return (
                  <g key={cfg.config_id}>
                    {metrics.map((m, barIdx) => {
                      const val = Math.round((cfg[m.key] || 0) * 100)
                      const h = Math.max(2, (val / 100) * 165)
                      const x = groupX + barIdx * 24
                      const y = 200 - h
                      return (
                        <g key={m.key}>
                          <rect x={x} y={y} width="18" height={h} rx="3" fill={m.color} fillOpacity="0.9" />
                          <text
                            x={x + 9}
                            y={y - 5}
                            textAnchor="middle"
                            fill="#e4e4e7"
                            fontSize="8.5"
                            fontWeight="600"
                            fontFamily="JetBrains Mono, monospace"
                          >
                            {val}
                          </text>
                        </g>
                      )
                    })}
                    <text
                      x={groupX + 44}
                      y="224"
                      textAnchor="middle"
                      fill={groupIdx === 3 ? '#6ee7b7' : '#d4d4d8'}
                      fontSize="10"
                      fontWeight={groupIdx === 3 ? '700' : '500'}
                      fontFamily="Plus Jakarta Sans, sans-serif"
                    >
                      {cfgShortNames[cfg.config_id] || cfg.config_id}
                    </text>
                  </g>
                )
              })}
            </svg>
          </div>
        </div>

        {/* Strict KG Ablation Highlight */}
        {ablation.without_kg && ablation.with_kg && (
          <div className="xl:col-span-5 studio-panel p-5 flex flex-col justify-between space-y-4">
            <div>
              <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-emerald-400">
                Strict Controlled Ablation (Same Model · RAG · Tools)
              </div>
              <h2 className="font-display text-base font-semibold text-white mt-0.5">
                Impact of Knowledge Graph Traversal
              </h2>
              <p className="text-xs text-zinc-400 mt-1">
                Holding Qwen 2.5 1.5B, hybrid chunks, and deterministic calculators constant—toggling only KG traversal:
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 flex-1">
              <div className="rounded-lg bg-[#0d1017] border border-white/[0.08] p-4 flex flex-col justify-between">
                <div className="font-mono text-[10px] uppercase tracking-wider text-zinc-400">
                  Without KG (Flat Facts)
                </div>
                <div className="my-3">
                  <div className="font-display text-4xl font-bold text-rose-400 tabular-nums">
                    {Math.round((ablation.without_kg.multi_hop_accuracy || 0) * 100)}%
                  </div>
                  <div className="text-xs text-zinc-400 mt-1">Multi-Hop Reasoning Accuracy</div>
                </div>
                <div className="space-y-1 text-xs font-mono text-zinc-400 pt-2 border-t border-white/[0.06]">
                  <div className="flex justify-between">
                    <span>Decision Acc</span>
                    <span className="text-zinc-200">{Math.round((ablation.without_kg.decision_accuracy || 0) * 100)}%</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Avg Latency</span>
                    <span className="text-zinc-200">{ablation.without_kg.avg_latency_ms} ms</span>
                  </div>
                </div>
              </div>

              <div className="rounded-lg bg-gradient-to-b from-emerald-500/[0.14] to-[#0d1017] border border-emerald-500/40 p-4 flex flex-col justify-between shadow-[0_0_24px_rgba(16,185,129,0.08)]">
                <div className="font-mono text-[10px] uppercase tracking-wider text-emerald-300 flex items-center gap-1.5">
                  <GitBranch className="w-3.5 h-3.5" /> With Knowledge Graph
                </div>
                <div className="my-3">
                  <div className="font-display text-4xl font-bold text-emerald-300 tabular-nums">
                    {Math.round((ablation.with_kg.multi_hop_accuracy || 0) * 100)}%
                  </div>
                  <div className="text-xs text-emerald-100/80 mt-1">Multi-Hop Reasoning Accuracy</div>
                </div>
                <div className="space-y-1 text-xs font-mono text-zinc-300 pt-2 border-t border-emerald-500/20">
                  <div className="flex justify-between">
                    <span>Decision Acc</span>
                    <span className="text-white font-semibold">{Math.round((ablation.with_kg.decision_accuracy || 0) * 100)}%</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Evidence Paths</span>
                    <span className="text-emerald-300 font-semibold">{Math.round((ablation.with_kg.evidence_completeness || 0) * 100)}%</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* 4 Detailed Configuration Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        {configs.map((cfg, idx) => {
          const isWinner = idx === configs.length - 1
          const unsup = Math.round((cfg.unsupported_claim_rate || 0) * 100)
          return (
            <div
              key={cfg.config_id}
              className={`studio-panel p-5 space-y-4 ${
                isWinner ? 'border-emerald-500/45 shadow-[0_0_28px_rgba(16,185,129,0.08)]' : ''
              }`}
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[10px] uppercase tracking-wider text-emerald-400">
                    {cfg.config_id.replace(/_/g, ' ')}
                  </span>
                  {isWinner && (
                    <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 font-mono text-[9px] text-emerald-300">
                      <ShieldCheck className="w-3 h-3" /> BEST
                    </span>
                  )}
                </div>
                <div className="font-display text-sm font-semibold text-white mt-1">{cfg.label}</div>
              </div>

              <div className="space-y-2.5">
                {metrics.map((m) => {
                  const pct = Math.round((cfg[m.key] || 0) * 100)
                  return (
                    <div key={m.key} className="space-y-1">
                      <div className="flex justify-between text-xs text-zinc-400">
                        <span>{m.label}</span>
                        <span className="font-mono text-zinc-100 font-medium">{pct}%</span>
                      </div>
                      <div className="h-1.5 rounded-full bg-white/[0.07] overflow-hidden">
                        <div className="h-full rounded-full" style={{ width: `${pct}%`, backgroundColor: m.color }} />
                      </div>
                    </div>
                  )
                })}
              </div>

              <div className="pt-3 border-t border-white/[0.08] flex items-center justify-between font-mono text-[11px]">
                <span className="text-zinc-400">{cfg.avg_latency_ms} ms</span>
                <span className={unsup > 0 ? 'text-rose-400 font-semibold' : 'text-emerald-400 font-semibold'}>
                  Hallucination: {unsup}%
                </span>
              </div>
            </div>
          )
        })}
      </div>

      {/* Scenario Breakdown Table */}
      <div className="studio-panel overflow-hidden">
        <div className="px-5 py-3.5 border-b border-white/[0.08] bg-white/[0.02] flex items-center justify-between">
          <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-zinc-200 flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-emerald-400" />
            <span>Scenario-by-Scenario Validation Matrix ({scenarios.length} Verified Fixtures)</span>
          </h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-white/[0.03] text-zinc-400 uppercase tracking-wider font-mono text-[10px] border-b border-white/[0.08]">
              <tr>
                <th className="px-5 py-3">ID</th>
                <th className="px-5 py-3">Category</th>
                <th className="px-5 py-3">Expected Decision</th>
                <th className="px-5 py-3">Config A (Direct)</th>
                <th className="px-5 py-3">Config C (RAG+KG)</th>
                <th className="px-5 py-3">Config D (Full)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06]">
              {scenarios.map((s) => (
                <tr key={s.id} className="hover:bg-white/[0.025] text-zinc-200">
                  <td className="px-5 py-2.5 font-mono text-zinc-400">{s.id}</td>
                  <td className="px-5 py-2.5 font-medium">{s.category}</td>
                  <td className="px-5 py-2.5 font-mono text-[11px] text-zinc-300">{s.expected_decision}</td>
                  <td className="px-5 py-2.5">
                    {s.config_a_pass ? <CheckCircle2 className="w-4 h-4 text-emerald-400" /> : <XCircle className="w-4 h-4 text-rose-400/80" />}
                  </td>
                  <td className="px-5 py-2.5">
                    {s.config_c_pass ? <CheckCircle2 className="w-4 h-4 text-emerald-400" /> : <XCircle className="w-4 h-4 text-rose-400/80" />}
                  </td>
                  <td className="px-5 py-2.5">
                    {s.config_d_pass ? <CheckCircle2 className="w-4 h-4 text-emerald-400" /> : <XCircle className="w-4 h-4 text-rose-400/80" />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
