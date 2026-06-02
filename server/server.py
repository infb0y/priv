"""
Painel Gamer Pro — License Server
Flask + SQLite.  Deploy on any VPS.

Usage:
    pip install flask
    set ADMIN_KEY=sua-senha-secreta-aqui
    python server.py

Endpoints (all JSON):
    POST   /api/validate          — client validates key
    POST   /api/keys              — admin creates key
    GET    /api/keys              — admin lists keys
    DELETE /api/keys/<key_hash>   — admin revokes key
    PATCH  /api/keys/<key_hash>   — admin resets machine binding
"""
import hashlib
import hmac
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from flask import Flask, jsonify, request

# ── Config ─────────────────────────────────────────────────────────────────
ADMIN_KEY = os.environ.get("ADMIN_KEY", "troque-esta-senha-antes-de-usar")
DB_PATH   = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "license.db"))

app = Flask(__name__)


# ── Database ────────────────────────────────────────────────────────────────

def _get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db():
    with _get_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS keys (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                key             TEXT    UNIQUE NOT NULL,
                key_hash        TEXT    UNIQUE NOT NULL,
                client_name     TEXT    NOT NULL DEFAULT 'Cliente',
                notes           TEXT    DEFAULT '',
                created_at      TEXT    NOT NULL,
                expires_at      TEXT,
                machine_id      TEXT,
                is_active       INTEGER NOT NULL DEFAULT 1,
                last_validated  TEXT
            )
        """)
        db.commit()


# ── Key helpers ─────────────────────────────────────────────────────────────

_KEY_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no I, O, 0, 1 (ambiguous)


def _gen_key() -> str:
    """Return a key in format  XXXXX-XXXXX-XXXXX-XXXXX"""
    groups = [
        "".join(secrets.choice(_KEY_CHARS) for _ in range(5))
        for _ in range(4)
    ]
    return "-".join(groups)


def _hash_key(key: str) -> str:
    return hashlib.sha256(key.upper().encode()).hexdigest()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── Auth helper ─────────────────────────────────────────────────────────────

def _admin_ok() -> bool:
    provided = request.headers.get("X-Admin-Key", "")
    return hmac.compare_digest(provided, ADMIN_KEY)


# ── Routes ──────────────────────────────────────────────────────────────────

@app.route("/api/validate", methods=["POST"])
def validate():
    data = request.get_json(silent=True) or {}
    key        = str(data.get("key", "")).upper().strip()
    machine_id = str(data.get("machine_id", "")).strip()

    if not key or not machine_id:
        return jsonify({"valid": False, "error": "Dados incompletos"}), 400

    key_hash = _hash_key(key)

    with _get_db() as db:
        row = db.execute(
            "SELECT * FROM keys WHERE key_hash = ?", (key_hash,)
        ).fetchone()

        if not row:
            return jsonify({"valid": False, "error": "Chave não encontrada"})

        if not row["is_active"]:
            return jsonify({"valid": False, "error": "Chave revogada"})

        if row["expires_at"]:
            exp = datetime.fromisoformat(row["expires_at"])
            # Make exp timezone-aware if needed
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) > exp:
                return jsonify({"valid": False, "error": "Chave expirada"})

        existing_machine = row["machine_id"]

        if not existing_machine:
            # First activation — bind to this machine
            db.execute(
                "UPDATE keys SET machine_id=?, last_validated=? WHERE key_hash=?",
                (machine_id, _now_iso(), key_hash),
            )
            db.commit()
        elif existing_machine != machine_id:
            return jsonify({
                "valid": False,
                "error": "Chave vinculada a outro dispositivo.\n"
                         "Entre em contato com o suporte para transferência.",
            })
        else:
            db.execute(
                "UPDATE keys SET last_validated=? WHERE key_hash=?",
                (_now_iso(), key_hash),
            )
            db.commit()

        return jsonify({
            "valid":       True,
            "client_name": row["client_name"],
            "expires_at":  row["expires_at"] or "",
        })


@app.route("/api/keys", methods=["POST"])
def create_key():
    if not _admin_ok():
        return jsonify({"error": "Não autorizado"}), 401

    data        = request.get_json(silent=True) or {}
    client_name = str(data.get("client_name", "Cliente")).strip() or "Cliente"
    notes       = str(data.get("notes", "")).strip()
    days        = int(data.get("days", 365))

    key      = _gen_key()
    key_hash = _hash_key(key)
    now      = _now_iso()
    expires  = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat() if days > 0 else None

    with _get_db() as db:
        db.execute(
            "INSERT INTO keys (key, key_hash, client_name, notes, created_at, expires_at) "
            "VALUES (?,?,?,?,?,?)",
            (key, key_hash, client_name, notes, now, expires),
        )
        db.commit()

    return jsonify({
        "key":         key,
        "key_hash":    key_hash,
        "client_name": client_name,
        "expires_at":  expires,
    }), 201


@app.route("/api/keys", methods=["GET"])
def list_keys():
    if not _admin_ok():
        return jsonify({"error": "Não autorizado"}), 401

    with _get_db() as db:
        rows = db.execute(
            "SELECT * FROM keys ORDER BY created_at DESC"
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/keys/<key_hash>", methods=["DELETE"])
def revoke_key(key_hash: str):
    if not _admin_ok():
        return jsonify({"error": "Não autorizado"}), 401

    with _get_db() as db:
        db.execute(
            "UPDATE keys SET is_active=0 WHERE key_hash=?", (key_hash,)
        )
        db.commit()
    return jsonify({"ok": True})


@app.route("/api/keys/<key_hash>/reset-machine", methods=["PATCH"])
def reset_machine(key_hash: str):
    """Allow admin to unbind a key from its machine (for transfers)."""
    if not _admin_ok():
        return jsonify({"error": "Não autorizado"}), 401

    with _get_db() as db:
        db.execute(
            "UPDATE keys SET machine_id=NULL WHERE key_hash=?", (key_hash,)
        )
        db.commit()
    return jsonify({"ok": True})


@app.route("/api/keys/<key_hash>/reactivate", methods=["PATCH"])
def reactivate_key(key_hash: str):
    if not _admin_ok():
        return jsonify({"error": "Não autorizado"}), 401

    with _get_db() as db:
        db.execute(
            "UPDATE keys SET is_active=1 WHERE key_hash=?", (key_hash,)
        )
        db.commit()
    return jsonify({"ok": True})


@app.route("/api/health")
def health():
    return jsonify({"status": "ok", "product": "Painel Gamer Pro License Server"})


# ── Entry ───────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    _init_db()
    port = int(os.environ.get("PORT", 5000))
    print(f"[server] Iniciando na porta {port}")
    print(f"[server] ADMIN_KEY = {'***' if ADMIN_KEY != 'troque-esta-senha-antes-de-usar' else 'PADRÃO (TROQUE!)'}")
    app.run(host="0.0.0.0", port=port, debug=False)
