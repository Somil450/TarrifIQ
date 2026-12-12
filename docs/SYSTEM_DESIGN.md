# TarrifIQ — System Design Document (SDD)

**Version:** 2.0.0  
**Repository Architecture:** Split-Boundary PC1 (Deterministic Trade Core) + PC2 (Local Agentic GraphRAG) + Carbon-Obsidian React Studio  
**Inference Mode:** 100% Local-First (`LOCAL_ONLY_INFERENCE=true`) via Ollama (`qwen2.5:1.5b` + `nomic-embed-text:latest`)  
**Scope:** 4 Sovereign Jurisdictions (`IN`, `CN`, `GB` [GB + XI Northern Ireland], `US`), 12 Directional Trade Corridors  

---

## 1. Executive Overview & Problem Statement

Cross-border manufacturing trade compliance fails in generic LLM assistants for four structural reasons:
1. **Confusing Preferential Eligibility with Legal Permissibility:** Failing an FTA Rules-of-Origin (RoO) threshold does *not* ban trade—standard MFN duty remains legal—while paying additional duty *never* overrides an import prohibition (e.g., UFLPA/OFAC sanctions).
2. **LLM Hallucination on Law & Arithmetic:** Chatbots fabricate tariff percentages, Product-Specific Rules (PSRs), and arithmetic RVC percentages, or silently coerce missing component costs/origins to `0%`.
3. **Lack of Multi-Hop Component Traceability:** Evaluating an assembled product (e.g., an EV Lithium-Ion Battery Pack manufactured in India with Chinese cells and Japanese BMS exported to Great Britain or Northern Ireland) requires traversing nested BOM hierarchies, HS classification shifts, active treaty effective dates, and conformity licences simultaneously.
4. **External Dependency & Data Leakage:** Enterprise BOMs and supplier pricing cannot be sent to paid third-party cloud LLM APIs.

**TarrifIQ** solves this by decoupling **deterministic trade governance (`PC1`)** from **agentic natural-language orchestration & Hybrid RAG (`PC2`)**, enforced through typed HTTP REST contracts, a formal 27-class / 22-edge Knowledge Graph ontology, and strict non-fabrication invariants (`INSUFFICIENT_DATA` / `REQUIRES_HUMAN_REVIEW` when verified coverage is absent).

---

## 2. High-Level System Architecture (PC1 ↔ PC2 Boundary)

```mermaid
flowchart LR
  User["Trade Analyst / Exporter (Browser :5173)"] --> Vite["React 18 + Vite Studio (Carbon-Obsidian UI)"]
  Vite -->|"/api/*"| PC1["PC1: FastAPI Core (:8000)"]
  Vite -->|"/ai/v1/*"| PC2["PC2: Agentic GraphRAG Service (:8100)"]

  subgraph PC1_Layer ["PC1 — Authoritative Data, KG & Deterministic Engine"]
    PC1 --> Collectors["Collectors & Acquisition Manager (HMRC, USITC, eCFR, ICEGATE, WTO, CETA, APTA, Sanctions)"]
    Collectors --> DB[("SQLite / PostgreSQL (34 Tables)")]
    DB --> GraphBuilder["KG Builder + SHACL/Ontology Validator"]
    GraphBuilder --> KG[("Neo4j / Local Graph Store (4,754 nodes · 6,975 edges)")]
    PC1 --> Engine["Deterministic Engines (RoO, RVC, Duty Decimal, MILP Optimizer, Feasibility)"]
    Engine --> DB
    Engine --> KG
  end

  subgraph PC2_Layer ["PC2 — Local Ollama, Hybrid RAG & LangGraph"]
    PC2 --> LG["13-Node LangGraph Orchestrator"]
    LG -->|"21 Typed Read-Only REST Tools (X-Service-Token)"| PC1
    LG --> Retriever["Hybrid Retriever (FAISS Cosine + BM25/FTS5 + RRF k=60 + Cross-Feature Reranker)"]
    Retriever --> VectorDB[("FAISS Index + SQLite FTS5 (41 docs · 745 chunks)")]
    LG --> Ollama["Local Ollama Runtime (:11434) (qwen2.5:1.5b · nomic-embed-text:latest)"]
  end
```

