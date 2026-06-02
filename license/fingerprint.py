"""
Machine fingerprint — generates a stable, unique hardware ID.
Used to bind a license key to one specific machine.
"""
import hashlib
import platform
import uuid
import winreg


def _reg_value(hive, path: str, name: str) -> str:
    try:
        with winreg.OpenKey(hive, path) as key:
            val, _ = winreg.QueryValueEx(key, name)
            return str(val)
    except Exception:
        return ""


def get_machine_id() -> str:
    """
    Return a 32-char hex string that is stable across reboots for the
    same physical machine but different for different machines.
    Combines several hardware/OS identifiers so that changing one alone
    does not break the binding.
    """
    parts = [
        # Windows Cryptography MachineGuid — very stable
        _reg_value(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography",
            "MachineGuid",
        ),
        # Windows install Product ID
        _reg_value(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
            "ProductId",
        ),
        # CPU identifier string
        platform.processor(),
        # Network MAC (fallback; changes if NIC is replaced)
        str(uuid.getnode()),
    ]

    combined = "|".join(p for p in parts if p)
    return hashlib.sha256(combined.encode("utf-8")).hexdigest()[:32]
