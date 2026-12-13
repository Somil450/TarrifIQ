import React, { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowRight, GitBranch, Maximize2, Minimize2, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react'
import type { GraphEdge, GraphNode } from '../../types'

export const KG_LABEL_COLORS: Record<string, string> = {
  Product: '#10b981',
  BOM: '#06b6d4',
  Component: '#f59e0b',
  Supplier: '#a855f7',
  ManufacturingProcess: '#eab308',
  Country: '#3b82f6',
  CustomsTerritory: '#6366f1',
  TradeCorridor: '#14b8a6',
  HSCode: '#2dd4bf',
  TradeAgreement: '#34d399',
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
  ComplianceAssessment: '#10b981',
  TradeDecision: '#10b981',
}

const COLUMN_ORDER: Record<string, number> = {
  Country: 0,
  CustomsTerritory: 2,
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
  TradeDecision: 5,
}

const COLUMN_HEADERS = [
  '01 COMPONENT ORIGINS',
  '02 BOM COMPONENTS',
  '03 PRODUCT & CORRIDOR',
  '04 HS CODE & FTA',
  '05 RULES & TARIFFS',
  '06 LICENCES & VERDICT',
]

function getColumnForNode(node: GraphNode): number {
  if (node.id.startsWith('corridor_exp:')) return 2
  if (node.id.startsWith('corridor_imp:')) return 2
  if (node.id.startsWith('origin_country:')) return 0
  return COLUMN_ORDER[node.label] ?? 3
}

function nodeDisplayText(node: GraphNode): string {
  const p = node.properties || {}
  return String(
    p.short_name ||
      p.name ||
      p.iso2 ||
      p.corridor_id ||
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
  title = 'Knowledge Graph Topology',
  heightPx = 480,
  onNodeSelect,
}) => {
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null)
  const [hoveredId, setHoveredId] = useState<string | null>(null)
  const [spotlightSelected, setSpotlightSelected] = useState(false)
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [expanded, setExpanded] = useState(false)
  const dragRef = useRef<{ active: boolean; x: number; y: number }>({ active: false, x: 0, y: 0 })

  useEffect(() => {
    if (!nodes || nodes.length === 0) {
      setSelectedNode(null)
      return
    }
    const root =
      nodes.find((n) => n.label === 'TradeDecision') ||
      nodes.find((n) => n.label === 'Product') ||
      nodes.find((n) => n.label === 'TradeCorridor') ||
      nodes.find((n) => n.label === 'HSCode') ||
      nodes[0]
    setSelectedNode(root)
    setZoom(1)
    setPan({ x: 0, y: 0 })
  }, [nodes])

  const positioned = useMemo(() => {
    const capped = (nodes || []).slice(0, 48)
    const cols: Record<number, GraphNode[]> = { 0: [], 1: [], 2: [], 3: [], 4: [], 5: [] }
    capped.forEach((n) => {
      cols[getColumnForNode(n)].push(n)
    })

    const maxColCount = Math.max(...Object.values(cols).map((l) => l.length), 1)
    const width = 1140
    const baseHeight = expanded ? 640 : heightPx
    const height = Math.max(baseHeight, maxColCount * 50 + 90)

    const coords: Record<string, { x: number; y: number }> = {}
    const colXs = [95, 282, 470, 660, 850, 1042]
    Object.entries(cols).forEach(([colIdxStr, list]) => {
      const colIdx = Number(colIdxStr)
      const count = list.length
      if (count === 0) return
      const topPad = 62
      const bottomPad = 36
      const usableH = Math.max(200, height - topPad - bottomPad)
      list.forEach((node, idx) => {
        const y = count === 1 ? height / 2 : topPad + (usableH * idx) / Math.max(1, count - 1)
        coords[node.id] = { x: colXs[colIdx], y }
      })
    })
    return { nodes: capped, coords, width, height, colXs }
  }, [nodes, heightPx, expanded])

  // Dim unrelated nodes only on active hover or when the user explicitly toggles Focus.
  // Never dim columns 01-04 on initial render.
  const activeFocusId = hoveredId || (spotlightSelected ? selectedNode?.id : null) || null
  const activeEdgeHighlightId = hoveredId || selectedNode?.id || null

  const connectedNodeIds = useMemo(() => {
    const ids = new Set<string>()
    if (!activeFocusId) return ids
    ids.add(activeFocusId)
    ;(edges || []).forEach((e) => {
      if (e.source === activeFocusId) ids.add(e.target)
      if (e.target === activeFocusId) ids.add(e.source)
    })
    return ids
  }, [activeFocusId, edges])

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
      <div className="rounded-lg bg-[#0c0e12] border border-white/[0.08] p-8 text-center font-mono text-xs text-zinc-400">
        No Knowledge Graph subgraph loaded. Run a corridor assessment to generate the topological proof.
      </div>
    )
  }

  const renderGraphBody = (isModal: boolean) => (
    <div className={`rounded-lg bg-[#0c0e12] border border-white/[0.08] overflow-hidden ${isModal ? 'w-full h-full flex flex-col' : ''}`}>
      {/* Header Bar */}
      <div className="px-4 py-3 border-b border-white/[0.08] bg-[#0e1015] flex flex-wrap items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <GitBranch className="w-4 h-4 text-emerald-400 shrink-0" />
          <span className="font-display text-sm font-semibold text-zinc-100 truncate">{title}</span>
        </div>
        <div className="flex items-center gap-3">
          <span className="font-mono text-[11px] text-zinc-400 tabular-nums">
            {backend} · {nodes.length} nodes · {edges.length} edges
          </span>
          <div className="flex items-center rounded border border-white/[0.08] bg-[#07080a] overflow-hidden">
            <button
              onClick={() => setZoom((z) => Math.min(2.2, +(z + 0.2).toFixed(2)))}
              title="Zoom in"
              className="p-1.5 text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={() => setZoom((z) => Math.max(0.65, +(z - 0.2).toFixed(2)))}
              title="Zoom out"
              className="p-1.5 text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] border-l border-white/[0.08] transition-colors"
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={() => {
                setZoom(1)
                setPan({ x: 0, y: 0 })
              }}
              title="Reset zoom & pan"
              className="p-1.5 text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] border-l border-white/[0.08] transition-colors"
            >
              <RotateCcw className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={() => setSpotlightSelected((v) => !v)}
              title="Toggle neighborhood focus dimming for selected node"
              className={`px-2 py-1.5 border-l border-white/[0.08] transition-colors font-mono text-[10px] ${
                spotlightSelected
                  ? 'bg-emerald-500/20 text-emerald-300'
                  : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06]'
              }`}
            >
              Focus
            </button>
            <button
              onClick={() => setExpanded((v) => !v)}
              title={expanded ? 'Exit full view' : 'Expand full view'}
              className="px-2 py-1.5 text-zinc-300 hover:text-emerald-300 hover:bg-white/[0.06] border-l border-white/[0.08] transition-colors flex items-center gap-1 font-mono text-[10px]"
            >
              {expanded ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
              <span>{expanded ? 'Close' : 'Expand'}</span>
            </button>
          </div>
        </div>
      </div>

      {/* Legend Strip */}
      <div className="px-4 py-2 border-b border-white/[0.06] bg-[#090a0d] flex flex-wrap gap-1.5 text-[11px] shrink-0">
        {activeLegend.map(([label, color]) => (
          <span
            key={label}
            className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded border border-white/[0.06] bg-[#111318] font-mono text-[10px] text-zinc-300"
          >
            <span className="w-1.5 h-1.5 rounded-full" style={{ backgroundColor: color }} />
            {label}
          </span>
        ))}
      </div>

      <div className={isModal ? 'grid grid-cols-1 lg:grid-cols-12 flex-1 min-h-0' : 'flex flex-col'}>
        {/* Interactive Cubic-Bezier Topology Canvas */}
        <div
          className={`${isModal ? 'lg:col-span-9 h-full' : 'w-full'} bg-gradient-to-b from-[#071026] to-[#050915] relative overflow-auto cursor-grab active:cursor-grabbing select-none`}
          style={{ maxHeight: isModal ? 'calc(92vh - 110px)' : '620px' }}
          onMouseDown={(e) => {
            dragRef.current = { active: true, x: e.clientX - pan.x, y: e.clientY - pan.y }
          }}
          onMouseMove={(e) => {
            if (!dragRef.current.active) return
            setPan({ x: e.clientX - dragRef.current.x, y: e.clientY - dragRef.current.y })
          }}
          onMouseUp={() => {
            dragRef.current.active = false
          }}
          onMouseLeave={() => {
            dragRef.current.active = false
          }}
        >
          <svg
            viewBox={`0 0 ${positioned.width} ${positioned.height}`}
            className="w-full h-auto block"
          >
            <defs>
              <pattern id={isModal ? 'kg-dot-grid-modal' : 'kg-dot-grid'} width="24" height="24" patternUnits="userSpaceOnUse">
                <circle cx="1.5" cy="1.5" r="1" fill="rgba(125,211,252,0.16)" />
              </pattern>
              <marker id={isModal ? 'kgd-arrow-modal' : 'kgd-arrow'} viewBox="0 0 10 10" refX="10" refY="5" markerWidth="5" markerHeight="5" orient="auto">
                <path d="M 0 1.5 L 10 5 L 0 8.5 z" fill="rgba(203,213,225,0.72)" />
              </marker>
              <marker id={isModal ? 'kgd-arrow-active-modal' : 'kgd-arrow-active'} viewBox="0 0 10 10" refX="10" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto">
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#10b981" />
              </marker>
            </defs>

            <rect width={positioned.width} height={positioned.height} fill={`url(#${isModal ? 'kg-dot-grid-modal' : 'kg-dot-grid'})`} />

            <g transform={`translate(${pan.x} ${pan.y}) scale(${zoom})`}>
              {/* Column Guides & Headers */}
              {positioned.colXs.map((cx, idx) => (
                <g key={idx}>
                  <line
                    x1={cx}
                    y1={32}
                    x2={cx}
                    y2={positioned.height - 16}
                    stroke="rgba(255,255,255,0.10)"
                    strokeDasharray="2 5"
                    strokeWidth={1}
                  />
                  <text
                    x={cx}
                    y={20}
                    fill="#cbd5e1"
                    fontSize="9.5"
                    fontWeight="600"
                    fontFamily="JetBrains Mono, monospace"
                    textAnchor="middle"
                    letterSpacing="0.06em"
                  >
                    {COLUMN_HEADERS[idx]}
                  </text>
                </g>
              ))}

              {/* Smooth Cubic Bezier Edges */}
              {(edges || []).map((e, idx) => {
                const s = positioned.coords[e.source]
                const t = positioned.coords[e.target]
                if (!s || !t) return null
                const isHighlighted = activeEdgeHighlightId && (e.source === activeEdgeHighlightId || e.target === activeEdgeHighlightId)
                const dimmed = Boolean(activeFocusId && !isHighlighted)
                const dx = Math.abs(t.x - s.x) * 0.45 || 45
                const d = `M ${s.x} ${s.y} C ${s.x + (t.x >= s.x ? dx : -dx)} ${s.y}, ${t.x - (t.x >= s.x ? dx : -dx)} ${t.y}, ${t.x} ${t.y}`
                return (
                  <g key={idx} style={{ opacity: dimmed ? 0.22 : 1, transition: 'opacity 180ms ease' }}>
                    <path
                      d={d}
                      fill="none"
                      stroke={isHighlighted ? '#10b981' : 'rgba(148,163,184,0.52)'}
                      strokeWidth={isHighlighted ? 2.1 : 1.3}
                      markerEnd={
                        isHighlighted
                          ? `url(#${isModal ? 'kgd-arrow-active-modal' : 'kgd-arrow-active'})`
                          : `url(#${isModal ? 'kgd-arrow-modal' : 'kgd-arrow'})`
                      }
                    />
                    {isHighlighted && (
                      <text
                        x={(s.x + t.x) / 2}
                        y={(s.y + t.y) / 2 - 5}
                        fill="#a7f3d0"
                        fontSize="8.5"
                        fontWeight="600"
                        fontFamily="JetBrains Mono, monospace"
                        textAnchor="middle"
                      >
                        {e.type}
                      </text>
                    )}
                  </g>
                )
              })}

              {/* Architectural Pill Nodes */}
              {positioned.nodes.map((node) => {
                const pos = positioned.coords[node.id]
                if (!pos) return null
                const color = KG_LABEL_COLORS[node.label] || '#71717a'
                const isSelected = selectedNode?.id === node.id
                const isConnected = !activeFocusId || connectedNodeIds.has(node.id)
                const display = nodeDisplayText(node).slice(0, 21)
                const cardW = 152
                const cardH = 36
                return (
                  <g
                    key={node.id}
                    onClick={(ev) => {
                      ev.stopPropagation()
                      setSelectedNode(node)
                      onNodeSelect?.(node)
                    }}
                    onMouseEnter={() => setHoveredId(node.id)}
                    onMouseLeave={() => setHoveredId(null)}
                    style={{
                      opacity: isConnected ? 1 : 0.35,
                      transition: 'opacity 180ms ease',
                      cursor: 'pointer',
                    }}
                  >
                    {isSelected && (
                      <rect
                        x={pos.x - cardW / 2 - 3}
                        y={pos.y - cardH / 2 - 3}
                        width={cardW + 6}
                        height={cardH + 6}
                        rx={6}
                        fill="none"
                        stroke={color}
                        strokeOpacity={0.85}
                        strokeWidth={1.8}
                      />
                    )}
                    <rect
                      x={pos.x - cardW / 2}
                      y={pos.y - cardH / 2}
                      width={cardW}
                      height={cardH}
                      rx={4}
                      fill={isSelected ? '#1a2c54' : '#111d3a'}
                      stroke={isSelected ? color : 'rgba(125,211,252,0.34)'}
                      strokeWidth={isSelected ? 1.7 : 1.1}
                    />
                    <rect
                      x={pos.x - cardW / 2}
                      y={pos.y - cardH / 2}
                      width={4}
                      height={cardH}
                      rx={1.5}
                      fill={color}
                    />
                    <text
                      x={pos.x - cardW / 2 + 10}
                      y={pos.y - 4.5}
                      fill="#cbd5e1"
                      fontSize="7.8"
                      fontWeight="600"
                      fontFamily="JetBrains Mono, monospace"
                    >
                      {node.label.toUpperCase().slice(0, 18)}
                    </text>
                    <text
                      x={pos.x - cardW / 2 + 10}
                      y={pos.y + 9.5}
                      fill="#ffffff"
                      fontSize="10"
                      fontWeight="600"
                      fontFamily="Plus Jakarta Sans, sans-serif"
                    >
                      {display}
                    </text>
                  </g>
                )
              })}
            </g>
          </svg>
        </div>

        {/* Architectural Inspector + Multi-Hop Paths */}
        <div
          className={`${
            isModal
              ? 'lg:col-span-3 overflow-y-auto border-t lg:border-t-0 lg:border-l border-white/[0.08] p-4 space-y-4'
              : 'w-full border-t border-white/[0.08] p-4 grid grid-cols-1 md:grid-cols-2 gap-4'
          } bg-[#0b0d11]`}
        >
          <div className="space-y-2.5 min-w-0">
            <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[10px] uppercase tracking-[0.12em] text-zinc-400">
              <span>Node Inspector</span>
              {selectedNode && (
                <span
                  className="px-1.5 py-0.5 rounded border border-white/[0.12] bg-[#141821] text-zinc-100"
                  style={{ borderLeft: `3px solid ${KG_LABEL_COLORS[selectedNode.label] || '#71717a'}` }}
                >
                  {selectedNode.label}
                </span>
              )}
            </div>
            {selectedNode ? (
              <div className="space-y-3">
                <div className="font-display text-sm font-semibold text-zinc-100 break-words">
                  {nodeDisplayText(selectedNode)}
                </div>
                <div className="rounded border border-white/[0.07] bg-[#101217] divide-y divide-white/[0.06] max-h-40 overflow-y-auto text-[11px]">
                  {Object.entries(selectedNode.properties || {})
                    .filter(([, v]) => v !== null && v !== undefined && String(v).trim() !== '')
                    .slice(0, 7)
                    .map(([k, v]) => (
                      <div key={k} className="px-2.5 py-1.5 flex items-center justify-between gap-2">
                        <span className="font-mono text-[10px] text-zinc-500">{k}</span>
                        <span className="font-mono text-zinc-200 truncate max-w-[140px]">
                          {typeof v === 'object' ? JSON.stringify(v) : String(v)}
                        </span>
                      </div>
                    ))}
                </div>

                <div>
                  <div className="font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-500 mb-1.5">
                    Edges ({connectedEdges.length})
                  </div>
                  <div className="max-h-28 overflow-y-auto space-y-1">
                    {connectedEdges.slice(0, 8).map((e, i) => (
                      <div
                        key={i}
                        className="px-2 py-1 rounded bg-[#101217] border border-white/[0.06] font-mono text-[10px] text-zinc-300 flex items-center gap-1.5 truncate"
                      >
                        <span className="text-emerald-400 shrink-0">{e.type}</span>
                        <ArrowRight className="w-2.5 h-2.5 text-zinc-600 shrink-0" />
                        <span className="truncate">{e.target === selectedNode.id ? e.source : e.target}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              <div className="text-xs text-zinc-500">Click any card node to inspect relationships.</div>
            )}
          </div>

          {paths.length > 0 && (
            <div className={`${isModal ? 'pt-3 border-t border-white/[0.08]' : 'md:border-l md:border-white/[0.08] md:pl-4'} space-y-2 min-w-0`}>
              <div className="font-mono text-[10px] uppercase tracking-[0.12em] text-zinc-400">
                Multi-Hop Paths ({paths.length})
              </div>
              <div className="max-h-52 overflow-y-auto space-y-1.5 pr-1">
                {paths.slice(0, 12).map((p, i) => (
                  <div
                    key={i}
                    className="rounded border border-white/[0.06] bg-[#101217] px-2.5 py-1.5 font-mono text-[10px] text-zinc-300 leading-relaxed"
                  >
                    {p}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )

  return (
    <>
      {renderGraphBody(false)}
      {expanded && (
        <div
          className="fixed inset-0 z-50 bg-black/85 backdrop-blur-sm p-4 sm:p-6 flex items-center justify-center"
          onClick={() => setExpanded(false)}
        >
          <div className="w-full max-w-[1440px] h-[92vh]" onClick={(e) => e.stopPropagation()}>
            {renderGraphBody(true)}
          </div>
        </div>
      )}
    </>
  )
}
