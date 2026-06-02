"""Painel de Rastreio de FPS — monitoramento de desempenho em jogos."""
import collections
import csv
import ctypes
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path

import customtkinter as ctk
import psutil

from modules import settings
from ui.widgets import C, SectionHeader, StatCard


# ── PresentMon — FPS exato via ETW (funciona em fullscreen exclusivo) ─────────

def _asset_path(name: str) -> Path:
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base = Path(__file__).parent.parent
    return base / "assets" / name


class PresentMonTracker:
    """
    Usa PresentMon para capturar FPS real via ETW.
    Funciona para fullscreen exclusivo, windowed e borderless.
    Cada linha CSV = 1 frame com msBetweenPresents (frame time real).
    """

    _EXE  = "PresentMon.exe"
    _DL   = ("https://github.com/GameTechDev/PresentMon/releases/download"
              "/v1.10.0/PresentMon-1.10.0-x64.exe")
    _SESSION = "KeefPerfectFPS"

    def __init__(self):
        self._proc:     subprocess.Popen | None = None
        self._fps:      float = 0.0
        self._running:  bool  = False
        self._lock = threading.Lock()
        self._path = _asset_path(self._EXE)

    # ── disponibilidade ────────────────────────────────────────────────────

    def available(self) -> bool:
        return self._path.exists() and self._path.stat().st_size > 100_000

    def download(self, on_progress=None) -> bool:
        """Baixa PresentMon.exe do GitHub (~380 KB)."""
        try:
            import requests
            r = requests.get(self._DL, stream=True, timeout=60)
            r.raise_for_status()
            self._path.parent.mkdir(parents=True, exist_ok=True)
            total = int(r.headers.get("content-length", 0))
            done  = 0
            with open(self._path, "wb") as f:
                for chunk in r.iter_content(65536):
                    f.write(chunk)
                    done += len(chunk)
                    if on_progress and total:
                        on_progress(done / total)
            return self._path.stat().st_size > 100_000
        except Exception:
            return False

    # ── controle ──────────────────────────────────────────────────────────

    def start(self, process_name: str):
        """Inicia PresentMon capturando o processo indicado."""
        self.stop()
        if not self.available():
            return
        self._running = True
        self._fps = 0.0
        threading.Thread(
            target=self._worker, args=(process_name,), daemon=True
        ).start()

    def stop(self):
        self._running = False
        if self._proc:
            try:
                self._proc.terminate()
            except Exception:
                pass
            self._proc = None

    def get_fps(self) -> float:
        with self._lock:
            return self._fps

    # ── worker ────────────────────────────────────────────────────────────

    def _worker(self, process_name: str):
        cmd = [
            str(self._path),
            "-process_name",      process_name,
            "-output_stdout",
            "-stop_existing_session",
            "-session_name",      self._SESSION,
            "-no_top",
        ]
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except Exception:
            return

        # Sliding window de 1 segundo de frame times para calcular FPS médio
        frame_times: collections.deque = collections.deque(maxlen=500)
        last_update = time.perf_counter()

        try:
            reader = csv.DictReader(self._proc.stdout)
            for row in reader:
                if not self._running:
                    break
                try:
                    ms_str = (row.get("msBetweenPresents")
                              or row.get("FrameTime")
                              or row.get("ms_between_presents", ""))
                    ms = float(ms_str)
                    if 0 < ms < 1000:          # ignora frames impossíveis
                        frame_times.append(ms)
                except Exception:
                    continue

                # Atualiza FPS a cada 200 ms
                now = time.perf_counter()
                if now - last_update >= 0.2 and frame_times:
                    avg_ms = sum(frame_times) / len(frame_times)
                    with self._lock:
                        self._fps = 1000.0 / avg_ms
                    last_update = now
        except Exception:
            pass
        finally:
            self.stop()

# ── GPU Engine FPS via win32pdh (fullscreen exclusivo) ───────────────────────

try:
    import win32pdh
    _PDH_OK = True
except ImportError:
    _PDH_OK = False


def _get_monitor_hz() -> int:
    try:
        import win32api
        dm = win32api.EnumDisplaySettings(None, -1)
        return int(dm.DisplayFrequency)
    except Exception:
        return 60


