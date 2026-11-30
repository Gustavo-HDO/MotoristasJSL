"""Leitura da planilha de motoristas e cálculo dos vencimentos.

A planilha pode ter várias abas (uma por operação), cada aba pode ter várias
seções (ITU, SOROCABA, AGREGADOS...) e cada seção repete o próprio cabeçalho.
O leitor percorre todas as abas, reconhece as linhas de cabeçalho pelas
palavras-chave das colunas e lê as linhas de dados abaixo de cada uma.
"""
from __future__ import annotations

import calendar
import csv
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import IntEnum
from pathlib import Path

JANELA_PADRAO = 15


# --------------------------------------------------------------------------
# Tipos de documento
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class TipoDocumento:
    chave: str
    nome: str
    #: Cada grupo é uma lista de prefixos que precisam aparecer todos
    #: (como início de palavra) no cabeçalho. Basta um grupo casar.
    regras: tuple[tuple[str, ...], ...]
    do_veiculo: bool = False


SEG_MOTORISTA = "seg_motorista"
SEG_VEICULO = "seg_veiculo"

DOCUMENTOS: tuple[TipoDocumento, ...] = (
    TipoDocumento("aso", "ASO", (("aso",), ("atestado", "saude"))),
    TipoDocumento(SEG_MOTORISTA, "Seguradora do motorista",
                  (("segur", "motorista"), ("segur", "condutor"))),
    TipoDocumento("toxicologico", "Exame toxicológico", (("toxicolog",),)),
    TipoDocumento("cnh", "CNH", (("cnh",),)),
    TipoDocumento(SEG_VEICULO, "Seguradora do veículo",
                  (("segur", "veic"), ("segur", "frota"), ("segur", "caminh")),
                  do_veiculo=True),
    TipoDocumento("crlv", "CRLV", (("crlv",),), do_veiculo=True),
    TipoDocumento("opacidade", "Opacidade e ruído",
                  (("opacid",), ("ruido",)), do_veiculo=True),
    TipoDocumento("crono", "Cronotacógrafo", (("crono",),), do_veiculo=True),
)
DOC_POR_CHAVE = {d.chave: d for d in DOCUMENTOS}


class Situacao(IntEnum):
    VENCIDO = 0
    HOJE = 1
    PROXIMO = 2

    @property
    def rotulo(self) -> str:
        return ("Vencido", "Vence hoje", "A vencer")[self]


# --------------------------------------------------------------------------
# Texto e datas
# --------------------------------------------------------------------------
def normalizar(texto: object) -> str:
    """Minúsculas, sem acento, só letras/números separados por espaço."""
    s = unicodedata.normalize("NFKD", str(texto or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _palavras(texto: object) -> list[str]:
    return normalizar(texto).split()


def _casa(palavras: list[str], grupo: tuple[str, ...]) -> bool:
    return all(any(p.startswith(k) for p in palavras) for k in grupo)


def _data_segura(ano: int, mes: int, dia: int) -> tuple[date, bool] | None:
    """Monta a data; se o dia não existe no mês (31/09), usa o último dia."""
    if ano < 100:
        ano += 2000
    if not (1 <= mes <= 12 and 1 <= dia <= 31 and 1900 <= ano <= 2200):
        return None
    ultimo = calendar.monthrange(ano, mes)[1]
    if dia > ultimo:
        return date(ano, mes, ultimo), True
    return date(ano, mes, dia), False


_RE_DMA = re.compile(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2}|\d{4})$")
_RE_AMD = re.compile(r"^(\d{4})[/.\-](\d{1,2})[/.\-](\d{1,2})$")
_RE_MA = re.compile(r"^(\d{1,2})[/.\-](\d{4})$")


def para_data(valor: object) -> tuple[date, bool] | None:
    """Converte o valor de uma célula em data.

    Retorna ``(data, corrigida)`` ou ``None`` se não for data. ``corrigida``
    indica que a data digitada não existia (ex.: 31/09) e foi ajustada.
    """
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, datetime):
        return valor.date(), False
    if isinstance(valor, date):
        return valor, False
    if isinstance(valor, (int, float)):
        if 20000 <= valor <= 80000:  # número de série do Excel
            return date(1899, 12, 30) + timedelta(days=int(valor)), False
        return None
    s = str(valor).strip()
    if not s:
        return None
    s = s.split()[0]  # remove a hora, se houver
    if m := _RE_DMA.match(s):
        return _data_segura(int(m[3]), int(m[2]), int(m[1]))
    if m := _RE_AMD.match(s):
        return _data_segura(int(m[1]), int(m[2]), int(m[3]))
    if m := _RE_MA.match(s):  # mês/ano: vale até o fim do mês
        mes, ano = int(m[1]), int(m[2])
        if 1 <= mes <= 12:
            return date(ano, mes, calendar.monthrange(ano, mes)[1]), False
    return None


