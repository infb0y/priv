"""Hardware monitoring module — collects CPU, GPU, RAM data in a background thread."""
import subprocess
import threading
import time
import platform
from dataclasses import dataclass, field
from typing import List, Callable

import psutil

try:
    from nvidia import pynvml  # nvidia-ml-py package
    pynvml.nvmlInit()
    _NVIDIA = True
except Exception:
    try:
        import pynvml  # fallback legacy package
        pynvml.nvmlInit()
        _NVIDIA = True
    except Exception:
        _NVIDIA = False

try:
    import wmi as _wmi_mod
    _WMI = True
except Exception:
    _WMI = False


@dataclass
class CPUData:
    usage: float = 0.0
    frequency: float = 0.0
    temperature: float = 0.0
    core_count: int = 0
    thread_count: int = 0
    core_usages: List[float] = field(default_factory=list)
    name: str = ""


@dataclass
class GPUData:
    name: str = "N/A"
    usage: float = 0.0
    memory_used: float = 0.0
    memory_total: float = 0.0
    temperature: float = 0.0
    driver_version: str = "1.0.0.0"
    vendor: str = "unknown"


@dataclass
class RAMData:
    total: float = 0.0
    used: float = 0.0
    available: float = 0.0
    percent: float = 0.0


@dataclass
class DiskData:
    total: float = 0.0
    used: float = 0.0
    percent: float = 0.0
    read_speed: float = 0.0
    write_speed: float = 0.0


@dataclass
class SystemSnapshot:
    cpu: CPUData = field(default_factory=CPUData)
    gpu: GPUData = field(default_factory=GPUData)
    ram: RAMData = field(default_factory=RAMData)
    disk: DiskData = field(default_factory=DiskData)


