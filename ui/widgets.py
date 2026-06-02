"""Shared UI widgets: GaugeWidget, MiniGraph, StatCard."""
import math
import tkinter as tk
from collections import deque
from typing import Deque

import customtkinter as ctk

APP_VERSION = "1.0.0"

# ─── Color Palette ────────────────────────────────────────────────────────────
C = {
    "bg":       "#080808",
    "card":     "#111111",
    "card2":    "#0d0d0d",
    "sidebar":  "#0a0a0a",
    "border":   "#1e1e1e",
    "accent":   "#ffffff",
    "blue":     "#c8c8c8",
    "green":    "#a0a0a0",
    "yellow":   "#787878",
    "red":      "#e8e8e8",
    "text":     "#ebebeb",
    "subtext":  "#9a9a9a",
    "surface":  "#1e1e1e",
    "surface2": "#2a2a2a",
}


def _pct_color(pct: float, base: str) -> str:
    """Return red/yellow/green based on percentage."""
    if pct >= 90:
        return C["red"]
    if pct >= 70:
        return C["yellow"]
    return base


# ─── Gauge ────────────────────────────────────────────────────────────────────

class GaugeWidget(ctk.CTkFrame):
    """Circular arc gauge for a single metric (0-100%)."""

    SIZE = 160
    TRACK_WIDTH = 14
    MARGIN = 18

    def __init__(self, master, title: str, unit: str = "",
                 color: str = C["blue"], **kwargs):
        super().__init__(master, fg_color=C["card"], corner_radius=16, **kwargs)
        self._color = color
        self._unit = unit
        self._pct = 0.0

        ctk.CTkLabel(
            self, text=title.upper(),
            font=ctk.CTkFont("Segoe UI", 11, "bold"),
            text_color=C["subtext"],
        ).pack(pady=(14, 0))

        self._canvas = tk.Canvas(
            self, width=self.SIZE, height=self.SIZE,
            bg=C["card"], highlightthickness=0,
        )
        self._canvas.pack(pady=2)

        self._val_lbl = ctk.CTkLabel(
            self, text="0%",
            font=ctk.CTkFont("Segoe UI", 26, "bold"),
            text_color=C["text"],
        )
        self._val_lbl.pack()

        self._info_lbl = ctk.CTkLabel(
            self, text="—",
            font=ctk.CTkFont("Segoe UI", 11),
            text_color=C["subtext"],
        )
        self._info_lbl.pack(pady=(2, 14))

        self._render(0)

    def _render(self, pct: float):
        c = self._canvas
        c.delete("all")
        s = self.SIZE
        m = self.MARGIN
        w = self.TRACK_WIDTH
        cx, cy = s // 2, s // 2

        # Background track
        c.create_arc(m, m, s - m, s - m,
                     start=225, extent=-270,
                     style="arc", outline=C["surface"], width=w)

        # Value arc
        if pct > 0:
            color = _pct_color(pct, self._color)
            c.create_arc(m, m, s - m, s - m,
                         start=225, extent=-270 * (pct / 100),
                         style="arc", outline=color, width=w)

        # Center text
        c.create_text(cx, cy - 6, text=f"{pct:.0f}%",
                      fill=C["text"], font=("Segoe UI", 18, "bold"))
        if self._unit:
            c.create_text(cx, cy + 16, text=self._unit,
                          fill=C["subtext"], font=("Segoe UI", 9))

    def update(self, pct: float, info: str = ""):
        pct = max(0.0, min(100.0, pct))
        self._pct = pct
        self._render(pct)
        self._val_lbl.configure(text=f"{pct:.0f}%")
        if info:
            self._info_lbl.configure(text=info)


# ─── Mini line graph ──────────────────────────────────────────────────────────

