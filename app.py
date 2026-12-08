import os
import sys
import json
import threading
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog

from auth import load_config, login, load_token, clear_token, save_token, get_config_path
from mcp_client import list_tools, call_tool, run_async, extract_text
from llm_client import LLMAgent, LLM_PRESETS
from pii_manager import PIIVault
from session_manager import SessionManager
from demo_mcp import get_demo_mcp_tools, execute_demo_tool
from market_skills import MarketRulesManager, SkillsManager
from formula_manager import FormulaManager
from meal_pricing import MealPricingEngine
from data_sources import PlatformToolsRegistry
from excel_bridge import (
    generate_sample_meal_workbook,
    import_meals_from_excel,
    export_meal_pricing_excel,
    LocalBridgeServer,
)
from ui_theme import (
    COLORS,
    FONTS,
    apply_modern_theme,
    create_card,
    KPICard,
    SidebarNavItem,
)


PAGE_META = {
    "chat": ("AI Analytics Assistant", "Ask questions in plain language across SAS Viya, BigQuery, Excel, and market pricing rules."),
    "meal": ("Meal Pricing & Excel", "Decompose meal packages into constituent items, derive reconciled market prices, and export to Excel."),
    "tools": ("Tools & Models", "Inspect and run individual SAS Viya MCP models and analytical actions directly."),
    "setup": ("Setup & Data Sources", "Manage market pricing rules, agent skills, Viya/BigQuery connections, and the local Excel/Copilot bridge."),
}


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.cfg = load_config()
        self.root.title(f"{self.cfg.get('name', 'SAS Agent')} — Self-Service Analytics")
        self.root.geometry("1280x820")
        self.root.minsize(1020, 660)

        # Apply crisp modern flat theme
        apply_modern_theme(self.root)

        # Market Rules, Skills, Formula Engine, Meal Pricing & Multi-Source Registry
        self.market_mgr = MarketRulesManager()
        self.skills_mgr = SkillsManager()
        self.formula_mgr = FormulaManager()
        self.pricing_engine = MealPricingEngine(self.market_mgr, self.formula_mgr)
        self.active_market = self.cfg.get("active_market", "US")
        self.cfg["active_market"] = self.active_market
        self.platform_registry = PlatformToolsRegistry(
            self.cfg, self.market_mgr, self.skills_mgr, self.pricing_engine
        )

        self.remote_tools = []
        self.tools = self.platform_registry.get_platform_tools()
        self._selected_tool = None
        self._fields = []
        self.is_demo_mode = False
        self.last_batch_result = None

        self.llm_agent = LLMAgent(self.cfg)
        self._sync_agent_system_prompt()

        # Local HTTP / OpenAPI Bridge for Excel, Copilot & Gemini
        bridge_cfg = self.cfg.get("excel_bridge", {})
        self.bridge_server = LocalBridgeServer(
            host=bridge_cfg.get("host", "127.0.0.1"),
            port=int(bridge_cfg.get("port", 8788)),
            get_context_cb=self._get_bridge_context,
            execute_tool_cb=self._execute_any_tool_sync,
        )

        # PII & Session Management
        self.session_mgr = SessionManager()
        self.current_session = None
        self.pii_vault = PIIVault()
        self._switching_session = False

        # View containers
        self._pages = {}
        self._nav_items = {}
        self._current_page = None

        self._build_menu()
        self._build_shell()
        self._render_tools_list()
        self._switch_page("chat")

        if bridge_cfg.get("enabled"):
            self._start_bridge_server(silent=True)
        self._load_tools_async()

    # -------------------------------------------------------------
    # Subtle Native Menu Bar (for power actions & shortcuts)
    # -------------------------------------------------------------
    def _build_menu(self):
        menubar = tk.Menu(self.root)

        conn_menu = tk.Menu(menubar, tearoff=0)
        conn_menu.add_command(label="Reconnect SAS Viya MCP", command=self._load_tools_async)
        conn_menu.add_command(label="Activate McDonald's Demo Mode", command=self._load_demo_mode)
        conn_menu.add_separator()
        conn_menu.add_command(label="View / Edit Bearer Token...", command=self._edit_token)
        conn_menu.add_command(label="Re-authenticate (OAuth Viya)", command=self._force_relogin)
        conn_menu.add_command(label="Configuration File Location", command=self._show_config_info)
        conn_menu.add_separator()
        self.ssl_var = tk.BooleanVar(value=bool(self.cfg.get("verify_ssl", True)))
        conn_menu.add_checkbutton(label="Verify HTTPS / SSL Certificates", variable=self.ssl_var, command=self._toggle_ssl)
        conn_menu.add_separator()
        conn_menu.add_command(label="Exit", command=self.root.quit)
        menubar.add_cascade(label="Connection", menu=conn_menu)

        ai_menu = tk.Menu(menubar, tearoff=0)
        ai_menu.add_command(label="New Conversation", command=self._new_chat_session)
        ai_menu.add_command(label="View Privacy / PII Vault...", command=self._show_pii_vault_dialog)
        ai_menu.add_separator()
        ai_menu.add_command(label="Configure AI Provider & API Keys...", command=self._configure_llm_dialog)
        ai_menu.add_separator()
        ai_menu.add_command(label="Switch to Google Gemini (2.5 Flash)", command=lambda: self._quick_switch_llm("gemini", "gemini-2.5-flash"))
        ai_menu.add_command(label="Switch to OpenAI (gpt-4o-mini)", command=lambda: self._quick_switch_llm("openai", "gpt-4o-mini"))
        ai_menu.add_command(label="Switch to Azure OpenAI / Copilot", command=lambda: self._quick_switch_llm("azure_copilot", "gpt-4o"))
        ai_menu.add_command(label="Switch to Anthropic Claude", command=lambda: self._quick_switch_llm("claude", "claude-3-5-sonnet-20241022"))
        ai_menu.add_command(label="Switch to Local Ollama", command=lambda: self._quick_switch_llm("ollama", "llama3.1"))
        menubar.add_cascade(label="AI Agent", menu=ai_menu)

        self.root.config(menu=menubar)

    # -------------------------------------------------------------
    # Modern App Shell: Deep Slate Sidebar + Crisp Header + View Canvas
    # -------------------------------------------------------------
    def _build_shell(self):
        shell = tk.Frame(self.root, bg=COLORS["bg_canvas"])
        shell.pack(fill="both", expand=True)

        # ---- Left Sidebar (224px) ----
        sidebar = tk.Frame(shell, bg=COLORS["sidebar_bg"], width=224)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        # Brand Header
        brand = tk.Frame(sidebar, bg=COLORS["sidebar_bg"], padx=18, pady=20)
        brand.pack(fill="x")
        tk.Label(
            brand,
            text=self.cfg.get("name", "SAS Agent"),
            bg=COLORS["sidebar_bg"],
            fg="#FFFFFF",
            font=("Segoe UI", 13, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            brand,
            text="Self-Service Analytics",
            bg=COLORS["sidebar_bg"],
            fg=COLORS["sidebar_muted"],
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

        # Divider
        tk.Frame(sidebar, bg="#1E293B", height=1).pack(fill="x", padx=14, pady=(0, 12))

        # Navigation Items
        nav_defs = [
            ("chat", "💬", "AI Assistant"),
            ("meal", "🍔", "Meal Pricing"),
            ("tools", "⚡", "Tools & Models"),
            ("setup", "⚙️", "Setup & Sources"),
        ]
        for key, icon, label in nav_defs:
            item = SidebarNavItem(sidebar, icon, label, command=lambda k=key: self._switch_page(k))
            item.pack(fill="x", padx=8, pady=2)
            self._nav_items[key] = item

        # Bottom Sidebar Footer
        sb_footer = tk.Frame(sidebar, bg=COLORS["sidebar_bg"], padx=14, pady=14)
        sb_footer.pack(side="bottom", fill="x")

        tk.Frame(sb_footer, bg="#1E293B", height=1).pack(fill="x", pady=(0, 12))

        self.btn_sidebar_demo = tk.Button(
            sb_footer,
            text="🍟  Load Demo Data",
            command=self._load_demo_mode,
            bg="#1E293B",
            fg="#FFFFFF",
            activebackground="#334155",
            activeforeground="#FFFFFF",
            font=FONTS["small_bold"],
            relief="flat",
            bd=0,
            padx=10,
            pady=8,
            cursor="hand2",
        )
        self.btn_sidebar_demo.pack(fill="x", pady=(0, 8))

        self.lbl_sidebar_llm = tk.Label(
            sb_footer,
            text="",
            bg=COLORS["sidebar_bg"],
            fg=COLORS["sidebar_muted"],
            font=FONTS["caption"],
            anchor="w",
        )
        self.lbl_sidebar_llm.pack(fill="x")
        self._update_sidebar_llm_label()

        # ---- Main Content Area (Right) ----
        main_col = tk.Frame(shell, bg=COLORS["bg_canvas"])
        main_col.pack(side="left", fill="both", expand=True)

        # Crisp White Header Bar
        header = tk.Frame(main_col, bg=COLORS["bg_card"], height=64, padx=22)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)

        tk.Frame(main_col, bg=COLORS["border"], height=1).pack(fill="x", side="top")

        title_box = tk.Frame(header, bg=COLORS["bg_card"])
        title_box.pack(side="left", fill="y", pady=10)
        self.lbl_page_title = tk.Label(title_box, text="", bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["page_title"])
        self.lbl_page_title.pack(anchor="w")
        self.lbl_page_sub = tk.Label(title_box, text="", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["caption"])
        self.lbl_page_sub.pack(anchor="w")

        right_hdr = tk.Frame(header, bg=COLORS["bg_card"])
        right_hdr.pack(side="right", fill="y", pady=14)

        tk.Label(right_hdr, text="Market", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 6))
        self.toolbar_market_var = tk.StringVar(value=self.active_market)
        self.toolbar_market_combo = ttk.Combobox(
            right_hdr,
            textvariable=self.toolbar_market_var,
            values=self.market_mgr.list_market_codes() or ["US", "UK", "ES", "DE"],
            state="readonly",
            width=6,
        )
        self.toolbar_market_combo.pack(side="left", padx=(0, 14))
        self.toolbar_market_combo.bind("<<ComboboxSelected>>", self._on_active_market_changed)

        self.lbl_status = tk.Label(
            right_hdr,
            text="● Ready",
            bg=COLORS["primary_soft"],
            fg=COLORS["primary"],
            font=FONTS["small_bold"],
            padx=10,
            pady=4,
        )
        self.lbl_status.pack(side="left")

        # View Host
        self.view_host = tk.Frame(main_col, bg=COLORS["bg_canvas"])
        self.view_host.pack(fill="both", expand=True)

        self._pages["chat"] = tk.Frame(self.view_host, bg=COLORS["bg_canvas"])
        self._build_chat_page(self._pages["chat"])

        self._pages["meal"] = tk.Frame(self.view_host, bg=COLORS["bg_canvas"])
        self._build_meal_page(self._pages["meal"])

        self._pages["tools"] = tk.Frame(self.view_host, bg=COLORS["bg_canvas"])
        self._build_tools_page(self._pages["tools"])

        self._pages["setup"] = tk.Frame(self.view_host, bg=COLORS["bg_canvas"])
        self._build_setup_page(self._pages["setup"])

    def _switch_page(self, key: str):
        if key not in self._pages:
            return
        for frame in self._pages.values():
            frame.pack_forget()
        self._pages[key].pack(fill="both", expand=True)
        for k, nav in self._nav_items.items():
            nav.set_active(k == key)
        title, sub = PAGE_META.get(key, ("", ""))
        self.lbl_page_title.config(text=title)
        self.lbl_page_sub.config(text=sub)
        self._current_page = key

    def _update_sidebar_llm_label(self):
        prov = self.cfg.get("llm", {}).get("provider", "gemini").upper()
        mod = self.cfg.get("llm", {}).get("model", "gemini-2.5-flash")
        if hasattr(self, "lbl_sidebar_llm"):
            self.lbl_sidebar_llm.config(text=f"AI: {prov} · {mod}")

    # -------------------------------------------------------------
    # PAGE 1: AI Assistant
    # -------------------------------------------------------------
    def _build_chat_page(self, parent):
        body = tk.Frame(parent, bg=COLORS["bg_canvas"], padx=18, pady=14)
        body.pack(fill="both", expand=True)

        hist_card, hist_in = create_card(body, padding=12)
        hist_card.pack(side="left", fill="y", padx=(0, 14))
        hist_card.configure(width=245)
        hist_card.pack_propagate(False)

        ttk.Button(hist_in, text="＋  New Chat", style="Primary.TButton", command=self._new_chat_session).pack(fill="x", pady=(0, 10))

        self.session_filter_var = tk.StringVar()
        self.session_filter_var.trace_add("write", lambda *_: self._refresh_session_list())
        ttk.Entry(hist_in, textvariable=self.session_filter_var).pack(fill="x", pady=(0, 8))

        tv_box = tk.Frame(hist_in, bg=COLORS["bg_card"])
        tv_box.pack(fill="both", expand=True)

        self.tv_sessions = ttk.Treeview(tv_box, columns=("date",), show="tree", selectmode="browse")
        self.tv_sessions.column("#0", width=165, stretch=True)
        self.tv_sessions.column("date", width=48, stretch=False, anchor="e")
        sess_scroll = ttk.Scrollbar(tv_box, orient="vertical", command=self.tv_sessions.yview)
        self.tv_sessions.configure(yscrollcommand=sess_scroll.set)
        self.tv_sessions.pack(side="left", fill="both", expand=True)
        sess_scroll.pack(side="right", fill="y")
        self.tv_sessions.bind("<<TreeviewSelect>>", self._on_session_select)

        sess_btns = tk.Frame(hist_in, bg=COLORS["bg_card"], pady=6)
        sess_btns.pack(fill="x", side="bottom")
        ttk.Button(sess_btns, text="Rename", style="Secondary.TButton", command=self._rename_current_session).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ttk.Button(sess_btns, text="Delete", style="Secondary.TButton", command=self._delete_current_session).pack(side="right", fill="x", expand=True, padx=(4, 0))

        chat_card, chat_in = create_card(body, padding=14)
        chat_card.pack(side="left", fill="both", expand=True)

        top_bar = tk.Frame(chat_in, bg=COLORS["bg_card"])
        top_bar.pack(fill="x", pady=(0, 10))

        tk.Label(top_bar, text="Model:", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 6))
        self.chat_provider_var = tk.StringVar(value=self.cfg.get("llm", {}).get("provider", "gemini"))
        self.chat_provider_combo = ttk.Combobox(
            top_bar,
            textvariable=self.chat_provider_var,
            values=list(LLM_PRESETS.keys()),
            state="readonly",
            width=13,
        )
        self.chat_provider_combo.pack(side="left", padx=(0, 6))

        self.chat_model_var = tk.StringVar(value=self.cfg.get("llm", {}).get("model", "gemini-2.5-flash"))
        self.chat_model_combo = ttk.Combobox(top_bar, textvariable=self.chat_model_var, width=22)
        self.chat_model_combo.pack(side="left", padx=(0, 12))

        self._update_model_choices(self.chat_provider_var.get())
        self.chat_provider_combo.bind("<<ComboboxSelected>>", self._on_chat_provider_changed)
        self.chat_model_combo.bind("<<ComboboxSelected>>", self._on_chat_model_changed)
        self.chat_model_combo.bind("<Return>", lambda _: self._on_chat_model_changed())

        self.pii_protect_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(top_bar, text="🛡️ Privacy Shield (DLP)", style="Card.TCheckbutton", variable=self.pii_protect_var).pack(side="left", padx=4)

        ttk.Button(top_bar, text="API Keys", style="Secondary.TButton", command=self._configure_llm_dialog).pack(side="right", padx=(4, 0))
        ttk.Button(top_bar, text="PII Vault", style="Secondary.TButton", command=self._show_pii_vault_dialog).pack(side="right", padx=4)

        chips_bar = tk.Frame(chat_in, bg=COLORS["bg_card"])
        chips_bar.pack(fill="x", pady=(0, 10))
        tk.Label(chips_bar, text="Try asking:", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["caption"]).pack(side="left", padx=(0, 8))

        starters = [
            ("🍔 Decompose Big Mac Meal", "Decompose the Big Mac Meal (Large) for the active market and show derived item prices with tax and reconciliation."),
            ("🌍 Compare US vs ES vs UK", "Compare derived item prices for the Big Mac Meal across US, UK, ES, and DE and explain why they differ."),
            ("🍅 Tomato Supply Outage", "What happens to our menu and margins across markets if tomato supply fails or increases by 45%?"),
        ]
        for chip_label, prompt_text in starters:
            ttk.Button(
                chips_bar,
                text=chip_label,
                style="Chip.TButton",
                command=lambda p=prompt_text: self._use_starter_prompt(p),
            ).pack(side="left", padx=(0, 6))

        tk.Frame(chat_in, bg=COLORS["border"], height=1).pack(fill="x", pady=(0, 10))

        transcript_box = tk.Frame(chat_in, bg=COLORS["bg_card"])
        transcript_box.pack(fill="both", expand=True)

        chat_scroll = ttk.Scrollbar(transcript_box, orient="vertical")
        self.chat_display = tk.Text(
            transcript_box,
            wrap="word",
            font=FONTS["body"],
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            relief="flat",
            bd=0,
            padx=8,
            pady=6,
            spacing1=3,
            spacing3=6,
            yscrollcommand=chat_scroll.set,
            state="disabled",
        )
        chat_scroll.config(command=self.chat_display.yview)
        self.chat_display.pack(side="left", fill="both", expand=True)
        chat_scroll.pack(side="right", fill="y")

        self.chat_display.tag_config("user", foreground=COLORS["primary"], font=FONTS["body_bold"])
        self.chat_display.tag_config("assistant", foreground=COLORS["text_primary"], font=FONTS["body"])
        self.chat_display.tag_config("tool_call", foreground=COLORS["warn_fg"], font=FONTS["mono"])
        self.chat_display.tag_config("system_msg", foreground=COLORS["text_secondary"], font=FONTS["small"])
        self.chat_display.tag_config("pii_notice", foreground=COLORS["purple_fg"], font=FONTS["small_bold"])

        self.chat_progress = ttk.Progressbar(chat_in, mode="indeterminate", style="Modern.Horizontal.TProgressbar")

        composer_outer = tk.Frame(
            chat_in,
            bg=COLORS["bg_subtle"],
            highlightbackground=COLORS["border_strong"],
            highlightthickness=1,
            padx=10,
            pady=8,
        )
        composer_outer.pack(fill="x", side="bottom", pady=(10, 0))

        self.chat_input = tk.Text(
            composer_outer,
            height=3,
            font=FONTS["body"],
            bg=COLORS["bg_subtle"],
            fg=COLORS["text_primary"],
            relief="flat",
            bd=0,
            wrap="word",
        )
        self.chat_input.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.chat_input.bind("<Return>", self._on_chat_enter)

        self.btn_send = ttk.Button(composer_outer, text="Send  ➤", style="Primary.TButton", command=self._send_chat_message)
        self.btn_send.pack(side="right", anchor="s")

        self._init_sessions_ui()

    def _use_starter_prompt(self, text: str):
        self.chat_input.delete("1.0", "end")
        self.chat_input.insert("1.0", text)
        self.chat_input.focus_set()

    # -------------------------------------------------------------
    # PAGE 2: Meal Pricing & Excel
    # -------------------------------------------------------------
    def _build_meal_page(self, parent):
        body = tk.Frame(parent, bg=COLORS["bg_canvas"], padx=18, pady=14)
        body.pack(fill="both", expand=True)

        ctrl_card, ctrl_in = create_card(body, padding=14)
        ctrl_card.pack(fill="x", pady=(0, 12))

        r1 = tk.Frame(ctrl_in, bg=COLORS["bg_card"])
        r1.pack(fill="x")

        tk.Label(r1, text="Meal Package", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 6))
        meal_names = [m["meal_name"] for m in self.pricing_engine.list_meal_packages(self.active_market)]
        self.meal_name_var = tk.StringVar(value=meal_names[0] if meal_names else "Big Mac Meal")
        self.meal_combo = ttk.Combobox(r1, textvariable=self.meal_name_var, values=meal_names, width=34)
        self.meal_combo.pack(side="left", padx=(0, 12))

        tk.Label(r1, text="Size", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 6))
        self.meal_size_var = tk.StringVar(value="Medium")
        ttk.Combobox(r1, textvariable=self.meal_size_var, values=["Regular", "Medium", "Large"], state="readonly", width=9).pack(side="left", padx=(0, 12))

        tk.Label(r1, text="Price Override", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 6))
        self.meal_price_var = tk.StringVar(value="")
        ttk.Entry(r1, textvariable=self.meal_price_var, width=9).pack(side="left", padx=(0, 12))

        self.meal_market_var = tk.StringVar(value=self.active_market)
        self.meal_method_var = tk.StringVar(value="(Market Default)")

        ttk.Button(r1, text="▶  Decompose & Price", style="Primary.TButton", command=self._run_single_meal_decompose).pack(side="left", padx=(0, 6))
        ttk.Button(r1, text="🌍 Compare Markets", style="Secondary.TButton", command=self._run_compare_markets).pack(side="left", padx=(0, 6))
        ttk.Button(r1, text="🚨 Supply What-If...", style="Warn.TButton", command=self._open_supply_whatif_dialog).pack(side="right")

        r2 = tk.Frame(ctrl_in, bg=COLORS["bg_card"])
        r2.pack(fill="x", pady=(10, 0))

        ttk.Button(r2, text="📄 Sample Template", style="Secondary.TButton", command=self._create_sample_excel).pack(side="left", padx=(0, 6))
        ttk.Button(r2, text="📂 Import Excel / CSV", style="Secondary.TButton", command=self._import_excel_meals).pack(side="left", padx=(0, 6))
        ttk.Button(r2, text="💾 Export Excel (.xlsx)", style="Secondary.TButton", command=self._export_excel_meals).pack(side="left", padx=(0, 14))

        tk.Label(r2, text="Rule Override:", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["caption"]).pack(side="left", padx=(0, 4))
        ttk.Combobox(
            r2,
            textvariable=self.meal_method_var,
            values=["(Market Default)", "proportional", "fixed_side_drink", "discount_cap"],
            state="readonly",
            width=16,
        ).pack(side="left")

        self.lbl_excel_info = tk.Label(r2, text="", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["caption"])
        self.lbl_excel_info.pack(side="right")

        kpi_row = tk.Frame(body, bg=COLORS["bg_canvas"])
        kpi_row.pack(fill="x", pady=(0, 12))
        for i in range(4):
            kpi_row.columnconfigure(i, weight=1, uniform="kpi")

        self.kpi_bundle = KPICard(kpi_row, "Bundle Price", "—", "Market quoted price", accent=COLORS["primary"])
        self.kpi_bundle.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        self.kpi_alacarte = KPICard(kpi_row, "À La Carte Value", "—", "Sum of individual items", accent="#6366F1")
        self.kpi_alacarte.grid(row=0, column=1, sticky="nsew", padx=4)

        self.kpi_discount = KPICard(kpi_row, "Bundle Discount", "—", "Customer savings vs à la carte", accent="#F59E0B")
        self.kpi_discount.grid(row=0, column=2, sticky="nsew", padx=4)

        self.kpi_audit = KPICard(kpi_row, "Reconciliation", "—", "Exact bundle sum check", accent="#10B981")
        self.kpi_audit.grid(row=0, column=3, sticky="nsew", padx=(8, 0))

        tbl_card, tbl_in = create_card(body, padding=14, title="Derived Item Price Breakdown", subtitle="Every component sums cleanly to the meal bundle price using the active market's fiscal & rounding rules.")
        tbl_card.pack(fill="both", expand=True)

        cols = ("meal", "market", "size", "item", "role", "alacarte", "derived", "net", "tax", "disc_pct", "weight_pct")
        self.tv_meal = ttk.Treeview(tbl_in, columns=cols, show="headings")
        headers = [
            ("meal", "Meal Package", 200, "w"),
            ("market", "Mkt", 52, "center"),
            ("size", "Size", 68, "center"),
            ("item", "Constituent Item", 220, "w"),
            ("role", "Role", 80, "center"),
            ("alacarte", "À La Carte", 88, "e"),
            ("derived", "Derived Price", 96, "e"),
            ("net", "Net", 80, "e"),
            ("tax", "Tax", 72, "e"),
            ("disc_pct", "Discount", 76, "e"),
            ("weight_pct", "Weight", 76, "e"),
        ]
        for cid, title, width, anchor in headers:
            self.tv_meal.heading(cid, text=title, anchor=anchor)
            self.tv_meal.column(cid, width=width, anchor=anchor)

        self.tv_meal.tag_configure("odd", background="#FFFFFF")
        self.tv_meal.tag_configure("even", background=COLORS["bg_subtle"])

        m_scroll_y = ttk.Scrollbar(tbl_in, orient="vertical", command=self.tv_meal.yview)
        self.tv_meal.configure(yscrollcommand=m_scroll_y.set)
        self.tv_meal.pack(side="left", fill="both", expand=True)
        m_scroll_y.pack(side="right", fill="y")

        self._run_single_meal_decompose()

    def _render_meal_batch_results(self, batch_result):
        self.last_batch_result = batch_result
        for item in self.tv_meal.get_children():
            self.tv_meal.delete(item)

        row_i = 0
        for m in batch_result.get("meals", []):
            mk = m["market"]
            sym = mk.get("currency_symbol", "$")
            for it in m["items"]:
                tag = "even" if row_i % 2 else "odd"
                self.tv_meal.insert(
                    "",
                    "end",
                    tags=(tag,),
                    values=(
                        m["meal_name"],
                        mk["market_code"],
                        m["size"],
                        it["item_name"],
                        it["role"].capitalize(),
                        f"{sym}{it['alacarte_price']:.2f}",
                        f"{sym}{it['derived_price']:.2f}",
                        f"{sym}{it['derived_price_net']:.2f}",
                        f"{sym}{it['tax_amount']:.2f}",
                        f"-{it['discount_pct']:.1f}%",
                        f"{it['allocation_weight_pct']:.1f}%",
                    ),
                )
                row_i += 1

        meals = batch_result.get("meals", [])
        s = batch_result.get("summary", {})
        if len(meals) == 1:
            m0 = meals[0]
            mk = m0["market"]
            ps = m0["pricing_summary"]
            rec = m0["reconciliation"]
            sym = mk.get("currency_symbol", "$")
            self.kpi_bundle.set(f"{sym}{ps['bundle_price']:.2f}", f"{mk['market_code']} · {mk['allocation_method']}")
            self.kpi_alacarte.set(f"{sym}{ps['total_alacarte_price']:.2f}", f"{len(m0['items'])} items · {mk['tax_mode']} ({mk['tax_rate']*100:.1f}%)")
            self.kpi_discount.set(f"{ps['total_discount_pct']:.1f}%", f"Saves {sym}{ps['total_discount_amount']:.2f} vs à la carte")
            self.kpi_audit.set(
                "✓ PASS" if rec["status"] == "PASS" else "⚠ CHECK",
                f"Variance: {rec['variance']:.2f} · Tax: {sym}{ps['total_tax']:.2f}",
                value_color=COLORS["success_fg"] if rec["status"] == "PASS" else COLORS["warn_fg"],
            )
        else:
            ok = s.get("reconciliation_status") == "ALL_PASS"
            self.kpi_bundle.set(f"{s.get('total_bundle_value', 0):,.2f}", f"{batch_result.get('meal_count', 0)} meal packages")
            self.kpi_alacarte.set(f"{s.get('total_alacarte_value', 0):,.2f}", f"{batch_result.get('total_item_lines', 0)} derived item lines")
            self.kpi_discount.set(f"{s.get('average_discount_pct', 0):.1f}%", f"Total discount: {s.get('total_discount_value', 0):,.2f}")
            self.kpi_audit.set(
                "✓ ALL PASS" if ok else "⚠ CHECK",
                "100% reconciled across all meals",
                value_color=COLORS["success_fg"] if ok else COLORS["warn_fg"],
            )

    def _run_single_meal_decompose(self):
        meal_name = self.meal_name_var.get().strip() or "Big Mac Meal"
        market_code = self.active_market
        size = self.meal_size_var.get().strip() or "Medium"
        method_raw = self.meal_method_var.get().strip()
        method = None if method_raw == "(Market Default)" else method_raw

        bp_raw = self.meal_price_var.get().strip()
        bp = None
        if bp_raw:
            try:
                bp = float(bp_raw.replace("$", "").replace("€", "").replace("£", "").replace(",", ""))
            except ValueError:
                messagebox.showwarning("Invalid Price", "Price Override must be a valid number.")
                return

        batch = self.pricing_engine.decompose_batch(
            [{"meal_name": meal_name, "market_code": market_code, "bundle_price": bp, "size": size, "allocation_method": method}],
            default_market=market_code,
        )
        self._render_meal_batch_results(batch)

    def _run_compare_markets(self):
        meal_name = self.meal_name_var.get().strip() or "Big Mac Meal"
        size = self.meal_size_var.get().strip() or "Medium"
        codes = self.market_mgr.list_market_codes() or ["US", "UK", "ES", "DE"]
        rows = [{"meal_name": meal_name, "market_code": c, "size": size} for c in codes]
        batch = self.pricing_engine.decompose_batch(rows, default_market=self.active_market)
        self._render_meal_batch_results(batch)

    def _create_sample_excel(self):
        path = filedialog.asksaveasfilename(
            title="Save Sample Meal Packages Template",
            defaultextension=".xlsx",
            initialfile=f"meal_packages_template_{self.active_market}.xlsx",
            filetypes=[("Excel Workbook", "*.xlsx"), ("CSV File", "*.csv")],
        )
        if not path:
            return
        try:
            saved = generate_sample_meal_workbook(path, self.active_market)
            self.lbl_excel_info.config(text=f"Saved template: {os.path.basename(saved)}")
            messagebox.showinfo("Template Created", f"Sample Excel template created:\n{saved}")
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def _import_excel_meals(self):
        path = filedialog.askopenfilename(
            title="Import Meal Packages Workbook",
            filetypes=[("Excel & CSV Files", "*.xlsx *.csv"), ("Excel Workbook", "*.xlsx"), ("CSV File", "*.csv")],
        )
        if not path:
            return
        try:
            rows = import_meals_from_excel(path)
            if not rows:
                messagebox.showwarning("Empty File", "No meal package rows were found.")
                return
            self.cfg.setdefault("data_sources", {})["excel_path"] = path
            method_raw = self.meal_method_var.get().strip()
            method = None if method_raw == "(Market Default)" else method_raw
            batch = self.pricing_engine.decompose_batch(rows, default_market=self.active_market, allocation_method=method)
            self._render_meal_batch_results(batch)
            self.lbl_excel_info.config(text=f"Loaded {len(rows)} meals from {os.path.basename(path)}")
            if hasattr(self, "_refresh_sources_table"):
                self._refresh_sources_table()
        except Exception as e:
            messagebox.showerror("Import Error", str(e))

    def _export_excel_meals(self):
        if not self.last_batch_result or not self.last_batch_result.get("meals"):
            messagebox.showwarning("Nothing to Export", "Decompose a meal or import an Excel sheet first.")
            return
        path = filedialog.asksaveasfilename(
            title="Export Derived Meal Pricing Workbook",
            defaultextension=".xlsx",
            initialfile=f"derived_meal_pricing_{self.active_market}.xlsx",
            filetypes=[("Excel Workbook", "*.xlsx"), ("CSV File", "*.csv")],
        )
        if not path:
            return
        try:
            saved = export_meal_pricing_excel(self.last_batch_result, path)
            self.lbl_excel_info.config(text=f"Exported: {os.path.basename(saved)}")
            messagebox.showinfo(
                "Export Complete",
                f"Excel workbook exported with live formulas:\n{saved}\n\n"
                "Includes: Executive_Summary, Item_Breakdown, and Market_Rules_Applied.",
            )
        except Exception as e:
            messagebox.showerror("Export Error", str(e))

    # -------------------------------------------------------------
    # Supply Chain Disruption What-If Dialog
    # -------------------------------------------------------------
    def _open_supply_whatif_dialog(self):
        dlg = tk.Toplevel(self.root)
        dlg.title("Supply Chain Disruption & Cost Shock Simulator")
        dlg.geometry("920x640")
        dlg.configure(bg=COLORS["bg_canvas"])
        dlg.transient(self.root)

        wrap = tk.Frame(dlg, bg=COLORS["bg_canvas"], padx=18, pady=14)
        wrap.pack(fill="both", expand=True)

        ctrl_card, ctrl_in = create_card(
            wrap,
            padding=14,
            title="🚨 Supply Disruption What-If Simulator",
            subtitle="Test how an ingredient shortage (e.g. tomato, potatoes) or supplier cost spike impacts menus, margins, and recommended prices.",
        )
        ctrl_card.pack(fill="x", pady=(0, 12))

        row = tk.Frame(ctrl_in, bg=COLORS["bg_card"])
        row.pack(fill="x")

        tk.Label(row, text="Ingredient", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 6))
        ing_var = tk.StringVar(value="tomato")
        ttk.Combobox(row, textvariable=ing_var, values=self.pricing_engine.list_ingredients(), width=15).pack(side="left", padx=(0, 12))

        tk.Label(row, text="Scenario", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 6))
        scen_var = tk.StringVar(value="outage")
        ttk.Combobox(row, textvariable=scen_var, values=["outage", "cost_shock"], state="readonly", width=12).pack(side="left", padx=(0, 12))

        tk.Label(row, text="Cost +% (if shock)", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 6))
        pct_var = tk.StringVar(value="45")
        ttk.Entry(row, textvariable=pct_var, width=6).pack(side="left", padx=(0, 12))

        all_mk_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(row, text="Compare All Markets", style="Card.TCheckbutton", variable=all_mk_var).pack(side="left", padx=(0, 12))

        rep_card, rep_in = create_card(wrap, padding=14, title="Simulation Impact Report")
        rep_card.pack(fill="both", expand=True)

        sc = ttk.Scrollbar(rep_in, orient="vertical")
        txt = tk.Text(
            rep_in,
            wrap="word",
            font=FONTS["mono"],
            bg=COLORS["bg_subtle"],
            fg=COLORS["text_primary"],
            relief="flat",
            bd=0,
            padx=12,
            pady=10,
            yscrollcommand=sc.set,
        )
        sc.config(command=txt.yview)
        txt.pack(side="left", fill="both", expand=True)
        sc.pack(side="right", fill="y")

        last_res = {}

        def run_sim():
            try:
                pct = float(pct_var.get().strip() or "0")
            except ValueError:
                pct = 45.0
            res = self.pricing_engine.simulate_supply_disruption(
                ingredient=ing_var.get().strip() or "tomato",
                market_code=self.active_market,
                scenario=scen_var.get().strip() or "outage",
                cost_increase_pct=pct,
                compare_all_markets=bool(all_mk_var.get()),
            )
            last_res.clear()
            last_res.update(res)
            if "error" in res:
                txt.configure(state="normal")
                txt.delete("1.0", "end")
                txt.insert("1.0", res["error"])
                txt.configure(state="disabled")
                return

            lines = [
                f"INGREDIENT: {res['ingredient_name']} ({res['ingredient_key']})  |  SCENARIO: {res['scenario'].upper()}"
                + (f" (+{res['cost_increase_pct']}%)" if res["scenario"] == "cost_shock" else " (Stockout / Shortage)"),
                "",
            ]
            for mr in res["market_reports"]:
                sym = mr["currency_symbol"]
                sm = mr["summary"]
                lines.append(f"━━━ {mr['market_code']} ({mr['market_name']}) · {mr['currency']} · Tax {mr['tax_mode']} ({mr['tax_rate_pct']}%) · Rule: {mr['allocation_method']} ━━━")
                lines.append(
                    f"  Menu Exposure: {sm['affected_meal_count']}/{sm['total_menu_meals']} meals ({sm['menu_exposure_pct']}%)  |  "
                    f"Critical Unavailable: {sm['critical_unavailable_meals']}"
                )
                if res["scenario"] == "outage":
                    lines.append(f"  Est. Weekly Net Revenue at Risk: {sym}{sm['est_weekly_revenue_at_risk']:,.2f}")
                else:
                    lines.append(f"  Est. Weekly Cost Increase: {sym}{sm['est_weekly_cost_increase']:,.2f}")
                for am in mr["affected_meals"]:
                    lines.append(f"  • {am['meal_name']}  [{am['severity']}]")
                    lines.append(
                        f"    Bundle: {sym}{am['current_bundle_price']:.2f} → Recommended: {sym}{am['recommended_bundle_price']:.2f}  |  "
                        f"Margin Erosion: {am['margin_erosion_pct']:.2f}%"
                    )
                    for mit in am["mitigation_actions"]:
                        lines.append(f"    Mitigation: {mit}")
                lines.append("")

            txt.configure(state="normal")
            txt.delete("1.0", "end")
            txt.insert("1.0", "\n".join(lines))
            txt.configure(state="disabled")

        ttk.Button(row, text="▶ Run Simulation", style="Primary.TButton", command=run_sim).pack(side="right")

        foot = tk.Frame(wrap, bg=COLORS["bg_canvas"], pady=8)
        foot.pack(fill="x")
        def copy_json():
            if last_res:
                self.root.clipboard_clear()
                self.root.clipboard_append(json.dumps(last_res, indent=2, ensure_ascii=False))
                messagebox.showinfo("Copied", "Simulation JSON copied to clipboard.", parent=dlg)
        ttk.Button(foot, text="Copy JSON", style="Secondary.TButton", command=copy_json).pack(side="left")
        ttk.Button(foot, text="Close", style="Secondary.TButton", command=dlg.destroy).pack(side="right")

        run_sim()

    # -------------------------------------------------------------
    # PAGE 3: Tools & Models
    # -------------------------------------------------------------
    def _build_tools_page(self, parent):
        body = tk.Frame(parent, bg=COLORS["bg_canvas"], padx=18, pady=14)
        body.pack(fill="both", expand=True)

        left_card, left_in = create_card(body, padding=12, title="Available Actions")
        left_card.pack(side="left", fill="y", padx=(0, 14))
        left_card.configure(width=300)
        left_card.pack_propagate(False)

        self.filter_var = tk.StringVar()
        self.filter_var.trace_add("write", lambda *_: self._filter_tools())
        ttk.Entry(left_in, textvariable=self.filter_var).pack(fill="x", pady=(0, 8))

        tv_box = tk.Frame(left_in, bg=COLORS["bg_card"])
        tv_box.pack(fill="both", expand=True)

        self.tv = ttk.Treeview(tv_box, columns=("desc",), show="tree", selectmode="browse")
        self.tv.column("#0", width=240, stretch=True)
        self.tv.column("desc", width=0, stretch=False)
        tv_scroll = ttk.Scrollbar(tv_box, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=tv_scroll.set)
        self.tv.pack(side="left", fill="both", expand=True)
        tv_scroll.pack(side="right", fill="y")
        self.tv.bind("<<TreeviewSelect>>", lambda _: self._on_tool_select())

        right_col = tk.Frame(body, bg=COLORS["bg_canvas"])
        right_col.pack(side="left", fill="both", expand=True)

        form_card, form_in = create_card(right_col, padding=14, title="Parameters")
        form_card.pack(fill="both", expand=True, pady=(0, 12))

        self.canvas = tk.Canvas(form_in, bg=COLORS["bg_card"], highlightthickness=0)
        self.form_scroll = ttk.Scrollbar(form_in, orient="vertical", command=self.canvas.yview)
        self.form_inner = tk.Frame(self.canvas, bg=COLORS["bg_card"])
        self.form_inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas_window = self.canvas.create_window((0, 0), window=self.form_inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.form_scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.form_scroll.pack(side="right", fill="y")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(self.canvas_window, width=e.width))

        run_bar = tk.Frame(right_col, bg=COLORS["bg_canvas"])
        run_bar.pack(fill="x", pady=(0, 12))
        self.btn_run = ttk.Button(run_bar, text="▶  Run Action", style="Primary.TButton", command=self._run_tool, state="disabled")
        self.btn_run.pack(side="left")
        self.progress = ttk.Progressbar(run_bar, mode="indeterminate", length=140, style="Modern.Horizontal.TProgressbar")

        out_card, out_in = create_card(right_col, padding=14, title="Output")
        out_card.pack(fill="both", expand=True)

        out_tools = tk.Frame(out_in, bg=COLORS["bg_card"])
        out_tools.pack(fill="x", pady=(0, 6))
        ttk.Button(out_tools, text="Copy", style="Secondary.TButton", command=self._copy_output).pack(side="right", padx=(4, 0))
        ttk.Button(out_tools, text="Clear", style="Secondary.TButton", command=self._clear_output).pack(side="right")

        out_box = tk.Frame(out_in, bg=COLORS["bg_card"])
        out_box.pack(fill="both", expand=True)
        out_scroll = ttk.Scrollbar(out_box, orient="vertical")
        self.out_text = tk.Text(
            out_box,
            wrap="word",
            state="disabled",
            font=FONTS["mono"],
            bg=COLORS["bg_subtle"],
            fg=COLORS["text_primary"],
            relief="flat",
            bd=0,
            padx=10,
            pady=8,
            yscrollcommand=out_scroll.set,
        )
        out_scroll.config(command=self.out_text.yview)
        self.out_text.pack(side="left", fill="both", expand=True)
        out_scroll.pack(side="right", fill="y")

    # -------------------------------------------------------------
    # PAGE 4: Setup & Data Sources
    # -------------------------------------------------------------
    def _build_setup_page(self, parent):
        body = tk.Frame(parent, bg=COLORS["bg_canvas"], padx=18, pady=14)
        body.pack(fill="both", expand=True)

        nb = ttk.Notebook(body)
        nb.pack(fill="both", expand=True)

        tab_conn = tk.Frame(nb, bg=COLORS["bg_canvas"], padx=12, pady=12)
        nb.add(tab_conn, text="  Data Sources & Excel Bridge  ")

        src_card, src_in = create_card(
            tab_conn,
            padding=14,
            title="Connected Data Sources",
            subtitle="Unified analytical schema across SAS Viya MCP, Google BigQuery, and local Excel/CSV files.",
        )
        src_card.pack(fill="both", expand=True, pady=(0, 12))

        self.tv_sources = ttk.Treeview(src_in, columns=("mode", "detail"), show="tree headings", height=5)
        self.tv_sources.heading("#0", text="Data Source")
        self.tv_sources.column("#0", width=200)
        self.tv_sources.heading("mode", text="Status")
        self.tv_sources.column("mode", width=130)
        self.tv_sources.heading("detail", text="Endpoint / Project / File")
        self.tv_sources.column("detail", width=360)
        self.tv_sources.pack(fill="both", expand=True, pady=(0, 10))

        src_bar = tk.Frame(src_in, bg=COLORS["bg_card"])
        src_bar.pack(fill="x")
        ttk.Button(src_bar, text="↻ Refresh Sources", style="Secondary.TButton", command=self._refresh_sources_table).pack(side="left", padx=(0, 6))
        ttk.Button(src_bar, text="▶ Test BigQuery Query", style="Secondary.TButton", command=self._test_bigquery_source).pack(side="left", padx=(0, 6))
        ttk.Button(src_bar, text="↻ Reconnect Viya MCP", style="Secondary.TButton", command=self._load_tools_async).pack(side="left")
        self._refresh_sources_table()

        br_card, br_in = create_card(
            tab_conn,
            padding=14,
            title="Local HTTP / OpenAPI Bridge (Excel, Microsoft Copilot & Gemini)",
            subtitle="Expose Meal Pricing, Market Rules, Supply What-If, BigQuery, and Viya MCP locally for Excel Power Query and Copilot Studio.",
        )
        br_card.pack(fill="x")

        self.lbl_bridge_status = tk.Label(
            br_in,
            text=f"Stopped  ·  Endpoint: {self.bridge_server.base_url}",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=FONTS["small_bold"],
        )
        self.lbl_bridge_status.pack(anchor="w", pady=(0, 10))

        b_bar = tk.Frame(br_in, bg=COLORS["bg_card"])
        b_bar.pack(fill="x")
        self.btn_bridge_toggle = ttk.Button(b_bar, text="▶ Start Local Bridge", style="Primary.TButton", command=self._toggle_bridge_server)
        self.btn_bridge_toggle.pack(side="left", padx=(0, 8))
        ttk.Button(b_bar, text="Copy OpenAPI Spec URL", style="Secondary.TButton", command=self._copy_openapi_url).pack(side="left", padx=(0, 8))
        ttk.Button(b_bar, text="Copy Excel Power Query", style="Secondary.TButton", command=self._copy_excel_pq_snippet).pack(side="left")

        tab_mk = tk.Frame(nb, bg=COLORS["bg_canvas"], padx=12, pady=12)
        nb.add(tab_mk, text="  Market Pricing Rules  ")

        mk_card, mk_in = create_card(
            tab_mk,
            padding=14,
            title="Editable Market Profiles (markets/*.json)",
            subtitle="Customize tax mode, VAT/sales tax rate, allocation method, rounding, and Viya/BigQuery table mappings per market.",
        )
        mk_card.pack(fill="both", expand=True)

        mk_bar = tk.Frame(mk_in, bg=COLORS["bg_card"])
        mk_bar.pack(fill="x", pady=(0, 10))
        tk.Label(mk_bar, text="Market:", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 6))
        self.market_editor_var = tk.StringVar(value=self.active_market)
        self.market_editor_combo = ttk.Combobox(
            mk_bar,
            textvariable=self.market_editor_var,
            values=self.market_mgr.list_market_codes() or ["US", "UK", "ES", "DE"],
            state="readonly",
            width=8,
        )
        self.market_editor_combo.pack(side="left", padx=(0, 10))
        self.market_editor_combo.bind("<<ComboboxSelected>>", lambda _: self._load_market_into_editor())
        ttk.Button(mk_bar, text="Save Rules", style="Primary.TButton", command=self._save_market_from_editor).pack(side="left", padx=(0, 6))
        ttk.Button(mk_bar, text="＋ New Market", style="Secondary.TButton", command=self._create_new_market).pack(side="left")

        ed_box = tk.Frame(mk_in, bg=COLORS["bg_card"])
        ed_box.pack(fill="both", expand=True)
        ed_scroll = ttk.Scrollbar(ed_box, orient="vertical")
        self.market_json_text = tk.Text(
            ed_box,
            wrap="none",
            font=FONTS["mono"],
            bg=COLORS["bg_subtle"],
            fg=COLORS["text_primary"],
            relief="flat",
            bd=0,
            padx=10,
            pady=8,
            yscrollcommand=ed_scroll.set,
        )
        ed_scroll.config(command=self.market_json_text.yview)
        self.market_json_text.pack(side="left", fill="both", expand=True)
        ed_scroll.pack(side="right", fill="y")
        self._load_market_into_editor()

        tab_sk = tk.Frame(nb, bg=COLORS["bg_canvas"], padx=12, pady=12)
        nb.add(tab_sk, text="  Agent Skills  ")

        sk_card, sk_in = create_card(
            tab_sk,
            padding=14,
            title="Modular Agent Skills (skills/*.json)",
            subtitle="Enable or disable analytical playbooks injected dynamically into the AI Assistant.",
        )
        sk_card.pack(fill="both", expand=True)

        self.tv_skills = ttk.Treeview(sk_in, columns=("enabled", "desc"), show="tree headings", height=8)
        self.tv_skills.heading("#0", text="Skill Name")
        self.tv_skills.column("#0", width=260)
        self.tv_skills.heading("enabled", text="Active")
        self.tv_skills.column("enabled", width=80, anchor="center")
        self.tv_skills.heading("desc", text="Description")
        self.tv_skills.column("desc", width=480)
        self.tv_skills.pack(fill="both", expand=True, pady=(0, 10))

        sk_bar = tk.Frame(sk_in, bg=COLORS["bg_card"])
        sk_bar.pack(fill="x")
        ttk.Button(sk_bar, text="Toggle Enable / Disable", style="Primary.TButton", command=self._toggle_selected_skill).pack(side="left", padx=(0, 6))
        ttk.Button(sk_bar, text="↻ Reload Skills", style="Secondary.TButton", command=self._refresh_skills_table).pack(side="left")
        self._refresh_skills_table()

        # Sub-Tab D: Calculation Formulas & Version History (Rollback)
        tab_fm = tk.Frame(nb, bg=COLORS["bg_canvas"], padx=12, pady=12)
        nb.add(tab_fm, text="  Calculation Formulas  ")

        fm_top = create_card(
            tab_fm,
            padding=14,
            title="Editable Calculation Equations (with Safe Validation)",
            subtitle="Customize pricing, tax, or supply-shock formulas for your team. Every save creates a new version so you can roll back anytime.",
        )
        fm_top[0].pack(fill="x", pady=(0, 12))
        fm_in = fm_top[1]

        sel_row = tk.Frame(fm_in, bg=COLORS["bg_card"])
        sel_row.pack(fill="x", pady=(0, 8))
        tk.Label(sel_row, text="Equation:", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 6))
        self.formula_key_var = tk.StringVar(value=self.formula_mgr.list_formula_keys()[0])
        self.formula_key_combo = ttk.Combobox(
            sel_row,
            textvariable=self.formula_key_var,
            values=self.formula_mgr.list_formula_keys(),
            state="readonly",
            width=26,
        )
        self.formula_key_combo.pack(side="left", padx=(0, 12))
        self.formula_key_combo.bind("<<ComboboxSelected>>", lambda _: self._load_formula_into_editor())

        self.lbl_formula_ver = tk.Label(
            sel_row,
            text=f"Active Version: {self.formula_mgr.get_active_version_id()}",
            bg=COLORS["primary_soft"],
            fg=COLORS["primary"],
            font=FONTS["small_bold"],
            padx=10,
            pady=3,
        )
        self.lbl_formula_ver.pack(side="right")

        self.lbl_formula_desc = tk.Label(fm_in, text="", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small"], anchor="w")
        self.lbl_formula_desc.pack(fill="x", pady=(0, 2))

        self.lbl_formula_vars = tk.Label(fm_in, text="", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["caption"], anchor="w")
        self.lbl_formula_vars.pack(fill="x", pady=(0, 8))

        self.formula_expr_text = tk.Text(
            fm_in,
            height=3,
            wrap="word",
            font=FONTS["mono"],
            bg=COLORS["bg_subtle"],
            fg=COLORS["text_primary"],
            relief="flat",
            highlightbackground=COLORS["border_strong"],
            highlightthickness=1,
            padx=10,
            pady=8,
        )
        self.formula_expr_text.pack(fill="x", pady=(0, 8))

        action_row = tk.Frame(fm_in, bg=COLORS["bg_card"])
        action_row.pack(fill="x")
        tk.Label(action_row, text="Version Note:", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 6))
        self.formula_note_var = tk.StringVar(value="")
        ttk.Entry(action_row, textvariable=self.formula_note_var, width=32).pack(side="left", padx=(0, 10))
        ttk.Button(action_row, text="🧪 Test Formula", style="Secondary.TButton", command=self._test_formula_in_editor).pack(side="left", padx=(0, 6))
        ttk.Button(action_row, text="💾 Save New Version", style="Primary.TButton", command=self._save_formula_new_version).pack(side="left", padx=(0, 6))
        ttk.Button(action_row, text="📖 Variables & Flow Map", style="Secondary.TButton", command=self._show_formula_reference_dialog).pack(side="right")

        self.lbl_formula_test = tk.Label(
            fm_in,
            text="",
            bg=COLORS["bg_card"],
            fg=COLORS["success_fg"],
            font=FONTS["caption"],
            anchor="w",
            justify="left",
            wraplength=820,
        )
        self.lbl_formula_test.pack(fill="x", pady=(6, 0))

        # Version History & Rollback Card
        vh_card, vh_in = create_card(
            tab_fm,
            padding=14,
            title="Version History & One-Click Rollback",
            subtitle="Made a mistake? Select any previous version below and click Restore to revert immediately.",
        )
        vh_card.pack(fill="both", expand=True)

        self.tv_formula_versions = ttk.Treeview(vh_in, columns=("ts", "status", "note"), show="tree headings", height=6)
        self.tv_formula_versions.heading("#0", text="Version")
        self.tv_formula_versions.column("#0", width=90)
        self.tv_formula_versions.heading("ts", text="Saved At")
        self.tv_formula_versions.column("ts", width=155)
        self.tv_formula_versions.heading("status", text="Status")
        self.tv_formula_versions.column("status", width=95, anchor="center")
        self.tv_formula_versions.heading("note", text="Change Note")
        self.tv_formula_versions.column("note", width=380)
        self.tv_formula_versions.pack(fill="both", expand=True, pady=(0, 10))

        vh_bar = tk.Frame(vh_in, bg=COLORS["bg_card"])
        vh_bar.pack(fill="x")
        ttk.Button(vh_bar, text="↩ Restore Selected Version", style="Primary.TButton", command=self._restore_selected_formula_version).pack(side="left", padx=(0, 8))
        ttk.Button(vh_bar, text="🔄 Reset to Factory Defaults", style="Secondary.TButton", command=self._reset_formulas_to_factory).pack(side="left")

        self._load_formula_into_editor()
        self._refresh_formula_versions_table()

    # -------------------------------------------------------------
    # Unified Platform Helpers
    # -------------------------------------------------------------
    def _merge_all_tools(self):
        platform_tools = self.platform_registry.get_platform_tools()
        existing_names = {getattr(t, "name", "") for t in self.remote_tools}
        merged = list(self.remote_tools)
        for pt in platform_tools:
            if pt.name not in existing_names:
                merged.append(pt)
        self.tools = merged

    def _sync_agent_system_prompt(self):
        base_prompt = self.cfg.get("llm", {}).get(
            "system_prompt",
            "You are an intelligent enterprise analytics assistant connected to SAS Viya (MCP), "
            "Google BigQuery, Excel, and market-specific Meal Pricing skills.",
        )
        market_profile = self.market_mgr.get_market(self.active_market)
        composed = self.skills_mgr.build_agent_system_prompt(base_prompt, market_profile, enabled_only=True)
        self.llm_agent.set_system_prompt(composed)

    def _on_active_market_changed(self, event=None):
        new_market = self.toolbar_market_var.get().strip().upper()
        if not new_market:
            return
        self.active_market = new_market
        self.cfg["active_market"] = new_market
        self._sync_agent_system_prompt()
        if hasattr(self, "meal_market_var"):
            self.meal_market_var.set(new_market)
            self._run_single_meal_decompose()
        if hasattr(self, "market_editor_var"):
            self.market_editor_var.set(new_market)
            self._load_market_into_editor()
        self.set_status(f"● Market: {new_market}", COLORS["primary"], COLORS["primary_soft"])

    def _platform_tool_executor(self, tool_name, args):
        if self.platform_registry.is_platform_tool(tool_name):
            return True, self.platform_registry.execute_platform_tool(tool_name, args)
        return False, ""

    def _execute_any_tool_sync(self, tool_name, args):
        if self.platform_registry.is_platform_tool(tool_name):
            return self.platform_registry.execute_platform_tool(tool_name, args)
        if self.is_demo_mode:
            return execute_demo_tool(tool_name, args)
        tok = load_token(self.cfg) or ""
        url = self.cfg.get("mcp_server_url", "")
        res = run_async(call_tool, url, tok, tool_name, args, self.cfg)
        return extract_text(res)

    def _get_bridge_context(self):
        return {
            "active_market": self.active_market,
            "market_mgr": self.market_mgr,
            "skills_mgr": self.skills_mgr,
            "pricing_engine": self.pricing_engine,
            "data_sources": self.platform_registry.list_sources_status(),
            "tools": self.tools,
        }

    # -------------------------------------------------------------
    # LLM Provider & Session Management
    # -------------------------------------------------------------
    def _update_model_choices(self, provider):
        preset = LLM_PRESETS.get(provider, LLM_PRESETS["gemini"])
        models = preset.get("models", [])
        self.chat_model_combo["values"] = models
        if self.chat_model_var.get() not in models:
            self.chat_model_var.set(preset.get("default_model", ""))

    def _on_chat_provider_changed(self, event=None):
        provider = self.chat_provider_var.get()
        preset = LLM_PRESETS.get(provider, LLM_PRESETS["gemini"])
        self.cfg.setdefault("llm", {})
        self.cfg["llm"]["provider"] = provider
        self.cfg["llm"]["base_url"] = preset["base_url"]
        self.cfg["llm"]["model"] = preset["default_model"]
        self.chat_model_var.set(preset["default_model"])
        self._update_model_choices(provider)
        self._apply_llm_config()

        if preset.get("requires_key") and not self.llm_agent.api_key:
            resp = messagebox.askyesno(
                f"API Key for {preset['name']}",
                f"No API Key is saved for {preset['name']}.\nWould you like to enter it now?",
            )
            if resp:
                self._configure_llm_dialog(preselect_provider=provider)

    def _on_chat_model_changed(self, event=None):
        model = self.chat_model_var.get().strip()
        if model:
            self.cfg.setdefault("llm", {})["model"] = model
            self._apply_llm_config()

    def _quick_switch_llm(self, provider, model):
        self.chat_provider_var.set(provider)
        self.chat_model_var.set(model)
        self._update_model_choices(provider)
        preset = LLM_PRESETS.get(provider, LLM_PRESETS["gemini"])
        self.cfg.setdefault("llm", {})
        self.cfg["llm"]["provider"] = provider
        self.cfg["llm"]["base_url"] = preset["base_url"]
        self.cfg["llm"]["model"] = model
        self._apply_llm_config()
        self._append_chat(None, f"Switched AI model to {provider.upper()} ({model}).", "system_msg")

    def _apply_llm_config(self):
        self.llm_agent = LLMAgent(self.cfg)
        self._sync_agent_system_prompt()
        self._update_sidebar_llm_label()
        try:
            with open(get_config_path(), "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, indent=2)
        except Exception as e:
            print(f"Notice: Could not write config.json: {e}", file=sys.stderr)

    def _init_sessions_ui(self):
        sessions = self.session_mgr.list_sessions()
        self._refresh_session_list()
        if sessions:
            self._load_session_by_id(sessions[0]["id"])
        else:
            self._new_chat_session()

    def _refresh_session_list(self):
        filter_text = self.session_filter_var.get().strip().lower() if hasattr(self, "session_filter_var") else ""
        for item in self.tv_sessions.get_children():
            self.tv_sessions.delete(item)
        sessions = self.session_mgr.list_sessions()
        current_id = self.current_session.get("id") if self.current_session else None
        for s in sessions:
            title = s.get("title", "Conversation")
            if filter_text and filter_text not in title.lower():
                continue
            updated = s.get("updated_at", "")
            short_date = updated[5:10].replace("-", "/") if len(updated) >= 10 else ""
            item_id = self.tv_sessions.insert("", "end", iid=s["id"], text=title, values=(short_date,))
            if current_id and s["id"] == current_id:
                self.tv_sessions.selection_set(item_id)
                self.tv_sessions.see(item_id)

    def _on_session_select(self, event=None):
        if self._switching_session:
            return
        selected = self.tv_sessions.selection()
        if not selected:
            return
        sess_id = selected[0]
        if self.current_session and self.current_session.get("id") == sess_id:
            return
        self._load_session_by_id(sess_id)

    def _new_chat_session(self):
        prov = self.chat_provider_var.get()
        mod = self.chat_model_var.get()
        new_sess = self.session_mgr.create_session(title="New Conversation", provider=prov, model=mod)
        self.current_session = new_sess
        self.pii_vault.reset()
        self.llm_agent.reset_chat()

        self.chat_display.configure(state="normal")
        self.chat_display.delete("1.0", "end")
        self.chat_display.configure(state="disabled")

        welcome = (
            f"Welcome! Active Market: {self.active_market} · Model: {prov.upper()} ({mod}).\n"
            f"Click one of the suggestions above or ask any question about meal pricing, market comparisons, supply disruptions, or SAS Viya analytics."
        )
        self._append_chat(None, welcome, "system_msg")
        self.current_session["messages"].append({"speaker": None, "text": welcome, "tag": "system_msg"})
        self.session_mgr.save_session(self.current_session)
        self._refresh_session_list()

    def _load_session_by_id(self, sess_id):
        sess_data = self.session_mgr.load_session(sess_id)
        if not sess_data:
            return
        self._switching_session = True
        try:
            self.current_session = sess_data
            self.pii_vault.from_dict(sess_data.get("pii_vault", {}))
            self.llm_agent.set_messages(sess_data.get("llm_history", []))
            self.chat_display.configure(state="normal")
            self.chat_display.delete("1.0", "end")
            for m in sess_data.get("messages", []):
                spk, txt, tag = m.get("speaker"), m.get("text", ""), m.get("tag", "assistant")
                if spk:
                    self.chat_display.insert("end", f"{spk}\n", tag)
                self.chat_display.insert("end", f"{txt}\n\n", tag)
            self.chat_display.see("end")
            self.chat_display.configure(state="disabled")

            prov = sess_data.get("provider")
            mod = sess_data.get("model")
            if prov and prov in LLM_PRESETS:
                self.chat_provider_var.set(prov)
                self._update_model_choices(prov)
                if mod:
                    self.chat_model_var.set(mod)
            self.tv_sessions.selection_set(sess_id)
        finally:
            self._switching_session = False

    def _save_current_session(self):
        if not self.current_session:
            return
        self.current_session["llm_history"] = self.llm_agent.get_messages()
        self.current_session["pii_vault"] = self.pii_vault.to_dict()
        self.current_session["provider"] = self.chat_provider_var.get()
        self.current_session["model"] = self.chat_model_var.get()
        self.session_mgr.save_session(self.current_session)
        self._refresh_session_list()

    def _rename_current_session(self):
        if not self.current_session:
            return
        new_title = simpledialog.askstring("Rename Chat", "New conversation title:", initialvalue=self.current_session.get("title", ""), parent=self.root)
        if new_title and new_title.strip():
            self.current_session["title"] = new_title.strip()
            self._save_current_session()

    def _delete_current_session(self):
        if not self.current_session:
            return
        if not messagebox.askyesno("Delete Chat", f"Delete '{self.current_session.get('title', 'Conversation')}'?", parent=self.root):
            return
        self.session_mgr.delete_session(self.current_session.get("id"))
        self.current_session = None
        self._init_sessions_ui()

    def _append_chat(self, speaker, text, tag):
        def _add():
            self.chat_display.configure(state="normal")
            if speaker:
                self.chat_display.insert("end", f"{speaker}\n", tag)
            self.chat_display.insert("end", f"{text}\n\n", tag)
            self.chat_display.see("end")
            self.chat_display.configure(state="disabled")
        self.root.after(0, _add)

    def _on_chat_enter(self, event):
        if not event.state & 0x0001:
            self._send_chat_message()
            return "break"

    def _send_chat_message(self):
        user_msg = self.chat_input.get("1.0", "end-1c").strip()
        if not user_msg:
            return
        self.chat_input.delete("1.0", "end")
        if not self.current_session:
            self._new_chat_session()

        if self.current_session.get("title") in ("New Conversation", "Untitled Conversation"):
            clean = user_msg.replace("\n", " ").strip()
            self.current_session["title"] = clean[:30] + "..." if len(clean) > 33 else clean

        self._append_chat("You", user_msg, "user")
        self.current_session["messages"].append({"speaker": "You", "text": user_msg, "tag": "user"})

        vault = self.pii_vault if self.pii_protect_var.get() else None
        if vault:
            _, newly_masked = vault.mask_text(user_msg)
            if newly_masked:
                notice = f"🛡️ Privacy Shield masked {len(newly_masked)} sensitive item(s) before sending to the AI model."
                self._append_chat(None, notice, "pii_notice")
                self.current_session["messages"].append({"speaker": None, "text": notice, "tag": "pii_notice"})

        self.btn_send.configure(state="disabled")
        self.chat_progress.pack(fill="x", pady=(6, 0))
        self.chat_progress.start(10)
        self.set_status("● Thinking...", COLORS["primary"], COLORS["primary_soft"])

        def worker():
            try:
                tok = "" if self.is_demo_mode else (load_token(self.cfg) or "")
                url = "demo://mcdonalds-sas-viya" if self.is_demo_mode else self.cfg.get("mcp_server_url", "")

                def log_cb(msg):
                    self._append_chat(None, msg, "tool_call")
                    if self.current_session:
                        self.current_session["messages"].append({"speaker": None, "text": msg, "tag": "tool_call"})

                response = self.llm_agent.chat_step(
                    user_text=user_msg,
                    mcp_tools=self.tools,
                    sas_url=url,
                    sas_token=tok,
                    log_callback=log_cb,
                    pii_vault=vault,
                    tool_executor=self._platform_tool_executor,
                )
                self._append_chat("Assistant", response, "assistant")
                if self.current_session:
                    self.current_session["messages"].append({"speaker": "Assistant", "text": response, "tag": "assistant"})
                    self._save_current_session()
                self.set_status("● Ready", COLORS["success_fg"], COLORS["success_bg"])
            except Exception as e:
                err = f"Agent error: {str(e)}"
                self._append_chat("Error", err, "system_msg")
                self.set_status("● Error", COLORS["danger_fg"], COLORS["danger_bg"])
            finally:
                def cleanup():
                    self.chat_progress.stop()
                    self.chat_progress.pack_forget()
                    self.btn_send.configure(state="normal")
                self.root.after(0, cleanup)

        threading.Thread(target=worker, daemon=True).start()

    # -------------------------------------------------------------
    # Dialogs: PII Vault & LLM Configuration
    # -------------------------------------------------------------
    def _show_pii_vault_dialog(self):
        dlg = tk.Toplevel(self.root)
        dlg.title("Privacy Shield — PII Vault")
        dlg.geometry("680x440")
        dlg.configure(bg=COLORS["bg_canvas"])
        dlg.transient(self.root)

        wrap = tk.Frame(dlg, bg=COLORS["bg_canvas"], padx=16, pady=14)
        wrap.pack(fill="both", expand=True)

        card, inner = create_card(
            wrap,
            padding=14,
            title="🛡️ Protected Sensitive Entities (Current Session)",
            subtitle="Original values stay local; cloud LLMs only see domain-preserving pseudonyms.",
        )
        card.pack(fill="both", expand=True)

        tv = ttk.Treeview(inner, columns=("type", "original", "mask"), show="headings")
        tv.heading("type", text="Type")
        tv.column("type", width=110)
        tv.heading("original", text="Original Value (Local Only)")
        tv.column("original", width=240)
        tv.heading("mask", text="Pseudonym (Sent to AI)")
        tv.column("mask", width=240)
        tv.pack(fill="both", expand=True)

        if self.pii_vault.audit_log:
            for item in self.pii_vault.audit_log:
                tv.insert("", "end", values=(item.get("type", "").upper(), item.get("original", ""), item.get("masked", "")))
        else:
            tv.insert("", "end", values=("—", "No sensitive data detected yet", "—"))

        ttk.Button(wrap, text="Close", style="Secondary.TButton", command=dlg.destroy).pack(side="right", pady=(10, 0))

    def _configure_llm_dialog(self, preselect_provider=None):
        dlg = tk.Toplevel(self.root)
        dlg.title("AI Provider & API Keys")
        dlg.geometry("540x430")
        dlg.configure(bg=COLORS["bg_canvas"])
        dlg.transient(self.root)
        dlg.grab_set()

        llm_cfg = self.cfg.setdefault("llm", {})
        api_keys_dict = llm_cfg.setdefault("api_keys", {})
        current_prov = preselect_provider or llm_cfg.get("provider", "gemini")
        if current_prov not in LLM_PRESETS:
            current_prov = "gemini"

        wrap = tk.Frame(dlg, bg=COLORS["bg_canvas"], padx=18, pady=16)
        wrap.pack(fill="both", expand=True)

        card, form = create_card(wrap, padding=16, title="Configure AI Model", subtitle="Select Gemini, OpenAI, Azure/Copilot, Claude, or a local model.")
        card.pack(fill="both", expand=True)

        grid = tk.Frame(form, bg=COLORS["bg_card"])
        grid.pack(fill="both", expand=True)
        grid.columnconfigure(1, weight=1)

        tk.Label(grid, text="Provider", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small_bold"]).grid(row=0, column=0, sticky="w", pady=7, padx=(0, 10))
        provider_var = tk.StringVar(value=current_prov)
        provider_combo = ttk.Combobox(grid, textvariable=provider_var, values=list(LLM_PRESETS.keys()), state="readonly")
        provider_combo.grid(row=0, column=1, sticky="ew", pady=7)

        tk.Label(grid, text="Model", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small_bold"]).grid(row=1, column=0, sticky="w", pady=7, padx=(0, 10))
        model_var = tk.StringVar(value=llm_cfg.get("model", "gemini-2.5-flash"))
        model_combo = ttk.Combobox(grid, textvariable=model_var)
        model_combo.grid(row=1, column=1, sticky="ew", pady=7)

        tk.Label(grid, text="Base URL", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small_bold"]).grid(row=2, column=0, sticky="w", pady=7, padx=(0, 10))
        url_var = tk.StringVar(value=llm_cfg.get("base_url", ""))
        ttk.Entry(grid, textvariable=url_var).grid(row=2, column=1, sticky="ew", pady=7)

        tk.Label(grid, text="API Key", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small_bold"]).grid(row=3, column=0, sticky="w", pady=7, padx=(0, 10))
        key_box = tk.Frame(grid, bg=COLORS["bg_card"])
        key_box.grid(row=3, column=1, sticky="ew", pady=7)
        key_var = tk.StringVar(value=api_keys_dict.get(current_prov, "") or llm_cfg.get("api_key", ""))
        entry_key = ttk.Entry(key_box, textvariable=key_var, show="*")
        entry_key.pack(side="left", fill="x", expand=True, padx=(0, 6))
        show_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(key_box, text="Show", style="Card.TCheckbutton", variable=show_var, command=lambda: entry_key.config(show="" if show_var.get() else "*")).pack(side="right")

        desc_lbl = tk.Label(grid, text="", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["caption"], wraplength=440, justify="left")
        desc_lbl.grid(row=4, column=0, columnspan=2, sticky="w", pady=(10, 0))

        def sync(p):
            preset = LLM_PRESETS.get(p, LLM_PRESETS["gemini"])
            url_var.set(preset["base_url"])
            model_combo["values"] = preset["models"]
            if not model_var.get() or model_var.get() not in preset["models"]:
                model_var.set(preset["default_model"])
            stored = api_keys_dict.get(p, "") or (llm_cfg.get("api_key", "") if p == llm_cfg.get("provider") else "")
            if not stored and preset.get("env_key"):
                stored = os.environ.get(preset["env_key"], "")
            key_var.set(stored)
            desc_lbl.config(text=f"{preset['doc']}\nModels: {', '.join(preset['models'])}")

        provider_combo.bind("<<ComboboxSelected>>", lambda _: sync(provider_var.get()))
        sync(current_prov)

        def save():
            p = provider_var.get()
            preset = LLM_PRESETS.get(p, LLM_PRESETS["gemini"])
            llm_cfg["provider"] = p
            llm_cfg["base_url"] = url_var.get().strip() or preset["base_url"]
            llm_cfg["model"] = model_var.get().strip() or preset["default_model"]
            k = key_var.get().strip()
            api_keys_dict[p] = k
            llm_cfg["api_key"] = k
            self.chat_provider_var.set(p)
            self.chat_model_var.set(llm_cfg["model"])
            self._update_model_choices(p)
            self._apply_llm_config()
            dlg.destroy()

        foot = tk.Frame(wrap, bg=COLORS["bg_canvas"], pady=10)
        foot.pack(fill="x")
        ttk.Button(foot, text="Save & Apply", style="Primary.TButton", command=save).pack(side="right", padx=(6, 0))
        ttk.Button(foot, text="Cancel", style="Secondary.TButton", command=dlg.destroy).pack(side="right")

    # -------------------------------------------------------------
    # Setup Page Actions (Markets, Skills, Sources, Bridge)
    # -------------------------------------------------------------
    def _load_market_into_editor(self):
        code = self.market_editor_var.get().strip().upper() or self.active_market
        profile = self.market_mgr.get_market(code)
        self.market_json_text.delete("1.0", "end")
        self.market_json_text.insert("1.0", json.dumps(profile, indent=2, ensure_ascii=False))

    def _save_market_from_editor(self):
        try:
            payload = json.loads(self.market_json_text.get("1.0", "end-1c").strip())
            code = str(payload.get("market_code") or self.market_editor_var.get()).strip().upper()
            fpath = self.market_mgr.save_market(code, payload)
            codes = self.market_mgr.list_market_codes()
            self.toolbar_market_combo["values"] = codes
            self.market_editor_combo["values"] = codes
            self._sync_agent_system_prompt()
            self._run_single_meal_decompose()
            messagebox.showinfo("Saved", f"Market rules for '{code}' saved:\n{fpath}")
        except Exception as e:
            messagebox.showerror("Invalid JSON", str(e))

    def _create_new_market(self):
        code = simpledialog.askstring("New Market", "Enter 2-letter market code (e.g. FR, CA, JP):", parent=self.root)
        if not code or not code.strip():
            return
        code = code.strip().upper()
        tpl = self.market_mgr.get_market(self.active_market)
        tpl["market_code"] = code
        tpl["market_name"] = f"{code} Market"
        self.market_mgr.save_market(code, tpl)
        codes = self.market_mgr.list_market_codes()
        self.toolbar_market_combo["values"] = codes
        self.market_editor_combo["values"] = codes
        self.market_editor_var.set(code)
        self._load_market_into_editor()

    def _refresh_skills_table(self):
        self.skills_mgr.reload()
        for item in self.tv_skills.get_children():
            self.tv_skills.delete(item)
        for sk in self.skills_mgr.list_skills():
            sid = sk["skill_id"]
            self.tv_skills.insert("", "end", iid=sid, text=sk.get("name", sid), values=("✓ ON" if sk.get("enabled", True) else "OFF", sk.get("description", "")))

    def _toggle_selected_skill(self):
        sel = self.tv_skills.selection()
        if not sel:
            return
        sid = sel[0]
        sk = self.skills_mgr.get_skill(sid)
        if not sk:
            return
        self.skills_mgr.set_skill_enabled(sid, not bool(sk.get("enabled", True)))
        self._refresh_skills_table()
        self._sync_agent_system_prompt()

    def _load_formula_into_editor(self):
        key = self.formula_key_var.get().strip()
        meta = self.formula_mgr.get_formula_metadata(key)
        self.lbl_formula_ver.config(text=f"Active Version: {self.formula_mgr.get_active_version_id()}")
        self.lbl_formula_desc.config(text=f"{meta['label']} — {meta['description']}")
        self.lbl_formula_vars.config(
            text=(
                f"Syntax: Python math expression (e.g. a * b, x if cond else y)   |   "
                f"Functions: min, max, abs, round, round_inc, floor, ceil\n"
                f"Variables: {', '.join(meta['variables'])}"
            ),
            justify="left",
        )
        self.formula_expr_text.delete("1.0", "end")
        self.formula_expr_text.insert("1.0", meta["current_expression"])
        self.lbl_formula_test.config(text="", fg=COLORS["text_secondary"])

    def _refresh_formula_versions_table(self):
        for item in self.tv_formula_versions.get_children():
            self.tv_formula_versions.delete(item)
        for v in self.formula_mgr.list_versions():
            vid = v["version_id"]
            st = "✓ ACTIVE" if v.get("is_active") else ""
            self.tv_formula_versions.insert("", "end", iid=vid, text=vid, values=(v.get("timestamp", ""), st, v.get("note", "")))

    def _test_formula_in_editor(self):
        key = self.formula_key_var.get().strip()
        expr = self.formula_expr_text.get("1.0", "end-1c").strip()
        ok, msg, _ = self.formula_mgr.test_expression(key, expr)
        self.lbl_formula_test.config(
            text=f"{'✓ ' if ok else '✗ '}{msg}",
            fg=COLORS["success_fg"] if ok else COLORS["danger_fg"],
        )

    def _save_formula_new_version(self):
        key = self.formula_key_var.get().strip()
        expr = self.formula_expr_text.get("1.0", "end-1c").strip()
        note = self.formula_note_var.get().strip() or f"Updated {key}"
        try:
            entry = self.formula_mgr.save_new_version({key: expr}, note=note)
            self.formula_note_var.set("")
            self._load_formula_into_editor()
            self._refresh_formula_versions_table()
            self._run_single_meal_decompose()
            self.lbl_formula_test.config(
                text=f"✓ Saved & activated {entry['version_id']}! Meal Pricing dashboard recalculated.",
                fg=COLORS["success_fg"],
            )
        except Exception as e:
            self.lbl_formula_test.config(text=f"✗ {e}", fg=COLORS["danger_fg"])
            messagebox.showerror("Formula Validation Error", str(e))

    def _restore_selected_formula_version(self):
        sel = self.tv_formula_versions.selection()
        if not sel:
            messagebox.showinfo("Select Version", "Select a version from the Version History table first.")
            return
        vid = sel[0]
        try:
            v = self.formula_mgr.restore_version(vid)
            self._load_formula_into_editor()
            self._refresh_formula_versions_table()
            self._run_single_meal_decompose()
            messagebox.showinfo("Version Restored", f"Restored equation version '{v['version_id']}' ({v.get('note', '')}).\nAll calculations updated.")
        except Exception as e:
            messagebox.showerror("Restore Error", str(e))

    def _reset_formulas_to_factory(self):
        if not messagebox.askyesno("Reset Formulas", "Reset all calculation equations to Factory Defaults? (Your previous versions remain saved in history)."):
            return
        entry = self.formula_mgr.reset_to_factory_defaults()
        self._load_formula_into_editor()
        self._refresh_formula_versions_table()
        self._run_single_meal_decompose()
        messagebox.showinfo("Reset Complete", f"Factory defaults restored as {entry['version_id']}.")

    def _show_formula_reference_dialog(self):
        dlg = tk.Toplevel(self.root)
        dlg.title("Formula Variables & Calculation Flow Map")
        dlg.geometry("900x640")
        dlg.configure(bg=COLORS["bg_canvas"])
        dlg.transient(self.root)

        wrap = tk.Frame(dlg, bg=COLORS["bg_canvas"], padx=18, pady=14)
        wrap.pack(fill="both", expand=True)

        card, inner = create_card(
            wrap,
            padding=14,
            title="📖 Formula Reference: Available Variables & Pipeline Flow Map",
            subtitle="See every variable available for equations, where each formula is evaluated today, and where to plug in new equations.",
        )
        card.pack(fill="both", expand=True)

        ref_text = """================================================================================
1. CALCULATION PIPELINE — WHERE EACH EQUATION IS USED TODAY
================================================================================

  [Meal Pricing & Excel]  --->  meal_pricing.py :: decompose_meal()
      ├── Allocation (proportional)  --->  Formula 1: derived_proportional
      ├── Exact 0.00 Reconciliation  --->  residual absorbed by main entrée
      └── meal_pricing.py :: _compute_tax_split()
            ├── tax_mode == inclusive (UK, ES, DE)  --->  Formula 2: tax_net_inclusive
            └── tax_mode == exclusive (US)          --->  Formula 3: tax_gross_exclusive

  [Supply Chain What-If]  --->  meal_pricing.py :: simulate_supply_disruption()
      ├── scenario == cost_shock  --->  Formula 4: supply_cost_shock_price
      └── scenario == outage      --->  Formula 5: supply_outage_rev_risk

================================================================================
2. COMPLETE VARIABLE CATALOG (BY EQUATION CONTEXT)
================================================================================

  A) derived_proportional  (Meal Pricing -> proportional item price derivation)
     • alacarte_price      (float) : Item extended à la carte price (unit * qty)
     • total_alacarte      (float) : Sum of à la carte prices of all items in meal
     • bundle_price        (float) : Target meal bundle price in market currency
     • qty                 (int)   : Quantity of this item in the meal package
     • tax_rate            (float) : Active market tax rate (e.g. 0.10 = 10%)
     • rounding_increment  (float) : Market rounding step (0.01 or 0.05)
     • item_count          (int)   : Number of component items in the meal

  B) tax_net_inclusive / tax_gross_exclusive  (Tax Split per item)
     • derived_price       (float) : Reconciled derived item price
     • tax_rate            (float) : Active market tax rate (decimal)
     • rounding_increment  (float) : Market rounding step

  C) supply_cost_shock_price  (Supply Disruption -> cost_shock recommended price)
     • bundle_price        (float) : Current meal bundle price
     • cost_delta          (float) : Incremental supplier cost per meal
     • tax_rate            (float) : Active market tax rate (decimal)
     • is_tax_inclusive    (0 / 1) : 1 = tax-inclusive (UK/ES/DE), 0 = exclusive (US)
     • rounding_increment  (float) : Market rounding step
     • net_price           (float) : Current net (ex-tax) meal revenue

  D) supply_outage_rev_risk  (Supply Disruption -> outage weekly revenue at risk)
     • weekly_units        (int)   : Estimated weekly unit volume for the meal
     • net_price           (float) : Current net (ex-tax) meal revenue
     • is_critical         (0 / 1) : 1 = blocks meal (potatoes), 0 = removable (tomato)
     • ingredient_cost     (float) : Cost of the missing ingredient in one meal
     • bundle_price        (float) : Current meal bundle price

  E) ALLOWED OPERATORS & SAFE FUNCTIONS (ALL EQUATIONS)
     • Operators : +  -  *  /  //  %  **  <  <=  >  >=  ==  !=  and  or  not
     • Condition : value_if_true if condition else value_if_false
     • Functions : min(), max(), abs(), round(x, n), round_inc(x, step), floor(), ceil()

================================================================================
3. WHERE TO ADD A BRAND-NEW EQUATION
================================================================================

  Step 1: Register key, expression, variables & sample_context in:
          formula_manager.py  ->  FACTORY_FORMULAS

  Step 2: Call self.formula_mgr.evaluate("your_new_key", { ... }) inside:
          meal_pricing.py     ->  decompose_meal() / _compute_tax_split() / simulate_supply_disruption()

  Result: The new equation automatically appears in this UI editor with
          dry-run testing, version history, and 1-click rollback!
"""
        sc = ttk.Scrollbar(inner, orient="vertical")
        txt = tk.Text(
            inner,
            wrap="none",
            font=FONTS["mono"],
            bg=COLORS["bg_subtle"],
            fg=COLORS["text_primary"],
            relief="flat",
            bd=0,
            padx=12,
            pady=10,
            yscrollcommand=sc.set,
        )
        sc.config(command=txt.yview)
        txt.insert("1.0", ref_text.strip())
        txt.configure(state="disabled")
        txt.pack(side="left", fill="both", expand=True)
        sc.pack(side="right", fill="y")

        ttk.Button(wrap, text="Close", style="Secondary.TButton", command=dlg.destroy).pack(side="right", pady=(10, 0))

    def _refresh_sources_table(self):
        for item in self.tv_sources.get_children():
            self.tv_sources.delete(item)
        for st in self.platform_registry.list_sources_status():
            detail = st.get("endpoint") or st.get("project_id") or st.get("file_path") or ""
            self.tv_sources.insert("", "end", iid=st["source_id"], text=st["display_name"], values=(st["mode"], detail))

    def _test_bigquery_source(self):
        res = self.platform_registry.execute_platform_tool(
            "query_data_source",
            {"source_id": "bigquery", "dataset": "meal_packages", "market_code": self.active_market},
        )
        self._switch_page("tools")
        self.set_output(f"=== BIGQUERY QUERY TEST ({self.active_market}) ===\n\n{res}")

    def _toggle_bridge_server(self):
        if self.bridge_server.is_running:
            self.bridge_server.stop()
            self.btn_bridge_toggle.config(text="▶ Start Local Bridge")
            self.lbl_bridge_status.config(text=f"Stopped  ·  Endpoint: {self.bridge_server.base_url}", fg=COLORS["text_secondary"])
        else:
            self._start_bridge_server(silent=False)

    def _start_bridge_server(self, silent=False):
        try:
            url = self.bridge_server.start()
            if hasattr(self, "btn_bridge_toggle"):
                self.btn_bridge_toggle.config(text="⏹ Stop Local Bridge")
            if hasattr(self, "lbl_bridge_status"):
                self.lbl_bridge_status.config(text=f"● Running at {url}  ·  OpenAPI: {url}/openapi.json", fg=COLORS["success_fg"])
            if not silent:
                messagebox.showinfo("Bridge Active", f"Local HTTP/OpenAPI Bridge running at:\n{url}")
        except Exception as e:
            if not silent:
                messagebox.showerror("Bridge Error", str(e))

    def _copy_openapi_url(self):
        url = f"{self.bridge_server.base_url}/openapi.json"
        self.root.clipboard_clear()
        self.root.clipboard_append(url)
        messagebox.showinfo("Copied", f"OpenAPI 3.0 URL copied:\n{url}")

    def _copy_excel_pq_snippet(self):
        url = f"{self.bridge_server.base_url}/api/meal/decompose?meal=Big%20Mac%20Meal&market={self.active_market}"
        snippet = (
            "let\n"
            f'    Source = Json.Document(Web.Contents("{url}")),\n'
            '    Items = Source[items],\n'
            '    ToTable = Table.FromList(Items, Splitter.SplitByNothing(), null, null, ExtraValues.Error),\n'
            '    Expanded = Table.ExpandRecordColumn(ToTable, "Column1", '
            '{"sku", "item_name", "role", "alacarte_price", "derived_price", "derived_price_net", "tax_amount", "discount_pct"})\n'
            "in\n"
            "    Expanded"
        )
        self.root.clipboard_clear()
        self.root.clipboard_append(snippet)
        messagebox.showinfo("Copied", "Excel Power Query (M) script copied to clipboard.")

    # -------------------------------------------------------------
    # Connection, Demo Mode & Direct Form Execution
    # -------------------------------------------------------------
    def set_status(self, text, fg=None, bg=None):
        def _st():
            self.lbl_status.config(
                text=text,
                fg=fg or COLORS["primary"],
                bg=bg or COLORS["primary_soft"],
            )
        self.root.after(0, _st)

    def set_output(self, text):
        def _set():
            self.out_text.configure(state="normal")
            self.out_text.delete("1.0", "end")
            self.out_text.insert("end", text)
            self.out_text.configure(state="disabled")
        self.root.after(0, _set)

    def _clear_output(self):
        self.set_output("")

    def _copy_output(self):
        content = self.out_text.get("1.0", "end-1c")
        if content:
            self.root.clipboard_clear()
            self.root.clipboard_append(content)

    def _toggle_ssl(self):
        self.cfg["verify_ssl"] = self.ssl_var.get()

    def _get_token_flow(self):
        tok = load_token(self.cfg)
        if not tok:
            resp = messagebox.askyesno("SAS Viya Login", "No SAS Viya token found.\nLog in via browser now? (Select 'No' to paste a token).")
            if resp:
                tok = login(self.cfg)
            else:
                user_token = simpledialog.askstring("Bearer Token", "Enter SAS Viya Bearer token:")
                if user_token and user_token.strip():
                    tok = user_token.strip()
                    save_token(tok)
        return tok

    def _force_relogin(self):
        try:
            clear_token()
            tok = login(self.cfg)
            if tok:
                self._load_tools_async()
        except Exception as e:
            messagebox.showerror("Login Error", str(e))

    def _edit_token(self):
        curr = load_token(self.cfg) or ""
        new_tok = simpledialog.askstring("Edit Token", "Bearer token:", initialvalue=curr)
        if new_tok is not None:
            if new_tok.strip():
                save_token(new_tok.strip())
                self._load_tools_async()
            else:
                clear_token()

    def _show_config_info(self):
        messagebox.showinfo("Configuration Path", f"Loaded from:\n{get_config_path()}")

    def _load_tools_async(self):
        self.is_demo_mode = False
        self.cfg["demo_mode"] = False
        self.set_status("● Connecting...", COLORS["primary"], COLORS["primary_soft"])

        def worker():
            try:
                url = self.cfg.get("mcp_server_url", "")
                if not url or "<<" in url:
                    raise ValueError("SAS Viya endpoint not configured yet")
                tok = load_token(self.cfg) or ""
                tools = run_async(list_tools, url, tok, self.cfg)
                self.remote_tools = tools or []
                self._merge_all_tools()
                self.root.after(0, self._render_tools_list)
                self.set_status(f"● Viya Live ({len(self.tools)} tools)", COLORS["success_fg"], COLORS["success_bg"])
            except Exception:
                self.remote_tools = []
                self._merge_all_tools()
                self.root.after(0, self._render_tools_list)
                self.set_status("● Local Ready", COLORS["primary"], COLORS["primary_soft"])

        threading.Thread(target=worker, daemon=True).start()

    def _load_demo_mode(self):
        self.is_demo_mode = True
        self.cfg["demo_mode"] = True
        self.remote_tools = get_demo_mcp_tools()
        self._merge_all_tools()
        self._render_tools_list()
        if hasattr(self, "_refresh_sources_table"):
            self._refresh_sources_table()
        self.set_status("● Demo Mode Active", COLORS["success_fg"], COLORS["success_bg"])
        self.btn_sidebar_demo.config(text="✓  Demo Mode Active", bg="#15803D")
        self._append_chat(
            None,
            "🍟 Demo Mode activated: McDonald's SAS Viya Analytics + BigQuery + Meal Pricing + Supply Disruption tools are all ready.",
            "system_msg",
        )

    def _render_tools_list(self):
        self._filter_tools()

    def _filter_tools(self):
        query = self.filter_var.get().strip().lower()
        for item in self.tv.get_children():
            self.tv.delete(item)
        for tool in self.tools:
            name = getattr(tool, "name", "")
            desc = getattr(tool, "description", "") or ""
            if not query or query in name.lower() or query in desc.lower():
                self.tv.insert("", "end", iid=name, text=name, values=(desc[:60],))

    def _on_tool_select(self):
        sel = self.tv.selection()
        if not sel:
            return
        tool = next((t for t in self.tools if t.name == sel[0]), None)
        if not tool:
            return
        self._selected_tool = tool
        self._build_form(tool)
        self.btn_run.configure(state="normal")
        self.set_output(f"Action: {tool.name}\n\n{getattr(tool, 'description', '') or ''}")

    def _build_form(self, tool):
        for w in self.form_inner.winfo_children():
            w.destroy()
        self._fields = []
        schema = getattr(tool, "inputSchema", {}) or {}
        props = schema.get("properties", {})
        req = schema.get("required", [])
        if not props:
            tk.Label(self.form_inner, text="No input parameters required.", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["small"]).pack(anchor="w", padx=6, pady=6)
            return

        grid = tk.Frame(self.form_inner, bg=COLORS["bg_card"])
        grid.pack(fill="x", expand=True)
        grid.columnconfigure(1, weight=1)

        for r, (name, prop) in enumerate(props.items()):
            is_req = name in req
            tk.Label(
                grid,
                text=f"{name} *" if is_req else name,
                bg=COLORS["bg_card"],
                fg=COLORS["text_primary"] if is_req else COLORS["text_secondary"],
                font=FONTS["small_bold"] if is_req else FONTS["small"],
            ).grid(row=r, column=0, sticky="nw", padx=(0, 12), pady=6)

            box = tk.Frame(grid, bg=COLORS["bg_card"])
            box.grid(row=r, column=1, sticky="ew", pady=6)
            ptype = prop.get("type", "string")

            if ptype == "boolean":
                var = tk.BooleanVar(value=bool(prop.get("default", False)))
                ttk.Checkbutton(box, text="Enabled", style="Card.TCheckbutton", variable=var).pack(anchor="w")
                self._fields.append((name, var, "bool"))
            elif ptype in ("object", "array"):
                t = tk.Text(box, height=3, font=FONTS["mono"], bg=COLORS["bg_subtle"], relief="flat", bd=1)
                t.pack(fill="x", expand=True)
                if prop.get("default") is not None:
                    t.insert("1.0", json.dumps(prop["default"], indent=2))
                self._fields.append((name, t, "json"))
            else:
                e = ttk.Entry(box)
                e.pack(fill="x", expand=True)
                if prop.get("default") is not None:
                    e.insert(0, str(prop["default"]))
                self._fields.append((name, e, ptype if ptype in ("integer", "number") else "string"))

            if prop.get("description"):
                tk.Label(box, text=prop["description"], bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["caption"], wraplength=480, justify="left").pack(anchor="w", pady=(2, 0))

    def _collect_args(self):
        args = {}
        for name, widget, kind in self._fields:
            if kind == "bool":
                args[name] = bool(widget.get())
            elif kind == "json":
                val = widget.get("1.0", "end-1c").strip()
                if val:
                    args[name] = json.loads(val)
            elif kind == "integer":
                val = widget.get().strip()
                if val:
                    args[name] = int(val)
            elif kind == "number":
                val = widget.get().strip()
                if val:
                    args[name] = float(val)
            else:
                val = widget.get().strip()
                if val:
                    args[name] = val
        return args

    def _run_tool(self):
        if not self._selected_tool:
            return
        try:
            args = self._collect_args()
        except Exception as e:
            messagebox.showwarning("Invalid Input", str(e))
            return

        tool_name = self._selected_tool.name
        self.btn_run.configure(state="disabled")
        self.progress.pack(side="left", padx=10)
        self.progress.start(10)
        self.set_output(f"Running '{tool_name}'...")

        def worker():
            try:
                if self.platform_registry.is_platform_tool(tool_name):
                    res = self.platform_registry.execute_platform_tool(tool_name, args)
                elif self.is_demo_mode:
                    res = execute_demo_tool(tool_name, args)
                else:
                    tok = self._get_token_flow()
                    res = run_async(call_tool, self.cfg.get("mcp_server_url", ""), tok, tool_name, args, self.cfg)
                self.set_output(extract_text(res))
            except Exception as e:
                self.set_output(f"Error executing '{tool_name}':\n{e}")
            finally:
                def done():
                    self.progress.stop()
                    self.progress.pack_forget()
                    self.btn_run.configure(state="normal")
                self.root.after(0, done)

        threading.Thread(target=worker, daemon=True).start()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