### Design Invariants Across the PC1 / PC2 Boundary
- **Read-Only Isolation:** `PC2` (`pc2_ai/app/tools/trade_tools.py`) communicates exclusively via `PC1Client` HTTP calls (`X-Service-Token` header, automatic IPv4 `127.0.0.1` fallback & 3-attempt transient retry). `PC2` never writes directly to `PC1`'s relational DB or graph store.
- **Zero-Fabrication Guardrails:** Neither `PC1` nor `PC2` coerces `null` tariff rates to `0%`, `UNKNOWN` origins to `ORIGINATING`, or unparsed legal rules to `ELIGIBLE`.
- **Single-Host or Distributed Deployment:** Both services run co-located for local development (`localhost:8000` & `localhost:8100`) or on separate hosts via `PC1_BASE_URL` / `PC2_BASE_URL`.

---

## 3. Data & Knowledge Persistence Layer (`PC1`)

### 3.1 Relational Schema Inventory (`backend/app/database/models.py`)
TarrifIQ persists **34 normalized tables** in SQLite (`backend/data/tradelens.db`, PostgreSQL-compatible via SQLAlchemy):

| Domain | Core Tables | Verified Live Row Count | Purpose |
|---|---|---:|---|
| **Geography & Corridors** | `countries`, `customs_territories`, `trade_corridors`, `regulatory_authorities` | `4` countries | Sovereign ISO2, GB vs. XI Northern Ireland Windsor Framework regimes, 12 corridors |
| **HS Nomenclature** | `hs_versions`, `hs_classifications`, `hs_correlations` | Multi-version | WCO HS 2022–2028 nomenclature & correlation tables with effective dates |
| **Tariff Schedules** | `tariff_records`, `tariff_commitments`, `tariff_change_logs` | `22,892` current tariffs | MFN & preferential ad valorem/specific/compound rates, diffs, and snapshots |
| **Treaties & RoO** | `agreements`, `agreement_parties`, `origin_rules` | `2` FTAs, `416` PSRs | UK–India CETA (Annex 2A/3A), APTA (Bangkok Agreement), parsed PSR logic |
| **Manufacturing BOMs** | `products`, `boms`, `bom_components`, `suppliers`, `manufacturing_processes`, `catalog_components` | `272` BOMs, `1,924` parts, `791` MPN catalog | Multi-level/empirical BOMs + HuggingFace electronics catalog |
| **Restrictions & Controls** | `trade_restrictions`, `sanction_entries`, `export_control_items`, `regulatory_requirements` | `10` restrictions, `30,138` sanctions, `10,384` ECCNs, `42` reqs | UFLPA, Section 301, UN/OFAC/UK sanctions, US BIS CCL 15 CFR 774, BIS CRS, UKCA, UN 38.3 |
| **Compliance & Evidence** | `compliance_analyses`, `trade_decision_records`, `assessment_evidence`, `origin_certificates`, `currency_rates` | `36` decision records | Deterministic audit trail, certificates of origin, FX rates |
| **Provenance & Corpus** | `legal_documents`, `customs_notifications`, `data_sources`, `source_retrieval_logs`, `dataset_registry` | `28` docs, `9` feeds, `24` datasets | SHA-256 hashes, acquisition logs, licence/coverage-gap tracking |

