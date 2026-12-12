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
    full = client.get_full_graph(limit_nodes=25000)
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
    Focused multi-hop Product Knowledge Graph:
    Product -> BOM -> Components -> Origins/Suppliers/Processes/HS ->
    RulesOfOrigin <- TradeAgreement <- Countries + TariffRates + Restrictions/Licences + AdditionalDuties.
    """
    full, nodes_by_id, edges = _load_full_index(client)
    prod_id: Optional[str] = None
    if product_or_bom_id == "sample":
        for n in full["nodes"]:
            if n["label"] == "Product" and "ev lithium-ion battery pack (48v" in str((n.get("properties") or {}).get("name", "")).lower():
                prod_id = n["id"]
                break
        if not prod_id:
            for n in full["nodes"]:
                if n["label"] == "Product" and (n.get("properties") or {}).get("hs_code") == "850760":
                    prod_id = n["id"]
                    break
    if not prod_id:
        for cand in [product_or_bom_id, f"product:{product_or_bom_id}"]:
            if cand in nodes_by_id and nodes_by_id[cand]["label"] == "Product":
                prod_id = cand
                break
    if not prod_id:
        bom_cand = product_or_bom_id if product_or_bom_id.startswith("bom:") else f"bom:{product_or_bom_id}"
        for e in edges:
            if e["type"] == "HAS_BOM" and e["target"] == bom_cand:
                prod_id = e["source"]
                break
    if not prod_id:
        prod_nodes = [n for n in full["nodes"] if n["label"] == "Product"]
        prod_id = prod_nodes[0]["id"] if prod_nodes else None

    if not prod_id or prod_id not in nodes_by_id:
        return {
            "backend": full["backend"],
            "neo4j_error": full.get("neo4j_error"),
            "root_id": product_or_bom_id,
            "nodes": full["nodes"][:80],
            "edges": full["edges"][:150],
            "qualification_paths": [],
        }

    keep: Set[str] = {prod_id}
    prod_hs = str((nodes_by_id[prod_id].get("properties") or {}).get("hs_code") or "")

    # 1. Product -> BOM -> Components -> Origins, Suppliers, Processes, Component HSCodes (cap component fanout at 24)
    comp_ids: List[str] = []
    for e in edges:
        if e["source"] == prod_id and e["type"] in {"HAS_BOM", "CLASSIFIED_UNDER", "RESTRICTED_BY", "PROHIBITED_BY"}:
            keep.add(e["target"])
            if e["type"] == "HAS_BOM":
                for ce in edges:
                    if ce["source"] == e["target"] and ce["type"] == "CONTAINS" and len(comp_ids) < 24:
                        keep.add(ce["target"])
                        comp_ids.append(ce["target"])
        elif e["target"] == prod_id and e["type"] == "EVALUATES":
            keep.add(e["source"])

    for cid in comp_ids:
        for e in edges:
            if e["source"] == cid and e["type"] in {"ORIGINATES_IN", "SUPPLIED_BY", "UNDERGOES", "CLASSIFIED_UNDER", "HAS_EVIDENCE"}:
                keep.add(e["target"])

    # 2. Product HSCode -> RulesOfOrigin (max 4) <- TradeAgreement <- Countries + Tariffs (max 8) + Restrictions/Licences
    hs_ids = {n for n in keep if n.startswith("hs:")}
    if prod_hs:
        for cand_hs in (f"hs:{prod_hs}", f"hs:{prod_hs[:4]}", f"hs:{prod_hs[:2]}"):
            if cand_hs in nodes_by_id:
                hs_ids.add(cand_hs)
                keep.add(cand_hs)

    rule_cnt = 0
    tariff_cnt = 0
    for e in edges:
        if e["target"] in hs_ids:
            if e["type"] == "APPLIES_TO" and e["source"].startswith("rule:") and rule_cnt < 5:
                keep.add(e["source"])
                rule_cnt += 1
            elif e["type"] == "APPLIES_TO" and e["source"].startswith("tariff:") and tariff_cnt < 10:
                keep.add(e["source"])
                tariff_cnt += 1
        elif e["source"] in hs_ids and e["type"] in {"RESTRICTED_BY", "PROHIBITED_BY", "REQUIRES_LICENCE", "SUBJECT_TO_ADDITIONAL_DUTY"}:
            keep.add(e["target"])

    for nid in list(keep):
        if nid.startswith("rule:"):
            for e in edges:
                if e["target"] == nid and e["type"] in {"CONTAINS", "SUPPORTS"}:
                    keep.add(e["source"])
                elif e["source"] == nid and e["type"] == "HAS_LEGAL_EXCEPTION":
                    keep.add(e["target"])
        elif nid.startswith("restriction:"):
            for e in edges:
                if e["source"] == nid and e["type"] == "REQUIRES_LICENCE":
                    keep.add(e["target"])
        elif nid.startswith("tariff:"):
            for e in edges:
                if e["source"] == nid and e["type"] in {"APPLIES_TO", "GOVERNED_BY"} and not e["target"].startswith("hs:"):
                    keep.add(e["target"])

    for nid in list(keep):
        if nid.startswith("fta:"):
            for e in edges:
                if e["target"] == nid and e["type"] == "PARTY_TO":
                    keep.add(e["source"])

    nodes = [nodes_by_id[nid] for nid in keep if nid in nodes_by_id]
    filtered_edges = [e for e in edges if e["source"] in keep and e["target"] in keep]

    paths: List[str] = []
    bom_walk = traverse_nested_bom(prod_id, client=client)
    for comp in bom_walk["components"][:15]:
        paths.append(
            f"BOM contains '{comp['name']}' (HS {comp['hs_code'] or 'unknown'}) — "
            f"origin: {comp['origin_status']} ({comp['origin_country'] or 'UNKNOWN'}), cost: {comp['cost']} {comp['currency']}"
        )
    for n in nodes:
        if n["label"] == "RulesOfOrigin":
            rp = n.get("properties") or {}
            paths.append(f"Rule {rp.get('rule_id')} ({rp.get('rule_type')}): {rp.get('legal_text')}")
        elif n["label"] in {"TradeRestriction", "ProhibitedProduct"}:
            rp = n.get("properties") or {}
            paths.append(f"{n['label']} ({rp.get('country')}): {rp.get('title')}")

    return {
        "backend": full["backend"],
        "neo4j_error": full.get("neo4j_error"),
        "root_id": prod_id,
        "nodes": nodes,
        "edges": filtered_edges,
        "qualification_paths": paths,
    }


def query_corridor_graph(
    exporting_country: str,
    importing_country: str,
    hs_code: Optional[str] = None,
    client: KnowledgeGraphClient = graph_client,
) -> Dict[str, Any]:
    """
    Country-to-Country Trade Corridor Knowledge Graph:
    Country(exp) -[:EXPORTS_TO]-> Country(imp), TradeCorridor, TradeAgreement, RulesOfOrigin,
    CustomsTerritory -> RegulatoryAuthority, TariffRates, Restrictions/Licences, AdditionalDuties & Traded Products.
    """
    exp = exporting_country.upper()
    imp = importing_country.upper()
    hs_digits = "".join(ch for ch in (hs_code or "") if ch.isdigit())
    full, nodes_by_id, edges = _load_full_index(client)

    keep: Set[str] = set()
    exp_id = f"country:{exp}"
    imp_id = f"country:{imp}"
    corr_id = f"corridor:{exp}->{imp}"
    for nid in (exp_id, imp_id, corr_id):
        if nid in nodes_by_id:
            keep.add(nid)

    # Territories & authorities for exp/imp
    for terr_code in ([exp] + (["XI"] if exp == "GB" else []) + [imp] + (["XI"] if imp == "GB" else [])):
        tid = f"territory:{terr_code}"
        if tid in nodes_by_id:
            keep.add(tid)
            for e in edges:
                if e["source"] == tid and e["type"] == "GOVERNED_BY":
                    keep.add(e["target"])

    # Corridor -> Agreements -> RulesOfOrigin -> LegalDocument
    ag_ids: Set[str] = set()
    for e in edges:
        if e["source"] == corr_id and e["type"] == "GOVERNED_BY":
            keep.add(e["target"])
            if e["target"].startswith("fta:"):
                ag_ids.add(e["target"])
    for n in full["nodes"]:
        if n["label"] == "TradeAgreement":
            parties = {e["source"] for e in edges if e["target"] == n["id"] and e["type"] == "PARTY_TO"}
            if exp_id in parties and imp_id in parties:
                keep.add(n["id"])
                ag_ids.add(n["id"])

    rule_cnt = 0
    for e in edges:
        if e["source"] in ag_ids and e["type"] == "CONTAINS" and e["target"].startswith("rule:"):
            rprops = (nodes_by_id.get(e["target"], {}) or {}).get("properties") or {}
            pref = str(rprops.get("hs_prefix") or "")
            if not hs_digits or pref == "ALL" or hs_digits.startswith(pref):
                if rule_cnt < 8:
                    keep.add(e["target"])
                    rule_cnt += 1

    # Restrictions, Prohibitions, Licences, AdditionalDuties on Corridor or Countries
    for e in edges:
        if e["source"] == corr_id and e["type"] in {"RESTRICTED_BY", "PROHIBITED_BY", "SUBJECT_TO_ADDITIONAL_DUTY"}:
            keep.add(e["target"])
        if e["type"] == "APPLIES_TO" and e["target"] in {exp_id, imp_id} and e["source"].startswith("restriction:"):
            if not hs_digits or any(hs_digits.startswith(p.strip()) for p in str((nodes_by_id[e["source"]].get("properties") or {}).get("hs_prefixes", "")).split(",") if p.strip()):
                keep.add(e["source"])

    for nid in list(keep):
        if nid.startswith("restriction:"):
            for e in edges:
                if e["source"] == nid and e["type"] in {"REQUIRES_LICENCE", "APPLIES_TO"}:
                    if not e["target"].startswith("country:") or e["target"] in {exp_id, imp_id}:
                        keep.add(e["target"])
        elif nid.startswith("rule:"):
            for e in edges:
                if e["source"] == nid and e["type"] == "APPLIES_TO":
                    if not hs_digits or e["target"] == f"hs:{hs_digits}" or hs_digits.startswith(e["target"].replace("hs:", "")):
                        keep.add(e["target"])
                elif e["target"] == nid and e["type"] == "SUPPORTS":
                    keep.add(e["source"])

    # Tariffs for importing country (max 10)
    t_cnt = 0
    for n in full["nodes"]:
        if n["label"] == "TariffRate":
            tp = n.get("properties") or {}
            if tp.get("importing_country") == imp and t_cnt < 10:
                t_hs_edges = [e for e in edges if e["source"] == n["id"] and e["type"] == "APPLIES_TO" and e["target"].startswith("hs:")]
                if not hs_digits or any(e["target"].replace("hs:", "").startswith(hs_digits[:4]) for e in t_hs_edges):
                    keep.add(n["id"])
                    for te in t_hs_edges:
                        keep.add(te["target"])
                    t_cnt += 1

    # Sample/Flagship Products traded on this HS or corridor (max 5)
    prod_cnt = 0
    for n in full["nodes"]:
        if n["label"] == "Product" and prod_cnt < 5:
            p_hs = str((n.get("properties") or {}).get("hs_code") or "")
            if (hs_digits and p_hs.startswith(hs_digits[:4])) or (not hs_digits and ("sample csv" in str((n.get("properties") or {}).get("name", "")).lower() or p_hs in {"850760", "854143", "854239", "847130"})):
                keep.add(n["id"])
                keep.add(f"hs:{p_hs}")
                prod_cnt += 1

    nodes = [nodes_by_id[nid] for nid in keep if nid in nodes_by_id]
    filtered_edges = [e for e in edges if e["source"] in keep and e["target"] in keep]

    ev = reconstruct_evidence_paths(None, imp, exp, hs_digits or "850760", client=client)
    return {
        "backend": full["backend"],
        "neo4j_error": full.get("neo4j_error"),
        "root_id": corr_id,
        "nodes": nodes,
        "edges": filtered_edges,
        "qualification_paths": ev.get("qualification_paths", []),
    }


def build_focused_trade_subgraph(
    *,
    backend: str,
    product_name: str,
    hs_code: str,
    export_country: str,
    import_country: str,
    import_jurisdiction: Optional[str],
    components: List[Dict[str, Any]],
    agreement_name: Optional[str],
    agreement_status: Optional[str],
    fta_status: str,
    rule_id: Optional[str],
    rule_summary: Optional[str],
    calculated_qvc: Optional[float],
    required_qvc: Optional[float],
    mfn_rate_text: Optional[str],
    pref_rate_text: Optional[str],
    additional_duties: List[Dict[str, Any]],
    restrictions: List[Dict[str, Any]],
    licences: List[Dict[str, Any]],
    final_trade_decision: str,
    estimated_landed_cost: Optional[float],
    currency: str,
) -> Dict[str, Any]:
    """
    Construct a crystal-clear, zero-noise multi-hop Knowledge Graph subgraph specific
    to the evaluated product, BOM component origins, bilateral corridor, FTA/MFN rules, and verdict.
    """
    COUNTRY_LABEL = {"IN": "India", "CN": "China", "GB": "United Kingdom", "US": "United States", "JP": "Japan", "DE": "Germany", "KR": "South Korea", "TW": "Taiwan"}
    nodes: Dict[str, Dict[str, Any]] = {}
    edges: List[Dict[str, Any]] = []
    seen_edges: Set[str] = set()

    def add_node(nid: str, label: str, props: Dict[str, Any]) -> None:
        if nid not in nodes:
            nodes[nid] = {"id": nid, "label": label, "properties": props}

    def add_edge(src: str, rel: str, dst: str) -> None:
        k = f"{src}|{rel}|{dst}"
        if k not in seen_edges and src in nodes and dst in nodes:
            seen_edges.add(k)
            edges.append({"source": src, "target": dst, "type": rel, "key": k})

    exp = (export_country or "IN").upper()
    imp = (import_country or "GB").upper()
    jur = (import_jurisdiction or imp).upper()
    hs = "".join(ch for ch in (hs_code or "") if ch.isdigit()) or "850760"

    # Col 2 (Product & Corridor Countries)
    prod_id = f"assess_product:{hs}"
    add_node(prod_id, "Product", {"name": product_name, "hs_code": hs, "currency": currency})
    exp_node_id = f"corridor_exp:{exp}"
    add_node(exp_node_id, "Country", {"iso2": f"Exp: {exp}", "name": f"{COUNTRY_LABEL.get(exp, exp)} (Exporter)", "role": "EXPORTING_COUNTRY"})
    imp_node_id = f"corridor_imp:{jur}"
    add_node(imp_node_id, "CustomsTerritory" if jur != imp else "Country", {"iso2": f"Imp: {jur}", "name": f"{COUNTRY_LABEL.get(imp, imp)} ({jur})", "role": "IMPORTING_DESTINATION"})
    add_edge(exp_node_id, "EXPORTS_TO", imp_node_id)
    add_edge(prod_id, "EXPORTS_TO", imp_node_id)

    # Col 1 (BOM Components) -> Col 0 (Origin Countries)
    ranked_comps = sorted(
        components or [],
        key=lambda c: (0 if str(c.get("origin_status", "")).upper() != "ORIGINATING" else 1, -float(c.get("component_cost") or 0.0)),
    )
    shown_comps = ranked_comps[:8]
    for idx, c in enumerate(shown_comps):
        cname = str(c.get("component_name") or f"Component {idx + 1}")
        orig = str(c.get("origin_country_code") or c.get("country_of_origin") or "UNKNOWN").upper()[:2]
        cost_val = c.get("component_cost")
        c_curr = c.get("currency") or currency
        cost_str = f"{round(float(cost_val), 0):.0f} {c_curr}" if cost_val is not None else "Cost N/A"
        comp_id = f"assess_comp:{idx}"
        short_cname = f"{cname[:18]} ({orig})" if orig != "UN" else cname[:22]
        add_node(
            comp_id,
            "Component",
            {
                "name": short_cname,
                "full_name": cname,
                "hs_code": c.get("hs_code") or "N/A",
                "origin": orig,
                "origin_status": c.get("origin_status"),
                "cost": cost_str,
            },
        )
        add_edge(prod_id, "CONTAINS", comp_id)
        if orig and orig != "UN":
            orig_id = f"origin_country:{orig}"
            add_node(orig_id, "Country", {"iso2": f"Origin: {orig}", "name": COUNTRY_LABEL.get(orig, orig)})
            add_edge(comp_id, "ORIGINATES_IN", orig_id)

    if len(ranked_comps) > len(shown_comps):
        extra_id = "assess_comp:extra"
        add_node(extra_id, "Component", {"name": f"+{len(ranked_comps) - len(shown_comps)} more parts"})
        add_edge(prod_id, "CONTAINS", extra_id)

    # Col 3 (HSCode & TradeAgreement)
    hs_node_id = f"assess_hs:{hs}"
    add_node(hs_node_id, "HSCode", {"code": f"HS {hs}", "hs_code": hs})
    add_edge(prod_id, "CLASSIFIED_UNDER", hs_node_id)

    ag_node_id = "assess_fta:active"
    add_node(
        ag_node_id,
        "TradeAgreement",
        {"short_name": agreement_name or "No FTA (MFN)", "status": agreement_status or "MFN_ONLY"},
    )
    add_edge(exp_node_id, "PARTY_TO", ag_node_id)
    add_edge(imp_node_id, "PARTY_TO", ag_node_id)

    # Col 4 (RulesOfOrigin, TariffRate, AdditionalDuty, TradeRestriction)
    rule_node_id = "assess_rule:active"
    qvc_txt = f" ({calculated_qvc}% vs {required_qvc}%)" if calculated_qvc is not None and required_qvc is not None else ""
    add_node(
        rule_node_id,
        "RulesOfOrigin",
        {
            "rule_id": f"{fta_status}{qvc_txt}",
            "summary": rule_summary or "Standard MFN (No PSR)",
            "rule_code": rule_id or "MFN",
        },
    )
    add_edge(ag_node_id, "CONTAINS", rule_node_id)
    add_edge(rule_node_id, "APPLIES_TO", hs_node_id)

    tariff_node_id = "assess_tariff:active"
    add_node(
        tariff_node_id,
        "TariffRate",
        {
            "mfn_rate_text": f"MFN {mfn_rate_text or 'N/A'} | Pref {pref_rate_text or 'N/A'}",
            "mfn": mfn_rate_text,
            "preferential": pref_rate_text,
        },
    )
    add_edge(tariff_node_id, "APPLIES_TO", hs_node_id)

    for ad_idx, ad in enumerate((additional_duties or [])[:2]):
        ad_id = f"assess_add_duty:{ad_idx}"
        add_node(ad_id, "AdditionalDuty", {"duty_name": f"{ad.get('name', 'Tax')[:18]} ({ad.get('rate_text', '')})"})
        add_edge(hs_node_id, "SUBJECT_TO_ADDITIONAL_DUTY", ad_id)

    for r_idx, rest in enumerate((restrictions or [])[:2]):
        r_lbl = "ProhibitedProduct" if rest.get("restriction_type") == "PROHIBITED" else "TradeRestriction"
        r_id = f"assess_rest:{r_idx}"
        add_node(r_id, r_lbl, {"title": str(rest.get("title") or "Trade Measure")[:24], "authority": rest.get("authority")})
        add_edge(hs_node_id, "PROHIBITED_BY" if r_lbl == "ProhibitedProduct" else "RESTRICTED_BY", r_id)

    # Col 5 (Import/Export Licences + Final Trade Decision)
    for l_idx, lic in enumerate((licences or [])[:3]):
        lic_name = str(lic.get("licence") or "Required Licence")
        lic_id = f"assess_lic:{l_idx}"
        add_node(lic_id, "ImportLicence", {"licence_name": lic_name[:22], "country": lic.get("country"), "authority": lic.get("authority")})
        add_edge(imp_node_id, "REQUIRES_LICENCE", lic_id)

    possible_tag = (
        "POSSIBLE: NO"
        if final_trade_decision == "TRADE_PROHIBITED"
        else ("UNDETERMINED" if final_trade_decision in {"TRADE_STATUS_UNDETERMINED", "REQUIRES_HUMAN_REVIEW"} else "POSSIBLE: YES")
    )
    landed_str = f"{estimated_landed_cost} {currency}" if estimated_landed_cost is not None else "Landed N/A"
    verdict_id = "assess_verdict:final"
    add_node(
        verdict_id,
        "TradeDecision",
        {
            "name": f"{possible_tag} · {landed_str}",
            "final_trade_decision": final_trade_decision,
            "landed_cost": landed_str,
        },
    )
    add_edge(rule_node_id, "EVALUATES", verdict_id)
    add_edge(tariff_node_id, "EVALUATES", verdict_id)

    return {"backend": backend, "nodes": list(nodes.values()), "edges": edges}


def validate_current_graph(client: KnowledgeGraphClient = graph_client) -> Dict[str, Any]:
    """Validate the entire materialized Knowledge Graph against the TarrifIQ Ontology."""
    full = client.get_full_graph(limit_nodes=5000)
    return validate_graph_against_ontology(full)
