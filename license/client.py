"""
License validation client.

Flow:
  1. Read encrypted local cache → if valid (TTL ok) return cached result.
  2. Otherwise call the license server API.
  3. On success write result to cache.
  4. On network failure fall back to expired cache (grace period).
"""
import datetime
import hashlib
import json
import os
import struct
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import requests

from license.config import CACHE_TTL_HOURS, PRODUCT_NAME, SERVER_URL
from license.fingerprint import get_machine_id

# ── cache location ─────────────────────────────────────────────────────────
_APPDATA = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
_CACHE_DIR = _APPDATA / "PainelGamerPro"
_CACHE_FILE = _CACHE_DIR / "lc.dat"

# ── simple XOR + HMAC cache encryption  ────────────────────────────────────
# Key = first 16 bytes of SHA-256(machine_id + fixed_salt)
_SALT = b"\x4c\x69\x63\x65\x6e\x73\x65\x43\x61\x63\x68\x65\x53\x61\x6c\x74"


def _derive_key(machine_id: str) -> bytes:
    return hashlib.sha256(machine_id.encode() + _SALT).digest()[:16]


def _xor(data: bytes, key: bytes) -> bytes:
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


def _write_cache(machine_id: str, payload: dict) -> None:
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    key = _derive_key(machine_id)
    raw = json.dumps({"ts": time.time(), "data": payload}).encode()
    # HMAC tag (4 bytes) + XOR ciphertext
    hmac_tag = hashlib.sha256(key + raw).digest()[:4]
    encrypted = hmac_tag + _xor(raw, key)
    _CACHE_FILE.write_bytes(encrypted)


def _read_cache(machine_id: str) -> Optional[dict]:
    try:
        blob = _CACHE_FILE.read_bytes()
        if len(blob) < 5:
            return None
        key = _derive_key(machine_id)
        hmac_tag, ciphertext = blob[:4], blob[4:]
        raw = _xor(ciphertext, key)
        expected = hashlib.sha256(key + raw).digest()[:4]
        if hmac_tag != expected:
            return None  # tampered
        obj = json.loads(raw)
        return obj
    except Exception:
        return None


@dataclass
class LicenseStatus:
    valid: bool
    client_name: str = ""
    expires_at: str = ""
    activated_at: str = ""
    error: str = ""
    from_cache: bool = False


def validate(key: str) -> LicenseStatus:
    """
    Validate *key* for this machine.
    Returns a LicenseStatus with valid=True on success.
    """
    key = key.upper().strip()
    machine_id = get_machine_id()

    # ── 1. Check local cache ──────────────────────────────────────────
    cached = _read_cache(machine_id)
    if cached:
        age_hours = (time.time() - cached["ts"]) / 3600
        data = cached["data"]
        # Validate the cached key matches what user typed
        if data.get("key") == key and data.get("valid"):
            if age_hours < CACHE_TTL_HOURS:
                return LicenseStatus(
                    valid=True,
                    client_name=data.get("client_name", ""),
                    expires_at=data.get("expires_at", ""),
                    from_cache=True,
                )

    # ── 2. Online validation ──────────────────────────────────────────
    try:
        resp = requests.post(
            f"{SERVER_URL}/api/validate",
            json={"key": key, "machine_id": machine_id},
            timeout=10,
        )
        body = resp.json()

        if body.get("valid"):
            today = datetime.date.today().isoformat()
            payload = {
                "key": key,
                "valid": True,
                "client_name": body.get("client_name", ""),
                "expires_at": body.get("expires_at", ""),
                "activated_at": body.get("activated_at", today),
            }
            _write_cache(machine_id, payload)
            return LicenseStatus(
                valid=True,
                client_name=payload["client_name"],
                expires_at=payload["expires_at"],
                activated_at=payload["activated_at"],
            )
        else:
            # Only clear cache if the SAME key was cached (e.g., key was revoked)
            if cached and cached.get("data", {}).get("key") == key:
                _CACHE_FILE.unlink(missing_ok=True)
            return LicenseStatus(valid=False, error=body.get("error", "Chave inválida"))

    except requests.exceptions.ConnectionError:
        # ── 3. Offline grace: accept stale cache (up to 72h) ─────────
        if cached:
            data = cached["data"]
            age_hours = (time.time() - cached["ts"]) / 3600
            if data.get("key") == key and data.get("valid") and age_hours < 72:
                ts = cached.get("ts", 0)
                act = data.get("activated_at") or (
                    datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d") if ts else ""
                )
                return LicenseStatus(
                    valid=True,
                    client_name=data.get("client_name", ""),
                    expires_at=data.get("expires_at", ""),
                    activated_at=act,
                    from_cache=True,
                )
        return LicenseStatus(
            valid=False,
            error="Sem conexão com o servidor de licenças.\nVerifique sua internet e tente novamente.",
        )

    except Exception as exc:
        return LicenseStatus(valid=False, error=f"Erro inesperado: {exc}")


def validate_cached() -> Optional[LicenseStatus]:
    """
    Try to authenticate from the local cache without user input.
    Returns a valid LicenseStatus if the cache is fresh, None otherwise.
    Used on startup to skip the login screen when the machine is already activated.
    """
    machine_id = get_machine_id()
    cached = _read_cache(machine_id)
    if not cached:
        return None
    data = cached.get("data", {})
    if not data.get("valid"):
        return None
    age_hours = (time.time() - cached["ts"]) / 3600
    # Accept within normal TTL or within grace period
    if age_hours < max(CACHE_TTL_HOURS, 72):
        ts = cached.get("ts", 0)
        act = data.get("activated_at") or (
            datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d") if ts else ""
        )
        return LicenseStatus(
            valid=True,
            client_name=data.get("client_name", ""),
            expires_at=data.get("expires_at", ""),
            activated_at=act,
            from_cache=True,
        )
    return None


def clear_cache() -> None:
    """Remove cached license (forces re-validation on next start)."""
    _CACHE_FILE.unlink(missing_ok=True)
