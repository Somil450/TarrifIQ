import React, { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  Bot,
  Send,
  Upload,
  FileText,
  Download,
  ShieldAlert,
  ShieldCheck,
  Scale,
  Share2,
  Sparkles,
  RefreshCw,
  GitBranch,
  ExternalLink,
} from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { aiApi, api } from '../services/api'
import { StatusBadge } from '../components/common/StatusBadge'
import { MarkdownBlock } from '../components/common/MarkdownBlock'
import type { AIChatResponse, StructuredTradeAssessment } from '../types'

interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
  structured?: StructuredTradeAssessment | null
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

const NODE_COLORS: Record<string, string> = {
  Product: '#06b6d4',
  BOM: '#0ea5e9',
  Component: '#f59e0b',
  Country: '#3b82f6',
  HSCode: '#14b8a6',
  TradeAgreement: '#10b981',
  RulesOfOrigin: '#f43f5e',
  TradeRestriction: '#fb923c',
  ProhibitedProduct: '#ef4444',
  ImportLicence: '#eab308',
  ExportLicence: '#eab308',
  TariffRate: '#38bdf8',
  LegalDocument: '#64748b',
  AdditionalDuty: '#a855f7',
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

  // Layout subgraph SVG coordinates
  const graphLayout = useMemo(() => {
    const nodes = activeAssessment?.knowledge_graph_subgraph?.nodes.slice(0, 40) || []
    const edges = activeAssessment?.knowledge_graph_subgraph?.edges || []
    const width = 760
    const height = 340
    const coords: Record<string, { x: number; y: number }> = {}
    const groups: Record<string, typeof nodes> = {}
    nodes.forEach((n) => {
      groups[n.label] = groups[n.label] || []
      groups[n.label].push(n)
    })
    const labels = Object.keys(groups)
    labels.forEach((lbl, gIdx) => {
      const list = groups[lbl]
      const x = 70 + ((gIdx % 5) / 4) * (width - 140)
      list.forEach((n, idx) => {
        const yBase = gIdx >= 5 ? height * 0.65 : height * 0.3
        const yOffset = (idx - (list.length - 1) / 2) * 34
        coords[n.id] = { x: Math.max(40, Math.min(width - 40, x)), y: Math.max(30, Math.min(height - 30, yBase + yOffset)) }
      })
    })
    const visibleIds = new Set(nodes.map((n) => n.id))
    const visibleEdges = edges.filter((e) => visibleIds.has(e.source) && visibleIds.has(e.target))
    return { nodes, edges: visibleEdges, coords, width, height }
  }, [activeAssessment])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-100 tracking-tight flex items-center gap-2.5">
            <Sparkles className="w-6 h-6 text-cyan-400" />
            AI Trade Decision Copilot
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Local Ollama ({aiHealth?.ollama?.chat_model || 'Qwen'}) + Hybrid RAG ({aiHealth?.vector_store?.chunks_indexed ?? '—'} chunks) + Knowledge Graph + Deterministic Compliance Engine
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1.5 text-xs text-slate-300 bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={lockFiltersToChat}
              onChange={(e) => setLockFiltersToChat(e.target.checked)}
              className="rounded border-slate-600 bg-slate-800 text-cyan-500"
            />
            <span>Lock filters to chat</span>
          </label>
          <input ref={bomUploadRef} type="file" accept=".csv,.xlsx,.xls" className="hidden" onChange={handleBomUpload} />
          <input ref={pdfUploadRef} type="file" accept=".pdf,.html,.txt" className="hidden" onChange={handlePdfUpload} />
          <button
            onClick={() => bomUploadRef.current?.click()}
            className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200 flex items-center gap-1.5"
          >
            <Upload className="w-3.5 h-3.5 text-cyan-400" /> Upload BOM (CSV/XLSX)
          </button>
          <button
            onClick={() => pdfUploadRef.current?.click()}
            className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200 flex items-center gap-1.5"
          >
            <FileText className="w-3.5 h-3.5 text-teal-400" /> Index Legal PDF
          </button>
        </div>
      </div>

      {uploadStatus && (
        <div className="rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-4 py-2 text-xs text-cyan-200 flex items-center justify-between">
          <span>{uploadStatus}</span>
          <button onClick={() => setUploadStatus(null)} className="text-cyan-400 hover:underline">Dismiss</button>
        </div>
      )}

      {/* Context Controls */}
      <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-4 grid grid-cols-2 md:grid-cols-6 gap-3">
        <div>
          <label className="block text-[11px] uppercase text-slate-400 mb-1">Export Country</label>
          <select
            value={exportCountry}
            onChange={(e) => setExportCountry(e.target.value)}
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100"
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
            onChange={(e) => {
              setImportCountry(e.target.value)
              setImportJurisdiction(e.target.value)
            }}
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100"
          >
            <option value="GB">United Kingdom (GB)</option>
            <option value="IN">India (IN)</option>
            <option value="US">United States (US)</option>
            <option value="CN">China (CN)</option>
          </select>
        </div>
        {importCountry === 'GB' && (
          <div>
            <label className="block text-[11px] uppercase text-slate-400 mb-1">UK Territory</label>
            <select
              value={importJurisdiction}
              onChange={(e) => setImportJurisdiction(e.target.value)}
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100"
            >
              <option value="GB">Great Britain (GB)</option>
              <option value="XI">Northern Ireland (XI)</option>
            </select>
          </div>
        )}
        <div>
          <label className="block text-[11px] uppercase text-slate-400 mb-1">HS Code</label>
          <input
            value={hsCode}
            onChange={(e) => setHsCode(e.target.value)}
            placeholder="850760"
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-100"
          />
        </div>
        <div>
          <label className="block text-[11px] uppercase text-slate-400 mb-1">Product BOM</label>
          <select
            value={selectedBomId}
            onChange={(e) => {
              setSelectedBomId(e.target.value)
              const found = boms?.find((b) => b.bom_id === e.target.value)
              if (found) setHsCode(found.hs_code)
            }}
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100"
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
          <label className="block text-[11px] uppercase text-slate-400 mb-1">Assessment Date</label>
          <div className="flex gap-1.5">
            <input
              type="date"
              value={assessmentDate}
              onChange={(e) => setAssessmentDate(e.target.value)}
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2 py-1.5 text-xs text-slate-100"
            />
            <button
              onClick={handleRunDeterministicDirect}
              title="Run deterministic assessment without LLM"
              className="px-2.5 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-medium text-white shrink-0"
            >
              Run
            </button>
          </div>
        </div>
      </div>

      {/* Main Split: Left Chat + Right Decision Dashboard */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Chat Panel */}
        <div className="lg:col-span-5 rounded-xl bg-[#0f172a] border border-slate-800/90 flex flex-col h-[680px]">
          <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
            <div className="flex items-center gap-2 text-xs font-medium text-slate-200">
              <Bot className="w-4 h-4 text-cyan-400" />
              <span>Trade Copilot Chat</span>
            </div>
            {sessionId && (
              <button
                onClick={() => {
                  setSessionId(undefined)
                  setMessages([])
                }}
                className="text-[11px] text-slate-400 hover:text-slate-200"
              >
                New Session
              </button>
            )}
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {messages.length === 0 && (
              <div className="space-y-3">
                <p className="text-xs text-slate-400">
                  Ask a cross-border trade, customs duty, Rules of Origin, licensing, or sourcing optimization question:
                </p>
                <div className="space-y-2">
                  {SUGGESTED_QUESTIONS.map((q) => (
                    <button
                      key={q}
                      onClick={() => void handleSend(q)}
                      className="w-full text-left text-xs p-2.5 rounded-lg bg-slate-900/90 hover:bg-slate-800 border border-slate-800 text-slate-300 transition-colors"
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
                className={`rounded-xl p-3 text-xs leading-relaxed ${
                  m.role === 'user'
                    ? 'bg-cyan-500/15 border border-cyan-500/30 text-slate-100 ml-6'
                    : 'bg-slate-900/90 border border-slate-800 text-slate-200 mr-4'
                }`}
              >
                <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-slate-400 mb-1.5">
                  <span>{m.role === 'user' ? 'You' : `TarrifIQ AI (${m.model_used || 'Qwen'})`}</span>
                  {m.structured && <StatusBadge value={m.structured.final_trade_decision} />}
                </div>
                {m.role === 'assistant' ? (
                  <MarkdownBlock content={m.content} />
                ) : (
                  <div className="whitespace-pre-wrap">{m.content}</div>
                )}
              </div>
            ))}

            {sending && (
              <div className="rounded-lg bg-slate-900/80 border border-cyan-500/30 p-3 text-xs text-cyan-300 flex items-center gap-2">
                <RefreshCw className="w-3.5 h-3.5 animate-spin shrink-0" />
                <span>{streamStage || 'Processing...'}</span>
              </div>
            )}
          </div>

          <div className="p-3 border-t border-slate-800 flex gap-2">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && void handleSend()}
              placeholder="Ask about export permissibility, FTA eligibility, duties, or sourcing..."
              className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-100 focus:outline-none focus:border-cyan-500"
            />
            <button
              onClick={() => void handleSend()}
              disabled={sending || !input.trim()}
              className="px-3.5 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 text-white text-xs font-medium flex items-center gap-1.5"
            >
              <Send className="w-3.5 h-3.5" /> Ask
            </button>
          </div>
        </div>

        {/* Right Structured Trade Decision Dashboard */}
        <div className="lg:col-span-7 space-y-4">
          {!activeAssessment ? (
            <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-8 text-center space-y-3 h-[680px] flex flex-col items-center justify-center">
              <Scale className="w-10 h-10 text-cyan-400/70" />
              <div className="text-sm font-medium text-slate-200">No Active Trade Assessment Yet</div>
              <p className="text-xs text-slate-400 max-w-md">
                Ask a question in the Trade Copilot chat or click <strong>Run</strong> above to evaluate Trade Permissibility,
                FTA Rules of Origin, Customs Duties, Lawful Alternative Sourcing, and Knowledge Graph Evidence Paths.
              </p>
            </div>
          ) : (
            <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-4 min-h-[680px]">
              {/* Top Decision Banner */}
              <div
                className={`rounded-xl border p-4 flex flex-wrap items-center justify-between gap-3 ${
                  DECISION_BANNER[activeAssessment.final_trade_decision] || 'border-slate-700 bg-slate-900'
                }`}
              >
                <div>
                  <div className="text-[11px] uppercase tracking-wider opacity-80">
                    Final Trade Decision · {activeAssessment.trade_corridor.export_country} →{' '}
                    {activeAssessment.trade_corridor.import_country} ({activeAssessment.trade_corridor.import_jurisdiction || 'Default'}) · HS{' '}
                    {activeAssessment.product.hs_code}
                  </div>
                  <div className="text-lg font-semibold mt-0.5">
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
              <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2">
                {[
                  { id: 'overview', label: 'Duty & Landed Cost' },
                  { id: 'qualification', label: 'Qualification & Alternative Sourcing' },
                  { id: 'graph', label: `Knowledge Graph (${activeAssessment.knowledge_graph_paths.length})` },
                  { id: 'evidence', label: `Evidence & Trace (${activeAssessment.legal_evidence.length})` },
                ].map((t) => (
                  <button
                    key={t.id}
                    onClick={() => setActiveTab(t.id as any)}
                    className={`px-3 py-1.5 rounded-lg text-xs font-medium ${
                      activeTab === t.id
                        ? 'bg-cyan-500/15 text-cyan-300 border border-cyan-500/30'
                        : 'text-slate-400 hover:text-slate-200 bg-slate-900/60 border border-transparent'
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
                <div className="space-y-3">
                  <div className="rounded-lg bg-slate-950 border border-slate-800 p-2 overflow-x-auto">
                    <svg width={graphLayout.width} height={graphLayout.height} className="mx-auto">
                      {graphLayout.edges.map((e, i) => {
                        const s = graphLayout.coords[e.source]
                        const t = graphLayout.coords[e.target]
                        if (!s || !t) return null
                        return (
                          <g key={i}>
                            <line x1={s.x} y1={s.y} x2={t.x} y2={t.y} stroke="#334155" strokeWidth={1.2} />
                          </g>
                        )
                      })}
                      {graphLayout.nodes.map((n) => {
                        const pos = graphLayout.coords[n.id]
                        if (!pos) return null
                        const color = NODE_COLORS[n.label] || '#64748b'
                        const labelTxt = String(n.properties?.name || n.properties?.title || n.properties?.code || n.properties?.iso2 || n.id).slice(0, 18)
                        return (
                          <g key={n.id}>
                            <circle cx={pos.x} cy={pos.y} r={10} fill={color} fillOpacity={0.85} stroke="#0f172a" strokeWidth={2} />
                            <text x={pos.x} y={pos.y + 20} textAnchor="middle" fill="#cbd5e1" fontSize="9">
                              {labelTxt}
                            </text>
                          </g>
                        )
                      })}
                    </svg>
                  </div>
                  <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3 space-y-1 max-h-48 overflow-y-auto">
                    <div className="text-xs font-medium text-slate-200">Multi-Hop Evidence Paths</div>
                    {activeAssessment.knowledge_graph_paths.map((p, i) => (
                      <div key={i} className="text-xs text-slate-300 font-mono">• {p}</div>
                    ))}
                  </div>
                </div>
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
