# SAS Agent — Self-Service Analytics, Meal Pricing & Multi-Source AI Platform

**SAS Agent** is a modern, lightweight desktop client and local API bridge that connects business teams and AI agents to **SAS Viya (via MCP)**, **Google BigQuery**, and **Microsoft Excel**—powered by market-specific pricing rules, modular agent skills, and enterprise PII privacy protection.

It is designed to bridge the gap between enterprise analytics platforms and everyday business self-service: executives and analysts can ask questions in plain language, decompose meal packages into reconciled item prices, simulate ingredient supply disruptions across markets, and export live-formula Excel workbooks—all from a clean, zero-install Windows executable.

---

## ✨ Key Capabilities

### 1. Modern, Calm Desktop Experience (`ui_theme.py` + `app.py`)
- Clean flat design with deep-slate sidebar navigation and crisp white cards—built so non-technical business users can navigate without visual clutter:
  - **💬 AI Assistant**: Conversational workspace with one-click starter prompt chips, persistent session history, and real-time tool execution trace.
  - **🍔 Meal Pricing**: Executive dashboard with 4 live KPI cards (*Bundle Price*, *À La Carte Value*, *Bundle Discount*, *Reconciliation Audit*), zebra-striped item breakdown table, Excel import/export, and an on-demand **Supply What-If** simulator.
  - **⚡ Tools & Models**: Auto-generated parameter forms for running any SAS Viya MCP model or platform tool directly.
  - **⚙️ Setup & Sources**: Progressive-disclosure admin hub for Market Rules (`markets/*.json`), Agent Skills (`skills/*.json`), Data Sources, and the Local Excel/Copilot/Gemini Bridge.

### 2. Meal Package Decomposition & Market-Specific Price Derivation (`meal_pricing.py`)
- Breaks down any meal package or combo (by ID, exact name, alias, or fuzzy match + `Regular` / `Medium` / `Large` size) into its constituent menu items (**Main**, **Side**, **Beverage**, **Sauces/Extras**).
- Derives exact, auditable component prices according to the active market's rules:
  - **`proportional`**: Allocates bundle price proportionally to à la carte prices (`US`, `UK`).
  - **`fixed_side_drink`**: Assigns fixed bundle prices to side & beverage, with main absorbing residual (`ES`).
  - **`discount_cap`**: Caps discount percentages per category (e.g., beverage max 15%), redistributing remainder to main (`DE`).
- Handles **Tax-Inclusive** (`UK` 20% VAT, `ES` 10% IVA, `DE` 19% MwSt) vs. **Tax-Exclusive** (`US` 8.25% sales tax), market rounding increments (e.g. `€0.05` in Spain, `$0.01` in US), and guarantees **`0.00` reconciliation variance** (`SUM(derived_item_prices) == bundle_price`).
- One-click **Multi-Market Comparison** (`compare_market_pricing`) across `US`, `UK`, `ES`, and `DE`.

### 3. Supply Chain Disruption & Ingredient Cost Shock Simulator (`meal_pricing.py` + `skills/supply_chain_impact.json`)
- **Level-2 Ingredient BOM**: Maps menu SKUs to constituent raw ingredients (`tomato`, `lettuce`, `beef_patty`, `chicken_fillet`, `potatoes`, `cheese`, `egg`, `coffee_beans`, etc., with multilingual aliases like `tomate`, `patatas`, `queso`).
- Simulates two executive *What-If* scenarios for one or all markets:
  - **`outage` (Supply Shortage / Stockout)**: Identifies impacted SKUs and meal packages, distinguishes removable/substitutable garnishes (e.g. tomato on Deluxe burgers) from critical items (e.g. potatoes for French Fries), estimates weekly net revenue at risk, and recommends mitigations & price credits.
  - **`cost_shock` (Supplier Inflation, e.g. `+45%`)**: Computes cost delta per meal, net margin erosion under each market's tax policy, and recommended new bundle prices.

