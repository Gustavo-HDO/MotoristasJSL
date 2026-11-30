"""Interface gráfica (Tkinter/ttk)."""
from __future__ import annotations

import copy
import json
import os
import sys
import threading
import tkinter as tk
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

from . import NOME_APP, __version__
from .core import (DOC_POR_CHAVE, DOCUMENTOS, JANELA_PADRAO, Alerta, Leitura, Pendencia,
                   PlanilhaInvalida, Registro, Situacao, analisar, descrever_prazo,
                   ler_planilha)
from .dialogos import DialogoRenovacoes, DialogoRenovar, DialogoWhatsApp
from .notas import ArmazemNotas
from .renovacoes import ArmazemRenovacoes, Renovacao, aplicar
from .tema import (BG, BORDA, CABECALHO_TABELA, CABECALHO_TABELA_ATIVO, CORES, CREDITOS,
                   JSL_CINZA, JSL_VERMELHO, PRIMARIA, PRIMARIA_ATIVA, PRIMARIA_DESABILITADA,
                   RODAPE, RODAPE_TEXTO, SELECAO, SUAVE, SUPERFICIE, TEXTO, WHATSAPP,
                   WHATSAPP_ATIVO, asset)

INTERVALO_VERIFICACAO_MS = 30_000  # checa se a planilha mudou


def _pasta_config() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    pasta = Path(base) / "ControleVencimentos"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


