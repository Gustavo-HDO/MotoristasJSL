"""Componentes reutilizáveis: campo de data com calendário e base de diálogo."""
from __future__ import annotations

import calendar
import tkinter as tk
from datetime import date
from tkinter import ttk

from .core import para_data
from .tema import BG, BORDA, PRIMARIA, SUAVE, SUPERFICIE, TEXTO

MESES = ("Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto",
         "Setembro", "Outubro", "Novembro", "Dezembro")
DIAS_SEMANA = ("D", "S", "T", "Q", "Q", "S", "S")


class Calendario(tk.Toplevel):
    """Calendário suspenso. Chama ``ao_escolher(date)`` no clique de um dia."""

    def __init__(self, master, inicial: date | None, ao_escolher) -> None:
        super().__init__(master)
        self.overrideredirect(True)
        self.configure(bg=BORDA, padx=1, pady=1)
        self.ao_escolher = ao_escolher
        self.selecionada = inicial
        base = inicial or date.today()
        self.ano, self.mes = base.year, base.month
        self.corpo = tk.Frame(self, bg=SUPERFICIE, padx=8, pady=8)
        self.corpo.pack()
        self._desenhar()
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<FocusOut>", self._perdeu_foco)
        self.after(10, self.focus_force)

    def _perdeu_foco(self, _e) -> None:
        # Fecha quando o foco vai para fora do calendário.
        def checar():
            if not self.winfo_exists():
                return
            foco = self.focus_get()
            if foco is None or not str(foco).startswith(str(self)):
                self.destroy()
        self.after(80, checar)

    def _navegar(self, delta: int) -> None:
        total = self.ano * 12 + self.mes - 1 + delta
        self.ano, self.mes = divmod(total, 12)
        self.mes += 1
        self._desenhar()

    def _desenhar(self) -> None:
        for w in self.corpo.winfo_children():
            w.destroy()
        topo = tk.Frame(self.corpo, bg=SUPERFICIE)
        topo.grid(row=0, column=0, columnspan=7, sticky="we", pady=(0, 6))
        estilo_nav = dict(bg=SUPERFICIE, fg=TEXTO, relief="flat", bd=0, padx=8,
                          activebackground="#E9EEF5", cursor="hand2")
        tk.Button(topo, text="‹", command=lambda: self._navegar(-1), **estilo_nav).pack(side="left")
        tk.Label(topo, text=f"{MESES[self.mes - 1]} {self.ano}", bg=SUPERFICIE, fg=TEXTO,
                 font=("Segoe UI", 10, "bold")).pack(side="left", expand=True)
        tk.Button(topo, text="›", command=lambda: self._navegar(1), **estilo_nav).pack(side="right")
        for i, d in enumerate(DIAS_SEMANA):
            tk.Label(self.corpo, text=d, bg=SUPERFICIE, fg=SUAVE, width=3).grid(row=1, column=i)
        hoje = date.today()
        cal = calendar.Calendar(firstweekday=6)  # domingo
        for lin, semana in enumerate(cal.monthdayscalendar(self.ano, self.mes), start=2):
            for col, dia in enumerate(semana):
                if not dia:
                    continue
                d = date(self.ano, self.mes, dia)
                escolhida = d == self.selecionada
                b = tk.Button(
                    self.corpo, text=str(dia), width=3, relief="flat", bd=0, cursor="hand2",
                    bg=PRIMARIA if escolhida else SUPERFICIE,
                    fg="white" if escolhida else (PRIMARIA if d == hoje else TEXTO),
                    font=("Segoe UI", 9, "bold" if d == hoje else "normal"),
                    activebackground="#DCE7F5", command=lambda d=d: self._escolher(d))
                b.grid(row=lin, column=col, padx=1, pady=1)
        rodape = tk.Frame(self.corpo, bg=SUPERFICIE)
        rodape.grid(row=9, column=0, columnspan=7, sticky="we", pady=(6, 0))
        tk.Button(rodape, text="Hoje", command=lambda: self._escolher(hoje), relief="flat",
                  bg=SUPERFICIE, fg=PRIMARIA, cursor="hand2", bd=0).pack(side="left")

    def _escolher(self, d: date) -> None:
        self.ao_escolher(d)
        self.destroy()


class CampoData(ttk.Frame):
    """Campo dd/mm/aaaa com botão de calendário."""

    def __init__(self, master, valor: date | None = None, ao_mudar=None) -> None:
        super().__init__(master)
        self.ao_mudar = ao_mudar
        self.var = tk.StringVar(value=valor.strftime("%d/%m/%Y") if valor else "")
        self.entrada = ttk.Entry(self, textvariable=self.var, width=12)
        self.entrada.pack(side="left")
        self.botao = ttk.Button(self, text="📅", width=3, command=self.abrir_calendario,
                                style="Icone.TButton")
        self.botao.pack(side="left", padx=(4, 0))
        self.entrada.bind("<KeyRelease>", lambda e: self._notificar(manual=True))
        self.entrada.bind("<FocusOut>", lambda e: self._formatar())
        self.entrada.bind("<Alt-Down>", lambda e: self.abrir_calendario())

    def get(self) -> date | None:
        conv = para_data(self.var.get().strip())
        return conv[0] if conv and not conv[1] else None

    def set(self, d: date | None, notificar: bool = False) -> None:
        self.var.set(d.strftime("%d/%m/%Y") if d else "")
        if notificar:
            self._notificar(manual=False)

    def _formatar(self) -> None:
        if d := self.get():
            self.var.set(d.strftime("%d/%m/%Y"))

    def _notificar(self, manual: bool) -> None:
        if self.ao_mudar:
            self.ao_mudar(self, manual)

    def abrir_calendario(self) -> None:
        def escolher(d: date) -> None:
            self.set(d)
            self._notificar(manual=True)
            self.entrada.focus_set()

        cal = Calendario(self, self.get(), escolher)
        cal.update_idletasks()
        x = self.entrada.winfo_rootx()
        y = self.entrada.winfo_rooty() + self.entrada.winfo_height() + 2
        cal.geometry(f"+{x}+{y}")


class Dialogo(tk.Toplevel):
    """Janela modal centralizada sobre a principal."""

    def __init__(self, master, titulo: str) -> None:
        super().__init__(master)
        self.withdraw()
        self.title(titulo)
        self.configure(bg=BG)
        self.transient(master)
        self.resizable(False, False)
        self.resultado = None
        self.corpo = ttk.Frame(self, padding=20)
        self.corpo.pack(fill="both", expand=True)
        self.rodape = ttk.Frame(self, padding=(20, 0, 20, 16))
        self.rodape.pack(fill="x")
        self.bind("<Escape>", lambda e: self.destroy())

    def exibir(self) -> object:
        self.update_idletasks()
        m = self.master.winfo_toplevel()
        x = m.winfo_rootx() + (m.winfo_width() - self.winfo_reqwidth()) // 2
        y = m.winfo_rooty() + (m.winfo_height() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.deiconify()
        self.grab_set()
        self.focus_set()
        self.wait_window()
        return self.resultado
