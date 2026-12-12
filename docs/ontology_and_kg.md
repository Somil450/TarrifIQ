# TarrifIQ / TradeLens Ontology & Knowledge Graph Specification (v2.0)

## Machine-Readable Artifacts
- Typed Python & Validators: `backend/app/ontology/tradelens_ontology.py`
- JSON Specification: `backend/app/ontology/tradelens_ontology.json`
- OWL/RDF Ontology (Turtle): `backend/app/ontology/tradelens_ontology.ttl`
- SHACL Shapes (validated via `pyshacl`): `backend/app/ontology/tradelens_shapes.shacl.ttl`

## Node Classes (27 Total: 13 Core + 14 Extended)
### Core Classes (Preserved)
`Country`, `TradeAgreement`, `TariffRate`, `CustomsNotification`, `Product`, `BOM`, `Component`, `Supplier`, `ManufacturingProcess`, `HSCode`, `RulesOfOrigin`, `LegalDocument`, `ComplianceAssessment`

### Extended Trade Intelligence Classes
`CustomsTerritory`, `TradeCorridor`, `TradeRestriction`, `Sanction`, `ProhibitedProduct`, `ImportLicence`, `ExportLicence`, `RegulatoryAuthority`, `OriginEvidence`, `CertificateOfOrigin`, `LegalClause`, `RegulationVersion`, `AdditionalDuty`, `TradeDecision`

## Relationships (22 Total: 13 Core + 9 Extended)
### Core Relationships (Preserved)
`EXPORTS_TO`, `PARTY_TO`, `CONTAINS`, `APPLIES_TO`, `SUPPORTS`, `GOVERNED_BY`, `CLASSIFIED_UNDER`, `HAS_BOM`, `SUPPLIED_BY`, `ORIGINATES_IN`, `UNDERGOES`, `EVALUATES`, `APPLIES_RULE`

### Extended Semantic Relationships
`RESTRICTED_BY`, `PROHIBITED_BY`, `REQUIRES_LICENCE`, `SUBJECT_TO_SANCTION`, `REQUIRES_DOCUMENT`, `HAS_EVIDENCE`, `SUPERSEDES`, `SUBJECT_TO_ADDITIONAL_DUTY`, `HAS_LEGAL_EXCEPTION`

## Multi-Hop Graph Traversal & Safety
- Nested BOM traversal with cycle detection & component-value deduplication (`GET /api/graph/bom/{bom_id}/traverse`)
- Evidence path reconstruction (`GET /api/graph/paths`)
- Ontology & SHACL validation (`GET /api/graph/validate?run_shacl=true`)
- Strict allowlisted read-only parameterized Cypher templates (`execute_readonly_cypher_template`); arbitrary LLM-generated Cypher is rejected.
