"""
Modern Flat Design System for SAS Agent Desktop UI.

Provides a clean, calm, executive-friendly visual theme (inspired by modern SaaS
analytics dashboards) using native Tkinter/ttk with zero external GUI dependencies.
"""

import tkinter as tk
from tkinter import ttk

# Calm, high-legibility light palette + deep slate sidebar
COLORS = {
    "bg_canvas": "#F4F6F9",       # Soft cool gray page background
    "bg_card": "#FFFFFF",         # Crisp white card surface
    "bg_subtle": "#F8FAFC",       # Subtle surface / zebra stripe / table header
    "border": "#E2E8F0",          # Soft 1px hairline border
    "border_strong": "#CBD5E1",

    "sidebar_bg": "#0F172A",      # Deep slate navy sidebar
    "sidebar_hover": "#1E293B",   # Sidebar item hover
    "sidebar_active": "#1E293B",  # Active nav pill
    "sidebar_text": "#CBD5E1",    # Muted light text
    "sidebar_text_active": "#FFFFFF",
    "sidebar_muted": "#64748B",

    "primary": "#2563EB",         # Refined enterprise blue
    "primary_hover": "#1D4ED8",
    "primary_soft": "#EFF6FF",
    "primary_border": "#BFDBFE",

    "text_primary": "#0F172A",    # Crisp near-black
    "text_secondary": "#475569",  # Calm slate body
    "text_muted": "#94A3B8",      # Subtle captions

    "success_bg": "#DCFCE7",
    "success_fg": "#15803D",
    "warn_bg": "#FEF3C7",
    "warn_fg": "#B45309",
    "danger_bg": "#FEE2E2",
    "danger_fg": "#B91C1C",
    "purple_bg": "#F3E8FF",
    "purple_fg": "#7E22CE",
}

FONTS = {
    "page_title": ("Segoe UI", 15, "bold"),
    "page_subtitle": ("Segoe UI", 9),
    "section_title": ("Segoe UI", 10, "bold"),
    "body": ("Segoe UI", 10),
    "body_bold": ("Segoe UI", 10, "bold"),
    "small": ("Segoe UI", 9),
    "small_bold": ("Segoe UI", 9, "bold"),
    "caption": ("Segoe UI", 8),
    "kpi_value": ("Segoe UI", 15, "bold"),
    "kpi_label": ("Segoe UI", 8, "bold"),
    "mono": ("Consolas", 9),
    "nav": ("Segoe UI", 10),
    "nav_bold": ("Segoe UI", 10, "bold"),
}


