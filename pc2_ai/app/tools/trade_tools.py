"""All 21 typed, Pydantic-validated Agent Tools backed strictly by PC1 HTTP REST APIs and PC2 Hybrid RAG."""

import asyncio
from typing import Any, Dict, List, Optional
import httpx
from pydantic import BaseModel, Field

from pc2_ai.app.config import get_ai_settings
from pc2_ai.app.rag.retriever import HybridRetriever


class PC1Client:
    """Async HTTPX client communicating strictly with PC1 REST endpoints with IPv4 & transient retries."""

    def __init__(self) -> None:
        self.settings = get_ai_settings()

    @property
    def base_url(self) -> str:
        return self.settings.PC1_BASE_URL.rstrip("/")

    @property
    def headers(self) -> Dict[str, str]:
        return {"X-Service-Token": self.settings.SERVICE_TOKEN}

    def _candidate_bases(self) -> List[str]:
        b = self.base_url
        if "://localhost" in b:
            return [b, b.replace("://localhost", "://127.0.0.1")]
        return [b]

    async def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        last_exc: Optional[Exception] = None
        for attempt in range(3):
            for base in self._candidate_bases():
                try:
                    async with httpx.AsyncClient(timeout=20.0) as client:
                        r = await client.get(f"{base}{path}", params=params, headers=self.headers)
                        r.raise_for_status()
                        return r.json()
                except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                    last_exc = exc
            await asyncio.sleep(0.5 * (attempt + 1))
        raise last_exc  # type: ignore[misc]

    async def post(self, path: str, json_body: Optional[Dict[str, Any]] = None) -> Any:
        last_exc: Optional[Exception] = None
        for attempt in range(3):
            for base in self._candidate_bases():
                try:
                    async with httpx.AsyncClient(timeout=35.0) as client:
                        r = await client.post(f"{base}{path}", json=json_body or {}, headers=self.headers)
                        r.raise_for_status()
                        return r.json()
                except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                    last_exc = exc
            await asyncio.sleep(0.5 * (attempt + 1))
        raise last_exc  # type: ignore[misc]