class HardwareMonitor:
    """Thread-safe hardware monitor. Call start() then add_callback()."""

    def __init__(self):
        self._snapshot = SystemSnapshot()
        self._lock = threading.Lock()
        self._running = False
        self._thread: threading.Thread | None = None
        self._callbacks: List[Callable] = []
        self._gpu_handle = None
        self._prev_disk_io = None
        self._prev_disk_time = None
        self._temp_cache: float = 0.0
        self._temp_cache_ts: float = 0.0

        self._init_static()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self, interval: float = 1.0):
        self._interval = interval
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=3)

    def add_callback(self, cb: Callable[[SystemSnapshot], None]):
        self._callbacks.append(cb)

    def get_snapshot(self) -> SystemSnapshot:
        with self._lock:
            return self._snapshot

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _init_static(self):
        snap = self._snapshot
        snap.cpu.core_count = psutil.cpu_count(logical=False) or 1
        snap.cpu.thread_count = psutil.cpu_count(logical=True) or 1
        snap.cpu.name = platform.processor() or "CPU"

        if _NVIDIA:
            try:
                handle = pynvml.nvmlDeviceGetHandleByIndex(0)
                self._gpu_handle = handle
                name = pynvml.nvmlDeviceGetName(handle)
                snap.gpu.name = name.decode() if isinstance(name, bytes) else name
                snap.gpu.vendor = "nvidia"
                mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
                snap.gpu.memory_total = mem.total / (1024 ** 3)
                drv = pynvml.nvmlSystemGetDriverVersion()
                snap.gpu.driver_version = drv.decode() if isinstance(drv, bytes) else drv
            except Exception:
                self._gpu_handle = None

        # GPU name fallback runs in background to avoid blocking startup
        if snap.gpu.name == "N/A":
            threading.Thread(target=self._detect_gpu_fallback, daemon=True).start()

    def _detect_gpu_fallback(self):
        if _WMI:
            self._detect_gpu_wmi()
        if self._snapshot.gpu.name == "N/A":
            self._detect_gpu_wmic()

    def _detect_gpu_wmi(self):
        try:
            w = _wmi_mod.WMI()
            gpus = w.Win32_VideoController()
            if gpus:
                g = gpus[0]
                self._snapshot.gpu.name = g.Name or "GPU"
                self._snapshot.gpu.driver_version = g.DriverVersion or "1.0.0.0"
                vendor_lower = (g.Name or "").lower()
                if "amd" in vendor_lower or "radeon" in vendor_lower:
                    self._snapshot.gpu.vendor = "amd"
                elif "intel" in vendor_lower:
                    self._snapshot.gpu.vendor = "intel"
                else:
                    self._snapshot.gpu.vendor = "unknown"
        except Exception:
            pass

    def _detect_gpu_wmic(self):
        """Fallback GPU detection using wmic (no extra packages required)."""
        try:
            _NO_WIN = subprocess.CREATE_NO_WINDOW
            r_name = subprocess.run(
                ["wmic", "path", "Win32_VideoController", "get", "Name", "/value"],
                capture_output=True, text=True, timeout=5,
                creationflags=_NO_WIN,
            )
            name = ""
            for line in r_name.stdout.splitlines():
                if line.strip().startswith("Name="):
                    name = line.strip()[5:].strip()
                    if name:
                        break

            r_drv = subprocess.run(
                ["wmic", "path", "Win32_VideoController", "get", "DriverVersion", "/value"],
                capture_output=True, text=True, timeout=5,
                creationflags=_NO_WIN,
            )
            driver = ""
            for line in r_drv.stdout.splitlines():
                if line.strip().startswith("DriverVersion="):
                    driver = line.strip()[14:].strip()
                    if driver:
                        break

            if name:
                self._snapshot.gpu.name = name
                self._snapshot.gpu.driver_version = driver if driver else "1.0.0.0"
                vendor_lower = name.lower()
                if "amd" in vendor_lower or "radeon" in vendor_lower:
                    self._snapshot.gpu.vendor = "amd"
                elif "intel" in vendor_lower:
                    self._snapshot.gpu.vendor = "intel"
                elif "nvidia" in vendor_lower:
                    self._snapshot.gpu.vendor = "nvidia"
        except Exception:
            pass

    def _preserve_static(self, snap: SystemSnapshot):
        prev_cpu = self._snapshot.cpu
        snap.cpu.core_count = prev_cpu.core_count
        snap.cpu.thread_count = prev_cpu.thread_count
        snap.cpu.name = prev_cpu.name
        prev_gpu = self._snapshot.gpu
        snap.gpu.name = prev_gpu.name
        snap.gpu.vendor = prev_gpu.vendor
        snap.gpu.driver_version = prev_gpu.driver_version
        snap.gpu.memory_total = prev_gpu.memory_total

    def _loop(self):
        while self._running:
            snap = SystemSnapshot()
            self._collect_cpu(snap)
            self._collect_gpu(snap)
            self._collect_ram(snap)
            self._collect_disk(snap)
            self._preserve_static(snap)

            with self._lock:
                self._snapshot = snap

            for cb in self._callbacks:
                try:
                    cb(snap)
                except Exception:
                    pass

            time.sleep(self._interval)

    def _collect_cpu(self, snap: SystemSnapshot):
        snap.cpu.usage = psutil.cpu_percent(interval=None)
        snap.cpu.core_usages = psutil.cpu_percent(percpu=True) or []
        freq = psutil.cpu_freq()
        snap.cpu.frequency = (freq.current / 1000) if freq else 0.0
        snap.cpu.temperature = self._cpu_temp()

    def _cpu_temp(self) -> float:
        # Fast paths: psutil and wmi module (no subprocess overhead)
        try:
            temps = psutil.sensors_temperatures()
            if temps:
                for entries in temps.values():
                    if entries:
                        return entries[0].current
        except Exception:
            pass
        if _WMI:
            try:
                w = _wmi_mod.WMI(namespace="root\\wmi")
                zones = w.MSAcpi_ThermalZoneTemperature()
                if zones:
                    return zones[0].CurrentTemperature / 10.0 - 273.15
            except Exception:
                pass
        # Subprocess fallback — expensive, cached for 5s so wmic isn't called every second
        now = time.monotonic()
        if self._temp_cache > 0 and now - self._temp_cache_ts < 5.0:
            return self._temp_cache
        try:
            r = subprocess.run(
                ["wmic", "/namespace:\\\\root\\wmi", "PATH",
                 "MSAcpi_ThermalZoneTemperature", "get", "CurrentTemperature", "/value"],
                capture_output=True, text=True, timeout=4,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            for line in r.stdout.splitlines():
                if line.strip().startswith("CurrentTemperature="):
                    val = int(line.strip()[19:].strip())
                    result = val / 10.0 - 273.15
                    self._temp_cache = result
                    self._temp_cache_ts = now
                    return result
        except Exception:
            pass
        return 0.0

    def _collect_gpu(self, snap: SystemSnapshot):
        if _NVIDIA and self._gpu_handle:
            try:
                util = pynvml.nvmlDeviceGetUtilizationRates(self._gpu_handle)
                mem = pynvml.nvmlDeviceGetMemoryInfo(self._gpu_handle)
                temp = pynvml.nvmlDeviceGetTemperature(
                    self._gpu_handle, pynvml.NVML_TEMPERATURE_GPU
                )
                snap.gpu.usage = float(util.gpu)
                snap.gpu.memory_used = mem.used / (1024 ** 3)
                snap.gpu.temperature = float(temp)
                snap.gpu.memory_total = mem.total / (1024 ** 3)
            except Exception:
                pass
        else:
            # Preserve last known values
            prev = self._snapshot.gpu
            snap.gpu.usage = prev.usage
            snap.gpu.memory_used = prev.memory_used
            snap.gpu.temperature = prev.temperature

    def _collect_ram(self, snap: SystemSnapshot):
        mem = psutil.virtual_memory()
        snap.ram.total = mem.total / (1024 ** 3)
        snap.ram.used = mem.used / (1024 ** 3)
        snap.ram.available = mem.available / (1024 ** 3)
        snap.ram.percent = mem.percent

    def _collect_disk(self, snap: SystemSnapshot):
        try:
            usage = psutil.disk_usage("C:\\")
            snap.disk.total = usage.total / (1024 ** 3)
            snap.disk.used = usage.used / (1024 ** 3)
            snap.disk.percent = usage.percent
        except Exception:
            pass

        try:
            io = psutil.disk_io_counters()
            now = time.monotonic()
            if self._prev_disk_io and self._prev_disk_time:
                dt = now - self._prev_disk_time
                if dt > 0:
                    snap.disk.read_speed = (io.read_bytes - self._prev_disk_io.read_bytes) / dt / (1024 ** 2)
                    snap.disk.write_speed = (io.write_bytes - self._prev_disk_io.write_bytes) / dt / (1024 ** 2)
            self._prev_disk_io = io
            self._prev_disk_time = now
        except Exception:
            pass
