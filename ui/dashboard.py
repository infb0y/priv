"""Dashboard panel — system info cards, black & white design."""

import os
import platform
import subprocess
import threading

import customtkinter as ctk
import psutil

from modules.hardware import SystemSnapshot
from ui.widgets import C

# ── Monochrome palette (black & white) ───────────────────────────────────────
_D = {
    "bg":      "#0a0a0a",
    "card":    "#111111",
    "card2":   "#0e0e0e",
    "border":  "#1e1e1e",
    "divider": "#181818",
    "header":  "#f0f0f0",
    "text":    "#d0d0d0",
    "sub":     "#505050",
    "bar_bg":  "#1a1a1a",
    "bar_fg":  "#ffffff",
    "scroll":  "#1e1e1e",
}


def _wmic_get(path: str, fields: str) -> dict:
    try:
        r = subprocess.run(
            ["wmic", "path", path, "get", fields, "/value"],
            capture_output=True, text=True, timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        out = {}
        for line in r.stdout.splitlines():
            if "=" in line:
                k, _, v = line.strip().partition("=")
                if v.strip():
                    out[k.strip()] = v.strip()
        return out
    except Exception:
        return {}


# ── Reusable info card ────────────────────────────────────────────────────────

class _InfoCard(ctk.CTkFrame):
    """Card with icon + title header and label/value rows."""

    def __init__(self, master, icon: str, title: str, **kwargs):
        super().__init__(
            master,
            fg_color=_D["card"],
            corner_radius=12,
            border_width=1,
            border_color=_D["border"],
            **kwargs,
        )

        # Header
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=16, pady=(14, 10))

        ctk.CTkLabel(
            hdr, text=icon,
            font=ctk.CTkFont("Segoe UI", 15),
            text_color=_D["header"],
        ).pack(side="left")
        ctk.CTkLabel(
            hdr, text="  " + title.upper(),
            font=ctk.CTkFont("Segoe UI", 11, "bold"),
            text_color=_D["header"],
        ).pack(side="left")

        ctk.CTkFrame(self, height=1, fg_color=_D["divider"]).pack(fill="x")

        self._body = ctk.CTkFrame(self, fg_color="transparent")
        self._body.pack(fill="both", expand=True, padx=16, pady=(10, 14))

    def row(self, label: str, value: str = "—") -> ctk.CTkLabel:
        """Add a label: value row. Returns value label for later updates."""
        f = ctk.CTkFrame(self._body, fg_color="transparent")
        f.pack(fill="x", pady=2)
        ctk.CTkLabel(
            f, text=label,
            font=ctk.CTkFont("Segoe UI", 10),
            text_color=_D["sub"],
            width=126, anchor="w",
        ).pack(side="left")
        val = ctk.CTkLabel(
            f, text=value,
            font=ctk.CTkFont("Segoe UI", 10, "bold"),
            text_color=_D["text"],
            anchor="w",
        )
        val.pack(side="left", fill="x", expand=True)
        return val

    def bar(self, pct: float = 0.0) -> ctk.CTkProgressBar:
        """Add a white progress bar. Returns bar for updates."""
        b = ctk.CTkProgressBar(
            self._body,
            height=4,
            progress_color=_D["bar_fg"],
            fg_color=_D["bar_bg"],
            corner_radius=2,
        )
        b.set(max(0.0, min(1.0, pct / 100)))
        b.pack(fill="x", pady=(4, 6))
        return b

    def spacer(self):
        ctk.CTkFrame(self._body, height=1, fg_color=_D["divider"]).pack(fill="x", pady=6)


# ── Dashboard panel ───────────────────────────────────────────────────────────

