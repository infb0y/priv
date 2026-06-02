"""
Painel Admin — Gerenciamento de Chaves de Licença
Rode localmente (não distribua ao cliente).

Uso:
    set ADMIN_KEY=sua-senha-secreta-aqui
    set SERVER_URL=http://SEU-SERVIDOR:5000
    python admin_panel.py
"""
import os
import threading
import tkinter as tk
from datetime import datetime

import customtkinter as ctk
import requests

# ── Config ──────────────────────────────────────────────────────────────────
SERVER_URL = os.environ.get("SERVER_URL", "http://localhost:5000")
ADMIN_KEY  = os.environ.get("ADMIN_KEY",  "troque-esta-senha-antes-de-usar")

HEADERS = {"X-Admin-Key": ADMIN_KEY, "Content-Type": "application/json"}

# ── Colors (same palette as client) ─────────────────────────────────────────
C = {
    "bg":      "#0f0f17", "card":    "#1a1a2e", "card2":   "#16213e",
    "sidebar": "#13131f", "border":  "#2a2a45", "accent":  "#7c3aed",
    "blue":    "#3b82f6", "green":   "#22c55e", "yellow":  "#eab308",
    "red":     "#ef4444", "text":    "#e2e8f0", "subtext": "#94a3b8",
    "surface": "#252540", "surface2":"#2e2e50",
}

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


# ── API helpers ──────────────────────────────────────────────────────────────

def _api(method: str, path: str, **kwargs):
    url = f"{SERVER_URL}{path}"
    try:
        resp = requests.request(method, url, headers=HEADERS, timeout=8, **kwargs)
        resp.raise_for_status()
        return resp.json(), None
    except requests.exceptions.ConnectionError:
        return None, "Sem conexão com o servidor"
    except requests.exceptions.HTTPError as e:
        try:
            msg = e.response.json().get("error", str(e))
        except Exception:
            msg = str(e)
        return None, msg
    except Exception as e:
        return None, str(e)


# ── Admin App ────────────────────────────────────────────────────────────────

