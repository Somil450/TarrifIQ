"""Machine-readable TradeLens / TarrifIQ Ontology (Typed Python + JSON Schema + OWL/RDF + SHACL validation)."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple
from rdflib import Graph, Literal, Namespace, RDF, RDFS, OWL, XSD
from pyshacl import validate as shacl_validate

ONTOLOGY_DIR = Path(__file__).resolve().parent
TL_NS = Namespace("https://tarrifiq.org/ontology#")
SH_NS = Namespace("http://www.w3.org/ns/shacl#")


@dataclass(frozen=True)
class NodeClassSpec:
    name: str
    category: str  # CORE | EXTENDED
    required_properties: Tuple[str, ...]
    optional_properties: Tuple[str, ...] = ()
    description: str = ""


@dataclass(frozen=True)
class RelationshipSpec:
    rel_type: str
    category: str  # CORE | EXTENDED
    allowed_pairs: Tuple[Tuple[str, str], ...]
    required_properties: Tuple[str, ...] = ()
    description: str = ""


CORE_NODE_CLASSES: List[NodeClassSpec] = [
    NodeClassSpec("Country", "CORE", ("iso2", "name"), ("authority",), "Sovereign trading country (IN, CN, GB, US, etc.)"),
    NodeClassSpec("TradeAgreement", "CORE", ("name", "status"), ("short_name", "agreement_type", "entry_into_force"), "FTA or PTA such as UK_INDIA_CETA or APTA_PSA"),
    NodeClassSpec("TariffRate", "CORE", ("importing_country", "duty_type"), ("exporting_country", "mfn_rate", "preferential_rate", "verification_status"), "Normalized tariff snapshot"),
    NodeClassSpec("CustomsNotification", "CORE", ("number", "title"), ("country_code", "effective_from"), "Official customs notification or Federal Register rule"),
    NodeClassSpec("Product", "CORE", ("name", "hs_code"), ("category", "source"), "Traded manufactured product"),
    NodeClassSpec("BOM", "CORE", ("name", "hs_code"), ("currency", "value"), "Bill of Materials header"),
    NodeClassSpec("Component", "CORE", ("name",), ("hs_code", "origin_status", "cost", "mass_g", "currency"), "BOM component or sub-assembly"),
    NodeClassSpec("Supplier", "CORE", ("name",), ("country",), "Component vendor or manufacturer"),
    NodeClassSpec("ManufacturingProcess", "CORE", ("name",), ("location_country", "is_simple_assembly"), "Manufacturing or substantial transformation step"),
    NodeClassSpec("HSCode", "CORE", ("code",), ("description", "hs_version"), "WCO Harmonized System classification node"),
    NodeClassSpec("RulesOfOrigin", "CORE", ("rule_id", "rule_type"), ("hs_prefix", "rvc_threshold", "tariff_shift_level", "legal_text", "verification_status"), "Product-Specific Rule of Origin"),
    NodeClassSpec("LegalDocument", "CORE", ("title",), ("url", "type", "sha256"), "Official treaty, annex, or regulatory publication"),
    NodeClassSpec("ComplianceAssessment", "CORE", ("outcome", "route", "hs_code"), ("agreement_id",), "Deterministic RoO assessment record"),
]

EXTENDED_NODE_CLASSES: List[NodeClassSpec] = [
    NodeClassSpec("CustomsTerritory", "EXTENDED", ("territory_code", "name"), ("country_iso2", "regulatory_regime"), "Customs territory e.g. GB vs XI Northern Ireland"),
    NodeClassSpec("TradeCorridor", "EXTENDED", ("corridor_id", "exporting_country", "importing_country"), ("has_active_fta", "primary_agreement_id"), "Directional export->import corridor"),
    NodeClassSpec("TradeRestriction", "EXTENDED", ("restriction_id", "restriction_type", "title"), ("country", "jurisdiction", "legal_status", "source_url"), "Regulatory restriction, certification, or quota"),
    NodeClassSpec("Sanction", "EXTENDED", ("entry_id", "list_name", "entity_name"), ("program_or_regime", "source_url"), "Official sanctions list designation"),
    NodeClassSpec("ProhibitedProduct", "EXTENDED", ("restriction_id", "title"), ("hs_prefixes", "country"), "Product subject to verified import/export prohibition"),
    NodeClassSpec("ImportLicence", "EXTENDED", ("licence_name",), ("authority", "country"), "Mandatory import licence, permit, or registration"),
    NodeClassSpec("ExportLicence", "EXTENDED", ("licence_name",), ("authority", "country"), "Mandatory export licence or dual-use authorization"),
    NodeClassSpec("RegulatoryAuthority", "EXTENDED", ("authority_id", "short_name", "country"), ("name", "portal_url"), "Competent customs or regulatory authority"),
    NodeClassSpec("OriginEvidence", "EXTENDED", ("evidence_type", "summary"), ("source_table",), "Linked compliance verification evidence"),
    NodeClassSpec("CertificateOfOrigin", "EXTENDED", ("cert_id", "document_name", "country"), ("certificate_type", "issue_date"), "Origin declaration or Certificate of Origin"),
    NodeClassSpec("LegalClause", "EXTENDED", ("clause_id", "article_reference"), ("legal_text", "page_number"), "Specific treaty article or headnote clause"),
    NodeClassSpec("RegulationVersion", "EXTENDED", ("version_id", "legal_status"), ("effective_from", "effective_to"), "Temporal version of a regulation or HS schedule"),
    NodeClassSpec("AdditionalDuty", "EXTENDED", ("duty_name", "country"), ("rate_text", "legal_basis"), "SWS, AIDC, IGST, Section 301, AD/CVD or safeguard charge"),
    NodeClassSpec("TradeDecision", "EXTENDED", ("decision_id", "final_trade_decision"), ("trade_permissibility_status", "fta_qualification_status"), "Full structured trade feasibility & duty decision"),
]

ALL_NODE_CLASSES: Dict[str, NodeClassSpec] = {c.name: c for c in [*CORE_NODE_CLASSES, *EXTENDED_NODE_CLASSES]}

RELATIONSHIP_SPECS: List[RelationshipSpec] = [
    # Existing core relationships preserved verbatim
    RelationshipSpec("EXPORTS_TO", "CORE", (("Country", "Country"), ("CustomsTerritory", "CustomsTerritory")), ("route",), "Directional export corridor"),
    RelationshipSpec("PARTY_TO", "CORE", (("Country", "TradeAgreement"), ("CustomsTerritory", "TradeAgreement")), (), "Country is party to FTA/PTA"),
    RelationshipSpec("CONTAINS", "CORE", (("TradeAgreement", "RulesOfOrigin"), ("BOM", "Component"), ("Component", "Component"), ("LegalDocument", "LegalClause")), (), "Containment / nested hierarchy"),
    RelationshipSpec("APPLIES_TO", "CORE", (("RulesOfOrigin", "HSCode"), ("TariffRate", "HSCode"), ("TariffRate", "Country"), ("TradeRestriction", "HSCode"), ("TradeRestriction", "Country"), ("ProhibitedProduct", "HSCode")), (), "Scope applicability"),
    RelationshipSpec("SUPPORTS", "CORE", (("LegalDocument", "RulesOfOrigin"), ("LegalDocument", "TradeRestriction"), ("LegalClause", "RulesOfOrigin"), ("OriginEvidence", "ComplianceAssessment")), (), "Legal or documentary support"),
    RelationshipSpec("GOVERNED_BY", "CORE", (("TariffRate", "TradeAgreement"), ("TradeCorridor", "TradeAgreement"), ("CustomsTerritory", "RegulatoryAuthority"), ("TradeRestriction", "RegulatoryAuthority")), (), "Governing instrument or authority"),
    RelationshipSpec("CLASSIFIED_UNDER", "CORE", (("Product", "HSCode"), ("Component", "HSCode")), (), "HS classification mapping"),
    RelationshipSpec("HAS_BOM", "CORE", (("Product", "BOM"),), (), "Product has Bill of Materials"),
    RelationshipSpec("SUPPLIED_BY", "CORE", (("Component", "Supplier"),), (), "Component sourced from supplier"),
    RelationshipSpec("ORIGINATES_IN", "CORE", (("Component", "Country"), ("Product", "Country")), (), "Verified legal country of origin"),
    RelationshipSpec("UNDERGOES", "CORE", (("Component", "ManufacturingProcess"), ("Product", "ManufacturingProcess")), (), "Undergoes manufacturing process"),
    RelationshipSpec("EVALUATES", "CORE", (("ComplianceAssessment", "Product"), ("TradeDecision", "Product")), (), "Assessment evaluates product"),
    RelationshipSpec("APPLIES_RULE", "CORE", (("ComplianceAssessment", "RulesOfOrigin"), ("TradeDecision", "RulesOfOrigin")), (), "Assessment applies RoO"),
    # Extended semantic relationships
    RelationshipSpec("RESTRICTED_BY", "EXTENDED", (("Product", "TradeRestriction"), ("HSCode", "TradeRestriction"), ("TradeCorridor", "TradeRestriction")), (), "Subject to regulatory restriction"),
    RelationshipSpec("PROHIBITED_BY", "EXTENDED", (("Product", "ProhibitedProduct"), ("HSCode", "ProhibitedProduct"), ("TradeCorridor", "ProhibitedProduct")), (), "Subject to legal prohibition"),
    RelationshipSpec("REQUIRES_LICENCE", "EXTENDED", (("TradeRestriction", "ImportLicence"), ("TradeRestriction", "ExportLicence"), ("ProhibitedProduct", "ImportLicence"), ("ProhibitedProduct", "ExportLicence"), ("HSCode", "ImportLicence"), ("HSCode", "ExportLicence")), (), "Requires import or export licence/registration"),
    RelationshipSpec("SUBJECT_TO_SANCTION", "EXTENDED", (("Country", "Sanction"), ("Supplier", "Sanction"), ("TradeCorridor", "Sanction")), (), "Subject to official sanctions regime"),
    RelationshipSpec("REQUIRES_DOCUMENT", "EXTENDED", (("TradeRestriction", "LegalDocument"), ("RulesOfOrigin", "CertificateOfOrigin"), ("TradeDecision", "CertificateOfOrigin")), (), "Requires documentary proof"),
    RelationshipSpec("HAS_EVIDENCE", "EXTENDED", (("BOM", "CertificateOfOrigin"), ("Component", "CertificateOfOrigin"), ("ComplianceAssessment", "OriginEvidence"), ("TradeDecision", "OriginEvidence")), (), "Backed by origin/compliance evidence"),
    RelationshipSpec("SUPERSEDES", "EXTENDED", (("RegulationVersion", "RegulationVersion"), ("HSCode", "HSCode"), ("TariffRate", "TariffRate")), (), "Newer version supersedes prior version"),
    RelationshipSpec("SUBJECT_TO_ADDITIONAL_DUTY", "EXTENDED", (("HSCode", "AdditionalDuty"), ("TradeCorridor", "AdditionalDuty"), ("TariffRate", "AdditionalDuty")), (), "Additional duty, tax, or trade remedy applies"),
    RelationshipSpec("HAS_LEGAL_EXCEPTION", "EXTENDED", (("RulesOfOrigin", "LegalClause"), ("TradeRestriction", "LegalClause")), (), "De minimis, exclusion, or legal exception clause"),
]

ALL_RELATIONSHIPS: Dict[str, RelationshipSpec] = {r.rel_type: r for r in RELATIONSHIP_SPECS}


def validate_graph_against_ontology(graph_payload: Dict[str, Any]) -> Dict[str, Any]:
    """Validate an exported graph dict ({nodes, edges}) against class, property, and domain/range constraints."""
    nodes = graph_payload.get("nodes", [])
    edges = graph_payload.get("edges", [])
    nodes_by_id = {n["id"]: n for n in nodes}

    unknown_labels: List[str] = []
    missing_props: List[Dict[str, Any]] = []
    unknown_rels: List[str] = []
    invalid_edge_pairs: List[Dict[str, Any]] = []

    for n in nodes:
        lbl = n.get("label")
        spec = ALL_NODE_CLASSES.get(lbl)
        if not spec:
            unknown_labels.append(f"{n.get('id')}:{lbl}")
            continue
        props = n.get("properties") or {}
        for rp in spec.required_properties:
            if props.get(rp) is None or props.get(rp) == "":
                missing_props.append({"node_id": n.get("id"), "label": lbl, "missing_property": rp})

    for e in edges:
        rtype = e.get("type")
        spec = ALL_RELATIONSHIPS.get(rtype)
        if not spec:
            unknown_rels.append(rtype)
            continue
        src = nodes_by_id.get(e.get("source"))
        dst = nodes_by_id.get(e.get("target"))
        if src and dst:
            pair = (src.get("label"), dst.get("label"))
            if pair not in spec.allowed_pairs:
                invalid_edge_pairs.append({"edge": e.get("key"), "pair": pair, "allowed": spec.allowed_pairs})

    valid = not (unknown_labels or missing_props or unknown_rels or invalid_edge_pairs)
    return {
        "valid": valid,
        "nodes_checked": len(nodes),
        "edges_checked": len(edges),
        "unknown_labels": unknown_labels[:20],
        "missing_required_properties": missing_props[:20],
        "unknown_relationships": list(set(unknown_rels)),
        "invalid_edge_pairs": invalid_edge_pairs[:20],
    }


def export_ontology_artifacts() -> Dict[str, str]:
    """Export machine-readable JSON Schema, OWL/RDF Turtle, and SHACL shapes files, and validate SHACL."""
    ONTOLOGY_DIR.mkdir(parents=True, exist_ok=True)

    # 1. JSON specification
    json_spec = {
        "ontology_name": "TarrifIQ / TradeLens Trade Compliance Ontology",
        "version": "2.0.0",
        "node_classes": [
            {
                "name": c.name,
                "category": c.category,
                "required_properties": list(c.required_properties),
                "optional_properties": list(c.optional_properties),
                "description": c.description,
            }
            for c in ALL_NODE_CLASSES.values()
        ],
        "relationships": [
            {
                "rel_type": r.rel_type,
                "category": r.category,
                "allowed_pairs": [list(p) for p in r.allowed_pairs],
                "required_properties": list(r.required_properties),
                "description": r.description,
            }
            for r in RELATIONSHIP_SPECS
        ],
    }
    json_path = ONTOLOGY_DIR / "tradelens_ontology.json"
    json_path.write_text(json.dumps(json_spec, indent=2), encoding="utf-8")

    # 2. OWL/RDF Turtle
    g = Graph()
    g.bind("tl", TL_NS)
    g.bind("owl", OWL)
    g.bind("rdfs", RDFS)
    g.add((TL_NS.TradeLensOntology, RDF.type, OWL.Ontology))
    g.add((TL_NS.TradeLensOntology, RDFS.label, Literal("TarrifIQ Trade Compliance Ontology v2.0")))

    for cls in ALL_NODE_CLASSES.values():
        c_uri = TL_NS[cls.name]
        g.add((c_uri, RDF.type, OWL.Class))
        g.add((c_uri, RDFS.label, Literal(cls.name)))
        g.add((c_uri, RDFS.comment, Literal(cls.description)))
        for prop in cls.required_properties + cls.optional_properties:
            p_uri = TL_NS[prop]
            g.add((p_uri, RDF.type, OWL.DatatypeProperty))

    for rel in RELATIONSHIP_SPECS:
        r_uri = TL_NS[rel.rel_type]
        g.add((r_uri, RDF.type, OWL.ObjectProperty))
        g.add((r_uri, RDFS.label, Literal(rel.rel_type)))
        g.add((r_uri, RDFS.comment, Literal(rel.description)))

    owl_path = ONTOLOGY_DIR / "tradelens_ontology.ttl"
    g.serialize(destination=str(owl_path), format="turtle")

    # 3. SHACL Shapes Turtle
    sg = Graph()
    sg.bind("tl", TL_NS)
    sg.bind("sh", SH_NS)
    sg.bind("xsd", XSD)
    for cls in ALL_NODE_CLASSES.values():
        shape_uri = TL_NS[f"{cls.name}Shape"]
        sg.add((shape_uri, RDF.type, SH_NS.NodeShape))
        sg.add((shape_uri, SH_NS.targetClass, TL_NS[cls.name]))
        for idx, prop in enumerate(cls.required_properties):
            bnode = TL_NS[f"{cls.name}_prop_{idx}_{prop}"]
            sg.add((shape_uri, SH_NS.property, bnode))
            sg.add((bnode, SH_NS.path, TL_NS[prop]))
            sg.add((bnode, SH_NS.minCount, Literal(1, datatype=XSD.integer)))

    shacl_path = ONTOLOGY_DIR / "tradelens_shapes.shacl.ttl"
    sg.serialize(destination=str(shacl_path), format="turtle")

    return {
        "json_path": str(json_path),
        "owl_path": str(owl_path),
        "shacl_path": str(shacl_path),
    }


def validate_sample_rdf_with_shacl(graph_payload: Dict[str, Any], limit_nodes: int = 80) -> Dict[str, Any]:
    """Convert a subgraph into RDF triples and validate it against the SHACL shapes using pyshacl."""
    shacl_path = ONTOLOGY_DIR / "tradelens_shapes.shacl.ttl"
    if not shacl_path.exists():
        export_ontology_artifacts()
    shapes_g = Graph().parse(str(shacl_path), format="turtle")

    dg = Graph()
    dg.bind("tl", TL_NS)
    for n in (graph_payload.get("nodes") or [])[:limit_nodes]:
        lbl = n.get("label")
        if lbl not in ALL_NODE_CLASSES:
            continue
        safe_id = "".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in n["id"])
        n_uri = TL_NS[f"node_{safe_id}"]
        dg.add((n_uri, RDF.type, TL_NS[lbl]))
        for k, v in (n.get("properties") or {}).items():
            if v is not None and v != "":
                dg.add((n_uri, TL_NS[k], Literal(str(v))))

    conforms, _res_graph, res_text = shacl_validate(dg, shacl_graph=shapes_g, inference="none")
    return {"conforms": bool(conforms), "triples_checked": len(dg), "report": res_text[:800]}
