"""
Standalone Remote MCP Server — Meal Pricing, Market Rules, Supply What-If & Multi-Source Analytics.

Designed for cloud-native deployment on Google Kubernetes Engine (GKE), Cloud Run,
or any Docker/Kubernetes cluster — zero desktop .exe approval required!

Clients that can connect directly to this separate MCP server:
  - SAS Viya CoPilot (remote MCP Streamable HTTP endpoint: /mcp)
  - Excel Plugins / Power Query / Office Scripts (/api/meal/decompose, /api/supply/simulate)
  - Microsoft Copilot Studio & Google Gemini (MCP Streamable HTTP or OpenAPI)
  - Any MCP-compatible client (including SASAgent desktop client pointed at /mcp)

Run locally:
    python mcp_server.py
    # or custom host/port:
    MCP_HOST=0.0.0.0 MCP_PORT=8000 python mcp_server.py
"""

import os
import json
from typing import Optional, List, Dict, Any

from starlette.requests import Request
from starlette.responses import JSONResponse
from mcp.server.mcpserver import MCPServer

from market_skills import MarketRulesManager, SkillsManager
from formula_manager import FormulaManager
from meal_pricing import MealPricingEngine
from data_sources import PlatformToolsRegistry


# ---------------------------------------------------------------------
# Initialize Core Headless Engines (zero GUI / Tkinter dependencies)
# ---------------------------------------------------------------------
DEFAULT_MARKET = os.environ.get("DEFAULT_MARKET", "US").strip().upper()
SERVER_CFG: Dict[str, Any] = {
    "active_market": DEFAULT_MARKET,
    "demo_mode": os.environ.get("DEMO_MODE", "true").strip().lower() in ("true", "1", "yes"),
    "mcp_server_url": os.environ.get("VIYA_MCP_URL", ""),
    "data_sources": {
        "bigquery": {
            "project_id": os.environ.get("GOOGLE_CLOUD_PROJECT", ""),
            "credentials_path": os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", ""),
            "demo_fallback": True,
        },
        "excel_path": os.environ.get("EXCEL_DATA_PATH", ""),
    },
}

market_mgr = MarketRulesManager()
skills_mgr = SkillsManager()
formula_mgr = FormulaManager()
pricing_engine = MealPricingEngine(market_mgr, formula_mgr)
platform_registry = PlatformToolsRegistry(SERVER_CFG, market_mgr, skills_mgr, pricing_engine)


def _build_server_instructions() -> str:
    base = (
        "Enterprise Meal Pricing, Market Rules, Supply Disruption What-If, and Multi-Source "
        "(SAS Viya + BigQuery + Excel) MCP Server. Always check or respect the target market's "
        "pricing rules, tax mode, and rounding increment."
    )
    return skills_mgr.build_agent_system_prompt(base, market_mgr.get_market(DEFAULT_MARKET), enabled_only=True)


mcp = MCPServer(
    name="meal-pricing-analytics-mcp",
    title="Meal Pricing, Market Rules & Multi-Source Analytics MCP Server",
    version="2.0.0",
    description=(
        "Standalone MCP server for meal package decomposition, market-specific price derivation, "
        "ingredient supply-chain disruption simulation, versioned calculation formulas, and "
        "unified SAS Viya / BigQuery / Excel data access."
    ),
    instructions=_build_server_instructions(),
)


# ---------------------------------------------------------------------
# MCP Tools (11 Production Analytical & Governance Tools)
# ---------------------------------------------------------------------
@mcp.tool()
def decompose_meal_package(
    meal_name: str,
    market_code: str = DEFAULT_MARKET,
    bundle_price: Optional[float] = None,
    size: str = "Medium",
    allocation_method: Optional[str] = None,
) -> str:
    """
    Decompose a meal package/combo into constituent menu items (main, side, beverage, sauces)
    and derive exact, reconciled item prices using the target market's pricing, tax, and rounding rules.
    """
    res = pricing_engine.decompose_meal(
        meal_name=meal_name,
        market_code=market_code,
        bundle_price=bundle_price,
        size=size,
        allocation_method=allocation_method,
    )
    return json.dumps(res, indent=2, ensure_ascii=False)


@mcp.tool()
def decompose_meal_batch(
    meals: List[Dict[str, Any]],
    default_market: str = DEFAULT_MARKET,
    allocation_method: Optional[str] = None,
) -> str:
    """
    Batch-decompose a list of meal packages (e.g. rows sent from an Excel table or Power Query).
    Each item in `meals` should contain `meal_name` and optionally `market_code`, `bundle_price`, `size`.
    """
    res = pricing_engine.decompose_batch(
        meals=meals,
        default_market=default_market,
        allocation_method=allocation_method,
    )
    return json.dumps(res, indent=2, ensure_ascii=False)


