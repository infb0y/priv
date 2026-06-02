"""Game Booster panel — 5 boost options + process manager."""
import os
import threading
import tkinter.filedialog as fd

import customtkinter as ctk

from modules import system_control as sc
from modules import settings
from ui.widgets import C, SectionHeader


class _BoostCard(ctk.CTkFrame):
    """Single boost action card: icon, title, description, result, button."""

    def __init__(self, master, icon: str, title: str, desc: str,
                 color: str, command, **kwargs):
        super().__init__(master, fg_color=C["card"], corner_radius=14, **kwargs)

        # Icon + title row
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=14, pady=(14, 0))
        ctk.CTkLabel(
            hdr, text=icon,
            font=ctk.CTkFont("Segoe UI", 22),
            text_color=color,
        ).pack(side="left")
        ctk.CTkLabel(
            hdr, text=title,
            font=ctk.CTkFont("Segoe UI", 13, "bold"),
            text_color=C["text"],
        ).pack(side="left", padx=(8, 0))

        # Short description
        ctk.CTkLabel(
            self, text=desc,
            font=ctk.CTkFont("Segoe UI", 10),
            text_color=C["subtext"],
            anchor="w", justify="left",
        ).pack(fill="x", padx=14, pady=(6, 2))

        # Result label — hidden until first run
        self._result_lbl = ctk.CTkLabel(
            self, text="",
            font=ctk.CTkFont("Segoe UI", 10, "bold"),
            text_color=color,
            anchor="w",
        )
        self._result_lbl.pack(fill="x", padx=14, pady=(0, 4))

        # Execute button
        self._btn = ctk.CTkButton(
            self, text="Executar",
            height=32,
            fg_color=C["surface"], hover_color=color,
            font=ctk.CTkFont("Segoe UI", 11, "bold"),
            command=self._run,
        )
        self._btn.pack(fill="x", padx=14, pady=(0, 14))

        self._command = command
        self._color = color

    def _run(self):
        self._btn.configure(state="disabled", text="Executando...")
        self._result_lbl.configure(text="⏳ aguarde...", text_color=C["subtext"])

        def _work():
            try:
                result = self._command()
            except Exception as e:
                result = f"Erro: {e}"

            def _done():
                self._btn.configure(state="normal", text="Executar")
                self._result_lbl.configure(
                    text=f"✓  {result}", text_color=self._color
                )

            self.after(0, _done)

        threading.Thread(target=_work, daemon=True).start()