### 4. Editable Market Rules & Modular Agent Skills (`markets/` + `skills/` + `market_skills.py`)
- **`markets/*.json`**: Editable per-market business rule profiles (`US.json`, `UK.json`, `ES.json`, `DE.json`) defining currency, tax mode/rate, allocation method, rounding, size upcharges, and Viya/BigQuery table mappings. Add new markets directly from the UI without writing code.
- **`skills/*.json`**: Reusable analytical playbooks dynamically injected into the AI agent's system prompt:
  - `meal_decomposition.json`
  - `cross_source_pricing_audit.json`
  - `market_variance_analysis.json`
  - `supply_chain_impact.json`

### 5. Multi-Source Data Connectors (`data_sources.py`)
- Standardized analytical schema across:
  - **SAS Viya MCP Server** (Streamable HTTP with automatic SSE fallback, OAuth 2.0 PKCE, Client Credentials, PAT, custom corporate CA SSL).
  - **Google BigQuery** (live `google-cloud-bigquery` SDK when configured, plus built-in simulated Demo dataset for testing without GCP credentials).
  - **Local Excel / CSV Workbooks**.

### 6. Excel Self-Service & Local HTTP / OpenAPI 3.0 Bridge (`excel_bridge.py`)
- **Excel Workbooks (`.xlsx` with live formulas / `.csv`)**:
  - Generate ready-to-use meal input templates.
  - Batch-import meal package sheets and decompose every row automatically.
  - Export 3-sheet executive workbooks (`Executive_Summary`, `Item_Breakdown` with live Excel formulas like `=L2-M2` and `=SUM(...)`, and `Market_Rules_Applied`).
- **Local HTTP / OpenAPI Bridge (`http://127.0.0.1:8788`)**:
  - Exposes `/openapi.json`, `/api/meal/decompose`, `/api/meal/decompose-batch`, `/api/supply/simulate`, `/api/markets`, `/api/skills`, and `/api/tools/call`.
  - Ready for **Excel Power Query** (1-click M snippet copy in the UI), **Office Scripts / Python in Excel**, **Microsoft Copilot Studio Custom Connectors**, and **Google Gemini Extensions**.

### 7. Multi-Provider AI Agent & Reversible PII Privacy Shield (`llm_client.py` + `pii_manager.py`)
- Native tool/function-calling support for:
  - **Google Gemini** (`gemini-2.5-flash`, `gemini-2.5-pro`, `gemini-2.0-flash`)
  - **OpenAI** (`gpt-4o-mini`, `gpt-4o`, `o1-mini`)
  - **Azure OpenAI / Microsoft Copilot** (`gpt-4o`, `gpt-4o-mini`, `gpt-4.1`)
  - **Anthropic Claude** (`claude-3-5-sonnet`, `claude-3-5-haiku`)
  - **Local Private LLMs**: **Ollama** and **llama.cpp**
- **Reversible PII Masking (DLP Vault)**: Masks emails (preserving domain consistency: `1@1.com`, `2@1.com`), SSN, DNI/NIE, US/ES phone numbers, ABA routing, bank accounts, IBANs, and credit cards before prompts reach cloud LLMs; unmasks locally for SAS Viya tool execution and human display.
- **🍟 One-Click McDonald's Demo Mode (`demo_mcp.py`)**: Simulates a live SAS Viya Consumer Intelligence + BigQuery + Meal Pricing environment with zero setup.

### 8. Safe Editable Calculation Formulas & 1-Click Version Rollback (`formula_manager.py`)
- Customize core mathematical equations (proportional derivation, tax splits, supply cost shock pricing, outage revenue at risk) using safe Python math expressions (`min`, `max`, `abs`, `round`, `round_inc`, `floor`, `ceil`).
- Includes live dry-run testing showing exact sample inputs + output, automatic versioned history (`formulas/versions.json`), and **1-click rollback** to any previous version or factory defaults.