class Config:
    def __init__(self) -> None:
        self.arquivo = _pasta_config() / "config.json"
        try:
            self.dados = json.loads(self.arquivo.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.dados = {}

    def get(self, chave, padrao=None):
        return self.dados.get(chave, padrao)

    def set(self, chave, valor) -> None:
        self.dados[chave] = valor
        try:
            self.arquivo.write_text(json.dumps(self.dados, ensure_ascii=False, indent=2),
                                    encoding="utf-8")
        except OSError:
            pass


# ---------------------------------------------------------------- componentes
class Cartao(tk.Frame):
    """Cartão de resumo: número grande + legenda, com faixa colorida."""

    def __init__(self, master, titulo: str, cor: str, fontes) -> None:
        super().__init__(master, bg=SUPERFICIE, highlightthickness=1,
                         highlightbackground=BORDA)
        tk.Frame(self, bg=cor, width=5).pack(side="left", fill="y")
        corpo = tk.Frame(self, bg=SUPERFICIE, padx=16, pady=10)
        corpo.pack(side="left", fill="both", expand=True)
        self.valor = tk.Label(corpo, text="–", font=fontes["numero"], fg=cor,
                              bg=SUPERFICIE, anchor="w")
        self.valor.pack(anchor="w")
        self.titulo = tk.Label(corpo, text=titulo, font=fontes["legenda"], fg=SUAVE,
                               bg=SUPERFICIE, anchor="w")
        self.titulo.pack(anchor="w")

    def atualizar(self, valor, titulo: str | None = None) -> None:
        self.valor.configure(text=str(valor))
        if titulo:
            self.titulo.configure(text=titulo)


# ---------------------------------------------------------------- aplicativo
class Aplicativo:
    COLUNAS = ("cpf", "placa", "operacao", "vencimento", "prazo", "situacao", "obs", "notas")

    def __init__(self, root: tk.Tk, arquivo_inicial: str | None = None) -> None:
        self.root = root
        self.config = Config()
        self.leitura: Leitura | None = None      # como está no arquivo
        self.registros: list[Registro] = []      # com as renovações aplicadas
        self.armazem = ArmazemRenovacoes(_pasta_config() / "renovacoes.json")
        self.notas = ArmazemNotas(_pasta_config() / "notas.json")
        self._editor_nota: ttk.Entry | None = None
        self.renovacoes: list[Renovacao] = []    # registradas para a planilha atual
        self.renov_pendentes: list[Renovacao] = []
        self.renov_perdidas: list[Renovacao] = []
        self._itens: dict[str, tuple[Alerta, Pendencia | None]] = {}
        self.alertas: list[Alerta] = []
        self.visiveis: list[tuple[Alerta, list]] = []
        self.caminho: Path | None = None
        self.mtime: float | None = None
        self.dia_analise = date.today()
        self.carregando = False
        self.ordem = ("prazo", False)
        self._busca_job = None

        self._configurar_janela()
        self._configurar_estilos()
        self._montar()
        self._atalhos()

        inicial = arquivo_inicial or self.config.get("ultimo_arquivo")
        if inicial and Path(inicial).exists():
            self.carregar(inicial)
        else:
            self._mostrar_vazio("inicio")
        self.root.after(INTERVALO_VERIFICACAO_MS, self._verificar_mudancas)

    # ------------------------------------------------------------ setup
    def _configurar_janela(self) -> None:
        self.root.title(f"{NOME_APP} · JSL")
        self.root.configure(bg=BG)
        self.root.minsize(980, 560)
        geo = self.config.get("geometria")
        if geo:
            self.root.geometry(geo)
        else:
            self.root.geometry("1280x760")
            try:
                self.root.state("zoomed")
            except tk.TclError:
                pass
        self.root.protocol("WM_DELETE_WINDOW", self._fechar)

    def _configurar_estilos(self) -> None:
        familia = "Segoe UI" if sys.platform == "win32" else "TkDefaultFont"
        padrao = tkfont.nametofont("TkDefaultFont")
        padrao.configure(family=familia, size=10)
        for nome in ("TkTextFont", "TkMenuFont", "TkHeadingFont"):
            tkfont.nametofont(nome).configure(family=familia, size=10)
        self.fontes = {
            "titulo": tkfont.Font(family=familia, size=16, weight="bold"),
            "subtitulo": tkfont.Font(family=familia, size=10),
            "numero": tkfont.Font(family=familia, size=22, weight="bold"),
            "legenda": tkfont.Font(family=familia, size=10),
            "negrito": tkfont.Font(family=familia, size=10, weight="bold"),
            "vazio": tkfont.Font(family=familia, size=13),
            "rodape": tkfont.Font(family=familia, size=9),
        }
        altura = padrao.metrics("linespace") + 12

        st = ttk.Style(self.root)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=TEXTO, font=padrao)
        st.configure("TFrame", background=BG)
        st.configure("Superficie.TFrame", background=SUPERFICIE)
        st.configure("TLabel", background=BG, foreground=TEXTO)
        st.configure("Suave.TLabel", foreground=SUAVE)
        st.configure("Sup.TLabel", background=SUPERFICIE)
        st.configure("TCheckbutton", background=BG)
        st.map("TCheckbutton", background=[("active", BG)])
        st.configure("TButton", padding=(12, 6), background=SUPERFICIE,
                     bordercolor=BORDA, lightcolor=SUPERFICIE, darkcolor=SUPERFICIE)
        st.map("TButton", background=[("active", "#E9EEF5"), ("disabled", BG)])
        st.configure("Primario.TButton", background=PRIMARIA, foreground="white",
                     bordercolor=PRIMARIA, lightcolor=PRIMARIA, darkcolor=PRIMARIA)
        st.map("Primario.TButton",
               background=[("active", PRIMARIA_ATIVA), ("disabled", PRIMARIA_DESABILITADA)],
               foreground=[("disabled", "white")])
        st.configure("WhatsApp.TButton", background=WHATSAPP, foreground="white",
                     bordercolor=WHATSAPP, lightcolor=WHATSAPP, darkcolor=WHATSAPP)
        st.map("WhatsApp.TButton",
               background=[("active", WHATSAPP_ATIVO), ("disabled", "#A9D3BC")],
               foreground=[("disabled", "white")])
        st.configure("Icone.TButton", padding=(4, 3))
        st.configure("TMenubutton", padding=(12, 6), background=SUPERFICIE,
                     bordercolor=BORDA, lightcolor=SUPERFICIE, darkcolor=SUPERFICIE)
        st.map("TMenubutton", background=[("active", "#E9EEF5"), ("disabled", BG)])
        st.configure("TRadiobutton", background=BG)
        st.map("TRadiobutton", background=[("active", BG)])
        st.configure("TEntry", padding=6, fieldbackground=SUPERFICIE, bordercolor=BORDA)
        st.configure("TCombobox", padding=4, fieldbackground=SUPERFICIE, bordercolor=BORDA)
        st.map("TCombobox", fieldbackground=[("readonly", SUPERFICIE)])
        st.configure("TSpinbox", padding=4, fieldbackground=SUPERFICIE, bordercolor=BORDA)
        st.configure("Treeview", background=SUPERFICIE, fieldbackground=SUPERFICIE,
                     foreground=TEXTO, rowheight=altura, bordercolor=BORDA, borderwidth=0)
        st.map("Treeview", background=[("selected", SELECAO)],
               foreground=[("selected", "white")])
        st.configure("Treeview.Heading", background=CABECALHO_TABELA, foreground=TEXTO,
                     font=self.fontes["negrito"], relief="flat", padding=(8, 6))
        st.map("Treeview.Heading", background=[("active", CABECALHO_TABELA_ATIVO)])
        st.configure("Status.TLabel", background=SUPERFICIE, foreground=SUAVE,
                     padding=(14, 5))

    def _montar(self) -> None:
        # Cabeçalho ------------------------------------------------------
        topo = tk.Frame(self.root, bg=SUPERFICIE, highlightthickness=0)
        topo.pack(fill="x")
        tk.Frame(self.root, bg=JSL_VERMELHO, height=3).pack(fill="x")  # faixa da marca
        self.logo = self._carregar_logo()
        if self.logo:
            tk.Label(topo, image=self.logo, bg=SUPERFICIE).pack(side="left", padx=(20, 0),
                                                                pady=12)
            tk.Frame(topo, bg=BORDA, width=1).pack(side="left", fill="y", padx=(18, 0),
                                                   pady=14)
        textos = tk.Frame(topo, bg=SUPERFICIE, padx=18, pady=12)
        textos.pack(side="left")
        tk.Label(textos, text=NOME_APP, font=self.fontes["titulo"], bg=SUPERFICIE,
                 fg=TEXTO).pack(anchor="w")
        self.lbl_sub = tk.Label(textos, text="", font=self.fontes["subtitulo"],
                                bg=SUPERFICIE, fg=SUAVE)
        self.lbl_sub.pack(anchor="w")

        botoes = ttk.Frame(topo, style="Superficie.TFrame", padding=(0, 0, 20, 0))
        botoes.pack(side="right")
        self.bt_abrir = ttk.Button(botoes, text="Abrir planilha…", style="Primario.TButton",
                                   command=self.escolher_arquivo)
        self.bt_atualizar = ttk.Button(botoes, text="Atualizar", command=self.recarregar)
        self.bt_baixar = ttk.Button(botoes, text="Baixar planilha atualizada…",
                                    command=self.baixar_planilha)
        self.bt_exportar = ttk.Button(botoes, text="Baixar relatório…", command=self.exportar)
        self.bt_renov = ttk.Button(botoes, text="Renovações", command=self.ver_renovacoes)
        self.bt_mais = ttk.Menubutton(botoes, text="Mais")
        menu_mais = tk.Menu(self.bt_mais, tearoff=0)
        menu_mais.add_command(label="Abrir planilha no Excel", command=self.abrir_no_excel)
        menu_mais.add_command(label="Detalhes da leitura", command=self.mostrar_detalhes)
        self.bt_mais["menu"] = menu_mais
        for b in (self.bt_mais, self.bt_renov, self.bt_exportar, self.bt_baixar,
                  self.bt_atualizar, self.bt_abrir):
            b.pack(side="right", padx=(8, 0))

        corpo = ttk.Frame(self.root, padding=(20, 16, 20, 8))
        corpo.pack(fill="both", expand=True)

        # Cartões de resumo ---------------------------------------------
        cartoes = ttk.Frame(corpo)
        cartoes.pack(fill="x")
        self.c_total = Cartao(cartoes, "Motoristas/veículos com pendência", JSL_CINZA,
                              self.fontes)
        self.c_vencido = Cartao(cartoes, "Documentos vencidos",
                                CORES[Situacao.VENCIDO][0], self.fontes)
        self.c_hoje = Cartao(cartoes, "Vencem hoje", CORES[Situacao.HOJE][0], self.fontes)
        self.c_prox = Cartao(cartoes, "", "#B08800", self.fontes)
        for i, c in enumerate((self.c_total, self.c_vencido, self.c_hoje, self.c_prox)):
            c.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 12, 0))
            cartoes.columnconfigure(i, weight=1, uniform="cartao")

        # Filtros --------------------------------------------------------
        filtros = ttk.Frame(corpo, padding=(0, 16, 0, 10))
        filtros.pack(fill="x")

        ttk.Label(filtros, text="Buscar").grid(row=0, column=0, sticky="w")
        self.var_busca = tk.StringVar()
        self.var_busca.trace_add("write", lambda *_: self._agendar_filtro())
        self.ent_busca = ttk.Entry(filtros, textvariable=self.var_busca, width=30)
        self.ent_busca.grid(row=1, column=0, sticky="we", padx=(0, 14))

        ttk.Label(filtros, text="Operação").grid(row=0, column=1, sticky="w")
        self.var_operacao = tk.StringVar(value="Todas")
        self.cb_operacao = ttk.Combobox(filtros, textvariable=self.var_operacao,
                                        state="readonly", width=20, values=["Todas"])
        self.cb_operacao.grid(row=1, column=1, padx=(0, 14))
        self.cb_operacao.bind("<<ComboboxSelected>>", lambda e: self.aplicar_filtros())

        ttk.Label(filtros, text="Documento").grid(row=0, column=2, sticky="w")
        self.var_doc = tk.StringVar(value="Todos")
        self.cb_doc = ttk.Combobox(filtros, textvariable=self.var_doc, state="readonly",
                                   width=24, values=["Todos"] + [d.nome for d in DOCUMENTOS])
        self.cb_doc.grid(row=1, column=2, padx=(0, 14))
        self.cb_doc.bind("<<ComboboxSelected>>", lambda e: self.aplicar_filtros())

        ttk.Label(filtros, text="Avisar com antecedência de").grid(row=0, column=3,
                                                                    sticky="w")
        prazo = ttk.Frame(filtros)
        prazo.grid(row=1, column=3, sticky="w", padx=(0, 20))
        self.var_janela = tk.StringVar(value=str(self.config.get("janela", JANELA_PADRAO)))
        sp = ttk.Spinbox(prazo, from_=1, to=365, width=5, textvariable=self.var_janela,
                         command=self._janela_mudou)
        sp.pack(side="left")
        sp.bind("<KeyRelease>", lambda e: self._janela_mudou())
        ttk.Label(prazo, text="dias").pack(side="left", padx=(6, 0))

        situacoes = ttk.Frame(filtros)
        situacoes.grid(row=1, column=4, sticky="w")
        ttk.Label(filtros, text="Mostrar").grid(row=0, column=4, sticky="w")
        self.var_sit = {s: tk.BooleanVar(value=True) for s in Situacao}
        self.chk_sit = {}
        for s in Situacao:
            chk = ttk.Checkbutton(situacoes, text=s.rotulo, variable=self.var_sit[s],
                                  command=self.aplicar_filtros)
            chk.pack(side="left", padx=(0, 12))
            self.chk_sit[s] = chk
        filtros.columnconfigure(0, weight=1)

        # Ações sobre o item selecionado -------------------------------
        acoes = ttk.Frame(corpo, padding=(0, 0, 0, 8))
        acoes.pack(fill="x")
        self.lbl_sel = ttk.Label(acoes, style="Suave.TLabel",
                                 text="Selecione um motorista na lista para enviar WhatsApp "
                                      "ou registrar uma renovação.")
        self.lbl_sel.pack(side="left")
        self.bt_renovar = ttk.Button(acoes, text="Renovar…", style="Primario.TButton",
                                     command=self.renovar)
        self.bt_whats = ttk.Button(acoes, text="WhatsApp…", style="WhatsApp.TButton",
                                   command=self.whatsapp)
        self.bt_renovar.pack(side="right")
        self.bt_whats.pack(side="right", padx=(0, 8))
        self.bt_nota = ttk.Button(acoes, text="Nota do documento…", command=self.editar_nota)
        self.bt_nota.pack(side="right", padx=(0, 8))

        # Tabela ---------------------------------------------------------
        self.area = tk.Frame(corpo, bg=SUPERFICIE, highlightthickness=1,
                             highlightbackground=BORDA)
        self.area.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(self.area, columns=self.COLUNAS, selectmode="extended")
        cabecalhos = {
            "#0": ("Motorista / documento", 300, True),
            "cpf": ("CPF", 120, False),
            "placa": ("Placa", 90, False),
            "operacao": ("Operação · seção", 210, False),
            "vencimento": ("Vencimento", 105, False),
            "prazo": ("Prazo", 140, False),
            "situacao": ("Situação", 115, False),
            "obs": ("Observação", 200, True),
            "notas": ("Notas", 240, True),
        }
        for col, (texto, largura, estica) in cabecalhos.items():
            self.tree.heading(col, text=texto, anchor="w",
                              command=lambda c=col: self._ordenar(c))
            self.tree.column(col, width=largura, minwidth=60, stretch=estica, anchor="w")
        rolagem = ttk.Scrollbar(self.area, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=rolagem.set)
        self.tree.pack(side="left", fill="both", expand=True)
        rolagem.pack(side="right", fill="y")

        self.tree.tag_configure("grupo", font=self.fontes["negrito"], background=SUPERFICIE)
        for s, (fg, bg) in CORES.items():
            self.tree.tag_configure(s.name, foreground=fg, background=bg)
        self.tree.bind("<Control-c>", self.copiar_selecao)
        self.tree.bind("<Button-3>", self._menu_contexto)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._selecao_mudou())
        self.tree.bind("<Double-1>", self._duplo_clique)
        self.tree.bind("<Return>", lambda e: self.renovar())
        self.tree.bind("<F2>", lambda e: self.editar_nota())
        for ev in ("<MouseWheel>", "<Configure>", "<<TreeviewOpen>>", "<<TreeviewClose>>"):
            self.tree.bind(ev, lambda e: self._fechar_editor_nota(salvar=True), add="+")

        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="Renovar…", command=self.renovar)
        self.menu.add_command(label="Enviar WhatsApp…", command=self.whatsapp)
        self.menu.add_command(label="Nota do documento…", command=self.editar_nota)
        self.menu.add_separator()
        self.menu.add_command(label="Copiar", command=self.copiar_selecao)
        self.menu.add_separator()
        self.menu.add_command(label="Expandir tudo", command=lambda: self._expandir(True))
        self.menu.add_command(label="Recolher tudo", command=lambda: self._expandir(False))

        # Estado vazio (sobreposto à tabela)
        self.vazio = tk.Frame(self.area, bg=SUPERFICIE)
        self.lbl_vazio = tk.Label(self.vazio, text="", font=self.fontes["vazio"],
                                  bg=SUPERFICIE, fg=SUAVE, justify="center")
        self.lbl_vazio.pack(pady=(0, 14))
        self.bt_vazio = ttk.Button(self.vazio, text="Abrir planilha…",
                                   style="Primario.TButton", command=self.escolher_arquivo)
        self.bt_vazio.pack()

        # Rodapé com créditos ------------------------------------------
        rodape = tk.Frame(self.root, bg=RODAPE, padx=16, pady=6)
        rodape.pack(fill="x", side="bottom", before=corpo)
        for i, texto in enumerate(CREDITOS):
            tk.Label(rodape, text=texto, bg=RODAPE, fg=RODAPE_TEXTO,
                     font=self.fontes["rodape"]).pack(side="left" if i == 0 else "right")

        # Barra de status ------------------------------------------------
        self.status = ttk.Label(self.root, text="", style="Status.TLabel", anchor="w")
        self.status.pack(fill="x", side="bottom", before=corpo)
        tk.Frame(self.root, bg=BORDA, height=1).pack(fill="x", side="bottom", before=corpo)

        self._atualizar_rotulos_janela()
        self._atualizar_subtitulo()
        self._habilitar(False)

    def _carregar_logo(self) -> tk.PhotoImage | None:
        """Logo da JSL com ~40 px de altura (ajustado à escala da tela)."""
        arquivo = asset("logo_jsl.png")
        if not arquivo.exists():
            return None
        try:
            img = tk.PhotoImage(master=self.root, file=str(arquivo))
        except tk.TclError:
            return None
        alvo = 40 * self.root.winfo_fpixels("1i") / 96
        fator = max(1, round(img.height() / alvo))
        return img.subsample(fator) if fator > 1 else img

    def _atalhos(self) -> None:
        self.root.bind("<Control-o>", lambda e: self.escolher_arquivo())
        self.root.bind("<F5>", lambda e: self.recarregar())
        self.root.bind("<Control-e>", lambda e: self.exportar())
        self.root.bind("<Control-f>", lambda e: (self.ent_busca.focus_set(),
                                                 self.ent_busca.select_range(0, "end")))
        self.ent_busca.bind("<Escape>", lambda e: self.var_busca.set(""))

    # ------------------------------------------------------------ carga
    def escolher_arquivo(self) -> None:
        inicial = self.caminho.parent if self.caminho else Path.home()
        caminho = filedialog.askopenfilename(
            parent=self.root, title="Abrir planilha de motoristas", initialdir=inicial,
            filetypes=[("Planilhas do Excel", "*.xlsx *.xlsm"), ("CSV", "*.csv"),
                       ("Todos os arquivos", "*.*")])
        if caminho:
            self.carregar(caminho)

    def recarregar(self) -> None:
        if self.caminho:
            self.carregar(self.caminho)

    def carregar(self, caminho, silencioso: bool = False) -> None:
        if self.carregando:
            return
        self.carregando = True
        caminho = Path(caminho)
        self._habilitar(False)
        self.bt_abrir.state(["disabled"])
        self.root.configure(cursor="watch")
        self.status.configure(text=f"Lendo {caminho.name}…")
        resultado: dict = {}

        def trabalho():
            try:
                resultado["leitura"] = ler_planilha(caminho)
                resultado["mtime"] = caminho.stat().st_mtime
            except PlanilhaInvalida as e:
                resultado["erro"] = str(e)
            except PermissionError:
                resultado["erro"] = ("Sem permissão para ler o arquivo. Se ele estiver "
                                     "aberto em outro programa, feche-o e tente de novo.")
            except Exception as e:  # noqa: BLE001 - mostrar qualquer falha ao usuário
                resultado["erro"] = f"Erro inesperado ao ler a planilha:\n{e}"

        t = threading.Thread(target=trabalho, daemon=True)
        t.start()

        def aguardar():
            if t.is_alive():
                self.root.after(80, aguardar)
                return
            self.carregando = False
            self.root.configure(cursor="")
            self.bt_abrir.state(["!disabled"])
            if "erro" in resultado:
                self._habilitar(self.leitura is not None)
                self.status.configure(text="Não foi possível ler a planilha.")
                if not silencioso:
                    messagebox.showerror(NOME_APP, resultado["erro"], parent=self.root)
                return
            self.leitura = resultado["leitura"]
            self.caminho = caminho
            self.mtime = resultado["mtime"]
            self.config.set("ultimo_arquivo", str(caminho))
            self.renovacoes = self.armazem.listar(caminho)
            concluidas = self._reaplicar()
            ops = sorted({r.operacao for r in self.leitura.registros})
            self.cb_operacao.configure(values=["Todas"] + ops)
            if self.var_operacao.get() not in ops:
                self.var_operacao.set("Todas")
            self._habilitar(True)
            self.analisar()
            if silencioso:
                self._status(f"Planilha atualizada automaticamente às "
                             f"{datetime.now():%H:%M}.")
            if concluidas:
                messagebox.showinfo(NOME_APP, f"{concluidas} renovação(ões) registrada(s) no "
                                    "app já constam na planilha e foram encerradas.",
                                    parent=self.root)

        aguardar()

    def _verificar_mudancas(self) -> None:
        """Recarrega se a planilha foi salva de novo ou se o dia virou."""
        try:
            if self.caminho and not self.carregando:
                mtime = self.caminho.stat().st_mtime
                if self.mtime is not None and mtime != self.mtime:
                    self.carregar(self.caminho, silencioso=True)
                elif date.today() != self.dia_analise:
                    self.analisar()
        except OSError:
            pass
        finally:
            self.root.after(INTERVALO_VERIFICACAO_MS, self._verificar_mudancas)

    # ------------------------------------------------------------ análise
    def _janela(self) -> int:
        try:
            return max(1, min(365, int(self.var_janela.get())))
        except ValueError:
            return JANELA_PADRAO

    def _janela_mudou(self) -> None:
        try:
            int(self.var_janela.get())
        except ValueError:
            return
        self.config.set("janela", self._janela())
        self._atualizar_rotulos_janela()
        self.analisar()

    def _atualizar_rotulos_janela(self) -> None:
        n = self._janela()
        texto = f"A vencer em até {n} dia{'s' if n > 1 else ''}"
        self.chk_sit[Situacao.PROXIMO].configure(text=f"A vencer (até {n} dias)")
        self.c_prox.atualizar(self.c_prox.valor.cget("text"), texto)

    def _atualizar_subtitulo(self) -> None:
        hoje = date.today().strftime("%d/%m/%Y")
        arq = f" · {self.caminho.name}" if self.caminho else ""
        self.lbl_sub.configure(text=f"Documentos de motoristas e veículos · hoje, {hoje}{arq}")

    def analisar(self) -> None:
        if not self.leitura:
            return
        self.dia_analise = date.today()
        self.alertas = analisar(self.registros, self.dia_analise, self._janela())
        self._atualizar_subtitulo()
        self.aplicar_filtros()

    def _agendar_filtro(self) -> None:
        if self._busca_job:
            self.root.after_cancel(self._busca_job)
        self._busca_job = self.root.after(200, self.aplicar_filtros)

    def aplicar_filtros(self) -> None:
        self._busca_job = None
        if not self.leitura:
            return
        termo = self.var_busca.get().strip().lower()
        operacao = self.var_operacao.get()
        documento = self.var_doc.get()
        situacoes = {s for s, v in self.var_sit.items() if v.get()}

        base: list[tuple[Alerta, list]] = []
        for a in self.alertas:
            r = a.registro
            if operacao != "Todas" and r.operacao != operacao:
                continue
            textos_notas = " ".join(n.texto for n in self.notas.do_registro(r).values())
            busca = f"{r.nome} {r.placa} {r.secao} {r.cpf} {_digitos(r.cpf)} " \
                    f"{textos_notas}".lower()
            if termo and termo not in busca:
                continue
            pend = [p for p in a.pendencias if documento == "Todos" or p.documento == documento]
            if pend:
                base.append((a, pend))

        # Cartões: contam tudo que passa nos filtros de busca/operação/documento.
        contagem = {s: 0 for s in Situacao}
        for _, pend in base:
            for p in pend:
                contagem[p.situacao] += 1

        self.visiveis = []
        for a, pend in base:
            pend = [p for p in pend if p.situacao in situacoes]
            if pend:
                self.visiveis.append((a, pend))
        self._ordenar_visiveis()

        self.c_total.atualizar(len(self.visiveis))
        self.c_vencido.atualizar(contagem[Situacao.VENCIDO])
        self.c_hoje.atualizar(contagem[Situacao.HOJE])
        self.c_prox.atualizar(contagem[Situacao.PROXIMO])
        self._preencher()

        total_docs = sum(len(p) for _, p in self.visiveis)
        lidos = len(self.leitura.registros)
        self._status(f"{len(self.visiveis)} motorista(s)/veículo(s) e {total_docs} "
                     f"documento(s) na lista · {lidos} linhas lidas de "
                     f"{len({r.operacao for r in self.leitura.registros})} aba(s)")

    def _ordenar_visiveis(self) -> None:
        col, inverso = self.ordem
        chaves = {
            "#0": lambda x: x[0].rotulo.lower(),
            "placa": lambda x: x[0].registro.placa,
            "operacao": lambda x: (x[0].registro.operacao, x[0].registro.secao),
            "vencimento": lambda x: x[1][0].vencimento,
            "prazo": lambda x: x[1][0].dias,
            "situacao": lambda x: (x[1][0].situacao, x[1][0].dias),
            "obs": lambda x: x[1][0].observacao,
            "cpf": lambda x: x[0].registro.cpf,
            "notas": lambda x: (not self.notas.do_registro(x[0].registro),
                                self._resumo_notas(x[0].registro, x[1])),
        }
        chave = chaves.get(col, chaves["prazo"])
        self.visiveis.sort(key=lambda x: (chave(x), x[0].rotulo.lower()), reverse=inverso)

    def _ordenar(self, col: str) -> None:
        atual, inverso = self.ordem
        self.ordem = (col, not inverso if atual == col else False)
        for c in ("#0",) + self.COLUNAS:
            texto = self.tree.heading(c, "text").rstrip(" ▲▼")
            if c == col:
                texto += " ▼" if self.ordem[1] else " ▲"
            self.tree.heading(c, text=texto)
        self._ordenar_visiveis()
        self._preencher()

    def _preencher(self) -> None:
        selecionado = self._chave_selecao()
        self.tree.delete(*self.tree.get_children())
        self._itens.clear()
        for a, pend in self.visiveis:
            r = a.registro
            pior = pend[0]
            local = r.operacao + (f" · {r.secao}" if r.secao and r.secao != r.operacao else "")
            resumo = pior.documento if len(pend) == 1 else f"{len(pend)} documentos"
            pai = self.tree.insert(
                "", "end", text=f"  {a.rotulo}", open=True, tags=("grupo",),
                values=(r.cpf, r.placa, local, pior.vencimento.strftime("%d/%m/%Y"),
                        descrever_prazo(pior.dias), f"● {pior.situacao.rotulo}",
                        resumo, self._resumo_notas(r, pend)))
            self._itens[pai] = (a, None)
            for p in pend:
                filho = self.tree.insert(
                    pai, "end", text=f"      {p.documento}", tags=(p.situacao.name,),
                    values=("", "", "", p.vencimento.strftime("%d/%m/%Y"),
                            descrever_prazo(p.dias), p.situacao.rotulo, p.observacao,
                            self._texto_nota(r, p.chave)))
                self._itens[filho] = (a, p)
        self._restaurar_selecao(selecionado)
        self._selecao_mudou()

        if self.visiveis:
            self.vazio.place_forget()
        elif self.alertas:
            self._mostrar_vazio("filtro")
        else:
            self._mostrar_vazio("ok")

    def _mostrar_vazio(self, motivo: str) -> None:
        textos = {
            "inicio": "Abra a planilha de motoristas para ver os vencimentos.\n"
                      "Os documentos vencidos, que vencem hoje ou nos próximos dias "
                      "aparecem aqui.",
            "ok": f"Tudo em dia.\nNenhum documento vencido ou vencendo nos próximos "
                  f"{self._janela()} dias.",
            "filtro": "Nenhum resultado para os filtros escolhidos.",
        }
        self.lbl_vazio.configure(text=textos[motivo])
        if motivo == "inicio":
            self.bt_vazio.pack()
        else:
            self.bt_vazio.pack_forget()
        self.vazio.place(relx=0.5, rely=0.45, anchor="center")
        self.vazio.lift()

    # ------------------------------------------------------------ ações
    def exportar(self) -> None:
        if not self.visiveis:
            messagebox.showinfo(NOME_APP, "Não há itens na lista para exportar.",
                                parent=self.root)
            return
        hoje = date.today()
        destino = filedialog.asksaveasfilename(
            parent=self.root, title="Exportar vencimentos", defaultextension=".xlsx",
            initialfile=f"vencimentos_{hoje:%Y-%m-%d}.xlsx",
            filetypes=[("Planilha do Excel", "*.xlsx")])
        if not destino:
            return
        from .exportar import exportar_xlsx
        try:
            n = exportar_xlsx(self.visiveis, destino, hoje, self._janela(),
                              self._texto_nota)
        except PermissionError:
            messagebox.showerror(NOME_APP, "Não foi possível salvar: o arquivo está aberto "
                                 "em outro programa ou a pasta não permite gravação.",
                                 parent=self.root)
            return
        if messagebox.askyesno(NOME_APP, f"{n} documento(s) exportado(s).\n\n"
                               "Deseja abrir o arquivo agora?", parent=self.root):
            self._abrir_arquivo(destino)

    def abrir_no_excel(self) -> None:
        if self.caminho:
            self._abrir_arquivo(self.caminho)

    def _abrir_arquivo(self, caminho) -> None:
        try:
            os.startfile(str(caminho))  # type: ignore[attr-defined]
        except (OSError, AttributeError) as e:
            messagebox.showerror(NOME_APP, f"Não foi possível abrir o arquivo:\n{e}",
                                 parent=self.root)

    def copiar_selecao(self, _evento=None) -> None:
        linhas = []
        for item in self.tree.selection():
            texto = self.tree.item(item, "text").strip()
            valores = [str(v) for v in self.tree.item(item, "values")]
            linhas.append("\t".join([texto] + valores))
        if linhas:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join(linhas))
            self._status(f"{len(linhas)} linha(s) copiada(s).")

    def _menu_contexto(self, evento) -> None:
        item = self.tree.identify_row(evento.y)
        if item and item not in self.tree.selection():
            self.tree.selection_set(item)
        self.menu.tk_popup(evento.x_root, evento.y_root)

    def _expandir(self, abrir: bool) -> None:
        for item in self.tree.get_children():
            self.tree.item(item, open=abrir)

    def mostrar_detalhes(self) -> None:
        if not self.leitura:
            return
        janela = tk.Toplevel(self.root)
        janela.title("Detalhes da leitura")
        janela.configure(bg=BG)
        janela.geometry("820x560")
        janela.transient(self.root)
        quadro = ttk.Frame(janela, padding=16)
        quadro.pack(fill="both", expand=True)
        txt = tk.Text(quadro, wrap="word", relief="flat", bg=SUPERFICIE, fg=TEXTO,
                      padx=14, pady=12, font=tkfont.nametofont("TkDefaultFont"),
                      highlightthickness=1, highlightbackground=BORDA)
        rol = ttk.Scrollbar(quadro, command=txt.yview)
        txt.configure(yscrollcommand=rol.set)
        txt.pack(side="left", fill="both", expand=True)
        rol.pack(side="right", fill="y")
        txt.tag_configure("h", font=self.fontes["negrito"], spacing1=10, spacing3=4)
        txt.tag_configure("suave", foreground=SUAVE)

        l = self.leitura
        txt.insert("end", "Arquivo\n", "h")
        txt.insert("end", f"{l.caminho}\n{len(l.registros)} linhas com datas lidas.\n")
        if l.abas_ignoradas:
            txt.insert("end", "Abas sem colunas de vencimento (ignoradas): "
                       + ", ".join(l.abas_ignoradas) + "\n", "suave")

        txt.insert("end", "\nColunas reconhecidas por aba\n", "h")
        vistos = set()
        for c in l.cabecalhos:
            assinatura = (c.aba, tuple(sorted(c.titulos.items())))
            if assinatura in vistos:
                continue
            vistos.add(assinatura)
            txt.insert("end", f"{c.aba} (cabeçalho na linha {c.linha})\n", "h")
            for d in DOCUMENTOS:
                titulo = c.titulos.get(d.chave)
                txt.insert("end", f"   {d.nome}: ")
                txt.insert("end", f"coluna “{titulo}”\n" if titulo else "não encontrada\n",
                           "" if titulo else "suave")

        nomes = {d.chave: d.nome for d in DOCUMENTOS}
        corrigidas = [(r, k, v) for r in l.registros for k, v in r.corrigidas.items()]
        ilegiveis = [(r, k, v) for r in l.registros for k, v in r.ilegiveis.items()]
        txt.insert("end", "\nDatas que não existem no calendário\n", "h")
        txt.insert("end", "Foram consideradas como o último dia do mês. Vale corrigir na "
                   "planilha.\n", "suave")
        for r, k, v in corrigidas or []:
            txt.insert("end", f"   {r.operacao}, linha {r.linha} — {r.nome or r.placa}: "
                       f"{nomes[k]} = {v}\n")
        if not corrigidas:
            txt.insert("end", "   Nenhuma.\n")
        txt.insert("end", "\nValores que parecem data mas não puderam ser lidos\n", "h")
        txt.insert("end", "Estes documentos não entram no alerta até serem corrigidos.\n",
                   "suave")
        for r, k, v in ilegiveis:
            txt.insert("end", f"   {r.operacao}, linha {r.linha} — {r.nome or r.placa}: "
                       f"{nomes[k]} = {v}\n")
        if not ilegiveis:
            txt.insert("end", "   Nenhum.\n")
        txt.configure(state="disabled")
        ttk.Button(janela, text="Fechar", command=janela.destroy).pack(pady=(0, 14))

    # ------------------------------------------------------------ seleção
    def _chave_selecao(self):
        sel = self.tree.selection()
        if not sel or sel[0] not in self._itens:
            return None
        a, p = self._itens[sel[0]]
        return (a.registro.operacao, a.registro.linha, p.chave if p else None)

    def _restaurar_selecao(self, chave) -> None:
        if not chave:
            return
        for iid, (a, p) in self._itens.items():
            if (a.registro.operacao, a.registro.linha, p.chave if p else None) == chave:
                self.tree.selection_set(iid)
                self.tree.see(iid)
                return

    def _selecionado(self) -> tuple[Alerta, Pendencia | None] | None:
        sel = self.tree.selection()
        return self._itens.get(sel[0]) if sel else None

    def _selecao_mudou(self) -> None:
        item = self._selecionado()
        estado = ["!disabled"] if item else ["disabled"]
        self.bt_renovar.state(estado)
        self.bt_whats.state(estado)
        self.bt_nota.state(estado)
        if not item:
            self.lbl_sel.configure(text="Selecione um motorista na lista para enviar "
                                        "WhatsApp ou registrar uma renovação.")
            return
        a, p = item
        texto = a.rotulo.title()
        if a.registro.placa:
            texto += f" · placa {a.registro.placa}"
        if p:
            texto += f" · {p.documento}"
        self.lbl_sel.configure(text=texto)

    def _duplo_clique(self, evento) -> str | None:
        iid = self.tree.identify_row(evento.y)
        if iid and self.tree.identify_column(evento.x) == self._coluna_id("notas"):
            self.tree.selection_set(iid)
            self.editar_nota()
            return "break"
        if iid and self._itens.get(iid, (None, None))[1] is not None:
            self.renovar()
            return "break"
        return None

    # ------------------------------------------------------------ notas
    def _coluna_id(self, nome: str) -> str:
        """'#N' usado pelo Treeview para a coluna (na ordem exibida)."""
        exibidas = list(self.tree["displaycolumns"])
        if exibidas == ["#all"]:
            exibidas = list(self.COLUNAS)
        return f"#{exibidas.index(nome) + 1}"

    def _texto_nota(self, reg, documento: str) -> str:
        nota = self.notas.obter(reg, documento)
        return nota.texto.replace("\n", " ") if nota else ""

    def _resumo_notas(self, reg, pendencias) -> str:
        """Texto da linha do motorista: a nota, se houver só uma, ou quantas são."""
        textos = [self._texto_nota(reg, p.chave) for p in pendencias]
        textos = [t for t in textos if t]
        if not textos:
            return ""
        return textos[0] if len(pendencias) == 1 else f"{len(textos)} nota(s) nos documentos"

    def editar_nota(self) -> None:
        """Abre um campo sobre a célula "Notas" da linha do documento selecionado."""
        sel = self.tree.selection()
        if not sel or sel[0] not in self._itens:
            return
        self._fechar_editor_nota(salvar=True)
        iid = sel[0]
        alerta, pend = self._itens[iid]
        if pend is None:
            filhos = self.tree.get_children(iid)
            if len(filhos) != 1:
                self.tree.item(iid, open=True)
                self._status("Selecione o documento (ASO, CNH, CRLV…) na linha de baixo para "
                             "escrever a nota dele.")
                return
            iid = filhos[0]
            alerta, pend = self._itens[iid]
            self.tree.selection_set(iid)
        self.tree.see(iid)
        self.tree.update_idletasks()
        caixa = self.tree.bbox(iid, "notas")
        if not caixa:  # coluna fora da área visível: rola até ela
            self.tree.xview_moveto(1.0)
            self.tree.update_idletasks()
            caixa = self.tree.bbox(iid, "notas")
        if not caixa:
            return
        x, y, largura, altura = caixa
        var = tk.StringVar(value=self._texto_nota(alerta.registro, pend.chave))
        editor = ttk.Entry(self.tree, textvariable=var)
        editor.place(x=x, y=y, width=largura, height=altura)
        editor.focus_set()
        editor.icursor("end")
        editor.select_range(0, "end")
        editor.registro = alerta.registro
        editor.pendencia = pend
        editor.var = var
        editor.bind("<Return>", lambda e: self._fechar_editor_nota(salvar=True))
        editor.bind("<Escape>", lambda e: self._fechar_editor_nota(salvar=False))
        editor.bind("<FocusOut>", lambda e: self._fechar_editor_nota(salvar=True))
        self._editor_nota = editor
        self._status(f"Nota do {pend.documento}: digite e tecle Enter para salvar (Esc "
                     f"cancela). Na planilha atualizada ela aparece na célula desse documento.")

    def _fechar_editor_nota(self, salvar: bool) -> None:
        editor, self._editor_nota = self._editor_nota, None
        if editor is None:
            return
        texto = editor.var.get().strip()
        reg, pend = editor.registro, editor.pendencia
        editor.destroy()
        if salvar and texto != self._texto_nota(reg, pend.chave):
            self.notas.definir(reg, pend.chave, texto)
            self.aplicar_filtros()
            quem = f"{pend.documento} de {(reg.nome or reg.placa).title()}"
            self._status(f"Nota salva: {quem}." if texto else f"Nota apagada: {quem}.")
        self.tree.focus_set()

    def _notas_para_planilha(self) -> dict[tuple[str, str], str]:
        """(aba, célula) -> texto: cada nota vai na célula da data do próprio documento."""
        por_celula: dict[tuple[str, str], list[tuple[str, str]]] = {}
        for a in self.alertas:
            for p in a.pendencias:
                nota = self.notas.obter(a.registro, p.chave)
                ref = a.registro.celulas.get(p.chave)
                if not nota or not ref:
                    continue
                texto = f"{nota.texto}\n(anotado em {nota.data})" if nota.data else nota.texto
                lista = por_celula.setdefault((a.registro.operacao, ref), [])
                if all(t != texto for _, t in lista):
                    lista.append(((a.registro.nome or "").title(), texto))
        resultado = {}
        for chave, lista in por_celula.items():
            if len(lista) == 1:
                resultado[chave] = lista[0][1]
            else:  # célula mesclada de dois motoristas do mesmo veículo
                resultado[chave] = "\n\n".join(f"{nome}: {t}" if nome else t for nome, t in lista)
        return resultado

    # ------------------------------------------------------------ WhatsApp
    def whatsapp(self) -> None:
        item = self._selecionado()
        if not item:
            return
        destino = DialogoWhatsApp(self.root, item[0],
                                  self.config.get("whatsapp_destino", "motorista")).exibir()
        if destino:
            self.config.set("whatsapp_destino", destino)
            self._status("WhatsApp aberto com a mensagem pronta. Confira e envie por lá.")

    # ------------------------------------------------------------ renovações
    def _reaplicar(self) -> int:
        """Recria os registros com as renovações. Retorna quantas foram concluídas."""
        if not self.leitura:
            return 0
        self.registros = copy.deepcopy(self.leitura.registros)
        pend, concl, perd = aplicar(self.registros, self.renovacoes)
        self.renov_pendentes, self.renov_perdidas = pend, perd
        mudou = len(pend) + len(perd) != len(self.renovacoes)
        self.renovacoes = pend + perd
        if mudou or concl:
            self.armazem.salvar(self.caminho, self.renovacoes)
        n = len(self.renovacoes)
        self.bt_renov.configure(text=f"Renovações ({n})" if n else "Renovações")
        return len(concl)

    def _mesmo_veiculo(self, reg: Registro, chave: str) -> list[Registro]:
        """Outras linhas do mesmo veículo com o mesmo vencimento deste documento."""
        if not reg.placa or not DOC_POR_CHAVE[chave].do_veiculo:
            return []
        venc = reg.datas.get(chave)
        return [r for r in self.registros
                if r is not reg and r.placa == reg.placa and chave in r.celulas
                and r.datas.get(chave) == venc]

    def renovar(self) -> None:
        item = self._selecionado()
        if not item:
            return
        alerta, pend = item
        reg = alerta.registro
        res = DialogoRenovar(self.root, alerta, pend,
                             lambda chave: len(self._mesmo_veiculo(reg, chave))).exibir()
        if not res:
            return
        chave, data_renov, novo, todos = res
        alvos = [reg] + (self._mesmo_veiculo(reg, chave) if todos else [])
        for r in alvos:
            self.renovacoes = [x for x in self.renovacoes
                               if x.identidade != (r.operacao, r.linha, chave)]
            self.renovacoes.append(Renovacao(
                r.operacao, r.linha, r.celulas[chave], chave, r.nome, r.placa,
                r.originais.get(chave, ""), novo, data_renov))
        self.armazem.salvar(self.caminho, self.renovacoes)
        self._reaplicar()
        self.analisar()
        doc = DOC_POR_CHAVE[chave].nome
        extra = f" (e mais {len(alvos) - 1} linha(s) do mesmo veículo)" if len(alvos) > 1 else ""
        self._status(f"Renovação registrada: {doc} de {alerta.rotulo.title()}{extra}, "
                     f"novo vencimento {novo:%d/%m/%Y}. Use “Baixar planilha atualizada” "
                     f"para levar à planilha.")

    def ver_renovacoes(self) -> None:
        if not self.leitura:
            return
        DialogoRenovacoes(self.root, self.renov_pendentes, self.renov_perdidas,
                          self._desfazer, self.baixar_planilha).exibir()

    def _desfazer(self, itens: list[Renovacao]) -> None:
        ids = {r.identidade for r in itens}
        self.renovacoes = [r for r in self.renovacoes if r.identidade not in ids]
        self.armazem.salvar(self.caminho, self.renovacoes)
        self._reaplicar()
        self.analisar()

    def baixar_planilha(self) -> None:
        if not self.caminho:
            return
        if self.caminho.suffix.lower() not in (".xlsx", ".xlsm"):
            messagebox.showinfo(NOME_APP, "A planilha atualizada só pode ser gerada a partir "
                                "de arquivos .xlsx.", parent=self.root)
            return
        notas = self._notas_para_planilha()
        if not self.renov_pendentes and not notas:
            messagebox.showinfo(NOME_APP, "Nenhuma renovação ou nota registrada ainda.\n\n"
                                "Selecione um documento na lista e clique em “Renovar…” ou "
                                "“Nota…”. Depois baixe a planilha para levar as alterações a ela.",
                                parent=self.root)
            return
        hoje = date.today()
        destino = filedialog.asksaveasfilename(
            parent=self.root, title="Baixar planilha atualizada", defaultextension=".xlsx",
            initialdir=self.caminho.parent,
            initialfile=f"{self.caminho.stem} - atualizada {hoje:%d-%m-%Y}{self.caminho.suffix}",
            filetypes=[("Planilha do Excel", f"*{self.caminho.suffix}")])
        if not destino:
            return
        from .planilha_xlsx import ErroGravacao, gravar_planilha_atualizada
        try:
            n, n_notas = gravar_planilha_atualizada(self.caminho, destino,
                                                    self.renov_pendentes, notas)
        except PermissionError:
            messagebox.showerror(NOME_APP, "Não foi possível salvar: o arquivo está aberto no "
                                 "Excel ou a pasta não permite gravação.", parent=self.root)
            return
        except (ErroGravacao, OSError, KeyError, ValueError) as e:
            messagebox.showerror(NOME_APP, f"Não foi possível gerar a planilha:\n{e}",
                                 parent=self.root)
            return
        sobrescreveu = Path(destino).resolve() == self.caminho.resolve()
        aviso = ""
        if self.renov_perdidas:
            aviso = (f"\n\nAtenção: {len(self.renov_perdidas)} renovação(ões) não entraram "
                     f"porque a linha não foi encontrada (veja em Renovações).")
        if sobrescreveu:
            messagebox.showinfo(NOME_APP, f"Planilha original atualizada: {n} data(s) e "
                                f"{n_notas} nota(s)." + aviso, parent=self.root)
            self.carregar(self.caminho)
            return
        if messagebox.askyesno(NOME_APP, f"Planilha atualizada salva com {n} data(s) "
                               f"renovada(s) e {n_notas} nota(s) nas células.{aviso}\n\nQuando essa planilha passar a ser a "
                               f"oficial, abra-a aqui: as renovações serão encerradas "
                               f"automaticamente.\n\nDeseja abrir o arquivo agora?",
                               parent=self.root):
            self._abrir_arquivo(destino)

    # ------------------------------------------------------------ util
    def _habilitar(self, ativo: bool) -> None:
        estado = ["!disabled"] if ativo else ["disabled"]
        for b in (self.bt_atualizar, self.bt_exportar, self.bt_baixar, self.bt_renov,
                  self.bt_mais):
            b.state(estado)
        if not ativo:
            for b in (self.bt_whats, self.bt_renovar, self.bt_nota):
                b.state(["disabled"])

    def _status(self, texto: str) -> None:
        self.status.configure(text=texto)

    def _fechar(self) -> None:
        if self.root.state() == "normal":
            self.config.set("geometria", self.root.geometry())
        self.root.destroy()


def _digitos(texto: str) -> str:
    return "".join(c for c in texto if c.isdigit())


def _ativar_dpi() -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    _ativar_dpi()
    root = tk.Tk()
    icone = asset("app.ico")
    if icone.exists():
        try:
            root.iconbitmap(default=str(icone))
        except tk.TclError:
            pass
    Aplicativo(root, argv[0] if argv else None)
    root.mainloop()