# --------------------------------------------------------------------------
# Modelo
# --------------------------------------------------------------------------
@dataclass
class Registro:
    """Uma linha de dados da planilha."""
    operacao: str
    secao: str
    linha: int
    nome: str
    placa: str
    datas: dict[str, date] = field(default_factory=dict)
    corrigidas: dict[str, str] = field(default_factory=dict)  # chave -> texto original
    ilegiveis: dict[str, str] = field(default_factory=dict)   # parece data, mas não é
    contato: str = ""                 # celular do motorista
    cpf: str = ""
    proprietario: str = ""
    contato_proprietario: str = ""
    #: chave do documento -> célula real na planilha (ex.: "M50"); em células
    #: mescladas é a do canto superior esquerdo, onde o Excel guarda o valor.
    celulas: dict[str, str] = field(default_factory=dict)
    #: chave -> texto do vencimento como estava na planilha
    originais: dict[str, str] = field(default_factory=dict)
    #: chave -> renovação registrada no app (preenchido por renovacoes.aplicar)
    renovados: dict[str, object] = field(default_factory=dict)


@dataclass
class Cabecalho:
    """Mapeamento de colunas de uma linha de cabeçalho."""
    aba: str
    linha: int
    col_nome: int | None
    col_placa: int | None
    colunas: dict[str, int]          # chave do documento -> índice da coluna
    titulos: dict[str, str]          # chave do documento -> texto do cabeçalho
    col_contato: int | None = None
    col_cpf: int | None = None
    col_proprietario: int | None = None
    col_contato_proprietario: int | None = None


@dataclass
class Leitura:
    caminho: Path
    registros: list[Registro]
    cabecalhos: list[Cabecalho]
    abas_ignoradas: list[str]


@dataclass
class Pendencia:
    documento: str
    vencimento: date
    dias: int
    situacao: Situacao
    observacao: str = ""
    chave: str = ""


@dataclass
class Alerta:
    """Registro (motorista/veículo) com ao menos uma pendência."""
    registro: Registro
    pendencias: list[Pendencia]

    @property
    def pior(self) -> Pendencia:
        return self.pendencias[0]

    @property
    def rotulo(self) -> str:
        return self.registro.nome or f"Veículo {self.registro.placa}".strip()


class PlanilhaInvalida(Exception):
    pass


# --------------------------------------------------------------------------
# Leitura
# --------------------------------------------------------------------------
_PALAVRAS_NOME = ("motorista", "nome", "condutor", "colaborador", "funcionario")


