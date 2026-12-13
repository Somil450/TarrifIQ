import React, { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  ShieldCheck,
  ShieldAlert,
  FileText,
  Download,
  Play,
  ExternalLink,
  AlertTriangle,
  Globe2,
  Upload,
  Terminal,
  Copy,
  Check,
  RefreshCw,
  CheckCircle2,
  XCircle,
  ArrowRight,
} from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { aiApi, api } from '../services/api'
import { COUNTRY_NAMES, StatusBadge, formatTimestamp } from '../components/common/StatusBadge'
import { MarkdownBlock } from '../components/common/MarkdownBlock'
import { KnowledgeGraphDiagram } from '../components/common/KnowledgeGraphDiagram'
import type { AIChatResponse, BOM, ComplianceAnalysis, GraphEdge, GraphNode, StructuredTradeAssessment } from '../types'

function formatOneLineApiSummary(td: StructuredTradeAssessment): {
  text: string
  tone: 'green' | 'amber' | 'rose'
} {
  const exp = td.trade_corridor.export_country
  const jur = td.trade_corridor.import_jurisdiction || td.trade_corridor.import_country
  const hs = td.product.hs_code
  const mfn = td.duty_assessment.mfn_rate_text || 'MFN N/A'
  const pref = td.duty_assessment.preferential_rate_text || 'FTA N/A'
  const landed =
    td.duty_assessment.estimated_landed_cost !== null && td.duty_assessment.estimated_landed_cost !== undefined
      ? `${td.duty_assessment.estimated_landed_cost} ${td.duty_assessment.currency || ''}`.trim()
      : 'Landed Cost Pending'
  const ftaPart = td.fta_assessment.agreement
    ? `${td.fta_assessment.qualification_status.replace(/_/g, ' ')} (${td.fta_assessment.calculated_qvc_percent !== null && td.fta_assessment.calculated_qvc_percent !== undefined ? `${td.fta_assessment.calculated_qvc_percent}% QVC` : td.fta_assessment.rule_summary || 'PSR checked'})`
    : 'No Applicable FTA'
  const kgCount = td.knowledge_graph_subgraph?.nodes?.length ?? td.knowledge_graph_paths.length

  const statusText: Record<string, string> = {
    TRADE_POSSIBLE_WITH_PREFERENTIAL_DUTY: 'TRADE POSSIBLE: YES (Preferential FTA Duty Eligible)',
    TRADE_POSSIBLE_WITH_STANDARD_DUTY: 'TRADE POSSIBLE: YES (Standard MFN Duty · FTA Not Eligible)',
    TRADE_POSSIBLE_WITH_NON_PREFERENTIAL_DUTY: 'TRADE POSSIBLE: YES (Standard MFN Duty)',
    TRADE_CONDITIONAL_ON_AUTHORIZATION: 'TRADE POSSIBLE: YES (Conditional on Required Licences / Conformity)',
    TRADE_PROHIBITED: 'TRADE POSSIBLE: NO (Prohibited Under Verified Regulation)',
    TRADE_STATUS_UNDETERMINED: 'TRADE POSSIBLE: UNDETERMINED (Additional Origin/Tariff Inputs Required)',
    REQUIRES_HUMAN_REVIEW: 'TRADE POSSIBLE: REVIEW NEEDED (Partial Regulatory Coverage)',
  }

  const label = statusText[td.final_trade_decision] || td.final_trade_decision.replace(/_/g, ' ')
  const tone: 'green' | 'amber' | 'rose' =
    td.final_trade_decision === 'TRADE_PROHIBITED'
      ? 'rose'
      : td.final_trade_decision === 'TRADE_STATUS_UNDETERMINED' || td.final_trade_decision === 'REQUIRES_HUMAN_REVIEW'
      ? 'amber'
      : 'green'

  return {
    tone,
    text: `${label} · ${exp} → ${jur} (HS ${hs}) · FTA: ${ftaPart} · MFN: ${mfn} | Pref: ${pref} · Est. Landed: ${landed} · KG: ${kgCount} nodes`,
  }
}

function buildRagValidationPrompt(
  td: StructuredTradeAssessment | null,
  active: ComplianceAnalysis | null,
  supplyCountry: string,
  bomObj?: BOM
): string {
  const exp = td?.trade_corridor.export_country || active?.exporting_country || 'IN'
  const imp = td?.trade_corridor.import_country || active?.importing_country || 'GB'
  const jur = td?.trade_corridor.import_jurisdiction || imp
  const hs = td?.product.hs_code || active?.hs_code || '850760'
  const prod = td?.product.name || active?.product_name || bomObj?.product_name || `HS ${hs}`
  const date = td?.trade_corridor.assessment_date || active?.assessment_date || new Date().toISOString().slice(0, 10)

  const bomOrigins =
    supplyCountry !== 'AUTO'
      ? `${COUNTRY_NAMES[supplyCountry] || supplyCountry} (${supplyCountry}) [supply override]`
      : Array.from(new Set((bomObj?.components || []).map((c) => c.country_of_origin).filter(Boolean))).join(', ') ||
        'Per selected BOM'

  const permStatus = (td?.trade_permissibility.status || 'UNKNOWN').replace(/_/g, ' ')
  const permReason = td?.trade_permissibility.reason || 'Checked against active country regulations'
  const licences =
    td?.trade_permissibility.required_licences?.map((l) => `${l.licence} (${l.authority || l.country})`).join('; ') ||
    'None flagged in checked scope'
  const docs =
    td?.required_documents?.map((d) => `${d.document} (${d.country})`).slice(0, 8).join('; ') ||
    'Commercial Invoice, Packing List, Transport Document'

  const agName = td?.fta_assessment.agreement || active?.agreement_id || 'No applicable FTA (MFN applies)'
  const ftaStatus = (td?.fta_assessment.qualification_status || active?.outcome || 'UNKNOWN').replace(/_/g, ' ')
  const ruleSummary = td?.fta_assessment.rule_summary || active?.rule_summary || 'Standard MFN / applicable schedule'
  const rvcPct = td?.fta_assessment.calculated_qvc_percent ?? active?.rvc_result?.calculated_pct
  const reqPct = td?.fta_assessment.required_qvc_percent ?? active?.rvc_result?.threshold_pct

  const mfn = td?.duty_assessment.mfn_rate_text || active?.tariff_comparison?.mfn_rate_text || 'Not available'
  const pref = td?.duty_assessment.preferential_rate_text || active?.tariff_comparison?.preferential_rate_text || 'N/A'
  const landed =
    td?.duty_assessment.estimated_landed_cost !== null && td?.duty_assessment.estimated_landed_cost !== undefined
      ? `${td.duty_assessment.estimated_landed_cost} ${td.duty_assessment.currency || ''}`.trim()
      : 'Not computed (provide EXW/customs value)'

  const altText =
    td?.alternative_scenarios && td.alternative_scenarios.length > 0
      ? td.alternative_scenarios
          .slice(0, 2)
          .map((s) => `${s.title || s.action}: ${s.projected_outcome || s.summary}`)
          .join(' | ')
      : 'No sourcing change needed or not applicable'

  return [
    `[TARRIFIQ CORRIDOR AUDIT REQUEST]`,
    `Corridor: ${COUNTRY_NAMES[exp] || exp} (${exp}) -> ${COUNTRY_NAMES[imp] || imp} (${jur}) | Date: ${date}`,
    `Product: ${prod} (HS ${hs}) | Component Origins: ${bomOrigins}`,
    ``,
    `[COUNTRY API & BOM FINDINGS]`,
    `• Trade Permissibility: ${permStatus} (${permReason})`,
    `• FTA & Origin Check (${agName}): ${ftaStatus} — Rule: ${ruleSummary}${
      rvcPct !== null && rvcPct !== undefined ? ` (${rvcPct}% calculated vs ${reqPct}% required)` : ''
    }`,
    `• Customs Tariffs & Value: MFN = ${mfn} | Preferential = ${pref} | Est. Landed Cost = ${landed}`,
    `• Required Authorizations: ${licences}`,
    `• Customs Documents: ${docs}`,
    `• Lawful Sourcing Notes: ${altText}`,
    ``,
    `[HYBRID RAG + KNOWLEDGE GRAPH VERIFICATION TASKS]`,
    `1. Verdict: State clearly whether this shipment is VALID, CONDITIONAL ON AUTHORIZATION, or NOT VALID (and explain why with official citations).`,
    `2. Tariff & Rule Audit: Cross-check the exact MFN duty, ${agName} Product-Specific Rule, and ${exp} -> ${jur} restrictions in the legal corpus and Knowledge Graph.`,
    `3. Continuity Plan: Confirm whether standard MFN-duty trade remains legally permitted if FTA origin qualification fails, and list mandatory licences/documents.`,
  ].join('\n')
}

