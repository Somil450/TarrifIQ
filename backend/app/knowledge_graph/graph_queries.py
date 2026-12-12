"""Multi-hop Knowledge Graph query engine: nested BOM traversal, cycle detection, restriction/rule discovery & provenance."""

from typing import Any, Dict, List, Optional, Set, Tuple
from app.knowledge_graph.neo4j_client import KnowledgeGraphClient, graph_client
from app.ontology.tradelens_ontology import validate_graph_against_ontology

READONLY_CYPHER_TEMPLATES: Dict[str, str] = {
    "product_bom_origins": (
        "MATCH (p:Product)-[:HAS_BOM]->(b:BOM)-[:CONTAINS*1..4]->(c:Component) "
        "OPTIONAL MATCH (c)-[:ORIGINATES_IN]->(orig:Country) "
        "OPTIONAL MATCH (c)-[:CLASSIFIED_UNDER]->(hs:HSCode) "
        "WHERE p.node_id = $node_id "
        "RETURN p, b, c, orig, hs LIMIT 100"
    ),
    "corridor_agreements_and_rules": (
        "MATCH (e:Country {iso2: $exp})-[:PARTY_TO]->(fta:TradeAgreement)<-[:PARTY_TO]-(i:Country {iso2: $imp}) "
        "OPTIONAL MATCH (fta)-[:CONTAINS]->(r:RulesOfOrigin)-[:APPLIES_TO]->(hs:HSCode) "
        "WHERE hs.code STARTS WITH $hs_prefix "
        "RETURN fta, r, hs LIMIT 50"
    ),
    "hs_restrictions_and_licences": (
        "MATCH (hs:HSCode)-[rel:RESTRICTED_BY|PROHIBITED_BY]->(res) "
        "OPTIONAL MATCH (res)-[:REQUIRES_LICENCE]->(lic) "
        "WHERE hs.code STARTS WITH $hs_prefix "
        "RETURN hs, type(rel) AS rel_type, res, lic LIMIT 50"
    ),
}


def _load_full_index(client: KnowledgeGraphClient) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    full = client.get_full_graph(limit_nodes=5000)
    nodes_by_id = {n["id"]: n for n in full["nodes"]}
    return full, nodes_by_id, full["edges"]


def traverse_nested_bom(
    bom_or_product_id: str,
    client: KnowledgeGraphClient = graph_client,
) -> Dict[str, Any]:
    """
    Traverse Product -> BOM -> Component (including nested sub-components) with cycle detection
    and component-value deduplication.
    """
    full, nodes_by_id, edges = _load_full_index(client)
    root_bom = None
    for cand in [bom_or_product_id, f"bom:{bom_or_product_id}"]:
        if cand in nodes_by_id and nodes_by_id[cand]["label"] == "BOM":
            root_bom = cand
            break
    if not root_bom:
        prod_id = bom_or_product_id if bom_or_product_id.startswith("product:") else f"product:{bom_or_product_id}"
        for e in edges:
            if e["source"] == prod_id and e["type"] == "HAS_BOM":
                root_bom = e["target"]
                break

    if not root_bom:
        return {"bom_id": bom_or_product_id, "components": [], "cycles_detected": [], "deduplicated_total_cost": 0.0}

    visited_components: Set[str] = set()
    cycles_detected: List[str] = []
    components_out: List[Dict[str, Any]] = []
    dedup_cost = 0.0

    def _dfs(node_id: str, path: Set[str], depth: int) -> None:
        nonlocal dedup_cost
        for e in edges:
            if e["source"] == node_id and e["type"] == "CONTAINS":
                child_id = e["target"]
                if child_id in path:
                    cycles_detected.append(f"{node_id} -> {child_id}")
                    continue
                if child_id in visited_components:
                    # Value deduplication: do not double-count shared sub-component cost
                    continue
                visited_components.add(child_id)
                cnode = nodes_by_id.get(child_id, {})
                props = cnode.get("properties", {})
                cost_val = props.get("cost")
                if isinstance(cost_val, (int, float)):
                    dedup_cost += float(cost_val)

                origin_country = None
                for oe in edges:
                    if oe["source"] == child_id and oe["type"] == "ORIGINATES_IN":
                        origin_country = nodes_by_id.get(oe["target"], {}).get("properties", {}).get("iso2")
                        break

                components_out.append(
                    {
                        "node_id": child_id,
                        "depth": depth,
                        "name": props.get("name"),
                        "hs_code": props.get("hs_code"),
                        "origin_status": props.get("origin_status"),
                        "origin_country": origin_country,
                        "cost": cost_val,
                        "currency": props.get("currency"),
                    }
                )
                _dfs(child_id, path | {child_id}, depth + 1)

    _dfs(root_bom, {root_bom}, 1)
    return {
        "backend": full["backend"],
        "bom_node_id": root_bom,
        "components": components_out,
        "cycles_detected": cycles_detected,
        "deduplicated_total_cost": round(dedup_cost, 2),
    }


