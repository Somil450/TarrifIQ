import React, { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  Terminal,
  Send,
  Upload,
  FileText,
  Download,
  ShieldAlert,
  ShieldCheck,
  Scale,
  RefreshCw,
  GitBranch,
  ExternalLink,
} from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { aiApi, api } from '../services/api'
import { StatusBadge } from '../components/common/StatusBadge'
import { MarkdownBlock } from '../components/common/MarkdownBlock'
import { KnowledgeGraphDiagram } from '../components/common/KnowledgeGraphDiagram'
import type { AIChatResponse, StructuredTradeAssessment, ValidationAudit } from '../types'

interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
  structured?: StructuredTradeAssessment | null
  validation_audit?: ValidationAudit | null
  citations?: AIChatResponse['rag_citations']
  trace?: AIChatResponse['decision_trace']
  model_used?: string
}

const SUGGESTED_QUESTIONS = [
  'Can I export an EV battery manufactured in India using imported Chinese components to the United Kingdom, and what happens if it fails preferential qualification?',
  'Can I import Chinese electronic components into India?',
  'Can I export solar PV modules from China to the United States, and what UFLPA or Section 301 rules apply?',
  'What happens if my EV battery fails the minimum 40% origin qualification for India to UK? Can I still trade at normal duty?',
  'What documents and licences are required to export an EV battery from India to Northern Ireland (XI)?',
  'What is the minimum lawful sourcing change required for the EV battery pack to qualify under UK-India CETA?',
]

const DECISION_BANNER: Record<string, string> = {
  TRADE_POSSIBLE_WITH_PREFERENTIAL_DUTY: 'border-teal-500/40 bg-teal-500/10 text-teal-200',
  TRADE_POSSIBLE_WITH_STANDARD_DUTY: 'border-cyan-500/40 bg-cyan-500/10 text-cyan-200',
  TRADE_POSSIBLE_WITH_NON_PREFERENTIAL_DUTY: 'border-blue-500/40 bg-blue-500/10 text-blue-200',
  TRADE_CONDITIONAL_ON_AUTHORIZATION: 'border-amber-500/40 bg-amber-500/10 text-amber-200',
  TRADE_PROHIBITED: 'border-rose-500/50 bg-rose-500/15 text-rose-200',
  TRADE_STATUS_UNDETERMINED: 'border-slate-600/50 bg-slate-800/70 text-slate-200',
  REQUIRES_HUMAN_REVIEW: 'border-sky-500/40 bg-sky-500/10 text-sky-200',
}

