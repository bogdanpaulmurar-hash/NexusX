# -*- coding: utf-8 -*-
"""Themes: Petrol (ULaE look, default) + Catppuccin Dark/Light (UCeX look)."""
from __future__ import annotations

from tkinter import ttk

THEMES = {
    "petrol": {
        "BG1": "#1c1f26", "BG2": "#22262f", "BG3": "#323745",
        "TEXT1": "#f1f4f8", "TEXT2": "#c9d3df", "TEXT3": "#8e9bb0",
        "ACCENT": "#00a3be", "ACCENT2": "#006487", "GREEN": "#4ade80", "RED": "#f87171",
        "YELLOW": "#fbbf24", "PURPLE": "#c4b5fd", "TEAL": "#2dd4bf", "PINK": "#f9a8d4",
        "SEP": "#3a4050", "ORANGE": "#fb923c", "ROW_ALT": "#262b35",
    },
    "dark": {
        "BG1": "#1e1e2e", "BG2": "#181825", "BG3": "#313244",
        "TEXT1": "#cdd6f4", "TEXT2": "#bac2de", "TEXT3": "#6c7086",
        "ACCENT": "#89b4fa", "ACCENT2": "#5b7ec9", "GREEN": "#a6e3a1", "RED": "#f38ba8",
        "YELLOW": "#f9e2af", "PURPLE": "#cba6f7", "TEAL": "#94e2d5", "PINK": "#f5c2e7",
        "SEP": "#45475a", "ORANGE": "#fab387", "ROW_ALT": "#1f1f30",
    },
    "light": {
        "BG1": "#eff1f5", "BG2": "#e6e9ef", "BG3": "#dce0e8",
        "TEXT1": "#4c4f69", "TEXT2": "#5c5f77", "TEXT3": "#8c8fa1",
        "ACCENT": "#1e66f5", "ACCENT2": "#006487", "GREEN": "#40a02b", "RED": "#d20f39",
        "YELLOW": "#df8e1d", "PURPLE": "#8839ef", "TEAL": "#179299", "PINK": "#ea76cb",
        "SEP": "#ccd0da", "ORANGE": "#fe640b", "ROW_ALT": "#eef0f4",
    },
}
THEME_LABELS = {"petrol": "🟦 Petrol", "dark": "🌙 Dark (Catppuccin)", "light": "☀️ Light (Catppuccin)"}

STATUS_TAG_COLORS = {  # foreground per status group for treeviews
    "ok": "GREEN", "broken": "RED", "auth": "ORANGE", "download": "TEAL", "warn": "YELLOW", "pending": "TEXT3",
}


def apply_styles(root, T) -> None:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    # clam draws light 3-D bevels by default: make every border follow the theme
    style.configure(".", background=T["BG2"], foreground=T["TEXT1"], bordercolor=T["SEP"],
                    lightcolor=T["BG2"], darkcolor=T["BG2"], troughcolor=T["BG2"], focuscolor=T["ACCENT"])
    style.configure("TNotebook", background=T["BG1"], borderwidth=0, tabmargins=[2, 6, 2, 0],
                    lightcolor=T["BG1"], darkcolor=T["BG1"])
    style.configure("TNotebook.Tab", background=T["BG1"], foreground=T["TEXT3"], padding=[11, 8], borderwidth=0,
                    bordercolor=T["BG1"], lightcolor=T["BG1"], darkcolor=T["BG1"], font=("Segoe UI", 9, "bold"))
    style.map("TNotebook.Tab",
              background=[("selected", T["ACCENT"]), ("active", T["BG3"])],
              foreground=[("selected", "#ffffff"), ("active", T["TEXT1"])],
              lightcolor=[("selected", T["ACCENT"])], darkcolor=[("selected", T["ACCENT"])],
              padding=[("selected", [11, 8])], expand=[("selected", [0, 0, 0, 0])])
    for bar in ("TProgressbar", "Horizontal.TProgressbar"):
        style.configure(bar, troughcolor=T["BG3"], background=T["ACCENT"], bordercolor=T["BG3"],
                        lightcolor=T["ACCENT"], darkcolor=T["ACCENT"], thickness=6)
    style.configure("Treeview", background=T["BG2"], foreground=T["TEXT1"], fieldbackground=T["BG2"],
                    rowheight=26, font=("Segoe UI", 9), borderwidth=0)
    style.configure("Treeview.Heading", background=T["BG3"], foreground=T["TEXT2"], padding=[6, 5],
                    font=("Segoe UI", 9, "bold"), relief="flat", bordercolor=T["SEP"],
                    lightcolor=T["BG3"], darkcolor=T["BG3"])
    style.map("Treeview.Heading", background=[("active", T["SEP"])])
    style.map("Treeview", background=[("selected", T["ACCENT2"])], foreground=[("selected", "#ffffff")])
    for bar in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
        style.configure(bar, background=T["BG3"], troughcolor=T["BG2"], arrowcolor=T["TEXT3"], relief="flat",
                        bordercolor=T["BG2"], lightcolor=T["BG3"], darkcolor=T["BG3"], gripcount=0)
        style.map(bar, background=[("active", T["SEP"])])
    style.configure("TCombobox", fieldbackground=T["BG3"], background=T["BG3"], foreground=T["TEXT1"],
                    arrowcolor=T["TEXT2"], lightcolor=T["BG3"], darkcolor=T["BG3"],
                    selectbackground=T["BG3"], selectforeground=T["TEXT1"])
    # without this, read-only boxes keep clam's light background (unreadable on dark themes)
    style.map("TCombobox", fieldbackground=[("readonly", T["BG3"])], foreground=[("readonly", T["TEXT1"])],
              selectbackground=[("readonly", T["BG3"])], selectforeground=[("readonly", T["TEXT1"])])
    # classic tk widgets: no light outline around them, accent outline on the focused field
    for cls in ("Button", "Checkbutton", "Radiobutton"):
        root.option_add(f"*{cls}.highlightThickness", 0)
    for cls in ("Entry", "Spinbox"):
        root.option_add(f"*{cls}.highlightThickness", 1)
        root.option_add(f"*{cls}.highlightBackground", T["SEP"])
        root.option_add(f"*{cls}.highlightColor", T["ACCENT"])
        root.option_add(f"*{cls}.borderWidth", 2)
    root.option_add("*TCombobox*Listbox.background", T["BG3"])
    root.option_add("*TCombobox*Listbox.foreground", T["TEXT1"])
