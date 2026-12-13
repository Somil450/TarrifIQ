import React, { useState } from 'react'
import { NavLink, useNavigate } from 'react-router-dom'
import {
  LayoutGrid,
  Terminal,
  Compass,
  Layers,
  Scale,
  GitBranch,
  Database,
  Activity,
  AlertCircle,
  Menu,
  X,
  ArrowUpRight,
  Cpu,
  Sparkles,
} from 'lucide-react'
import { useAsync } from '../../hooks/useAsync'
import { aiApi, api } from '../../services/api'

const NAV_GROUPS = [
  {
    section: 'Workspace',
    items: [
      { to: '/', label: 'Overview', icon: LayoutGrid },
      { to: '/compliance', label: 'FTA & Compliance', icon: Scale },
      { to: '/copilot', label: 'Trade Copilot', icon: Terminal },
    ],
  },
  {
    section: 'Intelligence',
    items: [
      { to: '/graph', label: 'Knowledge Graph', icon: GitBranch },
      { to: '/tariffs', label: 'Tariff Schedules', icon: Compass },
      { to: '/bom', label: 'BOM Analyzer', icon: Layers },
    ],
  },
  {
    section: 'Provenance',
    items: [
      { to: '/sources', label: 'Data Registry', icon: Database },
      { to: '/evaluation', label: 'KG Benchmark', icon: Activity },
    ],
  },
]

const QUICK_CORRIDORS = [
  { exp: 'IN', imp: 'GB', tag: 'IN → GB', badge: 'CETA' },
  { exp: 'CN', imp: 'IN', tag: 'CN → IN', badge: 'APTA' },
  { exp: 'CN', imp: 'US', tag: 'CN → US', badge: '301' },
  { exp: 'IN', imp: 'US', tag: 'IN → US', badge: 'MFN' },
]