def discover_agreements_and_rules(
    exporting_country: str,
    importing_country: str,
    hs_code: str,
    client: KnowledgeGraphClient = graph_client,
) -> Dict[str, Any]:
    """Graph traversal for TradeAgreement(s) between two countries and RulesOfOrigin matching HS prefix."""
    _full, nodes_by_id, edges = _load_full_index(client)
    exp_node = f"country:{exporting_country.upper()}"
    imp_node = f"country:{importing_country.upper()}"
    hs_digits = "".join(ch for ch in (hs_code or "") if ch.isdigit())

    exp_ftas = {e["target"] for e in edges if e["source"] == exp_node and e["type"] == "PARTY_TO"}
    imp_ftas = {e["target"] for e in edges if e["source"] == imp_node and e["type"] == "PARTY_TO"}
    shared_ftas = sorted(exp_ftas & imp_ftas)

    agreements = []
    matched_rules = []
    for fta_id in shared_ftas:
        fnode = nodes_by_id.get(fta_id, {})
        agreements.append({"node_id": fta_id, **fnode.get("properties", {})})
        for e in edges:
            if e["source"] == fta_id and e["type"] == "CONTAINS":
                rnode = nodes_by_id.get(e["target"], {})
                if rnode.get("label") != "RulesOfOrigin":
                    continue
                rprops = rnode.get("properties", {})
                pfx = "".join(ch for ch in str(rprops.get("hs_prefix") or "") if ch.isdigit())
                if pfx and hs_digits.startswith(pfx):
                    supporting_docs = [
                        nodes_by_id.get(se["source"], {}).get("properties", {})
                        for se in edges
                        if se["target"] == e["target"] and se["type"] == "SUPPORTS"
                    ]
                    exceptions = [
                        nodes_by_id.get(he["target"], {}).get("properties", {})
                        for he in edges
                        if he["source"] == e["target"] and he["type"] == "HAS_LEGAL_EXCEPTION"
                    ]
                    matched_rules.append(
                        {
                            "node_id": e["target"],
                            "prefix_len": len(pfx),
                            **rprops,
                            "supporting_documents": supporting_docs,
                            "legal_exceptions": exceptions,
                        }
                    )
    matched_rules.sort(key=lambda r: (r["prefix_len"], 1 if r.get("verification_status") == "HUMAN_VERIFIED" else 0), reverse=True)
    return {"agreements": agreements, "rules": matched_rules}


def discover_restrictions_and_sanctions(
    hs_code: str,
    exporting_country: str,
    importing_country: str,
    import_jurisdiction: Optional[str] = None,
    client: KnowledgeGraphClient = graph_client,
) -> Dict[str, Any]:
    """Traverse TradeRestriction, ProhibitedProduct, ImportLicence/ExportLicence, AdditionalDuty, and Sanction nodes."""
    _full, nodes_by_id, edges = _load_full_index(client)
    hs_digits = "".join(ch for ch in (hs_code or "") if ch.isdigit())
    exp = exporting_country.upper()
    imp = importing_country.upper()
    jur = (import_jurisdiction or imp).upper()

    restrictions: List[Dict[str, Any]] = []
    licences: List[Dict[str, Any]] = []
    additional_duties: List[Dict[str, Any]] = []
    sanctions: List[Dict[str, Any]] = []

    for nid, n in nodes_by_id.items():
        lbl = n.get("label")
        props = n.get("properties", {})
        if lbl in {"TradeRestriction", "ProhibitedProduct"}:
            c = (props.get("country") or "").upper()
            njur = (props.get("jurisdiction") or c).upper()
            if c not in {exp, imp}:
                continue
            if c == imp and njur not in {imp, jur, "GB+XI", "NATIONAL"}:
                continue
            prefixes = [p.strip() for p in str(props.get("hs_prefixes") or "").split(",") if p.strip()]
            if not prefixes or any(hs_digits.startswith(p) for p in prefixes):
                restrictions.append({"node_id": nid, "label": lbl, **props})
                for le in edges:
                    if le["source"] == nid and le["type"] == "REQUIRES_LICENCE":
                        lic_node = nodes_by_id.get(le["target"], {})
                        licences.append({"node_id": le["target"], "label": lic_node.get("label"), **lic_node.get("properties", {})})

        elif lbl == "AdditionalDuty":
            if (props.get("country") or "").upper() == imp:
                # Check if tied to HS or general country charge
                hs_linked = [e["source"] for e in edges if e["target"] == nid and e["type"] == "SUBJECT_TO_ADDITIONAL_DUTY"]
                if not hs_linked or any(hs_digits.startswith(s.replace("hs:", "")) for s in hs_linked):
                    additional_duties.append({"node_id": nid, **props})

    for e in edges:
        if e["type"] == "SUBJECT_TO_SANCTION" and e["source"] in {f"country:{exp}", f"country:{imp}"}:
            snode = nodes_by_id.get(e["target"], {})
            sanctions.append({"node_id": e["target"], "country": e["source"].replace("country:", ""), **snode.get("properties", {})})

    return {
        "restrictions": restrictions,
        "licences": licences,
        "additional_duties": additional_duties,
        "sanctions": sanctions,
    }