### 3.2 Authoritative Data Acquisition (`backend/app/collectors/` & `backend/app/services/acquisition_manager.py`)
- **Automated REST APIs:** UK HMRC Trade Tariff API v2 (`GB` & `XI`), USITC HTS REST API (`hts.usitc.gov`), US eCFR API (`Titles 15, 16, 19, 21, 40, 47` incl. Part 774 XML), US Census Schedule B, WTO ePing/AllRTAs (`AllRTAs.xlsx`), UNESCAP APTA texts, UK DBT CETA PDFs, WCO HS 2022–2028 correlation tables, HuggingFace MPN catalog (`mdnh/electronic-components-supply-chain`).
- **Automated Portal Connectors (Respecting Access Controls):** India ICEGATE Playwright scraper (`india_icegate.py`), UN/OFAC/UK Sanctions collectors (`sanctions_collector.py`).
- **Strict Non-Bypass Policy:** CAPTCHA-protected or SSL/auth-gated portals (e.g., China `app.gjzwfw.gov.cn`, WCO Member HS 2022 files, unreachable `cbic.gov.in`) are never bypassed; `DatasetRegistry` explicitly records `BLOCKED_OR_RESTRICTED` or `COVERAGE_GAP`, exposes official CSV/XLSX/PDF manual import routes (`/api/sources/import-document`), and injects coverage gaps into every affected `TradeDecision`.

---

## 4. Formal Ontology & Knowledge Graph (`PC1`)

### 4.1 Ontology Specification (`backend/app/ontology/`)
TarrifIQ defines an explicit, machine-validated property graph schema exported across four synchronized artifacts:
- `tradelens_ontology.py` (Python runtime validator)
- `tradelens_ontology.json` (JSON Schema / property contracts)
- `tradelens_ontology.ttl` (OWL/RDF formal classes & properties)
- `tradelens_shapes.shacl.ttl` (SHACL cardinality & integrity shapes)

**27 Node Classes (13 Core + 14 Extended):**
- *Core (13):* `Country`, `TradeAgreement`, `TariffRate`, `CustomsNotification`, `Product`, `BOM`, `Component`, `Supplier`, `ManufacturingProcess`, `HSCode`, `RulesOfOrigin`, `LegalDocument`, `ComplianceAssessment`.
- *Extended (14):* `CustomsTerritory`, `TradeCorridor`, `TradeRestriction`, `Sanction`, `ProhibitedProduct`, `ImportLicence`, `ExportLicence`, `RegulatoryAuthority`, `OriginEvidence`, `CertificateOfOrigin`, `LegalClause`, `RegulationVersion`, `AdditionalDuty`, `TradeDecision`.

**22 Typed Directed Relationships:**
- `EXPORTS_TO`, `PARTY_TO`, `CONTAINS`, `APPLIES_TO`, `SUPPORTS`, `GOVERNED_BY`, `CLASSIFIED_UNDER`, `HAS_BOM`, `SUPPLIED_BY`, `ORIGINATES_IN`, `UNDERGOES`, `EVALUATES`, `APPLIES_RULE`, `RESTRICTED_BY`, `PROHIBITED_BY`, `REQUIRES_LICENCE`, `SUBJECT_TO_SANCTION`, `REQUIRES_DOCUMENT`, `HAS_EVIDENCE`, `SUPERSEDES`, `SUBJECT_TO_ADDITIONAL_DUTY`, `HAS_LEGAL_EXCEPTION`.

### 4.2 Graph Engine & Query Layer (`backend/app/knowledge_graph/`)
- **Dual-Backend Architecture (`neo4j_client.py`):** Connects to Neo4j Bolt when `NEO4J_ENABLED=true` and server is reachable; falls back deterministically to the synchronized persistent JSON/memory graph (`backend/data/processed/graph_fallback.json`, **4,754 nodes / 6,975 edges**).
- **Multi-Hop Traversal & Safety (`graph_queries.py`):**
  - Read-only parameterized Cypher queries (never executes LLM-generated Cypher).
  - Supports **nested BOM traversal with cycle detection** and component-value deduplication (`GET /api/graph/bom/{bom_id}/traverse`).
  - Reconstructs **multi-hop evidence paths** (`Product → HAS_BOM → BOM → CONTAINS → Component → ORIGINATES_IN → Country` joined with `TradeCorridor → GOVERNED_BY → TradeAgreement → CONTAINS → RulesOfOrigin → APPLIES_TO → HSCode`) exposed directly in `GET /api/graph/product/{id}`, `GET /api/graph/corridor`, and embedded inside `POST /api/compliance/trade-decision` (`knowledge_graph_subgraph`).

