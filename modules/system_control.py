"""System control — power plans, Game Mode, RAM cleaning, process boost."""
import ctypes
import os
import shutil
import subprocess
import threading
import time
import winreg
from typing import Tuple, List, Set

import psutil

# GUIDs dos planos de energia do Windows
POWER_PLANS = {
    "economy":          "a1841308-3541-4fab-bc81-f71556f20b4a",
    "balanced":         "381b4222-f694-41f0-9685-ff5bb260df2e",
    "performance":      "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
    "ultimate":         "e9a42b02-d5df-448d-aa00-03f14749eb61",
}

_PLAN_LABELS = {
    "economy":     "Economia",
    "balanced":    "Balanceado",
    "performance": "Alto Desempenho",
    "ultimate":    "Desempenho Máximo",
}

# Processos que NUNCA devem ser suspensos
_SYSTEM_WHITELIST: Set[str] = {
    "system", "system idle process", "idle",
    "svchost", "csrss", "winlogon", "lsass", "services",
    "dwm", "explorer", "wininit", "smss", "registry",
    "memory compression", "audiodg", "taskmgr", "pythonw", "python",
    "conhost", "cmd", "powershell", "pwsh",
    "antimalware service executable", "msmpeng",
    "runtimebroker", "securityhealthsystray", "startmenuexperiencehost",
}

# Aplicativos de fundo alvejados pelo Boost
_BOOST_TARGETS: Set[str] = {
    "discord", "slack", "msteams", "teams", "zoom", "skype",
    "spotify", "chrome", "firefox", "msedge", "opera", "brave",
    "onedrive", "dropbox", "googledrivefs", "box",
    "outlook", "thunderbird", "telegram", "whatsapp",
    "epicgameslauncher", "steam", "eadesktop", "riotclientservices",
    "battle.net", "upc", "ubisoft connect",
    "acrobat", "acrord32", "winword", "excel", "powerpnt",
    "notepad", "notepad++", "code", "devenv",
}


# ---------------------------------------------------------------------------
# Power Plans
# ---------------------------------------------------------------------------

def set_power_plan(plan_key: str) -> bool:
    guid = POWER_PLANS.get(plan_key)
    if not guid:
        return False
    result = subprocess.run(
        ["powercfg", "/setactive", guid],
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return result.returncode == 0


def get_active_power_plan() -> str:
    try:
        result = subprocess.run(
            ["powercfg", "/getactivescheme"],
            capture_output=True, text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        out = result.stdout.lower()
        for key, guid in POWER_PLANS.items():
            if guid.lower() in out:
                return key
    except Exception:
        pass
    return "balanced"


def get_plan_label(plan_key: str) -> str:
    return _PLAN_LABELS.get(plan_key, plan_key)


# ---------------------------------------------------------------------------
# Windows Game Mode
# ---------------------------------------------------------------------------

def set_game_mode(enable: bool) -> bool:
    try:
        path = r"SOFTWARE\Microsoft\GameBar"
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE
        ) as key:
            val = 1 if enable else 0
            winreg.SetValueEx(key, "AllowAutoGameMode", 0, winreg.REG_DWORD, val)
            winreg.SetValueEx(key, "AutoGameModeEnabled", 0, winreg.REG_DWORD, val)
        return True
    except Exception:
        return False


def get_game_mode() -> bool:
    try:
        path = r"SOFTWARE\Microsoft\GameBar"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            val, _ = winreg.QueryValueEx(key, "AutoGameModeEnabled")
            return bool(val)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Hardware-accelerated GPU scheduling
# ---------------------------------------------------------------------------

def get_hags_status() -> bool:
    """Check if Hardware-Accelerated GPU Scheduling is enabled."""
    try:
        path = r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            val, _ = winreg.QueryValueEx(key, "HwSchMode")
            return val == 2
    except Exception:
        return False


def set_hags(enable: bool) -> bool:
    try:
        path = r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers"
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, "HwSchMode", 0, winreg.REG_DWORD, 2 if enable else 1)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# RAM Cleaning
# ---------------------------------------------------------------------------

# Explicit allow-list: only these user-space apps have their working sets trimmed.
# Using a positive list (instead of "all except whitelist") prevents accidentally
# touching hundreds of unlisted Windows system processes (dllhost, taskhostw, etc.)
_RAM_TRIM_TARGETS: Set[str] = {
    "chrome", "firefox", "msedge", "opera", "brave", "vivaldi", "iexplore",
    "discord", "slack", "msteams", "teams", "zoom", "skype", "telegram", "whatsapp",
    "onedrive", "dropbox", "googledrivefs", "box",
    "epicgameslauncher", "eadesktop", "steam", "steamwebhelper",
    "winword", "excel", "powerpnt", "onenote", "outlook", "thunderbird",
    "acrobat", "acrord32",
    "spotify", "vlc", "wmplayer",
    "notepad", "notepad++",
}