class DashboardPanel(ctk.CTkScrollableFrame):

    def __init__(self, master, **kwargs):
        super().__init__(
            master,
            fg_color=_D["bg"],
            scrollbar_button_color=_D["scroll"],
            **kwargs,
        )
        self._disk_rows: dict[str, ctk.CTkLabel] = {}
        self._core_bars: list[ctk.CTkProgressBar] = []
        self._core_lbls: list[ctk.CTkLabel] = []

        # Cache de valores — evita redesenhar widgets que não mudaram
        self._cache: dict = {}

        self._build()
        self._load_static()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _build(self):
        ctk.CTkLabel(
            self, text="INFORMAÇÕES DO SISTEMA",
            font=ctk.CTkFont("Segoe UI", 14, "bold"),
            text_color=_D["header"],
        ).pack(anchor="w", padx=20, pady=(20, 14))

        grid = ctk.CTkFrame(self, fg_color="transparent")
        grid.pack(fill="x", padx=20)
        grid.columnconfigure((0, 1), weight=1, uniform="col")

        # ── Row 0: OS + Motherboard ──────────────────────────────────────
        os_card = _InfoCard(grid, "💻", "Sistema Operacional")
        os_card.grid(row=0, column=0, padx=6, pady=6, sticky="nsew")
        self._os_name    = os_card.row("Sistema")
        self._os_arch    = os_card.row("Arquitetura")
        self._os_build   = os_card.row("Build")
        self._os_user    = os_card.row("Usuário")
        self._os_machine = os_card.row("Máquina")

        mobo_card = _InfoCard(grid, "🖥", "Placa-Mãe")
        mobo_card.grid(row=0, column=1, padx=6, pady=6, sticky="nsew")
        self._mobo_brand  = mobo_card.row("Fabricante")
        self._mobo_model  = mobo_card.row("Modelo")
        self._mobo_serial = mobo_card.row("Serial")
        self._bios_ver    = mobo_card.row("BIOS Versão")
        self._bios_date   = mobo_card.row("BIOS Data")

        # ── Row 1: CPU + GPU ─────────────────────────────────────────────
        cpu_card = _InfoCard(grid, "⚡", "Processador")
        cpu_card.grid(row=1, column=0, padx=6, pady=6, sticky="nsew")
        self._cpu_name  = cpu_card.row("Modelo")
        self._cpu_cores = cpu_card.row("Núcleos")
        self._cpu_bar   = cpu_card.bar()
        self._cpu_usage = cpu_card.row("Uso")
        self._cpu_freq  = cpu_card.row("Frequência")
        self._cpu_temp  = cpu_card.row("Temperatura")

        gpu_card = _InfoCard(grid, "🎮", "Gráfico de Vídeo")
        gpu_card.grid(row=1, column=1, padx=6, pady=6, sticky="nsew")
        self._gpu_name  = gpu_card.row("Modelo")
        self._gpu_bar   = gpu_card.bar()
        self._gpu_usage = gpu_card.row("Uso")
        self._gpu_vram  = gpu_card.row("VRAM")
        self._gpu_temp  = gpu_card.row("Temperatura")

        # ── Row 2: RAM + Discos ──────────────────────────────────────────
        ram_card = _InfoCard(grid, "💾", "Memória RAM")
        ram_card.grid(row=2, column=0, padx=6, pady=6, sticky="nsew")
        self._ram_total = ram_card.row("Total")
        self._ram_bar   = ram_card.bar()
        self._ram_used  = ram_card.row("Usada")
        self._ram_free  = ram_card.row("Disponível")
        self._ram_pct   = ram_card.row("Uso %")

        self._disk_card = _InfoCard(grid, "💿", "Discos")
        self._disk_card.grid(row=2, column=1, padx=6, pady=6, sticky="nsew")
        # Disk rows populated dynamically in _load_static

        # ── Row 3: CPU cores (full width) ────────────────────────────────
        self._core_card = _InfoCard(self, "🔲", "Núcleos CPU")
        self._core_card.pack(fill="x", padx=26, pady=(2, 20))
        self._core_grid = ctk.CTkFrame(self._core_card._body, fg_color="transparent")
        self._core_grid.pack(fill="x")

    # ------------------------------------------------------------------
    # Static info — loaded once in background
    # ------------------------------------------------------------------

    def _load_static(self):
        def _work():
            sys_name  = platform.system() + " " + platform.release()
            sys_arch  = platform.architecture()[0]
            sys_build = platform.version()[:22]
            try:
                username = os.getlogin()
            except Exception:
                username = os.environ.get("USERNAME", "—")
            machine = platform.node()

            mobo = _wmic_get("Win32_BaseBoard", "Manufacturer,Product,SerialNumber")
            bios = _wmic_get("Win32_BIOS", "SMBIOSBIOSVersion,ReleaseDate")

            mobo_brand  = mobo.get("Manufacturer", "—")
            mobo_model  = mobo.get("Product", "—")
            mobo_serial = mobo.get("SerialNumber", "—")
            bios_ver    = bios.get("SMBIOSBIOSVersion", "—")
            raw_date    = bios.get("ReleaseDate", "")
            bios_date   = (
                f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
                if len(raw_date) >= 8 else "—"
            )

            disk_data: dict[str, str] = {}
            try:
                for p in psutil.disk_partitions():
                    if "cdrom" in p.opts or not p.fstype:
                        continue
                    try:
                        u = psutil.disk_usage(p.mountpoint)
                        letter = p.mountpoint[:2]
                        used   = u.used  / (1024 ** 3)
                        total  = u.total / (1024 ** 3)
                        free   = u.free  / (1024 ** 3)
                        disk_data[letter] = (
                            f"{used:.1f} / {total:.1f} GB  "
                            f"({free:.1f} GB livre)  —  {u.percent:.0f}%"
                        )
                    except Exception:
                        pass
            except Exception:
                pass

            def _apply():
                self._os_name.configure(text=sys_name)
                self._os_arch.configure(text=sys_arch)
                self._os_build.configure(text=sys_build)
                self._os_user.configure(text=username)
                self._os_machine.configure(text=machine)

                self._mobo_brand.configure(text=mobo_brand[:26])
                self._mobo_model.configure(text=mobo_model[:26])
                self._mobo_serial.configure(text=mobo_serial[:22])
                self._bios_ver.configure(text=bios_ver[:22])
                self._bios_date.configure(text=bios_date)

                for letter, val in disk_data.items():
                    lbl = self._disk_card.row(letter)
                    lbl.configure(text=val)
                    self._disk_rows[letter] = lbl

            self.after(0, _apply)

        threading.Thread(target=_work, daemon=True).start()

    # ------------------------------------------------------------------
    # Live refresh — called every 1 s from hardware monitor
    # ------------------------------------------------------------------

    def _set(self, key: str, widget, text: str, threshold: float = 0):
        """Atualiza widget só se o valor mudou — reduz redesenhos desnecessários."""
        if threshold:
            try:
                old = float(self._cache.get(key, ""))
                new = float(text.replace("%","").replace("GHz","").replace("GB","")
                            .replace("°C","").replace("N/A","0").strip().split()[0])
                if abs(new - old) < threshold:
                    return
                self._cache[key] = str(new)
            except Exception:
                pass
        elif self._cache.get(key) == text:
            return
        else:
            self._cache[key] = text
        widget.configure(text=text)

    def _set_bar(self, key: str, bar, val: float):
        rounded = round(val, 2)
        if self._cache.get(key) == rounded:
            return
        self._cache[key] = rounded
        bar.set(max(0.0, min(1.0, rounded)))

    def refresh(self, snap: SystemSnapshot):
        cpu = snap.cpu
        gpu = snap.gpu
        ram = snap.ram

        # ── CPU ──────────────────────────────────────────────────────────
        if cpu.name:
            self._set("cpu_name", self._cpu_name, cpu.name[:30])
        self._set("cpu_cores", self._cpu_cores,
                  f"{cpu.core_count}C / {cpu.thread_count}T")
        self._set_bar("cpu_bar", self._cpu_bar, cpu.usage / 100)
        self._set("cpu_usage", self._cpu_usage, f"{cpu.usage:.1f}%", threshold=0.4)
        self._set("cpu_freq",  self._cpu_freq,
                  f"{cpu.frequency:.2f} GHz" if cpu.frequency else "—", threshold=0.05)
        self._set("cpu_temp",  self._cpu_temp,
                  f"{cpu.temperature:.0f} °C" if cpu.temperature else "N/A", threshold=1)

        # ── GPU ──────────────────────────────────────────────────────────
        if gpu.name and gpu.name != "N/A":
            self._set("gpu_name", self._gpu_name, gpu.name[:30])
        self._set_bar("gpu_bar", self._gpu_bar, gpu.usage / 100)
        self._set("gpu_usage", self._gpu_usage, f"{gpu.usage:.1f}%", threshold=0.4)
        self._set("gpu_vram",  self._gpu_vram,
                  f"{gpu.memory_used:.1f} / {gpu.memory_total:.1f} GB"
                  if gpu.memory_total else "—", threshold=0.05)
        self._set("gpu_temp",  self._gpu_temp,
                  f"{gpu.temperature:.0f} °C" if gpu.temperature else "N/A", threshold=1)

        # ── RAM ──────────────────────────────────────────────────────────
        self._set("ram_total", self._ram_total, f"{ram.total:.1f} GB")
        self._set_bar("ram_bar", self._ram_bar, ram.percent / 100)
        self._set("ram_used",  self._ram_used,  f"{ram.used:.1f} GB",      threshold=0.05)
        self._set("ram_free",  self._ram_free,  f"{ram.available:.1f} GB", threshold=0.05)
        self._set("ram_pct",   self._ram_pct,   f"{ram.percent:.1f}%",     threshold=0.4)

        # ── Core bars ────────────────────────────────────────────────────
        cores = cpu.core_usages or []
        if cores:
            self._ensure_core_bars(len(cores))
            for i, (bar, lbl, val) in enumerate(
                    zip(self._core_bars, self._core_lbls, cores)):
                self._set_bar(f"core_{i}", bar, val / 100)
                self._set(f"core_lbl_{i}", lbl, f"{val:.0f}%", threshold=1)

    def _ensure_core_bars(self, count: int):
        if len(self._core_bars) == count:
            return
        for w in self._core_grid.winfo_children():
            w.destroy()
        self._core_bars.clear()
        self._core_lbls.clear()

        cols = 4
        for i in range(count):
            r, c = divmod(i, cols)
            cell = ctk.CTkFrame(self._core_grid, fg_color="transparent")
            cell.grid(row=r, column=c, padx=10, pady=6, sticky="ew")
            self._core_grid.columnconfigure(c, weight=1)

            top = ctk.CTkFrame(cell, fg_color="transparent")
            top.pack(fill="x")
            ctk.CTkLabel(
                top, text=f"C{i}",
                font=ctk.CTkFont("Segoe UI", 9),
                text_color=_D["sub"], width=26, anchor="w",
            ).pack(side="left")
            lbl = ctk.CTkLabel(
                top, text="0%",
                font=ctk.CTkFont("Segoe UI", 9, "bold"),
                text_color=_D["text"], anchor="e",
            )
            lbl.pack(side="right")

            b = ctk.CTkProgressBar(
                cell, height=4,
                progress_color=_D["bar_fg"],
                fg_color=_D["bar_bg"],
                corner_radius=2,
            )
            b.set(0)
            b.pack(fill="x", pady=(3, 0))
            self._core_bars.append(b)
            self._core_lbls.append(lbl)