---

## 5. Deterministic Trade Decision & Compliance Engines (`PC1`)

Every legal determination, duty calculation, and counterfactual optimization executes strictly in Python with `Decimal` financial precision:

```mermaid
flowchart TD
  Req["TradeDecisionRequest (Corridor, HS, BOM, Date)"] --> Perm["assess_trade_permissibility()"]
  Perm -->|"Datasets, TradeRestrictions, ExportControls, Sanctions"| PermStat["Permissibility Status (PERMITTED / RESTRICTED_LICENCE_REQUIRED / PROHIBITED / INSUFFICIENT_DATA / HUMAN_REVIEW)"]
  Req --> FTA["run_compliance_analysis() + origin_rule_engine"]
  FTA -->|"WO / CTH / CTSH / CC / RVC (Build-Down, Build-Up, Net Cost, MaxNOM)"| FTAStat["FTA Qualification (ELIGIBLE / NOT_ELIGIBLE / NO_APPLICABLE_FTA / INSUFFICIENT_DATA / HUMAN_REVIEW)"]
  PermStat --> Matrix["7-Outcome Deterministic Decision Matrix"]
  FTAStat --> Matrix
  Matrix --> Duty["calculate_landed_cost() (Decimal: MFN vs Preferential, SWS, AIDC, IGST, VAT, Sec 301)"]
  FTAStat -->|"If NOT_ELIGIBLE"| Opt["SciPy MILP Alternative Sourcing Optimizer"]
  Opt --> MatrixOut["StructuredTradeAssessmentOut + KG Subgraph + Citations"]
  Duty --> MatrixOut
```

### 5.1 Deterministic Calculation Engines (`backend/app/compliance/`)
1. **Trade Permissibility & Decision Separation (`feasibility_service.py`):** Implements the 7-outcome matrix (`TRADE_POSSIBLE_WITH_PREFERENTIAL_DUTY`, `TRADE_POSSIBLE_WITH_STANDARD_DUTY`, `TRADE_POSSIBLE_WITH_NON_PREFERENTIAL_DUTY`, `TRADE_PROHIBITED`, `TRADE_CONDITIONAL_ON_AUTHORIZATION`, `TRADE_STATUS_UNDETERMINED`, `REQUIRES_HUMAN_REVIEW`). Guarantees that failing an FTA never marks trade as prohibited, and paying duty never overrides a ban.
2. **Rules-of-Origin & RVC Engine (`origin_rule_engine.py`, `rvc_calculator.py`, `tariff_shift_checker.py`):** Supports `BUILD_DOWN`, `BUILD_UP`, `MAX_NOM`, `NET_COST`, `WO` (Wholly Obtained), `CC` / `CTH` / `CTSH` tariff shifts, de minimis tolerances, simple assembly exclusions, and compound `AND`/`OR` rules. Respects unit-price × quantity vs. total line-item cost semantics and multi-currency normalization.
3. **Customs Duty & Landed Cost (`duty_calculator.py`):** Computes EXW vs. FOB vs. CIF customs bases using `Decimal` (`ROUND_HALF_UP`), handles India cascading taxes (`SWS = 10% of BCD`, `IGST` on `CIF + BCD + SWS/AIDC`), UK VAT (`20%` GB / Windsor Framework XI), US Section 301/232, and specific/compound duty notices.
4. **Counterfactual Sourcing Optimizer (`sourcing_optimizer.py`):** Uses **`scipy.optimize.milp`** to find the minimum lawful non-originating material (`VNM`) reduction or tariff-shift component substitution when a BOM fails qualification, and re-runs `evaluate_origin_rule()` on every counterfactual scenario before surfacing it.

---

## 6. Agentic GraphRAG & Local LLM Pipeline (`PC2`)