@mcp.tool()
def compare_market_pricing(
    meal_name: str,
    markets: Optional[List[str]] = None,
    size: str = "Medium",
) -> str:
    """
    Compare meal package decomposition and derived item prices across multiple markets (US, UK, ES, DE),
    highlighting differences in allocation method, tax mode (inclusive vs exclusive), and discounts.
    """
    res = pricing_engine.compare_markets(
        meal_name=meal_name,
        markets=markets,
        size=size,
    )
    return json.dumps(res, indent=2, ensure_ascii=False)


@mcp.tool()
def simulate_supply_disruption(
    ingredient: str,
    market_code: str = DEFAULT_MARKET,
    scenario: str = "outage",
    cost_increase_pct: float = 0.0,
    compare_all_markets: bool = False,
) -> str:
    """
    Simulate how an ingredient supply outage (`scenario='outage'`) or supplier cost inflation shock
    (`scenario='cost_shock'` with `cost_increase_pct`, e.g. 45) impacts SKUs, meal packages,
    net margins, revenue at risk, and recommended bundle prices across one or all markets.
    """
    res = pricing_engine.simulate_supply_disruption(
        ingredient=ingredient,
        market_code=market_code,
        scenario=scenario,
        cost_increase_pct=cost_increase_pct,
        compare_all_markets=compare_all_markets,
    )
    return json.dumps(res, indent=2, ensure_ascii=False)


@mcp.tool()
def get_market_rules(market_code: str = DEFAULT_MARKET) -> str:
    """
    Retrieve the active business rules, currency, tax mode/rate, default pricing allocation method,
    rounding increment, and Viya/BigQuery table mappings for a market (or pass 'ALL').
    """
    code = (market_code or DEFAULT_MARKET).strip().upper()
    if code == "ALL":
        return json.dumps({"markets": market_mgr.list_markets()}, indent=2, ensure_ascii=False)
    return json.dumps(market_mgr.get_market(code), indent=2, ensure_ascii=False)


@mcp.tool()
def list_markets() -> str:
    """List all configured market codes and summary pricing policies."""
    summary = [
        {
            "market_code": m["market_code"],
            "market_name": m.get("market_name"),
            "currency": m.get("currency"),
            "tax_mode": m.get("tax_mode"),
            "tax_rate": m.get("tax_rate"),
            "default_allocation_method": m.get("default_allocation_method"),
            "rounding_increment": m.get("rounding_increment"),
        }
        for m in market_mgr.list_markets()
    ]
    return json.dumps({"markets": summary}, indent=2, ensure_ascii=False)


@mcp.tool()
def list_data_sources() -> str:
    """List connected data sources (SAS Viya MCP, Google BigQuery, Excel/CSV) and their live/demo status."""
    return json.dumps(
        {"default_market": DEFAULT_MARKET, "data_sources": platform_registry.list_sources_status()},
        indent=2,
        ensure_ascii=False,
    )


@mcp.tool()
def query_data_source(
    source_id: str = "bigquery",
    dataset: str = "meal_packages",
    market_code: str = DEFAULT_MARKET,
) -> str:
    """
    Query standardized datasets ('meal_packages' or 'menu_catalog') from 'bigquery', 'viya_mcp', or 'excel_local'
    using market-specific table mappings.
    """
    return platform_registry.execute_platform_tool(
        "query_data_source",
        {"source_id": source_id, "dataset": dataset, "market_code": market_code},
    )


@mcp.tool()
def list_calculation_formulas() -> str:
    """List all editable calculation equations, their active version, available variables, and version history."""
    formulas = [formula_mgr.get_formula_metadata(k) for k in formula_mgr.list_formula_keys()]
    return json.dumps(
        {
            "active_version": formula_mgr.get_active_version_id(),
            "formulas": formulas,
            "version_history": [
                {"version_id": v["version_id"], "timestamp": v["timestamp"], "note": v["note"], "is_active": v["is_active"]}
                for v in formula_mgr.list_versions()
            ],
        },
        indent=2,
        ensure_ascii=False,
    )


@mcp.tool()
def update_calculation_formula(formula_key: str, expression: str, note: str = "Updated via MCP") -> str:
    """
    Safely validate and save a new version of a calculation equation (Python math syntax).
    Creates a new versioned snapshot so you can roll back anytime with `rollback_calculation_formula`.
    """
    try:
        entry = formula_mgr.save_new_version({formula_key: expression}, note=note)
        return json.dumps(
            {"status": "SAVED", "active_version": entry["version_id"], "note": entry["note"]},
            indent=2,
            ensure_ascii=False,
        )
    except Exception as e:
        return json.dumps({"status": "VALIDATION_ERROR", "error": str(e)}, indent=2)