def _find_gpu_3d_instance(pid: int) -> str | None:
    """Encontra a instância GPU Engine 3D para um PID específico."""
    if not _PDH_OK:
        return None
    try:
        _, instances = win32pdh.EnumObjectItems(
            None, None, "GPU Engine", win32pdh.PERF_DETAIL_WIZARD)
        for inst in instances:
            if f"pid_{pid}_" in inst and "engtype_3D" in inst:
                return inst
    except Exception:
        pass
    return None


class _GpuCounter:
    """
    Conta mudanças no GPU Engine Running Time para estimar FPS.
    Cada mudança no contador = um novo frame submetido à GPU.
    Funciona para fullscreen exclusivo (onde DWM retorna 0).
    """

    def __init__(self, pid: int):
        self.pid = pid
        self._query = None
        self._counter = None
        self._ok = False
        if not _PDH_OK:
            return
        try:
            inst = _find_gpu_3d_instance(pid)
            if not inst:
                return
            self._query = win32pdh.OpenQuery()
            path = win32pdh.MakeCounterPath(
                (None, "GPU Engine", inst, None, -1, "Running Time"))
            self._counter = win32pdh.AddCounter(self._query, path)
            win32pdh.CollectQueryData(self._query)
            self._ok = True
        except Exception:
            pass

    def read_utilization(self) -> float | None:
        """Retorna % de utilização 3D da GPU para o processo."""
        if not _PDH_OK:
            return None
        try:
            # Abre query de utilização separada
            q = win32pdh.OpenQuery()
            inst = _find_gpu_3d_instance(self.pid)
            if not inst:
                win32pdh.CloseQuery(q)
                return None
            path = win32pdh.MakeCounterPath(
                (None, "GPU Engine", inst, None, -1, "Utilization Percentage"))
            ctr = win32pdh.AddCounter(q, path)
            win32pdh.CollectQueryData(q)
            time.sleep(1.0)
            win32pdh.CollectQueryData(q)
            _, val = win32pdh.GetFormattedCounterValue(q, win32pdh.PDH_FMT_DOUBLE)
            win32pdh.CloseQuery(q)
            return float(val)
        except Exception:
            return None

    def close(self):
        if self._query:
            try:
                win32pdh.CloseQuery(self._query)
            except Exception:
                pass
        self._ok = False


# ── Detecção de jogos instalados ──────────────────────────────────────────────

_LOCAL = os.environ.get("LOCALAPPDATA", "C:\\Users\\Default\\AppData\\Local")
_PROG  = os.environ.get("PROGRAMFILES",  "C:\\Program Files")
_PROG86= os.environ.get("PROGRAMFILES(X86)", "C:\\Program Files (x86)")
_APPDATA = os.environ.get("APPDATA", "")