export const AppShell: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { data: health } = useAsync(() => api.health(), [])
  const { data: aiHealth } = useAsync(() => aiApi.health(), [])
  const [mobileOpen, setMobileOpen] = useState(false)
  const navigate = useNavigate()

  const railContent = (
    <>
      <div className="h-16 px-5 border-b border-cyan-300/15 flex items-center justify-between">
        <div className="flex items-center gap-3 min-w-0">
          <div className="relative shrink-0">
            <div className="absolute -inset-1 rounded-xl bg-gradient-to-tr from-emerald-500/40 via-cyan-400/40 to-indigo-500/40 blur-md" />
            <svg width="32" height="32" viewBox="0 0 28 28" fill="none" className="relative">
              <rect x="1" y="1" width="26" height="26" rx="7" fill="#0b1428" stroke="rgba(103,232,249,0.55)" />
              <path d="M7 9.5H21M14 9.5V20.5" stroke="#ffffff" strokeWidth="1.9" strokeLinecap="square" />
              <path d="M8.5 16.5L14 20.5L19.5 16.5" stroke="#2dd4bf" strokeWidth="1.9" strokeLinecap="square" />
            </svg>
          </div>
          <div className="min-w-0">
            <div className="font-display font-bold tracking-tight text-white text-[17px] leading-none flex items-center gap-1.5">
              <span>TarrifIQ</span>
              <span className="text-[9px] font-mono font-semibold px-1.5 py-0.5 rounded-full bg-gradient-to-r from-emerald-500/25 to-cyan-500/25 text-cyan-200 border border-cyan-400/35">
                v2.0
              </span>
            </div>
            <div className="font-mono text-[10px] text-cyan-200/70 tracking-[0.14em] uppercase mt-1">
              Trade Aurora Engine
            </div>
          </div>
        </div>
        <button
          onClick={() => setMobileOpen(false)}
          className="lg:hidden p-1.5 rounded text-slate-400 hover:text-white hover:bg-white/[0.08]"
          aria-label="Close navigation"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <nav className="flex-1 px-3 py-5 space-y-6 overflow-y-auto">
        {NAV_GROUPS.map((group) => (
          <div key={group.section} className="space-y-1.5">
            <div className="px-3 pb-1 font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-cyan-300/60">
              {group.section}
            </div>
            {group.items.map((item) => {
              const Icon = item.icon
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === '/'}
                  onClick={() => setMobileOpen(false)}
                  className={({ isActive }) =>
                    `group relative flex items-center gap-3 px-3 py-2.5 rounded-xl text-[13px] font-medium transition-all duration-200 ${
                      isActive
                        ? 'bg-gradient-to-r from-cyan-500/20 via-emerald-500/15 to-indigo-500/10 text-white border border-cyan-400/40 shadow-[0_0_24px_-6px_rgba(34,211,238,0.45),inset_3px_0_0_#22d3ee]'
                        : 'text-slate-300/80 hover:text-white hover:bg-white/[0.06] border border-transparent'
                    }`
                  }
                >
                  {({ isActive }) => (
                    <>
                      <Icon
                        className={`w-4 h-4 shrink-0 transition-colors ${
                          isActive ? 'text-cyan-300 stroke-[2]' : 'stroke-[1.6] text-slate-400 group-hover:text-cyan-200'
                        }`}
                      />
                      <span className="truncate">{item.label}</span>
                    </>
                  )}
                </NavLink>
              )
            })}
          </div>
        ))}
      </nav>

      {/* Live Local Stack Telemetry Card */}
      <div className="p-3.5 border-t border-cyan-300/15 space-y-3">
        <div className="rounded-xl bg-gradient-to-b from-[#0d1833]/90 to-[#081024]/95 border border-cyan-400/20 p-3.5 space-y-2 font-mono text-[11px] shadow-inner">
          <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-cyan-300 pb-1.5 border-b border-cyan-300/15">
            <span className="flex items-center gap-1.5">
              <Cpu className="w-3 h-3 text-emerald-400" /> Local Stack
            </span>
            <span className="text-emerald-300 font-semibold">100% Offline</span>
          </div>
          <div className="flex items-center justify-between text-slate-400">
            <span>Relational</span>
            <span className="text-white font-medium">{health?.database_dialect || 'connecting'}</span>
          </div>
          <div className="flex items-center justify-between text-slate-400">
            <span>Graph Engine</span>
            <span className="text-emerald-300 font-medium truncate max-w-[115px]">
              {health?.graph_backend === 'embedded_fallback' ? 'Local KG (SHACL)' : health?.graph_backend || '...'}
            </span>
          </div>
          <div className="flex items-center justify-between text-slate-400">
            <span>Tariffs</span>
            <span className="text-white tabular-nums font-medium">
              {health?.current_tariff_records?.toLocaleString() ?? '—'}
            </span>
          </div>
          <div className="flex items-center justify-between text-slate-400">
            <span>Ollama LLM</span>
            <span className="text-cyan-300 font-medium truncate max-w-[115px]">
              {aiHealth?.ollama?.chat_model || 'offline'}
            </span>
          </div>
        </div>
        <div className="flex items-start gap-2 text-[10px] text-slate-400/80 leading-relaxed px-0.5">
          <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5 text-cyan-400/70" />
          <span>Decision-support telemetry only. Verify bindings before customs filing.</span>
        </div>
      </div>
    </>
  )

  return (
    <div className="min-h-screen flex bg-[#040814] text-slate-100">
      {/* Desktop Left Sapphire Glass Rail */}
      <aside className="hidden lg:flex w-[254px] shrink-0 border-r border-cyan-300/15 bg-[#070d1f]/75 backdrop-blur-2xl flex-col sticky top-0 h-screen">
        {railContent}
      </aside>

      {/* Mobile Slide-over Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="fixed inset-0 bg-black/75 backdrop-blur-sm" onClick={() => setMobileOpen(false)} />
          <aside className="relative w-[264px] max-w-[85vw] bg-[#070d1f] border-r border-cyan-300/20 flex flex-col h-full z-10">
            {railContent}
          </aside>
        </div>
      )}

      {/* Main Aurora Architectural Canvas */}
      <div className="flex-1 min-w-0 flex flex-col bg-architectural-grid">
        <header className="h-16 border-b border-cyan-300/15 bg-[#060b19]/70 backdrop-blur-2xl px-4 sm:px-6 lg:px-8 flex items-center justify-between gap-4 sticky top-0 z-30">
          <div className="flex items-center gap-3 min-w-0">
            <button
              onClick={() => setMobileOpen(true)}
              className="lg:hidden p-2 rounded-lg border border-cyan-300/20 bg-[#0d1730] text-slate-200 hover:bg-white/[0.08]"
              aria-label="Open navigation"
            >
              <Menu className="w-4 h-4" />
            </button>
            <span className="px-2.5 py-1 rounded-full border border-cyan-400/35 bg-gradient-to-r from-emerald-500/15 to-cyan-500/15 font-mono text-[11px] font-semibold text-cyan-200 tracking-wider shrink-0">
              IN · CN · GB · US
            </span>
            <div className="hidden xl:flex items-center gap-1.5 pl-2.5 border-l border-cyan-300/15">
              <span className="text-[11px] font-mono text-slate-400 mr-1">Quick Route:</span>
              {QUICK_CORRIDORS.map((c) => (
                <button
                  key={c.tag}
                  onClick={() => navigate(`/compliance?exp=${c.exp}&imp=${c.imp}&hs=850760`)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-white/[0.04] hover:bg-cyan-500/15 border border-white/[0.1] hover:border-cyan-400/45 font-mono text-[10px] text-slate-200 hover:text-white transition-all"
                >
                  <span>{c.tag}</span>
                  <span className="text-emerald-300 font-semibold text-[9px]">{c.badge}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="flex items-center gap-2.5 sm:gap-3 text-xs font-mono shrink-0">
            {aiHealth?.vector_store?.chunks_indexed !== undefined && (
              <div className="hidden md:flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-indigo-400/25 bg-indigo-500/10 text-indigo-200">
                <span>RAG</span>
                <span className="text-white font-semibold">{aiHealth.vector_store.chunks_indexed}</span>
                <span>chunks</span>
              </div>
            )}
            <button
              onClick={() => navigate('/copilot')}
              className="hidden sm:inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-gradient-to-r from-emerald-500/25 via-cyan-500/20 to-indigo-500/20 hover:from-emerald-500/35 hover:to-cyan-500/35 border border-cyan-400/40 text-cyan-100 text-[11px] font-semibold shadow-[0_0_20px_-6px_rgba(34,211,238,0.5)] transition-all"
            >
              <Sparkles className="w-3.5 h-3.5 text-cyan-300" />
              <span>AI Copilot</span>
              <ArrowUpRight className="w-3 h-3" />
            </button>
            <div className="flex items-center gap-2 px-3 py-1.5 rounded-full border border-emerald-400/30 bg-emerald-500/10">
              <span
                className={`inline-block h-2 w-2 rounded-full ${
                  health?.status === 'healthy' ? 'bg-emerald-400 animate-pulse-soft shadow-[0_0_10px_#34d399]' : 'bg-amber-400'
                }`}
              />
              <span className="text-[11px] font-semibold text-emerald-200 tracking-wide">
                {health?.status === 'healthy' ? 'ONLINE' : 'CONNECTING'}
              </span>
            </div>
          </div>
        </header>

        <main className="flex-1 p-5 sm:p-6 lg:p-8 max-w-[1480px] w-full mx-auto">{children}</main>
      </div>
    </div>
  )
}
