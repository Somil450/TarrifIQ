import React from 'react'
import { NavLink } from 'react-router-dom'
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

export const AppShell: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { data: health } = useAsync(() => api.health(), [])
  const { data: aiHealth } = useAsync(() => aiApi.health(), [])

  return (
    <div className="min-h-screen flex bg-[#07080a] text-zinc-100">
      {/* Architectural Left Rail */}
      <aside className="w-[236px] shrink-0 border-r border-white/[0.08] bg-[#0a0b0e] flex flex-col">
        <div className="h-14 px-5 border-b border-white/[0.08] flex items-center gap-3">
          {/* Custom Geometric TarrifIQ Mark */}
          <svg width="26" height="26" viewBox="0 0 28 28" fill="none" className="shrink-0">
            <rect x="1" y="1" width="26" height="26" rx="5" fill="#111318" stroke="rgba(255,255,255,0.14)" />
            <path d="M7 9.5H21M14 9.5V20.5" stroke="#fafafa" strokeWidth="1.9" strokeLinecap="square" />
            <path d="M8.5 16.5L14 20.5L19.5 16.5" stroke="#10b981" strokeWidth="1.75" strokeLinecap="square" />
          </svg>
          <div className="min-w-0">
            <div className="font-display font-semibold tracking-tight text-zinc-50 text-[15px] leading-none">
              TarrifIQ
            </div>
            <div className="font-mono text-[10px] text-zinc-500 tracking-[0.12em] uppercase mt-1">
              Trade Engine
            </div>
          </div>
        </div>

        <nav className="flex-1 px-3 py-4 space-y-5 overflow-y-auto">
          {NAV_GROUPS.map((group) => (
            <div key={group.section} className="space-y-1">
              <div className="px-2.5 pb-1 font-mono text-[10px] uppercase tracking-[0.14em] text-zinc-500">
                {group.section}
              </div>
              {group.items.map((item) => {
                const Icon = item.icon
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.to === '/'}
                    className={({ isActive }) =>
                      `group flex items-center gap-2.5 px-2.5 py-2 rounded-md text-[13px] font-medium transition-all ${
                        isActive
                          ? 'bg-white/[0.08] text-zinc-50 border border-white/[0.10] shadow-[inset_2px_0_0_#10b981]'
                          : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.04] border border-transparent'
                      }`
                    }
                  >
                    <Icon className="w-4 h-4 shrink-0 stroke-[1.6]" />
                    <span className="truncate">{item.label}</span>
                  </NavLink>
                )
              })}
            </div>
          ))}
        </nav>

        {/* Compact System Telemetry Drawer */}
        <div className="p-3 border-t border-white/[0.08] space-y-2.5">
          <div className="rounded-md bg-[#101217] border border-white/[0.07] p-3 space-y-1.5 font-mono text-[11px]">
            <div className="flex items-center justify-between text-zinc-500">
              <span>DB</span>
              <span className="text-zinc-200">{health?.database_dialect || 'connecting'}</span>
            </div>
            <div className="flex items-center justify-between text-zinc-500">
              <span>Graph</span>
              <span className="text-emerald-400">{health?.graph_backend || '...'}</span>
            </div>
            <div className="flex items-center justify-between text-zinc-500">
              <span>Tariffs</span>
              <span className="text-zinc-200 tabular-nums">{health?.current_tariff_records ?? '—'}</span>
            </div>
            <div className="flex items-center justify-between text-zinc-500">
              <span>Ollama</span>
              <span className="text-zinc-200 truncate max-w-[110px]">
                {aiHealth?.ollama?.chat_model || 'offline'}
              </span>
            </div>
          </div>
          <div className="flex items-start gap-2 text-[10px] text-zinc-500 leading-relaxed px-0.5">
            <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5 text-zinc-500" />
            <span>Decision-support telemetry only. Verify bindings before customs filing.</span>
          </div>
        </div>
      </aside>

      {/* Main Architectural Canvas */}
      <div className="flex-1 min-w-0 flex flex-col bg-[#07080a] bg-architectural-grid">
        <header className="h-14 border-b border-white/[0.08] bg-[#07080a]/90 backdrop-blur-md px-6 flex items-center justify-between sticky top-0 z-20">
          <div className="flex items-center gap-3 text-xs">
            <span className="px-2 py-0.5 rounded border border-white/[0.1] bg-[#111318] font-mono text-[11px] text-zinc-200 tracking-wider">
              IN · CN · GB · US
            </span>
            <span className="text-zinc-400 hidden sm:inline">
              12 Directional Corridors · Verified Official Schedules &amp; Rules of Origin
            </span>
          </div>
          <div className="flex items-center gap-4 text-xs font-mono">
            {aiHealth?.vector_store?.chunks_indexed !== undefined && (
              <span className="hidden md:inline text-zinc-400">
                RAG <span className="text-zinc-200">{aiHealth.vector_store.chunks_indexed}</span> chunks
              </span>
            )}
            <div className="flex items-center gap-2 px-2.5 py-1 rounded border border-white/[0.08] bg-[#0e1014]">
              <span
                className={`inline-block h-1.5 w-1.5 rounded-full ${
                  health?.status === 'healthy' ? 'bg-emerald-400' : 'bg-amber-400'
                }`}
              />
              <span className="text-[11px] text-zinc-300">
                {health?.status === 'healthy' ? 'SYSTEM ONLINE' : 'CONNECTING'}
              </span>
            </div>
          </div>
        </header>

        <main className="flex-1 p-6 lg:p-8 max-w-[1440px] w-full mx-auto">{children}</main>
      </div>
    </div>
  )
}
