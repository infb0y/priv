"""Power & Cooling panel — power plans, Game Mode, HAGS."""
import subprocess
import threading

import customtkinter as ctk

from modules import system_control as sc
from ui.widgets import C, SectionHeader, ToggleRow


class PowerPanel(ctk.CTkScrollableFrame):

    def __init__(self, master, **kwargs):
        super().__init__(master, fg_color=C["bg"],
                         scrollbar_button_color=C["surface"], **kwargs)
        self._plan_buttons: dict[str, ctk.CTkButton] = {}
        self._build()
        self._load_current_state()

    # ------------------------------------------------------------------

    def _build(self):
        SectionHeader(self, "PLANO DE ENERGIA").pack(anchor="w", padx=20, pady=(20, 8))

        plan_frame = ctk.CTkFrame(self, fg_color=C["card"], corner_radius=14)
        plan_frame.pack(fill="x", padx=20, pady=(0, 16))

        plans = [
            ("economy",     "Economia",           "Reduz consumo — para notebooks na bateria",       C["green"]),
            ("balanced",    "Balanceado",          "Padrão do Windows — equilibra desempenho e energia", C["blue"]),
            ("performance", "Alto Desempenho",     "Prioriza CPU e GPU — ideal para jogos",           C["accent"]),
            ("ultimate",    "Desempenho Máximo",   "Remove todos os limites de clock",                C["red"]),
        ]

        for key, label, desc, color in plans:
            row = ctk.CTkFrame(plan_frame, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=6)

            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="both", expand=True)
            ctk.CTkLabel(info, text=label,
                         font=ctk.CTkFont("Segoe UI", 13, "bold"),
                         text_color=C["text"], anchor="w").pack(fill="x")
            ctk.CTkLabel(info, text=desc,
                         font=ctk.CTkFont("Segoe UI", 10),
                         text_color=C["subtext"], anchor="w").pack(fill="x")

            btn = ctk.CTkButton(
                row, text="Ativar",
                width=110, height=34,
                fg_color=C["surface"], hover_color=color,
                font=ctk.CTkFont("Segoe UI", 11, "bold"),
                command=lambda k=key, c=color: self._set_plan(k, c),
            )
            btn.pack(side="right")
            self._plan_buttons[key] = btn

        # Active plan indicator
        self._plan_lbl = ctk.CTkLabel(
            plan_frame,
            text="Plano atual: carregando...",
            font=ctk.CTkFont("Segoe UI", 11),
            text_color=C["yellow"],
        )
        self._plan_lbl.pack(pady=(4, 14))

        # ── Windows toggles ───────────────────────────────────────────────
        SectionHeader(self, "OTIMIZAÇÕES WINDOWS").pack(anchor="w", padx=20, pady=(8, 8))

        toggles = ctk.CTkFrame(self, fg_color="transparent")
        toggles.pack(fill="x", padx=20)

        self._gm_row = ToggleRow(
            toggles,
            "Modo de Jogo (Game Mode)",
            "Aloca recursos de CPU e GPU para o jogo em foco",
            command=self._toggle_game_mode,
        )
        self._gm_row.pack(fill="x", pady=5)

        self._hags_row = ToggleRow(
            toggles,
            "Hardware-Accelerated GPU Scheduling (HAGS)",
            "Reduz latência de GPU — requer reinicialização para aplicar",
            command=self._toggle_hags,
        )
        self._hags_row.pack(fill="x", pady=5)

        # ── Note ─────────────────────────────────────────────────────────
        note = ctk.CTkFrame(self, fg_color="#1a1a0d", corner_radius=10,
                            border_width=1, border_color=C["yellow"])
        note.pack(fill="x", padx=20, pady=16)
        ctk.CTkLabel(
            note,
            text="⚠️  Nota: HAGS requer reinicialização do Windows para ter efeito.\n"
                 "Plano 'Desempenho Máximo' pode não aparecer em alguns sistemas — o Windows instala automaticamente.",
            font=ctk.CTkFont("Segoe UI", 10),
            text_color=C["yellow"],
            justify="left",
            wraplength=680,
        ).pack(padx=16, pady=10, anchor="w")

        # ── Fan / Resfriamento ────────────────────────────────────────────
        SectionHeader(self, "RESFRIAMENTO").pack(anchor="w", padx=20, pady=(4, 8))

        fan_card = ctk.CTkFrame(self, fg_color=C["card"], corner_radius=14)
        fan_card.pack(fill="x", padx=20, pady=(0, 20))

        ctk.CTkLabel(
            fan_card,
            text="Controle de velocidade de ventoinhas",
            font=ctk.CTkFont("Segoe UI", 13, "bold"),
            text_color=C["text"],
        ).pack(anchor="w", padx=16, pady=(14, 2))
        ctk.CTkLabel(
            fan_card,
            text="O controle de fan speed depende do fabricante (MSI Center, ASUS Armoury Crate, "
                 "Gigabyte Control Center, Dell Command Configure etc.). "
                 "Clique no botão abaixo para abrir o app do seu fabricante.",
            font=ctk.CTkFont("Segoe UI", 10),
            text_color=C["subtext"],
            wraplength=680,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 8))

        btn_row = ctk.CTkFrame(fan_card, fg_color="transparent")
        btn_row.pack(anchor="w", padx=16, pady=(0, 14))

        fan_apps = [
            ("MSI Center",        "msicenter"),
            ("ASUS Armoury Crate","armourycrate"),
            ("Gigabyte CC",       "gigabytecontrolcenter"),
        ]
        for label, exe in fan_apps:
            ctk.CTkButton(
                btn_row, text=label,
                width=130, height=32,
                fg_color=C["surface"], hover_color=C["surface2"],
                font=ctk.CTkFont("Segoe UI", 11),
                command=lambda e=exe: self._open_app(e),
            ).pack(side="left", padx=4)

        self._fan_status = ctk.CTkLabel(
            fan_card, text="",
            font=ctk.CTkFont("Segoe UI", 10),
            text_color=C["subtext"],
        )
        self._fan_status.pack(anchor="w", padx=16, pady=(0, 8))

    # ------------------------------------------------------------------

    def _load_current_state(self):
        def _work():
            plan = sc.get_active_power_plan()
            gm = sc.get_game_mode()
            hags = sc.get_hags_status()

            def _apply():
                self._highlight_plan(plan)
                self._gm_row.set(gm)
                self._hags_row.set(hags)

            self.after(0, _apply)

        threading.Thread(target=_work, daemon=True).start()

    def _set_plan(self, plan_key: str, color: str):
        for k, btn in self._plan_buttons.items():
            btn.configure(fg_color=C["surface"])
        self._plan_buttons[plan_key].configure(fg_color=color, text="Aplicando...")

        def _work():
            ok = sc.set_power_plan(plan_key)

            def _done():
                label = sc.get_plan_label(plan_key)
                if ok:
                    self._plan_lbl.configure(
                        text=f"Plano atual: {label}", text_color=C["green"]
                    )
                else:
                    self._plan_lbl.configure(
                        text=f"Falha ao aplicar '{label}' — tente como Administrador",
                        text_color=C["red"],
                    )
                self._highlight_plan(plan_key if ok else sc.get_active_power_plan())

            self.after(0, _done)

        threading.Thread(target=_work, daemon=True).start()

    def _highlight_plan(self, plan_key: str):
        colors = {
            "economy": C["green"], "balanced": C["blue"],
            "performance": C["accent"], "ultimate": C["red"],
        }
        for k, btn in self._plan_buttons.items():
            c = colors.get(k, C["surface"])
            if k == plan_key:
                btn.configure(fg_color=c, text="✓ Ativo")
            else:
                btn.configure(fg_color=C["surface"], text="Ativar")
        label = sc.get_plan_label(plan_key)
        self._plan_lbl.configure(text=f"Plano atual: {label}", text_color=C["yellow"])

    def _toggle_game_mode(self):
        enable = self._gm_row.get()
        threading.Thread(target=sc.set_game_mode, args=(enable,), daemon=True).start()

    def _toggle_hags(self):
        enable = self._hags_row.get()
        threading.Thread(target=sc.set_hags, args=(enable,), daemon=True).start()

    def _open_app(self, exe: str):
        try:
            subprocess.Popen(
                [exe + ".exe"],
                creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
            )
        except Exception:
            self._fan_status.configure(
                text=f"Não encontrado: {exe}.exe — instale o app do fabricante",
                text_color=C["red"],
            )