### 6.1 Legal Document Ingestion & Hybrid Vector Store (`pc2_ai/app/rag/`)
- **Legal-Aware Chunker (`chunker.py`):** Parses PDF/HTML/TXT/CSV/XLSX using PyMuPDF / pdfplumber / BeautifulSoup (`400–800` token target with `~100` token overlap) while preserving Article headers, Annex table rows + headers, HS code arrays, effective dates, and SHA-256 document provenance.
- **Persistent Hybrid Storage (`vector_store.py`, `embedder.py`):**
  - Local embeddings generated via Ollama `nomic-embed-text:latest` with content-hash SQLite deduplication cache (`embedding_cache.db`).
  - Indexed persistently into **FAISS (`IndexFlatIP` cosine similarity)** + **SQLite metadata & FTS5 full-text index** (`rag_chunks.db`, currently **41 official documents / 745 indexed chunks**). Reports explicit `backend="faiss_sqlite"`.
- **5-Stage Hybrid Retriever (`retriever.py`):**
  1. Dense semantic search (`FAISS`, top 30)
  2. Sparse exact-term search (`BM25Okapi` + FTS5 on HS codes, article numbers, annex titles, top 30)
  3. Strict metadata filtering (`agreement_id`, `country`, `effective_from/to <= assessment_date`, `document_type`)
  4. Reciprocal Rank Fusion (`RRF`, `k=60`)
  5. Cross-feature lexical + semantic + metadata reranker (`RERANKER_MODEL="hybrid_cross_feature"`)

### 6.2 13-Node LangGraph Workflow & Typed Tools (`pc2_ai/app/agent/graph.py`, `pc2_ai/app/tools/trade_tools.py`)

```mermaid
flowchart LR
  N1["1. Query Understanding"] --> N2["2. Entity Extraction"]
  N2 --> N3{"3. Input Validation"}
  N3 -->|"Missing Corridor"| N13["13. Evidence & Response Synthesis"]
  N3 -->|"Valid"| N4["4. HS Classification"]
  N4 --> N5["5. Corridor Resolution"]
  N5 --> N6["6. Prohibition & Sanctions"]
  N6 --> N7["7. Knowledge Graph Retrieval"]
  N7 --> N8["8. Hybrid RAG Retrieval"]
  N8 --> N9["9. Agreement & Rule Selection"]
  N9 --> N10["10. Deterministic Compliance"]
  N10 --> N11["11. Tariff & Landed Cost"]
  N11 --> N12["12. Lawful Sourcing Optimizer"]
  N12 --> N13
```

- **21 Registered Tools (`TOOL_CATALOG_NAMES`):** `resolve_country`, `resolve_customs_territory`, `classify_product`, `get_tariff_rates`, `get_trade_agreements`, `get_product_specific_rules`, `get_product_bom`, `get_component_origin`, `query_knowledge_graph`, `retrieve_legal_documents`, `check_trade_restrictions`, `check_sanctions`, `check_required_licences`, `calculate_rvc`, `calculate_maxnom`, `check_tariff_shift`, `evaluate_origin_eligibility`, `calculate_customs_duty`, `calculate_landed_cost`, `analyze_alternative_sourcing`, `generate_compliance_report`.
- **Deterministic Validation Audit (`_build_validation_audit`):** Compares corridor, HS code, permissibility/sanctions, FTA eligibility, MFN/landed cost, and RAG/KG chunk coverage deterministically to emit an unmistakable `VALID` / `CONDITIONAL` / `NOT VALID` verdict alongside Qwen's Markdown synthesis—eliminating LLM arithmetic errors or hallucinated approvals.
- **Prompt-Injection Defense (`prompts.py`):** All retrieved legal chunks and uploaded documents are wrapped cleanly via `wrap_untrusted_text()` as untrusted data blocks so uploaded PDFs cannot alter system directives or trigger unauthorized tool execution.
- **Fine-Tuning Pipeline (`pc2_ai/training/`):** `prepare_finetune_dataset.py` builds leak-free `train/val/test` JSONL splits grouped by agreement/chapter (`tradelens.db`); `train_qlora.py` implements QLoRA (`Transformers + PEFT + TRL + bitsandbytes`) targeting original Hugging Face weights + Ollama `Modelfile` export, cleanly marking status as `PENDING_EXECUTION_NO_CUDA_GPU_OR_QLORA_DEPS` when no CUDA GPU is attached (zero synthetic training metrics).

