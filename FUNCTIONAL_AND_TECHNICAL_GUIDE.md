# Functional & Technical Guide — SAS Agent (v2)

This document explains in detail **what every screen and button does**, **which business criteria and mathematical formulas** drive each simulation, **where to modify every calculation** in code or JSON configuration files, **what the AI can and cannot do today**, and a practical **roadmap of high-value features** the AI can grow into.

---

## 1. Interface Map: What Every Screen and Button Does

The desktop application ([app.py](file:///c:/Repositorios/sas-mcp-http/app.py)) is organized into a **left navigation sidebar**, a **clean top header**, and **4 main views**.

### A. Left Sidebar & Top Header

| Element | What it does |
|---|---|
| **`💬 AI Assistant`** | Opens the conversational workspace with the AI agent (default landing view). |
| **`🍔 Meal Pricing`** | Opens the executive dashboard for meal package decomposition, market-compliant price derivation, Excel import/export, and the Supply Disruption *What-If* simulator. |
| **`⚡ Tools & Models`** | Lets power users inspect and run any SAS Viya MCP model or platform tool directly via an auto-generated parameter form. |
| **`⚙️ Setup & Sources`** | Admin & configuration hub: data sources (SAS Viya, BigQuery, Excel), local HTTP/OpenAPI bridge, editable market rule profiles, and agent skills. |
| **`🍟 Load Demo Data`** *(bottom-left)* | Activates **McDonald's Demo Mode**: loads simulated SAS Viya Consumer Intelligence tools (Top 20 customers, consumption profiles, product KPIs) alongside simulated BigQuery datasets and the meal pricing engine—no live credentials required. |
| **`Market` Selector (`US`, `UK`, `ES`, `DE`)** *(top-right)* | Globally switches the active market. Immediately recalculates the *Meal Pricing* view and updates the AI agent's system prompt with the selected market's tax rules, currency, rounding, and allocation method. |
| **Status Pill (`● Ready` / `● Demo Mode Active` / `● Viya Live`)** | Displays the live connection status to SAS Viya MCP and indicates when the AI agent is actively reasoning (`● Thinking...`). |
| **Top Menu (`Connection` & `AI Agent`)** | Quick access to reconnect Viya MCP, edit Bearer tokens, trigger OAuth 2.0 re-login, toggle SSL/HTTPS certificate verification, open the PII Vault, and switch AI providers. |

---

### B. Screen 1: `💬 AI Assistant`

| Button / Control | What it does |
|---|---|
| **`＋ New Chat`** | Starts a fresh conversation, resets the LLM message history, and creates a new isolated PII Vault for that session. |
| **Session Search / `Rename` / `Delete`** | Filters, renames, or deletes saved chat sessions persisted on disk (`sessions/*.json`). |
| **`Model` Selectors (Provider + Model)** | Hot-switches between `gemini`, `openai`, `azure_copilot`, `claude`, `ollama`, and `llamacpp`, plus the specific model name. |
| **`🛡️ Privacy Shield (DLP)`** | When enabled, automatically masks emails, SSNs, DNI/NIE, US/ES phone numbers, bank accounts, ABA routing numbers, IBANs, and credit cards **before** prompts reach cloud LLMs. Locally unmasks parameters when calling SAS Viya tools and re-masks tool outputs before returning them to the LLM. |
| **`PII Vault`** | Opens an audit table showing every protected sensitive value in the current session alongside the pseudonym sent to the AI. |
| **`API Keys`** | Opens the AI provider configuration dialog (provider, Base URL, model, and per-provider API keys saved to `config.json`). |
| **`Try asking:` Starter Chips** | 3 clickable prompt suggestions (*Decompose Big Mac Meal*, *Compare US vs ES vs UK*, *Tomato Supply Outage*) that pre-fill the input box so any business user immediately knows what they can ask. |
| **`Send ➤`** *(or `Enter`)* | Sends the prompt to the agent. When data or calculations are needed, the agent autonomously invokes the appropriate tools (Viya MCP, BigQuery, Meal Pricing, Supply What-If) and displays the unmasked final answer. |

---

### C. Screen 2: `🍔 Meal Pricing`

| Button / Control | What it does |
|---|---|
| **`Meal Package` Selector** | Lists the 10 built-in catalog meal packages and also accepts **any free-text meal name** (e.g., `"Spicy McChicken Combo"`). |
| **`Size` Selector** | Switches size-dependent components (`Regular`, `Medium`, `Large`) and applies the active market's `size_upcharges`. |
| **`Price Override` Field** | Optional. If filled (e.g., `10.50`), overrides the market catalog bundle price with the entered amount. |
| **`Rule Override` Selector** | Optional. Defaults to `(Market Default)` from `markets/<MARKET>.json`, or lets you test `proportional`, `fixed_side_drink`, or `discount_cap` side by side. |
| **`▶ Decompose & Price`** | Breaks the selected meal package into constituent items, derives gross/net/tax prices, updates the **4 KPI cards**, and populates the breakdown table. |
| **`🌍 Compare Markets`** | Runs decomposition for the selected meal across **all configured markets** (`US`, `UK`, `ES`, `DE`) simultaneously to compare rule and tax impacts. |
| **`🚨 Supply What-If...`** | Opens the focused Supply Chain Disruption & Ingredient Cost Shock simulator dialog (see Section 2.C). |
| **`📄 Sample Template`** | Generates a ready-to-use `.xlsx` (or `.csv`) Excel template pre-filled with 7 sample meal packages. |
| **`📂 Import Excel / CSV`** | Imports a meal package table from `.xlsx` or `.csv` (flexible column matching: `Meal Name`, `Package`, `Bundle Price`, `Market`, `Size`, `Allocation Method`), batch-processes every row, and updates the KPI cards and table. |
| **`💾 Export Excel (.xlsx)`** | Exports the current results to a formatted 3-sheet `.xlsx` workbook: `Executive_Summary`, `Item_Breakdown` (with **live Excel formulas** like `=L2-M2`, `=IF(...)`, and `=SUM(...)`), and `Market_Rules_Applied`. |

---

### D. Screen 3: `⚡ Tools & Models`

| Button / Control | What it does |
|---|---|
| **Search Box + `Available Actions` List** | Displays all available tools (the 6 built-in platform tools + remote SAS Viya MCP tools or Demo Mode tools). |
| **`Parameters` Panel** | Dynamically generates input fields from each tool's JSON `inputSchema` (strings, numbers, booleans, JSON objects/arrays). |
| **`▶ Run Action`** | Executes the selected tool directly without going through the LLM and prints the full response in `Output`. |
| **`Copy` / `Clear`** | Copies the output to the clipboard or clears the output console. |

---

### E. Screen 4: `⚙️ Setup & Sources`

Organized into 3 clean sub-tabs:

1. **`Data Sources & Excel Bridge`**:
   - **`↻ Refresh Sources`**: Refreshes status (`live`, `demo`, `demo_simulated`, `local_file`) for SAS Viya MCP, Google BigQuery, and local Excel/CSV.
   - **`▶ Test BigQuery Query`**: Runs a test query against BigQuery's `meal_packages` dataset for the active market and displays results in *Tools & Models*.
   - **`↻ Reconnect Viya MCP`**: Re-initializes the connection to the SAS Viya MCP server configured in `config.json`.
   - **`▶ Start / ⏹ Stop Local Bridge`**: Starts or stops the local HTTP/OpenAPI 3.0 server at `http://127.0.0.1:8788`.
   - **`Copy OpenAPI Spec URL`**: Copies `http://127.0.0.1:8788/openapi.json` for 1-click import into **Microsoft Copilot Studio** or **Google Gemini Extensions**.
   - **`Copy Excel Power Query`**: Copies a ready-to-paste Power Query M script for **Excel → Data → Get Data → From Other Sources → Blank Query → Advanced Editor**.
2. **`Market Pricing Rules`**:
   - View and edit each market's JSON profile (`markets/US.json`, `UK.json`, `ES.json`, `DE.json`).
   - **`Save Rules`**: Validates and saves the JSON file to `markets/`, immediately updating both the Meal Pricing Engine and the AI agent.
   - **`＋ New Market`**: Creates a new `markets/<CODE>.json` profile (e.g., `FR`, `CA`, `JP`) cloned from the active market.
3. **`Agent Skills`**:
   - Lists modular skills in `skills/*.json`.
   - **`Toggle Enable / Disable`**: Turns individual skills on/off and updates the AI agent's system prompt immediately.
   - **`↻ Reload Skills`**: Reloads skill files from the `skills/` directory.

---

## 2. Simulations, Business Criteria, Formulas & Where to Modify Them

### A. Meal Package Decomposition & Price Derivation

**Where the code lives:**
- Core engine: [meal_pricing.py](file:///c:/Repositorios/sas-mcp-http/meal_pricing.py)
  - À la carte item catalog (`MENU_ITEMS_CATALOG`): lines 26–60
  - Market baseline catalog multipliers (`MARKET_CATALOG_SCALE`): lines 18–23
  - Level-1 meal package recipes (`MEAL_PACKAGES_CATALOG`): lines 155–299
  - Meal resolution (exact / alias / fuzzy / synthesized): `_resolve_meal_recipe` (line 353)
  - Tax split calculation: `_compute_tax_split` (line 413)
  - Main derivation & reconciliation engine: `decompose_meal` (line 427)
- Editable rules (no Python changes required): `markets/` ([US.json](file:///c:/Repositorios/sas-mcp-http/markets/US.json), [UK.json](file:///c:/Repositorios/sas-mcp-http/markets/UK.json), [ES.json](file:///c:/Repositorios/sas-mcp-http/markets/ES.json), [DE.json](file:///c:/Repositorios/sas-mcp-http/markets/DE.json)).

#### Step-by-step criteria & formulas:
1. **Meal Resolution (`_resolve_meal_recipe`)**:
   - Checks exact `meal_id` / `meal_name` (`EXACT`), then `aliases` (`EXACT_ALIAS`), then token overlap ≥2 keywords (`FUZZY_MATCH`). If the meal name is completely unseen, synthesizes a standard breakfast or lunch/dinner template (`INFERRED_TEMPLATE`) so analyst workflows are never blocked.
2. **Size Resolution (`_normalize_size`, line 308)**:
   - Resolves `Regular`, `Medium`, or `Large` (from explicit input or meal text), swaps size-mapped side/beverage SKUs (e.g., `SKU-FRY-M` → `SKU-FRY-L`), and adds the market's `size_upcharges`.
3. **Price Derivation Methods (`decompose_meal`, lines 485–557)**:
   Let $P_{\text{bundle}}$ be the meal bundle price and $P_{\text{alc}, i}$ be each component's à la carte price (total $S_{\text{alc}} = \sum P_{\text{alc}, i}$):
   - **`proportional`** *(default for `US` and `UK`)*:
     $$P_{\text{deriv}, i} = \text{round}_{\Delta}\!\left(\frac{P_{\text{alc}, i}}{S_{\text{alc}}} \cdot P_{\text{bundle}}\right)$$
   - **`fixed_side_drink`** *(default for `ES`)*:
     Assigns fixed bundle prices from `fixed_bundle_prices` (e.g., Spain `side = €2.10`, `beverage = €1.60`, capped at their à la carte price) while the main entrée (`residual_target_role = "main"`) absorbs the remaining bundle value. Safely falls back to `proportional` if the bundle price is below the fixed sum.
   - **`discount_cap`** *(default for `DE`)*:
     Computes total bundle discount $D = \max(0, S_{\text{alc}} - P_{\text{bundle}})$, distributes it proportionally, and enforces per-role caps from `discount_caps` (e.g., Germany beverage max `15%`, side max `25%`). Any capped overflow discount is redistributed to the main entrée.
4. **Rounding & Exact Reconciliation (lines 559–566)**:
   - Rounds each derived price to the market's `rounding_increment` (e.g., `0.01` in US/UK/DE, `0.05` in ES via `_round_to_increment`, line 302).
   - Computes rounding residual $\text{diff} = P_{\text{bundle}} - \sum P_{\text{deriv}, i}$ and applies it to `residual_target_role` (`main`), guaranteeing **exact reconciliation (`variance = 0.00`, status `PASS`)**.
5. **Tax Split (`_compute_tax_split`, line 413)**:
   - For `tax_mode == "inclusive"` (`UK` 20%, `ES` 10%, `DE` 19%):
     $$P_{\text{gross}} = P_{\text{deriv}}, \quad P_{\text{net}} = \frac{P_{\text{gross}}}{1 + t}, \quad \text{Tax} = P_{\text{gross}} - P_{\text{net}}$$
   - For `tax_mode == "exclusive"` (`US` 8.25%):
     $$P_{\text{net}} = P_{\text{deriv}}, \quad \text{Tax} = P_{\text{net}} \cdot t, \quad P_{\text{gross}} = P_{\text{net}} + \text{Tax}$$
6. **Per-Item Audit Metrics**:
   - $\text{Discount}_i = P_{\text{alc}, i} - P_{\text{deriv}, i}$
   - $\text{Discount \%}_i = \frac{\text{Discount}_i}{P_{\text{alc}, i}} \times 100$
   - $\text{Weight \%}_i = \frac{P_{\text{deriv}, i}}{P_{\text{bundle}}} \times 100$

---

### B. Multi-Market Comparison (`compare_markets`)

**Where the code lives:** `MealPricingEngine.compare_markets` in [meal_pricing.py](file:///c:/Repositorios/sas-mcp-http/meal_pricing.py) (line 701).

Runs `decompose_meal` for the same meal and size across `US`, `UK`, `ES`, and `DE`, applying each market's currency, catalog scaling, tax policy, allocation method, and rounding increment.

---

### C. Supply Chain Disruption & Ingredient Cost Shock Simulator

**Where the code lives:** [meal_pricing.py](file:///c:/Repositorios/sas-mcp-http/meal_pricing.py)
- Baseline unit costs for 16 ingredients (`INGREDIENT_COSTS_BASE`): lines 25–42
- Level-2 SKU → Ingredient BOM (`SKU_INGREDIENT_BOM`): lines 45–152 (defines `units`, `critical`, `removable`, and `mitigation`)
- Simulation engine: `simulate_supply_disruption` (line 755)

#### Criteria & formulas:
1. **Ingredient Matching (`_resolve_ingredient_key`, line 741)**:
   Accepts English keys (`tomato`, `potatoes`, `beef_patty`, `egg`, etc.) as well as multilingual aliases (`tomate`, `patatas`, `carne`, `huevo`, `queso`).
2. **`outage` Scenario (Supply Shortage / Stockout)**:
   - Identifies all SKUs containing the ingredient and every meal package that includes those SKUs.
   - **If `critical = True`** (e.g., `potatoes` for French Fries, `beef_patty` for Big Mac):
     - Severity: `HIGH (Unavailable without substitute)`.
     - Estimated weekly net revenue at risk: $V_{\text{weekly}} \times P_{\text{net}}$ (reference weekly volume `12,500` units for flagship meals, `7,800` for others — editable at line 839).
   - **If `removable = True`** (e.g., `tomato` on *Quarter Pounder Deluxe* and *McCrispy Deluxe*):
     - Severity: `MEDIUM (Removable / Downgrade available)`.
     - Estimated demand friction: `12%` of weekly net revenue ($0.12 \times V_{\text{weekly}} \times P_{\text{net}}$ — editable at line 848).
     - Recommended bundle price: deducts the removed ingredient cost (grossed up by tax in `tax_inclusive` markets) and rounds to the market increment.
3. **`cost_shock` Scenario (Supplier Inflation, e.g. `+45%`)**:
   - Cost delta per meal: $\Delta C = \sum (\text{local\_unit\_cost} \times \text{units} \times \frac{\%\text{increase}}{100})$.
   - Net margin erosion: $\frac{\Delta C}{P_{\text{net}}} \times 100$.
   - Estimated weekly cost hit: $V_{\text{weekly}} \times \Delta C$.
   - **Recommended bundle price to protect margin**:
     - In `inclusive` markets (`ES`, `UK`, `DE`): $P_{\text{rec}} = \text{round}_{\Delta}\!\left(P_{\text{bundle}} + \Delta C \cdot (1 + t)\right)$ *(pass-through must also cover VAT)*.
     - In `exclusive` markets (`US`): $P_{\text{rec}} = \text{round}_{\Delta}\!\left(P_{\text{bundle}} + \Delta C\right)$.
   - Severity thresholds: `HIGH` if erosion ≥ `2.0%`, `MEDIUM` if ≥ `0.8%`, `LOW` if `< 0.8%` (line 861).

---

### D. Quick Reference: Where to Modify Any Rule or Calculation

| What you want to change | Exact file & location |
|---|---|
| Tax rate/mode, currency, default method, rounding, or Viya/BigQuery table mappings | `markets/<MARKET>.json` (or edit live in `⚙️ Setup & Sources → Market Pricing Rules`) |
| Agent skill instructions / analytical playbooks | `skills/*.json` |
| À la carte prices, meal recipes, or market catalog multipliers | [meal_pricing.py](file:///c:/Repositorios/sas-mcp-http/meal_pricing.py) (`MARKET_CATALOG_SCALE`, `MENU_ITEMS_CATALOG`, `MEAL_PACKAGES_CATALOG`) |
| Level-2 ingredients per SKU, unit costs, criticality, or mitigations | [meal_pricing.py](file:///c:/Repositorios/sas-mcp-http/meal_pricing.py) (`INGREDIENT_COSTS_BASE`, `SKU_INGREDIENT_BOM`) |
| Price derivation math (`proportional`, `fixed_side_drink`, `discount_cap`) | [meal_pricing.py](file:///c:/Repositorios/sas-mcp-http/meal_pricing.py) → `decompose_meal` (line 427) |
| Weekly volume assumptions or `12%` outage friction rate | [meal_pricing.py](file:///c:/Repositorios/sas-mcp-http/meal_pricing.py) → `simulate_supply_disruption` (lines 839–861) |
| Exported Excel sheets, styling, or live formulas | [excel_bridge.py](file:///c:/Repositorios/sas-mcp-http/excel_bridge.py) → `export_meal_pricing_excel` (line 140) |
| Local REST / OpenAPI endpoints | [excel_bridge.py](file:///c:/Repositorios/sas-mcp-http/excel_bridge.py) → `LocalBridgeServer` (line 374) |
| Live BigQuery connection or additional data sources | [data_sources.py](file:///c:/Repositorios/sas-mcp-http/data_sources.py) → `BigQueryDataSource` (line 111) & `PlatformToolsRegistry` (line 278) |
| LLM providers, endpoints, or tool-call turn limit (`max_turns = 8`) | [llm_client.py](file:///c:/Repositorios/sas-mcp-http/llm_client.py) → `LLM_PRESETS` (line 9) & `LLMAgent` (line 125) |
| PII masking / DLP patterns | [pii_manager.py](file:///c:/Repositorios/sas-mcp-http/pii_manager.py) |

---

### E. Editable Calculation Formulas, Complete Variable Catalog & Flow Diagram

Users can edit the live mathematical equations directly in the app (**`⚙️ Setup & Sources → Calculation Formulas`**) with safe AST validation, dry-run testing, and **1-click version rollback** (`formulas/versions.json` managed by [formula_manager.py](file:///c:/Repositorios/sas-mcp-http/formula_manager.py)).

#### 1. Visual Flow Diagram: Where Each Equation Runs Today (and Where New Ones Plug In)

```mermaid
flowchart TD
    UI["User / Excel / AI Agent Request"] --> Router{"Calculation Pipeline"}

    Router -->|"Meal Pricing & Excel"| DM["meal_pricing.py :: decompose_meal()"]
    DM -->|"Method = proportional"| EQ1["Formula 1: derived_proportional"]
    DM -->|"Method = fixed_side_drink / discount_cap"| Builtin["Market Rule Allocation"]
    EQ1 --> Recon["Rounding & Exact 0.00 Reconciliation"]
    Builtin --> Recon
    Recon --> Tax["meal_pricing.py :: _compute_tax_split()"]
    Tax -->|"tax_mode == inclusive (UK, ES, DE)"| EQ2["Formula 2: tax_net_inclusive"]
    Tax -->|"tax_mode == exclusive (US)"| EQ3["Formula 3: tax_gross_exclusive"]
    EQ2 --> Out1["Output: Item Breakdown + Excel + API"]
    EQ3 --> Out1

    Router -->|"Supply Disruption What-If"| SD["meal_pricing.py :: simulate_supply_disruption()"]
    SD -->|"scenario == outage"| EQ5["Formula 5: supply_outage_rev_risk"]
    SD -->|"scenario == cost_shock"| EQ4["Formula 4: supply_cost_shock_price"]
    EQ5 --> Out2["Output: Supply Risk & Mitigation Report"]
    EQ4 --> Out2

    NewEQ["NEW CUSTOM EQUATION (e.g. promo_margin_floor)"] -.->|"1. Register in FACTORY_FORMULAS (formula_manager.py)"| FM["FormulaManager (Auto UI + Versioning + Rollback)"]
    FM -.->|"2. Call self.formula_mgr.evaluate('my_key', ctx)"| DM
    FM -.->|"or plug into"| SD
```

#### 2. Complete Variable Catalog (All Variables Available Across the App)

##### A. Meal Price Derivation Variables (`derived_proportional`)
| Variable | Type | Example | Meaning |
|---|---|---|---|
| `alacarte_price` | `float` | `5.89` | Extended à la carte price for the current component (`unit_price * qty`) in market currency. |
| `total_alacarte` | `float` | `11.37` | Sum of à la carte prices of all items in the meal package. |
| `bundle_price` | `float` | `9.89` | Target meal bundle price (market catalog price + size upcharge, or user override). |
| `qty` | `int` | `1` | Quantity of this component inside the meal package. |
| `tax_rate` | `float` | `0.0825` | Active market tax rate as a decimal (`0.10` = 10%, `0.20` = 20%). |
| `rounding_increment` | `float` | `0.01` | Active market rounding step (`0.01` for US/UK/DE, `0.05` for ES). |
| `item_count` | `int` | `3` | Total number of component lines in the meal package. |

##### B. Tax Split Variables (`tax_net_inclusive`, `tax_gross_exclusive`)
| Variable | Type | Example | Meaning |
|---|---|---|---|
| `derived_price` | `float` | `5.10` | The reconciled derived item price before tax split. |
| `tax_rate` | `float` | `0.10` | Active market VAT / IVA / MwSt / Sales Tax rate as a decimal. |
| `rounding_increment` | `float` | `0.05` | Active market rounding step. |

##### C. Supply Cost Shock Variables (`supply_cost_shock_price`)
| Variable | Type | Example | Meaning |
|---|---|---|---|
| `bundle_price` | `float` | `9.85` | Current market bundle price of the affected meal. |
| `cost_delta` | `float` | `0.20` | Incremental supplier cost per meal caused by the ingredient price shock. |
| `tax_rate` | `float` | `0.10` | Active market tax rate as a decimal. |
| `is_tax_inclusive` | `int` (`0`/`1`) | `1` | `1` if market quotes tax-inclusive prices (`UK`, `ES`, `DE`), `0` if tax-exclusive (`US`). |
| `rounding_increment` | `float` | `0.05` | Active market rounding step. |
| `net_price` | `float` | `8.95` | Current net (ex-tax) revenue of the meal package. |

##### D. Supply Outage Variables (`supply_outage_rev_risk`)
| Variable | Type | Example | Meaning |
|---|---|---|---|
| `weekly_units` | `int` | `12500` | Estimated weekly unit volume sold for this meal package. |
| `net_price` | `float` | `8.95` | Current net (ex-tax) revenue per meal package. |
| `is_critical` | `int` (`0`/`1`) | `0` | `1` if the missing ingredient blocks the meal (e.g., `potatoes`), `0` if removable/substitutable (e.g., `tomato`). |
| `ingredient_cost` | `float` | `0.44` | Total cost of the disrupted ingredient inside one meal. |
| `bundle_price` | `float` | `9.85` | Current market bundle price of the meal. |

##### E. Allowed Math Operators & Safe Functions (All Equations)
- **Arithmetic:** `+`, `-`, `*`, `/`, `//`, `%`, `**`
- **Comparisons & Conditionals:** `<`, `<=`, `>`, `>=`, `==`, `!=`, `and`, `or`, `not`, `value_if_true if condition else value_if_false`
- **Whitelisted Functions:**
  - `min(a, b)` — minimum value
  - `max(a, b)` — maximum value
  - `abs(x)` — absolute value
  - `round(x, digits)` — standard decimal rounding
  - `round_inc(x, increment)` — rounds `x` to the nearest market increment (e.g., `0.05` in Spain)
  - `floor(x)` — round down to integer
  - `ceil(x)` — round up to integer

#### 3. How to Add a Brand-New Equation to the App (2-Step Developer Guide)

1. **Register the equation in [formula_manager.py](file:///c:/Repositorios/sas-mcp-http/formula_manager.py) inside `FACTORY_FORMULAS` (lines 27–95):**
   ```python
   "my_custom_equation": {
       "label": "My Custom Margin Floor",
       "description": "Enforces a minimum target price based on ingredient cost.",
       "expression": "max(bundle_price, round_inc(ingredient_cost * 3.2, rounding_increment))",
       "variables": ["bundle_price", "ingredient_cost", "rounding_increment"],
       "sample_context": {"bundle_price": 9.89, "ingredient_cost": 3.10, "rounding_increment": 0.01},
   }
   ```
2. **Call it where needed in [meal_pricing.py](file:///c:/Repositorios/sas-mcp-http/meal_pricing.py):**
   - For meal pricing / item allocation: inside `decompose_meal()` (line 427)
   - For tax calculations: inside `_compute_tax_split()` (line 413)
   - For supply chain simulations: inside `simulate_supply_disruption()` (line 755)
   ```python
   val = self.formula_mgr.evaluate("my_custom_equation", {
       "bundle_price": target_bundle,
       "ingredient_cost": meal_ing_cost,
       "rounding_increment": inc,
   })
   ```
   Once registered in `FACTORY_FORMULAS`, the new equation **automatically appears** in the UI (`⚙️ Setup & Sources → Calculation Formulas`), supports live `🧪 Test Formula` dry-runs, and is tracked by **Version History & 1-Click Rollback**.

---

## 3. What the AI Can Do Today vs. What It Cannot Do Yet

### ✅ What the AI CAN do today
1. **Multi-step autonomous tool reasoning** (up to 8 consecutive tool calls per turn via `max_turns = 8` in [llm_client.py](file:///c:/Repositorios/sas-mcp-http/llm_client.py)) across Gemini, OpenAI, Azure/Copilot, Claude, Ollama, and llama.cpp.
2. **Decompose meal packages and derive market-compliant item prices** (`decompose_meal_package`) with exact tax split and `0.00` reconciliation verification.
3. **Compare pricing & discount allocation across markets** (`compare_market_pricing`) and explain *why* derived prices differ by country.
4. **Simulate ingredient supply outages and supplier cost shocks** (`simulate_supply_disruption`) across one or all markets (e.g., tomato, potatoes, eggs, chicken, beef).
5. **Query and cross-check multiple data sources** (`list_data_sources`, `query_data_source`) across SAS Viya MCP, Google BigQuery, and imported local Excel/CSV workbooks.
6. **Execute any model or analytical service published on your SAS Viya MCP server** (or the built-in McDonald's Demo Mode tools).
7. **Protect PII transparently (DLP)**: reasons over customer analytics without exposing real names, emails, phones, SSNs, or bank details to cloud LLMs.
8. **Adapt dynamically to market rules and skills** whenever the user switches markets or toggles skills in the UI.

### ❌ What the AI CANNOT do yet
1. **Cannot write files or mutate configuration on disk from chat**: the AI cannot edit `markets/*.json` or generate/save an `.xlsx` file directly from a chat message (Excel export is currently triggered from the *Meal Pricing* screen).
2. **Cannot run arbitrary free-form SQL against BigQuery from chat**: by design, `query_data_source` queries standardized datasets (`meal_packages`, `menu_catalog`) for safety; it does not execute arbitrary `SELECT` or write queries (`INSERT`/`UPDATE`/`DELETE`).
3. **Cannot render interactive charts or visual dashboards inline** inside the chat window (outputs are text and Markdown tables).
4. **No cross-session long-term memory**: conversation context is preserved per session (`sessions/*.json`), not shared across separate chats.
5. **No live web search / competitor price scraping**: it works strictly on internal enterprise sources (Viya, BigQuery, Excel, and local catalogs).
6. **Cannot attach Excel files directly in the chat box**: workbooks must first be imported via *Meal Pricing* or configured in `config.json`.
7. **Read-only / simulation only**: it does not push price changes back into POS, ERP, or SAS Viya production tables.
8. **No econometric price-elasticity model yet**: outage demand friction (`12%`) and weekly volumes are deterministic baseline estimates until connected to a SAS Viya elasticity model.

---

## 4. Reasonable AI Features to Add Next (Practical Roadmap)

If management or Jack's team wants to expand the agent's capabilities further, these are the highest-value, realistic additions that fit directly onto the existing architecture:

1. **Chat-Driven Excel & Executive Report Generation**
   - Add an `export_analysis_to_excel` tool so users can ask in plain language: *"Simulate a +30% potato cost shock in ES and UK and save an executive Excel report"* and get a formatted `.xlsx` file immediately.
2. **Live Price-Elasticity Modeling via SAS Viya MAS / Model Manager**
   - Replace fixed volume/friction assumptions with a SAS Viya predictive elasticity model so the agent can answer: *"If we raise the Big Mac Meal by €0.25 in Spain to offset tomato inflation, how much unit volume do we lose and what is the net profit impact?"*
3. **Safe Read-Only Text-to-SQL for BigQuery & Viya CAS**
   - Allow the agent to generate validated, read-only `SELECT` queries (enforcing `LIMIT` and per-market table whitelists) for ad-hoc executive questions such as *"Which 5 stores in Madrid had the highest combo discount variance last month?"*
4. **Automated Cross-Source Pricing Audit (`reconcile_sources`)**
   - A dedicated skill/tool that automatically compares SAS Viya vs. BigQuery vs. Store POS Excel sheets, flagging mismatched prices, missing SKUs, or policy violations in an exception report.
5. **Promotional & New Combo Designer (*Bundle Builder*)**
   - Let pricing teams ask: *"Design a new breakfast bundle in the UK targeting a 68% gross margin"* and have the agent propose optimal bundle pricing and derived component allocations.
6. **Drag-and-Drop / Attach Excel Directly in Chat**
   - Add a `📎 Attach Excel` button inside *AI Assistant* so analysts can drop a workbook straight into a conversation and ask questions about it without switching screens.
7. **Inline Visual Charts & Chart-Enabled Excel Exports**
   - Render clean visual charts (e.g., cross-market discount bars, margin waterfall under cost shocks) inside the desktop app or as native charts inside exported `.xlsx` reports.
8. **Human-in-the-Loop Market Rule Proposals**
   - Allow the AI to propose updates to `markets/<MARKET>.json` (e.g., adjusting `discount_caps` or `fixed_bundle_prices`) with a clear before/after diff that a manager can approve in one click.