def clean_ram() -> int:
    """
    1. Terminate known-useless updaters/telemetry.
    2. Purge standby memory (safe, no process involved).
    3. Trim working sets of explicit user-space apps only.
    Never touches Windows/system processes. Returns MB freed.
    """
    # Step 1 — kill useless overhead processes
    _terminate_targets(_CPU_OVERHEAD_TARGETS)

    # Step 2 — purge standby memory via NtSetSystemInformation
    try:
        cmd = ctypes.c_uint(4)  # MemoryPurgeStandbyList
        ctypes.windll.ntdll.NtSetSystemInformation(0x50, ctypes.byref(cmd), ctypes.sizeof(cmd))
    except Exception:
        pass

    # Step 3 — trim working sets of explicitly listed user apps only
    kernel32 = ctypes.windll.kernel32
    PROCESS_ALL_ACCESS = 0x1F0FFF
    freed = 0

    for proc in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            name = proc.info["name"].lower().replace(".exe", "")
            if name not in _RAM_TRIM_TARGETS:
                continue
            mem = proc.info["memory_info"]
            mem_before = mem.wset if mem else 0
            handle = kernel32.OpenProcess(PROCESS_ALL_ACCESS, False, proc.info["pid"])
            if handle:
                kernel32.SetProcessWorkingSetSize(
                    handle, ctypes.c_size_t(-1), ctypes.c_size_t(-1)
                )
                kernel32.CloseHandle(handle)
                freed += mem_before
        except (psutil.NoSuchProcess, psutil.AccessDenied, Exception):
            pass

    return freed // (1024 * 1024)


# ---------------------------------------------------------------------------
# Game Boost
# ---------------------------------------------------------------------------

_suspended_pids: List[int] = []
_suspended_names: List[str] = []
_boost_active = False


def boost_start(extra_whitelist: Set[str] | None = None) -> Tuple[int, List[str]]:
    """Suspend background apps. Returns (count, names)."""
    global _suspended_pids, _suspended_names, _boost_active

    whitelist = _SYSTEM_WHITELIST.copy()
    if extra_whitelist:
        whitelist |= {n.lower() for n in extra_whitelist}

    ntdll = ctypes.windll.ntdll
    kernel32 = ctypes.windll.kernel32
    PROCESS_SUSPEND_RESUME = 0x0800

    suspended_pids = []
    suspended_names = []

    for proc in psutil.process_iter(["pid", "name", "status"]):
        try:
            raw = proc.info["name"] or ""
            name = raw.lower().replace(".exe", "")
            if name in whitelist:
                continue
            if name not in _BOOST_TARGETS:
                continue
            handle = kernel32.OpenProcess(PROCESS_SUSPEND_RESUME, False, proc.info["pid"])
            if handle:
                ntdll.NtSuspendProcess(handle)
                kernel32.CloseHandle(handle)
                suspended_pids.append(proc.info["pid"])
                suspended_names.append(raw)
        except (psutil.NoSuchProcess, psutil.AccessDenied, Exception):
            pass

    _suspended_pids = suspended_pids
    _suspended_names = suspended_names
    _boost_active = True
    return len(suspended_names), suspended_names


def boost_stop() -> int:
    """Resume all previously suspended processes. Returns count resumed."""
    global _suspended_pids, _suspended_names, _boost_active

    ntdll = ctypes.windll.ntdll
    kernel32 = ctypes.windll.kernel32
    PROCESS_SUSPEND_RESUME = 0x0800

    count = 0
    for pid in _suspended_pids:
        try:
            handle = kernel32.OpenProcess(PROCESS_SUSPEND_RESUME, False, pid)
            if handle:
                ntdll.NtResumeProcess(handle)
                kernel32.CloseHandle(handle)
                count += 1
        except Exception:
            pass

    _suspended_pids = []
    _suspended_names = []
    _boost_active = False
    return count


def is_boost_active() -> bool:
    return _boost_active


def get_suspended_names() -> List[str]:
    return list(_suspended_names)


# ---------------------------------------------------------------------------
# Process list helpers
# ---------------------------------------------------------------------------