def _detectar_cabecalho(linha: list[object], aba: str, num: int,
                        grupos: dict[int, str]) -> Cabecalho | None:
    textos = {i: v for i, v in enumerate(linha) if isinstance(v, str) and v.strip()}
    if len(textos) < 2:
        return None
    # Linha de dados tem datas/números; cabeçalho é só texto.
    if any(isinstance(v, (int, float, date)) and not isinstance(v, bool)
           for v in linha):
        return None

    palavras = {i: _palavras(t) for i, t in textos.items()}
    colunas: dict[str, int] = {}
    seg_ambiguas: list[int] = []
    for i, pal in palavras.items():
        for doc in DOCUMENTOS:
            if doc.chave not in colunas and any(_casa(pal, g) for g in doc.regras):
                colunas[doc.chave] = i
                break
        else:
            if any(p.startswith("segur") for p in pal):
                seg_ambiguas.append(i)

    col_nome = next((i for i, pal in palavras.items()
                     if pal and pal[0].startswith(_PALAVRAS_NOME)
                     and i not in colunas.values()), None)
    col_placa = next((i for i, pal in palavras.items() if pal and pal[0] == "placa"), None)
    if col_placa is None:
        col_placa = next((i for i, pal in palavras.items()
                          if pal and pal[0] == "cavalo"), None)

    # "SEGURADORA" sem dizer de quem: decide pelo bloco (DOCUMENTOS MOTORISTA /
    # DOCUMENTOS VEÍCULO) acima da coluna, ou pelo tipo da aba.
    for i in seg_ambiguas:
        bloco = next((g for c, g in sorted(grupos.items(), reverse=True) if c <= i), "")
        if "veic" in bloco:
            chave = SEG_VEICULO
        elif "motorista" in bloco:
            chave = SEG_MOTORISTA
        elif col_nome is None:
            chave = SEG_VEICULO
        else:
            chave = SEG_MOTORISTA if SEG_MOTORISTA not in colunas else SEG_VEICULO
        colunas.setdefault(chave, i)

    if not colunas or (col_nome is None and col_placa is None):
        return None

    # Contatos: "CONTATO MOTORISTA" / "CONTATO" logo após o CPF é do motorista;
    # o "CONTATO" depois de PROPRIETÁRIO (coluna J na aba TOYOTA) é do proprietário.
    col_cpf = next((i for i, pal in palavras.items() if pal and pal[0] == "cpf"), None)
    col_prop = next((i for i, pal in palavras.items()
                     if pal and pal[0].startswith("propriet")), None)
    col_contato = col_contato_prop = None
    for i in sorted(palavras):
        pal = palavras[i]
        if not pal or not pal[0].startswith(("contato", "telefone", "celular", "fone",
                                             "whats", "tel")):
            continue
        if any(p.startswith("propriet") for p in pal):
            col_contato_prop = col_contato_prop if col_contato_prop is not None else i
        elif any(p.startswith(_PALAVRAS_NOME) for p in pal):
            col_contato = col_contato if col_contato is not None else i
        elif col_contato is None and (col_prop is None or i < col_prop):
            col_contato = i
        elif col_contato_prop is None:
            col_contato_prop = i

    return Cabecalho(aba, num, col_nome, col_placa, colunas,
                     {k: str(linha[c]).strip() for k, c in colunas.items()},
                     col_contato, col_cpf, col_prop, col_contato_prop)


def _detectar_grupos(linha: list[object]) -> dict[int, str]:
    """Rótulos como 'DOCUMENTOS MOTORISTA' / 'DOCUMENTOS VEÍCULO'."""
    grupos = {}
    for i, v in enumerate(linha):
        n = normalizar(v) if isinstance(v, str) else ""
        if n.startswith("documento") or n.startswith("dados"):
            grupos[i] = n
    return grupos


def _texto(v: object) -> str:
    if v is None:
        return ""
    return re.sub(r"\s+", " ", str(v).replace("\xa0", " ")).strip()


def _parece_secao(linha: list[object], col_nome: int | None) -> str | None:
    """Linha com um único texto curto no começo (ex.: 'SOROCABA', 'TERCEIROS')."""
    preenchidas = [(i, _texto(v)) for i, v in enumerate(linha) if _texto(v)]
    principais = [(i, t) for i, t in preenchidas if not normalizar(t).startswith("documento")]
    # Um mesmo texto repetido em várias colunas é uma célula mesclada.
    if not principais or len({t for _, t in principais}) != 1:
        return None
    i, t = principais[0]
    if i > 1 or i == col_nome or len(t) > 40 or any(c.isdigit() for c in t):
        return None
    return t


