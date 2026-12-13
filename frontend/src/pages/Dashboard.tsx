import React from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  ArrowRight,
  ArrowUpRight,
  Clock,
  Cpu,
  Database,
  GitCommitHorizontal,
  Globe2,
  Layers,
  RefreshCw,
  Scale,
  ShieldCheck,
  Terminal,
} from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { COUNTRY_NAMES, StatusBadge, formatTimestamp } from '../components/common/StatusBadge'

const BILATERAL_CORRIDORS = [
  { exp: 'IN', imp: 'GB', treaty: 'UK-India CETA', status: 'FTA IN FORCE', tone: 'emerald' },
  { exp: 'GB', imp: 'IN', treaty: 'UK-India CETA', status: 'FTA IN FORCE', tone: 'emerald' },
  { exp: 'CN', imp: 'IN', treaty: 'APTA (Bangkok)', status: 'APTA + BIS', tone: 'sky' },
  { exp: 'IN', imp: 'CN', treaty: 'APTA (Bangkok)', status: 'APTA + CCC', tone: 'sky' },
  { exp: 'IN', imp: 'US', treaty: 'MFN / Sec. 301 Check', status: 'MFN DUTY', tone: 'zinc' },
  { exp: 'US', imp: 'IN', treaty: 'MFN + IGST / AIDC', status: 'MFN DUTY', tone: 'zinc' },
  { exp: 'CN', imp: 'US', treaty: 'Sec. 301 + UFLPA', status: 'ELEVATED', tone: 'amber' },
  { exp: 'US', imp: 'CN', treaty: 'BIS EAR / CCL 774', status: 'CONTROLS', tone: 'amber' },
  { exp: 'GB', imp: 'US', treaty: 'MFN / Windsor XI', status: 'MFN DUTY', tone: 'zinc' },
  { exp: 'US', imp: 'GB', treaty: 'MFN + UKCA', status: 'MFN DUTY', tone: 'zinc' },
  { exp: 'CN', imp: 'GB', treaty: 'MFN + OPSS / UKCA', status: 'MFN DUTY', tone: 'zinc' },
  { exp: 'GB', imp: 'CN', treaty: 'MFN + SAMR CCC', status: 'CONTROLS', tone: 'zinc' },
]

