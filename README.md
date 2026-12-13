<div align="center">

# TarrifIQ

### Ontology-Driven, Knowledge Graph-Powered, 100% Locally Hosted Agentic AI Trade Intelligence & Customs Compliance Engine

[![Inference](https://img.shields.io/badge/Inference-100%25_Local_Ollama-10b981?style=for-the-badge)](http://localhost:11434)
[![Model](https://img.shields.io/badge/LLM-Qwen_2.5_1.5B_+_nomic--embed-06b6d4?style=for-the-badge)](https://ollama.com)
[![Architecture](https://img.shields.io/badge/Architecture-PC1_Core_%E2%86%94_PC2_GraphRAG-6366f1?style=for-the-badge)](#3-system-architecture-pc1--pc2-boundary)
[![Ontology](https://img.shields.io/badge/Ontology-27_Classes_%C2%B7_22_Edges_(SHACL)-8b5cf6?style=for-the-badge)](#6-formal-ontology--knowledge-graph)
[![Tests](https://img.shields.io/badge/Pytest-44%2F44_Passing-10b981?style=for-the-badge)](#10-verification--automated-testing)
[![UI](https://img.shields.io/badge/Frontend-React_18_%C2%B7_Midnight_Aurora_Glass-22d3ee?style=for-the-badge)](#8-midnight-aurora-glass-frontend-studio)

**Scope:** 4 Sovereign Jurisdictions (`IN` · `CN` · `GB` [`GB` + `XI` Northern Ireland] · `US`) across all **12 Directional Trade Corridors**

</div>

---

## Executive Summary

**TarrifIQ** transforms cross-border trade compliance from error-prone manual spreadsheet checks and hallucinating chatbots into an **auditable, deterministic, evidence-grounded trade decision engine**.

Given a natural-language question or an uploaded manufacturing Bill of Materials (BOM)—for example:

> *"Can I export an EV lithium-ion battery pack manufactured in India using imported Chinese cells to the United Kingdom, what licences are required, what happens if it fails FTA qualification, and what is the minimum lawful sourcing change to qualify?"*

TarrifIQ separates **trade permissibility**, **Free Trade Agreement (FTA) origin eligibility**, **exact `Decimal` customs duty & landed cost calculation**, **multi-hop Knowledge Graph reasoning**, and **lawful counterfactual sourcing optimization (`SciPy MILP`)**, running **100% locally on Ollama with zero paid external LLM APIs**.

---

## 1. The Problem TarrifIQ Solves

Generic LLM assistants and disconnected tariff lookup tools fail in real cross-border manufacturing compliance for **four structural reasons**:

| Failure Mode | What Generic Chatbots Do | How TarrifIQ Solves It |
|---|---|---|
| **1. Confusing FTA Failure with a Trade Ban** | Tell an exporter *"You cannot trade"* simply because a BOM fails a 40% Regional Value Content (RVC) rule. | Strictly separates **Trade Permissibility** (sanctions, prohibitions, licences) from **FTA Eligibility** (preferential duty) via a **7-outcome deterministic decision matrix**. Failing an FTA defaults legally to standard MFN duty; paying duty never overrides a ban. |
| **2. Legal & Arithmetic Hallucinations** | Invent treaty percentages, cite non-existent clauses, hallucinate HS rules, or coerce missing BOM prices/origins to `0%`. | All tariff rates, RVC/MaxNOM math, tariff shifts (`CC`/`CTH`/`CTSH`), and cascading duties execute strictly in **Python `Decimal`** on `PC1`. Missing values stay `null` / `UNKNOWN` and gate compliance with `INSUFFICIENT_DATA`. |
| **3. Zero Multi-Hop Supply Chain Traceability** | Struggle to connect nested BOM components → supplier origins → HS shifts → active treaty effective dates → customs conformity licences simultaneously. | Uses a **27-class / 22-edge SHACL-validated Knowledge Graph (`4,954` nodes · `7,320` edges)** traversed via read-only parameterized queries alongside **5-stage Hybrid RAG**. |
| **4. Enterprise Privacy & Cloud Leakage** | Send proprietary Bills of Materials, supplier prices, and commercial contracts to third-party cloud LLM APIs. | **`LOCAL_ONLY_INFERENCE=true`**: runs completely offline on local **Ollama (`qwen2.5:1.5b` + `nomic-embed-text:latest`)**, local **FAISS + SQLite FTS5**, and read-only `X-Service-Token` contracts between `PC1` and `PC2`. |

---

## 2. Core Integrity Principles

1. **Four-Country Scope Only:** **India (`IN`)**, **China (`CN`)**, **United Kingdom (`GB` — separating Great Britain `GB` and Northern Ireland `XI` under the Windsor Framework)**, and **United States (`US`)** across all **12 directional corridors**. International datasets (WTO, WCO, ITC, UN) serve strictly as authoritative inputs for these corridors.
2. **Never Fabricate Missing Data:** Missing tariffs, missing component unit costs, or undeclared origins remain `null` / `UNKNOWN`—never coerced to `0%` or `ELIGIBLE`.
3. **LLM Explains; Deterministic Code Decides:** `PC2`'s LangGraph + Ollama agent never alters deterministic calculations or overrides bans/missing-origin gates.
4. **No CAPTCHA / Access-Control Bypass:** Blocked or gated government portals (such as China's CAPTCHA-gated `app.gjzwfw.gov.cn`, paid WCO member files, or SSL-unreachable `cbic.gov.in`) are never bypassed. They are explicitly logged as `BLOCKED_OR_RESTRICTED` / `COVERAGE_GAP`, surfaced inside decisions, and handled via authenticated/manual official CSV/XLSX/PDF import endpoints (`/api/sources/import-document`).

---

## 3. System Architecture (`PC1` ↔ `PC2` Boundary)

TarrifIQ uses a **split two-host architecture** (deployable co-located on `localhost` for development or on two separate machines via `PC1_BASE_URL` / `PC2_BASE_URL`):

```mermaid
flowchart LR
  User["Trade Analyst / Exporter (Browser :5173)"] --> UI["React 18 + TypeScript + Vite Studio (Midnight Aurora Glass)"]
  UI -->|"/api/* REST"| PC1["PC1: FastAPI Deterministic Core (:8000)"]
  UI -->|"/ai/v1/* SSE + REST"| PC2["PC2: Agentic GraphRAG Service (:8100)"]

  subgraph PC1_Layer ["PC1 — Authoritative Data, Ontology & Deterministic Engines"]
    direction TB
    PC1 --> Collectors["Official Collectors & Acquisition Manager (HMRC v2, USITC, eCFR, ICEGATE, WTO, CETA, APTA, Sanctions)"]
    Collectors --> RDB[("SQLite / PostgreSQL (34 Tables · SHA-256 Provenance)")]
    RDB --> KGBuilder["KG Builder + Python/JSON/OWL/SHACL Validator"]
    KGBuilder --> KG[("Neo4j Bolt / Embedded Graph Store (4,954 nodes · 7,320 edges)")]
    PC1 --> Engines["Deterministic Engines (Permissibility · RoO/RVC · Decimal Duty · SciPy MILP Optimizer)"]
    Engines --> RDB
    Engines --> KG
  end

  subgraph PC2_Layer ["PC2 — 100% Local Ollama, Hybrid RAG & LangGraph"]
    direction TB
    PC2 --> LG["13-Node LangGraph Orchestrator + Validation Audit"]
    LG -->|"21 Read-Only Typed REST Tools (X-Service-Token)"| PC1
    LG --> Hybrid["5-Stage Hybrid Retriever (Dense FAISS + BM25/FTS5 + Metadata Filter + RRF k=60 + Reranker)"]
    Hybrid --> VecDB[("FAISS IndexFlatIP + SQLite FTS5 (41 Docs · 745 Chunks)")]
    LG --> Ollama["Local Ollama Inference (:11434) (qwen2.5:1.5b · nomic-embed-text:latest)"]
  end
```

### Architectural Invariants
- **Read-Only `PC2` → `PC1` Isolation:** `PC2` (`pc2_ai/app/tools/trade_tools.py`) communicates with `PC1` strictly via typed HTTP endpoints (`X-Service-Token` authentication, automatic `127.0.0.1` IPv4 fallback, and bounded retries). `PC2` never writes directly to `PC1`'s relational DB or graph store.
- **Zero Untrusted Instruction Leakage:** Every legal document chunk retrieved from FAISS/SQLite or uploaded by a user is wrapped inside explicit `<untrusted_document>` delimiters (`wrap_untrusted_text()`) so prompt injections inside PDFs cannot alter system rules or trigger arbitrary tools.

---

## 4. Local AI Models, Hybrid RAG & 13-Node LangGraph

### 4.1 Models & Runtime Stack (100% Local)

| Layer | Exact Component | Configuration & Purpose |
|---|---|---|
| **Local Chat & Orchestration LLM** | **Ollama `qwen2.5:1.5b`** (`http://localhost:11434`) | Query intent parsing, entity extraction, tool selection, structured JSON validation, and citation-backed synthesis (`OLLAMA_TEMPERATURE=0.1`, `OLLAMA_NUM_CTX=8192`). Configurable for `qwen3:4b` via `.env`. |
| **Local Embedding Model** | **Ollama `nomic-embed-text:latest`** | Batch dense vector generation with SHA-256 content-hash deduplication cache (`embedding_cache.db`) to avoid redundant recomputation. |
| **Vector & Full-Text Store** | **FAISS (`IndexFlatIP`) + SQLite `FTS5`** | Persistent local storage (`rag_chunks.db`) indexing **41 official documents / 745 legal-aware chunks** preserving Article, Annex, page number, HS array, effective dates, and document SHA-256. |
| **Hybrid Retriever & Reranker** | **Dense + BM25 + RRF (`k=60`) + `hybrid_cross_feature`** | Filters by jurisdiction, trade agreement, document type, and assessment date; fuses dense semantic matches with exact lexical matches (`HS codes`, `Annex 3A`, `Rule 3(a)`); reranks lexically + semantically. |
| **Counterfactual Optimizer** | **`scipy.optimize.milp`** (`sourcing_optimizer.py`) | Computes minimum lawful non-originating material (`VNM`) reduction or tariff-shift change and **re-validates every counterfactual through the deterministic RoO engine**. |
| **Fine-Tuning Pipeline** | **Transformers + PEFT + TRL (QLoRA)** | `pc2_ai/training/prepare_finetune_dataset.py` produces leak-free agreement-grouped `train/val/test` splits; `train_qlora.py` trains adapters on compatible HF base weights and exports an Ollama `Modelfile` (honestly marked `PENDING_EXECUTION` when no CUDA GPU is attached). |

### 4.2 5-Stage Hybrid Retrieval Flow

```mermaid
flowchart LR
  Query["User Query + Extracted Entities"] --> Dense["1. Dense Vector Search (FAISS IndexFlatIP · nomic-embed-text)"]
  Query --> Sparse["2. Sparse Exact Search (BM25Okapi + SQLite FTS5 · HS/Article/Annex)"]
  Dense --> Filter["3. Metadata Validity Filter (Country · Agreement · Effective Date <= Assessment Date)"]
  Sparse --> Filter
  Filter --> RRF["4. Reciprocal Rank Fusion (RRF k=60)"]
  RRF --> Rerank["5. Cross-Feature Reranker (Lexical + Semantic + Metadata Score)"]
  Rerank --> Guard["Prompt-Injection Wrapper -> Evidence Citations"]
```

### 4.3 13-Node LangGraph Agent Orchestration (`pc2_ai/app/agent/graph.py`)

```mermaid
flowchart TD
  N1["1. Query Understanding"] --> N2["2. Trade Entity Extraction"]
  N2 --> N3{"3. Input Validation"}
  N3 -->|"Missing Corridor / Essential Input"| N13["13. Clarification & Response Synthesis"]
  N3 -->|"Complete Context"| N4["4. HS Classification"]
  N4 --> N5["5. Trade Corridor Resolution (GB vs XI)"]
  N5 --> N6["6. Prohibition, Sanctions & Licence Screening"]
  N6 --> N7["7. Knowledge Graph Multi-Hop Traversal"]
  N7 --> N8["8. Hybrid RAG Legal Retrieval"]
  N8 --> N9["9. Applicable Agreement & PSR Selection"]
  N9 --> N10["10. Deterministic RoO & Compliance"]
  N10 --> N11["11. Decimal Duty & Landed Cost"]
  N11 --> N12["12. MILP Lawful Sourcing Analysis"]
  N12 --> N13["13. Deterministic Audit & Citation Synthesis"]
```

### 4.4 21 Validated Read-Only Agent Tools (`TOOL_CATALOG_NAMES`)

| Domain | Registered Tools |
|---|---|
| **Geography & Classification** | `resolve_country`, `resolve_customs_territory`, `classify_product` |
| **Tariffs, Treaties & Rules** | `get_tariff_rates`, `get_trade_agreements`, `get_product_specific_rules` |
| **Manufacturing BOM & Origins** | `get_product_bom`, `get_component_origin` |
| **Graph & Legal Evidence** | `query_knowledge_graph`, `retrieve_legal_documents` |
| **Screening & Licences** | `check_trade_restrictions`, `check_sanctions`, `check_required_licences` |
| **Deterministic RoO & Duties** | `calculate_rvc`, `calculate_maxnom`, `check_tariff_shift`, `evaluate_origin_eligibility`, `calculate_customs_duty`, `calculate_landed_cost` |
| **Counterfactual & Reporting** | `analyze_alternative_sourcing`, `generate_compliance_report` |

---

## 5. Datasets & Authoritative Sources Integrated

TarrifIQ persists **34 normalized relational tables** in SQLite (`backend/data/tradelens.db`, PostgreSQL-compatible via SQLAlchemy), backed by **24 registered datasets** and **9 automated feed connectors** with SHA-256 integrity hashes, publication/effective dates, and freshness logs:

| Domain | Authoritative Sources | Verified Live Database Rows | Access & Provenance Notes |
|---|---|---:|---|
| **Tariff Schedules** | **UK HMRC Trade Tariff API v2** (`GB` & Northern Ireland `XI`), **USITC HTSUS REST API** (`2026 HTS Rev. 24`), **US Census Schedule B (2026 PDF)**, **India ICEGATE** (Playwright interactive portal) | **`22,892`** current tariff records (`tariff_records`, `tariff_change_logs`) | Live JSON:API / REST / Playwright extraction + manual CSV/XLSX import for CAPTCHA-gated China GACC (`BLOCKED_OR_RESTRICTED`). |
| **Trade Agreements & PSRs** | **UK–India CETA** Official Texts (GOV.UK Chapters 2 & 3, Annex 2A/2A-a/2A-b, **Annex 3A Product-Specific Rules**), **UNESCAP APTA** (Amended Agreement & Annex II RoO), **WTO `AllRTAs.xlsx`** (`663` RTAs) | **`2`** active FTAs · **`416`** parsed Product-Specific Rules | Legal-aware PDF chunking preserves Article/Annex hierarchy and exact page numbers. |
| **HS Classification** | **WCO HS 2022–2028 Correlation Tables (Tables I & II)**, national ITC-HS / UK / HTSUS schedules | Multi-version (`hs_versions`, `hs_classifications`, `hs_correlations`) | Paid WCO HS 2022 member files flagged `AUTHENTICATION_REQUIRED` (no bypass). |
| **Manufacturing BOMs** | **Figshare Disassembly Datasets** (`Disassembly_Detail_June2020.xlsx`, `Product_BOM_June2020.xlsx`), **40-file `PCB-BOM-LIBRARY`**, **HuggingFace `mdnh/electronic-components-supply-chain`**, `ev_battery_bom.csv`, `gateway.csv`, `power.csv` | **`276`** BOMs · **`1,965`** components · **`791`** catalog MPNs | Supports `.csv`, `.xlsx`, `.xls`, and `.ods` uploads with unit-price × qty vs total line-cost distinction and FX normalization. |
| **Sanctions & Export Controls** | **UN Consolidated Sanctions List**, **US OFAC SDN**, **US Consolidated Screening List**, **UK Sanctions List**, **US BIS Commerce Control List (15 CFR Part 774 XML)**, **US eCFR (Titles 15, 16, 19, 21, 40, 47)**, UFLPA, Section 301/232 | **`30,138`** sanction entries · **`10,384`** export control ECCNs · **`10`** country/product restrictions | Enforces UFLPA prohibitions, dual-use controls, and Section 301/232 surcharges deterministically. |
| **Conformity & Corpus** | India **BIS CRS / DGFT / BEE**, **UK OPSS / Environment Agency (UKCA / UN 38.3)**, China **SAMR CCC**, WTO ePing SPS/TBT | **`42`** regulatory requirements · **`28`** indexed legal docs (`745` FAISS chunks) · **`43`** audit decisions | Every dataset tracks acquisition, ingestion, validation status, and coverage gaps. |

---

## 6. Formal Ontology & Knowledge Graph

TarrifIQ defines an explicit, machine-validated property graph ontology synchronized across **four formal specifications** in [`backend/app/ontology/`](backend/app/ontology):

- [`tradelens_ontology.py`](backend/app/ontology/tradelens_ontology.py) — Python runtime validation & integrity assertions
- [`tradelens_ontology.json`](backend/app/ontology/tradelens_ontology.json) — JSON Schema contract
- [`tradelens_ontology.ttl`](backend/app/ontology/tradelens_ontology.ttl) — OWL / RDF formal vocabulary
- [`tradelens_shapes.shacl.ttl`](backend/app/ontology/tradelens_shapes.shacl.ttl) — SHACL cardinality & property constraints

### 27 Node Classes & 22 Directed Relationships

- **13 Core Classes:** `Country`, `TradeAgreement`, `TariffRate`, `CustomsNotification`, `Product`, `BOM`, `Component`, `Supplier`, `ManufacturingProcess`, `HSCode`, `RulesOfOrigin`, `LegalDocument`, `ComplianceAssessment`
- **14 Extended Classes:** `CustomsTerritory`, `TradeCorridor`, `TradeRestriction`, `Sanction`, `ProhibitedProduct`, `ImportLicence`, `ExportLicence`, `RegulatoryAuthority`, `OriginEvidence`, `CertificateOfOrigin`, `LegalClause`, `RegulationVersion`, `AdditionalDuty`, `TradeDecision`
- **22 Relationships:** `EXPORTS_TO`, `PARTY_TO`, `CONTAINS`, `APPLIES_TO`, `SUPPORTS`, `GOVERNED_BY`, `CLASSIFIED_UNDER`, `HAS_BOM`, `SUPPLIED_BY`, `ORIGINATES_IN`, `UNDERGOES`, `EVALUATES`, `APPLIES_RULE`, `RESTRICTED_BY`, `PROHIBITED_BY`, `REQUIRES_LICENCE`, `SUBJECT_TO_SANCTION`, `REQUIRES_DOCUMENT`, `HAS_EVIDENCE`, `SUPERSEDES`, `SUBJECT_TO_ADDITIONAL_DUTY`, `HAS_LEGAL_EXCEPTION`

### Multi-Hop Topological Reasoning Flow (Rendered in UI Across 6 Columns)

```mermaid
flowchart LR
  subgraph Col1 ["01 Component Origins"]
    CO1["Country: China (CN)"]
    CO2["Country: Japan (JP)"]
    CO3["Country: India (IN)"]
  end
  subgraph Col2 ["02 BOM Components"]
    C1["Component: 21700 Cells (HS 850760)"]
    C2["Component: BMS PCB (HS 853710)"]
  end
  subgraph Col3 ["03 Product & Corridor"]
    P["Product: EV Battery Pack"]
    TC["TradeCorridor: IN -> GB"]
  end
  subgraph Col4 ["04 HS Code & FTA"]
    HS["HSCode: 850760"]
    FTA["TradeAgreement: UK-India CETA"]
  end
  subgraph Col5 ["05 Rules & Tariffs"]
    ROO["RulesOfOrigin: CTH or QVC 40%"]
    TR["TariffRate: MFN 2% / Pref 0%"]
    AD["AdditionalDuty: UK VAT 20%"]
  end
  subgraph Col6 ["06 Licences & Verdict"]
    LIC["ImportLicence: UKCA · BIS CRS · UN 38.3"]
    TD["TradeDecision: CONDITIONAL_ON_AUTHORIZATION"]
  end

  C1 -->|ORIGINATES_IN| CO1
  C2 -->|ORIGINATES_IN| CO3
  P -->|CONTAINS| C1
  P -->|CONTAINS| C2
  P -->|CLASSIFIED_UNDER| HS
  P -->|EXPORTS_TO| TC
  TC -->|GOVERNED_BY| FTA
  FTA -->|APPLIES_RULE| ROO
  ROO -->|APPLIES_TO| HS
  HS -->|SUBJECT_TO_ADDITIONAL_DUTY| AD
  P -->|REQUIRES_LICENCE| LIC
  ROO -->|EVALUATES| TD
  TR -->|EVALUATES| TD
```

- **Dual-Backend Execution (`backend/app/knowledge_graph/`):** Uses Neo4j Bolt when `NEO4J_ENABLED=true`, falling back deterministically to the synchronized persistent graph (`graph_fallback.json` — **`4,954` nodes · `7,320` edges**).
- **Graph Safety & Capabilities:** Strictly read-only parameterized Cypher queries (never executes LLM-generated queries), **nested BOM traversal with cycle detection** (`/api/graph/bom/{bom_id}/traverse`), component-value deduplication, historical regulation queries, and SHACL validation (`/api/graph/validate`).

---

## 7. Deterministic Trade Decision, Duty & MILP Sourcing Engines

### 7.1 7-Outcome Decision Matrix (`feasibility_service.py`)

```mermaid
flowchart TD
  Req["Trade Assessment Request (Corridor · HS · BOM · Date)"] --> Perm["1. Assess Trade Permissibility (Restrictions · Sanctions · Licences · Coverage)"]
  Req --> FTA["2. Assess FTA Rules of Origin (WO · CC/CTH/CTSH · RVC/MaxNOM/NetCost)"]

  Perm --> Matrix{"3. Deterministic Decision Matrix"}
  FTA --> Matrix

  Matrix -->|"Permitted + FTA ELIGIBLE"| O1["TRADE_POSSIBLE_WITH_PREFERENTIAL_DUTY"]
  Matrix -->|"Permitted + FTA NOT_ELIGIBLE"| O2["TRADE_POSSIBLE_WITH_STANDARD_DUTY (MFN Calc)"]
  Matrix -->|"Permitted + No FTA Exists"| O3["TRADE_POSSIBLE_WITH_NON_PREFERENTIAL_DUTY"]
  Matrix -->|"Ban / Sanction Verified"| O4["TRADE_PROHIBITED (Duty Cannot Override)"]
  Matrix -->|"Licence / Conformity Needed"| O5["TRADE_CONDITIONAL_ON_AUTHORIZATION"]
  Matrix -->|"Missing Critical Data"| O6["TRADE_STATUS_UNDETERMINED"]
  Matrix -->|"Conflicting Legal Scope"| O7["REQUIRES_HUMAN_REVIEW"]
```

### 7.2 Rules-of-Origin Formulas & Precision Duty Math (`Decimal` `ROUND_HALF_UP`)

- **Build-Down Qualifying Value Content:** $\text{QVC} = \frac{V - V_{\text{NM}}}{V} \times 100$
- **Build-Up Regional Value Content:** $\text{RVC} = \frac{V_{\text{OM}}}{V} \times 100$
- **Maximum Non-Originating Materials:** $\text{MaxNOM} = \frac{V_{\text{NM}}}{V} \times 100$
- **Net Cost Method**, **Wholly Obtained (`WO`)**, **Tariff Shifts (`CC`, `CTH`, `CTSH`)**, **De Minimis** tolerances, insufficient-processing exclusions, and compound `AND`/`OR` rules.
- **Cascading Tax Bases (`duty_calculator.py`):** Distinguishes **EXW vs. FOB vs. CIF**, models **India** (`BCD` + `SWS = 10% of BCD` + `IGST` on `CIF + BCD + SWS`), **UK** (`GB 20% VAT` vs `XI Northern Ireland`), and **US** (`MFN` + `Section 301 / 232` duties).

### 7.3 Lawful Counterfactual Sourcing (`sourcing_optimizer.py`)

When a BOM fails FTA eligibility—for example, an Indian EV Battery Pack (₹`85,000` value with ₹`55,000` Chinese cells → `35.29%` QVC vs `40%` required under CETA)—**`scipy.optimize.milp`** solves for the minimum lawful non-originating material (`VNM`) reduction (`₹4,000` reduction to reach ≤ ₹`51,000` non-originating) or tariff-shift substitution, **re-running `evaluate_origin_rule()` on every proposed configuration** and strictly prohibiting paper-only origin laundering or transshipment workarounds.

---

## 8. Midnight Aurora Glass Frontend Studio

Built with **React 18 + TypeScript + Vite (`frontend/src/`)** in a unified **Midnight Aurora Sapphire Glass** interface (`Space Grotesk`, `Plus Jakarta Sans`, `JetBrains Mono` with `tabular-nums`):

| Route | Studio Module | Key Capabilities |
|---|---|---|
| `/` | **Overview (`Dashboard.tsx`)** | Live telemetry KPI cards with progress indicators, interactive **4-Hub SVG Bilateral Corridor Mesh**, **12-Route Quick Audit Matrix**, 4 sovereign authorities, recent compliance verdicts, and schedule audit diffs. |
| `/compliance` | **FTA & Compliance Studio (`ComplianceReport.tsx`)** | 12-corridor selector (`GB` vs `XI` separation), validated user BOM filter, inline CSV/XLSX upload + sample BOM download, **1-line Trade Verdict Strip**, structured `[TARRIFIQ CORRIDOR AUDIT REQUEST]` builder, **`Validate Live with Hybrid RAG + Qwen AI`**, 6-column KG diagram, and JSON/PDF export. |
| `/copilot` | **AI Trade Decision Copilot (`AICopilot.tsx`)** | Split-pane conversational workbench with **Instant Corridor Launchpad**, real-time **13-node LangGraph SSE stage trace**, filter-locking, PDF/BOM upload, deterministic **Valid / Conditional / Not Valid** audit banner, and 4 assessment tabs (*Duty & Landed Cost*, *Rules & Sourcing*, *Knowledge Graph*, *Evidence*). |
| `/bom` | **BOM Analyzer (`BOMAnalyzer.tsx`)** | Downloadable `TradeLens_BOM_Template.csv`, collapsible format guide, smart column remapper, strict **RED / YELLOW / GREEN** cell validation (blocking missing costs, origins, or `"000000"` placeholder HS codes), in-place BOM update, and MPN catalog enrichment. |
| `/graph` | **Knowledge Graph Explorer (`KnowledgeGraph.tsx`)** | Interactive 6-column Cubic Bézier SVG topology ([`KnowledgeGraphDiagram.tsx`](frontend/src/components/common/KnowledgeGraphDiagram.tsx)) across `Per-Product`, `Bilateral Trade`, and `Overview` modes with Node Inspector, neighborhood `Focus` spotlight toggle, zoom/pan, and full-screen modal. |
| `/tariffs` | **Tariff Explorer (`TariffExplorer.tsx`)** | Normalized MFN vs preferential rate search across `22,892` schedules (`GB`, `XI`, `US`, `IN`, `CN`) with historical change snapshots. |
| `/sources` | **Data Registry (`DataSources.tsx`)** | Telemetry across all `24` datasets & `9` official connectors, SHA-256 verification status, transparent `BLOCKED_OR_RESTRICTED` flags, and CSV/XLSX official importer. |
| `/evaluation` | **KG Benchmark (`KnowledgeForgeEval.tsx`)** | Grouped SVG architecture comparison chart (Configs A–D), **Strict KG Ablation Hero Cards** (`0% → 100%` multi-hop reasoning), and 32-scenario pass/fail matrix. |

---

## 9. Experimental Proof: Knowledge Forge Benchmark & KG Ablation

Evaluated via [`benchmarks/run_knowledge_forge_eval.py`](benchmarks/run_knowledge_forge_eval.py) across **32 verified multi-corridor scenarios** ([`knowledge_forge_eval_summary.json`](benchmarks/results/knowledge_forge_eval_summary.json)) holding the local model (`qwen2.5:1.5b`), corpus, and temperature equal:

| Configuration | Permissibility Acc | FTA Eligibility Acc | Final Decision Acc | Multi-Hop Reasoning | Evidence Completeness | Unsupported Claim Rate | Avg Latency |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Config A:** Direct Prompting (`qwen2.5:1.5b`) | `12.5%` | `9.4%` | `12.5%` | `0.0%` | `0.0%` | **`87.5%`** | `2,970 ms` |
| **Config B:** Hybrid RAG (`FAISS + BM25`) | `0.0%` | `6.2%` | `0.0%` | `0.0%` | `100.0%` | `0.0%` | `5,362 ms` |
| **Config C:** Hybrid RAG + Knowledge Graph | `56.2%` | `6.2%` | `56.2%` | `100.0%` | `100.0%` | `0.0%` | `7,211 ms` |
| **Config D:** **Full TarrifIQ (RAG + KG + Deterministic)** | **`81.2%`** | **`90.6%`** | **`87.5%`** | **`96.3%`** | **`100.0%`** | **`0.0%`** | **`801 ms`** |

### Strict Controlled KG Ablation (Identical RAG + Identical Deterministic Tools)

| Ablation Variant | Decision Accuracy | Multi-Hop Reasoning Accuracy | Evidence Path Completeness | Avg Latency |
|---|---:|---:|---:|---:|
| **Without Knowledge Graph** *(Flat Facts + RAG + Tools)* | `87.5%` | **`0.0%`** | `100.0%` | `2,946 ms` |
| **With Knowledge Graph** *(KG Traversal + RAG + Tools)* | `87.5%` | **`100.0%`** | `100.0%` | `3,686 ms` |

---

## 10. Verification & Automated Testing

- **Backend Integration & Unit Suite (`backend/tests/`):** **`44 / 44` tests passing (`pytest`)**, explicitly testing:
  1. Failed FTA eligibility still allows legal trade at standard MFN duty.
  2. Prohibited / UFLPA-blocked goods remain `TRADE_PROHIBITED` regardless of duty.
  3. Missing tariff rates stay `null` (never coerced to `0%`).
  4. Missing BOM unit costs, missing origins, or `"000000"` placeholder HS codes block `ELIGIBLE` claims (`NEEDS_USER_INPUT` / `INSUFFICIENT_DATA`).
  5. Pre-EIF or expired trade agreements are excluded by assessment date.
  6. Prompt injections in retrieved documents and arbitrary Cypher queries are blocked.
  7. SHACL/OWL ontology constraints, nested BOM cycle detection, and India cascading `Decimal` duties (`BCD + SWS + IGST`) execute accurately.
  8. Live Ollama connectivity & structured JSON generation succeed end-to-end.
- **Frontend Build Verification:** `tsc && vite build` compiles **`1,593` modules** with **0 TypeScript errors**.

---

## 11. Project Layout & API Surface

```text
TarrifIQ/
├── backend/                          # PC1: Authoritative Core, KG & Deterministic Engines (:8000)
│   ├── app/
│   │   ├── api/routes/               # /api/tariffs, /bom, /compliance, /agreements, /graph, /sources, /hs, /currency
│   │   ├── collectors/               # uk_hmrc, us_usitc, india_icegate, sanctions_collector, wto, wco, hf/bom
│   │   ├── compliance/               # feasibility_service, origin_rule_engine, rvc_calculator, duty_calculator, sourcing_optimizer
│   │   ├── knowledge_graph/          # neo4j_client (Bolt + fallback), graph_builder, graph_queries
│   │   ├── ontology/                 # tradelens_ontology.{py,json,ttl}, tradelens_shapes.shacl.ttl
│   │   ├── normalization/            # hs_validator, tariff_normalizer, country_mapper
│   │   └── database/                 # 34-table SQLAlchemy schema & repositories
│   ├── data/                         # agreements/, raw/, processed/graph_fallback.json, tradelens.db
│   └── tests/                        # 44-test regression & compliance suite
├── pc2_ai/                           # PC2: Local Agentic GraphRAG & Ollama Orchestrator (:8100)
│   ├── app/
│   │   ├── agent/                    # 13-node LangGraph StateGraph, prompts (injection guards), validation_audit
│   │   ├── rag/                      # legal-aware chunker, embedder, faiss+fts5 vector_store, 5-stage retriever
│   │   ├── tools/                    # 21 typed read-only PC1Client tools (X-Service-Token)
│   │   └── llm/                      # Ollama streaming & structured JSON client
│   └── training/                     # prepare_finetune_dataset.py & train_qlora.py pipeline
├── frontend/                         # Midnight Aurora Glass Studio (React 18 + TypeScript + Vite :5173)
├── benchmarks/                       # Knowledge Forge 32-scenario evaluation & ablation framework
├── scripts/                          # bootstrap_full_database.py, build_knowledge_graph.py, start_tarrifiq.ps1
└── docs/                             # SYSTEM_DESIGN.md, architecture, integration contracts, ontology docs
```

---

## 12. Quick Start (100% Local Runbook)

### Prerequisites
- **Python 3.12+**, **Node.js 18+**, and **[Ollama](https://ollama.com/)** installed locally.
- Pull the local inference & embedding models:
  ```bash
  ollama pull qwen2.5:1.5b
  ollama pull nomic-embed-text:latest
  ```

### 1. Configure Environment & Bootstrap Database
```powershell
cp .env.example .env
.\.venv\Scripts\python.exe scripts/bootstrap_full_database.py
```

### 2. Start All 4 Local Services (`scripts/start_tarrifiq.ps1` or Separate Terminals)

```powershell
# Terminal 1 — Local Ollama Runtime (:11434)
ollama serve

# Terminal 2 — PC1 Authoritative Core, Knowledge Graph & Deterministic Engine (:8000)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000

# Terminal 3 — PC2 Agentic LangGraph & Hybrid RAG Service (:8100)
.\.venv\Scripts\python.exe -m uvicorn pc2_ai.app.main:app --host 0.0.0.0 --port 8100

# Terminal 4 — Midnight Aurora Glass Frontend Studio (:5173)
cd frontend; npm install; npm run dev
```

- **Frontend UI:** `http://localhost:5173`
- **PC1 Swagger API Docs:** `http://localhost:8000/docs`
- **PC2 AI Health & Vector Telemetry:** `http://localhost:8100/ai/v1/health`

### 3. Run Verification Tests & Rebuild Production Knowledge Graph
```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -v -p no:langsmith
.\.venv\Scripts\python.exe benchmarks/run_knowledge_forge_eval.py
```
*(After running pytest fixtures, restore the live production KG snapshot via `POST http://localhost:8000/api/graph/rebuild` or `scripts/build_knowledge_graph.py`.)*

---

> **Decision-Support Disclaimer:** TarrifIQ provides structured trade intelligence grounded in retrieved government publications, Knowledge Graph rules, and deterministic calculations. Always verify binding customs rulings, sanctions lists, and official gazette notifications with a licensed customs broker or regulatory authority prior to formal customs filing.