# (Label, exe_name, lista de pastas onde pode estar)
_KNOWN_GAMES: list[tuple[str, str, list[str]]] = [
    ("Valorant",          "VALORANT-Win64-Shipping.exe", [
        r"C:\Riot Games\VALORANT\live\ShooterGame\Binaries\Win64",
    ]),
    ("Riot Client",       "RiotClientServices.exe", [
        r"C:\Riot Games\Riot Client",
    ]),
    ("League of Legends", "League of Legends.exe", [
        r"C:\Riot Games\League of Legends\Game",
    ]),
    ("FiveM",             "FiveM.exe", [
        rf"{_LOCAL}\FiveM",
        r"C:\FiveM",
        r"D:\FiveM",
    ]),
    ("GTA V",             "GTA5.exe", [
        rf"{_PROG}\Rockstar Games\Grand Theft Auto V",
        rf"{_PROG86}\Steam\steamapps\common\Grand Theft Auto V",
        r"D:\SteamLibrary\steamapps\common\Grand Theft Auto V",
        r"C:\Games\Grand Theft Auto V",
    ]),
    ("CS2",               "cs2.exe", [
        rf"{_PROG86}\Steam\steamapps\common\Counter-Strike Global Offensive\game\bin\win64",
        r"D:\SteamLibrary\steamapps\common\Counter-Strike Global Offensive\game\bin\win64",
    ]),
    ("Fortnite",          "FortniteClient-Win64-Shipping.exe", [
        rf"{_PROG}\Epic Games\Fortnite\FortniteGame\Binaries\Win64",
        r"C:\Epic Games\Fortnite\FortniteGame\Binaries\Win64",
    ]),
    ("Apex Legends",      "r5apex.exe", [
        rf"{_PROG86}\Steam\steamapps\common\Apex Legends",
        r"D:\SteamLibrary\steamapps\common\Apex Legends",
        rf"{_PROG86}\Origin Games\Apex",
    ]),
    ("Minecraft",         "javaw.exe", [
        rf"{_APPDATA}\.minecraft",
    ]),
    ("Roblox",            "RobloxPlayerBeta.exe", [
        rf"{_LOCAL}\Roblox\Versions",
    ]),
    ("Rainbow Six Siege", "RainbowSix.exe", [
        rf"{_PROG}\Ubisoft\Ubisoft Game Launcher\games\Tom Clancy's Rainbow Six Siege",
        rf"{_PROG86}\Ubisoft\Ubisoft Game Launcher\games\Tom Clancy's Rainbow Six Siege",
    ]),
    ("Call of Duty",      "cod.exe", [
        rf"{_PROG}\Call of Duty",
        r"C:\Games\Call of Duty",
    ]),
    ("Overwatch 2",       "Overwatch.exe", [
        rf"{_PROG}\Overwatch",
        rf"{_PROG86}\Overwatch",
    ]),
    ("Steam",             "steam.exe", [
        rf"{_PROG86}\Steam",
        rf"{_PROG}\Steam",
    ]),
]


def _scan_steam_libraries() -> list[str]:
    """Retorna pastas da biblioteca Steam via registro."""
    dirs: list[str] = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\WOW6432Node\Valve\Steam") as k:
            path, _ = winreg.QueryValueEx(k, "InstallPath")
            dirs.append(path)
    except Exception:
        pass
    # libraryfolders.vdf
    for base in (rf"{_PROG86}\Steam", rf"{_PROG}\Steam"):
        vdf = Path(base) / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            try:
                for line in vdf.read_text(encoding="utf-8").splitlines():
                    if '"path"' in line.lower():
                        val = line.split('"')[-2].replace("\\\\", "\\")
                        dirs.append(val)
            except Exception:
                pass
    return dirs


def detect_installed_games() -> list[tuple[str, str]]:
    """Retorna [(label, exe_name)] dos jogos encontrados no disco."""
    found: list[tuple[str, str]] = []
    seen: set[str] = set()

    # Pastas Steam extras
    steam_dirs = _scan_steam_libraries()

    for label, exe, folders in _KNOWN_GAMES:
        if label in seen:
            continue
        all_folders = list(folders)
        for sd in steam_dirs:
            all_folders.append(str(Path(sd) / "steamapps" / "common"))

        for folder in all_folders:
            folder = folder.rstrip("\\")
            # busca direta na pasta
            if (Path(folder) / exe).exists():
                found.append((label, exe))
                seen.add(label)
                break
            # busca recursiva limitada (1 nível)
            try:
                for sub in Path(folder).iterdir():
                    if (sub / exe).exists():
                        found.append((label, exe))
                        seen.add(label)
                        break
            except Exception:
                pass
        if label in seen:
            continue

    # Também detecta jogos conhecidos que estão RODANDO agora (mesmo sem instalação detectada)
    _EXE_TO_LABEL = {exe.lower(): label for label, exe, _ in _KNOWN_GAMES}
    for p in psutil.process_iter(["name"]):
        try:
            n = (p.info["name"] or "").strip()
            lbl = _EXE_TO_LABEL.get(n.lower())
            if lbl and lbl not in seen:
                found.insert(0, (f"▶ {lbl} (rodando)", n))
                seen.add(lbl)
        except Exception:
            pass

    return found


# ── DWM frame counter ─────────────────────────────────────────────────────────

class _Ratio(ctypes.Structure):
    _fields_ = [("n", ctypes.c_uint32), ("d", ctypes.c_uint32)]


