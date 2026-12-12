import React, { useEffect, useMemo, useState } from 'react'
import { Share2, RefreshCw, Package, Globe2 } from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import type { GraphEdge, GraphNode, GraphResponse } from '../types'

const LABEL_COLORS: Record<string, string> = {
  Product: '#06b6d4',
  BOM: '#0ea5e9',
  Component: '#f59e0b',
  Supplier: '#a855f7',
  ManufacturingProcess: '#eab308',
  Country: '#3b82f6',
  CustomsTerritory: '#6366f1',
  TradeCorridor: '#14b8a6',
  HSCode: '#2dd4bf',
  TradeAgreement: '#10b981',
  RulesOfOrigin: '#f43f5e',
  TariffRate: '#38bdf8',
  TradeRestriction: '#fb923c',
  ProhibitedProduct: '#ef4444',
  ImportLicence: '#facc15',
  ExportLicence: '#fde047',
  AdditionalDuty: '#c084fc',
  LegalDocument: '#94a3b8',
  LegalClause: '#ec4899',
  RegulatoryAuthority: '#818cf8',
  ComplianceAssessment: '#34d399',
}

// Semantic horizontal column order for clean readable Product & Country-Trade graphs
const COLUMN_ORDER: Record<string, number> = {
  Country: 0,
  CustomsTerritory: 0,
  Supplier: 0,
  Component: 1,
  ManufacturingProcess: 1,
  BOM: 2,
  Product: 2,
  TradeCorridor: 2,
  HSCode: 3,
  TradeAgreement: 3,
  RegulatoryAuthority: 3,
  RulesOfOrigin: 4,
  TariffRate: 4,
  TradeRestriction: 4,
  ProhibitedProduct: 4,
  AdditionalDuty: 4,
  ImportLicence: 5,
  ExportLicence: 5,
  LegalDocument: 5,
  LegalClause: 5,
  ComplianceAssessment: 5,
}

