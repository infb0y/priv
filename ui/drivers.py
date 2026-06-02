"""Driver Management panel — GPU info, driver version, update links."""
import os
import platform
import subprocess
import threading
import webbrowser

import customtkinter as ctk

from ui.widgets import APP_VERSION, C, SectionHeader, StatCard


_DRIVER_LINKS = {
    "nvidia": {
        "label": "NVIDIA GeForce Drivers",
        "url":   "https://www.nvidia.com/drivers",
        "color": C["green"],
    },
    "amd": {
        "label": "AMD Adrenalin Software",
        "url":   "https://www.amd.com/pt/support",
        "color": C["red"],
    },
    "intel": {
        "label": "Intel Arc & Iris Drivers",
        "url":   "https://www.intel.com/content/www/us/en/download-center/home.html",
        "color": C["blue"],
    },
}


class DriversPanel(ctk.CTkScrollableFrame):

    def __init__(self, master, monitor=None, **kwargs):
        super().__init__(master, fg_color=C["bg"],
                         scrollbar_button_color=C["surface"], **kwargs)
        self._monitor = monitor
        self._vendor_key = "nvidia"
        self._build()
        self._load_info()

    # ------------------------------------------------------------------

    def _build(self):
        SectionHeader(self, "INFORMAÇÕES DE HARDWARE").pack(anchor="w", padx=20, pady=(20, 10))

        # Stat cards
        cards = ctk.CTkFrame(self, fg_color="transparent")
        cards.pack(fill="x", padx=20, pady=(0, 16))
        cards.columnconfigure(list(range(4)), weight=1, uniform="dc")

        self._sc_gpu   = StatCard(cards, "GPU Detectada",    color=C["accent"])
        self._sc_gpu.grid(row=0, column=0, padx=5, pady=5, sticky="nsew")

        self._sc_drv   = StatCard(cards, "Versão do App",    color=C["text"])
        self._sc_drv.grid(row=0, column=1, padx=5, pady=5, sticky="nsew")

        self._sc_dx    = StatCard(cards, "DirectX",          color=C["blue"])
        self._sc_dx.grid(row=0, column=2, padx=5, pady=5, sticky="nsew")

        self._sc_win   = StatCard(cards, "Windows",          color=C["subtext"])
        self._sc_win.grid(row=0, column=3, padx=5, pady=5, sticky="nsew")

        # ── Driver update ──────────────────────────────────────────────
        SectionHeader(self, "ATUALIZAÇÃO DE DRIVERS").pack(anchor="w", padx=20, pady=(4, 8))

        self._drv_frame = ctk.CTkFrame(self, fg_color=C["card"], corner_radius=14)
        self._drv_frame.pack(fill="x", padx=20, pady=(0, 16))

        self._vendor_lbl = ctk.CTkLabel(
            self._drv_frame,
            text="Detectando GPU...",
            font=ctk.CTkFont("Segoe UI", 14, "bold"),
            text_color=C["text"],
        )
        self._vendor_lbl.pack(anchor="w", padx=16, pady=(14, 4))

        self._drv_desc = ctk.CTkLabel(
            self._drv_frame,
            text="",
            font=ctk.CTkFont("Segoe UI", 11),
            text_color=C["subtext"],
            wraplength=680,
            justify="left",
        )
        self._drv_desc.pack(anchor="w", padx=16)

        btn_row = ctk.CTkFrame(self._drv_frame, fg_color="transparent")
        btn_row.pack(anchor="w", padx=16, pady=12)

        self._drv_btn = ctk.CTkButton(
            btn_row,
            text="Abrir site de drivers",
            width=200, height=40,
            fg_color="#000000", hover_color="#1a1a1a",
            text_color="#ffffff",
            font=ctk.CTkFont("Segoe UI", 12, "bold"),
            command=self._open_driver_site,
        )
        self._drv_btn.pack(side="left", padx=(0, 8))

        self._ddp_btn = ctk.CTkButton(
            btn_row,
            text="Verificar via Windows Update",
            width=220, height=40,
            fg_color="transparent",
            border_width=1, border_color=C["border"],
            hover_color=C["surface2"],
            text_color=C["text"],
            font=ctk.CTkFont("Segoe UI", 11),
            command=self._open_windows_update,
        )
        self._ddp_btn.pack(side="left")

        # ── NVIDIA / AMD native panel ──────────────────────────────────
        SectionHeader(self, "PAINÉIS NATIVOS").pack(anchor="w", padx=20, pady=(4, 8))

        self._native_frame = ctk.CTkFrame(self, fg_color=C["card"], corner_radius=14)
        self._native_frame.pack(fill="x", padx=20, pady=(0, 16))

        self._native_desc = ctk.CTkLabel(
            self._native_frame,
            text="Detectando GPU...",
            font=ctk.CTkFont("Segoe UI", 11),
            text_color=C["subtext"],
            wraplength=700, justify="left",
        )
        self._native_desc.pack(anchor="w", padx=16, pady=(12, 8))

        self._native_btns = ctk.CTkFrame(self._native_frame, fg_color="transparent")
        self._native_btns.pack(anchor="w", padx=16, pady=(0, 14))


    # ------------------------------------------------------------------
    # Data loading
    # ------------------------------------------------------------------

    def _load_info(self):
        def _work():
            gpu_name = "N/A"
            drv_ver  = "N/A"
            vendor   = "unknown"
            dx_ver   = self._get_directx()
            win_ver  = platform.version()

            if self._monitor:
                snap = self._monitor.get_snapshot()
                gpu_name = snap.gpu.name
                drv_ver  = snap.gpu.driver_version
                vendor   = snap.gpu.vendor

            def _apply():
                self._sc_gpu.set(gpu_name[:22] if len(gpu_name) > 22 else gpu_name)
                self._sc_drv.set(APP_VERSION)
                self._sc_dx.set(dx_ver)
                self._sc_win.set(win_ver[:16])
                self._update_vendor_ui(vendor, gpu_name, drv_ver)

            self.after(0, _apply)

        threading.Thread(target=_work, daemon=True).start()

    def _get_directx(self) -> str:
        try:
            import winreg
            path = r"SOFTWARE\Microsoft\DirectX"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
                ver, _ = winreg.QueryValueEx(key, "Version")
                return ver
        except Exception:
            return "N/A"

    _NATIVE_PANELS = {
        "nvidia":  [
            ("NVIDIA GeForce Experience", "nvgamestream", C["green"]),
            ("NVIDIA Control Panel",      "nvcplui",      C["green"]),
        ],
        "amd":     [
            ("AMD Software: Adrenalin",   "radeoncontrolcenter", C["red"]),
        ],
        "intel":   [
            ("Intel Arc Control",         "arccontrol",   C["blue"]),
        ],
        "unknown": [
            ("NVIDIA GeForce Experience", "nvgamestream", C["green"]),
            ("NVIDIA Control Panel",      "nvcplui",      C["green"]),
            ("AMD Software: Adrenalin",   "radeoncontrolcenter", C["red"]),
            ("Intel Arc Control",         "arccontrol",   C["blue"]),
        ],
    }

    def _update_vendor_ui(self, vendor: str, gpu_name: str, drv_ver: str):
        info = _DRIVER_LINKS.get(vendor, _DRIVER_LINKS["nvidia"])
        self._vendor_lbl.configure(
            text=f"{gpu_name} — Driver {drv_ver}",
            text_color=info["color"],
        )
        self._drv_desc.configure(
            text=f"Para melhores resultados em jogos, mantenha os drivers sempre atualizados.\n"
                 f"Clique em 'Abrir site de drivers' para baixar a versão mais recente do {info['label']}."
        )
        self._drv_btn.configure(
            text=f"Baixar drivers — {info['label']}",
        )
        self._vendor_key = vendor

        # Populate native panels based on detected vendor
        for w in self._native_btns.winfo_children():
            w.destroy()
        panels = self._NATIVE_PANELS.get(vendor, self._NATIVE_PANELS["unknown"])
        desc = f"Painel(s) detectado(s) para {gpu_name}:"
        self._native_desc.configure(text=desc)
        for label, exe, color in panels:
            ctk.CTkButton(
                self._native_btns, text=label,
                width=200, height=36,
                fg_color=C["surface"], hover_color=color,
                font=ctk.CTkFont("Segoe UI", 11),
                command=lambda e=exe: self._launch(e),
            ).pack(side="left", padx=4)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _open_driver_site(self):
        url = _DRIVER_LINKS.get(self._vendor_key, _DRIVER_LINKS["nvidia"])["url"]
        self._open_url(url)

    def _open_windows_update(self):
        os.startfile("ms-settings:windowsupdate")

    def _open_url(self, url: str):
        webbrowser.open(url)

    def _launch(self, exe: str):
        try:
            subprocess.Popen(
                [exe + ".exe"],
                creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
            )
        except Exception:
            pass

    # Called when monitor updates
    def refresh_from_monitor(self, monitor):
        self._monitor = monitor
        self._load_info()