@mcp.tool()
def rollback_calculation_formula(version_id: str) -> str:
    """Restore any previously saved formula version (e.g. 'v1') in one step."""
    try:
        v = formula_mgr.restore_version(version_id)
        return json.dumps(
            {"status": "RESTORED", "active_version": v["version_id"], "note": v.get("note", "")},
            indent=2,
            ensure_ascii=False,
        )
    except Exception as e:
        return json.dumps({"status": "ERROR", "error": str(e)}, indent=2)


# ---------------------------------------------------------------------
# MCP Resources (Discoverable by Viya CoPilot, Gemini, Copilot Studio)
# ---------------------------------------------------------------------
@mcp.resource("market://{market_code}")
def market_rule_resource(market_code: str) -> str:
    """Return the full JSON business rules profile for a market."""
    return json.dumps(market_mgr.get_market(market_code), indent=2, ensure_ascii=False)


@mcp.resource("skills://list")
def skills_catalog_resource() -> str:
    """Return all modular agent skills and analytical methods."""
    return json.dumps({"skills": skills_mgr.list_skills()}, indent=2, ensure_ascii=False)


@mcp.resource("formulas://active")
def active_formulas_resource() -> str:
    """Return active calculation equations and version history."""
    return list_calculation_formulas()


# ---------------------------------------------------------------------
# MCP Prompts (Guided Workflows for Business Users)
# ---------------------------------------------------------------------
@mcp.prompt()
def meal_pricing_audit(meal_name: str = "Big Mac Meal", market_code: str = "US") -> str:
    """Guided prompt for auditing meal package decomposition and price reconciliation."""
    return (
        f"Decompose '{meal_name}' for market '{market_code}' using `decompose_meal_package` and "
        f"verify the active market rules via `get_market_rules`. Present a clean table showing "
        f"Item, Role, À La Carte Price, Derived Price, Net Price, Tax, Discount %, and confirm 0.00 variance."
    )


@mcp.prompt()
def supply_disruption_briefing(ingredient: str = "tomato", cost_increase_pct: float = 45.0) -> str:
    """Guided executive briefing prompt for an ingredient outage and cost inflation shock."""
    return (
        f"Run `simulate_supply_disruption` for ingredient='{ingredient}' across ALL markets "
        f"(compare_all_markets=true) for both 'outage' and 'cost_shock' (+{cost_increase_pct}%). "
        f"Summarize menu exposure, revenue at risk, net margin erosion by tax regime, and recommended bundle prices."
    )


# ---------------------------------------------------------------------
# Custom HTTP Routes (GKE Health Probes + Direct Excel Power Query)
# ---------------------------------------------------------------------
@mcp.custom_route("/health", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    return JSONResponse({
        "status": "ok",
        "service": "meal-pricing-analytics-mcp",
        "version": "2.0.0",
        "mcp_endpoint": "/mcp",
        "active_formula_version": formula_mgr.get_active_version_id(),
        "markets": market_mgr.list_market_codes(),
        "data_sources": platform_registry.list_sources_status(),
    })


@mcp.custom_route("/api/meal/decompose", methods=["GET"])
async def http_meal_decompose(request: Request) -> JSONResponse:
    qp = request.query_params
    meal = qp.get("meal") or qp.get("meal_name") or "Big Mac Meal"
    market = qp.get("market") or qp.get("market_code") or DEFAULT_MARKET
    size = qp.get("size") or "Medium"
    bp_raw = qp.get("bundle_price")
    bp = float(bp_raw) if bp_raw else None
    method = qp.get("method") or qp.get("allocation_method") or None
    res = pricing_engine.decompose_meal(meal, market, bp, size, method)
    return JSONResponse(res)


@mcp.custom_route("/api/supply/simulate", methods=["GET"])
async def http_supply_simulate(request: Request) -> JSONResponse:
    qp = request.query_params
    ing = qp.get("ingredient") or "tomato"
    market = qp.get("market") or qp.get("market_code") or DEFAULT_MARKET
    scen = qp.get("scenario") or "outage"
    pct = float(qp.get("cost_increase_pct") or 0.0)
    all_m = (qp.get("compare_all_markets") or "false").lower() in ("true", "1", "yes")
    res = pricing_engine.simulate_supply_disruption(ing, market, scen, pct, all_m)
    return JSONResponse(res)


def main():
    transport = os.environ.get("MCP_TRANSPORT", "streamable-http").strip().lower()
    host = os.environ.get("MCP_HOST", "0.0.0.0")
    port = int(os.environ.get("MCP_PORT", "8000"))
    stateless = os.environ.get("MCP_STATELESS", "true").strip().lower() in ("true", "1", "yes")

    if transport == "stdio":
        mcp.run(transport="stdio")
    elif transport == "sse":
        mcp.run(transport="sse", host=host, port=port)
    else:
        mcp.run(
            transport="streamable-http",
            host=host,
            port=port,
            streamable_http_path="/mcp",
            stateless_http=stateless,
        )


if __name__ == "__main__":
    main()