def apply_modern_theme(root: tk.Tk) -> ttk.Style:
    """Configure ttk styles on top of 'clam' for a crisp, flat modern look."""
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    root.configure(bg=COLORS["bg_canvas"])

    # Global defaults
    style.configure(".", font=FONTS["body"], background=COLORS["bg_canvas"], foreground=COLORS["text_primary"])
    style.configure("TFrame", background=COLORS["bg_canvas"])
    style.configure("Card.TFrame", background=COLORS["bg_card"])
    style.configure("Subtle.TFrame", background=COLORS["bg_subtle"])
    style.configure("Header.TFrame", background=COLORS["bg_card"])

    # Labels
    style.configure("TLabel", background=COLORS["bg_canvas"], foreground=COLORS["text_primary"], font=FONTS["body"])
    style.configure("Card.TLabel", background=COLORS["bg_card"], foreground=COLORS["text_primary"], font=FONTS["body"])
    style.configure("CardMuted.TLabel", background=COLORS["bg_card"], foreground=COLORS["text_secondary"], font=FONTS["small"])
    style.configure("CardTitle.TLabel", background=COLORS["bg_card"], foreground=COLORS["text_primary"], font=FONTS["section_title"])
    style.configure("PageTitle.TLabel", background=COLORS["bg_card"], foreground=COLORS["text_primary"], font=FONTS["page_title"])
    style.configure("PageSub.TLabel", background=COLORS["bg_card"], foreground=COLORS["text_secondary"], font=FONTS["page_subtitle"])
    style.configure("Muted.TLabel", background=COLORS["bg_canvas"], foreground=COLORS["text_secondary"], font=FONTS["small"])

    # Buttons — Primary (Blue)
    style.configure(
        "Primary.TButton",
        background=COLORS["primary"],
        foreground="#FFFFFF",
        font=FONTS["small_bold"],
        borderwidth=0,
        focusthickness=0,
        padding=(14, 7),
    )
    style.map(
        "Primary.TButton",
        background=[("active", COLORS["primary_hover"]), ("disabled", "#93C5FD")],
        foreground=[("disabled", "#FFFFFF")],
    )

    # Buttons — Secondary (Clean Neutral Pill)
    style.configure(
        "Secondary.TButton",
        background="#F1F5F9",
        foreground=COLORS["text_primary"],
        font=FONTS["small_bold"],
        borderwidth=1,
        bordercolor=COLORS["border"],
        focusthickness=0,
        padding=(12, 6),
    )
    style.map(
        "Secondary.TButton",
        background=[("active", "#E2E8F0")],
    )

    # Buttons — Subtle Chip (for starter prompts)
    style.configure(
        "Chip.TButton",
        background=COLORS["primary_soft"],
        foreground=COLORS["primary"],
        font=FONTS["small"],
        borderwidth=1,
        bordercolor=COLORS["primary_border"],
        focusthickness=0,
        padding=(10, 5),
    )
    style.map(
        "Chip.TButton",
        background=[("active", "#DBEAFE")],
    )

    # Buttons — Danger / Warning subtle
    style.configure(
        "Warn.TButton",
        background=COLORS["warn_bg"],
        foreground=COLORS["warn_fg"],
        font=FONTS["small_bold"],
        borderwidth=0,
        focusthickness=0,
        padding=(12, 6),
    )
    style.map("Warn.TButton", background=[("active", "#FDE68A")])

    # Default TButton mapped to Secondary look
    style.configure(
        "TButton",
        background="#F1F5F9",
        foreground=COLORS["text_primary"],
        font=FONTS["small"],
        borderwidth=1,
        bordercolor=COLORS["border"],
        padding=(10, 5),
    )
    style.map("TButton", background=[("active", "#E2E8F0")])

    # Inputs
    style.configure(
        "TEntry",
        fieldbackground="#FFFFFF",
        foreground=COLORS["text_primary"],
        bordercolor=COLORS["border_strong"],
        lightcolor=COLORS["border_strong"],
        darkcolor=COLORS["border_strong"],
        padding=(8, 5),
    )
    style.configure(
        "TCombobox",
        fieldbackground="#FFFFFF",
        background="#FFFFFF",
        foreground=COLORS["text_primary"],
        bordercolor=COLORS["border_strong"],
        arrowcolor=COLORS["text_secondary"],
        padding=(6, 5),
    )
    style.map("TCombobox", fieldbackground=[("readonly", "#FFFFFF")])

    # Checkbutton
    style.configure("Card.TCheckbutton", background=COLORS["bg_card"], foreground=COLORS["text_primary"], font=FONTS["small"])
    style.configure("TCheckbutton", background=COLORS["bg_canvas"], foreground=COLORS["text_primary"], font=FONTS["small"])

    # Clean Notebook (used only inside Settings sub-views)
    style.configure("TNotebook", background=COLORS["bg_canvas"], borderwidth=0)
    style.configure(
        "TNotebook.Tab",
        background="#E2E8F0",
        foreground=COLORS["text_secondary"],
        font=FONTS["small_bold"],
        padding=(14, 7),
        borderwidth=0,
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", COLORS["bg_card"])],
        foreground=[("selected", COLORS["primary"])],
    )

    # Modern Treeview (spacious rows, flat header, no clunky borders)
    style.configure(
        "Treeview",
        background="#FFFFFF",
        fieldbackground="#FFFFFF",
        foreground=COLORS["text_primary"],
        rowheight=30,
        borderwidth=0,
        font=FONTS["small"],
    )
    style.configure(
        "Treeview.Heading",
        background=COLORS["bg_subtle"],
        foreground=COLORS["text_secondary"],
        font=FONTS["small_bold"],
        relief="flat",
        padding=(8, 7),
        borderwidth=0,
    )
    style.map(
        "Treeview",
        background=[("selected", "#DBEAFE")],
        foreground=[("selected", COLORS["text_primary"])],
    )
    style.map("Treeview.Heading", background=[("active", "#F1F5F9")])

    # Progressbar
    style.configure(
        "Modern.Horizontal.TProgressbar",
        troughcolor="#E2E8F0",
        background=COLORS["primary"],
        borderwidth=0,
        thickness=4,
    )

    # Scrollbar
    style.configure(
        "Vertical.TScrollbar",
        background="#CBD5E1",
        troughcolor="#F8FAFC",
        borderwidth=0,
        arrowsize=10,
    )
    return style


