"""Knowledge Graph exploration endpoints."""

from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.knowledge_graph.graph_builder import rebuild_knowledge_graph
from app.knowledge_graph.graph_queries import (
    discover_agreements_and_rules,
    discover_restrictions_and_sanctions,
    query_corridor_graph,
    query_historical_regulations,
    query_product_graph,
    reconstruct_evidence_paths,
    traverse_nested_bom,
    validate_current_graph,
)
from app.knowledge_graph.neo4j_client import graph_client
from app.ontology.tradelens_ontology import ALL_NODE_CLASSES, RELATIONSHIP_SPECS, validate_sample_rdf_with_shacl

router = APIRouter(prefix="/graph", tags=["Knowledge Graph"])


@router.get("")
def api_get_full_graph(limit_nodes: int = Query(180, ge=10, le=500)):
    return graph_client.get_full_graph(limit_nodes=limit_nodes)


@router.get("/product/{product_id}")
def api_get_product_graph(product_id: str):
    return query_product_graph(product_id)


@router.get("/corridor")
def api_get_corridor_graph(
    exporting_country: str = Query("IN"),
    importing_country: str = Query("GB"),
    hs_code: Optional[str] = Query(None),
):
    return query_corridor_graph(exporting_country, importing_country, hs_code=hs_code)


@router.get("/node/{node_id:path}")
def api_get_node_subgraph(node_id: str, depth: int = Query(2, ge=1, le=4)):
    return graph_client.get_subgraph_for_node(node_id, depth=depth)


@router.get("/bom/{bom_id}/traverse")
def api_traverse_nested_bom(bom_id: str):
    return traverse_nested_bom(bom_id)


@router.get("/paths")
def api_reconstruct_paths(
    importing_country: str = Query(...),
    exporting_country: str = Query(...),
    hs_code: str = Query(...),
    product_or_bom_id: Optional[str] = Query(None),
    import_jurisdiction: Optional[str] = Query(None),
):
    return reconstruct_evidence_paths(
        product_or_bom_id=product_or_bom_id,
        importing_country=importing_country,
        exporting_country=exporting_country,
        hs_code=hs_code,
        import_jurisdiction=import_jurisdiction,
    )


@router.get("/restrictions")
def api_graph_restrictions(
    hs_code: str = Query(...),
    exporting_country: str = Query(...),
    importing_country: str = Query(...),
    import_jurisdiction: Optional[str] = Query(None),
):
    return discover_restrictions_and_sanctions(hs_code, exporting_country, importing_country, import_jurisdiction)


@router.get("/historical-regulations")
def api_graph_historical_regulations(country: str = Query(...), effective_date: Optional[str] = Query(None)):
    return query_historical_regulations(country, effective_date)


@router.get("/validate")
def api_validate_graph(run_shacl: bool = Query(False)):
    res = validate_current_graph()
    if run_shacl:
        full = graph_client.get_full_graph(limit_nodes=80)
        res["shacl"] = validate_sample_rdf_with_shacl(full, limit_nodes=80)
    return res


@router.get("/ontology")
def api_get_ontology():
    return {
        "node_classes": [
            {"name": c.name, "category": c.category, "required_properties": list(c.required_properties), "description": c.description}
            for c in ALL_NODE_CLASSES.values()
        ],
        "relationships": [
            {"rel_type": r.rel_type, "category": r.category, "allowed_pairs": [list(p) for p in r.allowed_pairs], "description": r.description}
            for r in RELATIONSHIP_SPECS
        ],
    }


@router.post("/rebuild")
def api_rebuild_graph(db: Session = Depends(get_db)):
    summary = rebuild_knowledge_graph(db)
    return {"status": "rebuilt", "backend": graph_client.mode, **summary}