export const Dashboard: React.FC = () => {
  const { data: summary, loading, error, reload } = useAsync(() => api.dashboardSummary(), [])
  const { data: countries } = useAsync(() => api.countries(), [])
  const navigate = useNavigate()

  if (loading) {
    return (
      <div className="studio-panel p-14 text-center space-y-3">
        <div className="w-7 h-7 rounded-full border-2 border-emerald-400/40 border-t-emerald-400 animate-spin mx-auto" />
        <div className="font-mono text-xs text-zinc-300">Loading TarrifIQ trade intelligence telemetry...</div>
      </div>
    )
  }
  if (error || !summary) {
    return (
      <div className="rounded-xl border border-rose-500/35 bg-rose-500/10 p-5 font-mono text-xs text-rose-200">
        Failed to load dashboard: {error}
      </div>
    )
  }

  const syncPct = Math.round(
    ((summary.data_sources_connected || 0) / Math.max(1, summary.data_sources_total || 1)) * 100
  )

  const kpis = [
    {
      index: '01',
      label: 'Customs Jurisdictions',
      value: String(summary.countries_supported),
      sub: `${summary.directional_routes_supported} active bilateral corridors (incl. GB/XI)`,
      icon: Globe2,
      accent: 'from-emerald-500/40 via-emerald-400/15 to-transparent',
      iconColor: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/25',
      barPct: 100,
      barColor: 'bg-emerald-400',
    },
    {
      index: '02',
      label: 'Active Tariff Lines',
      value: summary.tariff_records_collected.toLocaleString(),
      sub: `${summary.historical_snapshots_total.toLocaleString()} versioned historical snapshots`,
      icon: Database,
      accent: 'from-sky-500/40 via-sky-400/15 to-transparent',
      iconColor: 'text-sky-400 bg-sky-500/10 border-sky-500/25',
      barPct: 94,
      barColor: 'bg-sky-400',
    },
    {
      index: '03',
      label: 'Authoritative Feeds',
      value: `${summary.data_sources_connected} / ${summary.data_sources_total}`,
      sub: `${summary.pending_source_updates} gated (CAPTCHA-safe manual import)`,
      icon: ShieldCheck,
      accent: 'from-amber-500/40 via-amber-400/15 to-transparent',
      iconColor: 'text-amber-400 bg-amber-500/10 border-amber-500/25',
      barPct: syncPct,
      barColor: 'bg-amber-400',
    },
    {
      index: '04',
      label: 'Indexed BOMs & Parts',
      value: String(summary.boms_count ?? 0),
      sub: `${summary.catalog_components_count ?? 0} catalog MPNs · ${summary.compliance_analyses_performed} audits`,
      icon: Layers,
      accent: 'from-violet-500/40 via-violet-400/15 to-transparent',
      iconColor: 'text-violet-400 bg-violet-500/10 border-violet-500/25',
      barPct: 88,
      barColor: 'bg-violet-400',
    },
  ]

  return (
    <div className="space-y-7">
      {/* Studio Hero Header */}
      <div className="flex flex-wrap items-end justify-between gap-5 pb-6 border-b border-white/[0.08]">
        <div className="space-y-1.5">
          <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/25 font-mono text-[10px] uppercase tracking-[0.14em] text-emerald-300">
            <Cpu className="w-3 h-3" />
            <span>100% Local Ollama · Hybrid RAG · Knowledge Graph</span>
          </div>
          <h1 className="font-display text-3xl sm:text-4xl font-bold tracking-tight hero-gradient-text">
            Tariff &amp; Origin Intelligence
          </h1>
          <p className="text-sm text-slate-300/85 max-w-2xl leading-relaxed">
            Deterministic customs valuation, official bilateral Rules of Origin, Hybrid RAG legal verification, and multi-hop Knowledge Graph reasoning across four sovereign jurisdictions.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-2 font-mono text-[11px] text-slate-200 bg-[#0d1833]/85 border border-cyan-300/20 px-3 py-2 rounded-lg">
            <Clock className="w-3.5 h-3.5 text-cyan-300" />
            <span>Sync: {formatTimestamp(summary.last_successful_refresh)}</span>
          </div>
          <button
            onClick={() => void reload()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#0e1a36] hover:bg-[#142347] text-slate-100 text-xs font-medium border border-cyan-300/20 transition-all"
          >
            <RefreshCw className="w-3.5 h-3.5 text-cyan-300" />
            <span>Refresh</span>
          </button>
          <Link
            to="/copilot"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-400/35 text-cyan-200 text-xs font-semibold transition-all"
          >
            <Terminal className="w-3.5 h-3.5" />
            <span>AI Copilot</span>
          </Link>
          <Link
            to="/compliance"
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-gradient-to-r from-emerald-400 to-cyan-400 hover:from-emerald-300 hover:to-cyan-300 text-slate-950 text-xs font-bold shadow-[0_0_26px_-4px_rgba(34,211,238,0.55)] transition-all"
          >
            <Scale className="w-3.5 h-3.5" />
            <span>Open Compliance Studio</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>
      </div>

      {/* Elevated Bento KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {kpis.map((k) => {
          const Icon = k.icon
          return (
            <div
              key={k.label}
              className="studio-panel relative overflow-hidden p-5 hover:-translate-y-0.5 hover:border-cyan-300/35 transition-all duration-200 group"
            >
              <div className={`absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r ${k.accent}`} />
              <div className="flex items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="font-mono text-[11px] uppercase tracking-[0.12em] text-zinc-400">
                    {k.index} · {k.label}
                  </div>
                  <div className="font-display text-3xl sm:text-4xl font-bold text-white tabular-nums tracking-tight pt-1">
                    {k.value}
                  </div>
                </div>
                <div className={`p-2.5 rounded-lg border ${k.iconColor} shrink-0`}>
                  <Icon className="w-4 h-4" />
                </div>
              </div>
              <div className="mt-4 space-y-2">
                <div className="h-1 w-full rounded-full bg-white/[0.06] overflow-hidden">
                  <div
                    className={`h-full rounded-full ${k.barColor} opacity-80 transition-all duration-500`}
                    style={{ width: `${Math.max(8, k.barPct)}%` }}
                  />
                </div>
                <div className="text-xs text-zinc-400 truncate">{k.sub}</div>
              </div>
            </div>
          )
        })}
      </div>

      {/* Interactive Sovereign Corridor Map + 12-Route Launcher */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        <div className="xl:col-span-5 studio-panel p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between mb-3">
            <div>
              <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-emerald-400">
                Bilateral Mesh
              </div>
              <h2 className="font-display text-base font-semibold text-white">
                4 Sovereign Hubs · 12 Corridors
              </h2>
            </div>
            <Link
              to="/graph"
              className="font-mono text-[11px] text-emerald-400 hover:text-emerald-300 flex items-center gap-1"
            >
              <span>Full KG</span>
              <ArrowUpRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          <div className="rounded-xl bg-gradient-to-b from-[#07112b] to-[#050a1a] border border-cyan-300/20 p-3 shadow-inner">
            <svg viewBox="0 0 420 220" className="w-full h-auto block">
              <defs>
                <radialGradient id="hub-glow-em" cx="50%" cy="50%" r="50%">
                  <stop offset="0%" stopColor="rgba(16,185,129,0.28)" />
                  <stop offset="100%" stopColor="rgba(16,185,129,0)" />
                </radialGradient>
                <marker id="dash-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="4" markerHeight="4" orient="auto">
                  <path d="M 0 1.5 L 10 5 L 0 8.5 z" fill="rgba(52,211,153,0.75)" />
                </marker>
              </defs>

              <circle cx="90" cy="110" r="65" fill="url(#hub-glow-em)" />
              <circle cx="330" cy="56" r="52" fill="url(#hub-glow-em)" />

              {/* Bidirectional Treaties & Trade Lines */}
              <path d="M 118 98 Q 210 52 302 58" fill="none" stroke="#10b981" strokeWidth="1.8" markerEnd="url(#dash-arrow)" />
              <path d="M 118 118 Q 210 152 302 162" fill="none" stroke="#38bdf8" strokeWidth="1.5" strokeDasharray="4 4" />
              <path d="M 90 84 Q 112 36 185 42" fill="none" stroke="rgba(161,161,170,0.45)" strokeWidth="1.2" strokeDasharray="3 4" />
              <path d="M 218 46 Q 275 40 302 52" fill="none" stroke="rgba(251,191,36,0.55)" strokeWidth="1.3" strokeDasharray="3 3" />
              <path d="M 214 66 Q 256 115 304 152" fill="none" stroke="rgba(251,191,36,0.65)" strokeWidth="1.5" />
              <path d="M 330 82 L 330 142" fill="none" stroke="rgba(161,161,170,0.35)" strokeWidth="1.1" strokeDasharray="2 4" />

              {/* Label pills on treaty curves */}
              <g transform="translate(178,63)">
                <rect width="74" height="16" rx="4" fill="#091612" stroke="rgba(16,185,129,0.5)" />
                <text x="37" y="11" textAnchor="middle" fill="#6ee7b7" fontSize="8" fontFamily="JetBrains Mono, monospace">
                  UK-IN CETA
                </text>
              </g>
              <g transform="translate(182,135)">
                <rect width="62" height="16" rx="4" fill="#0b151e" stroke="rgba(56,189,248,0.45)" />
                <text x="31" y="11" textAnchor="middle" fill="#7dd3fc" fontSize="8" fontFamily="JetBrains Mono, monospace">
                  APTA RoO
                </text>
              </g>
              <g transform="translate(226,102)">
                <rect width="68" height="16" rx="4" fill="#1a1509" stroke="rgba(251,191,36,0.45)" />
                <text x="34" y="11" textAnchor="middle" fill="#fcd34d" fontSize="8" fontFamily="JetBrains Mono, monospace">
                  SEC 301/CCL
                </text>
              </g>

              {/* Hub Nodes */}
              {[
                { x: 54, y: 86, code: 'IN', name: 'India', sub: 'ICEGATE / DGFT', border: '#10b981' },
                { x: 304, y: 36, code: 'GB', name: 'UK (GB/XI)', sub: 'HMRC Tariff v2', border: '#22d3ee' },
                { x: 168, y: 20, code: 'US', name: 'United States', sub: 'USITC / BIS', border: '#f59e0b' },
                { x: 304, y: 144, code: 'CN', name: 'China', sub: 'GACC / SAMR', border: '#818cf8' },
              ].map((hub) => (
                <g key={hub.code} transform={`translate(${hub.x}, ${hub.y})`}>
                  <rect width="104" height="44" rx="8" fill="#101d3b" stroke={hub.border} strokeOpacity="0.8" strokeWidth="1.4" />
                  <rect x="6" y="8" width="22" height="16" rx="4" fill="rgba(56,189,248,0.14)" />
                  <text x="17" y="19" textAnchor="middle" fill="#fafafa" fontSize="9" fontWeight="700" fontFamily="JetBrains Mono, monospace">
                    {hub.code}
                  </text>
                  <text x="34" y="19" fill="#ffffff" fontSize="10" fontWeight="600" fontFamily="Plus Jakarta Sans, sans-serif">
                    {hub.name}
                  </text>
                  <text x="8" y="35" fill="#9ca3af" fontSize="8" fontFamily="JetBrains Mono, monospace">
                    {hub.sub}
                  </text>
                </g>
              ))}
            </svg>
          </div>
        </div>

        {/* 12-Corridor Interactive Matrix */}
        <div className="xl:col-span-7 studio-panel p-5 flex flex-col justify-between">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div>
              <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-zinc-400">
                One-Click Route Launch
              </div>
              <h2 className="font-display text-base font-semibold text-white">
                All 12 Directional Trade Corridors
              </h2>
            </div>
            <span className="text-xs text-zinc-400">Click any corridor to run FTA &amp; Tariff Studio</span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2.5">
            {BILATERAL_CORRIDORS.map((route) => {
              const badgeStyle =
                route.tone === 'emerald'
                  ? 'text-emerald-300 bg-emerald-500/15 border-emerald-500/30'
                  : route.tone === 'sky'
                  ? 'text-sky-300 bg-sky-500/15 border-sky-500/30'
                  : route.tone === 'amber'
                  ? 'text-amber-300 bg-amber-500/15 border-amber-500/30'
                  : 'text-zinc-300 bg-white/[0.06] border-white/[0.1]'
              return (
                <button
                  key={`${route.exp}-${route.imp}`}
                  onClick={() => navigate(`/compliance?exp=${route.exp}&imp=${route.imp}&hs=850760`)}
                  className="text-left rounded-lg bg-[#0d1017] hover:bg-[#131823] border border-white/[0.08] hover:border-emerald-500/40 p-3 transition-all group"
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-mono text-xs font-semibold text-white group-hover:text-emerald-300 transition-colors">
                      {route.exp} → {route.imp}
                    </span>
                    <ArrowUpRight className="w-3.5 h-3.5 text-zinc-500 group-hover:text-emerald-400 transition-colors" />
                  </div>
                  <div className="mt-1.5">
                    <span className={`inline-block font-mono text-[9px] px-1.5 py-0.5 rounded border ${badgeStyle}`}>
                      {route.status}
                    </span>
                  </div>
                  <div className="mt-1.5 text-[11px] text-zinc-400 truncate">{route.treaty}</div>
                </button>
              )
            })}
          </div>
        </div>
      </div>

      {/* Supported Sovereign Customs Authorities */}
      <div className="studio-panel overflow-hidden">
        <div className="px-5 py-3.5 border-b border-white/[0.08] bg-white/[0.02] flex items-center justify-between">
          <h2 className="font-mono text-[11px] font-semibold text-zinc-200 uppercase tracking-[0.14em]">
            Supported Customs Authorities &amp; Official Portals
          </h2>
          <Link to="/tariffs" className="font-mono text-[11px] text-emerald-400 hover:text-emerald-300 flex items-center gap-1">
            <span>Explore Schedules</span>
            <ArrowUpRight className="w-3.5 h-3.5" />
          </Link>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 divide-y md:divide-y-0 md:divide-x divide-white/[0.08]">
          {(countries || []).map((c) => (
            <div key={c.iso2} className="p-5 space-y-2.5 hover:bg-white/[0.025] transition-colors">
              <div className="flex items-center justify-between">
                <span className="font-display font-semibold text-white text-[15px]">{c.name}</span>
                <span className="font-mono text-[11px] font-semibold px-2 py-0.5 rounded bg-emerald-500/10 text-emerald-300 border border-emerald-500/25">
                  {c.iso2}
                </span>
              </div>
              <p className="text-xs text-zinc-400 leading-relaxed line-clamp-2">{c.customs_authority}</p>
              <a
                href={c.primary_source_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 font-mono text-[11px] text-zinc-400 hover:text-emerald-300 truncate max-w-full transition-colors"
              >
                <span className="truncate">{c.primary_source_url.replace(/^https?:\/\//, '')}</span>
                <ArrowUpRight className="w-3 h-3 shrink-0" />
              </a>
            </div>
          ))}
        </div>
      </div>

      {/* Bottom 2-Column Assessments + Audit Diff Log */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="studio-panel overflow-hidden flex flex-col">
          <div className="px-5 py-3.5 border-b border-white/[0.08] bg-white/[0.02] flex items-center justify-between">
            <h2 className="font-mono text-[11px] font-semibold text-zinc-200 uppercase tracking-[0.14em]">
              Recent Compliance Assessments
            </h2>
            <Link to="/compliance" className="font-mono text-[11px] text-emerald-400 hover:text-emerald-300 flex items-center gap-1">
              <span>Analyze Route</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
          {summary.recent_compliance_results.length === 0 ? (
            <div className="text-xs text-zinc-400 py-12 text-center font-mono">
              No compliance analyses recorded yet.
            </div>
          ) : (
            <div className="divide-y divide-white/[0.07]">
              {summary.recent_compliance_results.map((item) => (
                <Link
                  key={item.analysis_id}
                  to={`/compliance?analysisId=${item.analysis_id}`}
                  className="block p-4 hover:bg-white/[0.03] transition-colors group"
                >
                  <div className="flex items-center justify-between gap-3">
                    <div className="font-medium text-sm text-zinc-100 group-hover:text-white truncate">
                      {item.product_name}
                    </div>
                    <StatusBadge value={item.outcome} />
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-2.5 font-mono text-[11px] text-zinc-400">
                    <span className="text-zinc-200">
                      {COUNTRY_NAMES[item.exporting_country] || item.exporting_country} →{' '}
                      {COUNTRY_NAMES[item.importing_country] || item.importing_country}
                    </span>
                    <span className="px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-300 border border-emerald-500/20">
                      HS {item.hs_code}
                    </span>
                    {item.agreement_id && <span className="text-zinc-400">{item.agreement_id}</span>}
                  </div>
                  <p className="mt-1.5 text-xs text-zinc-400 line-clamp-2 leading-relaxed">{item.explanation}</p>
                </Link>
              ))}
            </div>
          )}
        </div>

        <div className="studio-panel overflow-hidden flex flex-col">
          <div className="px-5 py-3.5 border-b border-white/[0.08] bg-white/[0.02] flex items-center justify-between">
            <h2 className="font-mono text-[11px] font-semibold text-zinc-200 uppercase tracking-[0.14em]">
              Schedule Diffs &amp; Audit Log
            </h2>
            <Link to="/sources" className="font-mono text-[11px] text-emerald-400 hover:text-emerald-300 flex items-center gap-1">
              <span>Registry</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
          <div className="p-5 flex-1 flex flex-col justify-between space-y-4">
            {summary.recent_changes.length === 0 ? (
              <div className="rounded-lg border border-white/[0.07] bg-[#0d1017] p-6 text-center space-y-2">
                <GitCommitHorizontal className="w-5 h-5 text-zinc-400 mx-auto" />
                <div className="text-xs text-zinc-400 leading-relaxed">
                  No rate diffs detected since initial snapshot. SHA-256 provenance and historical tariff snapshots are preserved across every sync.
                </div>
              </div>
            ) : (
              <div className="space-y-2.5 max-h-[320px] overflow-y-auto pr-1">
                {summary.recent_changes.map((chg) => (
                  <div key={chg.id} className="rounded-lg border border-white/[0.08] bg-[#0d1017] p-3.5 text-xs space-y-1.5">
                    <div className="flex items-center justify-between gap-2 font-mono text-[11px]">
                      <span className="text-emerald-300 font-medium">
                        {chg.importing_country} · HS {chg.hs_code} · {chg.field_changed}
                      </span>
                      <span className="text-zinc-500 shrink-0">{formatTimestamp(chg.detected_at)}</span>
                    </div>
                    <div className="font-mono text-[11px] text-zinc-300 break-words leading-relaxed">
                      <span className="text-rose-400 line-through mr-2">
                        {String(chg.old_value ?? 'null').slice(0, 90)}
                      </span>
                      <span className="text-zinc-500 mr-2">→</span>
                      <span className="text-emerald-300">
                        {String(chg.new_value ?? 'null').slice(0, 140)}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {summary.pending_source_updates > 0 && (
              <div className="rounded-lg border border-amber-500/30 bg-amber-500/[0.09] p-3.5 flex items-start gap-2.5 text-xs text-amber-200">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-amber-400" />
                <span>
                  {summary.pending_source_updates} gated/offline feed(s) require manual CSV/XLSX import. View status in{' '}
                  <Link to="/sources" className="underline font-semibold text-amber-100 hover:text-white">
                    Data Registry
                  </Link>
                  .
                </span>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