def create_card(parent, padding=14, title=None, subtitle=None):
    """
    Create a crisp white card with a subtle 1px border.
    Returns (outer_frame, inner_body_frame).
    """
    outer = tk.Frame(
        parent,
        bg=COLORS["bg_card"],
        highlightbackground=COLORS["border"],
        highlightthickness=1,
        bd=0,
    )
    inner = tk.Frame(outer, bg=COLORS["bg_card"], padx=padding, pady=padding)
    inner.pack(fill="both", expand=True)

    if title:
        hdr = tk.Frame(inner, bg=COLORS["bg_card"])
        hdr.pack(fill="x", pady=(0, 8))
        tk.Label(hdr, text=title, bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["section_title"]).pack(anchor="w")
        if subtitle:
            tk.Label(hdr, text=subtitle, bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["caption"]).pack(anchor="w", pady=(1, 0))

    return outer, inner


class KPICard(tk.Frame):
    """Compact executive KPI metric card."""

    def __init__(self, parent, label: str, value: str = "—", subtext: str = "", accent: str = COLORS["primary"]):
        super().__init__(
            parent,
            bg=COLORS["bg_card"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            bd=0,
        )
        # Thin top accent bar
        tk.Frame(self, bg=accent, height=3).pack(fill="x", side="top")

        body = tk.Frame(self, bg=COLORS["bg_card"], padx=14, pady=10)
        body.pack(fill="both", expand=True)

        self.lbl_title = tk.Label(body, text=label.upper(), bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["kpi_label"])
        self.lbl_title.pack(anchor="w")

        self.lbl_value = tk.Label(body, text=value, bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["kpi_value"])
        self.lbl_value.pack(anchor="w", pady=(2, 0))

        self.lbl_sub = tk.Label(body, text=subtext, bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["caption"])
        self.lbl_sub.pack(anchor="w", pady=(2, 0))

    def set(self, value: str, subtext: str = "", value_color: str = None):
        self.lbl_value.config(text=value)
        if value_color:
            self.lbl_value.config(fg=value_color)
        self.lbl_sub.config(text=subtext)


class SidebarNavItem(tk.Frame):
    """Clean clickable sidebar navigation button with active indicator bar."""

    def __init__(self, parent, icon: str, label: str, command):
        super().__init__(parent, bg=COLORS["sidebar_bg"], cursor="hand2")
        self._command = command
        self._active = False

        self.indicator = tk.Frame(self, bg=COLORS["sidebar_bg"], width=4)
        self.indicator.pack(side="left", fill="y", pady=4)

        self.content = tk.Frame(self, bg=COLORS["sidebar_bg"], padx=12, pady=10)
        self.content.pack(side="left", fill="both", expand=True)

        self.lbl = tk.Label(
            self.content,
            text=f"{icon}   {label}",
            bg=COLORS["sidebar_bg"],
            fg=COLORS["sidebar_text"],
            font=FONTS["nav"],
            anchor="w",
        )
        self.lbl.pack(fill="x")

        for w in (self, self.indicator, self.content, self.lbl):
            w.bind("<Button-1>", lambda _: self._command())
            w.bind("<Enter>", lambda _: self._on_hover(True))
            w.bind("<Leave>", lambda _: self._on_hover(False))

    def _on_hover(self, entering: bool):
        if self._active:
            return
        bg = COLORS["sidebar_hover"] if entering else COLORS["sidebar_bg"]
        fg = "#FFFFFF" if entering else COLORS["sidebar_text"]
        self.configure(bg=bg)
        self.content.configure(bg=bg)
        self.lbl.configure(bg=bg, fg=fg)
        self.indicator.configure(bg=bg)

    def set_active(self, active: bool):
        self._active = active
        bg = COLORS["sidebar_active"] if active else COLORS["sidebar_bg"]
        fg = COLORS["sidebar_text_active"] if active else COLORS["sidebar_text"]
        font = FONTS["nav_bold"] if active else FONTS["nav"]
        ind = COLORS["primary"] if active else COLORS["sidebar_bg"]
        self.configure(bg=bg)
        self.content.configure(bg=bg)
        self.lbl.configure(bg=bg, fg=fg, font=font)
        self.indicator.configure(bg=ind)