Mesclagem = dict[tuple[int, int], tuple[int, int]]  # (lin, col) -> canto da mesclagem


def letra_coluna(col: int) -> str:
    """1 -> A, 27 -> AA."""
    s = ""
    while col:
        col, r = divmod(col - 1, 26)
        s = chr(65 + r) + s
    return s


def _ler_linhas_xlsx(caminho: Path) -> list[tuple[str, list[list[object]], Mesclagem]]:
    try:
        import openpyxl
    except ImportError as e:  # pragma: no cover
        raise PlanilhaInvalida("Biblioteca openpyxl não instalada.") from e
    try:
        wb = openpyxl.load_workbook(caminho, data_only=True)
    except Exception as e:
        raise PlanilhaInvalida(f"Não foi possível abrir a planilha:\n{e}") from e

    abas = []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            continue
        linhas = [list(r) for r in ws.iter_rows(values_only=True)]
        mescla: Mesclagem = {}
        # Células mescladas (ex.: placa de um veículo com dois motoristas):
        # repete o valor em todas as células da mesclagem.
        for faixa in ws.merged_cells.ranges:
            r0, c0 = faixa.min_row - 1, faixa.min_col - 1
            if r0 >= len(linhas) or c0 >= len(linhas[r0]):
                continue
            valor = linhas[r0][c0]
            for r in range(faixa.min_row - 1, min(faixa.max_row, len(linhas))):
                for c in range(faixa.min_col - 1, min(faixa.max_col, len(linhas[r]))):
                    linhas[r][c] = valor
                    mescla[(r, c)] = (r0, c0)
        abas.append((ws.title, linhas, mescla))
    wb.close()
    return abas


def _ler_linhas_csv(caminho: Path) -> list[tuple[str, list[list[object]], Mesclagem]]:
    bruto = caminho.read_bytes()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            texto = bruto.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialeto = csv.Sniffer().sniff(texto[:4096], delimiters=";,\t")
    except csv.Error:
        dialeto = csv.excel
        dialeto.delimiter = ";"
    linhas = [list(r) for r in csv.reader(texto.splitlines(), dialeto)]
    return [(caminho.stem, linhas, {})]


def ler_planilha(caminho: str | Path) -> Leitura:
    caminho = Path(caminho)
    ext = caminho.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        abas = _ler_linhas_xlsx(caminho)
    elif ext in (".csv", ".txt"):
        abas = _ler_linhas_csv(caminho)
    elif ext == ".xls":
        raise PlanilhaInvalida(
            "Arquivos .xls (Excel 97-2003) não são suportados.\n"
            "Abra no Excel e use 'Salvar como' > Pasta de Trabalho do Excel (.xlsx).")
    else:
        raise PlanilhaInvalida(f"Formato não suportado: {ext or 'sem extensão'}")

    registros: list[Registro] = []
    cabecalhos: list[Cabecalho] = []
    ignoradas: list[str] = []

    for aba, linhas, mescla in abas:
        cab: Cabecalho | None = None
        grupos: dict[int, str] = {}
        secao = ""
        achou = False
        for idx, linha in enumerate(linhas, start=1):
            if not any(_texto(v) for v in linha):
                continue
            if g := _detectar_grupos(linha):
                grupos = g
            novo = _detectar_cabecalho(linha, aba, idx, grupos)
            if novo:
                cab, achou = novo, True
                cabecalhos.append(novo)
                continue
            if (s := _parece_secao(linha, cab.col_nome if cab else None)) is not None:
                secao = s
                continue
            if cab is None:
                continue
            reg = _ler_registro(linha, cab, aba, secao, idx, mescla)
            if reg:
                registros.append(reg)
        if not achou:
            ignoradas.append(aba)

    if not cabecalhos:
        nomes = ", ".join(d.nome for d in DOCUMENTOS)
        raise PlanilhaInvalida(
            "Não encontrei colunas de vencimento nesta planilha.\n\n"
            f"O cabeçalho deve ter o nome do motorista ou a placa e ao menos "
            f"uma destas colunas: {nomes}.")
    return Leitura(caminho, registros, cabecalhos, ignoradas)


