import React from 'react'
import { Link } from 'react-router-dom'
import {
  AlertCircle,
  ArrowRight,
  ArrowUpRight,
  Clock,
  GitCommitHorizontal,
  RefreshCw,
} from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { COUNTRY_NAMES, StatusBadge, formatTimestamp } from '../components/common/StatusBadge'

export const Dashboard: React.FC = () => {
  const { data: summary, loading, error, reload } = useAsync(() => api.dashboardSummary(), [])
  const { data: countries } = useAsync(() => api.countries(), [])

  if (loading) {
    return (
      <div className="rounded-lg bg-[#0c0e12] border border-white/[0.08] p-12 text-center font-mono text-xs text-zinc-400">
        Loading TarrifIQ telemetry...
      </div>
    )
  }
  if (error || !summary) {
    return (
      <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-4 font-mono text-xs text-rose-300">
        Failed to load dashboard: {error}
      </div>
    )
  }

  const kpis = [
    {
      index: '01',
      label: 'Customs Jurisdictions',
      value: String(summary.countries_supported),
      sub: `${summary.directional_routes_supported} directional routes`,
    },
    {
      index: '02',
      label: 'Active Tariff Lines',
      value: summary.tariff_records_collected.toLocaleString(),
      sub: `${summary.historical_snapshots_total.toLocaleString()} historical snapshots`,
    },
    {
      index: '03',
      label: 'Authoritative Feeds',
      value: `${summary.data_sources_connected} / ${summary.data_sources_total}`,
      sub: `${summary.pending_source_updates} pending / gated`,
    },
    {
      index: '04',
      label: 'Indexed BOMs & Parts',
      value: String(summary.boms_count ?? 0),
      sub: `${summary.catalog_components_count ?? 0} components · ${summary.compliance_analyses_performed} audits`,
    },
  ]

  return (
    <div className="space-y-8">
      {/* Studio Header */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/[0.08] pb-5">
        <div>
          <div className="font-mono text-[11px] uppercase tracking-[0.14em] text-zinc-500">
            00 // Trade Compliance Command
          </div>
          <h1 className="font-display text-2xl sm:text-3xl font-semibold text-zinc-50 mt-1">
            Tariff &amp; Origin Intelligence
          </h1>
          <p className="text-sm text-zinc-400 mt-1 max-w-2xl">
            Deterministic customs valuation, official bilateral FTA rules of origin, Hybrid RAG legal verification, and multi-hop Knowledge Graph reasoning.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-2 font-mono text-[11px] text-zinc-400 bg-[#0c0e12] border border-white/[0.08] px-3 py-2 rounded">
            <Clock className="w-3.5 h-3.5 text-emerald-400" />
            <span>Sync: {formatTimestamp(summary.last_successful_refresh)}</span>
          </div>
          <button
            onClick={() => void reload()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded bg-[#0e1014] hover:bg-white/[0.06] text-zinc-200 text-xs font-medium border border-white/[0.08] transition-colors"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </button>
          <Link
            to="/compliance"
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded bg-zinc-100 hover:bg-white text-zinc-950 text-xs font-semibold transition-colors"
          >
            <span>Open Compliance Studio</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>
      </div>

      {/* Hairline Connected KPI Bento Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 rounded-lg border border-white/[0.08] bg-[#0c0e12] divide-y sm:divide-y-0 sm:divide-x divide-white/[0.08] overflow-hidden">
        {kpis.map((k) => (
          <div key={k.label} className="p-5 hover:bg-white/[0.02] transition-colors">
            <div className="flex items-center justify-between font-mono text-[10px] uppercase tracking-[0.12em] text-zinc-500">
              <span>{k.label}</span>
              <span>{k.index}</span>
            </div>
            <div className="mt-3 font-display text-3xl font-semibold text-zinc-50 tabular-nums">{k.value}</div>
            <div className="mt-1.5 font-mono text-[11px] text-zinc-400">{k.sub}</div>
          </div>
        ))}
      </div>

      {/* Supported Jurisdictions */}
      <div className="rounded-lg bg-[#0c0e12] border border-white/[0.08] overflow-hidden">
        <div className="px-5 py-3.5 border-b border-white/[0.08] bg-[#0e1015] flex items-center justify-between">
          <h2 className="font-mono text-[11px] font-semibold text-zinc-300 uppercase tracking-[0.12em]">
            Supported Customs Authorities (12 Directional Corridors)
          </h2>
          <Link to="/tariffs" className="font-mono text-[11px] text-emerald-400 hover:text-emerald-300 flex items-center gap-1">
            <span>Tariff Schedules</span>
            <ArrowUpRight className="w-3.5 h-3.5" />
          </Link>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 divide-y md:divide-y-0 md:divide-x divide-white/[0.08]">
          {(countries || []).map((c) => (
            <div key={c.iso2} className="p-5 space-y-2 hover:bg-white/[0.02] transition-colors">
              <div className="flex items-center justify-between">
                <span className="font-display font-semibold text-zinc-100 text-sm">{c.name}</span>
                <span className="font-mono text-[11px] px-1.5 py-0.5 rounded bg-[#14171f] text-emerald-400 border border-white/[0.1]">
                  {c.iso2}
                </span>
              </div>
              <p className="text-xs text-zinc-400 leading-relaxed line-clamp-2">{c.customs_authority}</p>
              <a
                href={c.primary_source_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 font-mono text-[11px] text-zinc-400 hover:text-zinc-100 truncate max-w-full"
              >
                <span className="truncate">{c.primary_source_url.replace(/^https?:\/\//, '')}</span>
                <ArrowUpRight className="w-3 h-3 shrink-0" />
              </a>
            </div>
          ))}
        </div>
      </div>

      {/* Two-Column Recent Assessments & Audit Diff Log */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Recent Compliance Results */}
        <div className="rounded-lg bg-[#0c0e12] border border-white/[0.08] overflow-hidden flex flex-col">
          <div className="px-5 py-3.5 border-b border-white/[0.08] bg-[#0e1015] flex items-center justify-between">
            <h2 className="font-mono text-[11px] font-semibold text-zinc-300 uppercase tracking-[0.12em]">
              Recent Compliance Assessments
            </h2>
            <Link to="/compliance" className="font-mono text-[11px] text-emerald-400 hover:text-emerald-300 flex items-center gap-1">
              <span>Analyze Route</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
          {summary.recent_compliance_results.length === 0 ? (
            <div className="text-xs text-zinc-500 py-10 text-center font-mono">No compliance analyses recorded yet.</div>
          ) : (
            <div className="divide-y divide-white/[0.07]">
              {summary.recent_compliance_results.map((item) => (
                <Link
                  key={item.analysis_id}
                  to={`/compliance?analysisId=${item.analysis_id}`}
                  className="block p-4 hover:bg-white/[0.03] transition-colors"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="font-medium text-sm text-zinc-100 truncate">{item.product_name}</div>
                    <StatusBadge value={item.outcome} />
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-3 font-mono text-[11px] text-zinc-400">
                    <span className="text-zinc-200">
                      {COUNTRY_NAMES[item.exporting_country] || item.exporting_country} →{' '}
                      {COUNTRY_NAMES[item.importing_country] || item.importing_country}
                    </span>
                    <span className="text-emerald-400">HS {item.hs_code}</span>
                    {item.agreement_id && <span className="text-zinc-400">{item.agreement_id}</span>}
                  </div>
                  <p className="mt-1.5 text-xs text-zinc-400 line-clamp-2">{item.explanation}</p>
                </Link>
              ))}
            </div>
          )}
        </div>

        {/* Recent Tariff Changes */}
        <div className="rounded-lg bg-[#0c0e12] border border-white/[0.08] overflow-hidden flex flex-col">
          <div className="px-5 py-3.5 border-b border-white/[0.08] bg-[#0e1015] flex items-center justify-between">
            <h2 className="font-mono text-[11px] font-semibold text-zinc-300 uppercase tracking-[0.12em]">
              Schedule Diffs &amp; Audit Log
            </h2>
            <Link to="/sources" className="font-mono text-[11px] text-emerald-400 hover:text-emerald-300 flex items-center gap-1">
              <span>Registry</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
          <div className="p-5 flex-1 flex flex-col justify-between space-y-4">
            {summary.recent_changes.length === 0 ? (
              <div className="rounded border border-white/[0.06] bg-[#101217] p-6 text-center space-y-2">
                <GitCommitHorizontal className="w-5 h-5 text-zinc-500 mx-auto" />
                <div className="text-xs text-zinc-400 leading-relaxed">
                  No rate diffs detected since initial snapshot. SHA-256 provenance and historical tariff snapshots are preserved across every sync.
                </div>
              </div>
            ) : (
              <div className="space-y-2">
                {summary.recent_changes.map((chg) => (
                  <div key={chg.id} className="rounded border border-white/[0.07] bg-[#101217] p-3 text-xs">
                    <div className="flex items-center justify-between font-mono text-[11px]">
                      <span className="text-emerald-400">
                        {chg.importing_country} · HS {chg.hs_code} · {chg.field_changed}
                      </span>
                      <span className="text-zinc-500">{formatTimestamp(chg.detected_at)}</span>
                    </div>
                    <div className="mt-1 font-mono text-[11px] text-zinc-300">
                      <span className="text-rose-400 line-through mr-2">{chg.old_value ?? 'null'}</span>→{' '}
                      <span className="text-emerald-300 ml-1">{chg.new_value ?? 'null'}</span>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {summary.pending_source_updates > 0 && (
              <div className="rounded border border-amber-500/30 bg-amber-500/10 p-3 flex items-start gap-2.5 text-xs text-amber-200">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-amber-400" />
                <span>
                  {summary.pending_source_updates} gated/offline feed(s) require manual CSV/XLSX import. View status in{' '}
                  <Link to="/sources" className="underline font-medium">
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