class AdminPanel(ctk.CTk):

    def __init__(self):
        super().__init__()
        self.title("Admin — Painel Gamer Pro")
        self.geometry("1100x720")
        self.minsize(900, 600)
        self.configure(fg_color=C["bg"])
        self._key_rows: list[dict] = []
        self._build()
        self._load_keys()

    # ── Layout ────────────────────────────────────────────────────────

    def _build(self):
        # ── Header ───────────────────────────────────────────────────
        hdr = ctk.CTkFrame(self, fg_color=C["sidebar"], corner_radius=0, height=56)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        ctk.CTkLabel(
            hdr, text="⚡  ADMIN — PAINEL GAMER PRO",
            font=ctk.CTkFont("Segoe UI", 15, "bold"),
            text_color=C["accent"],
        ).pack(side="left", padx=20, pady=14)

        self._conn_lbl = ctk.CTkLabel(
            hdr, text=f"Servidor: {SERVER_URL}",
            font=ctk.CTkFont("Segoe UI", 10),
            text_color=C["subtext"],
        )
        self._conn_lbl.pack(side="right", padx=20)

        # ── Create key form ───────────────────────────────────────────
        form = ctk.CTkFrame(self, fg_color=C["card"], corner_radius=12)
        form.pack(fill="x", padx=20, pady=(16, 0))

        ctk.CTkLabel(form, text="CRIAR NOVA CHAVE",
                     font=ctk.CTkFont("Segoe UI", 12, "bold"),
                     text_color=C["text"]).grid(row=0, column=0, columnspan=5,
                                                sticky="w", padx=16, pady=(12, 6))

        ctk.CTkLabel(form, text="Cliente:", text_color=C["subtext"],
                     font=ctk.CTkFont("Segoe UI", 11)).grid(row=1, column=0, padx=(16, 4), pady=10)
        self._name_entry = ctk.CTkEntry(form, width=200, placeholder_text="Nome do cliente",
                                        fg_color=C["surface"], border_color=C["border"])
        self._name_entry.grid(row=1, column=1, padx=4, pady=10)

        ctk.CTkLabel(form, text="Duração (dias):", text_color=C["subtext"],
                     font=ctk.CTkFont("Segoe UI", 11)).grid(row=1, column=2, padx=(16, 4), pady=10)
        self._days_entry = ctk.CTkEntry(form, width=80, placeholder_text="365",
                                        fg_color=C["surface"], border_color=C["border"])
        self._days_entry.insert(0, "365")
        self._days_entry.grid(row=1, column=3, padx=4, pady=10)

        ctk.CTkLabel(form, text="Notas:", text_color=C["subtext"],
                     font=ctk.CTkFont("Segoe UI", 11)).grid(row=1, column=4, padx=(16, 4), pady=10)
        self._notes_entry = ctk.CTkEntry(form, width=200, placeholder_text="Opcional",
                                         fg_color=C["surface"], border_color=C["border"])
        self._notes_entry.grid(row=1, column=5, padx=4, pady=10)

        ctk.CTkButton(
            form, text="+ CRIAR CHAVE",
            width=140, height=36,
            fg_color=C["green"], hover_color="#16a34a",
            font=ctk.CTkFont("Segoe UI", 12, "bold"),
            command=self._create_key,
        ).grid(row=1, column=6, padx=(12, 16), pady=10)

        # Result / last created key
        result_row = ctk.CTkFrame(form, fg_color="transparent")
        result_row.grid(row=2, column=0, columnspan=7, padx=16, pady=(0, 12), sticky="w")

        self._result_lbl = ctk.CTkLabel(
            result_row, text="",
            font=ctk.CTkFont("Segoe UI", 12, "bold"),
            text_color=C["green"],
        )
        self._result_lbl.pack(side="left")

        self._copy_created_btn = ctk.CTkButton(
            result_row, text="📋 Copiar chave",
            width=130, height=30,
            fg_color=C["blue"], hover_color="#1d4ed8",
            font=ctk.CTkFont("Segoe UI", 11, "bold"),
            command=self._copy_last_key,
        )
        # Hidden until a key is created
        self._last_created_key = ""

        # ── Table header ──────────────────────────────────────────────
        tbl_hdr = ctk.CTkFrame(self, fg_color=C["surface2"], corner_radius=0, height=32)
        tbl_hdr.pack(fill="x", padx=20, pady=(12, 0))
        tbl_hdr.pack_propagate(False)

        cols = [("CHAVE", 200), ("CLIENTE", 150), ("CRIADA EM", 120),
                ("EXPIRA EM", 120), ("MÁQUINA", 80), ("STATUS", 80), ("AÇÕES", 240)]
        for i, (label, w) in enumerate(cols):
            ctk.CTkLabel(tbl_hdr, text=label, width=w,
                         font=ctk.CTkFont("Segoe UI", 10, "bold"),
                         text_color=C["subtext"], anchor="w",
                         ).pack(side="left", padx=(10 if i == 0 else 4, 0), pady=4)

        # ── Scrollable key list ───────────────────────────────────────
        self._list_frame = ctk.CTkScrollableFrame(
            self, fg_color=C["card"], corner_radius=0,
            scrollbar_button_color=C["surface"],
        )
        self._list_frame.pack(fill="both", expand=True, padx=20, pady=(0, 16))

        # Refresh button
        ctk.CTkButton(
            self, text="↻  Atualizar lista",
            width=140, height=32,
            fg_color=C["surface"], hover_color=C["surface2"],
            font=ctk.CTkFont("Segoe UI", 11),
            command=self._load_keys,
        ).pack(anchor="e", padx=20, pady=(0, 16))

    # ── Key list ──────────────────────────────────────────────────────

    def _load_keys(self):
        def _work():
            data, err = _api("GET", "/api/keys")
            self.after(0, lambda: self._render_keys(data, err))
        threading.Thread(target=_work, daemon=True).start()

    def _render_keys(self, keys, err):
        for w in self._list_frame.winfo_children():
            w.destroy()

        if err:
            ctk.CTkLabel(self._list_frame, text=f"Erro: {err}",
                         text_color=C["red"],
                         font=ctk.CTkFont("Segoe UI", 12)).pack(pady=20)
            return

        if not keys:
            ctk.CTkLabel(self._list_frame, text="Nenhuma chave criada ainda.",
                         text_color=C["subtext"],
                         font=ctk.CTkFont("Segoe UI", 12)).pack(pady=20)
            return

        alt = [C["card"], C["card2"]]
        for i, k in enumerate(keys):
            row = ctk.CTkFrame(self._list_frame, fg_color=alt[i % 2], corner_radius=0)
            row.pack(fill="x", pady=1)

            is_active = bool(k.get("is_active", 1))
            status_color = C["green"] if is_active else C["red"]
            status_text  = "Ativo" if is_active else "Revogado"
            has_machine  = bool(k.get("machine_id"))

            def _fmt_date(s):
                if not s:
                    return "Vitalício"
                try:
                    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
                    return dt.strftime("%d/%m/%Y")
                except Exception:
                    return s[:10]

            # Key (monospace)
            ctk.CTkLabel(row, text=k.get("key", "?"), width=200,
                         font=ctk.CTkFont("Courier New", 11, "bold"),
                         text_color=C["accent"], anchor="w",
                         ).pack(side="left", padx=10)
            ctk.CTkLabel(row, text=k.get("client_name", "?"), width=150,
                         font=ctk.CTkFont("Segoe UI", 11),
                         text_color=C["text"], anchor="w",
                         ).pack(side="left", padx=4)
            ctk.CTkLabel(row, text=_fmt_date(k.get("created_at", "")), width=120,
                         font=ctk.CTkFont("Segoe UI", 11),
                         text_color=C["subtext"], anchor="w",
                         ).pack(side="left", padx=4)
            ctk.CTkLabel(row, text=_fmt_date(k.get("expires_at", "")), width=120,
                         font=ctk.CTkFont("Segoe UI", 11),
                         text_color=C["text"], anchor="w",
                         ).pack(side="left", padx=4)
            ctk.CTkLabel(row, text="✓" if has_machine else "—", width=80,
                         font=ctk.CTkFont("Segoe UI", 11),
                         text_color=C["green"] if has_machine else C["subtext"], anchor="w",
                         ).pack(side="left", padx=4)
            ctk.CTkLabel(row, text=status_text, width=80,
                         font=ctk.CTkFont("Segoe UI", 11, "bold"),
                         text_color=status_color, anchor="w",
                         ).pack(side="left", padx=4)

            # Action buttons
            btn_frame = ctk.CTkFrame(row, fg_color="transparent")
            btn_frame.pack(side="left", padx=4)

            kv = k.get("key", "")
            kh = k.get("key_hash", "")

            # Copy button — always visible
            copy_btn = ctk.CTkButton(
                btn_frame, text="📋",
                width=32, height=24,
                fg_color=C["surface"], hover_color=C["blue"],
                font=ctk.CTkFont("Segoe UI", 12),
                command=lambda b=None, key=kv: self._copy_to_clipboard(key, b),
            )
            copy_btn.configure(command=lambda b=copy_btn, key=kv: self._copy_to_clipboard(key, b))
            copy_btn.pack(side="left", padx=2)

            if is_active:
                ctk.CTkButton(
                    btn_frame, text="Revogar",
                    width=70, height=24,
                    fg_color=C["red"], hover_color="#b91c1c",
                    font=ctk.CTkFont("Segoe UI", 10),
                    command=lambda h=kh: self._revoke(h),
                ).pack(side="left", padx=2)
            else:
                ctk.CTkButton(
                    btn_frame, text="Reativar",
                    width=70, height=24,
                    fg_color=C["green"], hover_color="#16a34a",
                    font=ctk.CTkFont("Segoe UI", 10),
                    command=lambda h=kh: self._reactivate(h),
                ).pack(side="left", padx=2)

            if has_machine:
                ctk.CTkButton(
                    btn_frame, text="Reset PC",
                    width=70, height=24,
                    fg_color=C["yellow"], hover_color="#a16207",
                    font=ctk.CTkFont("Segoe UI", 10),
                    command=lambda h=kh: self._reset_machine(h),
                ).pack(side="left", padx=2)

    # ── Actions ───────────────────────────────────────────────────────

    def _create_key(self):
        client_name = self._name_entry.get().strip() or "Cliente"
        notes       = self._notes_entry.get().strip()
        try:
            days = int(self._days_entry.get().strip() or "365")
        except ValueError:
            days = 365

        self._result_lbl.configure(text="Criando...", text_color=C["yellow"])

        def _work():
            data, err = _api("POST", "/api/keys", json={
                "client_name": client_name,
                "notes": notes,
                "days": days,
            })
            if err:
                self.after(0, lambda: self._result_lbl.configure(
                    text=f"Erro: {err}", text_color=C["red"]))
                self.after(0, self._copy_created_btn.pack_forget)
            else:
                key = data.get("key", "?")
                def _show(k=key):
                    self._last_created_key = k
                    self._result_lbl.configure(
                        text=f"✓  Chave criada:  {k}",
                        text_color=C["green"],
                    )
                    self._copy_created_btn.configure(text="📋 Copiar chave")
                    self._copy_created_btn.pack(side="left", padx=(12, 0))
                self.after(0, _show)
                self.after(0, self._load_keys)

        threading.Thread(target=_work, daemon=True).start()

    def _copy_to_clipboard(self, key: str, btn=None):
        """Copy key to clipboard and briefly flash the button."""
        self.clipboard_clear()
        self.clipboard_append(key)
        self.update()
        if btn:
            btn.configure(text="✓", fg_color=C["green"])
            self.after(1500, lambda: btn.configure(text="📋", fg_color=C["surface"]))

    def _copy_last_key(self):
        if self._last_created_key:
            self.clipboard_clear()
            self.clipboard_append(self._last_created_key)
            self.update()
            self._copy_created_btn.configure(text="✓ Copiado!", fg_color=C["green"])
            self.after(1500, lambda: self._copy_created_btn.configure(
                text="📋 Copiar chave", fg_color=C["blue"]
            ))

    def _revoke(self, key_hash: str):
        def _work():
            _api("DELETE", f"/api/keys/{key_hash}")
            self.after(0, self._load_keys)
        threading.Thread(target=_work, daemon=True).start()

    def _reactivate(self, key_hash: str):
        def _work():
            _api("PATCH", f"/api/keys/{key_hash}/reactivate")
            self.after(0, self._load_keys)
        threading.Thread(target=_work, daemon=True).start()

    def _reset_machine(self, key_hash: str):
        def _work():
            _api("PATCH", f"/api/keys/{key_hash}/reset-machine")
            self.after(0, self._load_keys)
        threading.Thread(target=_work, daemon=True).start()


# ── Entry ────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = AdminPanel()
    app.mainloop()