class _ProcessPriorityCard(ctk.CTkFrame):
    """Process Priority card with optional game name input."""

    _COLOR = C["yellow"]

    def __init__(self, master, **kwargs):
        super().__init__(master, fg_color=C["card"], corner_radius=14, **kwargs)

        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=14, pady=(14, 0))
        ctk.CTkLabel(hdr, text="⚙️", font=ctk.CTkFont("Segoe UI", 22),
                     text_color=self._COLOR).pack(side="left")
        ctk.CTkLabel(hdr, text="Prioridade de Processo",
                     font=ctk.CTkFont("Segoe UI", 13, "bold"),
                     text_color=C["text"]).pack(side="left", padx=(8, 0))

        ctk.CTkLabel(
            self,
            text="Digite o processo ou deixe vazio\npara detectar automaticamente",
            font=ctk.CTkFont("Segoe UI", 10),
            text_color=C["subtext"], anchor="w", justify="left",
        ).pack(fill="x", padx=14, pady=(6, 4))

        # Linha de entrada: campo + Auto + pasta
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(0, 4))

        self._entry = ctk.CTkEntry(
            row,
            placeholder_text="ex: jogo.exe  (vazio = detectar auto)",
            font=ctk.CTkFont("Segoe UI", 11),
            fg_color=C["surface"], border_color=C["border"],
            text_color=C["text"], height=32,
        )
        self._entry.pack(side="left", fill="x", expand=True)

        ctk.CTkButton(
            row, text="Auto",
            width=52, height=32,
            fg_color=C["surface2"], hover_color=C["border"],
            font=ctk.CTkFont("Segoe UI", 10),
            command=self._auto_fill,
        ).pack(side="left", padx=(6, 0))

        ctk.CTkButton(
            row, text="",
            width=32, height=32,
            fg_color=C["surface2"], hover_color=C["border"],
            text_color=C["text"],
            font=ctk.CTkFont("Segoe MDL2 Assets", 14),
            command=self._browse_exe,
        ).pack(side="left", padx=(4, 0))

        self._result_lbl = ctk.CTkLabel(
            self, text="", font=ctk.CTkFont("Segoe UI", 10, "bold"),
            text_color=self._COLOR, anchor="w",
        )
        self._result_lbl.pack(fill="x", padx=14, pady=(2, 4))

        self._btn = ctk.CTkButton(
            self, text="Executar", height=32,
            fg_color=C["surface"], hover_color=self._COLOR,
            font=ctk.CTkFont("Segoe UI", 11, "bold"),
            command=self._run,
        )
        self._btn.pack(fill="x", padx=14, pady=(0, 14))

        # Restaurar valor salvo
        saved = settings.get("process_priority_target", "")
        if saved:
            self._entry.insert(0, saved)

    def _auto_fill(self):
        procs = sc.get_process_list(limit=20)
        protected = sc._SYSTEM_WHITELIST | sc._SAFE_BG_WHITELIST
        for p in procs:
            name = p["name"].lower().replace(".exe", "")
            if name not in protected:
                self._entry.delete(0, "end")
                self._entry.insert(0, p["name"])
                return

    def _browse_exe(self):
        path = fd.askopenfilename(
            title="Selecionar processo (.exe)",
            filetypes=[("Executável", "*.exe"), ("Todos", "*.*")],
        )
        if path:
            self._entry.delete(0, "end")
            self._entry.insert(0, os.path.basename(path))

    def _run(self):
        game = self._entry.get().strip() or None
        settings.set("process_priority_target", game or "")
        self._btn.configure(state="disabled", text="Executando...")
        self._result_lbl.configure(text="⏳ aguarde...", text_color=C["subtext"])

        def _work():
            try:
                result = sc.set_process_priority(game)
            except Exception as e:
                result = f"Erro: {e}"

            def _done():
                self._btn.configure(state="normal", text="Executar")
                self._result_lbl.configure(text=f"✓  {result}", text_color=self._COLOR)

            self.after(0, _done)

        threading.Thread(target=_work, daemon=True).start()