def query_historical_regulations(
    country: str,
    effective_date: Optional[str] = None,
    client: KnowledgeGraphClient = graph_client,
) -> List[Dict[str, Any]]:
    """Query regulations and tariff rules valid for a country on an optional historical effective date."""
    _full, nodes_by_id, _edges = _load_full_index(client)
    c_upper = country.upper()
    results = []
    for nid, n in nodes_by_id.items():
        if n["label"] in {"TradeRestriction", "ProhibitedProduct", "TariffRate", "TradeAgreement"}:
            props = n.get("properties", {})
            ncountry = (props.get("country") or props.get("importing_country") or "").upper()
            if ncountry and ncountry != c_upper:
                continue
            eff = props.get("effective_from") or props.get("entry_into_force")
            if effective_date and eff and str(eff)[:10] > effective_date[:10]:
                continue
            results.append({"node_id": nid, "label": n["label"], **props})
    return results


def reconstruct_evidence_paths(
    product_or_bom_id: Optional[str],
    importing_country: str,
    exporting_country: str,
    hs_code: str,
    import_jurisdiction: Optional[str] = None,
    client: KnowledgeGraphClient = graph_client,
) -> Dict[str, Any]:
    """Reconstruct complete GraphRAG multi-hop subgraph & explicit textual evidence paths."""
    full, nodes_by_id, edges = _load_full_index(client)
    hs_digits = "".join(ch for ch in (hs_code or "") if ch.isdigit())

    seed_nodes: List[str] = []
    if product_or_bom_id:
        for c in [product_or_bom_id, f"product:{product_or_bom_id}", f"bom:{product_or_bom_id}"]:
            if c in nodes_by_id:
                seed_nodes.append(c)
                break
    for fixed in [
        f"hs:{hs_digits}",
        f"hs:{hs_digits[:4]}",
        f"country:{exporting_country.upper()}",
        f"country:{importing_country.upper()}",
        f"corridor:{exporting_country.upper()}->{importing_country.upper()}",
    ]:
        if fixed in nodes_by_id:
            seed_nodes.append(fixed)

    collected_nodes: Dict[str, Any] = {}
    collected_edges: Dict[str, Any] = {}
    for sn in seed_nodes:
        sub = client.get_subgraph_for_node(sn, depth=2)
        for n in sub.get("nodes", []):
            collected_nodes[n["id"]] = n
        for e in sub.get("edges", []):
            collected_edges[e["key"]] = e

    paths: List[str] = []
    if product_or_bom_id:
        bom_walk = traverse_nested_bom(product_or_bom_id, client=client)
        for comp in bom_walk["components"]:
            paths.append(
                f"Product/BOM -[:CONTAINS]-> {comp['name']} (HS {comp['hs_code'] or 'unknown'}) "
                f"-[:ORIGINATES_IN]-> {comp['origin_country'] or comp['origin_status']} (cost: {comp['cost']} {comp['currency']})"
            )

    ag_rules = discover_agreements_and_rules(exporting_country, importing_country, hs_digits, client=client)
    for ag in ag_rules["agreements"]:
        paths.append(
            f"Country({exporting_country}) & Country({importing_country}) -[:PARTY_TO]-> "
            f"TradeAgreement({ag.get('name')}, status={ag.get('status')}, EIF={ag.get('entry_into_force')})"
        )
    for r in ag_rules["rules"][:3]:
        paths.append(
            f"RulesOfOrigin({r.get('rule_id')}, {r.get('verification_status')}) -[:APPLIES_TO]-> HS({r.get('hs_prefix')}): {r.get('legal_text')}"
        )

    rest_info = discover_restrictions_and_sanctions(hs_digits, exporting_country, importing_country, import_jurisdiction, client=client)
    for rest in rest_info["restrictions"]:
        paths.append(f"HS({hs_digits}) -[:{ 'PROHIBITED_BY' if rest['label']=='ProhibitedProduct' else 'RESTRICTED_BY' }]-> {rest.get('title')}")
    for lic in rest_info["licences"]:
        paths.append(f"Restriction -[:REQUIRES_LICENCE]-> {lic.get('label')}({lic.get('licence_name')})")

    return {
        "backend": full["backend"],
        "nodes": list(collected_nodes.values())[:180],
        "edges": list(collected_edges.values())[:350],
        "qualification_paths": paths,
        "agreements_and_rules": ag_rules,
        "restrictions_and_sanctions": rest_info,
    }