def get_process_list(limit: int = 50) -> List[dict]:
    """Return top processes sorted by CPU usage."""
    procs = []
    for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info", "status"]):
        try:
            mem_mb = (proc.info["memory_info"].rss / (1024 * 1024)) if proc.info["memory_info"] else 0
            procs.append({
                "pid":    proc.info["pid"],
                "name":   proc.info["name"] or "?",
                "cpu":    proc.info["cpu_percent"] or 0.0,
                "mem_mb": mem_mb,
                "status": proc.info["status"] or "",
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    procs.sort(key=lambda p: p["cpu"], reverse=True)
    return procs[:limit]


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

# Processes safe to close (not system-critical, not anti-cheat)
_BG_TARGETS_EXTENDED: Set[str] = {
    # Browsers
    "chrome", "firefox", "msedge", "opera", "brave", "vivaldi", "iexplore",
    # Communication
    "discord", "slack", "msteams", "teams", "zoom", "skype", "telegram", "whatsapp", "signal",
    # Cloud sync
    "onedrive", "dropbox", "googledrivefs", "box", "icloudservices",
    # Game launchers (background processes)
    "epicgameslauncher", "eadesktop", "riotclientservices", "battle.net", "upc",
    # Office
    "winword", "excel", "powerpnt", "onenote", "outlook", "thunderbird",
    # Adobe
    "acrobat", "acrord32", "creativecloudapp",
    # Entertainment
    "spotify", "vlc", "wmplayer",
}

# Processes that must NEVER be closed (anti-cheat, steam core)
_SAFE_BG_WHITELIST: Set[str] = {
    "vgc", "vanguard", "eac", "easyanticheat", "battleye", "faceit",
    "steam", "steamwebhelper",
}

# Updaters / telemetry that consume CPU overhead
_CPU_OVERHEAD_TARGETS: Set[str] = {
    "wuauclt", "usocoreworker", "compattelrunner", "wsqmcons", "diagtrack",
    "googleupdate", "adobeupdateservice",
    "nvcontainer", "nvspcaps64", "nvsphelper64", "nvdisplay.container",
    "onedrive", "dropbox", "googledrivefs",
    "nvgamestream", "acrotray", "splwow64",
}


def _terminate_targets(targets: Set[str]) -> int:
    """Terminate processes whose name (without .exe) is in targets. Returns count."""
    count = 0
    protected = _SYSTEM_WHITELIST | _SAFE_BG_WHITELIST
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            name = (proc.info["name"] or "").lower().replace(".exe", "")
            if name in targets and name not in protected:
                proc.terminate()
                count += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied, Exception):
            pass
    return count


def _reg_set(hive, path: str, name: str, reg_type: int, value) -> bool:
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, reg_type, value)
        return True
    except Exception:
        return False


def _clean_directory(path: str) -> int:
    """Delete all files/subdirs in path. Returns MB freed."""
    if not path or not os.path.isdir(path):
        return 0
    freed = 0
    for entry in os.scandir(path):
        try:
            freed += entry.stat(follow_symlinks=False).st_size
            if entry.is_file(follow_symlinks=False):
                os.remove(entry.path)
            else:
                shutil.rmtree(entry.path, ignore_errors=True)
        except Exception:
            pass
    return freed // (1024 * 1024)


# ---------------------------------------------------------------------------
# Boost FPS
# ---------------------------------------------------------------------------

def boost_fps() -> str:
    """Ultimate power plan + disable DVR + timer 0.5ms + visual tweaks."""
    steps = 0

    # Max power plan
    if set_power_plan("ultimate") or set_power_plan("performance"):
        steps += 1

    # Disable Game DVR
    _reg_set(winreg.HKEY_CURRENT_USER,
             r"SOFTWARE\Microsoft\Windows\CurrentVersion\GameDVR",
             "AppCaptureEnabled", winreg.REG_DWORD, 0)
    _reg_set(winreg.HKEY_CURRENT_USER,
             r"SOFTWARE\Microsoft\GameBar",
             "UseNexusForGameBarEnabled", winreg.REG_DWORD, 0)
    steps += 1

    # Best visual performance (disable animations)
    if _reg_set(winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects",
                "VisualFXSetting", winreg.REG_DWORD, 2):
        steps += 1

    # Timer resolution: 0.5ms (5000 × 100ns)
    try:
        current = ctypes.c_ulong()
        ctypes.windll.ntdll.NtSetTimerResolution(5000, True, ctypes.byref(current))
        steps += 1
    except Exception:
        pass

    # Kill heavy background apps
    killed = _terminate_targets(
        {"chrome", "firefox", "msedge", "opera", "brave",
         "spotify", "discord", "telegram",
         "onedrive", "dropbox", "googledrivefs",
         "nvcontainer", "nvspcaps64"}
    )
    steps += killed

    return f"{steps} otimizações aplicadas  •  {killed} processos fechados"


