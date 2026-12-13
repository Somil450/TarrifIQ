import React, { useEffect, useMemo, useState } from 'react'
import { Globe2, Layers, Package, RefreshCw } from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { KnowledgeGraphDiagram } from '../components/common/KnowledgeGraphDiagram'
import type { GraphNode, GraphResponse } from '../types'

export const KnowledgeGraph: React.FC = () => {
  const { data: boms } = useAsync(() => api.listBoms(), [])

  const [graph, setGraph] = useState<GraphResponse | null>(null)
  const [mode, setMode] = useState<'product' | 'corridor' | 'full'>('product')
  const [selectedProductBomId, setSelectedProductBomId] = useState('sample')
  const [exportCountry, setExportCountry] = useState('IN')
  const [importCountry, setImportCountry] = useState('GB')
  const [corridorHs, setCorridorHs] = useState('')
  const [loading, setLoading] = useState(true)

  const sortedBoms = useMemo(() => {
    return (boms || [])
      .slice()
      .sort((a, b) => {
        const aCosted =
          Boolean(a.ex_works_price || a.fob_value || a.final_product_value) &&
          a.components.some((c) => c.component_cost !== null && c.component_cost !== undefined)
        const bCosted =
          Boolean(b.ex_works_price || b.fob_value || b.final_product_value) &&
          b.components.some((c) => c.component_cost !== null && c.component_cost !== undefined)
        return (bCosted ? 1 : 0) - (aCosted ? 1 : 0)
      })
  }, [boms])

  const loadGraph = async () => {
    setLoading(true)
    try {
      let res: GraphResponse
      if (mode === 'product') {
        res = await api.getProductGraph(selectedProductBomId || 'sample')
      } else if (mode === 'corridor') {
        res = await api.getCorridorGraph(exportCountry, importCountry, corridorHs || undefined)
      } else {
        res = await api.getFullGraph()
      }
      setGraph(res)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadGraph()
  }, [mode, selectedProductBomId, exportCountry, importCountry])

  const handleNodeDrilldown = async (node: GraphNode) => {
    try {
      const sub = await api.getNodeSubgraph(node.id, 2)
      if (sub.nodes.length > 0) {
        setGraph((prev) => ({
          ...sub,
          nodes: sub.nodes.slice(0, 64),
          qualification_paths: prev?.qualification_paths || [],
        }))
      }
    } catch {
      // keep current topology
    }
  }

  return (
    <div className="space-y-6">
      {/* Studio Header */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/[0.08] pb-5">
        <div>
          <div className="font-mono text-[11px] uppercase tracking-[0.14em] text-cyan-300">
            01 // Ontology &amp; Multi-Hop Topology
          </div>
          <h1 className="font-display text-3xl sm:text-4xl font-bold hero-gradient-text mt-1">
            Knowledge Graph Explorer
          </h1>
          <p className="text-sm text-zinc-400 mt-1">
            Inspect bilateral corridor rules, component origins, tariff measures, and legal evidence chains. Drag canvas to pan.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {[
            { id: 'product' as const, label: 'Per-Product', icon: Package },
            { id: 'corridor' as const, label: 'Bilateral Trade', icon: Globe2 },
            { id: 'full' as const, label: 'Overview', icon: Layers },
          ].map((tab) => {
            const Icon = tab.icon
            const active = mode === tab.id
            return (
              <button
                key={tab.id}
                onClick={() => setMode(tab.id)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border transition-all ${
                  active
                    ? 'bg-gradient-to-r from-emerald-400 to-cyan-400 text-slate-950 font-bold border-cyan-300 shadow-[0_0_20px_-5px_rgba(34,211,238,0.5)]'
                    : 'bg-[#0d1730] border-cyan-300/15 text-slate-200 hover:bg-white/[0.08]'
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{tab.label}</span>
              </button>
            )
          })}
          <button
            onClick={() => void loadGraph()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#0e1014] hover:bg-white/[0.06] border border-white/[0.08] text-xs text-zinc-200 transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>Reload</span>
          </button>
        </div>
      </div>

      {/* Controls Strip */}
      <div className="rounded-lg bg-[#0c0e12] border border-white/[0.08] p-4 flex flex-wrap items-end gap-3 text-xs">
        {mode === 'product' && (
          <div className="flex-1 min-w-[280px]">
            <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-500 mb-1.5">
              Product / BOM Target ({sortedBoms.length} indexed)
            </label>
            <select
              value={selectedProductBomId}
              onChange={(e) => setSelectedProductBomId(e.target.value)}
              className="w-full rounded bg-[#111318] border border-white/[0.1] px-3 py-2 text-xs text-zinc-100 focus:outline-none focus:border-emerald-500/60"
            >
              <option value="sample">Flagship: EV Lithium-Ion Battery Pack (HS 850760)</option>
              {sortedBoms.map((b) => (
                <option key={b.bom_id} value={b.bom_id}>
                  {b.product_name} (HS {b.hs_code})
                </option>
              ))}
            </select>
          </div>
        )}

        {mode === 'corridor' && (
          <>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-500 mb-1.5">
                Export Country
              </label>
              <select
                value={exportCountry}
                onChange={(e) => setExportCountry(e.target.value)}
                className="rounded bg-[#111318] border border-white/[0.1] px-3 py-2 text-xs text-zinc-100 focus:outline-none focus:border-emerald-500/60"
              >
                <option value="IN">India (IN)</option>
                <option value="CN">China (CN)</option>
                <option value="GB">United Kingdom (GB)</option>
                <option value="US">United States (US)</option>
              </select>
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-500 mb-1.5">
                Import Country
              </label>
              <select
                value={importCountry}
                onChange={(e) => setImportCountry(e.target.value)}
                className="rounded bg-[#111318] border border-white/[0.1] px-3 py-2 text-xs text-zinc-100 focus:outline-none focus:border-emerald-500/60"
              >
                <option value="GB">United Kingdom (GB)</option>
                <option value="IN">India (IN)</option>
                <option value="US">United States (US)</option>
                <option value="CN">China (CN)</option>
              </select>
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-500 mb-1.5">
                Optional HS Filter
              </label>
              <input
                value={corridorHs}
                onChange={(e) => setCorridorHs(e.target.value)}
                placeholder="e.g. 850760"
                className="rounded bg-[#111318] border border-white/[0.1] px-3 py-2 text-xs font-mono text-emerald-300 w-44 focus:outline-none focus:border-emerald-500/60"
              />
            </div>
            <button
              onClick={() => void loadGraph()}
              className="px-4 py-2 rounded bg-zinc-100 hover:bg-white text-zinc-950 font-semibold transition-colors"
            >
              Query Corridor Graph
            </button>
          </>
        )}

        {mode === 'full' && (
          <div className="text-zinc-400">
            Showing representative ontology sample. Switch to{' '}
            <strong className="text-zinc-100">Per-Product</strong> or{' '}
            <strong className="text-emerald-400">Bilateral Trade</strong> for full directional subgraphs.
          </div>
        )}
      </div>

      {loading ? (
        <div className="rounded-lg bg-[#0c0e12] border border-white/[0.08] h-[540px] flex items-center justify-center font-mono text-xs text-zinc-400">
          Compiling topological subgraph...
        </div>
      ) : (
        <KnowledgeGraphDiagram
          nodes={graph?.nodes || []}
          edges={graph?.edges || []}
          paths={graph?.qualification_paths || []}
          backend={graph?.backend || 'embedded_fallback'}
          title={
            mode === 'product'
              ? 'Product & Component Origin Graph'
              : mode === 'corridor'
              ? `Bilateral Trade Topology (${exportCountry} → ${importCountry})`
              : 'Ontology Schema & Core Entities'
          }
          heightPx={560}
          onNodeSelect={(n) => void handleNodeDrilldown(n)}
        />
      )}
    </div>
  )
}
