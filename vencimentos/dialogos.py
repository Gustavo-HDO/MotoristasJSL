"""Janelas de WhatsApp, renovação e lista de renovações."""
from __future__ import annotations

import tkinter as tk
import webbrowser
from datetime import date
from tkinter import font as tkfont, messagebox, ttk

from . import NOME_APP
from .core import DOC_POR_CHAVE, Alerta, Pendencia, descrever_prazo
from .renovacoes import VALIDADE_MESES, Renovacao, sugerir_vencimento
from .tema import BORDA, ERRO, SUAVE, SUPERFICIE, TEXTO
from .whatsapp import formatar_telefone, link_whatsapp, montar_mensagem, normalizar_telefone
from .widgets import CampoData, Dialogo


# --------------------------------------------------------------------- WhatsApp
class DialogoWhatsApp(Dialogo):
    """Escolhe o destinatário, mostra a mensagem pronta (editável) e abre o WhatsApp."""

    def __init__(self, master, alerta: Alerta, destino_preferido: str = "motorista") -> None:
        super().__init__(master, "Enviar mensagem no WhatsApp")
        self.alerta = alerta
        r = alerta.registro
        self.opcoes = {
            "motorista": (r.nome, normalizar_telefone(r.contato), r.contato),
            "proprietario": (r.proprietario, normalizar_telefone(r.contato_proprietario),
                             r.contato_proprietario),
        }
        validos = [k for k, (_, num, _) in self.opcoes.items() if num]
        if destino_preferido not in validos and validos:
            destino_preferido = validos[0]
        self.var_destino = tk.StringVar(value=destino_preferido)

        negrito = tkfont.Font(family="Segoe UI", size=11, weight="bold")
        ttk.Label(self.corpo, text=alerta.rotulo.title(), font=negrito).pack(anchor="w")
        sub = f"Placa {r.placa} · " if r.placa else ""
        ttk.Label(self.corpo, text=f"{sub}{r.operacao}", style="Suave.TLabel").pack(anchor="w")

        ttk.Label(self.corpo, text="Enviar para").pack(anchor="w", pady=(16, 4))
        rotulos = {"motorista": "Motorista", "proprietario": "Proprietário"}
        for chave, (nome, numero, bruto) in self.opcoes.items():
            if numero:
                detalhe = f"{rotulos[chave]} — {nome.title() or 'sem nome'} · " \
                          f"{formatar_telefone(numero)}"
            elif bruto:
                detalhe = f"{rotulos[chave]} — número inválido na planilha ({bruto})"
            else:
                detalhe = f"{rotulos[chave]} — sem número na planilha"
            rb = ttk.Radiobutton(self.corpo, text=detalhe, value=chave,
                                 variable=self.var_destino, command=self._remontar)
            rb.pack(anchor="w", pady=1)
            if not numero:
                rb.state(["disabled"])

        ttk.Label(self.corpo, text="Mensagem (pode editar antes de enviar)").pack(
            anchor="w", pady=(16, 4))
        self.texto = tk.Text(self.corpo, width=64, height=13, wrap="word", relief="flat",
                             bg=SUPERFICIE, fg=TEXTO, padx=10, pady=8,
                             font=tkfont.nametofont("TkDefaultFont"),
                             highlightthickness=1, highlightbackground=BORDA)
        self.texto.pack(fill="both", expand=True)
        self._remontar()

        ttk.Button(self.rodape, text="Abrir no WhatsApp", style="WhatsApp.TButton",
                   command=self._enviar).pack(side="right")
        ttk.Button(self.rodape, text="Copiar mensagem", command=self._copiar).pack(
            side="right", padx=(0, 8))
        ttk.Button(self.rodape, text="Cancelar", command=self.destroy).pack(side="left")
        if not validos:
            ttk.Label(self.rodape, text="Nenhum número válido para este cadastro.",
                      foreground=ERRO).pack(side="left", padx=12)

    def _remontar(self) -> None:
        destino = self.var_destino.get()
        nome = self.opcoes[destino][0]
        r = self.alerta.registro
        msg = montar_mensagem(self.alerta.pendencias, r.nome, r.placa, nome,
                              para_proprietario=destino == "proprietario")
        self.texto.delete("1.0", "end")
        self.texto.insert("1.0", msg)

    def _mensagem(self) -> str:
        return self.texto.get("1.0", "end").strip()

    def _copiar(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(self._mensagem())

    def _enviar(self) -> None:
        destino = self.var_destino.get()
        numero = self.opcoes[destino][1]
        if not numero:
            messagebox.showwarning(NOME_APP, "Este contato não tem um número válido.",
                                   parent=self)
            return
        webbrowser.open(link_whatsapp(numero, self._mensagem()))
        self.resultado = destino
        self.destroy()


# --------------------------------------------------------------------- Renovar
class DialogoRenovar(Dialogo):
    """Registra a renovação de um documento.

    ``resultado`` = (chave, data_renovacao, novo_vencimento, aplicar_no_veiculo)
    """

    def __init__(self, master, alerta: Alerta, inicial: Pendencia | None,
                 contar_mesmo_veiculo) -> None:
        super().__init__(master, "Renovar documento")
        self.alerta = alerta
        self.contar_mesmo_veiculo = contar_mesmo_veiculo
        self.pendencias = {p.documento: p for p in alerta.pendencias}
        self.novo_editado = False
        r = alerta.registro

        negrito = tkfont.Font(family="Segoe UI", size=11, weight="bold")
        ttk.Label(self.corpo, text=alerta.rotulo.title(), font=negrito).grid(
            row=0, column=0, columnspan=2, sticky="w")
        sub = f"Placa {r.placa} · " if r.placa else ""
        ttk.Label(self.corpo, text=f"{sub}{r.operacao}", style="Suave.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(0, 14))

        ttk.Label(self.corpo, text="Documento").grid(row=2, column=0, sticky="w", pady=4)
        self.var_doc = tk.StringVar(value=(inicial or alerta.pior).documento)
        cb = ttk.Combobox(self.corpo, textvariable=self.var_doc, state="readonly", width=28,
                          values=list(self.pendencias))
        cb.grid(row=2, column=1, sticky="w", pady=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self._doc_mudou())

        ttk.Label(self.corpo, text="Vencimento atual").grid(row=3, column=0, sticky="w", pady=4)
        self.lbl_atual = ttk.Label(self.corpo, text="")
        self.lbl_atual.grid(row=3, column=1, sticky="w", pady=4)

        ttk.Label(self.corpo, text="Data da renovação").grid(row=4, column=0, sticky="w",
                                                             pady=4, padx=(0, 16))
        self.campo_renov = CampoData(self.corpo, date.today(), self._data_mudou)
        self.campo_renov.grid(row=4, column=1, sticky="w", pady=4)

        ttk.Label(self.corpo, text="Novo vencimento").grid(row=5, column=0, sticky="w", pady=4)
        self.campo_novo = CampoData(self.corpo, None, self._data_mudou)
        self.campo_novo.grid(row=5, column=1, sticky="w", pady=4)
        self.lbl_dica = ttk.Label(self.corpo, text="", style="Suave.TLabel", wraplength=360)
        self.lbl_dica.grid(row=6, column=1, sticky="w")

        self.var_veiculo = tk.BooleanVar(value=True)
        self.chk_veiculo = ttk.Checkbutton(self.corpo, variable=self.var_veiculo)
        self.chk_veiculo.grid(row=7, column=0, columnspan=2, sticky="w", pady=(12, 0))

        ttk.Label(self.corpo, text="A nova data entra na planilha quando você usar "
                  "“Baixar planilha atualizada”.", style="Suave.TLabel",
                  wraplength=430).grid(row=8, column=0, columnspan=2, sticky="w", pady=(14, 0))

        ttk.Button(self.rodape, text="Salvar renovação", style="Primario.TButton",
                   command=self._salvar).pack(side="right")
        ttk.Button(self.rodape, text="Cancelar", command=self.destroy).pack(side="right",
                                                                            padx=(0, 8))
        self.bind("<Return>", lambda e: self._salvar())
        self._doc_mudou()

    def _pendencia(self) -> Pendencia:
        return self.pendencias[self.var_doc.get()]

    def _doc_mudou(self) -> None:
        p = self._pendencia()
        self.lbl_atual.configure(text=f"{p.vencimento:%d/%m/%Y} — {descrever_prazo(p.dias)}")
        self.novo_editado = False
        self._sugerir()
        doc = DOC_POR_CHAVE[p.chave]
        outros = self.contar_mesmo_veiculo(p.chave) if doc.do_veiculo else 0
        self.tem_veiculo = bool(outros)
        if outros:
            self.chk_veiculo.configure(
                text=f"Atualizar também para os outros {outros} motorista(s) do veículo "
                     f"{self.alerta.registro.placa}")
            self.chk_veiculo.grid()
        else:
            self.chk_veiculo.grid_remove()

    def _data_mudou(self, campo: CampoData, manual: bool) -> None:
        if campo is self.campo_novo:
            self.novo_editado = self.novo_editado or manual
        elif not self.novo_editado:
            self._sugerir()

    def _sugerir(self) -> None:
        p = self._pendencia()
        meses = VALIDADE_MESES.get(p.chave, 12)
        if renov := self.campo_renov.get():
            self.campo_novo.set(sugerir_vencimento(p.chave, renov))
        periodo = f"{meses // 12} ano(s)" if meses % 12 == 0 else f"{meses} meses"
        self.lbl_dica.configure(text=f"Sugestão: validade de {periodo} a partir da renovação. "
                                     f"Confira a data no documento.")

    def _salvar(self) -> None:
        renov, novo = self.campo_renov.get(), self.campo_novo.get()
        if not renov or not novo:
            messagebox.showwarning(NOME_APP, "Preencha as duas datas no formato dd/mm/aaaa.",
                                   parent=self)
            return
        if renov > date.today():
            messagebox.showwarning(NOME_APP, "A data da renovação não pode estar no futuro.",
                                   parent=self)
            return
        if novo <= renov:
            messagebox.showwarning(NOME_APP, "O novo vencimento precisa ser depois da data "
                                   "da renovação.", parent=self)
            return
        if novo <= date.today() and not messagebox.askyesno(
                NOME_APP, "O novo vencimento já passou. Salvar assim mesmo?", parent=self):
            return
        p = self._pendencia()
        aplicar_veiculo = self.var_veiculo.get() and self.tem_veiculo
        self.resultado = (p.chave, renov, novo, aplicar_veiculo)
        self.destroy()


# --------------------------------------------------------------------- Lista
class DialogoRenovacoes(Dialogo):
    """Renovações registradas que ainda não estão na planilha original."""

    def __init__(self, master, renovacoes: list[Renovacao], nao_localizadas: list[Renovacao],
                 ao_desfazer, ao_baixar) -> None:
        super().__init__(master, "Renovações registradas")
        self.resizable(True, True)
        self.ao_desfazer = ao_desfazer
        self.itens: dict[str, Renovacao] = {}

        ttk.Label(self.corpo, text="Estas renovações já valem no app e entram na planilha "
                  "quando você baixar a planilha atualizada.", style="Suave.TLabel").pack(
            anchor="w", pady=(0, 10))
        colunas = ("motorista", "placa", "aba", "doc", "anterior", "novo", "renovado")
        quadro = ttk.Frame(self.corpo)
        quadro.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(quadro, columns=colunas, show="headings", height=12,
                                 selectmode="extended")
        for c, t, w in (("motorista", "Motorista", 240), ("placa", "Placa", 85),
                        ("aba", "Aba · célula", 140), ("doc", "Documento", 170),
                        ("anterior", "Vencimento anterior", 130),
                        ("novo", "Novo vencimento", 120), ("renovado", "Renovado em", 100)):
            self.tree.heading(c, text=t, anchor="w")
            self.tree.column(c, width=w, anchor="w")
        rol = ttk.Scrollbar(quadro, command=self.tree.yview)
        self.tree.configure(yscrollcommand=rol.set)
        self.tree.pack(side="left", fill="both", expand=True)
        rol.pack(side="right", fill="y")
        self.tree.tag_configure("perdida", foreground=ERRO)

        for ren in renovacoes + nao_localizadas:
            perdida = ren in nao_localizadas
            iid = self.tree.insert("", "end", tags=("perdida",) if perdida else (), values=(
                (ren.nome or "—").title(), ren.placa, f"{ren.aba} · {ren.celula}",
                DOC_POR_CHAVE[ren.chave].nome, ren.vencimento_anterior or "—",
                f"{ren.novo_vencimento:%d/%m/%Y}", f"{ren.data_renovacao:%d/%m/%Y}"))
            self.itens[iid] = ren
        if nao_localizadas:
            ttk.Label(self.corpo, text="Em vermelho: a linha não foi encontrada na planilha "
                      "(o nome ou a placa mudou). Essas não entram na planilha baixada.",
                      foreground=ERRO).pack(anchor="w", pady=(8, 0))
        if not self.itens:
            ttk.Label(self.corpo, text="Nenhuma renovação pendente.", foreground=SUAVE).pack(
                anchor="w", pady=(8, 0))

        ttk.Button(self.rodape, text="Baixar planilha atualizada…", style="Primario.TButton",
                   command=lambda: (self.destroy(), ao_baixar())).pack(side="right")
        ttk.Button(self.rodape, text="Desfazer selecionadas",
                   command=self._desfazer).pack(side="right", padx=(0, 8))
        ttk.Button(self.rodape, text="Fechar", command=self.destroy).pack(side="left")

    def _desfazer(self) -> None:
        sel = [self.itens[i] for i in self.tree.selection()]
        if not sel:
            return
        if not messagebox.askyesno(NOME_APP, f"Desfazer {len(sel)} renovação(ões)? "
                                   "Os documentos voltam ao vencimento da planilha.",
                                   parent=self):
            return
        self.ao_desfazer(sel)
        for i in self.tree.selection():
            self.tree.delete(i)
