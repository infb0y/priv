"""Main application window with sidebar navigation."""
import sys
import threading
from pathlib import Path

import customtkinter as ctk


def _asset(filename: str) -> Path:
    """Resolve caminho de asset: dentro do exe (MEIPASS) ou pasta do projeto."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base = Path(__file__).parent.parent
    return base / "assets" / filename


class _CloseDialog(ctk.CTkToplevel):
    """Diálogo customizado perguntando o que fazer ao fechar."""

    def __init__(self, master, on_minimize, on_close):
        super().__init__(master)
        self._on_minimize = on_minimize
        self._on_close    = on_close

        self.title("")
        self.resizable(False, False)
        self.configure(fg_color="#111111")
        self.grab_set()
        self.attributes("-topmost", True)

        # Centralizar sobre a janela principal
        self.update_idletasks()
        w, h = 360, 180
        px = master.winfo_x() + (master.winfo_width()  - w) // 2
        py = master.winfo_y() + (master.winfo_height() - h) // 2
        self.geometry(f"{w}x{h}+{px}+{py}")

        ctk.CTkLabel(
            self, text="O que deseja fazer?",
            font=ctk.CTkFont("Segoe UI", 15, "bold"),
            text_color="#ebebeb",
        ).pack(pady=(28, 6))

        ctk.CTkLabel(
            self, text="Escolha uma opção abaixo",
            font=ctk.CTkFont("Segoe UI", 11),
            text_color="#9a9a9a",
        ).pack()

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(pady=24)

        ctk.CTkButton(
            btn_row, text="  Minimizar na bandeja",
            width=155, height=40,
            fg_color="#1e1e1e", hover_color="#2a2a2a",
            text_color="#ebebeb",
            font=ctk.CTkFont("Segoe UI", 12),
            command=self._minimize,
        ).pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            btn_row, text="  Fechar",
            width=120, height=40,
            fg_color="#000000", hover_color="#1a1a1a",
            text_color="#ffffff",
            font=ctk.CTkFont("Segoe UI", 12, "bold"),
            command=self._close,
        ).pack(side="left")

    def _minimize(self):
        self.destroy()
        self._on_minimize()

    def _close(self):
        self.destroy()
        self._on_close()

from modules.hardware import HardwareMonitor, SystemSnapshot
from ui.widgets import APP_VERSION, C
from ui.dashboard import DashboardPanel
from ui.booster import BoosterPanel
from ui.power import PowerPanel
from ui.drivers import DriversPanel
from ui.fps import FpsPanel


_NAV_ITEMS = [
    ("dashboard", "📊  Dashboard",           "Monitoramento em tempo real"),
    ("booster",   "⚡  Game Booster",         "Otimizar processos e RAM"),
    ("power",     "🔋  Energia & Resfriamento","Plano de energia e otimizações"),
    ("drivers",   "🎮  Drivers & GPU",         "Gerenciar drivers de vídeo"),
    ("fps",       "🎯  Rastreio de FPS",       "Monitor de FPS em tempo real"),
]


class GamingPanel(ctk.CTk):

    def __init__(self, start_hidden: bool = False):
        super().__init__()
        # Hide immediately before any rendering if login is required.
        # This avoids the window flashing and the broken minimize-state bug
        # that happens when withdraw() is called after the window is shown.
        if start_hidden:
            self.withdraw()

        self._active_page = ""
        self._nav_btns: dict[str, ctk.CTkButton] = {}
        self._panels: dict[str, ctk.CTkFrame] = {}
        self._monitor: HardwareMonitor | None = None
        self._content: ctk.CTkFrame | None = None
        self._tray_icon = None
        self._pending_snap = None   # descarta snapshots intermediários

        self._configure_window()
        self._build_ui()
        self._start_monitor()
        self._navigate("dashboard")

    # ------------------------------------------------------------------
    # Window setup
    # ------------------------------------------------------------------

    def _load_logo(self, parent):
        try:
            from PIL import Image
            img_path = _asset("logo.png")
            if img_path.exists():
                pil = Image.open(img_path).resize((36, 36), Image.LANCZOS)
                self._logo_img = ctk.CTkImage(pil, size=(36, 36))
                ctk.CTkLabel(parent, image=self._logo_img, text="").pack(side="left")
                return
        except Exception:
            pass
        ctk.CTkLabel(parent, text="⚡",
                     font=ctk.CTkFont("Segoe UI", 32),
                     text_color=C["accent"]).pack(side="left")

    def _configure_window(self):
        self.title("Keef Perfect")
        self.minsize(900, 600)
        self.configure(fg_color=C["bg"])
        try:
            self.iconbitmap(default="")
        except Exception:
            pass
        # Abre maximizado e mantém o tamanho ao restaurar
        self.state("zoomed")

    # ------------------------------------------------------------------
    # UI build
    # ------------------------------------------------------------------

    def _build_ui(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_content_area()

    def _build_sidebar(self):
        sidebar = ctk.CTkFrame(self, width=230, fg_color=C["sidebar"],
                               corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)

        # Logo / title
        logo_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        logo_frame.pack(fill="x", padx=16, pady=(24, 8))

        self._load_logo(logo_frame)
        ctk.CTkLabel(
            logo_frame, text="Keef",
            font=ctk.CTkFont("Segoe UI", 18, "bold"),
            text_color=C["text"],
            justify="left",
        ).pack(side="left", padx=8)

        ctk.CTkFrame(sidebar, height=1, fg_color=C["border"]).pack(
            fill="x", padx=16, pady=8
        )

        # Status pill
        self._status_frame = ctk.CTkFrame(sidebar, fg_color=C["surface"],
                                          corner_radius=8)
        self._status_frame.pack(fill="x", padx=14, pady=(0, 12))

        name_row = ctk.CTkFrame(self._status_frame, fg_color="transparent")
        name_row.pack(fill="x", padx=10, pady=(8, 2))
        self._status_dot = ctk.CTkLabel(
            name_row, text="●",
            font=ctk.CTkFont("Segoe UI", 9),
            text_color=C["subtext"],
        )
        self._status_dot.pack(side="left")
        self._status_lbl = ctk.CTkLabel(
            name_row, text="Aguardando licença",
            font=ctk.CTkFont("Segoe UI", 10, "bold"),
            text_color=C["subtext"],
        )
        self._status_lbl.pack(side="left", padx=(4, 0))

        self._status_gen = ctk.CTkLabel(
            self._status_frame, text="",
            font=ctk.CTkFont("Segoe UI", 9),
            text_color=C["subtext"], anchor="w",
        )
        self._status_gen.pack(fill="x", padx=12, pady=(0, 2))

        self._status_exp = ctk.CTkLabel(
            self._status_frame, text="",
            font=ctk.CTkFont("Segoe UI", 9),
            text_color=C["subtext"], anchor="w",
        )
        self._status_exp.pack(fill="x", padx=12, pady=(0, 8))

        # Nav buttons
        for key, label, tooltip in _NAV_ITEMS:
            btn = ctk.CTkButton(
                sidebar,
                text=label,
                height=44,
                anchor="w",
                font=ctk.CTkFont("Segoe UI", 12),
                fg_color="transparent",
                text_color=C["subtext"],
                hover_color=C["surface"],
                corner_radius=8,
                command=lambda k=key: self._navigate(k),
            )
            btn.pack(fill="x", padx=10, pady=2)
            self._nav_btns[key] = btn

        # Spacer
        ctk.CTkFrame(sidebar, fg_color="transparent").pack(fill="both", expand=True)

        # Bottom info
        ctk.CTkFrame(sidebar, height=1, fg_color=C["border"]).pack(
            fill="x", padx=16, pady=4
        )

        # Live CPU/RAM mini stats
        self._mini_cpu = ctk.CTkLabel(
            sidebar, text="CPU: —",
            font=ctk.CTkFont("Segoe UI", 10),
            text_color=C["subtext"],
        )
        self._mini_cpu.pack(anchor="w", padx=18, pady=(4, 0))

        self._mini_ram = ctk.CTkLabel(
            sidebar, text="RAM: —",
            font=ctk.CTkFont("Segoe UI", 10),
            text_color=C["subtext"],
        )
        self._mini_ram.pack(anchor="w", padx=18, pady=(0, 4))

        self._mini_gpu = ctk.CTkLabel(
            sidebar, text="GPU: —",
            font=ctk.CTkFont("Segoe UI", 10),
            text_color=C["subtext"],
        )
        self._mini_gpu.pack(anchor="w", padx=18, pady=(0, 12))

        ctk.CTkLabel(
            sidebar,
            text=f"v{APP_VERSION}",
            font=ctk.CTkFont("Segoe UI", 9),
            text_color=C["subtext"],
        ).pack(pady=(0, 12))

    def _build_content_area(self):
        content = ctk.CTkFrame(self, fg_color=C["bg"], corner_radius=0)
        content.grid(row=0, column=1, sticky="nsew")
        content.grid_rowconfigure(0, weight=1)
        content.grid_columnconfigure(0, weight=1)
        self._content = content

    # ------------------------------------------------------------------
    # Navigation — panels are created lazily on first visit
    # ------------------------------------------------------------------

    def _create_panel(self, key: str) -> ctk.CTkFrame:
        if key == "dashboard":
            return DashboardPanel(self._content)
        if key == "booster":
            return BoosterPanel(self._content)
        if key == "power":
            return PowerPanel(self._content)
        if key == "drivers":
            return DriversPanel(self._content, monitor=self._monitor)
        if key == "fps":
            return FpsPanel(self._content)
        raise KeyError(key)

    def _navigate(self, key: str):
        if key == self._active_page:
            return

        # Create on first visit
        if key not in self._panels:
            panel = self._create_panel(key)
            panel.grid(row=0, column=0, sticky="nsew")
            self._panels[key] = panel

        # Hide all, show selected
        for panel in self._panels.values():
            panel.grid_remove()
        self._panels[key].grid()
        self._active_page = key

        # Update nav button styles
        for k, btn in self._nav_btns.items():
            if k == key:
                btn.configure(fg_color=C["surface2"], text_color=C["text"])
            else:
                btn.configure(fg_color="transparent", text_color=C["subtext"])

    # ------------------------------------------------------------------
    # Hardware monitor
    # ------------------------------------------------------------------

    def _start_monitor(self):
        self._monitor = HardwareMonitor()
        self._monitor.add_callback(self._on_snapshot)
        self._monitor.start(interval=1.5)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _on_snapshot(self, snap: SystemSnapshot):
        # Substitui snapshot pendente em vez de empilhar chamadas after()
        self._pending_snap = snap
        if not getattr(self, "_snap_scheduled", False):
            self._snap_scheduled = True
            self.after(0, self._flush_snapshot)

    def _flush_snapshot(self):
        self._snap_scheduled = False
        snap = self._pending_snap
        if snap:
            self._apply_snapshot(snap)

    def _apply_snapshot(self, snap: SystemSnapshot):
        if self._active_page == "dashboard" and "dashboard" in self._panels:
            try:
                self._panels["dashboard"].refresh(snap)
            except Exception:
                pass

        try:
            self._mini_cpu.configure(
                text=f"CPU: {snap.cpu.usage:.0f}%  {snap.cpu.frequency:.1f} GHz"
            )
            self._mini_ram.configure(
                text=f"RAM: {snap.ram.percent:.0f}%  {snap.ram.used:.1f} GB"
            )
            self._mini_gpu.configure(
                text=f"GPU: {snap.gpu.usage:.0f}%  {snap.gpu.temperature:.0f}°C"
            )
        except Exception:
            pass

    def set_client_info(self, client_name: str, activated_at: str, expires_at: str):
        """Called after successful login to display client info in sidebar."""
        try:
            gen_txt  = f"Gerado:  {activated_at[:10]}" if activated_at else ""
            exp_txt  = f"Vence:   {expires_at[:10]}"   if expires_at  else "Vence:   Vitalícia"
            self._status_lbl.configure(text=client_name, text_color=C["text"])
            self._status_dot.configure(text_color=C["accent"])
            self._status_gen.configure(text=gen_txt)
            self._status_exp.configure(text=exp_txt)
        except Exception:
            pass

    def _on_close(self):
        _CloseDialog(self, on_minimize=self._minimize_to_tray,
                     on_close=self._force_close)

    def _force_close(self):
        try:
            from modules import system_control as sc
            if sc.is_boost_active():
                sc.boost_stop()
        except Exception:
            pass
        try:
            self._monitor.stop()
        except Exception:
            pass
        if self._tray_icon:
            try:
                self._tray_icon.stop()
            except Exception:
                pass
        self.destroy()

    def _minimize_to_tray(self):
        self.withdraw()
        if not self._tray_icon:
            self._start_tray()

    def _start_tray(self):
        try:
            import pystray
            from PIL import Image as PilImage

            icon_path = _asset("logo.png")
            if icon_path.exists():
                img = PilImage.open(icon_path).convert("RGBA").resize((64, 64))
            else:
                img = PilImage.new("RGBA", (64, 64), (20, 20, 20, 255))

            menu = pystray.Menu(
                pystray.MenuItem("Abrir Keef", self._restore_from_tray, default=True),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Fechar",
                                 lambda icon, item: self.after(0, self._tray_close)),
            )
            self._tray_icon = pystray.Icon("Keef", img, "Keef Perfect", menu)
            threading.Thread(target=self._tray_icon.run, daemon=True).start()
        except Exception:
            self.deiconify()

    def _restore_from_tray(self, icon=None, item=None):
        self.after(0, self._do_restore)

    def _do_restore(self):
        self.deiconify()
        self.lift()
        self.focus_force()

    def _tray_close(self):
        if self._tray_icon:
            try:
                self._tray_icon.stop()
            except Exception:
                pass
            self._tray_icon = None
        self._force_close()