class MiniGraph(ctk.CTkFrame):
    """Scrolling line graph for the last N seconds of a metric."""

    W, H = 260, 80
    MAX_PTS = 60

    def __init__(self, master, title: str, color: str = C["blue"],
                 unit: str = "%", **kwargs):
        super().__init__(master, fg_color=C["card2"], corner_radius=10, **kwargs)
        self._color = color
        self._unit = unit
        self._data: Deque[float] = deque([0.0] * self.MAX_PTS, maxlen=self.MAX_PTS)

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(10, 2))
        ctk.CTkLabel(top, text=title, font=ctk.CTkFont("Segoe UI", 11, "bold"),
                     text_color=C["subtext"]).pack(side="left")
        self._cur_lbl = ctk.CTkLabel(top, text="0" + unit,
                                     font=ctk.CTkFont("Segoe UI", 11, "bold"),
                                     text_color=color)
        self._cur_lbl.pack(side="right")

        self._canvas = tk.Canvas(self, width=self.W, height=self.H,
                                 bg=C["card2"], highlightthickness=0)
        self._canvas.pack(padx=10, pady=(0, 10))
        self._render_graph()

    def push(self, value: float):
        self._data.append(value)
        self._cur_lbl.configure(text=f"{value:.1f}{self._unit}")
        self._render_graph()

    def _render_graph(self):
        c = self._canvas
        c.delete("all")
        pts = list(self._data)
        if not pts:
            return
        mx = max(max(pts), 1)
        w, h = self.W, self.H
        pad = 4

        # Grid lines
        for frac in (0.25, 0.5, 0.75):
            y = h - pad - frac * (h - 2 * pad)
            c.create_line(0, y, w, y, fill=C["surface"], width=1)

        # Line path
        coords = []
        n = len(pts)
        for i, v in enumerate(pts):
            x = pad + i * (w - 2 * pad) / max(n - 1, 1)
            y = h - pad - (v / mx) * (h - 2 * pad)
            coords.extend([x, y])

        if len(coords) >= 4:
            c.create_line(*coords, fill=self._color, width=2,
                          smooth=True, joinstyle="round")

        # Fill under curve
        fill_coords = [pad, h - pad] + coords + [coords[-2], h - pad]
        if len(fill_coords) >= 6:
            c.create_polygon(*fill_coords, fill=self._color,
                             stipple="gray25", outline="")


# ─── Stat card ────────────────────────────────────────────────────────────────

class StatCard(ctk.CTkFrame):
    """Small card showing a label + value + optional unit."""

    def __init__(self, master, label: str, color: str = C["text"], **kwargs):
        super().__init__(master, fg_color=C["surface"], corner_radius=10, **kwargs)
        ctk.CTkLabel(self, text=label,
                     font=ctk.CTkFont("Segoe UI", 10),
                     text_color=C["subtext"]).pack(pady=(10, 2))
        self._lbl = ctk.CTkLabel(self, text="—",
                                 font=ctk.CTkFont("Segoe UI", 16, "bold"),
                                 text_color=color)
        self._lbl.pack(pady=(0, 10))

    def set(self, value: str):
        self._lbl.configure(text=value)


# ─── Section header ───────────────────────────────────────────────────────────

class SectionHeader(ctk.CTkLabel):
    def __init__(self, master, text: str, **kwargs):
        super().__init__(
            master, text=text,
            font=ctk.CTkFont("Segoe UI", 13, "bold"),
            text_color=C["text"],
            **kwargs,
        )


# ─── Toggle row ───────────────────────────────────────────────────────────────

class ToggleRow(ctk.CTkFrame):
    """Label + description on left, CTkSwitch on right."""

    def __init__(self, master, label: str, description: str = "",
                 command=None, **kwargs):
        super().__init__(master, fg_color=C["card2"], corner_radius=10, **kwargs)

        left = ctk.CTkFrame(self, fg_color="transparent")
        left.pack(side="left", fill="both", expand=True, padx=14, pady=12)

        ctk.CTkLabel(left, text=label,
                     font=ctk.CTkFont("Segoe UI", 13, "bold"),
                     text_color=C["text"], anchor="w").pack(fill="x")
        if description:
            ctk.CTkLabel(left, text=description,
                         font=ctk.CTkFont("Segoe UI", 10),
                         text_color=C["subtext"], anchor="w").pack(fill="x")

        self.switch = ctk.CTkSwitch(
            self, text="", command=command,
            progress_color=C["accent"],
            button_color=C["text"],
        )
        self.switch.pack(side="right", padx=14)

    def get(self) -> bool:
        return self.switch.get() == 1

    def set(self, value: bool):
        if value:
            self.switch.select()
        else:
            self.switch.deselect()
