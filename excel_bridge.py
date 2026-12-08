"""
Excel I/O Engine & Local HTTP / OpenAPI Bridge Server.

1. Excel Workbooks (.xlsx with live Excel formulas, or .csv fallback):
   - generate_sample_meal_workbook(): creates a ready-to-use Excel input template for Jack's team.
   - import_meals_from_excel(): imports meal package tables from .xlsx or .csv.
   - export_meal_pricing_excel(): exports a multi-sheet executive workbook:
       * Executive_Summary (KPIs & reconciliation status)
       * Item_Breakdown (line-by-line derived prices with live Excel formulas)
       * Market_Rules_Applied (full audit log of market rules used)

2. Local HTTP / OpenAPI Bridge Server (default: http://127.0.0.1:8788):
   - Allows Microsoft Excel (Power Query, Office Scripts, Python in Excel),
     Microsoft Copilot Studio (Custom Connector via /openapi.json), and
     Google Gemini (Function Calling / Extensions) to invoke Meal Decomposition,
     Market Rules, BigQuery, and SAS Viya MCP tools directly.
"""

import os
import csv
import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Any, Optional, Callable


def has_openpyxl() -> bool:
    try:
        import openpyxl  # noqa: F401
        return True
    except Exception:
        return False


def generate_sample_meal_workbook(output_path: str, market_code: str = "US") -> str:
    """Create a sample Excel (.xlsx) or CSV template with McDonald's meal packages."""
    sample_rows = [
        {"Meal Name": "Big Mac Meal", "Size": "Medium", "Market": market_code, "Bundle Price": "", "Allocation Method": ""},
        {"Meal Name": "Double Quarter Pounder with Cheese Meal", "Size": "Large", "Market": market_code, "Bundle Price": "", "Allocation Method": ""},
        {"Meal Name": "10 pc Chicken McNuggets Meal", "Size": "Medium", "Market": market_code, "Bundle Price": "", "Allocation Method": ""},
        {"Meal Name": "McCrispy Deluxe Sandwich Meal", "Size": "Large", "Market": market_code, "Bundle Price": "", "Allocation Method": ""},
        {"Meal Name": "Filet-O-Fish Meal", "Size": "Medium", "Market": market_code, "Bundle Price": "", "Allocation Method": ""},
        {"Meal Name": "Bacon, Egg & Cheese Biscuit Meal", "Size": "Medium", "Market": market_code, "Bundle Price": "", "Allocation Method": ""},
        {"Meal Name": "4 pc Chicken McNuggets Happy Meal", "Size": "Regular", "Market": market_code, "Bundle Price": "", "Allocation Method": ""},
    ]

    if output_path.lower().endswith(".csv") or not has_openpyxl():
        if not output_path.lower().endswith(".csv"):
            output_path = os.path.splitext(output_path)[0] + ".csv"
        with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(sample_rows[0].keys()))
            writer.writeheader()
            writer.writerows(sample_rows)
        return output_path

    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Meal_Packages_Input"

    headers = list(sample_rows[0].keys())
    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(bold=True, color="FFFFFF")

    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for row_idx, row in enumerate(sample_rows, start=2):
        for col_idx, h in enumerate(headers, start=1):
            ws.cell(row=row_idx, column=col_idx, value=row[h])

    widths = [42, 12, 10, 16, 20]
    for col_idx, w in enumerate(widths, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = w

    wb.save(output_path)
    return output_path


def _normalize_header(h: Any) -> str:
    s = str(h or "").strip().lower().replace("_", " ").replace("-", " ")
    if s in ("meal name", "meal", "meal package", "package", "combo", "product", "meal id"):
        return "meal_name"
    if s in ("bundle price", "meal price", "price", "combo price", "package price"):
        return "bundle_price"
    if s in ("market", "market code", "country", "region"):
        return "market_code"
    if s in ("size", "meal size"):
        return "size"
    if s in ("allocation method", "method", "pricing method", "rule"):
        return "allocation_method"
    return s


def import_meals_from_excel(file_path: str) -> List[Dict[str, Any]]:
    """Read meal package rows from an .xlsx or .csv file into standardized dicts."""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    if file_path.lower().endswith(".csv"):
        rows = []
        with open(file_path, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for raw in reader:
                norm = {_normalize_header(k): (v.strip() if isinstance(v, str) else v) for k, v in raw.items()}
                if norm.get("meal_name"):
                    rows.append(norm)
        return rows

    if not has_openpyxl():
        raise RuntimeError("openpyxl is not installed. Please install openpyxl or import a .csv file.")

    import openpyxl
    wb = openpyxl.load_workbook(file_path, data_only=True)
    ws = wb.active
    raw_rows = list(ws.iter_rows(values_only=True))
    if not raw_rows:
        return []

    headers = [_normalize_header(h) for h in raw_rows[0]]
    result = []
    for r in raw_rows[1:]:
        if not any(v is not None and str(v).strip() != "" for v in r):
            continue
        item = {}
        for idx, val in enumerate(r):
            if idx < len(headers) and headers[idx]:
                item[headers[idx]] = val.strip() if isinstance(val, str) else val
        if item.get("meal_name"):
            result.append(item)
    return result


def export_meal_pricing_excel(batch_result: Dict[str, Any], output_path: str) -> str:
    """
    Export decomposed meal packages & derived item prices to a formatted .xlsx workbook
    with live Excel formulas (or .csv fallback if openpyxl is unavailable).
    """
    meals = batch_result.get("meals", [])

    if output_path.lower().endswith(".csv") or not has_openpyxl():
        if not output_path.lower().endswith(".csv"):
            output_path = os.path.splitext(output_path)[0] + ".csv"
        fieldnames = [
            "Meal ID", "Meal Name", "Size", "Market", "Currency", "Allocation Method",
            "Bundle Price", "Item SKU", "Item Name", "Role", "Qty",
            "A La Carte Price", "Derived Price", "Derived Gross", "Derived Net",
            "Tax Amount", "Discount Amount", "Discount %", "Weight %", "Reconciliation"
        ]
        with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for m in meals:
                mk = m["market"]
                ps = m["pricing_summary"]
                rec = m["reconciliation"]["status"]
                for it in m["items"]:
                    writer.writerow({
                        "Meal ID": m["meal_id"],
                        "Meal Name": m["meal_name"],
                        "Size": m["size"],
                        "Market": mk["market_code"],
                        "Currency": mk["currency"],
                        "Allocation Method": mk["allocation_method"],
                        "Bundle Price": ps["bundle_price"],
                        "Item SKU": it["sku"],
                        "Item Name": it["item_name"],
                        "Role": it["role"],
                        "Qty": it["qty"],
                        "A La Carte Price": it["alacarte_price"],
                        "Derived Price": it["derived_price"],
                        "Derived Gross": it["derived_price_gross"],
                        "Derived Net": it["derived_price_net"],
                        "Tax Amount": it["tax_amount"],
                        "Discount Amount": it["discount_amount"],
                        "Discount %": it["discount_pct"],
                        "Weight %": it["allocation_weight_pct"],
                        "Reconciliation": rec,
                    })
        return output_path

    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    wb = openpyxl.Workbook()

    # Shared styles
    navy_fill = PatternFill("solid", fgColor="1F4E78")
    sub_fill = PatternFill("solid", fgColor="D9E1F2")
    pass_fill = PatternFill("solid", fgColor="E2EFDA")
    white_bold = Font(bold=True, color="FFFFFF")
    bold_font = Font(bold=True)
    title_font = Font(bold=True, size=14, color="1F4E78")
    thin_side = Side(border_style="thin", color="CCCCCC")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    # ---------------------------------------------------------
    # Sheet 1: Executive_Summary
    # ---------------------------------------------------------
    ws_sum = wb.active
    ws_sum.title = "Executive_Summary"
    ws_sum["A1"] = "Meal Package Decomposition & Derived Pricing Report"
    ws_sum["A1"].font = title_font

    summary = batch_result.get("summary", {})
    kpi_rows = [
        ("Total Meal Packages Analyzed", batch_result.get("meal_count", len(meals))),
        ("Total Derived Item Lines", batch_result.get("total_item_lines", 0)),
        ("Total Bundle Value", summary.get("total_bundle_value", 0.0)),
        ("Total À La Carte Value", summary.get("total_alacarte_value", 0.0)),
        ("Total Bundle Discount Value", summary.get("total_discount_value", 0.0)),
        ("Average Bundle Discount (%)", round(summary.get("average_discount_pct", 0.0) / 100.0, 4)),
        ("Reconciliation Audit Status", summary.get("reconciliation_status", "ALL_PASS")),
    ]

    ws_sum["A3"] = "KPI Metric"
    ws_sum["B3"] = "Value"
    for col in ("A3", "B3"):
        ws_sum[col].fill = navy_fill
        ws_sum[col].font = white_bold

    for idx, (label, val) in enumerate(kpi_rows, start=4):
        ws_sum.cell(row=idx, column=1, value=label).font = bold_font
        c = ws_sum.cell(row=idx, column=2, value=val)
        if "Value" in label:
            c.number_format = "#,##0.00"
        elif "(%)" in label:
            c.number_format = "0.00%"
        elif label == "Reconciliation Audit Status":
            c.fill = pass_fill
            c.font = bold_font

    # Per-meal rollup table on Summary sheet
    start_row = 13
    sum_headers = [
        "Meal ID", "Meal Name", "Size", "Market", "Currency", "Method",
        "Bundle Price", "À La Carte Sum", "Bundle Discount", "Discount %", "Reconciliation"
    ]
    for col_idx, h in enumerate(sum_headers, start=1):
        c = ws_sum.cell(row=start_row, column=col_idx, value=h)
        c.fill = navy_fill
        c.font = white_bold
        c.alignment = Alignment(horizontal="center")

    for r_offset, m in enumerate(meals, start=1):
        r = start_row + r_offset
        mk = m["market"]
        ps = m["pricing_summary"]
        ws_sum.cell(row=r, column=1, value=m["meal_id"])
        ws_sum.cell(row=r, column=2, value=m["meal_name"])
        ws_sum.cell(row=r, column=3, value=m["size"])
        ws_sum.cell(row=r, column=4, value=mk["market_code"])
        ws_sum.cell(row=r, column=5, value=mk["currency"])
        ws_sum.cell(row=r, column=6, value=mk["allocation_method"])
        c_bp = ws_sum.cell(row=r, column=7, value=ps["bundle_price"])
        c_al = ws_sum.cell(row=r, column=8, value=ps["total_alacarte_price"])
        c_da = ws_sum.cell(row=r, column=9, value=f"=H{r}-G{r}")
        c_dp = ws_sum.cell(row=r, column=10, value=f"=IF(H{r}>0,I{r}/H{r},0)")
        c_rc = ws_sum.cell(row=r, column=11, value=m["reconciliation"]["status"])
        c_bp.number_format = "#,##0.00"
        c_al.number_format = "#,##0.00"
        c_da.number_format = "#,##0.00"
        c_dp.number_format = "0.00%"
        if m["reconciliation"]["status"] == "PASS":
            c_rc.fill = pass_fill

    for col_idx, w in enumerate([14, 38, 10, 10, 10, 18, 14, 15, 16, 12, 15], start=1):
        ws_sum.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = w

    # ---------------------------------------------------------
    # Sheet 2: Item_Breakdown (with live Excel formulas!)
    # ---------------------------------------------------------
    ws_det = wb.create_sheet(title="Item_Breakdown")
    det_headers = [
        "Meal ID", "Meal Name", "Size", "Market", "Currency", "Allocation Method",
        "Bundle Price", "Item SKU", "Item Name", "Role", "Qty",
        "À La Carte Price", "Derived Price", "Derived Gross", "Derived Net",
        "Tax Amount", "Discount Amount (Formula)", "Discount % (Formula)", "Weight % (Formula)"
    ]
    for col_idx, h in enumerate(det_headers, start=1):
        c = ws_det.cell(row=1, column=col_idx, value=h)
        c.fill = navy_fill
        c.font = white_bold
        c.alignment = Alignment(horizontal="center")

    row_num = 2
    for m in meals:
        mk = m["market"]
        ps = m["pricing_summary"]
        for it in m["items"]:
            ws_det.cell(row=row_num, column=1, value=m["meal_id"])
            ws_det.cell(row=row_num, column=2, value=m["meal_name"])
            ws_det.cell(row=row_num, column=3, value=m["size"])
            ws_det.cell(row=row_num, column=4, value=mk["market_code"])
            ws_det.cell(row=row_num, column=5, value=mk["currency"])
            ws_det.cell(row=row_num, column=6, value=mk["allocation_method"])
            ws_det.cell(row=row_num, column=7, value=ps["bundle_price"]).number_format = "#,##0.00"
            ws_det.cell(row=row_num, column=8, value=it["sku"])
            ws_det.cell(row=row_num, column=9, value=it["item_name"])
            ws_det.cell(row=row_num, column=10, value=it["role"])
            ws_det.cell(row=row_num, column=11, value=it["qty"])
            ws_det.cell(row=row_num, column=12, value=it["alacarte_price"]).number_format = "#,##0.00"
            ws_det.cell(row=row_num, column=13, value=it["derived_price"]).number_format = "#,##0.00"
            ws_det.cell(row=row_num, column=14, value=it["derived_price_gross"]).number_format = "#,##0.00"
            ws_det.cell(row=row_num, column=15, value=it["derived_price_net"]).number_format = "#,##0.00"
            ws_det.cell(row=row_num, column=16, value=it["tax_amount"]).number_format = "#,##0.00"
            # Live Excel formulas for transparency & auditability
            c_disc = ws_det.cell(row=row_num, column=17, value=f"=L{row_num}-M{row_num}")
            c_disc.number_format = "#,##0.00"
            c_dpct = ws_det.cell(row=row_num, column=18, value=f"=IF(L{row_num}>0,Q{row_num}/L{row_num},0)")
            c_dpct.number_format = "0.00%"
            c_wpct = ws_det.cell(row=row_num, column=19, value=f"=IF(G{row_num}>0,M{row_num}/G{row_num},0)")
            c_wpct.number_format = "0.00%"

            for ci in range(1, 20):
                ws_det.cell(row=row_num, column=ci).border = cell_border
            row_num += 1

    # Totals row with live SUM formulas
    if row_num > 2:
        ws_det.cell(row=row_num, column=1, value="TOTAL").font = bold_font
        for col_idx, col_let in [(12, "L"), (13, "M"), (14, "N"), (15, "O"), (16, "P"), (17, "Q")]:
            c = ws_det.cell(row=row_num, column=col_idx, value=f"=SUM({col_let}2:{col_let}{row_num - 1})")
            c.font = bold_font
            c.fill = sub_fill
            c.number_format = "#,##0.00"

    det_widths = [12, 34, 10, 9, 9, 18, 13, 14, 34, 11, 6, 15, 14, 14, 14, 12, 22, 18, 18]
    for col_idx, w in enumerate(det_widths, start=1):
        ws_det.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = w

    # ---------------------------------------------------------
    # Sheet 3: Market_Rules_Applied
    # ---------------------------------------------------------
    ws_mk = wb.create_sheet(title="Market_Rules_Applied")
    mk_headers = ["Market Code", "Market Name", "Currency", "Tax Mode", "Tax Rate", "Allocation Method", "Rounding", "Residual Target"]
    for col_idx, h in enumerate(mk_headers, start=1):
        c = ws_mk.cell(row=1, column=col_idx, value=h)
        c.fill = navy_fill
        c.font = white_bold

    seen_markets = {}
    for m in meals:
        mk = m["market"]
        seen_markets[mk["market_code"]] = mk

    for r_idx, mk in enumerate(seen_markets.values(), start=2):
        ws_mk.cell(row=r_idx, column=1, value=mk["market_code"])
        ws_mk.cell(row=r_idx, column=2, value=mk["market_name"])
        ws_mk.cell(row=r_idx, column=3, value=mk["currency"])
        ws_mk.cell(row=r_idx, column=4, value=mk["tax_mode"])
        c_tr = ws_mk.cell(row=r_idx, column=5, value=mk["tax_rate"])
        c_tr.number_format = "0.00%"
        ws_mk.cell(row=r_idx, column=6, value=mk["allocation_method"])
        ws_mk.cell(row=r_idx, column=7, value=mk["rounding_increment"])
        ws_mk.cell(row=r_idx, column=8, value=mk["residual_target_role"])

    for col_idx, w in enumerate([14, 22, 10, 12, 12, 20, 12, 16], start=1):
        ws_mk.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = w

    wb.save(output_path)
    return output_path


# =====================================================================
# Local HTTP / OpenAPI Bridge Server for Excel, Copilot, and Gemini
# =====================================================================
class LocalBridgeServer:
    """
    Lightweight local HTTP + OpenAPI 3.0 bridge so Excel (Power Query / Office Scripts /
    Python in Excel), Microsoft Copilot Studio, and Google Gemini can call the exact same
    Meal Decomposition, Market Rules, BigQuery, and SAS Viya MCP tools.
    """

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8788,
        get_context_cb: Optional[Callable[[], Dict[str, Any]]] = None,
        execute_tool_cb: Optional[Callable[[str, Dict[str, Any]], str]] = None,
    ):
        self.host = host
        self.port = int(port)
        self.get_context_cb = get_context_cb
        self.execute_tool_cb = execute_tool_cb
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self.is_running = False

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def _build_openapi_spec(self) -> Dict[str, Any]:
        return {
            "openapi": "3.0.3",
            "info": {
                "title": "SAS Agent — Meal Pricing, Market Skills & Multi-Source Bridge",
                "version": "2.0.0",
                "description": (
                    "Local HTTP bridge exposing Meal Package Decomposition, Market Pricing Rules, "
                    "BigQuery, and SAS Viya MCP tools for Excel, Microsoft Copilot, and Google Gemini."
                ),
            },
            "servers": [{"url": self.base_url}],
            "paths": {
                "/health": {
                    "get": {
                        "operationId": "getHealth",
                        "summary": "Check bridge status, active market, and loaded data sources",
                        "responses": {"200": {"description": "OK"}},
                    }
                },
                "/api/markets": {
                    "get": {
                        "operationId": "listMarkets",
                        "summary": "List all configured market pricing & tax rule profiles",
                        "responses": {"200": {"description": "Market profiles"}},
                    }
                },
                "/api/skills": {
                    "get": {
                        "operationId": "listSkills",
                        "summary": "List loaded agent skills and analytical methods",
                        "responses": {"200": {"description": "Agent skills"}},
                    }
                },
                "/api/meal/decompose": {
                    "post": {
                        "operationId": "decomposeMealPackage",
                        "summary": "Decompose a meal package into constituent items and derive market-compliant prices",
                        "requestBody": {
                            "required": True,
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {
                                            "meal_name": {"type": "string", "example": "Big Mac Meal"},
                                            "market_code": {"type": "string", "example": "US"},
                                            "bundle_price": {"type": "number", "example": 9.89},
                                            "size": {"type": "string", "example": "Medium"},
                                            "allocation_method": {"type": "string", "example": "proportional"},
                                        },
                                        "required": ["meal_name"],
                                    }
                                }
                            },
                        },
                        "responses": {"200": {"description": "Decomposed meal with derived item prices"}},
                    }
                },
                "/api/meal/decompose-batch": {
                    "post": {
                        "operationId": "decomposeMealBatch",
                        "summary": "Batch decompose multiple meal packages (for Excel tables / Power Query)",
                        "requestBody": {
                            "required": True,
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {
                                            "default_market": {"type": "string", "example": "US"},
                                            "meals": {
                                                "type": "array",
                                                "items": {"type": "object"},
                                            },
                                        },
                                        "required": ["meals"],
                                    }
                                }
                            },
                        },
                        "responses": {"200": {"description": "Batch decomposition results"}},
                    }
                },
                "/api/tools/call": {
                    "post": {
                        "operationId": "callUnifiedTool",
                        "summary": "Execute any unified tool (SAS Viya MCP, BigQuery, Meal Pricing, Market Rules, Supply Disruption)",
                        "requestBody": {
                            "required": True,
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {
                                            "name": {"type": "string", "example": "query_data_source"},
                                            "arguments": {"type": "object"},
                                        },
                                        "required": ["name"],
                                    }
                                }
                            },
                        },
                        "responses": {"200": {"description": "Tool execution output"}},
                    }
                },
                "/api/supply/simulate": {
                    "post": {
                        "operationId": "simulateSupplyDisruption",
                        "summary": "Simulate ingredient supply outage or cost shock across one or all markets",
                        "requestBody": {
                            "required": True,
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {
                                            "ingredient": {"type": "string", "example": "tomato"},
                                            "market_code": {"type": "string", "example": "ES"},
                                            "scenario": {"type": "string", "example": "outage"},
                                            "cost_increase_pct": {"type": "number", "example": 40},
                                            "compare_all_markets": {"type": "boolean", "example": False},
                                        },
                                        "required": ["ingredient"],
                                    }
                                }
                            },
                        },
                        "responses": {"200": {"description": "Supply disruption impact report"}},
                    }
                },
            },
        }

    def start(self) -> str:
        if self.is_running:
            return self.base_url

        bridge = self

        class BridgeHandler(BaseHTTPRequestHandler):
            def _send_json(self, status_code: int, payload: Any):
                body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
                self.send_response(status_code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_OPTIONS(self):
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
                self.end_headers()

            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path.rstrip("/") or "/"
                qs = urllib.parse.parse_qs(parsed.query)
                ctx = bridge.get_context_cb() if bridge.get_context_cb else {}

                if path in ("/", "/health"):
                    self._send_json(200, {
                        "status": "ok",
                        "service": "SAS Agent Local Bridge (Excel / Copilot / Gemini)",
                        "base_url": bridge.base_url,
                        "openapi_url": f"{bridge.base_url}/openapi.json",
                        "active_market": ctx.get("active_market", "US"),
                        "data_sources": ctx.get("data_sources", []),
                    })
                elif path == "/openapi.json":
                    self._send_json(200, bridge._build_openapi_spec())
                elif path == "/api/markets":
                    market_mgr = ctx.get("market_mgr")
                    self._send_json(200, {"markets": market_mgr.list_markets() if market_mgr else []})
                elif path == "/api/skills":
                    skills_mgr = ctx.get("skills_mgr")
                    self._send_json(200, {"skills": skills_mgr.list_skills() if skills_mgr else []})
                elif path == "/api/tools":
                    tools = ctx.get("tools", [])
                    self._send_json(200, {
                        "tools": [
                            {
                                "name": getattr(t, "name", ""),
                                "description": getattr(t, "description", ""),
                                "inputSchema": getattr(t, "inputSchema", {}),
                            }
                            for t in tools
                        ]
                    })
                elif path == "/api/meal/decompose":
                    # Convenient GET support for Excel Power Query / WEBSERVICE()
                    pricing = ctx.get("pricing_engine")
                    meal = qs.get("meal", qs.get("meal_name", ["Big Mac Meal"]))[0]
                    market = qs.get("market", qs.get("market_code", [ctx.get("active_market", "US")]))[0]
                    size = qs.get("size", [None])[0]
                    bp_raw = qs.get("bundle_price", [None])[0]
                    bp = float(bp_raw) if bp_raw else None
                    method = qs.get("method", qs.get("allocation_method", [None]))[0]
                    res = pricing.decompose_meal(meal, market, bp, size, method)
                    self._send_json(200, res)
                elif path == "/api/supply/simulate":
                    pricing = ctx.get("pricing_engine")
                    ing = qs.get("ingredient", ["tomato"])[0]
                    market = qs.get("market", qs.get("market_code", [ctx.get("active_market", "US")]))[0]
                    scen = qs.get("scenario", ["outage"])[0]
                    pct = float(qs.get("cost_increase_pct", ["0"])[0] or 0)
                    all_m = qs.get("compare_all_markets", ["false"])[0].lower() in ("true", "1", "yes")
                    res = pricing.simulate_supply_disruption(ing, market, scen, pct, all_m)
                    self._send_json(200, res)
                else:
                    self._send_json(404, {"error": f"Unknown endpoint: {path}"})

            def do_POST(self):
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path.rstrip("/")
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    data = json.loads(raw_body.decode("utf-8"))
                except Exception as e:
                    self._send_json(400, {"error": f"Invalid JSON body: {e}"})
                    return

                ctx = bridge.get_context_cb() if bridge.get_context_cb else {}
                pricing = ctx.get("pricing_engine")

                try:
                    if path == "/api/meal/decompose":
                        res = pricing.decompose_meal(
                            meal_name=data.get("meal_name", "Big Mac Meal"),
                            market_code=data.get("market_code") or ctx.get("active_market", "US"),
                            bundle_price=data.get("bundle_price"),
                            size=data.get("size"),
                            allocation_method=data.get("allocation_method"),
                        )
                        self._send_json(200, res)
                    elif path == "/api/meal/decompose-batch":
                        res = pricing.decompose_batch(
                            meals=data.get("meals", []),
                            default_market=data.get("default_market") or ctx.get("active_market", "US"),
                            allocation_method=data.get("allocation_method"),
                        )
                        self._send_json(200, res)
                    elif path == "/api/supply/simulate":
                        res = pricing.simulate_supply_disruption(
                            ingredient=data.get("ingredient", "tomato"),
                            market_code=data.get("market_code") or ctx.get("active_market", "US"),
                            scenario=data.get("scenario", "outage"),
                            cost_increase_pct=float(data.get("cost_increase_pct") or 0.0),
                            compare_all_markets=bool(data.get("compare_all_markets", False)),
                        )
                        self._send_json(200, res)
                    elif path == "/api/tools/call":
                        tname = data.get("name", "")
                        targs = data.get("arguments", {})
                        if not tname:
                            self._send_json(400, {"error": "Missing 'name' field"})
                            return
                        if bridge.execute_tool_cb:
                            out = bridge.execute_tool_cb(tname, targs)
                            try:
                                parsed_out = json.loads(out)
                            except Exception:
                                parsed_out = {"result": out}
                            self._send_json(200, parsed_out)
                        else:
                            self._send_json(500, {"error": "Tool executor not attached"})
                    else:
                        self._send_json(404, {"error": f"Unknown endpoint: {path}"})
                except Exception as e:
                    self._send_json(500, {"error": str(e)})

            def log_message(self, format, *args):
                pass

        self._server = ThreadingHTTPServer((self.host, self.port), BridgeHandler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        self.is_running = True
        return self.base_url

    def stop(self):
        if self._server:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
        self._server = None
        self._thread = None
        self.is_running = False