---

## 7. API Surface Summary

### PC1 Core Endpoints (`http://localhost:8000/api`)
- **System:** `GET /api/health`, `GET /api/countries`, `GET /api/dashboard/summary`
- **Tariffs & Sources:** `GET /api/tariffs/search`, `POST /api/tariffs/refresh`, `GET /api/tariffs/history`, `GET /api/sources/status`, `POST /api/sources/{source_id}/refresh`, `POST /api/sources/import-document`, `GET /api/sources/datasets`, `POST /api/sources/datasets/{dataset_id}/fetch`
- **BOM & Validation:** `POST /api/bom/upload`, `GET /api/bom/{bom_id}`, `PUT /api/bom/{bom_id}`, `GET /api/bom/{bom_id}/validate`, `POST /api/bom/{bom_id}/confirm-mapping`, `POST /api/bom/{bom_id}/revalidate`, `POST /api/bom/{bom_id}/enrich`, `POST /api/bom/requirements`, `GET /api/bom/catalog/components`
- **Compliance & Decisions:** `GET /api/compliance/corridors`, `POST /api/compliance/analyze`, `POST /api/compliance/trade-decision`, `GET /api/compliance/decisions`, `POST /api/compliance/rvc/preview`, `GET /api/compliance/restrictions`, `GET /api/compliance/sanctions`, `GET /api/compliance/{analysis_id}`, `GET /api/compliance/{analysis_id}/pdf`
- **Knowledge Graph & Ontology:** `GET /api/graph/product/{product_id}`, `GET /api/graph/corridor`, `GET /api/graph/node/{node_id}`, `GET /api/graph/bom/{bom_id}/traverse`, `GET /api/graph/paths`, `GET /api/graph/restrictions`, `GET /api/graph/historical-regulations`, `GET /api/graph/validate`, `GET /api/graph/ontology`, `POST /api/graph/rebuild`
- **Agreements, HS & Evidence:** `GET /api/agreements/{agreement_id}/rules`, `GET /api/agreements/{agreement_id}/commitments`, `GET /api/hs/versions`, `GET /api/hs/classifications`, `GET /api/hs/correlations`, `GET /api/currency/rates`, `GET /api/evidence`, `POST /api/evidence/upload`

### PC2 AI & GraphRAG Endpoints (`http://localhost:8100/ai/v1`)
- `GET /ai/v1/health` (Ollama + PC1 + FAISS vector store telemetry)
- `POST /ai/v1/chat` & `POST /ai/v1/chat/stream` (SSE real-time LangGraph step traces + `validation_audit` + `trade_decision`)
- `GET /ai/v1/conversations/{session_id}` (Persistent multi-turn SQLite history)
- `POST /ai/v1/rag/sync`, `POST /ai/v1/rag/ingest`, `POST /ai/v1/rag/search`
- `GET /ai/v1/benchmarks` (Knowledge Forge evaluation metrics)

---

## 8. Frontend Architecture (`frontend/src/`)

Built in **React 18 + TypeScript + Vite (`:5173`)** using a custom **Carbon-Obsidian Swiss Studio** design system (`Space Grotesk`, `Plus Jakarta Sans`, `JetBrains Mono` with `tabular-nums`, `#07080a` / `#0c0e12` surfaces, `1px` structural hairlines):