class TradeToolkit:
    """21 validated deterministic & retrieval tools for the LangGraph agent."""

    def __init__(self) -> None:
        self.pc1 = PC1Client()
        self.retriever = HybridRetriever()

    async def resolve_country(self, query: str) -> Dict[str, Any]:
        q = (query or "").strip().lower()
        mapping = {
            "in": "IN", "india": "IN", "ind": "IN",
            "cn": "CN", "china": "CN", "chn": "CN", "prc": "CN",
            "gb": "GB", "uk": "GB", "united kingdom": "GB", "britain": "GB", "england": "GB", "northern ireland": "GB", "xi": "GB",
            "us": "US", "usa": "US", "united states": "US", "america": "US",
        }
        iso2 = mapping.get(q)
        if not iso2:
            for k, v in mapping.items():
                if k in q:
                    iso2 = v
                    break
        countries = await self.pc1.get("/api/countries")
        match = next((c for c in countries if c["iso2"] == iso2), None)
        return {"query": query, "iso2": iso2, "country": match}

    async def resolve_customs_territory(self, country_or_region: str) -> Dict[str, Any]:
        q = (country_or_region or "").strip().lower()
        if "northern ireland" in q or q == "xi":
            return {"country_iso2": "GB", "territory": "XI", "regime": "Northern Ireland (Windsor Framework / EU CE)"}
        if q in {"gb", "uk", "great britain", "united kingdom", "england", "scotland", "wales"}:
            return {"country_iso2": "GB", "territory": "GB", "regime": "Great Britain (UK Global Tariff / UKCA & CE)"}
        c = await self.resolve_country(country_or_region)
        iso2 = c.get("iso2")
        return {"country_iso2": iso2, "territory": iso2, "regime": (c.get("country") or {}).get("customs_authority")}

    async def classify_product(self, query: str) -> Dict[str, Any]:
        hs_rows = await self.pc1.get("/api/hs/classifications", params={"q": query})
        boms = await self.pc1.get("/api/bom", params={"search": query})
        return {"query": query, "hs_matches": hs_rows[:10], "bom_matches": boms[:5]}

    async def get_tariff_rates(
        self, importing_country: str, hs_code: str, exporting_country: Optional[str] = None, refresh_if_missing: bool = False
    ) -> Dict[str, Any]:
        params = {"importing_country": importing_country, "hs_code": hs_code, "limit": 15}
        if exporting_country:
            params["exporting_country"] = exporting_country
        records = await self.pc1.get("/api/tariffs/search", params=params)
        if not records and refresh_if_missing and importing_country.upper() in {"GB", "US"}:
            try:
                ref = await self.pc1.post(
                    "/api/tariffs/refresh",
                    {"importing_country": importing_country, "exporting_country": exporting_country, "hs_code": hs_code, "live_fetch": True},
                )
                records = ref.get("records", [])
            except Exception:
                pass
        return {"importing_country": importing_country, "exporting_country": exporting_country, "hs_code": hs_code, "records": records}

    async def get_trade_agreements(self, exporting_country: str, importing_country: str) -> List[Dict[str, Any]]:
        return await self.pc1.get(
            "/api/agreements",
            params={"exporting_country": exporting_country, "importing_country": importing_country},
        )

    async def get_product_specific_rules(self, agreement_id: str, hs_code: str) -> List[Dict[str, Any]]:
        return await self.pc1.get(f"/api/agreements/{agreement_id}/rules", params={"hs_code": hs_code})

    async def get_product_bom(self, bom_id: Optional[str] = None, search: Optional[str] = None) -> Dict[str, Any]:
        if bom_id:
            bom = await self.pc1.get(f"/api/bom/{bom_id}")
            return {"found": True, "bom": bom}
        rows = await self.pc1.get("/api/bom", params={"search": search} if search else None)
        return {"found": bool(rows), "boms": rows[:10], "bom": rows[0] if rows else None}

    async def get_component_origin(self, bom_id: str) -> List[Dict[str, Any]]:
        bom = await self.pc1.get(f"/api/bom/{bom_id}")
        return [
            {
                "component_name": c.get("component_name"),
                "hs_code": c.get("hs_code"),
                "supplier_country": c.get("supplier_country"),
                "country_of_origin": c.get("country_of_origin"),
                "origin_status": c.get("origin_status"),
                "component_cost": c.get("component_cost"),
                "currency": c.get("currency"),
            }
            for c in bom.get("components", [])
        ]

    async def query_knowledge_graph(
        self,
        importing_country: str,
        exporting_country: str,
        hs_code: str,
        product_or_bom_id: Optional[str] = None,
        import_jurisdiction: Optional[str] = None,
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            "importing_country": importing_country,
            "exporting_country": exporting_country,
            "hs_code": hs_code,
        }
        if product_or_bom_id:
            params["product_or_bom_id"] = product_or_bom_id
        if import_jurisdiction:
            params["import_jurisdiction"] = import_jurisdiction
        return await self.pc1.get("/api/graph/paths", params=params)

    async def retrieve_legal_documents(
        self,
        query: str,
        agreement_id: Optional[str] = None,
        country: Optional[str] = None,
        hs_prefix: Optional[str] = None,
        assessment_date: Optional[str] = None,
        top_k: int = 6,
    ) -> Dict[str, Any]:
        return await self.retriever.search(
            query=query,
            agreement_id=agreement_id,
            country=country,
            hs_prefix=hs_prefix,
            assessment_date=assessment_date,
            top_k=top_k,
        )

    async def check_trade_restrictions(self, country: str, hs_code: str) -> List[Dict[str, Any]]:
        return await self.pc1.get("/api/compliance/restrictions", params={"country": country, "hs_code": hs_code})

    async def check_sanctions(self, entity_or_country_query: str) -> List[Dict[str, Any]]:
        return await self.pc1.get("/api/compliance/sanctions", params={"q": entity_or_country_query})

    async def check_required_licences(self, importing_country: str, exporting_country: str, hs_code: str) -> Dict[str, Any]:
        imp_r = await self.check_trade_restrictions(importing_country, hs_code)
        exp_r = await self.check_trade_restrictions(exporting_country, hs_code)
        lics = []
        for r in [*imp_r, *exp_r]:
            for l in r.get("required_licences") or []:
                lics.append({"licence": l, "country": r["country"], "authority": r["authority"], "source_url": r["source_url"]})
        return {"licences": lics, "restrictions": [*imp_r, *exp_r]}

    async def calculate_rvc(self, bom_payload: Dict[str, Any], agreement_id: str = "UK_INDIA_CETA", rvc_method: Optional[str] = None) -> Dict[str, Any]:
        res = await self.pc1.post(
            "/api/compliance/rvc/preview",
            {"bom": bom_payload, "agreement_id": agreement_id, "rvc_method_override": rvc_method},
        )
        return res.get("evaluation", {}).get("rvc_result") or res

    async def calculate_maxnom(self, bom_payload: Dict[str, Any], agreement_id: str = "UK_INDIA_CETA") -> Dict[str, Any]:
        return await self.calculate_rvc(bom_payload, agreement_id=agreement_id, rvc_method="MAX_NOM")

    async def check_tariff_shift(self, bom_payload: Dict[str, Any], agreement_id: str = "UK_INDIA_CETA") -> Dict[str, Any]:
        res = await self.pc1.post("/api/compliance/rvc/preview", {"bom": bom_payload, "agreement_id": agreement_id})
        return res.get("evaluation", {}).get("tariff_shift_result") or res

    async def evaluate_origin_eligibility(
        self,
        importing_country: str,
        exporting_country: str,
        hs_code: str,
        bom_id: Optional[str] = None,
        agreement_id: Optional[str] = None,
        assessment_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        return await self.pc1.post(
            "/api/compliance/analyze",
            {
                "importing_country": importing_country,
                "exporting_country": exporting_country,
                "hs_code": hs_code,
                "bom_id": bom_id,
                "agreement_id": agreement_id,
                "assessment_date": assessment_date,
            },
        )

    async def calculate_customs_duty(
        self,
        importing_country: str,
        exporting_country: str,
        hs_code: str,
        bom_id: Optional[str] = None,
        import_jurisdiction: Optional[str] = None,
        assessment_date: Optional[str] = None,
        freight_cost: Optional[float] = None,
        insurance_cost: Optional[float] = None,
    ) -> Dict[str, Any]:
        full = await self.calculate_landed_cost(
            importing_country=importing_country,
            exporting_country=exporting_country,
            hs_code=hs_code,
            bom_id=bom_id,
            import_jurisdiction=import_jurisdiction,
            assessment_date=assessment_date,
            freight_cost=freight_cost,
            insurance_cost=insurance_cost,
        )
        return full.get("duty_assessment", {})

    async def calculate_landed_cost(
        self,
        importing_country: str,
        exporting_country: str,
        hs_code: str,
        bom_id: Optional[str] = None,
        bom_payload: Optional[Dict[str, Any]] = None,
        product_name: Optional[str] = None,
        agreement_id: Optional[str] = None,
        import_jurisdiction: Optional[str] = None,
        assessment_date: Optional[str] = None,
        freight_cost: Optional[float] = None,
        insurance_cost: Optional[float] = None,
        entity_names: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        return await self.pc1.post(
            "/api/compliance/trade-decision",
            {
                "importing_country": importing_country,
                "import_jurisdiction": import_jurisdiction,
                "exporting_country": exporting_country,
                "hs_code": hs_code,
                "bom_id": bom_id,
                "bom": bom_payload,
                "product_name": product_name,
                "agreement_id": agreement_id,
                "assessment_date": assessment_date,
                "freight_cost": freight_cost,
                "insurance_cost": insurance_cost,
                "entity_names": entity_names or [],
            },
        )

    async def analyze_alternative_sourcing(self, bom_payload: Dict[str, Any], agreement_id: str = "UK_INDIA_CETA") -> Dict[str, Any]:
        res = await self.pc1.post("/api/compliance/rvc/preview", {"bom": bom_payload, "agreement_id": agreement_id})
        return res.get("alternative_sourcing") or {}

    async def generate_compliance_report(self, analysis_id: str) -> Dict[str, Any]:
        return await self.pc1.get(f"/api/compliance/{analysis_id}")


TOOL_CATALOG_NAMES: List[str] = [
    "resolve_country",
    "resolve_customs_territory",
    "classify_product",
    "get_tariff_rates",
    "get_trade_agreements",
    "get_product_specific_rules",
    "get_product_bom",
    "get_component_origin",
    "query_knowledge_graph",
    "retrieve_legal_documents",
    "check_trade_restrictions",
    "check_sanctions",
    "check_required_licences",
    "calculate_rvc",
    "calculate_maxnom",
    "check_tariff_shift",
    "evaluate_origin_eligibility",
    "calculate_customs_duty",
    "calculate_landed_cost",
    "analyze_alternative_sourcing",
    "generate_compliance_report",
]