class _DwmTimingInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize",                  ctypes.c_uint32),
        ("rateRefresh",             _Ratio),
        ("qpcRefreshPeriod",        ctypes.c_uint64),
        ("rateCompose",             _Ratio),
        ("qpcVBlank",               ctypes.c_uint64),
        ("cRefresh",                ctypes.c_uint64),
        ("cDXRefresh",              ctypes.c_uint32),
        ("qpcCompose",              ctypes.c_uint64),
        ("cFrame",                  ctypes.c_uint64),
        ("cDXPresent",              ctypes.c_uint32),
        ("cRefreshFrame",           ctypes.c_uint64),
        ("cFrameSubmitted",         ctypes.c_uint64),
        ("cDXPresentSubmitted",     ctypes.c_uint32),
        ("cFrameConfirmed",         ctypes.c_uint64),
        ("cDXPresentConfirmed",     ctypes.c_uint32),
        ("cRefreshConfirmed",       ctypes.c_uint64),
        ("cDXRefreshConfirmed",     ctypes.c_uint32),
        ("cFramesLate",             ctypes.c_uint64),
        ("cFramesOutstanding",      ctypes.c_uint32),
        ("cFrameDisplayed",         ctypes.c_uint64),
        ("qpcFrameDisplayed",       ctypes.c_uint64),
        ("cRefreshFrameDisplayed",  ctypes.c_uint64),
        ("cFrameComplete",          ctypes.c_uint64),
        ("qpcFrameComplete",        ctypes.c_uint64),
        ("cFramePending",           ctypes.c_uint64),
        ("qpcFramePending",         ctypes.c_uint64),
        ("cFramesDisplayed",        ctypes.c_uint64),
        ("cFramesComplete",         ctypes.c_uint64),
        ("cFramesPending",          ctypes.c_uint64),
        ("cFramesAvailable",        ctypes.c_uint64),
        ("cFramesDropped",          ctypes.c_uint64),
        ("cFramesMissed",           ctypes.c_uint64),
        ("cRefreshNextDisplayed",   ctypes.c_uint64),
        ("cRefreshNextPresented",   ctypes.c_uint64),
        ("cRefreshesDisplayed",     ctypes.c_uint64),
        ("cRefreshesPresented",     ctypes.c_uint64),
        ("cRefreshStarted",         ctypes.c_uint64),
        ("cPixelsReceived",         ctypes.c_uint64),
        ("cPixelsDrawn",            ctypes.c_uint64),
        ("cBuffersEmpty",           ctypes.c_uint64),
    ]


def _dwm_frames() -> int | None:
    """Retorna o contador acumulado de frames exibidos pelo DWM, ou None se indisponível."""
    try:
        info = _DwmTimingInfo()
        info.cbSize = ctypes.sizeof(_DwmTimingInfo)
        hr = ctypes.windll.dwmapi.DwmGetCompositionTimingInfo(None, ctypes.byref(info))
        if hr == 0:
            return int(info.cRefreshesDisplayed)
    except Exception:
        pass
    return None


# ── Gráfico de FPS ────────────────────────────────────────────────────────────