export const AICopilot: React.FC = () => {
  const [searchParams] = useSearchParams()
  const { data: boms, reload: reloadBoms } = useAsync(() => api.listBoms(), [])
  const { data: aiHealth } = useAsync(() => aiApi.health(), [])

  const [sessionId, setSessionId] = useState<string | undefined>(undefined)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState(() => searchParams.get('prompt') || '')
  const [sending, setSending] = useState(false)
  const [streamStage, setStreamStage] = useState<string | null>(null)
  const [activeTab, setActiveTab] = useState<'overview' | 'qualification' | 'graph' | 'evidence'>('overview')

  // Structured trade context controls
  const [exportCountry, setExportCountry] = useState(() => searchParams.get('exp') || 'IN')
  const [importCountry, setImportCountry] = useState(() => searchParams.get('imp') || 'GB')
  const [importJurisdiction, setImportJurisdiction] = useState(() => searchParams.get('jur') || searchParams.get('imp') || 'GB')
  const [hsCode, setHsCode] = useState(() => searchParams.get('hs') || '850760')
  const [selectedBomId, setSelectedBomId] = useState(() => searchParams.get('bom') || '')
  const [lockFiltersToChat, setLockFiltersToChat] = useState(false)

  useEffect(() => {
    const p = searchParams.get('prompt')
    if (p) setInput(p)
    const e = searchParams.get('exp')
    const i = searchParams.get('imp')
    const h = searchParams.get('hs')
    const b = searchParams.get('bom')
    if (e) setExportCountry(e)
    if (i) {
      setImportCountry(i)
      setImportJurisdiction(searchParams.get('jur') || i)
    }
    if (h) setHsCode(h)
    if (b) setSelectedBomId(b)
  }, [searchParams])
  const [assessmentDate, setAssessmentDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [freightCost, setFreightCost] = useState('')
  const [uploadStatus, setUploadStatus] = useState<string | null>(null)

  const bomUploadRef = useRef<HTMLInputElement>(null)
  const pdfUploadRef = useRef<HTMLInputElement>(null)

  const activeAssessment: StructuredTradeAssessment | null = useMemo(() => {
    for (let i = messages.length - 1; i >= 0; i--) {
      if (messages[i].structured) return messages[i].structured!
    }
    return null
  }, [messages])

  const latestAssistant = useMemo(() => {
    for (let i = messages.length - 1; i >= 0; i--) {
      if (messages[i].role === 'assistant') return messages[i]
    }
    return null
  }, [messages])

  const handleSend = async (promptText?: string) => {
    const text = (promptText ?? input).trim()
    if (!text || sending) return
    if (!promptText) setInput('')

    setMessages((prev) => [...prev, { role: 'user', content: text }])
    setSending(true)
    setStreamStage('Initializing 13-stage LangGraph agent...')

    const context: Record<string, any> = lockFiltersToChat
      ? {
          exporting_country: exportCountry || undefined,
          importing_country: importCountry || undefined,
          import_jurisdiction: importCountry === 'GB' ? importJurisdiction : importCountry,
          hs_code: hsCode || undefined,
          bom_id: selectedBomId || undefined,
          assessment_date: assessmentDate || undefined,
          freight_cost: freightCost ? Number(freightCost) : undefined,
        }
      : {
          bom_id: selectedBomId || undefined,
          freight_cost: freightCost ? Number(freightCost) : undefined,
          fallback_export_country: exportCountry || undefined,
          fallback_import_country: importCountry || undefined,
          fallback_import_jurisdiction: importCountry === 'GB' ? importJurisdiction : importCountry,
        }

    try {
      // Stream SSE progress + final payload from PC2
      const aiBase = import.meta.env.VITE_AI_BASE_URL || '/ai/v1'
      const resp = await fetch(`${aiBase}/chat/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sessionId, message: text, context, use_kg: true }),
      })
      if (!resp.ok || !resp.body) {
        throw new Error(`HTTP ${resp.status}`)
      }
      const reader = resp.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      let finalPayload: AIChatResponse | null = null

      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const events = buffer.split('\n\n')
        buffer = events.pop() || ''
        for (const ev of events) {
          if (!ev.startsWith('data:')) continue
          try {
            const parsed = JSON.parse(ev.slice(5).trim())
            if (parsed.type === 'trace' && parsed.step) {
              setStreamStage(`${parsed.step.node}: ${parsed.step.detail}`)
            } else if (parsed.type === 'final' && parsed.payload) {
              finalPayload = parsed.payload
            } else if (parsed.type === 'error') {
              throw new Error(parsed.detail || 'AI stream error')
            }
          } catch {
            // ignore partial SSE line
          }
        }
      }

      if (!finalPayload) {
        finalPayload = await aiApi.chat({ session_id: sessionId, message: text, context, use_kg: true })
      }
      setSessionId(finalPayload.session_id)
      if (finalPayload.trade_decision) {
        const td = finalPayload.trade_decision
        if (td.trade_corridor?.export_country) setExportCountry(td.trade_corridor.export_country)
        if (td.trade_corridor?.import_country) setImportCountry(td.trade_corridor.import_country)
        if (td.trade_corridor?.import_jurisdiction) setImportJurisdiction(td.trade_corridor.import_jurisdiction)
        if (td.product?.hs_code) setHsCode(td.product.hs_code)
      }
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: finalPayload!.answer,
          structured: finalPayload!.trade_decision,
          validation_audit: finalPayload!.validation_audit,
          citations: finalPayload!.rag_citations,
          trace: finalPayload!.decision_trace,
          model_used: finalPayload!.model_used,
        },
      ])
    } catch (err: any) {
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: `AI service error: ${err?.message || 'Could not reach PC2 AI service on port 8100.'}`,
        },
      ])
    } finally {
      setSending(false)
      setStreamStage(null)
    }
  }

  const handleRunDeterministicDirect = async () => {
    setSending(true)
    setStreamStage('Running deterministic PC1 trade decision engine...')
    try {
      const td = await api.tradeDecision({
        bom_id: selectedBomId || undefined,
        importing_country: importCountry,
        import_jurisdiction: importCountry === 'GB' ? importJurisdiction : importCountry,
        exporting_country: exportCountry,
        hs_code: hsCode,
        assessment_date: assessmentDate || undefined,
        freight_cost: freightCost ? Number(freightCost) : undefined,
      })
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: `Deterministic assessment completed: **${td.final_trade_decision}** (Permissibility: ${td.trade_permissibility.status}, FTA: ${td.fta_assessment.qualification_status}).`,
          structured: td,
        },
      ])
    } catch (err: any) {
      setUploadStatus(`Assessment failed: ${err?.message}`)
    } finally {
      setSending(false)
      setStreamStage(null)
    }
  }

  const handleBomUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    const fd = new FormData()
    fd.append('file', file)
    fd.append('product_name', file.name.replace(/\.[^.]+$/, ''))
    fd.append('hs_code', hsCode || '850760')
    fd.append('currency', 'INR')
    try {
      const created = await api.uploadBom(fd)
      setSelectedBomId(created.bom_id)
      setHsCode(created.hs_code)
      await reloadBoms()
      setUploadStatus(`Uploaded BOM "${created.product_name}" (${created.components.length} components).`)
    } catch (err: any) {
      setUploadStatus(`BOM upload error: ${err?.message}`)
    }
  }

  const handlePdfUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    const fd = new FormData()
    fd.append('file', file)
    fd.append('country', importCountry)
    fd.append('document_type', 'LEGAL_UPLOAD')
    try {
      const res = await aiApi.uploadLegalDocument(fd)
      setUploadStatus(`Indexed legal document "${res.document_id}" (${res.chunks} chunks into Hybrid RAG).`)
    } catch (err: any) {
      setUploadStatus(`Legal PDF upload error: ${err?.message}`)
    }
  }

  const downloadJsonReport = () => {
    if (!activeAssessment) return
    const blob = new Blob([JSON.stringify(activeAssessment, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `tarrifiq_decision_${activeAssessment.assessment_id.slice(0, 10)}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/[0.08] pb-5">
        <div>
          <div className="font-mono text-[11px] uppercase tracking-[0.14em] text-zinc-500">
            01 // Conversational Trade Decision Workbench
          </div>
          <h1 className="font-display text-3xl font-bold hero-gradient-text mt-1">
            AI Trade Decision Copilot
          </h1>
          <p className="text-sm text-zinc-400 mt-1">
            Local Ollama ({aiHealth?.ollama?.chat_model || 'Qwen'}) · Hybrid RAG ({aiHealth?.vector_store?.chunks_indexed ?? '—'} chunks) · Knowledge Graph · Deterministic Engine
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1.5 text-xs text-zinc-300 bg-[#0e1014] border border-white/[0.08] rounded px-2.5 py-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={lockFiltersToChat}
              onChange={(e) => setLockFiltersToChat(e.target.checked)}
              className="rounded border-zinc-600 bg-zinc-900 text-emerald-500"
            />
            <span>Lock filters</span>
          </label>
          <input ref={bomUploadRef} type="file" accept=".csv,.xlsx,.xls" className="hidden" onChange={handleBomUpload} />
          <input ref={pdfUploadRef} type="file" accept=".pdf,.html,.txt" className="hidden" onChange={handlePdfUpload} />
          <button
            onClick={() => bomUploadRef.current?.click()}
            className="px-3 py-1.5 rounded bg-[#0e1014] hover:bg-white/[0.06] border border-white/[0.08] text-xs text-zinc-200 flex items-center gap-1.5 transition-colors"
          >
            <Upload className="w-3.5 h-3.5 text-zinc-400" /> Upload BOM
          </button>
          <button
            onClick={() => pdfUploadRef.current?.click()}
            className="px-3 py-1.5 rounded bg-[#0e1014] hover:bg-white/[0.06] border border-white/[0.08] text-xs text-zinc-200 flex items-center gap-1.5 transition-colors"
          >
            <FileText className="w-3.5 h-3.5 text-zinc-400" /> Index Legal PDF
          </button>
        </div>
      </div>

      {uploadStatus && (
        <div className="rounded border border-emerald-500/30 bg-emerald-500/10 px-4 py-2 font-mono text-xs text-emerald-300 flex items-center justify-between">
          <span>{uploadStatus}</span>
          <button onClick={() => setUploadStatus(null)} className="text-emerald-400 hover:underline">Dismiss</button>
        </div>
      )}

      {/* Context Controls */}
      <div className="studio-panel p-4 grid grid-cols-2 md:grid-cols-6 gap-3.5">
        <div>
          <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-400 mb-1.5">Export Country</label>
          <select
            value={exportCountry}
            onChange={(e) => setExportCountry(e.target.value)}
            className="w-full bg-[#0d1017] border border-white/[0.11] rounded-lg px-2.5 py-2 text-xs text-zinc-100 focus:outline-none focus:border-emerald-500/60"
          >
            <option value="IN">India (IN)</option>
            <option value="CN">China (CN)</option>
            <option value="GB">United Kingdom (GB)</option>
            <option value="US">United States (US)</option>
          </select>
        </div>
        <div>
          <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-400 mb-1.5">Import Country</label>
          <select
            value={importCountry}
            onChange={(e) => {
              setImportCountry(e.target.value)
              setImportJurisdiction(e.target.value)
            }}
            className="w-full bg-[#0d1017] border border-white/[0.11] rounded-lg px-2.5 py-2 text-xs text-zinc-100 focus:outline-none focus:border-emerald-500/60"
          >
            <option value="GB">United Kingdom (GB)</option>
            <option value="IN">India (IN)</option>
            <option value="US">United States (US)</option>
            <option value="CN">China (CN)</option>
          </select>
        </div>
        {importCountry === 'GB' && (
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-400 mb-1.5">UK Territory</label>
            <select
              value={importJurisdiction}
              onChange={(e) => setImportJurisdiction(e.target.value)}
              className="w-full bg-[#0d1017] border border-white/[0.11] rounded-lg px-2.5 py-2 text-xs text-zinc-100 focus:outline-none focus:border-emerald-500/60"
            >
              <option value="GB">Great Britain (GB)</option>
              <option value="XI">Northern Ireland (XI)</option>
            </select>
          </div>
        )}
        <div>
          <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-400 mb-1.5">HS Code</label>
          <input
            value={hsCode}
            onChange={(e) => setHsCode(e.target.value)}
            placeholder="850760"
            className="w-full bg-[#0d1017] border border-white/[0.11] rounded-lg px-2.5 py-2 text-xs font-mono text-emerald-300 focus:outline-none focus:border-emerald-500/60"
          />
        </div>
        <div>
          <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-400 mb-1.5">Product BOM</label>
          <select
            value={selectedBomId}
            onChange={(e) => {
              setSelectedBomId(e.target.value)
              const found = boms?.find((b) => b.bom_id === e.target.value)
              if (found) setHsCode(found.hs_code)
            }}
            className="w-full bg-[#0d1017] border border-white/[0.11] rounded-lg px-2.5 py-2 text-xs text-zinc-100 focus:outline-none focus:border-emerald-500/60"
          >
            <option value="">Auto-resolve from query</option>
            {(boms || [])
              .slice()
              .sort((a, b) => {
                const aScore = (a.product_name.includes('[Sample CSV]') ? 2 : 0) + (a.ex_works_price ? 1 : 0)
                const bScore = (b.product_name.includes('[Sample CSV]') ? 2 : 0) + (b.ex_works_price ? 1 : 0)
                return bScore - aScore
              })
              .slice(0, 50)
              .map((b) => (
              <option key={b.bom_id} value={b.bom_id}>
                {b.product_name.slice(0, 38)} ({b.hs_code})
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-400 mb-1.5">Assessment Date</label>
          <div className="flex gap-1.5">
            <input
              type="date"
              value={assessmentDate}
              onChange={(e) => setAssessmentDate(e.target.value)}
              className="w-full min-w-0 bg-[#0d1017] border border-white/[0.11] rounded-lg px-2 py-2 text-xs text-zinc-100 focus:outline-none focus:border-emerald-500/60"
            />
            <button
              onClick={handleRunDeterministicDirect}
              title="Run deterministic assessment without LLM"
              className="px-3.5 py-2 rounded-lg bg-gradient-to-r from-emerald-400 to-cyan-400 hover:from-emerald-300 hover:to-cyan-300 text-xs font-bold text-slate-950 shrink-0 shadow-[0_0_20px_-4px_rgba(34,211,238,0.5)] transition-all"
            >
              Run
            </button>
          </div>
        </div>
      </div>

      {/* Main Split: Left Chat + Right Decision Dashboard */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Chat Panel */}
        <div className="lg:col-span-5 rounded-lg bg-[#0c0e12] border border-white/[0.08] flex flex-col h-[700px] overflow-hidden">
          <div className="px-4 py-3 border-b border-white/[0.08] bg-[#0e1015] flex items-center justify-between">
            <div className="flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.1em] text-zinc-200">
              <Terminal className="w-3.5 h-3.5 text-emerald-400" />
              <span>Copilot Console</span>
            </div>
            {sessionId && (
              <button
                onClick={() => {
                  setSessionId(undefined)
                  setMessages([])
                }}
                className="font-mono text-[10px] uppercase text-zinc-400 hover:text-zinc-100"
              >
                Reset
              </button>
            )}
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {messages.length === 0 && (
              <div className="space-y-3">
                <p className="text-xs text-zinc-400">
                  Query bilateral trade permissibility, Rules of Origin qualification, customs duties, or lawful sourcing alternatives:
                </p>
                <div className="space-y-2">
                  {SUGGESTED_QUESTIONS.map((q) => (
                    <button
                      key={q}
                      onClick={() => void handleSend(q)}
                      className="w-full text-left text-xs p-3 rounded bg-[#111318] hover:bg-white/[0.05] border border-white/[0.08] text-zinc-300 transition-colors"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {messages.map((m, idx) => (
              <div
                key={idx}
                className={`rounded-md p-3.5 text-xs leading-relaxed ${
                  m.role === 'user'
                    ? 'bg-[#141820] border border-white/[0.12] text-zinc-100 ml-6'
                    : 'bg-[#090a0d] border border-white/[0.08] text-zinc-200 mr-4'
                }`}
              >
                <div className="flex items-center justify-between font-mono text-[10px] uppercase tracking-wider text-zinc-500 mb-1.5">
                  <span>{m.role === 'user' ? 'User Prompt' : `TarrifIQ · ${m.model_used || 'Qwen'}`}</span>
                  {m.structured && <StatusBadge value={m.structured.final_trade_decision} />}
                </div>
                {m.validation_audit && (
                  <div
                    className={`mb-2.5 rounded-md px-3 py-2 font-mono text-[11px] font-bold tracking-wide border shadow-sm ${
                      m.validation_audit.trade_possible === true || m.validation_audit.is_trade_valid === true
                        ? 'bg-emerald-500/20 border-emerald-400/60 text-emerald-200'
                        : m.validation_audit.trade_possible === false || m.validation_audit.is_trade_valid === false
                        ? 'bg-rose-500/20 border-rose-400/60 text-rose-200'
                        : 'bg-amber-500/20 border-amber-400/60 text-amber-200'
                    }`}
                  >
                    <div>{m.validation_audit.label}</div>
                    <div className="font-sans font-normal text-[11px] opacity-90 mt-0.5">
                      {m.validation_audit.summary}
                    </div>
                  </div>
                )}
                {m.role === 'assistant' ? (
                  <MarkdownBlock content={m.content} />
                ) : (
                  <div className="whitespace-pre-wrap">{m.content}</div>
                )}
              </div>
            ))}

            {sending && (
              <div className="rounded bg-[#111318] border border-emerald-500/30 p-3 font-mono text-[11px] text-emerald-300 flex items-center gap-2">
                <RefreshCw className="w-3.5 h-3.5 animate-spin shrink-0" />
                <span>{streamStage || 'Running pipeline...'}</span>
              </div>
            )}
          </div>

          <div className="p-3 border-t border-white/[0.08] bg-[#0e1015] flex items-end gap-2">
            <textarea
              value={input}
              rows={2}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  void handleSend()
                }
              }}
              placeholder="Ask a question or paste BOM rows (Enter to send, Shift+Enter for new line)..."
              className="flex-1 bg-[#07080a] border border-white/[0.1] rounded px-3 py-2 text-xs text-zinc-100 focus:outline-none focus:border-emerald-500/60 resize-none"
            />
            <button
              onClick={() => void handleSend()}
              disabled={sending || !input.trim()}
              className="px-3.5 py-2.5 rounded bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-zinc-950 text-xs font-semibold flex items-center gap-1.5 transition-colors shrink-0"
            >
              <Send className="w-3.5 h-3.5" /> Ask
            </button>
          </div>
        </div>

        {/* Right Structured Trade Decision Dashboard */}
        <div className="lg:col-span-7 space-y-4">
          {!activeAssessment ? (
            <div className="studio-panel p-8 h-[700px] flex flex-col justify-between relative overflow-hidden">
              <div className="absolute -top-24 -right-24 w-72 h-72 rounded-full bg-emerald-500/[0.08] blur-3xl pointer-events-none" />
              <div className="space-y-2 relative">
                <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/25 font-mono text-[10px] uppercase tracking-[0.14em] text-emerald-300">
                  <Scale className="w-3 h-3" /> Decision &amp; Graph Workbench
                </div>
                <h2 className="font-display text-2xl font-bold text-white">
                  Instant Corridor Intelligence Launchpad
                </h2>
                <p className="text-xs text-zinc-400 max-w-xl leading-relaxed">
                  Click any verified scenario below—or click <strong className="text-zinc-200">Run</strong> above—to inspect Permissibility, FTA Rules of Origin, MFN vs. Preferential Duties, SciPy MILP Sourcing, and live Multi-Hop Knowledge Graph paths.
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 my-auto">
                {[
                  {
                    badge: 'IN → GB · UK-INDIA CETA',
                    title: 'EV Battery (Indian Mfg + Chinese Cells)',
                    desc: 'Checks CTH vs QVC 40%, BIS/UN 38.3/UKCA licences & MILP sourcing fix.',
                    prompt: SUGGESTED_QUESTIONS[0],
                    tone: 'border-emerald-500/30 hover:border-emerald-400/60',
                  },
                  {
                    badge: 'CN → IN · APTA + BIS CRS',
                    title: 'Import Chinese Electronics into India',
                    desc: 'Checks APTA 55% MaxNOM, BCD+SWS+IGST cascading taxes & SAMR/BIS controls.',
                    prompt: SUGGESTED_QUESTIONS[1],
                    tone: 'border-sky-500/30 hover:border-sky-400/60',
                  },
                  {
                    badge: 'CN → US · SEC 301 + UFLPA',
                    title: 'Solar PV Modules China → United States',
                    desc: 'Screens UFLPA forced-labor presumptions, Section 301 surcharges & CBP rulings.',
                    prompt: SUGGESTED_QUESTIONS[2],
                    tone: 'border-amber-500/30 hover:border-amber-400/60',
                  },
                  {
                    badge: 'DIRECT DETERMINISTIC AUDIT',
                    title: 'Run Current Context Filters Immediately',
                    desc: `Evaluates ${exportCountry} → ${importCountry} (${hsCode || '850760'}) directly via PC1 without waiting.`,
                    prompt: '__DIRECT__',
                    tone: 'border-white/[0.14] hover:border-white/[0.35]',
                  },
                ].map((card) => (
                  <button
                    key={card.title}
                    onClick={() => (card.prompt === '__DIRECT__' ? void handleRunDeterministicDirect() : void handleSend(card.prompt))}
                    className={`text-left rounded-xl bg-[#0d1017] hover:bg-[#131823] border ${card.tone} p-4 space-y-2 transition-all group`}
                  >
                    <div className="font-mono text-[10px] uppercase tracking-wider text-emerald-300">{card.badge}</div>
                    <div className="font-display text-sm font-semibold text-white group-hover:text-emerald-200 transition-colors">
                      {card.title}
                    </div>
                    <p className="text-[11px] text-zinc-400 leading-relaxed">{card.desc}</p>
                  </button>
                ))}
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-4 border-t border-white/[0.08] font-mono text-[10px] text-zinc-400">
                <div className="rounded bg-[#0d1017] border border-white/[0.07] px-3 py-2">
                  <div className="text-emerald-400 font-semibold">01 · Hybrid RAG</div>
                  <div className="mt-0.5 text-zinc-500">FAISS + BM25 + RRF</div>
                </div>
                <div className="rounded bg-[#0d1017] border border-white/[0.07] px-3 py-2">
                  <div className="text-sky-400 font-semibold">02 · SHACL KG</div>
                  <div className="mt-0.5 text-zinc-500">27 Classes · Multi-hop</div>
                </div>
                <div className="rounded bg-[#0d1017] border border-white/[0.07] px-3 py-2">
                  <div className="text-amber-400 font-semibold">03 · Decimal Math</div>
                  <div className="mt-0.5 text-zinc-500">MFN · CETA · MILP</div>
                </div>
                <div className="rounded bg-[#0d1017] border border-white/[0.07] px-3 py-2">
                  <div className="text-violet-400 font-semibold">04 · Local Ollama</div>
                  <div className="mt-0.5 text-zinc-500">100% Zero Cloud</div>
                </div>
              </div>
            </div>
          ) : (
            <div className="rounded-lg bg-[#0c0e12] border border-white/[0.08] p-5 space-y-4 min-h-[700px]">
              {/* Top Decision Banner */}
              <div
                className={`rounded-lg border p-4 flex flex-wrap items-center justify-between gap-3 ${
                  DECISION_BANNER[activeAssessment.final_trade_decision] || 'border-white/10 bg-[#111318]'
                }`}
              >
                <div>
                  <div className="flex flex-wrap items-center gap-2 mb-1">
                    <span
                      className={`inline-flex items-center px-2 py-0.5 rounded font-mono text-[10px] font-bold uppercase tracking-wider border ${
                        activeAssessment.final_trade_decision === 'TRADE_PROHIBITED'
                          ? 'bg-rose-500/25 border-rose-400/60 text-rose-100'
                          : activeAssessment.final_trade_decision === 'TRADE_STATUS_UNDETERMINED' ||
                            activeAssessment.final_trade_decision === 'REQUIRES_HUMAN_REVIEW'
                          ? 'bg-amber-500/25 border-amber-400/60 text-amber-100'
                          : 'bg-emerald-500/25 border-emerald-400/60 text-emerald-100'
                      }`}
                    >
                      {activeAssessment.final_trade_decision === 'TRADE_PROHIBITED'
                        ? 'TRADE POSSIBLE: NO'
                        : activeAssessment.final_trade_decision === 'TRADE_STATUS_UNDETERMINED' ||
                          activeAssessment.final_trade_decision === 'REQUIRES_HUMAN_REVIEW'
                        ? 'TRADE POSSIBLE: UNDETERMINED'
                        : activeAssessment.final_trade_decision === 'TRADE_CONDITIONAL_ON_AUTHORIZATION'
                        ? 'TRADE POSSIBLE: YES (WITH REQUIRED LICENCES)'
                        : 'TRADE POSSIBLE: YES'}
                    </span>
                    <span className="font-mono text-[11px] opacity-80">
                      {activeAssessment.trade_corridor.export_country} →{' '}
                      {activeAssessment.trade_corridor.import_country} ({activeAssessment.trade_corridor.import_jurisdiction || 'Default'}) · HS{' '}
                      {activeAssessment.product.hs_code}
                    </span>
                  </div>
                  <div className="font-display text-lg font-semibold mt-0.5">
                    {activeAssessment.final_trade_decision.replace(/_/g, ' ')}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <a
                    href={api.downloadAssessmentPdfUrl(activeAssessment.assessment_id)}
                    target="_blank"
                    rel="noreferrer"
                    className="px-2.5 py-1.5 rounded-lg bg-slate-950/60 hover:bg-slate-950 border border-white/15 text-xs flex items-center gap-1"
                  >
                    <Download className="w-3.5 h-3.5" /> PDF
                  </a>
                  <button
                    onClick={downloadJsonReport}
                    className="px-2.5 py-1.5 rounded-lg bg-slate-950/60 hover:bg-slate-950 border border-white/15 text-xs flex items-center gap-1"
                  >
                    <Download className="w-3.5 h-3.5" /> JSON
                  </button>
                </div>
              </div>

              {/* Separate Permissibility vs FTA Eligibility Cards */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="rounded-lg bg-slate-900/90 border border-slate-800 p-3.5 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] uppercase text-slate-400 flex items-center gap-1">
                      <ShieldAlert className="w-3.5 h-3.5 text-amber-400" /> Trade Permissibility
                    </span>
                    <StatusBadge value={activeAssessment.trade_permissibility.status} />
                  </div>
                  <p className="text-xs text-slate-300">{activeAssessment.trade_permissibility.reason}</p>
                </div>
                <div className="rounded-lg bg-slate-900/90 border border-slate-800 p-3.5 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] uppercase text-slate-400 flex items-center gap-1">
                      <ShieldCheck className="w-3.5 h-3.5 text-teal-400" /> FTA Eligibility
                    </span>
                    <StatusBadge value={activeAssessment.fta_assessment.qualification_status} />
                  </div>
                  <p className="text-xs text-slate-300">
                    {activeAssessment.fta_assessment.agreement || 'No applicable FTA'} ·{' '}
                    {activeAssessment.fta_assessment.rule_summary || activeAssessment.fta_assessment.explanation}
                  </p>
                </div>
              </div>

              {/* Tabs */}
              <div className="flex flex-wrap gap-1.5 border-b border-white/[0.08] pb-2.5">
                {[
                  { id: 'overview', label: '01 Duty & Landed Cost' },
                  { id: 'qualification', label: '02 Rules & Sourcing' },
                  { id: 'graph', label: `03 Knowledge Graph (${activeAssessment.knowledge_graph_paths.length})` },
                  { id: 'evidence', label: `04 Evidence (${activeAssessment.legal_evidence.length})` },
                ].map((t) => (
                  <button
                    key={t.id}
                    onClick={() => setActiveTab(t.id as any)}
                    className={`px-3 py-1.5 rounded font-mono text-[11px] transition-colors ${
                      activeTab === t.id
                        ? 'bg-zinc-100 text-zinc-950 font-semibold'
                        : 'text-zinc-400 hover:text-zinc-100 bg-[#111318] border border-white/[0.07]'
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>

              {activeTab === 'overview' && (
                <div className="space-y-4">
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                    <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3">
                      <div className="text-[11px] text-slate-400">Standard MFN Duty</div>
                      <div className="text-sm font-mono font-semibold text-slate-100 mt-1">
                        {activeAssessment.duty_assessment.mfn_rate_text || 'Unavailable'}
                      </div>
                      <div className="text-[11px] text-slate-400">
                        {activeAssessment.duty_assessment.standard_duty != null
                          ? `${activeAssessment.duty_assessment.standard_duty} ${activeAssessment.duty_assessment.currency}`
                          : '—'}
                      </div>
                    </div>
                    <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3">
                      <div className="text-[11px] text-slate-400">Preferential Duty</div>
                      <div className="text-sm font-mono font-semibold text-teal-300 mt-1">
                        {activeAssessment.duty_assessment.preferential_rate_text || 'N/A'}
                      </div>
                      <div className="text-[11px] text-slate-400">
                        {activeAssessment.duty_assessment.preferential_duty != null
                          ? `${activeAssessment.duty_assessment.preferential_duty} ${activeAssessment.duty_assessment.currency}`
                          : '—'}
                      </div>
                    </div>
                    <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3">
                      <div className="text-[11px] text-slate-400">FTA Savings</div>
                      <div className="text-sm font-mono font-semibold text-cyan-300 mt-1">
                        {activeAssessment.duty_assessment.estimated_savings != null
                          ? `${activeAssessment.duty_assessment.estimated_savings} ${activeAssessment.duty_assessment.currency}`
                          : 'N/A'}
                      </div>
                    </div>
                    <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3">
                      <div className="text-[11px] text-slate-400">Est. Landed Cost</div>
                      <div className="text-sm font-mono font-semibold text-slate-100 mt-1">
                        {activeAssessment.duty_assessment.estimated_landed_cost != null
                          ? `${activeAssessment.duty_assessment.estimated_landed_cost} ${activeAssessment.duty_assessment.currency}`
                          : 'Unavailable'}
                      </div>
                    </div>
                  </div>

                  {activeAssessment.duty_assessment.additional_duties.length > 0 && (
                    <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3 space-y-1.5">
                      <div className="text-xs font-medium text-slate-200">Additional Duties & Import Taxes</div>
                      {activeAssessment.duty_assessment.additional_duties.map((ad, i) => (
                        <div key={i} className="flex justify-between text-xs text-slate-300">
                          <span>{ad.name}</span>
                          <span className="font-mono">{ad.rate_text} {ad.amount != null ? `(${ad.amount} ${ad.currency})` : ''}</span>
                        </div>
                      ))}
                    </div>
                  )}

                  {activeAssessment.trade_permissibility.required_licences.length > 0 && (
                    <div className="rounded-lg bg-amber-500/10 border border-amber-500/30 p-3 space-y-1">
                      <div className="text-xs font-medium text-amber-200">Required Licences & Registrations</div>
                      {activeAssessment.trade_permissibility.required_licences.map((l, i) => (
                        <div key={i} className="text-xs text-amber-100/90">
                          • {l.licence} ({l.country} — {l.authority})
                        </div>
                      ))}
                    </div>
                  )}

                  {activeAssessment.required_documents.length > 0 && (
                    <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3 space-y-1">
                      <div className="text-xs font-medium text-slate-200">Required Customs Documents</div>
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {activeAssessment.required_documents.map((d, i) => (
                          <span key={i} className="px-2 py-1 rounded bg-slate-800 text-[11px] text-slate-300">
                            {d.document} ({d.country})
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {activeTab === 'qualification' && (
                <div className="space-y-4">
                  <div className="grid grid-cols-3 gap-3">
                    <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3">
                      <div className="text-[11px] text-slate-400">Required QVC / RVC</div>
                      <div className="text-base font-mono text-slate-100 mt-1">
                        {activeAssessment.fta_assessment.required_qvc_percent != null
                          ? `${activeAssessment.fta_assessment.required_qvc_percent}%`
                          : 'N/A'}
                      </div>
                    </div>
                    <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3">
                      <div className="text-[11px] text-slate-400">Calculated QVC / RVC</div>
                      <div className="text-base font-mono text-cyan-300 mt-1">
                        {activeAssessment.fta_assessment.calculated_qvc_percent != null
                          ? `${activeAssessment.fta_assessment.calculated_qvc_percent}%`
                          : 'N/A'}
                      </div>
                    </div>
                    <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3">
                      <div className="text-[11px] text-slate-400">Tariff Shift</div>
                      <div className="mt-1">
                        <StatusBadge value={activeAssessment.fta_assessment.tariff_shift_status} />
                      </div>
                    </div>
                  </div>

                  {activeAssessment.missing_information.length > 0 && (
                    <div className="rounded-lg bg-amber-500/10 border border-amber-500/30 p-3 text-xs text-amber-200 space-y-1">
                      <div className="font-medium">Missing Information / Limitations</div>
                      {activeAssessment.missing_information.map((m, i) => (
                        <div key={i}>• {m}</div>
                      ))}
                    </div>
                  )}

                  <div className="space-y-2">
                    <div className="text-xs font-medium text-slate-200 flex items-center gap-1.5">
                      <GitBranch className="w-3.5 h-3.5 text-teal-400" />
                      Lawful Alternative Sourcing Scenarios (MILP + Deterministic Re-Evaluation)
                    </div>
                    {activeAssessment.alternative_scenarios.length === 0 ? (
                      <div className="text-xs text-slate-400 bg-slate-900/60 border border-slate-800 rounded-lg p-3">
                        No alternative sourcing optimization required (product either already qualifies, lacks an FTA, or has missing BOM values).
                      </div>
                    ) : (
                      activeAssessment.alternative_scenarios.map((sc, idx) => (
                        <div key={idx} className="rounded-lg bg-slate-900/80 border border-slate-800 p-3 space-y-1">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-xs font-medium text-slate-100">{sc.title}</span>
                            <StatusBadge value={sc.recalculated_outcome || 'UNKNOWN'} />
                          </div>
                          <div className="text-xs text-slate-400">{sc.rationale}</div>
                          <div className="text-[11px] font-mono text-cyan-300">
                            Recalculated RVC: {sc.recalculated_rvc_pct ?? 'N/A'}% · Value shifted: {sc.value_shifted} {sc.currency}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}

              {activeTab === 'graph' && (
                <KnowledgeGraphDiagram
                  nodes={activeAssessment.knowledge_graph_subgraph?.nodes || []}
                  edges={activeAssessment.knowledge_graph_subgraph?.edges || []}
                  paths={activeAssessment.knowledge_graph_paths || []}
                  backend={activeAssessment.knowledge_graph_subgraph?.backend || 'embedded_fallback'}
                  title={`Trade Subgraph (${activeAssessment.trade_corridor.export_country} → ${activeAssessment.trade_corridor.import_country} · HS ${activeAssessment.product.hs_code})`}
                  heightPx={400}
                />
              )}

              {activeTab === 'evidence' && (
                <div className="space-y-3 max-h-[420px] overflow-y-auto">
                  {activeAssessment.legal_evidence.map((ev, i) => (
                    <div key={i} className="rounded-lg bg-slate-900/70 border border-slate-800 p-3 text-xs space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="font-medium text-slate-200">{ev.source_document || ev.title || ev.rule_id}</span>
                        {ev.verification_status && <StatusBadge value={ev.verification_status} />}
                      </div>
                      {ev.article_reference && <div className="text-slate-400">{ev.article_reference} {ev.page_number ? `· p.${ev.page_number}` : ''}</div>}
                      {ev.source_url && (
                        <a href={ev.source_url} target="_blank" rel="noreferrer" className="text-cyan-400 hover:underline inline-flex items-center gap-1">
                          {ev.source_url} <ExternalLink className="w-3 h-3" />
                        </a>
                      )}
                    </div>
                  ))}

                  {latestAssistant?.trace && latestAssistant.trace.length > 0 && (
                    <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3 space-y-1">
                      <div className="text-xs font-medium text-slate-200">13-Stage LangGraph Execution Trace</div>
                      {latestAssistant.trace.map((st, i) => (
                        <div key={i} className="flex justify-between text-[11px] font-mono text-slate-400">
                          <span>{st.node}: {st.detail}</span>
                          <span>{st.ms} ms</span>
                        </div>
                      ))}
                    </div>
                  )}

                  {activeAssessment.assessment_limitations.length > 0 && (
                    <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3 text-xs text-slate-400 space-y-1">
                      <div className="font-medium text-slate-300">Assessment Limitations & Coverage Gaps</div>
                      {activeAssessment.assessment_limitations.map((l, i) => (
                        <div key={i}>• {l}</div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