def execute_readonly_cypher_template(
    template_name: str,
    params: Dict[str, Any],
    client: KnowledgeGraphClient = graph_client,
) -> Dict[str, Any]:
    """Execute ONLY allowlisted read-only parameterized Cypher templates (or embedded equivalent)."""
    if template_name not in READONLY_CYPHER_TEMPLATES:
        raise ValueError(f"Unsupported or disallowed Cypher template: '{template_name}'.")
    cypher = READONLY_CYPHER_TEMPLATES[template_name]

    if client.is_neo4j_connected() and client._driver is not None:
        with client._driver.session(database=client.settings.NEO4J_DATABASE) as session:
            res = session.run(cypher, **params)
            return {"backend": "neo4j", "template": template_name, "records": [dict(r) for r in res]}

    # Equivalent embedded fallback
    if template_name == "product_bom_origins":
        return {"backend": client.mode, "template": template_name, "data": traverse_nested_bom(str(params.get("node_id", "")), client=client)}
    if template_name == "corridor_agreements_and_rules":
        return {
            "backend": client.mode,
            "template": template_name,
            "data": discover_agreements_and_rules(
                str(params.get("exp", "")),
                str(params.get("imp", "")),
                str(params.get("hs_prefix", "")),
                client=client,
            ),
        }
    return {
        "backend": client.mode,
        "template": template_name,
        "data": discover_restrictions_and_sanctions(
            str(params.get("hs_prefix", "")),
            str(params.get("exp", "")),
            str(params.get("imp", "")),
            client=client,
        ),
    }


def query_product_graph(product_or_bom_id: str, client: KnowledgeGraphClient = graph_client) -> Dict[str, Any]:
    """
    Backward-compatible multi-hop subgraph helper:
    Product -> BOM -> Components -> Origins/HS -> TradeAgreement -> RulesOfOrigin -> TariffRate -> Restrictions.
    """
    full, nodes_by_id, _edges = _load_full_index(client)
    candidates = [
        product_or_bom_id,
        f"product:{product_or_bom_id}",
        f"bom:{product_or_bom_id}",
        f"hs:{product_or_bom_id}",
    ]
    target_id = next((c for c in candidates if c in nodes_by_id), None)
    if not target_id:
        prod_nodes = [n for n in full["nodes"] if n["label"] == "Product"]
        target_id = prod_nodes[0]["id"] if prod_nodes else None

    if not target_id:
        return {
            "backend": full["backend"],
            "neo4j_error": full.get("neo4j_error"),
            "root_id": product_or_bom_id,
            "nodes": full["nodes"][:180],
            "edges": full["edges"][:300],
            "qualification_paths": [],
        }

    subgraph = client.get_subgraph_for_node(target_id, depth=4)
    paths: List[str] = []
    bom_walk = traverse_nested_bom(target_id, client=client)
    for comp in bom_walk["components"]:
        paths.append(
            f"BOM contains '{comp['name']}' (HS {comp['hs_code'] or 'unknown'}) — "
            f"origin: {comp['origin_status']}, cost: {comp['cost']} {comp['currency']}"
        )
    for edge in subgraph["edges"]:
        if edge["type"] == "APPLIES_RULE":
            rnode = nodes_by_id.get(edge["target"], {})
            rprops = rnode.get("properties", {})
            paths.append(f"Evaluated against {rprops.get('rule_id')} ({rprops.get('rule_type')}): {rprops.get('legal_text')}")
        elif edge["type"] in {"RESTRICTED_BY", "PROHIBITED_BY"}:
            rnode = nodes_by_id.get(edge["target"], {})
            paths.append(f"{edge['type']}: {rnode.get('properties', {}).get('title')}")

    subgraph["qualification_paths"] = paths
    return subgraph


def validate_current_graph(client: KnowledgeGraphClient = graph_client) -> Dict[str, Any]:
    """Validate the entire materialized Knowledge Graph against the TarrifIQ Ontology."""
    full = client.get_full_graph(limit_nodes=5000)
    return validate_graph_against_ontology(full)