### 9. Standalone Cloud-Native MCP Server (`mcp_server.py` + `Dockerfile` + `k8s/gke-deployment.yaml`)
- Deploy the entire Meal Pricing, Market Rules, Formula Versioning, Supply What-If, and Multi-Source engine as a **separate Remote MCP Server** (Streamable HTTP `/mcp`) on **Google Kubernetes Engine (GKE)**, Cloud Run, or Docker—**no desktop `.exe` approval required**.
- Directly consumable from **SAS Viya CoPilot**, **Excel plugins / Power Query**, **Microsoft Copilot Studio**, and **Google Gemini**.

---

## 📂 Project Structure

```text
sas-mcp-http/
│
├── mcp_server.py        # Standalone headless Remote MCP Server (Streamable HTTP + GKE /health + Excel API)
├── formula_manager.py   # Safe AST formula evaluator, dry-run tester & version history with rollback
├── app.py               # Modern Tkinter desktop UI (Sidebar + 4 Views + What-If & Formula Editor)
├── ui_theme.py          # Flat design system (colors, typography, Card, KPICard, Sidebar)
├── meal_pricing.py      # Meal decomposition, market price derivation & supply disruption simulator
├── market_skills.py     # Editable Market Rules (markets/) & Agent Skills (skills/) engine
├── data_sources.py      # Unified connectors (SAS Viya MCP, Google BigQuery, Excel/CSV)
├── excel_bridge.py      # Excel .xlsx I/O (live formulas) & Local HTTP/OpenAPI 3.0 Bridge
├── llm_client.py        # Multi-provider LLM Agent (Gemini, OpenAI, Azure/Copilot, Claude, Ollama)
├── mcp_client.py        # MCP transport layer (Streamable HTTP, SSE, HTTPS/SSL handling)
├── auth.py              # OAuth 2.0 PKCE, Client Credentials, PAT & corporate CA bundle support
├── pii_manager.py       # Reversible PII Masking Vault (DLP)
├── session_manager.py   # Persistent multi-session conversation history
├── demo_mcp.py          # Simulated SAS Viya MCP Server (McDonald's Consumer Analytics)
│
├── markets/             # Editable per-market pricing, tax & data-source rule profiles
│   ├── US.json
│   ├── UK.json
│   ├── ES.json
│   └── DE.json
├── skills/              # Modular AI agent skills & analytical playbooks
│   ├── meal_decomposition.json
│   ├── cross_source_pricing_audit.json
│   ├── market_variance_analysis.json
│   └── supply_chain_impact.json
├── formulas/            # Versioned calculation equations (auto-created with v1 factory defaults)
├── k8s/
│   └── gke-deployment.yaml  # Kubernetes Deployment & Service manifest for Google Kubernetes Engine (GKE)
│
├── Dockerfile               # Lightweight Linux container for the standalone MCP server
├── requirements-server.txt  # Minimal headless server dependencies (no Tkinter / PyInstaller)
├── requirements.txt         # Full desktop + build dependencies
├── config.json              # Desktop app, SAS Viya, BigQuery, Bridge & LLM configuration
├── build.bat                # Automated Windows venv setup & PyInstaller .exe build script
├── FUNCTIONAL_AND_TECHNICAL_GUIDE.md  # Full English guide (formulas, variables, flow diagram, roadmap)
├── GUIA_FUNCIONAL_Y_TECNICA.md        # Full Spanish guide
└── dist/                    # Standalone desktop executable output (SASAgent.exe + config + markets + skills)
```

---

## ☁️ Deployment Option 1 (Recommended): Standalone Remote MCP Server (No `.exe` Needed)