- **Overview (`/` — `Dashboard.tsx`):** Hairline KPI strip, 4-authority status matrix, recent assessments, and tariff schedule diff log.
- **FTA & Compliance Studio (`/compliance` — `ComplianceReport.tsx`):** Corridor & BOM selector, inline CSV/XLSX upload & sample BOM generator, **Green 1-Line API Result Summary**, clean `[TARRIFIQ CORRIDOR AUDIT REQUEST]` prompt generator, live **Valid / Conditional / Not Valid** RAG Audit Scorecard, interactive Knowledge Graph diagram, and PDF/JSON export.
- **AI Trade Decision Copilot (`/copilot` — `AICopilot.tsx`):** Persistent split-pane console with SSE stage streaming, filter-locking, PDF/BOM ingestion, and 4 structured assessment tabs (`Duty & Landed Cost`, `Rules & Sourcing`, `Knowledge Graph`, `Evidence`).
- **Knowledge Graph Explorer (`/graph` — `KnowledgeGraph.tsx` & `KnowledgeGraphDiagram.tsx`):** Reusable 6-column topological SVG canvas with **Cubic Bézier curves**, architectural card-pill nodes, drag-to-pan, zoom controls, node spotlight dimming, and multi-hop path inspector across `Per-Product`, `Bilateral Trade`, and `Overview` modes.
- **BOM Analyzer (`/bom`), Tariff Schedules (`/tariffs`), Data Registry (`/sources`), KG Benchmark (`/evaluation`):** Complete spreadsheet validation/mapping workbench, multi-country tariff search, SHA-256 dataset telemetry, and ablation charts.

---

## 9. Knowledge Forge Evaluation & Testing Results

### 9.1 Controlled Benchmark (`benchmarks/results/knowledge_forge_eval_summary.json` — 32 Scenarios)
Evaluated across identical underlying legal/tariff fixtures with `qwen2.5:1.5b`:

| Configuration | Permissibility Acc | FTA Eligibility Acc | Decision Acc | Multi-Hop Acc | Evidence Completeness | Unsupported Claim Rate | Avg Latency |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Config A:** Direct Qwen (`qwen2.5:1.5b`) | 12.5% | 9.4% | 12.5% | 0.0% | 0.0% | 87.5% | 2,970 ms |
| **Config B:** Hybrid RAG (`FAISS + BM25`) | 0.0% | 6.2% | 0.0% | 0.0% | 100.0% | 0.0% | 5,362 ms |
| **Config C:** Hybrid RAG + KG | 56.2% | 6.2% | 56.2% | 100.0% | 100.0% | 0.0% | 7,211 ms |
| **Config D:** Full System (RAG + KG + Deterministic Engine) | **81.2%** | **90.6%** | **87.5%** | **96.3%** | **100.0%** | **0.0%** | **801 ms** |

**Strict KG Ablation (Hybrid RAG + Deterministic Tools, With vs. Without KG):**
- **Without KG:** Decision Accuracy `87.5%`, Multi-Hop Reasoning Accuracy **`0.0%`**, Avg Latency `2,946 ms`.
- **With KG:** Decision Accuracy `87.5%`, Multi-Hop Reasoning Accuracy **`100.0%`**, Avg Latency `3,686 ms`.

### 9.2 Automated Verification Suite (`backend/tests/`)
- **42 / 42 pytest integration & unit tests passing**, explicitly guarding: failing FTA still permits standard MFN duty; prohibited products cannot be cleared via duty payment; missing tariffs never default to `0%`; unknown origins block `ELIGIBLE` claims; expired/pre-EIF agreements are excluded; prompt injection & arbitrary Cypher execution are blocked; SHACL/ontology shapes and nested BOM cycle detection pass.
- **Frontend Verification:** `tsc && vite build` compiles cleanly with 0 TypeScript errors (`1,593` modules).

---

## 10. Local Deployment & Restart Runbook

Ensure four local processes are running cleanly:

```powershell
# 1. Local Ollama Inference Server (:11434)
ollama serve

# 2. PC1 Authoritative Core, KG & Compliance Engine (:8000)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000

# 3. PC2 Agentic LangGraph & Hybrid RAG Service (:8100)
.\.venv\Scripts\python.exe -m uvicorn pc2_ai.app.main:app --host 0.0.0.0 --port 8100

# 4. Carbon-Obsidian Frontend UI (:5173)
cd frontend; npm run dev
```

*(Note: After running `pytest backend/tests`, restore the full production Knowledge Graph snapshot via `rebuild_knowledge_graph` or `POST /api/graph/rebuild` so `graph_fallback.json` reflects all `4,754+` nodes from `tradelens.db`.)*