class _BackgroundCleanerCard(ctk.CTkFrame):
    """Background Cleaner card with user-managed whitelist."""

    _COLOR = C["green"]

    def __init__(self, master, **kwargs):
        super().__init__(master, fg_color=C["card"], corner_radius=14, **kwargs)
        self._whitelist: set = set()

        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=14, pady=(14, 0))
        ctk.CTkLabel(hdr, text="🧹", font=ctk.CTkFont("Segoe UI", 22),
                     text_color=self._COLOR).pack(side="left")
        ctk.CTkLabel(hdr, text="Limpeza em Segundo Plano",
                     font=ctk.CTkFont("Segoe UI", 13, "bold"),
                     text_color=C["text"]).pack(side="left", padx=(8, 0))

        ctk.CTkLabel(
            self, text="Fecha browsers, launchers\ne apps em segundo plano",
            font=ctk.CTkFont("Segoe UI", 10),
            text_color=C["subtext"], anchor="w", justify="left",
        ).pack(fill="x", padx=14, pady=(6, 4))

        # Input row: entry + Add + Browse (inline — no separate label)
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(2, 4))

        self._entry = ctk.CTkEntry(
            row,
            placeholder_text="não fechar: ex: obs64.exe",
            font=ctk.CTkFont("Segoe UI", 11),
            fg_color=C["surface"], border_color=C["border"],
            text_color=C["text"], height=32,
        )
        self._entry.pack(side="left", fill="x", expand=True)
        self._entry.bind("<Return>", lambda _e: self._add_from_entry())

        ctk.CTkButton(
            row, text="+",
            width=32, height=32,
            fg_color=self._COLOR, hover_color="#16a34a",
            font=ctk.CTkFont("Segoe UI", 14, "bold"),
            command=self._add_from_entry,
        ).pack(side="left", padx=(4, 0))

        ctk.CTkButton(
            row, text="",
            width=32, height=32,
            fg_color=C["surface2"], hover_color=C["border"],
            text_color=C["text"],
            font=ctk.CTkFont("Segoe MDL2 Assets", 14),
            command=self._browse_exe,
        ).pack(side="left", padx=(4, 0))

        # Tags frame (chips showing whitelist items)
        self._tags = ctk.CTkFrame(self, fg_color="transparent")
        self._tags.pack(fill="x", padx=14, pady=(0, 2))

        self._result_lbl = ctk.CTkLabel(
            self, text="", font=ctk.CTkFont("Segoe UI", 10, "bold"),
            text_color=self._COLOR, anchor="w",
        )
        self._result_lbl.pack(fill="x", padx=14, pady=(2, 4))

        self._btn = ctk.CTkButton(
            self, text="Executar", height=32,
            fg_color=C["surface"], hover_color=self._COLOR,
            font=ctk.CTkFont("Segoe UI", 11, "bold"),
            command=self._run,
        )
        self._btn.pack(fill="x", padx=14, pady=(0, 14))

        # Restaurar whitelist salva
        for name in settings.get("bg_cleaner_whitelist", []):
            self._whitelist.add(name)
        if self._whitelist:
            self._refresh_tags()

    def _add_from_entry(self):
        name = self._entry.get().strip().lower().replace(".exe", "")
        if name:
            self._add(name)
        self._entry.delete(0, "end")

    def _browse_exe(self):
        path = fd.askopenfilename(
            title="Selecionar .exe para não fechar",
            filetypes=[("Executável", "*.exe"), ("Todos", "*.*")],
        )
        if path:
            self._add(os.path.basename(path).lower().replace(".exe", ""))

    def _add(self, name: str):
        if name and name not in self._whitelist:
            self._whitelist.add(name)
            self._refresh_tags()
            settings.set("bg_cleaner_whitelist", sorted(self._whitelist))

    def _remove(self, name: str):
        self._whitelist.discard(name)
        self._refresh_tags()
        settings.set("bg_cleaner_whitelist", sorted(self._whitelist))

    def _refresh_tags(self):
        for w in self._tags.winfo_children():
            w.destroy()
        for name in sorted(self._whitelist):
            chip = ctk.CTkFrame(self._tags, fg_color=C["surface2"], corner_radius=6)
            chip.pack(side="left", padx=(0, 4), pady=2)
            ctk.CTkLabel(chip, text=name,
                         font=ctk.CTkFont("Segoe UI", 9),
                         text_color=C["subtext"]).pack(side="left", padx=(7, 2), pady=3)
            ctk.CTkButton(chip, text="×",
                          width=16, height=16,
                          fg_color="transparent", hover_color=C["red"],
                          font=ctk.CTkFont("Segoe UI", 10, "bold"),
                          text_color=C["subtext"],
                          command=lambda n=name: self._remove(n),
                          ).pack(side="left", padx=(0, 4))

    def _run(self):
        extra_wl = set(self._whitelist)
        self._btn.configure(state="disabled", text="Executando...")
        self._result_lbl.configure(text="⏳ aguarde...", text_color=C["subtext"])

        def _work():
            try:
                result = sc.clean_background(extra_whitelist=extra_wl)
            except Exception as e:
                result = f"Erro: {e}"

            def _done():
                self._btn.configure(state="normal", text="Executar")
                self._result_lbl.configure(text=f"✓  {result}", text_color=self._COLOR)

            self.after(0, _done)

        threading.Thread(target=_work, daemon=True).start()