export const KnowledgeGraph: React.FC = () => {
  const { data: boms } = useAsync(() => api.listBoms(), [])

  const [graph, setGraph] = useState<GraphResponse | null>(null)
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null)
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
      if (res.nodes.length > 0) {
        const root =
          res.nodes.find((n) => n.id === (res as any).root_id) ||
          res.nodes.find((n) => n.label === (mode === 'corridor' ? 'TradeCorridor' : 'Product')) ||
          res.nodes[0]
        setSelectedNode(root)
      }
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadGraph()
  }, [mode, selectedProductBomId, exportCountry, importCountry])

  const focusNode = async (node: GraphNode) => {
    setSelectedNode(node)
    try {
      const sub = await api.getNodeSubgraph(node.id, 2)
      if (sub.nodes.length > 0) {
        setGraph((prev) => ({
          ...sub,
          nodes: sub.nodes.slice(0, 70),
          qualification_paths: prev?.qualification_paths || [],
        }))
      }
    } catch {
      // keep current view
    }
  }

  // Semantic 6-column layered layout (Origin/Supply -> BOM/Product -> HS/Treaty -> Rules/Tariffs/Restrictions -> Licences/Docs)
  const positioned = useMemo(() => {
    const nodes = graph?.nodes.slice(0, 72) || []
    const width = 960
    const height = 560
    const cols: Record<number, GraphNode[]> = { 0: [], 1: [], 2: [], 3: [], 4: [], 5: [] }
    nodes.forEach((n) => {
      const col = COLUMN_ORDER[n.label] ?? 3
      cols[col].push(n)
    })

    const coords: Record<string, { x: number; y: number }> = {}
    const colXs = [85, 245, 420, 585, 755, 890]
    Object.entries(cols).forEach(([colIdxStr, list]) => {
      const colIdx = Number(colIdxStr)
      const count = list.length
      if (count === 0) return
      const usableH = height - 80
      list.forEach((node, idx) => {
        const y = count === 1 ? height / 2 : 45 + (usableH * idx) / Math.max(1, count - 1)
        const staggerX = (idx % 2 === 1 && count > 6 ? 22 : 0) - (idx % 2 === 0 && count > 6 ? 14 : 0)
        coords[node.id] = { x: colXs[colIdx] + staggerX, y }
      })
    })
    return { nodes, coords, width, height }
  }, [graph])

  const connectedEdges: GraphEdge[] = useMemo(() => {
    if (!selectedNode || !graph) return []
    return graph.edges.filter((e) => e.source === selectedNode.id || e.target === selectedNode.id)
  }, [selectedNode, graph])

  const activeLegendLabels = useMemo(() => {
    const present = new Set((graph?.nodes || []).map((n) => n.label))
    const entries = Object.entries(LABEL_COLORS).filter(([k]) => present.has(k))
    return entries.length > 0 ? entries : Object.entries(LABEL_COLORS).slice(0, 10)
  }, [graph])

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-100 tracking-tight">
            Knowledge Graph Explorer — Products &amp; Bilateral Country Trade
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Inspect multi-hop relationships per Product (BOM components, origins, HS, rules, tariffs, restrictions) and per Country-to-Country Trade Corridor.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setMode('product')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border ${
              mode === 'product'
                ? 'bg-cyan-500/15 border-cyan-500/40 text-cyan-300'
                : 'bg-slate-900 border-slate-700 text-slate-300'
            }`}
          >
            <Package className="w-3.5 h-3.5" /> Per-Product Graph
          </button>
          <button
            onClick={() => setMode('corridor')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border ${
              mode === 'corridor'
                ? 'bg-teal-500/15 border-teal-500/40 text-teal-300'
                : 'bg-slate-900 border-slate-700 text-slate-300'
            }`}
          >
            <Globe2 className="w-3.5 h-3.5" /> Country-to-Country Trade
          </button>
          <button
            onClick={() => setMode('full')}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium border ${
              mode === 'full'
                ? 'bg-cyan-500/15 border-cyan-500/40 text-cyan-300'
                : 'bg-slate-900 border-slate-700 text-slate-300'
            }`}
          >
            Overview
          </button>
          <button
            onClick={() => void loadGraph()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Reload
          </button>
        </div>
      </div>

      {/* Product / Corridor Controls */}
      <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-4 flex flex-wrap items-end gap-3 text-xs">
        {mode === 'product' && (
          <div className="flex-1 min-w-[280px]">
            <label className="block text-[11px] uppercase text-slate-400 mb-1">
              Select Product / BOM ({sortedBoms.length} available)
            </label>
            <select
              value={selectedProductBomId}
              onChange={(e) => setSelectedProductBomId(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-slate-100"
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
              <label className="block text-[11px] uppercase text-slate-400 mb-1">Export Country</label>
              <select
                value={exportCountry}
                onChange={(e) => setExportCountry(e.target.value)}
                className="rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-slate-100"
              >
                <option value="IN">India (IN)</option>
                <option value="CN">China (CN)</option>
                <option value="GB">United Kingdom (GB)</option>
                <option value="US">United States (US)</option>
              </select>
            </div>
            <div>
              <label className="block text-[11px] uppercase text-slate-400 mb-1">Import Country</label>
              <select
                value={importCountry}
                onChange={(e) => setImportCountry(e.target.value)}
                className="rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-slate-100"
              >
                <option value="GB">United Kingdom (GB)</option>
                <option value="IN">India (IN)</option>
                <option value="US">United States (US)</option>
                <option value="CN">China (CN)</option>
              </select>
            </div>
            <div>
              <label className="block text-[11px] uppercase text-slate-400 mb-1">Optional HS Filter</label>
              <input
                value={corridorHs}
                onChange={(e) => setCorridorHs(e.target.value)}
                placeholder="e.g. 850760 or blank"
                className="rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-xs font-mono text-cyan-300 w-44"
              />
            </div>
            <button
              onClick={() => void loadGraph()}
              className="px-4 py-2 rounded-lg bg-teal-600 hover:bg-teal-500 text-white font-semibold"
            >
              Query Corridor Graph
            </button>
          </>
        )}

        {mode === 'full' && (
          <div className="text-slate-300">
            Showing representative overview of the Ontology Knowledge Graph. Switch to{' '}
            <strong className="text-cyan-300">Per-Product Graph</strong> or{' '}
            <strong className="text-teal-300">Country-to-Country Trade</strong> for complete dedicated multi-hop subgraphs.
          </div>
        )}
      </div>

      {/* Legend */}
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {activeLegendLabels.map(([lbl, col]) => (
          <span key={lbl} className="inline-flex items-center gap-1.5 px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-300 text-[11px]">
            <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: col }} />
            {lbl}
          </span>
        ))}
        {graph && (
          <span className="ml-auto font-mono text-[11px] text-slate-400">
            Backend: {graph.backend} · {graph.nodes.length} nodes · {graph.edges.length} edges
          </span>
        )}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Interactive Layered SVG Canvas */}
        <div className="lg:col-span-2 rounded-xl bg-[#0f172a] border border-slate-800/90 p-3 overflow-hidden">
          {loading ? (
            <div className="h-[540px] flex items-center justify-center text-sm text-slate-400">
              Loading Knowledge Graph...
            </div>
          ) : (
            <svg viewBox={`0 0 ${positioned.width} ${positioned.height}`} className="w-full h-[560px] bg-[#090e1a] rounded-lg">
              <defs>
                <marker id="kg-arrow" viewBox="0 0 10 10" refX="14" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#475569" />
                </marker>
                <marker id="kg-arrow-active" viewBox="0 0 10 10" refX="14" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#22d3ee" />
                </marker>
              </defs>

              {graph?.edges.map((e, idx) => {
                const s = positioned.coords[e.source]
                const t = positioned.coords[e.target]
                if (!s || !t) return null
                const isSelectedEdge =
                  selectedNode && (e.source === selectedNode.id || e.target === selectedNode.id)
                return (
                  <g key={idx}>
                    <line
                      x1={s.x}
                      y1={s.y}
                      x2={t.x}
                      y2={t.y}
                      stroke={isSelectedEdge ? '#22d3ee' : '#334155'}
                      strokeWidth={isSelectedEdge ? 1.8 : 1}
                      strokeOpacity={isSelectedEdge ? 0.92 : 0.45}
                      markerEnd={isSelectedEdge ? 'url(#kg-arrow-active)' : 'url(#kg-arrow)'}
                    />
                    {isSelectedEdge && (
                      <text
                        x={(s.x + t.x) / 2}
                        y={(s.y + t.y) / 2 - 4}
                        fill="#e2e8f0"
                        fontSize="8"
                        textAnchor="middle"
                      >
                        {e.type}
                      </text>
                    )}
                  </g>
                )
              })}

              {positioned.nodes.map((node) => {
                const pos = positioned.coords[node.id]
                if (!pos) return null
                const fill = LABEL_COLORS[node.label] || '#64748b'
                const isSelected = selectedNode?.id === node.id
                const display =
                  node.properties.iso2 ||
                  node.properties.corridor_id ||
                  node.properties.short_name ||
                  node.properties.name ||
                  node.properties.code ||
                  node.properties.rule_id ||
                  node.properties.licence_name ||
                  node.properties.duty_name ||
                  node.properties.title ||
                  node.properties.mfn_rate_text ||
                  node.label
                return (
                  <g
                    key={node.id}
                    onClick={() => void focusNode(node)}
                    className="cursor-pointer"
                  >
                    <circle
                      cx={pos.x}
                      cy={pos.y}
                      r={isSelected ? 13 : 9.5}
                      fill={fill}
                      fillOpacity={0.9}
                      stroke={isSelected ? '#ffffff' : '#0f172a'}
                      strokeWidth={isSelected ? 2.5 : 1.5}
                    />
                    <text
                      x={pos.x}
                      y={pos.y + 19}
                      fill="#e2e8f0"
                      fontSize="9"
                      textAnchor="middle"
                    >
                      {String(display).slice(0, 22)}
                    </text>
                  </g>
                )
              })}
            </svg>
          )}
        </div>

        {/* Node & Evidence Path Inspector */}
        <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-4">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
            <Share2 className="w-4 h-4 text-cyan-400" />
            <span>Node &amp; Relationship Inspector</span>
          </div>

          {selectedNode ? (
            <div className="space-y-4 text-xs">
              <div className="rounded-lg bg-slate-900 border border-slate-800 p-3.5 space-y-1.5">
                <div className="inline-block px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 font-medium">
                  {selectedNode.label}
                </div>
                <div className="font-mono text-[11px] text-slate-400 break-all">{selectedNode.id}</div>
                <div className="pt-2 space-y-1 max-h-40 overflow-y-auto">
                  {Object.entries(selectedNode.properties).map(([k, v]) => (
                    <div key={k} className="flex justify-between gap-2 border-b border-slate-800/70 pb-1">
                      <span className="text-slate-400">{k}</span>
                      <span className="text-slate-200 font-mono text-right break-all">{String(v)}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <div className="text-[11px] uppercase tracking-wider text-slate-400 mb-2">
                  Connected Relationships ({connectedEdges.length})
                </div>
                <div className="space-y-1.5 max-h-48 overflow-y-auto">
                  {connectedEdges.map((e, i) => (
                    <div key={i} className="rounded bg-slate-900/80 border border-slate-800 px-2.5 py-1.5 text-[11px]">
                      <span className="font-mono text-cyan-300">{e.type}</span>{' '}
                      <span className="text-slate-400">
                        {e.source === selectedNode.id ? `→ ${e.target}` : `← ${e.source}`}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {graph?.qualification_paths && graph.qualification_paths.length > 0 && (
                <div>
                  <div className="text-[11px] uppercase tracking-wider text-slate-400 mb-1.5">
                    Multi-Hop Qualification &amp; Trade Paths ({graph.qualification_paths.length})
                  </div>
                  <ul className="space-y-1 text-[11px] text-slate-300 list-disc list-inside max-h-44 overflow-y-auto">
                    {graph.qualification_paths.map((p, i) => (
                      <li key={i}>{p}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          ) : (
            <div className="text-xs text-slate-500">Click any node in the graph to inspect its relationships.</div>
          )}
        </div>
      </div>
    </div>
  )
}