class _FpsGraph(ctk.CTkFrame):
    W, H  = 820, 140
    MAXPTS = 90

    def __init__(self, master, **kwargs):
        super().__init__(master, fg_color=C["card"], corner_radius=14, **kwargs)
        self._data: collections.deque = collections.deque([0.0] * self.MAXPTS,
                                                          maxlen=self.MAXPTS)
        self._canvas = tk.Canvas(self, width=self.W, height=self.H,
                                 bg=C["card"], highlightthickness=0)
        self._canvas.pack(padx=14, pady=14)
        self._render()

    def push(self, fps: float):
        self._data.append(fps)
        self._render()

    def _render(self):
        c = self._canvas
        c.delete("all")
        pts = list(self._data)
        w, h = self.W, self.H
        pad_l, pad_r, pad_t, pad_b = 42, 8, 8, 24

        mx = max(max(pts, default=0), 30)
        # round up to nearest 30
        mx = ((int(mx) // 30) + 1) * 30

        # grid + Y labels
        for step in (0.25, 0.5, 0.75, 1.0):
            y = h - pad_b - step * (h - pad_t - pad_b)
            val = int(mx * step)
            c.create_line(pad_l, y, w - pad_r, y, fill=C["surface2"], width=1)
            c.create_text(pad_l - 4, y, text=str(val),
                          fill=C["subtext"], font=("Segoe UI", 8), anchor="e")

        # X axis label
        c.create_text(w // 2, h - 6, text="← 90 segundos",
                      fill=C["subtext"], font=("Segoe UI", 8))

        # Line
        n = len(pts)
        coords = []
        for i, v in enumerate(pts):
            x = pad_l + i * (w - pad_l - pad_r) / max(n - 1, 1)
            y = h - pad_b - (v / mx) * (h - pad_t - pad_b)
            coords.extend([x, y])

        if len(coords) >= 4:
            c.create_line(*coords, fill=C["accent"], width=2,
                          smooth=True, joinstyle="round")

            fill = [pad_l, h - pad_b] + coords + [coords[-2], h - pad_b]
            c.create_polygon(*fill, fill=C["accent"], stipple="gray12", outline="")


# ── Painel principal ──────────────────────────────────────────────────────────

class FpsPanel(ctk.CTkScrollableFrame):

    _HISTORY = 90  # seconds of history kept

    def __init__(self, master, **kwargs):
        super().__init__(master, fg_color=C["bg"],
                         scrollbar_button_color=C["surface"], **kwargs)
        self._running      = True
        self._fps_hist: collections.deque = collections.deque(maxlen=self._HISTORY * 10)
        self._proc_pid: int | None = None
        self._proc_name: str = ""
        self._games_frame  = None
        self._fps_source   = "dwm"
        self._monitor_hz   = _get_monitor_hz()
        self._pm           = PresentMonTracker()

        self._build()
        threading.Thread(target=self._fps_loop,      daemon=True).start()
        threading.Thread(target=self._proc_loop,     daemon=True).start()
        threading.Thread(target=self._load_games_async, daemon=True).start()
        threading.Thread(target=self._ensure_pm,     daemon=True).start()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _build(self):
        SectionHeader(self, "RASTREIO DE FPS").pack(
            anchor="w", padx=20, pady=(20, 12))

        # ── FPS principal ──────────────────────────────────────────────
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=20, pady=(0, 10))
        top.columnconfigure(0, weight=0)
        top.columnconfigure(1, weight=1)

        # Big FPS display
        fps_card = ctk.CTkFrame(top, fg_color=C["card"], corner_radius=14)
        fps_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        ctk.CTkLabel(fps_card, text="FPS ATUAL",
                     font=ctk.CTkFont("Segoe UI", 10, "bold"),
                     text_color=C["subtext"]).pack(pady=(16, 0))

        self._fps_lbl = ctk.CTkLabel(
            fps_card, text="—",
            font=ctk.CTkFont("Segoe UI", 64, "bold"),
            text_color=C["accent"],
        )
        self._fps_lbl.pack(padx=40)

        self._fps_status = ctk.CTkLabel(
            fps_card, text="Aguardando...",
            font=ctk.CTkFont("Segoe UI", 10),
            text_color=C["subtext"],
        )
        self._fps_status.pack(pady=(0, 8))

        # Aviso de fullscreen exclusivo (oculto por padrão)
        self._fs_notice = ctk.CTkFrame(
            fps_card, fg_color="#1a1200", corner_radius=8)
        self._fs_notice_lbl = ctk.CTkLabel(
            self._fs_notice,
            text="⚠  Tela cheia exclusiva detectada\n"
                 "Para medir FPS com precisão, ative\n"
                 "\"Sem Bordas\" nas configurações do jogo.",
            font=ctk.CTkFont("Segoe UI", 9),
            text_color="#f59e0b",
            justify="center",
        )
        self._fs_notice_lbl.pack(padx=10, pady=6)
        # não empacota ainda — aparece só quando necessário
        self._fs_notice_visible = False
        ctk.CTkFrame(fps_card, height=4, fg_color="transparent").pack()

        # Stat cards (right side)
        stats_grid = ctk.CTkFrame(top, fg_color="transparent")
        stats_grid.grid(row=0, column=1, sticky="nsew")
        stats_grid.columnconfigure((0, 1), weight=1, uniform="sc")
        stats_grid.rowconfigure((0, 1), weight=1)

        self._sc_avg  = StatCard(stats_grid, "Média",       color=C["text"])
        self._sc_min  = StatCard(stats_grid, "Mínimo",      color=C["blue"])
        self._sc_max  = StatCard(stats_grid, "Máximo",      color=C["green"])
        self._sc_low1 = StatCard(stats_grid, "1% Low",      color=C["yellow"])

        self._sc_avg .grid(row=0, column=0, padx=4, pady=4, sticky="nsew")
        self._sc_min .grid(row=0, column=1, padx=4, pady=4, sticky="nsew")
        self._sc_max .grid(row=1, column=0, padx=4, pady=4, sticky="nsew")
        self._sc_low1.grid(row=1, column=1, padx=4, pady=4, sticky="nsew")

        # ── Gráfico ───────────────────────────────────────────────────
        ctk.CTkLabel(self, text="HISTÓRICO DE FPS",
                     font=ctk.CTkFont("Segoe UI", 10, "bold"),
                     text_color=C["subtext"]).pack(anchor="w", padx=20, pady=(4, 4))

        self._graph = _FpsGraph(self)
        self._graph.pack(fill="x", padx=20, pady=(0, 14))

        # ── Processo monitorado ────────────────────────────────────────
        ctk.CTkFrame(self, height=1, fg_color=C["border"]).pack(
            fill="x", padx=20, pady=(0, 12))

        SectionHeader(self, "PROCESSO MONITORADO").pack(
            anchor="w", padx=20, pady=(0, 8))

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=(0, 6))

        self._proc_entry = ctk.CTkEntry(
            row,
            placeholder_text="ex: eldenring.exe  (vazio = detectar automaticamente)",
            font=ctk.CTkFont("Segoe UI", 11),
            fg_color=C["surface"], border_color=C["border"],
            text_color=C["text"], height=34,
        )
        self._proc_entry.pack(side="left", fill="x", expand=True)

        ctk.CTkButton(
            row, text="Auto",
            width=60, height=34,
            fg_color=C["surface2"], hover_color=C["border"],
            text_color=C["text"],
            font=ctk.CTkFont("Segoe UI", 10),
            command=self._auto_detect,
        ).pack(side="left", padx=(6, 0))

        ctk.CTkButton(
            row, text="Aplicar",
            width=80, height=34,
            fg_color="#000000", hover_color="#1a1a1a",
            text_color="#ffffff",
            font=ctk.CTkFont("Segoe UI", 10, "bold"),
            command=self._apply_proc,
        ).pack(side="left", padx=(6, 0))

        # Restaurar processo salvo
        saved = settings.get("fps_process_target", "")
        if saved:
            self._proc_entry.insert(0, saved)
            threading.Thread(target=self._apply_saved, args=(saved,), daemon=True).start()

        # Jogos detectados
        ctk.CTkLabel(self, text="JOGOS DETECTADOS",
                     font=ctk.CTkFont("Segoe UI", 10, "bold"),
                     text_color=C["subtext"]).pack(anchor="w", padx=20, pady=(8, 4))

        self._games_frame = ctk.CTkFrame(self, fg_color="transparent")
        self._games_frame.pack(fill="x", padx=20, pady=(0, 8))

        ctk.CTkLabel(self._games_frame, text="Verificando jogos instalados...",
                     font=ctk.CTkFont("Segoe UI", 10),
                     text_color=C["subtext"]).pack(anchor="w")

        # Processo info cards
        proc_cards = ctk.CTkFrame(self, fg_color="transparent")
        proc_cards.pack(fill="x", padx=20, pady=(4, 20))
        proc_cards.columnconfigure((0, 1, 2, 3), weight=1, uniform="pc")

        self._pc_name    = StatCard(proc_cards, "Processo",   color=C["text"])
        self._pc_cpu     = StatCard(proc_cards, "CPU %",      color=C["accent"])
        self._pc_ram     = StatCard(proc_cards, "RAM (MB)",   color=C["blue"])
        self._pc_threads = StatCard(proc_cards, "Threads",    color=C["subtext"])

        self._pc_name   .grid(row=0, column=0, padx=5, pady=0, sticky="nsew")
        self._pc_cpu    .grid(row=0, column=1, padx=5, pady=0, sticky="nsew")
        self._pc_ram    .grid(row=0, column=2, padx=5, pady=0, sticky="nsew")
        self._pc_threads.grid(row=0, column=3, padx=5, pady=0, sticky="nsew")

    # ------------------------------------------------------------------
    # FPS loop (background thread)
    # ------------------------------------------------------------------

    def _ensure_pm(self):
        """Baixa PresentMon em background se ainda não estiver disponível."""
        if not self._pm.available():
            self.after(0, lambda: self._fps_status.configure(
                text="Baixando PresentMon (~380 KB)..."))
            ok = self._pm.download()
            if ok:
                self.after(0, lambda: self._fps_status.configure(text="PresentMon pronto"))
            else:
                self.after(0, lambda: self._fps_status.configure(
                    text="Sem PresentMon — usando DWM"))

    def _fps_loop(self):
        prev_frames: int | None = None
        prev_time:   float | None = None
        pm_active    = False

        while self._running:
            t = time.perf_counter()

            fps: float | None = None

            # ── Prioridade 1: PresentMon (ETW — funciona para tudo) ────────
            if self._proc_name and self._pm.available():
                pm_fps = self._pm.get_fps()
                if pm_fps > 0:
                    fps = pm_fps
                    self._fps_source = "PresentMon"
                    if not pm_active:
                        self._pm.start(self._proc_name)
                        pm_active = True
                elif not pm_active:
                    self._pm.start(self._proc_name)
                    pm_active = True

            # ── Prioridade 2: DWM (windowed/borderless sem PresentMon) ─────
            if fps is None:
                frames = _dwm_frames()
                if (frames is not None and prev_frames is not None
                        and prev_time is not None):
                    dt = t - prev_time
                    if dt > 0:
                        candidate = (frames - prev_frames) / dt
                        if candidate > 0:
                            fps = candidate
                            self._fps_source = "DWM"

                prev_frames = frames
                prev_time   = t

            # ── Sem dado: mostra aviso de fullscreen exclusivo ─────────────
            if fps is None and self._proc_pid:
                self._fps_source = "fullscreen"
                self.after(0, self._show_fullscreen_notice)
                time.sleep(1.0)
                continue

            if fps is not None and fps > 0:
                self._fps_hist.append(fps)
                self.after(0, self._update_fps_ui, fps)
                self.after(0, self._hide_fullscreen_notice)

            time.sleep(0.25)

    def _update_fps_ui(self, fps: float):
        hist = list(self._fps_hist)

        # Current
        color = (C["red"] if fps < 30
                 else C["yellow"] if fps < 60
                 else C["accent"])
        self._fps_lbl.configure(text=f"{fps:.0f}", text_color=color)

        src = "via GPU" if self._fps_source == "gpu" else "via DWM"
        label = ("Baixo — otimize o jogo" if fps < 30
                 else "Moderado" if fps < 60
                 else "Fluído" if fps < 120
                 else "Excelente")
        self._fps_status.configure(text=f"{label}  ({src})")

        # Stats
        if hist:
            avg  = sum(hist) / len(hist)
            mn   = min(hist)
            mx   = max(hist)
            low1 = sorted(hist)[max(0, int(len(hist) * 0.01))]
            self._sc_avg .set(f"{avg:.0f}")
            self._sc_min .set(f"{mn:.0f}")
            self._sc_max .set(f"{mx:.0f}")
            self._sc_low1.set(f"{low1:.0f}")

        # Graph — push a point per second
        self._graph.push(fps)

    # ------------------------------------------------------------------
    # Process loop (background thread)
    # ------------------------------------------------------------------

    def _proc_loop(self):
        while self._running:
            pid = self._proc_pid
            if pid:
                try:
                    p = psutil.Process(pid)
                    cpu = p.cpu_percent(interval=1.0)
                    ram = p.memory_info().rss / (1024 * 1024)
                    threads = p.num_threads()
                    name = p.name()
                    self.after(0, self._update_proc_ui, name, cpu, ram, threads)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    self._proc_pid = None
                    self.after(0, self._clear_proc_ui)
            else:
                time.sleep(1.0)

    def _update_proc_ui(self, name: str, cpu: float, ram: float, threads: int):
        self._pc_name   .set(name[:18])
        self._pc_cpu    .set(f"{cpu:.1f}%")
        self._pc_ram    .set(f"{ram:.0f}")
        self._pc_threads.set(str(threads))

    def _clear_proc_ui(self):
        for card in (self._pc_name, self._pc_cpu, self._pc_ram, self._pc_threads):
            card.set("—")

    # ------------------------------------------------------------------
    # Process selection
    # ------------------------------------------------------------------

    def _auto_detect(self):
        """Preenche o campo com o processo mais pesado que não é do sistema."""
        _SKIP = {
            "system", "svchost", "explorer", "dwm", "csrss", "wininit",
            "services", "lsass", "smss", "registry", "idle", "python",
            "pythonw", "painel", "painelgamerpro",
        }
        best = None
        best_cpu = 0.0
        for p in psutil.process_iter(["name", "cpu_percent", "pid"]):
            try:
                n = (p.info["name"] or "").lower().replace(".exe", "")
                if n in _SKIP:
                    continue
                cpu = p.info["cpu_percent"] or 0.0
                if cpu > best_cpu:
                    best_cpu = cpu
                    best = p.info["name"]
            except Exception:
                pass
        if best:
            self._proc_entry.delete(0, "end")
            self._proc_entry.insert(0, best)

    def _apply_proc(self):
        raw  = self._proc_entry.get().strip()
        name = raw.lower()
        settings.set("fps_process_target", name)

        if not name:
            self._proc_pid  = None
            self._proc_name = ""
            self._pm.stop()
            self._clear_proc_ui()
            return

        for p in psutil.process_iter(["name", "pid"]):
            try:
                pname = (p.info["name"] or "")
                if pname.lower() == name:
                    self._proc_pid  = p.info["pid"]
                    self._proc_name = pname   # nome exato com case original
                    # Reinicia PresentMon apontando para o novo processo
                    self._pm.stop()
                    if self._pm.available():
                        self._pm.start(pname)
                    return
            except Exception:
                pass
        self._fps_status.configure(
            text=f"Processo '{raw}' não encontrado — verifique se o jogo está aberto")

    def _show_fullscreen_notice(self):
        if not self._fs_notice_visible:
            self._fs_notice.pack(fill="x", padx=14, pady=(0, 12))
            self._fs_notice_visible = True
        self._fps_lbl.configure(text="—", text_color=C["subtext"])
        self._fps_status.configure(text="Tela cheia exclusiva")

    def _hide_fullscreen_notice(self):
        if self._fs_notice_visible:
            self._fs_notice.pack_forget()
            self._fs_notice_visible = False

    def _apply_saved(self, name: str):
        time.sleep(1.5)
        for p in psutil.process_iter(["name", "pid"]):
            try:
                if (p.info["name"] or "").lower() == name.lower():
                    self._proc_pid = p.info["pid"]
                    return
            except Exception:
                pass

    def _select_game(self, exe: str):
        self._proc_entry.delete(0, "end")
        self._proc_entry.insert(0, exe)
        self._apply_proc()

    def _load_games_async(self):
        games = detect_installed_games()
        self.after(0, self._populate_games, games)

    def _populate_games(self, games: list[tuple[str, str]]):
        if not self._games_frame:
            return
        for w in self._games_frame.winfo_children():
            w.destroy()

        if not games:
            ctk.CTkLabel(self._games_frame,
                         text="Nenhum jogo detectado automaticamente.",
                         font=ctk.CTkFont("Segoe UI", 10),
                         text_color=C["subtext"]).pack(anchor="w")
            return

        # Linha de chips clicáveis
        wrap = ctk.CTkFrame(self._games_frame, fg_color="transparent")
        wrap.pack(fill="x")
        for label, exe in games:
            ctk.CTkButton(
                wrap, text=label,
                height=30,
                fg_color=C["surface"], hover_color=C["surface2"],
                border_width=1, border_color=C["border"],
                text_color=C["text"],
                font=ctk.CTkFont("Segoe UI", 10),
                command=lambda e=exe: self._select_game(e),
            ).pack(side="left", padx=(0, 6), pady=2)

    def destroy(self):
        self._running = False
        self._pm.stop()
        super().destroy()
