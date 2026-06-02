"""
Login screen — shown before the main app loads.
Validates the license key and calls back on success.
"""
import threading
import tkinter as tk
from typing import Callable

import customtkinter as ctk

from license import client as lic
from license.config import PRODUCT_NAME, PRODUCT_VERSION
from ui.widgets import C

# Key format: XXXXX-XXXXX-XXXXX-XXXXX
_KEY_LEN_RAW   = 20   # chars without dashes
_KEY_LEN_FULL  = 23   # chars with dashes  (XXXXX-XXXXX-XXXXX-XXXXX)
_KEY_GROUPS    = 4
_GROUP_SIZE    = 5


def _format_key(raw: str) -> str:
    """Auto-insert dashes as user types."""
    clean = raw.upper().replace("-", "").replace(" ", "")
    groups = [clean[i:i + _GROUP_SIZE] for i in range(0, len(clean), _GROUP_SIZE)]
    return "-".join(groups[:_KEY_GROUPS])


class LoginScreen(ctk.CTkToplevel):
    """
    Modal login window.
    Calls *on_success(client_name, expires_at)* when key is validated.
    Calls *on_fail()* when user closes without authenticating.
    """

    def __init__(
        self,
        master: ctk.CTk,
        on_success: Callable[[str, str, str], None],
        on_fail: Callable[[], None],
    ):
        super().__init__(master)
        self._on_success = on_success
        self._on_fail    = on_fail
        self._checking   = False

        self.title(f"{PRODUCT_NAME} — Ativação")
        self.geometry("520x480")
        self.resizable(False, False)
        self.configure(fg_color=C["bg"])

        # Block interaction with the parent until this window is resolved
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._handle_close)
        self.lift()
        self.focus_force()

        self._build()

    # ── Layout ────────────────────────────────────────────────────────

    def _build(self):
        # Logo area
        logo_frame = ctk.CTkFrame(self, fg_color="transparent")
        logo_frame.pack(pady=(40, 0))

        ctk.CTkLabel(
            logo_frame, text="⚡",
            font=ctk.CTkFont("Segoe UI", 52),
            text_color=C["accent"],
        ).pack()
        ctk.CTkLabel(
            logo_frame, text=PRODUCT_NAME.upper(),
            font=ctk.CTkFont("Segoe UI", 20, "bold"),
            text_color=C["text"],
        ).pack()
        ctk.CTkLabel(
            logo_frame, text=f"v{PRODUCT_VERSION}",
            font=ctk.CTkFont("Segoe UI", 11),
            text_color=C["subtext"],
        ).pack()

        # Separator
        ctk.CTkFrame(self, height=1, fg_color=C["border"]).pack(
            fill="x", padx=40, pady=24
        )

        # Key entry label
        ctk.CTkLabel(
            self,
            text="Digite sua chave de licença:",
            font=ctk.CTkFont("Segoe UI", 13),
            text_color=C["subtext"],
        ).pack()

        # Key input frame (has copy-paste handling)
        entry_frame = ctk.CTkFrame(self, fg_color=C["card"], corner_radius=12)
        entry_frame.pack(padx=40, pady=10, fill="x")

        self._key_var = tk.StringVar()
        self._key_var.trace_add("write", self._on_key_change)

        self._key_entry = ctk.CTkEntry(
            entry_frame,
            textvariable=self._key_var,
            placeholder_text="XXXXX-XXXXX-XXXXX-XXXXX",
            font=ctk.CTkFont("Courier New", 16, "bold"),
            height=52,
            fg_color=C["surface"],
            border_color=C["border"],
            text_color=C["text"],
            justify="center",
        )
        self._key_entry.pack(padx=12, pady=12, fill="x")
        self._key_entry.bind("<Return>", lambda _: self._activate())

        # Status label
        self._status_lbl = ctk.CTkLabel(
            self, text="",
            font=ctk.CTkFont("Segoe UI", 11),
            text_color=C["subtext"],
            wraplength=420,
        )
        self._status_lbl.pack(pady=(4, 0))

        # Activate button
        self._btn = ctk.CTkButton(
            self,
            text="ATIVAR SOFTWARE",
            height=48,
            font=ctk.CTkFont("Segoe UI", 14, "bold"),
            fg_color=C["accent"],
            hover_color=C["surface2"],
            text_color=C["bg"],
            command=self._activate,
        )
        self._btn.pack(padx=40, pady=(16, 0), fill="x")

        # Spinner (hidden initially)
        self._spinner = ctk.CTkProgressBar(
            self, mode="indeterminate",
            progress_color=C["accent"],
            fg_color=C["surface"],
        )

        # Footer
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(side="bottom", pady=16)

        ctk.CTkLabel(
            footer,
            text="Não tem uma licença?",
            font=ctk.CTkFont("Segoe UI", 10),
            text_color=C["subtext"],
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            footer,
            text="Adquirir no Discord",
            width=150, height=28,
            fg_color="#5865F2",
            hover_color="#4752C4",
            text_color="#ffffff",
            font=ctk.CTkFont("Segoe UI", 10, "bold"),
            command=lambda: __import__("webbrowser").open("https://discord.gg/EB97DbGdE"),
        ).pack(side="left")

    # ── Key auto-format ───────────────────────────────────────────────

    def _on_key_change(self, *_):
        if self._checking:
            return
        raw = self._key_var.get()
        formatted = _format_key(raw)
        if formatted != raw:
            pos = self._key_entry.index(tk.INSERT)
            self._key_var.set(formatted)
            # Restore cursor to end of current group
            self._key_entry.icursor(min(pos + formatted.count("-", 0, pos), len(formatted)))

    # ── Activation ────────────────────────────────────────────────────

    def _activate(self):
        if self._checking:
            return

        key = self._key_var.get().strip()
        clean = key.replace("-", "")
        if len(clean) < _KEY_LEN_RAW:
            self._set_status(
                f"A chave deve ter {_KEY_LEN_RAW} caracteres. ({len(clean)}/{_KEY_LEN_RAW})",
                C["yellow"],
            )
            return

        self._checking = True
        self._btn.configure(state="disabled", text="Verificando...")
        self._spinner.pack(padx=40, pady=(8, 0), fill="x")
        self._spinner.start()
        self._set_status("Conectando ao servidor de licenças...", C["subtext"])

        threading.Thread(target=self._do_validate, args=(key,), daemon=True).start()

    def _do_validate(self, key: str):
        result = lic.validate(key)
        self.after(0, lambda: self._handle_result(result))

    def _handle_result(self, result: lic.LicenseStatus):
        self._spinner.stop()
        self._spinner.pack_forget()
        self._checking = False

        if result.valid:
            self._btn.configure(
                text="✓  Licença válida! Abrindo...",
                fg_color=C["green"],
                state="disabled",
            )
            suffix = " (offline)" if result.from_cache else ""
            expires_txt = result.expires_at[:10] if result.expires_at else "Vitalícia"
            self._set_status(
                f"Bem-vindo, {result.client_name}!  Validade: {expires_txt}{suffix}",
                C["green"],
            )
            self.after(1200, lambda: self._finish_success(result))
        else:
            self._btn.configure(state="normal", text="ATIVAR SOFTWARE")
            self._set_status(result.error or "Chave inválida.", C["red"])
            self._key_entry.configure(border_color=C["red"])
            self.after(2000, lambda: self._key_entry.configure(border_color=C["border"]))

    def _finish_success(self, result: lic.LicenseStatus):
        self.grab_release()
        self.destroy()
        self._on_success(result.client_name, result.activated_at or "", result.expires_at or "")

    # ── Helpers ───────────────────────────────────────────────────────

    def _set_status(self, text: str, color: str):
        self._status_lbl.configure(text=text, text_color=color)

    def _handle_close(self):
        self.grab_release()
        self.destroy()
        self._on_fail()
