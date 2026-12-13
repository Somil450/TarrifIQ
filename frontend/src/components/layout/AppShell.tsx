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
      <div className="h-16 px-5 border-b border-white/[0.08] flex items-center justify-between">
        <div className="flex items-center gap-3 min-w-0">
          <div className="relative shrink-0">
            <div className="absolute inset-0 rounded-lg bg-emerald-500/25 blur-md" />
            <svg width="30" height="30" viewBox="0 0 28 28" fill="none" className="relative">
              <rect x="1" y="1" width="26" height="26" rx="6" fill="#0d1118" stroke="rgba(16,185,129,0.45)" />
              <path d="M7 9.5H21M14 9.5V20.5" stroke="#fafafa" strokeWidth="1.9" strokeLinecap="square" />
              <path d="M8.5 16.5L14 20.5L19.5 16.5" stroke="#10b981" strokeWidth="1.8" strokeLinecap="square" />
            </svg>
          </div>
          <div className="min-w-0">
            <div className="font-display font-bold tracking-tight text-white text-[16px] leading-none flex items-center gap-1.5">
              <span>TarrifIQ</span>
              <span className="text-[9px] font-mono font-semibold px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                v2
              </span>
            </div>
            <div className="font-mono text-[10px] text-zinc-400 tracking-[0.14em] uppercase mt-1">
              Trade Intelligence
            </div>
          </div>
        </div>
        <button
          onClick={() => setMobileOpen(false)}
          className="lg:hidden p-1.5 rounded text-zinc-400 hover:text-white hover:bg-white/[0.06]"
          aria-label="Close navigation"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <nav className="flex-1 px-3 py-5 space-y-6 overflow-y-auto">
        {NAV_GROUPS.map((group) => (
          <div key={group.section} className="space-y-1">
            <div className="px-3 pb-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.16em] text-zinc-500">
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
                    `group relative flex items-center gap-3 px-3 py-2.5 rounded-lg text-[13px] font-medium transition-all duration-150 ${
                      isActive
                        ? 'bg-gradient-to-r from-emerald-500/[0.16] via-emerald-500/[0.06] to-transparent text-white border border-emerald-500/30 shadow-[inset_2px_0_0_#10b981]'
                        : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.04] border border-transparent'
                    }`
                  }
                >
                  {({ isActive }) => (
                    <>
                      <Icon
                        className={`w-4 h-4 shrink-0 transition-colors ${
                          isActive ? 'text-emerald-400 stroke-[2]' : 'stroke-[1.6] group-hover:text-zinc-200'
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
      <div className="p-3.5 border-t border-white/[0.08] space-y-3">
        <div className="rounded-lg bg-[#0d1017] border border-white/[0.08] p-3 space-y-2 font-mono text-[11px] shadow-inner">
          <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-zinc-400 pb-1.5 border-b border-white/[0.06]">
            <span className="flex items-center gap-1.5">
              <Cpu className="w-3 h-3 text-emerald-400" /> Local Stack
            </span>
            <span className="text-emerald-400">100% Private</span>
          </div>
          <div className="flex items-center justify-between text-zinc-400">
            <span>Relational</span>
            <span className="text-zinc-100 font-medium">{health?.database_dialect || 'connecting'}</span>
          </div>
          <div className="flex items-center justify-between text-zinc-400">
            <span>Graph Engine</span>
            <span className="text-emerald-300 font-medium truncate max-w-[115px]">
              {health?.graph_backend === 'embedded_fallback' ? 'Local KG (SHACL)' : health?.graph_backend || '...'}
            </span>
          </div>
          <div className="flex items-center justify-between text-zinc-400">
            <span>Tariffs</span>
            <span className="text-zinc-100 tabular-nums font-medium">
              {health?.current_tariff_records?.toLocaleString() ?? '—'}
            </span>
          </div>
          <div className="flex items-center justify-between text-zinc-400">
            <span>Ollama LLM</span>
            <span className="text-sky-300 font-medium truncate max-w-[115px]">
              {aiHealth?.ollama?.chat_model || 'offline'}
            </span>
          </div>
        </div>
        <div className="flex items-start gap-2 text-[10px] text-zinc-500 leading-relaxed px-0.5">
          <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5 text-zinc-500" />
          <span>Decision-support telemetry only. Verify bindings before customs filing.</span>
        </div>
      </div>
    </>
  )

  return (
    <div className="min-h-screen flex bg-[#050609] text-zinc-100">
      {/* Desktop Left Studio Rail */}
      <aside className="hidden lg:flex w-[248px] shrink-0 border-r border-white/[0.08] bg-[#080a0e]/95 backdrop-blur-xl flex-col sticky top-0 h-screen">
        {railContent}
      </aside>

      {/* Mobile Slide-over Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="fixed inset-0 bg-black/75 backdrop-blur-sm" onClick={() => setMobileOpen(false)} />
          <aside className="relative w-[260px] max-w-[85vw] bg-[#090b10] border-r border-white/[0.1] flex flex-col h-full z-10">
            {railContent}
          </aside>
        </div>
      )}

      {/* Main Architectural Canvas */}
      <div className="flex-1 min-w-0 flex flex-col bg-architectural-grid">
        <header className="h-16 border-b border-white/[0.08] bg-[#07090d]/80 backdrop-blur-xl px-4 sm:px-6 lg:px-8 flex items-center justify-between gap-4 sticky top-0 z-30">
          <div className="flex items-center gap-3 min-w-0">
            <button
              onClick={() => setMobileOpen(true)}
              className="lg:hidden p-2 rounded-lg border border-white/[0.1] bg-[#0e1118] text-zinc-200 hover:bg-white/[0.06]"
              aria-label="Open navigation"
            >
              <Menu className="w-4 h-4" />
            </button>
            <span className="px-2.5 py-1 rounded-md border border-emerald-500/25 bg-emerald-500/[0.08] font-mono text-[11px] font-medium text-emerald-300 tracking-wider shrink-0">
              IN · CN · GB · US
            </span>
            <div className="hidden xl:flex items-center gap-1.5 pl-2 border-l border-white/[0.08]">
              <span className="text-[11px] font-mono text-zinc-500 mr-1">Quick Route:</span>
              {QUICK_CORRIDORS.map((c) => (
                <button
                  key={c.tag}
                  onClick={() => navigate(`/compliance?exp=${c.exp}&imp=${c.imp}&hs=850760`)}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-white/[0.03] hover:bg-white/[0.08] border border-white/[0.07] hover:border-emerald-500/35 font-mono text-[10px] text-zinc-300 hover:text-white transition-all"
                >
                  <span>{c.tag}</span>
                  <span className="text-emerald-400 text-[9px]">{c.badge}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="flex items-center gap-2.5 sm:gap-3 text-xs font-mono shrink-0">
            {aiHealth?.vector_store?.chunks_indexed !== undefined && (
              <div className="hidden md:flex items-center gap-1.5 px-2.5 py-1 rounded-md border border-white/[0.08] bg-[#0d1017] text-zinc-400">
                <span>RAG</span>
                <span className="text-zinc-100 font-semibold">{aiHealth.vector_store.chunks_indexed}</span>
                <span>chunks</span>
              </div>
            )}
            <button
              onClick={() => navigate('/copilot')}
              className="hidden sm:inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-200 text-[11px] font-medium transition-all"
            >
              <Terminal className="w-3.5 h-3.5" />
              <span>Ask Copilot</span>
              <ArrowUpRight className="w-3 h-3" />
            </button>
            <div className="flex items-center gap-2 px-3 py-1.5 rounded-md border border-white/[0.09] bg-[#0d1017]">
              <span
                className={`inline-block h-2 w-2 rounded-full ${
                  health?.status === 'healthy' ? 'bg-emerald-400 animate-pulse-soft shadow-[0_0_8px_#10b981]' : 'bg-amber-400'
                }`}
              />
              <span className="text-[11px] font-medium text-zinc-200 tracking-wide">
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