class BoosterPanel(ctk.CTkScrollableFrame):

    def __init__(self, master, **kwargs):
        super().__init__(master, fg_color=C["bg"],
                         scrollbar_button_color=C["surface"], **kwargs)
        self._proc_rows: list[tuple] = []
        self._build()
        self._refresh_procs()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _build(self):
        # ── Boost cards ─────────────────────────────────────────────────
        ctk.CTkLabel(
            self, text="OTIMIZAÇÕES RÁPIDAS",
            font=ctk.CTkFont("Segoe UI", 15, "bold"),
            text_color=C["text"],
        ).pack(anchor="w", padx=20, pady=(20, 10))

        _H = 172   # standard card height
        _H_L = 210  # taller cards that have an extra input row

        grid = ctk.CTkFrame(self, fg_color="transparent")
        grid.pack(fill="x", padx=20, pady=(0, 8))
        grid.columnconfigure((0, 1, 2), weight=1, uniform="bc")

        cards = [
            _BoostCard(grid, "🚀", "Aumentar FPS",
                       "Plano máximo, desativa DVR,\ntemporizador 0.5ms, animações desligadas",
                       C["accent"], sc.boost_fps),
            _BoostCard(grid, "📉", "Reduzir CPU",
                       "Fecha atualizadores, telemetria\ne sobreposições desnecessárias",
                       C["blue"], sc.reduce_cpu_usage),
            _BackgroundCleanerCard(grid),
            _ProcessPriorityCard(grid),
            _BoostCard(grid, "💾", "Limpador de Cache",
                       "Limpa temp, DNS, shaders\ne memória em espera",
                       C["red"], sc.clean_cache),
            _BoostCard(grid, "⌨️", "Reduzir Input Lag",
                       "Kernel timer: 500µs · mouse 1:1 sem aceleração\n"
                       "Nagle/TCP: ACK imediato sem buffer\n"
                       "Game DVR hooks off · menu delay 0ms",
                       C["yellow"], sc.reduce_input_lag),
        ]

        heights = [_H, _H, _H_L, _H_L, _H, 195]

        for i, (card, h) in enumerate(zip(cards, heights)):
            r, c = divmod(i, 3)
            card.configure(height=h)
            card.pack_propagate(False)
            card.grid(row=r, column=c, padx=6, pady=6, sticky="ew")

        # ── Process manager ─────────────────────────────────────────────
        ctk.CTkFrame(self, height=1, fg_color=C["border"]).pack(
            fill="x", padx=20, pady=(12, 12)
        )

        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=20, pady=(0, 4))
        SectionHeader(hdr, "GERENCIADOR DE PROCESSOS").pack(side="left")

        btn_row = ctk.CTkFrame(hdr, fg_color="transparent")
        btn_row.pack(side="right")

        self._ram_btn = ctk.CTkButton(
            btn_row, text="🧹 Limpar RAM",
            width=110, height=30,
            fg_color=C["blue"], hover_color="#1d4ed8",
            font=ctk.CTkFont("Segoe UI", 11),
            command=self._clean_ram,
        )
        self._ram_btn.pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            btn_row, text="Atualizar",
            width=90, height=30,
            fg_color=C["surface"], hover_color=C["surface2"],
            font=ctk.CTkFont("Segoe UI", 11),
            command=self._refresh_procs,
        ).pack(side="left")

        self._proc_status = ctk.CTkLabel(
            self, text="",
            font=ctk.CTkFont("Segoe UI", 10),
            text_color=C["subtext"],
        )
        self._proc_status.pack(anchor="w", padx=20)

        # Table header
        tbl_hdr = ctk.CTkFrame(self, fg_color=C["surface"], corner_radius=0)
        tbl_hdr.pack(fill="x", padx=20, pady=(4, 0))
        for col_i, (text, w) in enumerate([
            ("PROCESSO", 260), ("PID", 80), ("CPU %", 90), ("RAM (MB)", 110), ("ESTADO", 100)
        ]):
            ctk.CTkLabel(
                tbl_hdr, text=text,
                font=ctk.CTkFont("Segoe UI", 10, "bold"),
                text_color=C["subtext"],
                width=w, anchor="w",
            ).grid(row=0, column=col_i, padx=8, pady=6, sticky="w")

        # Scrollable process list
        self._proc_frame = ctk.CTkScrollableFrame(
            self, fg_color=C["card"],
            scrollbar_button_color=C["surface"],
            height=300,
            corner_radius=0,
        )
        self._proc_frame.pack(fill="both", expand=True, padx=20, pady=(0, 20))

    # ------------------------------------------------------------------
    # RAM cleaning
    # ------------------------------------------------------------------

    def _clean_ram(self):
        self._ram_btn.configure(state="disabled", text="Limpando...")

        def _work():
            freed = sc.clean_ram()
            def _done():
                self._ram_btn.configure(state="normal", text="🧹 Limpar RAM")
                self._proc_status.configure(
                    text=f"RAM liberada: ~{freed} MB", text_color=C["green"]
                )
            self.after(0, _done)

        threading.Thread(target=_work, daemon=True).start()

    # ------------------------------------------------------------------
    # Process list
    # ------------------------------------------------------------------

    def _refresh_procs(self):
        for w in self._proc_frame.winfo_children():
            w.destroy()
        self._proc_rows.clear()

        def _fetch():
            procs = sc.get_process_list(limit=60)
            suspended = set(n.lower() for n in sc.get_suspended_names())
            self.after(0, lambda: self._populate_procs(procs, suspended))

        threading.Thread(target=_fetch, daemon=True).start()

    def _populate_procs(self, procs: list, suspended: set):
        for w in self._proc_frame.winfo_children():
            w.destroy()
        self._proc_rows.clear()

        alt_colors = [C["card"], C["card2"]]
        for i, p in enumerate(procs):
            bg = alt_colors[i % 2]
            row = ctk.CTkFrame(self._proc_frame, fg_color=bg, corner_radius=0)
            row.pack(fill="x", pady=1)

            is_suspended = (p["name"].lower() in suspended or
                            p["name"].lower().replace(".exe", "") in suspended)
            name_color = C["yellow"] if is_suspended else C["text"]
            tag = " [suspenso]" if is_suspended else ""

            ctk.CTkLabel(row, text=p["name"] + tag,
                         font=ctk.CTkFont("Segoe UI", 11),
                         text_color=name_color, width=260, anchor="w",
                         ).grid(row=0, column=0, padx=8, pady=5, sticky="w")
            ctk.CTkLabel(row, text=str(p["pid"]),
                         font=ctk.CTkFont("Segoe UI", 11),
                         text_color=C["subtext"], width=80, anchor="w",
                         ).grid(row=0, column=1, padx=8, sticky="w")
            cpu_color = (C["red"] if p["cpu"] >= 50 else
                         C["yellow"] if p["cpu"] >= 20 else C["text"])
            ctk.CTkLabel(row, text=f"{p['cpu']:.1f}%",
                         font=ctk.CTkFont("Segoe UI", 11, "bold"),
                         text_color=cpu_color, width=90, anchor="w",
                         ).grid(row=0, column=2, padx=8, sticky="w")
            ctk.CTkLabel(row, text=f"{p['mem_mb']:.0f} MB",
                         font=ctk.CTkFont("Segoe UI", 11),
                         text_color=C["text"], width=110, anchor="w",
                         ).grid(row=0, column=3, padx=8, sticky="w")
            status_color = C["yellow"] if p["status"] == "stopped" else C["green"]
            ctk.CTkLabel(row, text=p["status"],
                         font=ctk.CTkFont("Segoe UI", 10),
                         text_color=status_color, width=100, anchor="w",
                         ).grid(row=0, column=4, padx=8, sticky="w")