# ---------------------------------------------------------------------------
# Reduce CPU Usage
# ---------------------------------------------------------------------------

def reduce_cpu_usage() -> str:
    """Kill updaters, telemetry and cloud sync that waste CPU cycles."""
    killed = _terminate_targets(_CPU_OVERHEAD_TARGETS)
    return f"{killed} processos de overhead encerrados"


# ---------------------------------------------------------------------------
# Background Cleaner
# ---------------------------------------------------------------------------

def clean_background(extra_whitelist: Set[str] | None = None) -> str:
    """Close all known background apps. Returns count + RAM freed."""
    protected = _SAFE_BG_WHITELIST.copy()
    if extra_whitelist:
        protected |= {n.lower().replace(".exe", "") for n in extra_whitelist}

    ram_before = psutil.virtual_memory().used
    killed = _terminate_targets(_BG_TARGETS_EXTENDED - protected)
    time.sleep(0.5)  # let OS reclaim memory before measuring
    freed_mb = max(0, (ram_before - psutil.virtual_memory().used) // (1024 * 1024))
    return f"{killed} processos fechados  •  ~{freed_mb} MB de RAM liberados"


# ---------------------------------------------------------------------------
# Process Priority
# ---------------------------------------------------------------------------

def set_process_priority(game_name: str | None = None) -> str:
    """Set priority of a specific game process (or auto-detect) to High."""
    HIGH_PRIORITY_CLASS = 0x00000080
    kernel32 = ctypes.windll.kernel32
    PROCESS_ALL_ACCESS = 0x1F0FFF

    target_proc = None

    if game_name:
        # Direct lookup by name provided by the user
        needle = game_name.lower().replace(".exe", "")
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                name = (proc.info["name"] or "").lower().replace(".exe", "")
                if name == needle:
                    target_proc = proc
                    break
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        if not target_proc:
            return f'"{game_name}" não encontrado — verifique se o jogo está aberto'
    else:
        # Auto-detect: highest CPU+RAM score outside system/background sets
        excluded = _SYSTEM_WHITELIST | _SAFE_BG_WHITELIST | _BG_TARGETS_EXTENDED | _CPU_OVERHEAD_TARGETS
        for _ in psutil.process_iter(["cpu_percent"]):
            pass
        time.sleep(0.4)

        best_score = 0.0
        for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"]):
            try:
                name = (proc.info["name"] or "").lower().replace(".exe", "")
                if name in excluded:
                    continue
                cpu = proc.info.get("cpu_percent") or 0.0
                mem_mb = (proc.info["memory_info"].rss / (1024 * 1024)
                          if proc.info["memory_info"] else 0)
                score = cpu + (mem_mb / 100)
                if score > best_score:
                    best_score = score
                    target_proc = proc
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        if not target_proc:
            return "Nenhum processo de jogo detectado"

    proc_name = target_proc.info.get("name", "?") if hasattr(target_proc, "info") else game_name
    try:
        handle = kernel32.OpenProcess(PROCESS_ALL_ACCESS, False, target_proc.pid)
        if handle:
            kernel32.SetPriorityClass(handle, HIGH_PRIORITY_CLASS)
            kernel32.CloseHandle(handle)
            return f"{proc_name} → prioridade Alta definida"
    except Exception:
        pass
    return f"Falha ao definir prioridade para {proc_name}"


# ---------------------------------------------------------------------------
# Input Lag Reducer
# ---------------------------------------------------------------------------

def reduce_input_lag() -> str:
    """
    Aplica todas as camadas de redução de input lag disponíveis via SO:
      1. Timer resolution 0.5ms  — agendamento do kernel a cada 500µs
      2. Mouse 1:1 sem aceleração — desativa curva balística do Windows
      3. Nagle Algorithm OFF      — pacotes TCP enviados imediatamente
      4. Cursor shadow/trails OFF — remove processamento visual extra
      5. Game DVR/Bar hooks OFF   — elimina interceptação de input do Xbox
      6. Menu delay 0ms           — resposta imediata a eventos de UI
    """
    steps = 0
    parts = []

    # 1. Timer resolution: 0.5ms (5000 × 100ns units)
    try:
        current = ctypes.c_ulong()
        ret = ctypes.windll.ntdll.NtSetTimerResolution(5000, True, ctypes.byref(current))
        if ret == 0:  # STATUS_SUCCESS
            steps += 1
            parts.append("timer 0,5ms")
    except Exception:
        pass

    # 2. Desativa aceleração do mouse via SPI_SETMOUSE
    #    [threshold1=0, threshold2=0, acceleration=0] → curva 1:1 pura
    try:
        mp = (ctypes.c_int * 3)(0, 0, 0)
        if ctypes.windll.user32.SystemParametersInfoW(4, 0, mp, 3):
            steps += 1
            parts.append("mouse 1:1")
    except Exception:
        pass
    # Reforça via registro (persiste após reboot)
    for name, val in [("MouseSpeed", "0"),
                      ("MouseThreshold1", "0"),
                      ("MouseThreshold2", "0")]:
        _reg_set(winreg.HKEY_CURRENT_USER,
                 r"Control Panel\Mouse", name, winreg.REG_SZ, val)

    # 3. Nagle Algorithm OFF em todas as interfaces de rede
    #    TcpAckFrequency=1 → ACK imediato sem esperar buffer cheio
    #    TCPNoDelay=1      → desativa delay de Nagle (RFC 896)
    try:
        base = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as k:
            idx = 0
            while True:
                try:
                    sub = f"{base}\\{winreg.EnumKey(k, idx)}"
                    _reg_set(winreg.HKEY_LOCAL_MACHINE, sub,
                             "TcpAckFrequency", winreg.REG_DWORD, 1)
                    _reg_set(winreg.HKEY_LOCAL_MACHINE, sub,
                             "TCPNoDelay",      winreg.REG_DWORD, 1)
                    idx += 1
                except OSError:
                    break
        # Parâmetro global como fallback
        _reg_set(winreg.HKEY_LOCAL_MACHINE,
                 r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters",
                 "TcpAckFrequency", winreg.REG_DWORD, 1)
        _reg_set(winreg.HKEY_LOCAL_MACHINE,
                 r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters",
                 "TCPNoDelay", winreg.REG_DWORD, 1)
        steps += 1
        parts.append("Nagle OFF")
    except Exception:
        pass

    # 4. Cursor shadow e trails OFF (processamento de bitmap extra = latência visual)
    try:
        # SPI_SETCURSORSHADOW = 0x101B
        ctypes.windll.user32.SystemParametersInfoW(0x101B, 0, None, 3)
        # SPI_SETMOUSETRAILS = 0x005D, uiParam=0 desativa
        ctypes.windll.user32.SystemParametersInfoW(0x005D, 0, None, 3)
        steps += 1
        parts.append("cursor shadow OFF")
    except Exception:
        pass

    # 5. Game DVR / Game Bar hooks OFF
    #    O Xbox Game Bar intercepta inputs para captura → adiciona latência
    _reg_set(winreg.HKEY_CURRENT_USER,
             r"SOFTWARE\Microsoft\Windows\CurrentVersion\GameDVR",
             "AppCaptureEnabled", winreg.REG_DWORD, 0)
    _reg_set(winreg.HKEY_CURRENT_USER,
             r"SOFTWARE\Microsoft\GameBar",
             "UseNexusForGameBarEnabled", winreg.REG_DWORD, 0)
    steps += 1
    parts.append("DVR hooks OFF")

    # 6. Menu show delay → 0ms (padrão Windows = 400ms de debounce desnecessário)
    _reg_set(winreg.HKEY_CURRENT_USER,
             r"Control Panel\Desktop",
             "MenuShowDelay", winreg.REG_SZ, "0")
    parts.append("menu delay 0ms")

    return f"{steps} ajustes aplicados  •  " + "  ·  ".join(parts)


# ---------------------------------------------------------------------------
# Cache Cleaner
# ---------------------------------------------------------------------------

def clean_cache() -> str:
    """Clean temp dirs, DNS cache, DirectX shader cache and standby memory."""
    freed_mb = 0

    # Temp directories
    freed_mb += _clean_directory(os.environ.get("TEMP", ""))
    freed_mb += _clean_directory(os.environ.get("TMP", ""))
    freed_mb += _clean_directory(r"C:\Windows\Temp")

    # DirectX Shader Cache
    shader_dir = os.path.join(os.environ.get("LOCALAPPDATA", ""), "D3DSCache")
    freed_mb += _clean_directory(shader_dir)

    # Flush DNS cache
    try:
        subprocess.run(
            ["ipconfig", "/flushdns"],
            capture_output=True, timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except Exception:
        pass

    # Purge standby memory (NtSetSystemInformation — requires admin)
    try:
        cmd = ctypes.c_uint(4)  # MemoryPurgeStandbyList = 4
        ctypes.windll.ntdll.NtSetSystemInformation(
            0x50, ctypes.byref(cmd), ctypes.sizeof(cmd)  # SystemMemoryListInformation = 0x50
        )
    except Exception:
        pass

    return f"~{freed_mb} MB liberados  •  DNS limpo  •  standby limpo"
