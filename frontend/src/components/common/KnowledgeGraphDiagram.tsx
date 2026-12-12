import React, { useEffect, useMemo, useState } from 'react'
import { Network, ArrowRight } from 'lucide-react'
import type { GraphEdge, GraphNode } from '../../types'

export const KG_LABEL_COLORS: Record<string, string> = {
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

const COLUMN_HEADERS = [
  'Countries & Suppliers',
  'Components & Processes',
  'Product / BOM / Corridor',
  'HS & Trade Agreements',
  'Rules, Tariffs & Restrictions',
  'Licences & Legal Evidence',
]

function nodeDisplayText(node: GraphNode): string {
  const p = node.properties || {}
  return String(
    p.iso2 ||
      p.corridor_id ||
      p.short_name ||
      p.name ||
      p.code ||
      p.rule_id ||
      p.licence_name ||
      p.duty_name ||
      p.title ||
      p.mfn_rate_text ||
      node.label
  )
}

interface KnowledgeGraphDiagramProps {
  nodes: GraphNode[]
  edges: GraphEdge[]
  paths?: string[]
  backend?: string
  title?: string
  heightPx?: number
  onNodeSelect?: (node: GraphNode) => void
}

export const KnowledgeGraphDiagram: React.FC<KnowledgeGraphDiagramProps> = ({
  nodes,
  edges,
  paths = [],
  backend = 'embedded_fallback',
  title = 'Knowledge Graph Reasoning Diagram',
  heightPx = 460,
  onNodeSelect,
}) => {
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null)

  useEffect(() => {
    if (!nodes || nodes.length === 0) {
      setSelectedNode(null)
      return
    }
    const root =
      nodes.find((n) => n.label === 'Product') ||
      nodes.find((n) => n.label === 'TradeCorridor') ||
      nodes.find((n) => n.label === 'HSCode') ||
      nodes[0]
    setSelectedNode(root)
  }, [nodes])

  const positioned = useMemo(() => {
    const capped = (nodes || []).slice(0, 64)
    const width = 960
    const height = heightPx
    const cols: Record<number, GraphNode[]> = { 0: [], 1: [], 2: [], 3: [], 4: [], 5: [] }
    capped.forEach((n) => {
      const col = COLUMN_ORDER[n.label] ?? 3
      cols[col].push(n)
    })

    const coords: Record<string, { x: number; y: number }> = {}
    const colXs = [85, 245, 420, 585, 755, 885]
    Object.entries(cols).forEach(([colIdxStr, list]) => {
      const colIdx = Number(colIdxStr)
      const count = list.length
      if (count === 0) return
      const topPad = 48
      const usableH = Math.max(160, height - 92)
      list.forEach((node, idx) => {
        const y = count === 1 ? height / 2 : topPad + (usableH * idx) / Math.max(1, count - 1)
        const staggerX = (idx % 2 === 1 && count > 5 ? 20 : 0) - (idx % 2 === 0 && count > 5 ? 14 : 0)
        coords[node.id] = { x: colXs[colIdx] + staggerX, y }
      })
    })
    return { nodes: capped, coords, width, height, colXs }
  }, [nodes, heightPx])

  const activeLegend = useMemo(() => {
    const present = new Set((positioned.nodes || []).map((n) => n.label))
    return Object.entries(KG_LABEL_COLORS).filter(([k]) => present.has(k))
  }, [positioned.nodes])

  const connectedEdges = useMemo(() => {
    if (!selectedNode) return []
    return (edges || []).filter((e) => e.source === selectedNode.id || e.target === selectedNode.id)
  }, [selectedNode, edges])

  if (!nodes || nodes.length === 0) {
    return (
      <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-6 text-center text-xs text-slate-400">
        No Knowledge Graph nodes matched this query yet. Run a corridor assessment to build the subgraph diagram.
      </div>
    )
  }

  return (
    <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-cyan-300">
          <Network className="w-4 h-4" />
          <span>{title}</span>
        </div>
        <span className="font-mono text-[11px] text-slate-400">
          Engine: {backend} · {nodes.length} nodes ({positioned.nodes.length} rendered) · {edges.length} edges
        </span>
      </div>

      {/* Legend */}
      <div className="flex flex-wrap gap-2 text-[11px]">
        {activeLegend.map(([label, color]) => (
          <span
            key={label}
            className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-slate-900 border border-slate-800 text-slate-300"
          >
            <span className="w-2 h-2 rounded-full" style={{ backgroundColor: color }} />
            {label}
          </span>
        ))}
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        {/* SVG Graph Canvas */}
        <div className="xl:col-span-2 rounded-lg bg-[#090e1a] border border-slate-800 overflow-x-auto">
          <svg
            viewBox={`0 0 ${positioned.width} ${positioned.height}`}
            className="w-full min-w-[680px]"
            style={{ height: `${heightPx}px` }}
          >
            <defs>
              <marker id="kgd-arrow" viewBox="0 0 10 10" refX="14" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#475569" />
              </marker>
              <marker id="kgd-arrow-active" viewBox="0 0 10 10" refX="14" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#22d3ee" />
              </marker>
            </defs>

            {/* Column Stage Guides */}
            {positioned.colXs.map((cx, idx) => (
              <g key={idx}>
                <line x1={cx} y1={24} x2={cx} y2={positioned.height - 12} stroke="#1e293b" strokeDasharray="3 4" strokeWidth={1} />
                <text x={cx} y={16} fill="#64748b" fontSize="9" textAnchor="middle" fontWeight="600">
                  {COLUMN_HEADERS[idx]}
                </text>
              </g>
            ))}

            {/* Directed Edges */}
            {(edges || []).map((e, idx) => {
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
                    strokeWidth={isSelectedEdge ? 1.9 : 1}
                    strokeOpacity={isSelectedEdge ? 0.92 : 0.48}
                    markerEnd={isSelectedEdge ? 'url(#kgd-arrow-active)' : 'url(#kgd-arrow)'}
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

            {/* Nodes */}
            {positioned.nodes.map((node) => {
              const pos = positioned.coords[node.id]
              if (!pos) return null
              const fill = KG_LABEL_COLORS[node.label] || '#64748b'
              const isSelected = selectedNode?.id === node.id
              const display = nodeDisplayText(node)
              return (
                <g
                  key={node.id}
                  onClick={() => {
                    setSelectedNode(node)
                    onNodeSelect?.(node)
                  }}
                  className="cursor-pointer"
                >
                  <circle
                    cx={pos.x}
                    cy={pos.y}
                    r={isSelected ? 12.5 : 9}
                    fill={fill}
                    fillOpacity={0.92}
                    stroke={isSelected ? '#ffffff' : '#0f172a'}
                    strokeWidth={isSelected ? 2.4 : 1.5}
                  />
                  <text
                    x={pos.x}
                    y={pos.y + 18}
                    fill="#e2e8f0"
                    fontSize="8.8"
                    textAnchor="middle"
                  >
                    {display.slice(0, 21)}
                  </text>
                </g>
              )
            })}
          </svg>
        </div>

        {/* Node & Multi-Hop Path Inspector */}
        <div className="space-y-3">
          <div className="rounded-lg bg-slate-900/90 border border-slate-800 p-3 space-y-2 text-xs">
            <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
              Selected Node ({selectedNode?.label || 'Click a node'})
            </div>
            {selectedNode ? (
              <>
                <div className="font-semibold text-cyan-300 break-words">
                  {nodeDisplayText(selectedNode)}
                </div>
                <div className="max-h-28 overflow-y-auto space-y-1 text-[11px] border-t border-slate-800 pt-1.5">
                  {Object.entries(selectedNode.properties || {})
                    .filter(([, v]) => v !== null && v !== undefined && String(v).trim() !== '')
                    .slice(0, 6)
                    .map(([k, v]) => (
                      <div key={k} className="flex justify-between gap-2">
                        <span className="text-slate-500">{k}</span>
                        <span className="text-slate-200 font-mono truncate max-w-[165px]">
                          {typeof v === 'object' ? JSON.stringify(v) : String(v)}
                        </span>
                      </div>
                    ))}
                </div>
                <div className="text-[11px] text-slate-400 border-t border-slate-800 pt-1.5">
                  Connected edges ({connectedEdges.length}):
                  <div className="max-h-24 overflow-y-auto space-y-1 mt-1">
                    {connectedEdges.slice(0, 6).map((e, i) => (
                      <div key={i} className="font-mono text-[10px] text-slate-300 flex items-center gap-1 truncate">
                        <span className="text-cyan-400">{e.type}</span>
                        <ArrowRight className="w-2.5 h-2.5 shrink-0 text-slate-500" />
                        <span className="truncate">{e.target === selectedNode.id ? e.source : e.target}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </>
            ) : (
              <div className="text-slate-500">Click any node in the diagram to inspect edges and properties.</div>
            )}
          </div>

          {paths.length > 0 && (
            <div className="rounded-lg bg-slate-900/90 border border-slate-800 p-3 space-y-1.5 max-h-48 overflow-y-auto">
              <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
                Multi-Hop Evidence Paths ({paths.length})
              </div>
              {paths.slice(0, 12).map((p, i) => (
                <div key={i} className="text-[11px] text-slate-300 font-mono leading-snug">
                  • {p}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