def _ler_registro(linha: list[object], cab: Cabecalho, aba: str, secao: str,
                  num: int, mescla: Mesclagem) -> Registro | None:
    def celula(i: int | None) -> object:
        return linha[i] if i is not None and i < len(linha) else None

    nome = _texto(celula(cab.col_nome))
    placa = _texto(celula(cab.col_placa)).upper()
    reg = Registro(aba, secao, num, nome, placa,
                   contato=_texto(celula(cab.col_contato)),
                   cpf=_texto(celula(cab.col_cpf)),
                   proprietario=_texto(celula(cab.col_proprietario)),
                   contato_proprietario=_texto(celula(cab.col_contato_proprietario)))
    for chave, col in cab.colunas.items():
        bruto = celula(col)
        r0, c0 = mescla.get((num - 1, col), (num - 1, col))
        reg.celulas[chave] = f"{letra_coluna(c0 + 1)}{r0 + 1}"
        if isinstance(bruto, (date, datetime)):
            reg.originais[chave] = bruto.strftime("%d/%m/%Y")
        elif _texto(bruto):
            reg.originais[chave] = _texto(bruto)
        conv = para_data(bruto)
        if conv:
            reg.datas[chave], corrigida = conv
            if corrigida:
                reg.corrigidas[chave] = _texto(bruto)
        elif any(c.isdigit() for c in _texto(bruto)):
            reg.ilegiveis[chave] = _texto(bruto)  # ex.: "09/09/208"
    if not (reg.datas or reg.ilegiveis) or not (nome or placa):
        return None
    return reg


# --------------------------------------------------------------------------
# Análise
# --------------------------------------------------------------------------
def classificar(dias: int, janela: int) -> Situacao | None:
    if dias < 0:
        return Situacao.VENCIDO
    if dias == 0:
        return Situacao.HOJE
    if dias <= janela:
        return Situacao.PROXIMO
    return None


def analisar(registros: list[Registro], hoje: date | None = None,
             janela: int = JANELA_PADRAO) -> list[Alerta]:
    """Lista os registros com documentos vencidos, vencendo hoje ou em até
    ``janela`` dias, do mais urgente para o menos urgente."""
    hoje = hoje or date.today()
    alertas = []
    for reg in registros:
        pend = []
        for chave, venc in reg.datas.items():
            dias = (venc - hoje).days
            sit = classificar(dias, janela)
            if sit is None:
                continue
            obs = ""
            if chave in reg.renovados:
                ren = reg.renovados[chave]
                obs = (f"Renovado no app em {ren.data_renovacao:%d/%m/%Y}; "
                       f"ainda não está na planilha original")
            elif chave in reg.corrigidas:
                obs = (f"Data inexistente na planilha ({reg.corrigidas[chave]}); "
                       f"considerado o último dia do mês")
            pend.append(Pendencia(DOC_POR_CHAVE[chave].nome, venc, dias, sit, obs, chave))
        if pend:
            pend.sort(key=lambda p: p.dias)
            alertas.append(Alerta(reg, pend))
    alertas.sort(key=lambda a: (a.pior.dias, a.rotulo.lower()))
    return alertas


def descrever_prazo(dias: int) -> str:
    if dias < -1:
        return f"Vencido há {-dias} dias"
    if dias == -1:
        return "Venceu ontem"
    if dias == 0:
        return "Vence hoje"
    if dias == 1:
        return "Amanhã"
    return f"Em {dias} dias"
