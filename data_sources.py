"""
Multi-Source Data Connector Layer & Unified Platform Tools.

Provides a common analytical abstraction across:
  1. SAS Viya MCP Server (remote MCP or Demo Mode)
  2. Google BigQuery (real google-cloud-bigquery SDK when configured, or simulated Demo dataset)
  3. Local Excel / CSV Workbooks

Because data across Viya, BigQuery, and Excel shares a similar structure while
business rules and table mappings vary by market, this module resolves market
metadata from `MarketRulesManager` and exposes MCP-compatible tools that any
LLM agent (Gemini, OpenAI, Claude, Azure/Copilot, Ollama) or UI can call.
"""

import os
import csv
import json
from typing import Dict, List, Any, Optional
from demo_mcp import DemoMCPTool
from market_skills import MarketRulesManager, SkillsManager
from meal_pricing import MealPricingEngine, MENU_ITEMS_CATALOG, MARKET_CATALOG_SCALE


class BaseDataSource:
    source_id: str = "base"
    display_name: str = "Base Source"
    source_type: str = "generic"

    def status(self) -> Dict[str, Any]:
        return {
            "source_id": self.source_id,
            "display_name": self.display_name,
            "source_type": self.source_type,
            "configured": False,
            "mode": "unconfigured",
        }

    def query(self, dataset: str, market_code: str, filters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        raise NotImplementedError


class ViyaMCPDataSource(BaseDataSource):
    source_id = "viya_mcp"
    display_name = "SAS Viya (MCP Server)"
    source_type = "sas_viya_mcp"

    def __init__(self, cfg: Dict[str, Any], market_mgr: MarketRulesManager, pricing_engine: MealPricingEngine):
        self.cfg = cfg
        self.market_mgr = market_mgr
        self.pricing_engine = pricing_engine

    def status(self) -> Dict[str, Any]:
        is_demo = bool(self.cfg.get("demo_mode"))
        url = self.cfg.get("mcp_server_url", "")
        configured = is_demo or (bool(url) and "<<" not in url)
        return {
            "source_id": self.source_id,
            "display_name": self.display_name,
            "source_type": self.source_type,
            "configured": configured,
            "mode": "demo" if is_demo else ("live" if configured else "unconfigured"),
            "endpoint": "demo://mcdonalds-sas-viya" if is_demo else url,
        }

    def query(self, dataset: str, market_code: str, filters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        market = self.market_mgr.get_market(market_code)
        mapping = market.get("data_source_mappings", {}).get("viya", {})
        ds = (dataset or "meal_packages").strip().lower()

        if ds in ("meal_packages", "meals", "combos"):
            rows = self.pricing_engine.list_meal_packages(market["market_code"])
            return {
                "source": self.display_name,
                "mode": self.status()["mode"],
                "market_code": market["market_code"],
                "caslib": mapping.get("caslib", f"MCD_{market['market_code']}_ANALYTICS"),
                "table": mapping.get("meal_table", f"{market['market_code']}_MEAL_PACKAGES"),
                "row_count": len(rows),
                "rows": rows,
            }
        elif ds in ("menu_catalog", "menu", "items"):
            scale = MARKET_CATALOG_SCALE.get(market["market_code"], 1.0)
            rows = []
            for item in MENU_ITEMS_CATALOG.values():
                rows.append({
                    "sku": item["sku"],
                    "item_name": item["name"],
                    "role": item["role"],
                    "category": item["category"],
                    "alacarte_price": round(item["base_price"] * scale, 2),
                    "currency": market["currency"],
                })
            return {
                "source": self.display_name,
                "mode": self.status()["mode"],
                "market_code": market["market_code"],
                "caslib": mapping.get("caslib", f"MCD_{market['market_code']}_ANALYTICS"),
                "table": mapping.get("menu_table", f"{market['market_code']}_MENU_CATALOG"),
                "row_count": len(rows),
                "rows": rows,
            }
        else:
            return {
                "source": self.display_name,
                "market_code": market["market_code"],
                "note": f"Dataset '{dataset}' requested. Supported standardized datasets: 'meal_packages', 'menu_catalog'.",
                "rows": [],
            }


class BigQueryDataSource(BaseDataSource):
    source_id = "bigquery"
    display_name = "Google BigQuery"
    source_type = "bigquery"

    def __init__(self, cfg: Dict[str, Any], market_mgr: MarketRulesManager, pricing_engine: MealPricingEngine):
        self.cfg = cfg
        self.market_mgr = market_mgr
        self.pricing_engine = pricing_engine

    def _bq_cfg(self) -> Dict[str, Any]:
        return self.cfg.get("data_sources", {}).get("bigquery", {})

    def _has_sdk(self) -> bool:
        try:
            import google.cloud.bigquery  # noqa: F401
            return True
        except Exception:
            return False

    def status(self) -> Dict[str, Any]:
        bq_cfg = self._bq_cfg()
        project_id = (bq_cfg.get("project_id") or os.environ.get("GOOGLE_CLOUD_PROJECT") or "").strip()
        is_demo = bool(self.cfg.get("demo_mode")) or bool(bq_cfg.get("demo_fallback", True))
        sdk_installed = self._has_sdk()
        live_ready = bool(project_id) and sdk_installed and not bool(self.cfg.get("demo_mode"))
        return {
            "source_id": self.source_id,
            "display_name": self.display_name,
            "source_type": self.source_type,
            "configured": live_ready or is_demo,
            "mode": "live" if live_ready else ("demo_simulated" if is_demo else "unconfigured"),
            "project_id": project_id or "(demo-gcp-project)",
            "sdk_installed": sdk_installed,
        }

    def query(self, dataset: str, market_code: str, filters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        market = self.market_mgr.get_market(market_code)
        code = market["market_code"]
        mapping = market.get("data_source_mappings", {}).get("bigquery", {})
        bq_dataset = mapping.get("dataset", f"mcd_{code.lower()}_pricing")
        ds = (dataset or "meal_packages").strip().lower()
        table_name = (
            mapping.get("menu_table", f"dim_menu_items_{code.lower()}")
            if ds in ("menu_catalog", "menu", "items")
            else mapping.get("meal_table", f"fact_meal_packages_{code.lower()}")
        )

        st = self.status()
        bq_cfg = self._bq_cfg()
        sql_override = (filters or {}).get("sql")

        # Live BigQuery execution when SDK + project_id are configured and not in demo mode
        if st["mode"] == "live":
            try:
                from google.cloud import bigquery
                creds_path = bq_cfg.get("credentials_path", "").strip()
                if creds_path and os.path.exists(creds_path):
                    client = bigquery.Client.from_service_account_json(creds_path, project=st["project_id"])
                else:
                    client = bigquery.Client(project=st["project_id"])

                limit = int((filters or {}).get("limit", 100))
                sql = sql_override or f"SELECT * FROM `{st['project_id']}.{bq_dataset}.{table_name}` LIMIT {limit}"
                query_job = client.query(sql)
                rows = [dict(r) for r in query_job.result()]
                return {
                    "source": self.display_name,
                    "mode": "live",
                    "project_id": st["project_id"],
                    "dataset": bq_dataset,
                    "table": table_name,
                    "sql_executed": sql,
                    "row_count": len(rows),
                    "rows": rows,
                }
            except Exception as e:
                return {
                    "source": self.display_name,
                    "mode": "live_error",
                    "error": str(e),
                    "project_id": st["project_id"],
                    "dataset": bq_dataset,
                    "table": table_name,
                }

        # Simulated BigQuery response (enables end-to-end multi-source demos & cross-source audits)
        if ds in ("menu_catalog", "menu", "items"):
            scale = MARKET_CATALOG_SCALE.get(code, 1.0)
            rows = []
            for item in MENU_ITEMS_CATALOG.values():
                # Slight simulated regional store variance (+0.00 to +0.10) on selected items for audit realism
                variance_bump = 0.10 if item["sku"] in ("SKU-BMAC", "SKU-FRY-L") else 0.0
                rows.append({
                    "sku": item["sku"],
                    "item_name": item["name"],
                    "role": item["role"],
                    "category": item["category"],
                    "alacarte_price": round(item["base_price"] * scale + variance_bump, 2),
                    "currency": market["currency"],
                    "bq_partition_date": "2026-12-01",
                })
        else:
            rows = self.pricing_engine.list_meal_packages(code)
            for r in rows:
                r["bq_partition_date"] = "2026-12-01"
                r["weekly_units_sold"] = 14200 if "Big Mac" in r["meal_name"] else 8650

        return {
            "source": self.display_name,
            "mode": "demo_simulated",
            "project_id": st["project_id"],
            "dataset": bq_dataset,
            "table": table_name,
            "sql_preview": f"SELECT * FROM `{st['project_id']}.{bq_dataset}.{table_name}` LIMIT 100",
            "row_count": len(rows),
            "rows": rows,
        }


class ExcelCSVDataSource(BaseDataSource):
    source_id = "excel_local"
    display_name = "Local Excel / CSV Workbook"
    source_type = "excel_csv"

    def __init__(self, cfg: Dict[str, Any]):
        self.cfg = cfg

    def _file_path(self) -> str:
        return (self.cfg.get("data_sources", {}).get("excel_path") or "").strip()

    def status(self) -> Dict[str, Any]:
        p = self._file_path()
        exists = bool(p) and os.path.exists(p)
        return {
            "source_id": self.source_id,
            "display_name": self.display_name,
            "source_type": self.source_type,
            "configured": exists,
            "mode": "local_file" if exists else "ready_on_import",
            "file_path": p or "(Import via Meal Pricing & Excel tab)",
        }

    def query(self, dataset: str, market_code: str, filters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        p = (filters or {}).get("file_path") or self._file_path()
        if not p or not os.path.exists(p):
            return {
                "source": self.display_name,
                "error": "No local Excel/CSV file is currently linked. Import a workbook in the 'Meal Pricing & Excel' tab or pass file_path.",
                "rows": [],
            }
        rows = []
        if p.lower().endswith(".csv"):
            with open(p, "r", encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
        else:
            from excel_bridge import import_meals_from_excel
            rows = import_meals_from_excel(p)
        return {
            "source": self.display_name,
            "file_path": p,
            "market_code": market_code,
            "row_count": len(rows),
            "rows": rows,
        }


class PlatformToolsRegistry:
    """
    Combines Market Rules, Agent Skills, Meal Pricing Engine, and Multi-Source
    Data Connectors into MCP-compatible tools callable by any LLM agent,
    Direct Form UI, or Local HTTP/Excel Bridge.
    """

    def __init__(
        self,
        cfg: Dict[str, Any],
        market_mgr: MarketRulesManager,
        skills_mgr: SkillsManager,
        pricing_engine: MealPricingEngine,
    ):
        self.cfg = cfg
        self.market_mgr = market_mgr
        self.skills_mgr = skills_mgr
        self.pricing_engine = pricing_engine

        self.sources: Dict[str, BaseDataSource] = {
            "viya_mcp": ViyaMCPDataSource(cfg, market_mgr, pricing_engine),
            "bigquery": BigQueryDataSource(cfg, market_mgr, pricing_engine),
            "excel_local": ExcelCSVDataSource(cfg),
        }

    def list_sources_status(self) -> List[Dict[str, Any]]:
        return [src.status() for src in self.sources.values()]

    def get_platform_tools(self) -> List[DemoMCPTool]:
        """Return MCP-schema tools for Meal Pricing, Market Rules, and Multi-Source Data."""
        return [
            DemoMCPTool(
                name="decompose_meal_package",
                description=(
                    "Skill Tool: Decompose a meal package/combo into its constituent menu items "
                    "(main, side, beverage, sauces) and derive exact, reconciled item prices using "
                    "the specified market's pricing, tax, and rounding rules (US, UK, ES, DE)."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "meal_name": {
                            "type": "string",
                            "description": "Meal package name or ID (e.g., 'Big Mac Meal', 'Double Quarter Pounder with Cheese Meal', 'MEAL-004')"
                        },
                        "market_code": {
                            "type": "string",
                            "description": "Market code whose pricing & tax rules apply: 'US', 'UK', 'ES', 'DE' (default: active market)",
                            "default": "US"
                        },
                        "bundle_price": {
                            "type": "number",
                            "description": "Optional meal package bundle price override in market currency. Leave empty to use market catalog price."
                        },
                        "size": {
                            "type": "string",
                            "description": "Meal size: 'Regular', 'Medium', or 'Large'",
                            "default": "Medium"
                        },
                        "allocation_method": {
                            "type": "string",
                            "description": "Optional override: 'proportional', 'fixed_side_drink', or 'discount_cap'. Leave empty to use market default."
                        }
                    },
                    "required": ["meal_name"]
                }
            ),
            DemoMCPTool(
                name="compare_market_pricing",
                description=(
                    "Skill Tool: Compare meal package decomposition and derived item prices across "
                    "multiple markets (US, UK, ES, DE), highlighting differences in allocation methods, "
                    "tax modes, and discount impact."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "meal_name": {
                            "type": "string",
                            "description": "Meal package name (e.g., 'Big Mac Meal', '10 pc Chicken McNuggets Meal')"
                        },
                        "markets": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "List of market codes to compare, e.g. ['US', 'UK', 'ES', 'DE']",
                            "default": ["US", "UK", "ES", "DE"]
                        },
                        "size": {
                            "type": "string",
                            "description": "Meal size: 'Regular', 'Medium', or 'Large'",
                            "default": "Medium"
                        }
                    },
                    "required": ["meal_name"]
                }
            ),
            DemoMCPTool(
                name="get_market_rules",
                description=(
                    "Retrieve the business rules, tax rate, tax mode, pricing derivation method, "
                    "rounding increment, and Viya/BigQuery table mappings for a specific market."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "market_code": {
                            "type": "string",
                            "description": "Market code ('US', 'UK', 'ES', 'DE') or 'ALL' to list all markets",
                            "default": "US"
                        }
                    }
                }
            ),
            DemoMCPTool(
                name="list_data_sources",
                description=(
                    "List all configured enterprise data sources (SAS Viya MCP, Google BigQuery, "
                    "Local Excel/CSV) and their connection/demo status."
                ),
                input_schema={
                    "type": "object",
                    "properties": {}
                }
            ),
            DemoMCPTool(
                name="query_data_source",
                description=(
                    "Query standardized analytical datasets ('meal_packages' or 'menu_catalog') "
                    "from SAS Viya MCP, Google BigQuery, or local Excel/CSV using market-specific table mappings."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "source_id": {
                            "type": "string",
                            "description": "Data source ID: 'viya_mcp', 'bigquery', or 'excel_local'",
                            "default": "bigquery"
                        },
                        "dataset": {
                            "type": "string",
                            "description": "Standardized dataset name: 'meal_packages' or 'menu_catalog'",
                            "default": "meal_packages"
                        },
                        "market_code": {
                            "type": "string",
                            "description": "Market code: 'US', 'UK', 'ES', 'DE'",
                            "default": "US"
                        }
                    },
                    "required": ["source_id"]
                }
            ),
            DemoMCPTool(
                name="simulate_supply_disruption",
                description=(
                    "Skill Tool: Simulate how an ingredient supply outage or supplier cost shock "
                    "(e.g., tomato shortage, +40% potato cost, egg shortage) affects SKUs, meal packages, "
                    "net margins, revenue at risk, and recommended bundle prices in one or all markets."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "ingredient": {
                            "type": "string",
                            "description": "Ingredient name or key (e.g., 'tomato', 'potatoes', 'beef_patty', 'chicken_fillet', 'cheese', 'egg', 'lettuce', 'coffee_beans')"
                        },
                        "market_code": {
                            "type": "string",
                            "description": "Target market code ('US', 'UK', 'ES', 'DE'). Ignored if compare_all_markets is true.",
                            "default": "US"
                        },
                        "scenario": {
                            "type": "string",
                            "description": "Disruption type: 'outage' (supply shortage/stockout) or 'cost_shock' (supplier price inflation)",
                            "default": "outage"
                        },
                        "cost_increase_pct": {
                            "type": "number",
                            "description": "Percentage cost increase for 'cost_shock' scenario (e.g. 40 for +40%)",
                            "default": 0
                        },
                        "compare_all_markets": {
                            "type": "boolean",
                            "description": "If true, compares disruption impact across all markets (US, UK, ES, DE)",
                            "default": False
                        }
                    },
                    "required": ["ingredient"]
                }
            ),
        ]

    def is_platform_tool(self, tool_name: str) -> bool:
        return tool_name in {t.name for t in self.get_platform_tools()}

    def execute_platform_tool(self, tool_name: str, args: Optional[Dict[str, Any]] = None) -> str:
        args = args or {}
        default_market = self.cfg.get("active_market", "US")

        if tool_name == "decompose_meal_package":
            res = self.pricing_engine.decompose_meal(
                meal_name=args.get("meal_name", "Big Mac Meal"),
                market_code=args.get("market_code") or default_market,
                bundle_price=args.get("bundle_price"),
                size=args.get("size"),
                allocation_method=args.get("allocation_method"),
            )
            return json.dumps(res, indent=2, ensure_ascii=False)

        elif tool_name == "compare_market_pricing":
            res = self.pricing_engine.compare_markets(
                meal_name=args.get("meal_name", "Big Mac Meal"),
                markets=args.get("markets"),
                size=args.get("size"),
            )
            return json.dumps(res, indent=2, ensure_ascii=False)

        elif tool_name == "get_market_rules":
            code = str(args.get("market_code") or default_market).strip().upper()
            if code == "ALL":
                return json.dumps({"markets": self.market_mgr.list_markets()}, indent=2, ensure_ascii=False)
            return json.dumps(self.market_mgr.get_market(code), indent=2, ensure_ascii=False)

        elif tool_name == "list_data_sources":
            return json.dumps({
                "active_market": default_market,
                "data_sources": self.list_sources_status(),
            }, indent=2, ensure_ascii=False)

        elif tool_name == "query_data_source":
            sid = str(args.get("source_id") or "bigquery").strip().lower()
            src = self.sources.get(sid)
            if not src:
                return json.dumps({
                    "error": f"Unknown data source '{sid}'. Available: {list(self.sources.keys())}"
                }, indent=2)
            res = src.query(
                dataset=args.get("dataset", "meal_packages"),
                market_code=args.get("market_code") or default_market,
                filters=args,
            )
            return json.dumps(res, indent=2, ensure_ascii=False)

        elif tool_name == "simulate_supply_disruption":
            res = self.pricing_engine.simulate_supply_disruption(
                ingredient=args.get("ingredient", "tomato"),
                market_code=args.get("market_code") or default_market,
                scenario=args.get("scenario", "outage"),
                cost_increase_pct=float(args.get("cost_increase_pct") or 0.0),
                compare_all_markets=bool(args.get("compare_all_markets", False)),
            )
            return json.dumps(res, indent=2, ensure_ascii=False)

        return json.dumps({"error": f"Unknown platform tool '{tool_name}'"}, indent=2)