export const ComplianceReport: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()
  const initialId = searchParams.get('analysisId')

  const requestedBomId = searchParams.get('bomId')

  const { data: analyses, reload: reloadAnalyses } = useAsync(() => api.listAnalyses(), [])
  const { data: validatedBoms, reload: reloadValidatedBoms } = useAsync(() => api.listBoms(undefined, true, true), [])
  const { data: allBoms, reload: reloadAllBoms } = useAsync(() => api.listBoms(), [])
  const { data: corridors } = useAsync(() => api.listCorridors(), [])
  const [showReferenceBoms, setShowReferenceBoms] = useState(false)

  const boms = useMemo(() => {
    if (!showReferenceBoms && validatedBoms && validatedBoms.length > 0) return validatedBoms
    return allBoms || []
  }, [showReferenceBoms, validatedBoms, allBoms])

  const reloadBoms = async () => {
    await Promise.all([reloadValidatedBoms(), reloadAllBoms()])
  }

  const [selectedId, setSelectedId] = useState<string>(initialId || '')
  const [active, setActive] = useState<ComplianceAnalysis | null>(null)
  const [tradeDecision, setTradeDecision] = useState<StructuredTradeAssessment | null>(null)

  const [exportingCountry, setExportingCountry] = useState('IN')
  const [supplyCountry, setSupplyCountry] = useState('AUTO')
  const [importingCountry, setImportingCountry] = useState('GB')
  const [importJurisdiction, setImportJurisdiction] = useState('GB')
  const [hsCode, setHsCode] = useState('850760')
  const [selectedBomId, setSelectedBomId] = useState(requestedBomId || '')
  const [userClearedBom, setUserClearedBom] = useState(false)
  const [rvcMethod, setRvcMethod] = useState('')
  const [assessmentDate, setAssessmentDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [running, setRunning] = useState(false)
  const [uploadingBom, setUploadingBom] = useState(false)
  const [uploadMsg, setUploadMsg] = useState<string | null>(null)
  const [errMsg, setErrMsg] = useState<string | null>(null)
  const [showCorridors, setShowCorridors] = useState(false)

  // Prompt-to-RAG validation & Knowledge Graph state
  const [ragPrompt, setRagPrompt] = useState('')
  const [ragValidating, setRagValidating] = useState(false)
  const [ragResult, setRagResult] = useState<AIChatResponse | null>(null)
  const [ragErr, setRagErr] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [kgFallback, setKgFallback] = useState<{ nodes: GraphNode[]; edges: GraphEdge[]; paths: string[]; backend?: string } | null>(null)

  const bomFileRef = useRef<HTMLInputElement>(null)

  const { data: agreements } = useAsync(
    () => api.listAgreements(importingCountry, exportingCountry),
    [importingCountry, exportingCountry]
  )

  const sortedBoms = useMemo(() => {
    return (boms || [])
      .slice()
      .sort((a, b) => {
        const aCosted =
          Boolean(a.ex_works_price || a.fob_value || a.final_product_value) &&
          a.components.length > 0 &&
          a.components.every((c) => c.component_cost !== null && c.component_cost !== undefined && c.origin_status !== 'UNKNOWN')
        const bCosted =
          Boolean(b.ex_works_price || b.fob_value || b.final_product_value) &&
          b.components.length > 0 &&
          b.components.every((c) => c.component_cost !== null && c.component_cost !== undefined && c.origin_status !== 'UNKNOWN')
        return (bCosted ? 1 : 0) - (aCosted ? 1 : 0)
      })
  }, [boms])

  useEffect(() => {
    if (!boms || boms.length === 0) return
    if (requestedBomId) {
      const target = boms.find((b) => b.bom_id === requestedBomId)
      if (target) {
        setSelectedBomId(target.bom_id)
        if (target.hs_code && target.hs_code !== '000000') setHsCode(target.hs_code)
      }
      return
    }
    if (!userClearedBom && !selectedBomId) {
      if (!showReferenceBoms && validatedBoms && validatedBoms.length > 0) {
        const latest = validatedBoms[0]
        setSelectedBomId(latest.bom_id)
        if (latest.hs_code && latest.hs_code !== '000000') setHsCode(latest.hs_code)
        return
      }
      const costedEv =
        sortedBoms.find(
          (b) =>
            b.hs_code === '850760' &&
            !b.product_name.toLowerCase().includes('high imported') &&
            b.components.some((c) => c.component_cost !== null && c.component_cost !== undefined)
        ) ||
        sortedBoms.find(
          (b) => b.hs_code === '850760' && b.components.some((c) => c.component_cost !== null && c.component_cost !== undefined)
        ) ||
        sortedBoms.find((b) => b.components.some((c) => c.component_cost !== null && c.component_cost !== undefined)) ||
        sortedBoms.find((b) => b.hs_code === '850760') ||
        sortedBoms[0]
      setSelectedBomId(costedEv.bom_id)
    }
  }, [boms, sortedBoms, validatedBoms, showReferenceBoms, selectedBomId, requestedBomId, userClearedBom])

  useEffect(() => {
    if (initialId) {
      setSelectedId(initialId)
    }
  }, [initialId])

  useEffect(() => {
    if (!initialId && analyses && analyses.length > 0 && !selectedId) {
      const complete = analyses.find((a) => a.outcome !== 'INSUFFICIENT_DATA')
      setSelectedId((complete || analyses[0]).analysis_id)
    }
  }, [initialId, analyses, selectedId])

  const selectedBomObj = boms?.find((b) => b.bom_id === selectedBomId)
  const requestedUnvalidated = Boolean(
    requestedBomId && validatedBoms && allBoms?.some((b) => b.bom_id === requestedBomId && b.verification_status === 'USER_UPLOADED') &&
      !validatedBoms.some((b) => b.bom_id === requestedBomId)
  )
  const selectedBomMissingInputs =
    selectedBomObj &&
    (selectedBomObj.hs_code === '000000' ||
      !(selectedBomObj.ex_works_price || selectedBomObj.fob_value || selectedBomObj.final_product_value) ||
      selectedBomObj.components.some(
        (c) => c.component_cost === null || c.component_cost === undefined || c.origin_status === 'UNKNOWN'
      ))

  useEffect(() => {
    if (!selectedId) return
    api
      .getAnalysis(selectedId)
      .then((res) => {
        setActive(res)
        if (res.hs_code && res.hs_code !== '000000' && !hsCode) setHsCode(res.hs_code)
        if (res.exporting_country) setExportingCountry(res.exporting_country)
        if (res.importing_country) setImportingCountry(res.importing_country)
        if (res.bom_id && !userClearedBom && !requestedBomId) setSelectedBomId(res.bom_id)
      })
      .catch(() => {})
  }, [selectedId])

  const handleBomSelect = (val: string) => {
    setUserClearedBom(val === '')
    setSelectedBomId(val)
    const found = boms?.find((b) => b.bom_id === val)
    if (found && found.hs_code && found.hs_code !== '000000') {
      setHsCode(found.hs_code)
    }
    if (val && analyses) {
      const matchingAnalysis = analyses.find((a) => a.bom_id === val)
      if (matchingAnalysis) {
        if (initialId) setSearchParams({}, { replace: true })
        setSelectedId(matchingAnalysis.analysis_id)
      }
    }
  }

  const buildSupplyOverrideBom = (): Partial<BOM> | undefined => {
    if (supplyCountry === 'AUTO' || !selectedBomObj) return undefined
    const domestic = exportingCountry.toUpperCase()
    const sup = supplyCountry.toUpperCase()
    return {
      product_name: `${selectedBomObj.product_name} [Supply: ${sup}]`,
      hs_code: hsCode || selectedBomObj.hs_code,
      ex_works_price: selectedBomObj.ex_works_price ?? undefined,
      fob_value: selectedBomObj.fob_value ?? undefined,
      final_product_value: selectedBomObj.final_product_value ?? undefined,
      currency: selectedBomObj.currency,
      verification_status: 'WHATIF_SUPPLY_OVERRIDE',
      components: selectedBomObj.components.map((c) => {
        const wasOriginating = c.country_of_origin?.toUpperCase() === domestic
        const targetOrigin = wasOriginating ? domestic : sup
        return {
          component_name: c.component_name,
          hs_code: c.hs_code,
          supplier_country: targetOrigin,
          country_of_origin: targetOrigin,
          component_cost: c.component_cost,
          currency: c.currency,
          quantity: c.quantity,
          unit: c.unit,
          origin_status: targetOrigin === domestic ? 'ORIGINATING' : 'NON_ORIGINATING',
        }
      }),
    }
  }

  const executeEvaluation = async (overrideBomId?: string, overrideHs?: string) => {
    const activeBomId = overrideBomId ?? selectedBomId
    const activeHs =
      (overrideHs ?? hsCode).trim() ||
      (selectedBomObj?.hs_code && selectedBomObj.hs_code !== '000000' ? selectedBomObj.hs_code : '')
    if (!activeHs) {
      setErrMsg('Please enter a valid Product / HS Code (e.g. 850760) before evaluating FTA compliance.')
      return
    }
    setRunning(true)
    setErrMsg(null)
    setRagResult(null)
    const activeJur = importingCountry === 'GB' ? importJurisdiction : importingCountry
    const overrideBomPayload = overrideBomId ? undefined : buildSupplyOverrideBom()
    try {
      const [compRes, tdRes] = await Promise.all([
        api.analyzeCompliance({
          bom_id: overrideBomPayload ? undefined : activeBomId || undefined,
          bom: overrideBomPayload,
          importing_country: importingCountry,
          exporting_country: exportingCountry,
          hs_code: activeHs,
          agreement_id: agreements && agreements.length > 0 ? agreements[0].agreement_id : undefined,
          rvc_method_override: rvcMethod || undefined,
          assessment_date: assessmentDate || undefined,
        }),
        api.tradeDecision({
          bom_id: overrideBomPayload ? undefined : activeBomId || undefined,
          bom: overrideBomPayload,
          importing_country: importingCountry,
          import_jurisdiction: activeJur,
          exporting_country: exportingCountry,
          hs_code: activeHs,
          assessment_date: assessmentDate || undefined,
        }),
      ])
      if (initialId || requestedBomId) {
        setSearchParams({ analysisId: compRes.analysis_id }, { replace: true })
      }
      await reloadAnalyses()
      setSelectedId(compRes.analysis_id)
      setActive(compRes)
      setTradeDecision(tdRes)
      if (!tdRes.knowledge_graph_subgraph?.nodes?.length) {
        api
          .getCorridorGraph(exportingCountry, importingCountry, activeHs)
          .then((g) => setKgFallback({ nodes: g.nodes, edges: g.edges, paths: g.qualification_paths || [], backend: g.backend }))
          .catch(() => setKgFallback(null))
      } else {
        setKgFallback(null)
      }
      const bomForPrompt = boms?.find((b) => b.bom_id === activeBomId) || selectedBomObj
      setRagPrompt(buildRagValidationPrompt(tdRes, compRes, supplyCountry, bomForPrompt))
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Compliance check failed')
    } finally {
      setRunning(false)
    }
  }

  const handleAnalyze = () => void executeEvaluation()

  const handleBomUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setUploadingBom(true)
    setUploadMsg(null)
    setErrMsg(null)
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('product_name', file.name.replace(/\.[^.]+$/, ''))
      fd.append('hs_code', hsCode || '850760')
      const created = await api.uploadBom(fd)
      await reloadBoms()
      setSelectedBomId(created.bom_id)
      setHsCode(created.hs_code)
      setUploadMsg(`Uploaded BOM: ${created.product_name} (HS ${created.hs_code}) — running live country APIs...`)
      await executeEvaluation(created.bom_id, created.hs_code)
    } catch (err) {
      setErrMsg(`BOM upload failed: ${err instanceof Error ? err.message : String(err)}`)
    } finally {
      setUploadingBom(false)
      e.target.value = ''
    }
  }

  const downloadSampleBomCsv = () => {
    const csvContent = [
      'component_name,hs_code,supplier_country,country_of_origin,component_cost,currency,quantity,unit,manufacturing_process,origin_status,evidence_reference',
      'Lithium-Ion Cells (NMC 21700),850760,CN,CN,40000,INR,100,cells,Cell manufacturing and electrolyte filling,NON_ORIGINATING,Supplier Commercial Invoice CN-2026',
      'Battery Management PCB (BMS),853400,JP,JP,10000,INR,1,unit,PCB fabrication and SMT assembly,NON_ORIGINATING,Supplier Datasheet & CoO JP',
      'Extruded Aluminum Enclosure,761699,IN,IN,15000,INR,1,unit,Aluminum stamping and CNC thermal machining,ORIGINATING,Indian Mill Certificate IN-ALU',
      'Pack Welding BMS Integration & Testing,850760,IN,IN,20000,INR,1,pack,Laser busbar welding firmware calibration and UN38.3 QC,ORIGINATING,Indian Assembly Work Order WO-8507',
    ].join('\n')
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'sample_ev_battery_bom_850760.csv'
    a.click()
    URL.revokeObjectURL(url)
  }

  const handleValidateWithRag = async () => {
    if (!ragPrompt.trim() || ragValidating) return
    setRagValidating(true)
    setRagErr(null)
    try {
      const res = await aiApi.chat({
        message: ragPrompt,
        use_kg: true,
        context: {
          exporting_country: exportingCountry,
          importing_country: importingCountry,
          import_jurisdiction: importingCountry === 'GB' ? importJurisdiction : importingCountry,
          hs_code: hsCode,
          bom_id: selectedBomId || undefined,
          assessment_date: assessmentDate || undefined,
        },
      })
      setRagResult(res)
      if (res.trade_decision) {
        setTradeDecision(res.trade_decision)
      }
    } catch (err) {
      setRagErr(err instanceof Error ? err.message : 'RAG validation request failed')
    } finally {
      setRagValidating(false)
    }
  }

  const handleCopyPrompt = async () => {
    if (!ragPrompt) return
    try {
      await navigator.clipboard.writeText(ragPrompt)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      // Clipboard fallback ignored
    }
  }

  const handleOpenInCopilot = () => {
    const qs = new URLSearchParams({
      prompt: ragPrompt,
      exp: exportingCountry,
      imp: importingCountry,
      jur: importingCountry === 'GB' ? importJurisdiction : importingCountry,
      hs: hsCode,
    })
    if (selectedBomId) qs.set('bom', selectedBomId)
    navigate(`/copilot?${qs.toString()}`)
  }

  const downloadJsonReport = () => {
    const payload = tradeDecision || active
    if (!payload) return
    const id = tradeDecision ? tradeDecision.assessment_id : active!.analysis_id
    const code = tradeDecision ? tradeDecision.product.hs_code : active!.hs_code
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `tarrifiq-assessment-${code}-${id.slice(0, 8)}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/[0.08] pb-5">
        <div>
          <div className="font-mono text-[11px] uppercase tracking-[0.14em] text-cyan-300">
            01 // Bilateral Compliance &amp; RAG Audit Studio
          </div>
          <h1 className="font-display text-3xl sm:text-4xl font-bold hero-gradient-text mt-1">
            FTA &amp; Customs Decision Engine
          </h1>
          <p className="text-sm text-zinc-400 mt-1">
            Execute deterministic country tariff APIs, compose audit prompts, verify against Hybrid RAG &amp; Qwen, and inspect Knowledge Graph topology.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setShowCorridors((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#0e1014] hover:bg-white/[0.06] border border-white/[0.08] text-xs font-medium text-zinc-200 transition-colors"
          >
            <Globe2 className="w-3.5 h-3.5 text-emerald-400" />
            <span>12-Corridor Matrix</span>
          </button>
          {(tradeDecision || active) && (
            <button
              onClick={downloadJsonReport}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#0e1014] hover:bg-white/[0.06] border border-white/[0.08] text-xs font-medium text-zinc-200 transition-colors"
            >
              <Download className="w-3.5 h-3.5 text-zinc-400" />
              <span>JSON</span>
            </button>
          )}
          {tradeDecision && (
            <a
              href={api.downloadAssessmentPdfUrl(tradeDecision.assessment_id)}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#0e1014] hover:bg-white/[0.06] border border-white/[0.08] text-xs font-medium text-emerald-300 transition-colors"
            >
              <Download className="w-3.5 h-3.5" />
              <span>PDF Report</span>
            </a>
          )}
        </div>
      </div>

      {/* 12-Corridor Discovery Matrix */}
      {showCorridors && corridors && (
        <div className="rounded-lg bg-[#0c0e12] border border-white/[0.08] p-5 space-y-3">
          <div className="font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-zinc-400">
            12 Directional Corridors — Select to Load
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs">
            {corridors.map((c) => (
              <button
                key={c.route}
                onClick={() => {
                  setExportingCountry(c.exporting_country)
                  setImportingCountry(c.importing_country)
                  setImportJurisdiction(c.importing_country)
                }}
                className="text-left rounded bg-[#111318] hover:bg-white/[0.05] border border-white/[0.08] hover:border-emerald-500/40 p-3 space-y-1 transition-colors"
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono font-semibold text-zinc-100">{c.route}</span>
                  <StatusBadge value={c.has_fta ? 'IN_FORCE' : 'NO_APPLICABLE_FTA'} />
                </div>
                <div className="text-[11px] text-zinc-300 truncate">
                  {c.agreement_name || 'No FTA — MFN Duty Applies'}
                </div>
                <div className="font-mono text-[10px] text-zinc-500">
                  Rules: {c.origin_rules_count} · Sample MFN: {c.sample_mfn_rate || 'On demand'}
                </div>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Supply-Chain, Corridor & BOM Input Section */}
      <div className="rounded-lg bg-[#0c0e12] border border-white/[0.08] p-5 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-4 lg:grid-cols-8 gap-3">
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-500 mb-1.5">
              Export Country
            </label>
            <select
              value={exportingCountry}
              onChange={(e) => setExportingCountry(e.target.value)}
              className="w-full rounded bg-[#111318] border border-white/[0.1] px-2.5 py-2 text-xs text-zinc-100 focus:outline-none focus:border-emerald-500/60"
            >
              <option value="IN">India (IN)</option>
              <option value="GB">United Kingdom (GB)</option>
              <option value="CN">China (CN)</option>
              <option value="US">United States (US)</option>
            </select>
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-500 mb-1.5">
              Supply Origin
            </label>
            <select
              value={supplyCountry}
              onChange={(e) => setSupplyCountry(e.target.value)}
              className="w-full rounded bg-[#111318] border border-white/[0.1] px-2.5 py-2 text-xs text-zinc-100 focus:outline-none focus:border-emerald-500/60"
            >
              <option value="AUTO">Per Selected BOM</option>
              <option value="CN">China (CN)</option>
              <option value="IN">India (IN)</option>
              <option value="US">United States (US)</option>
              <option value="GB">United Kingdom (GB)</option>
            </select>
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-500 mb-1.5">
              Import Country
            </label>
            <select
              value={importingCountry}
              onChange={(e) => {
                setImportingCountry(e.target.value)
                setImportJurisdiction(e.target.value)
              }}
              className="w-full rounded bg-[#111318] border border-white/[0.1] px-2.5 py-2 text-xs text-zinc-100 focus:outline-none focus:border-emerald-500/60"
            >
              <option value="GB">United Kingdom (GB)</option>
              <option value="IN">India (IN)</option>
              <option value="US">United States (US)</option>
              <option value="CN">China (CN)</option>
            </select>
          </div>
          {importingCountry === 'GB' && (
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-500 mb-1.5">
                UK Territory
              </label>
              <select
                value={importJurisdiction}
                onChange={(e) => setImportJurisdiction(e.target.value)}
                className="w-full rounded bg-[#111318] border border-white/[0.1] px-2.5 py-2 text-xs text-zinc-100 focus:outline-none focus:border-emerald-500/60"
              >
                <option value="GB">Great Britain (GB)</option>
                <option value="XI">Northern Ireland (XI)</option>
              </select>
            </div>
          )}
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-500 mb-1.5">
              HS Code
            </label>
            <input
              value={hsCode}
              onChange={(e) => setHsCode(e.target.value)}
              className="w-full rounded bg-[#111318] border border-white/[0.1] px-3 py-2 text-xs font-mono text-emerald-300 focus:outline-none focus:border-emerald-500/60"
            />
          </div>
          <div className={importingCountry === 'GB' ? 'md:col-span-2' : 'md:col-span-3'}>
            <div className="flex items-center justify-between mb-1.5">
              <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-500">
                {!showReferenceBoms && validatedBoms && validatedBoms.length > 0
                  ? `Validated User BOMs (${sortedBoms.length})`
                  : `Product BOMs (${sortedBoms.length})`}
              </label>
              <button
                type="button"
                onClick={() => {
                  setShowReferenceBoms((v) => !v)
                  setSelectedBomId('')
                  setUserClearedBom(false)
                }}
                className="font-mono text-[10px] text-emerald-400 hover:underline"
              >
                {showReferenceBoms ? 'Validated Only' : 'All Ref BOMs'}
              </button>
            </div>
            <select
              value={selectedBomId}
              onChange={(e) => handleBomSelect(e.target.value)}
              className="w-full rounded bg-[#111318] border border-white/[0.1] px-2.5 py-2 text-xs text-zinc-100 focus:outline-none focus:border-emerald-500/60"
            >
              <option value="">Auto-resolve / Rule Lookup Only</option>
              {sortedBoms.map((b) => {
                const isValidatedUser =
                  b.verification_status === 'USER_UPLOADED' &&
                  (b.workflow_state === 'READY_FOR_COMPLIANCE' || b.workflow_state === 'EVALUATED')
                const isCosted =
                  Boolean(b.ex_works_price || b.fob_value || b.final_product_value) &&
                  b.components.length > 0 &&
                  b.components.every((c) => c.component_cost !== null && c.component_cost !== undefined && c.origin_status !== 'UNKNOWN')
                return (
                  <option key={b.bom_id} value={b.bom_id}>
                    [{isValidatedUser ? `Validated · ${b.workflow_state}` : isCosted ? 'Costed' : 'Missing Inputs'}] {b.product_name} (HS {b.hs_code})
                  </option>
                )
              })}
            </select>
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-500 mb-1.5">
              RVC &amp; Date
            </label>
            <div className="flex gap-1.5">
              <select
                value={rvcMethod}
                onChange={(e) => setRvcMethod(e.target.value)}
                className="w-1/2 rounded bg-[#111318] border border-white/[0.1] px-1.5 py-2 text-[11px] text-zinc-100"
              >
                <option value="">Default</option>
                <option value="BUILD_DOWN">Build-Down</option>
                <option value="BUILD_UP">Build-Up</option>
                <option value="NET_COST">Net Cost</option>
                <option value="MAX_NOM">MaxNOM</option>
              </select>
              <input
                type="date"
                value={assessmentDate}
                onChange={(e) => setAssessmentDate(e.target.value)}
                className="w-1/2 rounded bg-[#111318] border border-white/[0.1] px-1.5 py-2 text-[11px] font-mono text-zinc-100"
              />
            </div>
          </div>
        </div>

        {(requestedUnvalidated || (selectedBomObj && selectedBomMissingInputs)) && (
          <div className="rounded border border-amber-500/30 bg-amber-500/10 px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-amber-200">
            <span>
              {requestedUnvalidated
                ? 'Requested BOM has not passed validation in BOM Analyzer (NEEDS_USER_INPUT / VALIDATION_FAILED) and is gated until all required fields are GREEN.'
                : `Selected BOM ${selectedBomObj?.product_name} is missing Finished Product HS, valuation, or verified origins.`}
            </span>
            <button
              onClick={() => navigate(`/bom?bomId=${requestedBomId || selectedBomObj?.bom_id || ''}`)}
              className="px-2.5 py-1 rounded bg-amber-400/20 hover:bg-amber-400/30 border border-amber-400/40 text-amber-100 font-semibold"
            >
              Complete &amp; Validate in BOM Analyzer &rarr;
            </button>
          </div>
        )}

        {/* Inline BOM Upload + Evaluate Corridor & Generate RAG Prompt */}
        <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-white/[0.07] text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <input
              ref={bomFileRef}
              type="file"
              accept=".csv,.xlsx,.xls"
              onChange={(e) => void handleBomUpload(e)}
              className="hidden"
            />
            <button
              onClick={() => bomFileRef.current?.click()}
              disabled={uploadingBom}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#111318] hover:bg-white/[0.06] border border-white/[0.1] text-zinc-200 font-medium transition-colors"
            >
              <Upload className="w-3.5 h-3.5 text-zinc-400" />
              <span>{uploadingBom ? 'Uploading BOM...' : 'Upload BOM (CSV/XLSX)'}</span>
            </button>
            <button
              onClick={downloadSampleBomCsv}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#111318] hover:bg-white/[0.06] border border-white/[0.08] text-zinc-300 font-medium transition-colors"
            >
              <Download className="w-3.5 h-3.5 text-zinc-400" />
              <span>Sample BOM CSV</span>
            </button>
            <button
              onClick={() => navigate('/bom')}
              className="px-3 py-1.5 rounded bg-[#111318] hover:bg-white/[0.06] border border-white/[0.08] text-zinc-400 hover:text-zinc-200 transition-colors"
            >
              BOM Registry
            </button>
            <span className="font-mono text-[11px] text-zinc-400 ml-2">
              {agreements && agreements.length > 0 ? (
                <span className="text-emerald-400">
                  {agreements[0].short_name} ({agreements[0].status})
                </span>
              ) : (
                <span>No FTA (MFN applies)</span>
              )}
            </span>
          </div>

          <div className="flex items-center gap-2.5">
            <select
              value={selectedId}
              onChange={(e) => {
                if (initialId) setSearchParams({}, { replace: true })
                setSelectedId(e.target.value)
              }}
              className="rounded bg-[#111318] border border-white/[0.1] px-2.5 py-2 text-xs font-mono text-zinc-300 max-w-xs"
            >
              {(analyses || []).map((a) => (
                <option key={a.analysis_id} value={a.analysis_id}>
                  {a.product_name} · {a.exporting_country}→{a.importing_country} · {a.hs_code} · {a.outcome}
                </option>
              ))}
            </select>
            <button
              onClick={handleAnalyze}
              disabled={running}
              className="inline-flex items-center gap-2 px-5 py-2 rounded bg-zinc-100 hover:bg-white disabled:opacity-50 text-zinc-950 font-semibold text-xs transition-colors"
            >
              <Play className="w-3.5 h-3.5 fill-current" />
              <span>{running ? 'Running Country APIs...' : 'Run Country APIs & Build Prompt'}</span>
            </button>
          </div>
        </div>

        {uploadMsg && <div className="font-mono text-[11px] text-emerald-400">{uploadMsg}</div>}
        {errMsg && <div className="font-mono text-[11px] text-rose-400">{errMsg}</div>}
      </div>

      {/* Prominent Green One-Line API Result Summary */}
      {tradeDecision && (() => {
        const line = formatOneLineApiSummary(tradeDecision)
        const cls =
          line.tone === 'rose'
            ? 'bg-rose-500/12 border-rose-500/40 text-rose-200'
            : line.tone === 'amber'
            ? 'bg-amber-500/12 border-amber-500/40 text-amber-200'
            : 'bg-emerald-500/12 border-emerald-500/45 text-emerald-300'
        return (
          <div className={`rounded-lg border px-4 py-3 flex items-center gap-2.5 font-mono text-xs ${cls}`}>
            {line.tone === 'rose' ? (
              <XCircle className="w-4 h-4 shrink-0" />
            ) : (
              <CheckCircle2 className="w-4 h-4 shrink-0" />
            )}
            <span className="truncate">{line.text}</span>
          </div>
        )
      })()}

      {/* 03 // Hybrid RAG & Knowledge Graph Audit Studio */}
      {ragPrompt && (
        <div className="rounded-lg bg-[#0c0e12] border border-white/[0.08] overflow-hidden">
          <div className="px-5 py-3.5 border-b border-white/[0.08] bg-[#0e1015] flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.12em] text-zinc-300">
                <Terminal className="w-3.5 h-3.5 text-emerald-400" />
                <span>03 // Regulatory Audit Prompt &amp; Hybrid RAG Verification</span>
              </div>
              <p className="text-xs text-zinc-400 mt-0.5">
                Auto-composed from live corridor schedules, BOM origins, and legal citations. Execute live audit against local Qwen &amp; Knowledge Graph.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                onClick={() => void handleCopyPrompt()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#111318] hover:bg-white/[0.06] border border-white/[0.08] text-xs text-zinc-200 transition-colors"
              >
                {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5 text-zinc-400" />}
                <span>{copied ? 'Copied' : 'Copy'}</span>
              </button>
              <button
                onClick={handleOpenInCopilot}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#111318] hover:bg-white/[0.06] border border-white/[0.08] text-xs text-zinc-200 transition-colors"
              >
                <span>Open in Copilot</span>
                <ArrowRight className="w-3.5 h-3.5 text-zinc-400" />
              </button>
              <button
                onClick={() => void handleValidateWithRag()}
                disabled={ragValidating}
                className="inline-flex items-center gap-2 px-4 py-1.5 rounded bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-zinc-950 font-semibold text-xs transition-colors"
              >
                {ragValidating ? (
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <CheckCircle2 className="w-3.5 h-3.5" />
                )}
                <span>{ragValidating ? 'Auditing via Hybrid RAG...' : 'Validate Live with Hybrid RAG + Qwen'}</span>
              </button>
            </div>
          </div>

          <div className="p-5 space-y-4">
            <textarea
              value={ragPrompt}
              onChange={(e) => setRagPrompt(e.target.value)}
              rows={9}
              className="w-full rounded bg-[#07080a] border border-white/[0.08] p-4 text-xs font-mono text-zinc-200 leading-relaxed focus:outline-none focus:border-emerald-500/60"
            />

            {ragErr && <div className="font-mono text-xs text-rose-400">{ragErr}</div>}

            {ragResult && (
              <div className="rounded-lg bg-[#090b0f] border border-white/[0.1] p-4 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.08] pb-3">
                  <div className="flex items-center gap-2 font-mono text-xs text-zinc-300">
                    <Terminal className="w-3.5 h-3.5 text-emerald-400" />
                    <span>HYBRID RAG + KG AUDIT OUTPUT ({ragResult.model_used || 'Qwen'})</span>
                  </div>
                  {ragResult.trade_decision && (
                    <StatusBadge value={ragResult.trade_decision.final_trade_decision} />
                  )}
                </div>

                {ragResult.validation_audit && (
                  <div
                    className={`rounded border p-3.5 space-y-2.5 ${
                      ragResult.validation_audit.is_trade_valid === true
                        ? 'bg-emerald-500/10 border-emerald-500/40 text-emerald-200'
                        : ragResult.validation_audit.is_trade_valid === false
                        ? 'bg-rose-500/10 border-rose-500/40 text-rose-200'
                        : 'bg-amber-500/10 border-amber-500/40 text-amber-200'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="font-display text-xs font-bold uppercase tracking-wider flex items-center gap-2">
                        {ragResult.validation_audit.is_trade_valid === false ? (
                          <XCircle className="w-4 h-4 shrink-0" />
                        ) : (
                          <CheckCircle2 className="w-4 h-4 shrink-0" />
                        )}
                        <span>{ragResult.validation_audit.label}</span>
                      </div>
                      <span className="font-mono text-[11px] opacity-80">
                        {ragResult.validation_audit.rag_chunks_count} RAG chunks · {ragResult.validation_audit.kg_nodes_count} KG nodes · {ragResult.validation_audit.kg_paths_count} paths
                      </span>
                    </div>
                    <p className="text-xs opacity-90">{ragResult.validation_audit.summary}</p>
                    {ragResult.validation_audit.checks?.length > 0 && (
                      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2 pt-1">
                        {ragResult.validation_audit.checks.map((chk, idx) => (
                          <div key={idx} className="rounded bg-[#07080a] border border-white/[0.08] px-3 py-2 text-[11px] text-zinc-200">
                            <div className="flex items-center justify-between gap-1.5 font-mono font-semibold text-zinc-100">
                              <span className="truncate">{chk.field}</span>
                              <StatusBadge value={chk.status} />
                            </div>
                            <div className="text-zinc-400 mt-1 line-clamp-2">{chk.detail}</div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                <MarkdownBlock content={ragResult.answer} />

                {ragResult.rag_citations && ragResult.rag_citations.length > 0 && (
                  <div className="pt-3 border-t border-white/[0.08] space-y-2">
                    <div className="font-mono text-[10px] uppercase tracking-[0.12em] text-zinc-500">
                      Official Legal Evidence Chunks Retrieved ({ragResult.rag_citations.length})
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                      {ragResult.rag_citations.slice(0, 4).map((c, idx) => (
                        <div key={idx} className="rounded bg-[#101217] border border-white/[0.07] p-2.5 text-[11px] text-zinc-300">
                          <div className="flex items-center justify-between font-mono text-emerald-400 font-medium">
                            <span className="truncate">
                              {c.document_id || 'Official Legal Document'}
                              {c.page_number ? ` · p.${c.page_number}` : ''}
                            </span>
                            <span className="text-zinc-500 shrink-0 ml-2">
                              {Number(c.rerank_score || 0).toFixed(3)}
                            </span>
                          </div>
                          <div className="text-zinc-400 mt-0.5 truncate font-mono text-[10px]">
                            {c.article ? `Art. ${c.article} · ` : ''}
                            {c.source_url || 'Verified corpus document'}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Deterministic Decision Trio */}
      {tradeDecision && (
        <div className="grid grid-cols-1 lg:grid-cols-3 rounded-lg border border-white/[0.08] bg-[#0c0e12] divide-y lg:divide-y-0 lg:divide-x divide-white/[0.08] overflow-hidden">
          <div className="p-5 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-zinc-500 flex items-center gap-1.5">
                <ShieldAlert className="w-3.5 h-3.5 text-amber-400" /> Permissibility
              </span>
              <StatusBadge value={tradeDecision.trade_permissibility.status} />
            </div>
            <div className="font-display text-sm font-semibold text-zinc-100">
              {tradeDecision.final_trade_decision.replace(/_/g, ' ')}
            </div>
            <p className="text-xs text-zinc-400 leading-relaxed">{tradeDecision.trade_permissibility.reason}</p>
            {tradeDecision.trade_permissibility.required_licences?.length > 0 && (
              <div className="pt-2 border-t border-white/[0.07] space-y-1 text-[11px] text-amber-200/90">
                <div className="font-mono text-[10px] uppercase text-zinc-500">Required Authorizations</div>
                {tradeDecision.trade_permissibility.required_licences.map((l, i) => (
                  <div key={i}>• {l.licence} ({l.authority || l.country})</div>
                ))}
              </div>
            )}
          </div>

          <div className="p-5 space-y-3">
            <div className="font-mono text-[10px] uppercase tracking-[0.12em] text-zinc-500">
              Duties &amp; Landed Cost
            </div>
            <div className="grid grid-cols-2 gap-2.5 text-xs">
              <div className="rounded bg-[#111318] p-3 border border-white/[0.07]">
                <div className="font-mono text-[10px] text-zinc-500">Standard MFN</div>
                <div className="font-mono font-semibold text-zinc-100 mt-1 tabular-nums">
                  {tradeDecision.duty_assessment.mfn_rate_text || 'Unavailable'}
                </div>
              </div>
              <div className="rounded bg-[#111318] p-3 border border-white/[0.07]">
                <div className="font-mono text-[10px] text-zinc-500">Est. Landed Cost</div>
                <div className="font-mono font-semibold text-emerald-400 mt-1 tabular-nums">
                  {tradeDecision.duty_assessment.estimated_landed_cost !== null &&
                  tradeDecision.duty_assessment.estimated_landed_cost !== undefined
                    ? `${tradeDecision.duty_assessment.estimated_landed_cost} ${tradeDecision.duty_assessment.currency || ''}`
                    : 'Unavailable'}
                </div>
              </div>
            </div>
            {tradeDecision.duty_assessment.additional_duties?.length > 0 && (
              <div className="font-mono text-[11px] text-zinc-400 space-y-1 pt-1">
                {tradeDecision.duty_assessment.additional_duties.slice(0, 3).map((d, i) => (
                  <div key={i}>• {d.name}: {d.rate_text}</div>
                ))}
              </div>
            )}
          </div>

          <div className="p-5 space-y-2.5">
            <div className="font-mono text-[10px] uppercase tracking-[0.12em] text-zinc-500">
              Customs Documents &amp; Paths ({tradeDecision.knowledge_graph_paths.length})
            </div>
            <div className="flex flex-wrap gap-1.5">
              {(tradeDecision.required_documents || []).slice(0, 8).map((doc, i) => (
                <span
                  key={i}
                  className="px-2 py-1 rounded bg-[#111318] border border-white/[0.07] font-mono text-[10px] text-zinc-200"
                >
                  {doc.document} ({doc.country})
                </span>
              ))}
            </div>
            {tradeDecision.alternative_scenarios?.length > 0 && (
              <div className="pt-2 border-t border-white/[0.07] text-[11px] text-emerald-300">
                Alt Sourcing: {tradeDecision.alternative_scenarios[0].title || tradeDecision.alternative_scenarios[0].action} —{' '}
                {tradeDecision.alternative_scenarios[0].projected_outcome || tradeDecision.alternative_scenarios[0].summary}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Embedded Knowledge Graph Diagram */}
      {tradeDecision && (
        <KnowledgeGraphDiagram
          nodes={tradeDecision.knowledge_graph_subgraph?.nodes?.length ? tradeDecision.knowledge_graph_subgraph.nodes : kgFallback?.nodes || []}
          edges={tradeDecision.knowledge_graph_subgraph?.edges?.length ? tradeDecision.knowledge_graph_subgraph.edges : kgFallback?.edges || []}
          paths={tradeDecision.knowledge_graph_paths?.length ? tradeDecision.knowledge_graph_paths : kgFallback?.paths || []}
          backend={tradeDecision.knowledge_graph_subgraph?.backend || kgFallback?.backend || 'embedded_fallback'}
          title={`04 // Knowledge Graph Topology — ${tradeDecision.product.name} (${tradeDecision.trade_corridor.export_country} → ${tradeDecision.trade_corridor.import_jurisdiction || tradeDecision.trade_corridor.import_country})`}
          heightPx={460}
        />
      )}

      {/* Detailed Traceable Report */}
      {active && (
        <div className="space-y-6">
          <div className="rounded-lg bg-[#0c0e12] border border-white/[0.08] p-6 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <div className="flex items-center gap-2 font-mono text-[10px] text-zinc-500 uppercase tracking-[0.12em]">
                  <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
                  <span>05 // Traceable Compliance Determination</span>
                </div>
                <h2 className="font-display text-xl font-semibold text-zinc-50 mt-1">{active.product_name}</h2>
                <div className="mt-1 flex flex-wrap items-center gap-3 font-mono text-xs text-zinc-400">
                  <span className="text-zinc-200">
                    {COUNTRY_NAMES[active.exporting_country] || active.exporting_country} →{' '}
                    {COUNTRY_NAMES[active.importing_country] || active.importing_country}
                  </span>
                  <span className="text-emerald-400">HS {active.hs_code}</span>
                  <span>{active.agreement_id || 'No FTA (MFN Applies)'}</span>
                  {active.assessment_date && <span>{active.assessment_date}</span>}
                  <span>{formatTimestamp(active.created_at)}</span>
                </div>
              </div>
              <StatusBadge value={active.outcome} className="px-3 py-1" />
            </div>

            <p className="text-sm text-zinc-200 leading-relaxed bg-[#111318] border border-white/[0.07] rounded p-4">
              {active.explanation}
            </p>

            {active.missing_information && active.missing_information.length > 0 && (
              <div className="rounded-lg bg-amber-500/10 border border-amber-500/30 p-4 text-xs text-amber-200 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-semibold flex items-center gap-1.5">
                    <AlertTriangle className="w-4 h-4 text-amber-400" />
                    Missing Information Preventing Definitive Clearance
                  </div>
                  {active.bom_id && (
                    <button
                      onClick={() => navigate(`/bom?bomId=${active.bom_id}`)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-400/20 hover:bg-amber-400/30 border border-amber-400/40 text-amber-100 font-semibold transition-colors"
                    >
                      Complete Missing BOM Data &amp; Re-Run &rarr;
                    </button>
                  )}
                </div>
                <p className="text-[11px] text-amber-200/80">
                  TradeLens strictly withholds fabricated commercial values on empirical research BOMs. Supply commercial costs, Ex-Works/FOB price, and verified Countries of Origin in BOM Analyzer or upload a costed BOM above.
                </p>
                <ul className="list-disc list-inside space-y-0.5">
                  {active.missing_information.map((m, i) => (
                    <li key={i}>{m}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          {/* Tariff Comparison & Rule Applied */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-3">
              <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-300">
                Destination Import Tariff &amp; Origin Export Treatment
              </h3>
              <div className="grid grid-cols-2 gap-3 text-xs">
                <div className="rounded-lg bg-slate-900 border border-slate-800 p-3.5">
                  <div className="text-slate-400">MFN Import Duty ({active.importing_country})</div>
                  <div className="mt-1 text-xl font-mono font-semibold text-slate-100">
                    {active.tariff_comparison?.mfn_rate_text ??
                      (active.tariff_comparison?.mfn_rate !== null &&
                      active.tariff_comparison?.mfn_rate !== undefined
                        ? `${active.tariff_comparison.mfn_rate}%`
                        : 'Not retrieved')}
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500 truncate">
                    {active.tariff_comparison?.mfn_source || 'Trigger Fetch Live Rate in Tariff Explorer'}
                  </div>
                  {active.tariff_comparison?.vat_or_gst_text && (
                    <div className="mt-1 text-[11px] text-amber-300">
                      VAT / IGST: {active.tariff_comparison.vat_or_gst_text}
                    </div>
                  )}
                </div>
                <div className="rounded-lg bg-slate-900 border border-slate-800 p-3.5">
                  <div className="text-slate-400">Preferential FTA Duty</div>
                  <div className="mt-1 text-xl font-mono font-semibold text-teal-300">
                    {active.tariff_comparison?.preferential_rate_text ??
                      (active.tariff_comparison?.preferential_rate !== null &&
                      active.tariff_comparison?.preferential_rate !== undefined
                        ? `${active.tariff_comparison.preferential_rate}%`
                        : 'N/A')}
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500">
                    {active.tariff_comparison?.staging_category || (active.agreement_id ? 'Under FTA schedule' : 'No FTA')}
                  </div>
                </div>
              </div>
              {active.tariff_comparison?.additional_measures &&
                active.tariff_comparison.additional_measures.length > 0 && (
                  <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3 text-[11px] text-slate-300 space-y-1">
                    <div className="font-semibold text-slate-400 uppercase">Additional Measures / Trade Remedies</div>
                    {active.tariff_comparison.additional_measures.slice(0, 4).map((m: any, idx: number) => (
                      <div key={idx}>
                        • {m.measure_type}: <span className="font-mono text-amber-300">{m.rate_text || m.notes}</span>
                      </div>
                    ))}
                  </div>
                )}
            </div>

            <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-3">
              <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-300">
                Product-Specific Rule Applied
              </h3>
              <div className="rounded-lg bg-slate-900 border border-slate-800 p-4 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-cyan-300">{active.rule_applied_id || 'No Rule Applicable'}</span>
                  {active.citations?.[0]?.verification_status && (
                    <StatusBadge value={active.citations[0].verification_status} />
                  )}
                </div>
                <div className="text-sm font-mono text-slate-100">{active.rule_summary}</div>
                {active.citations?.[0] && (
                  <div className="text-[11px] text-slate-400 pt-1 border-t border-slate-800 space-y-0.5">
                    <div>
                      Source: {active.citations[0].source_document}
                      {active.citations[0].annex_reference ? ` · ${active.citations[0].annex_reference}` : ''}
                      {active.citations[0].page_number ? ` (p. ${active.citations[0].page_number})` : ''}
                    </div>
                    {active.citations[0].source_url && (
                      <a
                        href={active.citations[0].source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-blue-400 hover:underline"
                      >
                        View Official Source <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* RVC & Tariff Shift */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-300">
                  Qualifying Value Content (RVC / QVC)
                </h3>
                {active.rvc_result?.status && <StatusBadge value={active.rvc_result.status} />}
              </div>
              {active.rvc_result?.applicable ? (
                <div className="space-y-2 text-xs">
                  <div className="grid grid-cols-3 gap-2">
                    <div className="rounded bg-slate-900 border border-slate-800 p-3">
                      <div className="text-slate-400">Calculated</div>
                      <div className="text-lg font-mono text-cyan-300 mt-0.5">
                        {active.rvc_result.calculated_pct !== null && active.rvc_result.calculated_pct !== undefined
                          ? `${active.rvc_result.calculated_pct}%`
                          : 'N/A'}
                      </div>
                    </div>
                    <div className="rounded bg-slate-900 border border-slate-800 p-3">
                      <div className="text-slate-400">Threshold</div>
                      <div className="text-lg font-mono text-slate-200 mt-0.5">{active.rvc_result.threshold_pct}%</div>
                    </div>
                    <div className="rounded bg-slate-900 border border-slate-800 p-3">
                      <div className="text-slate-400">Method</div>
                      <div className="text-sm font-mono text-slate-200 mt-1">{active.rvc_result.method}</div>
                    </div>
                  </div>
                  {active.rvc_result.formula && (
                    <div className="rounded bg-slate-900 border border-slate-800 p-3 font-mono text-[11px] text-slate-300">
                      {active.rvc_result.formula}
                    </div>
                  )}
                  <p className="text-slate-400">{active.rvc_result.explanation}</p>
                </div>
              ) : (
                <div className="text-xs text-slate-500">
                  {active.rvc_result?.explanation || 'RVC calculation not required for this route/rule.'}
                </div>
              )}
            </div>

            <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-300">
                  Tariff Classification Shift ({active.tariff_shift_result?.level || 'N/A'})
                </h3>
                {active.tariff_shift_result?.status && <StatusBadge value={active.tariff_shift_result.status} />}
              </div>
              {active.tariff_shift_result?.component_checks &&
              active.tariff_shift_result.component_checks.length > 0 ? (
                <div className="space-y-2 text-xs">
                  {active.tariff_shift_result.component_checks.map((cc: any, idx: number) => (
                    <div
                      key={idx}
                      className="rounded-lg bg-slate-900 border border-slate-800 p-2.5 flex items-start justify-between gap-3"
                    >
                      <div>
                        <div className="font-medium text-slate-200">
                          {cc.component_name}{' '}
                          <span className="font-mono text-cyan-300">({cc.hs_code || 'No HS'})</span>
                        </div>
                        <div className="text-slate-400 mt-0.5">{cc.reason}</div>
                      </div>
                      <StatusBadge
                        value={
                          cc.shift_satisfied === true
                            ? 'PASS'
                            : cc.shift_satisfied === false
                            ? 'FAIL'
                            : 'UNKNOWN'
                        }
                      />
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-xs text-slate-500">
                  {active.tariff_shift_result?.explanation || 'Tariff shift check not applicable.'}
                </div>
              )}
            </div>
          </div>

          <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3.5 flex items-center gap-2.5 text-xs text-slate-400">
            <FileText className="w-4 h-4 text-slate-500 shrink-0" />
            <span>{active.legal_disclaimer}</span>
          </div>
        </div>
      )}
    </div>
  )
}