If you want to avoid desktop `.exe` approvals and serve **SAS Viya CoPilot**, **Excel plugins / Power Query**, **Microsoft Copilot Studio**, or **Google Gemini** centrally, deploy [mcp_server.py](file:///c:/Repositorios/sas-mcp-http/mcp_server.py) as a **separate MCP server**.

It exposes **11 MCP tools**, **3 MCP resources** (`market://{code}`, `skills://list`, `formulas://active`), **2 guided prompts**, and HTTP routes (`/health`, `/api/meal/decompose`, `/api/supply/simulate`) over **Streamable HTTP (`/mcp`)**.

### A. Run Locally with Python (No Docker or Kubernetes Required)
```powershell
.\.venv\Scripts\python.exe mcp_server.py
```
- **MCP Endpoint (Streamable HTTP):** `http://127.0.0.1:8000/mcp`
- **Health Check:** `http://127.0.0.1:8000/health`
- **Excel Power Query Endpoints:**
  - `http://127.0.0.1:8000/api/meal/decompose?meal=Big+Mac+Meal&market=ES`
  - `http://127.0.0.1:8000/api/supply/simulate?ingredient=tomato&market=ES&scenario=outage`

*(Customize via environment variables: `MCP_HOST`, `MCP_PORT`, `MCP_TRANSPORT` [`streamable-http` | `sse` | `stdio`], `MCP_STATELESS=true`, `DEFAULT_MARKET=US`, `GOOGLE_CLOUD_PROJECT`.)*

### B. Run Locally with Docker
```powershell
docker build -t meal-pricing-mcp:2.0.0 .
docker run -p 8000:8000 meal-pricing-mcp:2.0.0
```
Test it immediately at `http://127.0.0.1:8000/health` and `http://127.0.0.1:8000/mcp`.

### C. Deploy to Google Kubernetes Engine (GKE)
1. **Authenticate and point `kubectl` to your GKE cluster** *(skipping this step causes `kubectl` to fail trying to reach `localhost:8080`)*:
   ```powershell
   gcloud auth login
   gcloud container clusters get-credentials <CLUSTER_NAME> --region <REGION> --project <PROJECT_ID>
   kubectl cluster-info
   ```
2. **Build and push the image to Google Artifact Registry**:
   ```powershell
   docker build -t <REGION>-docker.pkg.dev/<PROJECT_ID>/<REPO>/meal-pricing-mcp:2.0.0 .
   docker push <REGION>-docker.pkg.dev/<PROJECT_ID>/<REPO>/meal-pricing-mcp:2.0.0
   ```
3. **Update `image:`** in [k8s/gke-deployment.yaml](file:///c:/Repositorios/sas-mcp-http/k8s/gke-deployment.yaml) (and optionally uncomment `serviceAccountName` + `GOOGLE_CLOUD_PROJECT` for live BigQuery Workload Identity).
4. **Apply the Kubernetes manifest**:
   ```powershell
   kubectl apply -f k8s/gke-deployment.yaml
   kubectl get pods -l app=meal-pricing-mcp
   ```
5. **Connect clients**: Register `https://<your-gke-ingress-host>/mcp` as an additional MCP server in **SAS Viya CoPilot**, **Microsoft Copilot Studio**, **Google Gemini**, or your **Excel plugin**.

---

## 🛠️ Deployment Option 2: Desktop App (`app.py` / `SASAgent.exe`)

### Option A: One-Click Build (`build.bat`)
On Windows, run [build.bat](file:///c:/Repositorios/sas-mcp-http/build.bat):

```cmd
build.bat
```

This automatically creates `.venv`, installs dependencies from [requirements.txt](file:///c:/Repositorios/sas-mcp-http/requirements.txt), bundles `dist\SASAgent.exe` via PyInstaller, and copies `config.json`, `markets\`, and `skills\` into `dist\`.

### Option B: Running from Source
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

*(Optional for live Google BigQuery queries outside Demo Mode: `pip install google-cloud-bigquery`.)*

---

## ⚙️ Configuration Reference (`config.json`)

Place `config.json` next to `SASAgent.exe` (or in `%APPDATA%\SASAgent\config.json`):

```json
{
  "name": "SAS Agent",
  "active_market": "US",
  "mcp_server_url": "https://<<your-sas-host>>/mcp/v1",
  "authorize_url": "https://<<your-sas-host>>/oauth/.../authorize",
  "token_url": "https://<<your-sas-host>>/oauth/.../token",
  "client_id": "<<MCP_OAUTH_CLIENT_ID>>",
  "client_secret": "optional - only if confidential client",
  "scope": "<<mcp_scope>>",
  "redirect_uri": "http://localhost:8787/callback",
  "callback_port": 8787,
  "verify_ssl": true,
  "ssl_ca_bundle": "",
  "transport": "auto",
  "token": "",
  "excel_bridge": {
    "enabled": false,
    "host": "127.0.0.1",
    "port": 8788
  },
  "data_sources": {
    "bigquery": {
      "project_id": "",
      "credentials_path": "",
      "demo_fallback": true
    },
    "excel_path": ""
  },
  "llm": {
    "provider": "gemini",
    "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
    "model": "gemini-2.5-flash",
    "api_key": "",
    "api_keys": {
      "gemini": "",
      "openai": "",
      "azure_copilot": "",
      "claude": "",
      "ollama": "",
      "llamacpp": ""
    },
    "system_prompt": "You are an intelligent enterprise analytics assistant connected to SAS Viya (MCP), Google BigQuery, Excel, and market-specific Meal Pricing skills."
  }
}
```

### Key Configuration Sections
- **`active_market`**: Default market code (`US`, `UK`, `ES`, `DE`, or any custom JSON in `markets/`). Can be changed anytime from the top header bar.
- **`mcp_server_url` / `transport` / `verify_ssl` / `ssl_ca_bundle`**: SAS Viya MCP endpoint, Streamable HTTP / SSE transport, and enterprise TLS/CA verification.
- **`excel_bridge`**: Local HTTP + OpenAPI 3.0 bridge settings (`127.0.0.1:8788`) for Excel Power Query, Copilot Studio, and Gemini.
- **`data_sources.bigquery`**: Optional GCP `project_id` and service account JSON `credentials_path` (when left blank with `demo_fallback: true`, BigQuery runs in simulated demo mode).
- **`llm`**: Active AI provider (`gemini`, `openai`, `azure_copilot`, `claude`, `ollama`, `llamacpp`) and per-provider API key storage (also reads `GEMINI_API_KEY`, `OPENAI_API_KEY`, `AZURE_OPENAI_API_KEY`, `ANTHROPIC_API_KEY` from environment variables).

---

## 🔌 Connecting Excel, Copilot Studio & Gemini via the Local Bridge

1. Open **⚙️ Setup & Sources → Data Sources & Excel Bridge** and click **▶ Start Local Bridge**.
2. Available endpoints at `http://127.0.0.1:8788`:
   - `GET /health` — Bridge status, active market, and data sources.
   - `GET /openapi.json` — OpenAPI 3.0 specification (import directly into **Microsoft Copilot Studio** or **Gemini Extensions**).
   - `GET / POST /api/meal/decompose` — Decompose a meal package and derive reconciled item prices.
   - `POST /api/meal/decompose-batch` — Batch decompose multiple meals.
   - `GET / POST /api/supply/simulate` — Run an ingredient supply outage or cost shock simulation.
   - `POST /api/tools/call` — Invoke any unified tool (SAS Viya MCP, BigQuery, Meal Pricing, Market Rules).
3. **Excel Power Query**: Click **Copy Excel Power Query** in Setup, then in Excel go to *Data → Get Data → From Other Sources → Blank Query → Advanced Editor* and paste.

---

## 📦 Packaging for GitHub Releases & Department Teams

Build a clean, self-contained `.zip` for end-users (excluding local `dist\sessions\` and any personal API keys/tokens):

```powershell
Compress-Archive -Path dist\SASAgent.exe, config.json, dist\markets, dist\skills -DestinationPath dist\SASAgent-v2.0-windows.zip -Force
```

The distributed package contains:
```text
SASAgent-v2.0-windows.zip
├── SASAgent.exe
├── config.json
├── markets/
│   ├── US.json
│   ├── UK.json
│   ├── ES.json
│   └── DE.json
└── skills/
    ├── meal_decomposition.json
    ├── cross_source_pricing_audit.json
    ├── market_variance_analysis.json
    └── supply_chain_impact.json
```

Users simply unzip and double-click `SASAgent.exe`—no Python installation or technical setup required.
