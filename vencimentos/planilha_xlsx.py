"""Gera uma cópia da planilha original com as datas renovadas.

Para a cópia ficar idêntica à original (logos, comentários, caixas de
seleção, formatação condicional, fórmulas), o arquivo .xlsx NÃO é reaberto e
salvo por uma biblioteca: só o XML das células alteradas é trocado dentro do
pacote e todo o resto é copiado byte a byte.
"""
from __future__ import annotations

import os
import posixpath
import re
import tempfile
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

from .renovacoes import Renovacao

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}
_FORMATOS_DATA_NATIVOS = set(range(14, 23)) | set(range(27, 37)) | {45, 46, 47} | set(range(50, 59))


class ErroGravacao(Exception):
    pass


def _caminhos_das_abas(z: zipfile.ZipFile) -> dict[str, str]:
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    alvo = {r.get("Id"): r.get("Target") for r in rels.findall("rel:Relationship", NS)}
    abas = {}
    for s in wb.findall("m:sheets/m:sheet", NS):
        destino = alvo.get(s.get(f"{{{NS['r']}}}id"), "")
        if destino.startswith("/"):
            caminho = destino.lstrip("/")
        else:
            caminho = posixpath.normpath(posixpath.join("xl", destino))
        abas[s.get("name")] = caminho
    return abas


def _usa_1904(z: zipfile.ZipFile) -> bool:
    return b'date1904="1"' in z.read("xl/workbook.xml") or \
        b"date1904=\"true\"" in z.read("xl/workbook.xml")


def _estilos_de_data(z: zipfile.ZipFile) -> set[int]:
    """Índices de cellXfs cujo formato numérico é de data."""
    try:
        st = ET.fromstring(z.read("xl/styles.xml"))
    except KeyError:
        return set()
    personalizados = {}
    for nf in st.findall("m:numFmts/m:numFmt", NS):
        codigo = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", nf.get("formatCode", "")).lower()
        personalizados[int(nf.get("numFmtId"))] = "d" in codigo or "y" in codigo
    datas = set()
    for i, xf in enumerate(st.findall("m:cellXfs/m:xf", NS)):
        fmt = int(xf.get("numFmtId", 0))
        if fmt in _FORMATOS_DATA_NATIVOS or personalizados.get(fmt):
            datas.add(i)
    return datas


def _serial(d: date, base_1904: bool) -> int:
    return (d - (date(1904, 1, 1) if base_1904 else date(1899, 12, 30))).days


def _separar(ref: str) -> tuple[str, int]:
    m = re.fullmatch(r"([A-Z]+)(\d+)", ref)
    if not m:
        raise ErroGravacao(f"Referência de célula inválida: {ref}")
    return m[1], int(m[2])


def _num_coluna(letras: str) -> int:
    n = 0
    for ch in letras:
        n = n * 26 + ord(ch) - 64
    return n


def _estilo_de_data_da_coluna(xml: str, coluna: str, estilos_data: set[int]) -> int | None:
    """Estilo de data mais usado nas outras células da mesma coluna."""
    usados = Counter(int(s) for s in re.findall(
        rf'<c r="{coluna}\d+"(?=[\s>/])[^>]*?\ss="(\d+)"', xml) if int(s) in estilos_data)
    return usados.most_common(1)[0][0] if usados else None


def _trocar_celula(xml: str, ref: str, serial: int, estilos_data: set[int]) -> str:
    coluna, linha = _separar(ref)
    padrao = re.compile(rf'<c r="{ref}"(?=[\s>/])([^>]*?)(?:/>|>.*?</c>)', re.S)
    m = padrao.search(xml)
    estilo = None
    if m:
        if ms := re.search(r'\ss="(\d+)"', m.group(1)):
            estilo = int(ms.group(1))
    if estilo not in estilos_data:
        estilo = _estilo_de_data_da_coluna(xml, coluna, estilos_data) or \
            (min(estilos_data) if estilos_data else estilo)
    atrib = f' s="{estilo}"' if estilo is not None else ""
    nova = f'<c r="{ref}"{atrib}><v>{serial}</v></c>'
    if m:
        return xml[:m.start()] + nova + xml[m.end():]

    # A célula não existe no XML: insere na linha, na ordem das colunas.
    mlinha = re.search(rf'<row r="{linha}"(?=[\s>/])[^>]*?(/>|>(.*?)</row>)', xml, re.S)
    if not mlinha:
        raise ErroGravacao(f"Linha {linha} não encontrada para gravar {ref}.")
    if mlinha.group(1) == "/>":
        inicio = mlinha.group(0)[:-2] + ">"
        return xml[:mlinha.start()] + inicio + nova + "</row>" + xml[mlinha.end():]
    alvo = _num_coluna(coluna)
    pos = mlinha.start(2)
    for mc in re.finditer(r'<c r="([A-Z]+)\d+"', mlinha.group(2)):
        if _num_coluna(mc.group(1)) > alvo:
            pos = mlinha.start(2) + mc.start()
            break
    else:
        pos = mlinha.end(2)
    return xml[:pos] + nova + xml[pos:]



# --------------------------------------------------------------------- notas
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_COMENTARIOS = f"{REL}/comments"
REL_VML = f"{REL}/vmlDrawing"
TIPO_COMENTARIOS = "application/vnd.openxmlformats-officedocument.spreadsheetml.comments+xml"
TIPO_VML = "application/vnd.openxmlformats-officedocument.vmlDrawing"
AUTOR = "Controle de Vencimentos"
_FONTE = '<sz val="11"/><color theme="1"/><rFont val="Calibri"/><family val="2"/><scheme val="minor"/>'
_VML_CABECALHO = (
    '<xml xmlns:v="urn:schemas-microsoft-com:vml" '
    'xmlns:o="urn:schemas-microsoft-com:office:office" '
    'xmlns:x="urn:schemas-microsoft-com:office:excel">\n'
    '<o:shapelayout v:ext="edit">\n<o:idmap v:ext="edit" data="{bloco}"/>\n</o:shapelayout>\n')
_VML_TIPO = (
    '<v:shapetype id="_x0000_t202" coordsize="21600,21600" o:spt="202" '
    'path="m,l,21600r21600,l21600,xe">\n<v:stroke joinstyle="miter"/>\n'
    '<v:path gradientshapeok="t" o:connecttype="rect"/>\n</v:shapetype>\n')
# Elementos que vêm depois de <legacyDrawing> no XML da aba (ordem do padrão OOXML).
_DEPOIS_DO_LEGACY = ("<legacyDrawingHF", "<drawingHF", "<picture", "<oleObjects", "<controls",
                     "<webPublishItems", "<tableParts", "<extLst", "</worksheet>")


def _esc(texto: str) -> str:
    return (texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


class _Pacote:
    """Lê as partes do .xlsx e guarda as que foram alteradas ou criadas."""

    def __init__(self, z: zipfile.ZipFile) -> None:
        self.z = z
        self.originais = set(z.namelist())
        self.novos: dict[str, bytes] = {}

    def existe(self, nome: str) -> bool:
        return nome in self.novos or nome in self.originais

    def ler(self, nome: str) -> str:
        dados = self.novos.get(nome)
        return (dados if dados is not None else self.z.read(nome)).decode("utf-8")

    def gravar(self, nome: str, texto: str) -> None:
        self.novos[nome] = texto.encode("utf-8")

    def nomes(self) -> set[str]:
        return self.originais | set(self.novos)

    def proximo_nome(self, modelo: str) -> str:
        n = 1
        while self.existe(modelo.format(n)):
            n += 1
        return modelo.format(n)


def _rels_da_aba(aba_xml: str) -> str:
    pasta, arquivo = posixpath.split(aba_xml)
    return f"{pasta}/_rels/{arquivo}.rels"


def _relacoes(rels: str) -> list[dict[str, str]]:
    return [dict(re.findall(r'(\w+)="([^"]*)"', m))
            for m in re.findall(r"<Relationship\b[^>]*>", rels)]


def _adicionar_relacao(rels: str, tipo: str, alvo: str) -> tuple[str, str]:
    ids = [int(n) for n in re.findall(r'Id="rId(\d+)"', rels)]
    rid = f"rId{max(ids, default=0) + 1}"
    nova = f'<Relationship Id="{rid}" Type="{tipo}" Target="{alvo}"/>'
    return rels.replace("</Relationships>", nova + "</Relationships>"), rid


def _tipos_de_conteudo(pacote: _Pacote, override: str | None = None, vml: bool = False) -> None:
    ct = pacote.ler("[Content_Types].xml")
    if override and f'PartName="/{override}"' not in ct:
        ct = ct.replace("</Types>", f'<Override PartName="/{override}" '
                                    f'ContentType="{TIPO_COMENTARIOS}"/></Types>')
    if vml and 'Extension="vml"' not in ct:
        ct = ct.replace("</Types>", f'<Default Extension="vml" ContentType="{TIPO_VML}"/></Types>')
    pacote.gravar("[Content_Types].xml", ct)


def _maior_id_de_forma(pacote: _Pacote) -> tuple[int, int]:
    """(maior id de forma _x0000_sN, maior bloco de idmap) em todos os VML."""
    maior_id, maior_bloco = 1024, 0
    for nome in pacote.nomes():
        if nome.endswith(".vml"):
            vml = pacote.ler(nome) if nome in pacote.novos else \
                pacote.z.read(nome).decode("utf-8", "replace")
            maior_id = max([maior_id] + [int(n) for n in re.findall(r"_x0000_s(\d+)", vml)])
            for dados in re.findall(r'<o:idmap[^>]*data="([\d,]+)"', vml):
                maior_bloco = max([maior_bloco] + [int(x) for x in dados.split(",") if x])
    return maior_id, maior_bloco


def _linhas_de_texto(texto: str) -> int:
    return sum(max(1, -(-len(linha) // 32)) for linha in texto.splitlines() or [""])


def _forma_vml(sid: int, linha0: int, col0: int, linhas_texto: int) -> str:
    altura = max(4, linhas_texto + 2)
    return (
        f'<v:shape id="_x0000_s{sid}" type="#_x0000_t202" style="position:absolute;'
        f'margin-left:0;margin-top:0;width:180pt;height:{altura * 15}pt;z-index:{sid % 10000};'
        f'visibility:hidden" fillcolor="infoBackground [80]" strokecolor="none [81]" '
        f'o:insetmode="auto">\n<v:fill color2="infoBackground [80]"/>\n'
        f'<v:shadow color="none [81]" obscured="t"/>\n<v:path o:connecttype="none"/>\n'
        f'<v:textbox style="mso-direction-alt:auto">\n<div style="text-align:left"></div>\n'
        f'</v:textbox>\n<x:ClientData ObjectType="Note">\n<x:MoveWithCells/>\n'
        f'<x:SizeWithCells/>\n<x:Anchor>{col0 + 1}, 15, {max(linha0 - 1, 0)}, 10, {col0 + 4}, '
        f'15, {max(linha0 - 1, 0) + altura}, 4</x:Anchor>\n<x:AutoFill>False</x:AutoFill>\n'
        f'<x:Row>{linha0}</x:Row>\n<x:Column>{col0}</x:Column>\n</x:ClientData>\n</v:shape>\n')


def _aumentar_forma(vml: str, linha0: int, col0: int, linhas_extra: int) -> str:
    """Aumenta a caixa de uma nota que já existia, para caber o texto acrescentado."""
    for m in re.finditer(r"<v:shape\b.*?</v:shape>", vml, re.S):
        forma = m.group(0)
        if re.search(rf"<x:Row>{linha0}</x:Row>\s*<x:Column>{col0}</x:Column>", forma):
            def ajustar(ma: re.Match) -> str:
                v = [x.strip() for x in ma.group(1).split(",")]
                if len(v) == 8:
                    v[6] = str(int(v[6]) + linhas_extra)
                return f"<x:Anchor>{', '.join(v)}</x:Anchor>"
            nova = re.sub(r"<x:Anchor>(.*?)</x:Anchor>", ajustar, forma, count=1)
            return vml[:m.start()] + nova + vml[m.end():]
    return vml


def _gravar_notas_na_aba(pacote: _Pacote, aba_xml: str, notas: dict[str, str]) -> int:
    rels_nome = _rels_da_aba(aba_xml)
    rels = pacote.ler(rels_nome) if pacote.existe(rels_nome) else (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships '
        'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"></Relationships>')
    pasta = posixpath.dirname(aba_xml)
    def resolver(destino: str) -> str:
        if destino.startswith("/"):          # caminho absoluto dentro do pacote
            return destino.lstrip("/")
        return posixpath.normpath(posixpath.join(pasta, destino))

    alvo = {r.get("Type"): resolver(r.get("Target", "")) for r in _relacoes(rels)}

    # Parte de comentários (notas)
    com_nome = alvo.get(REL_COMENTARIOS)
    if com_nome is None:
        com_nome = pacote.proximo_nome("xl/comments{}.xml")
        pacote.gravar(com_nome, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                                '<comments xmlns="http://schemas.openxmlformats.org/spreadsheetml'
                                '/2006/main"><authors></authors><commentList></commentList>'
                                '</comments>')
        rels, _ = _adicionar_relacao(rels, REL_COMENTARIOS,
                                     posixpath.relpath(com_nome, pasta))
        _tipos_de_conteudo(pacote, override=com_nome)

    # Desenho VML (a caixinha que aparece ao passar o mouse)
    vml_nome = alvo.get(REL_VML)
    maior_id, maior_bloco = _maior_id_de_forma(pacote)
    if vml_nome is None:
        vml_nome = pacote.proximo_nome("xl/drawings/vmlDrawing{}.vml")
        bloco = maior_bloco + 1
        pacote.gravar(vml_nome, _VML_CABECALHO.format(bloco=bloco) + _VML_TIPO + "</xml>")
        maior_id = max(maior_id, bloco * 1024)
        rels, rid = _adicionar_relacao(rels, REL_VML, posixpath.relpath(vml_nome, pasta))
        _tipos_de_conteudo(pacote, vml=True)
        aba = pacote.ler(aba_xml)
        if "xmlns:r=" not in aba[:aba.index(">", aba.index("<worksheet"))]:
            aba = aba.replace("<worksheet ", f'<worksheet xmlns:r="{REL}" ', 1)
        pos = min(aba.find(t) for t in _DEPOIS_DO_LEGACY if aba.find(t) >= 0)
        aba = aba[:pos] + f'<legacyDrawing r:id="{rid}"/>' + aba[pos:]
        pacote.gravar(aba_xml, aba)
    pacote.gravar(rels_nome, rels)

    com = pacote.ler(com_nome)
    vml = pacote.ler(vml_nome) if vml_nome in pacote.novos else \
        pacote.z.read(vml_nome).decode("utf-8", "replace")
    if "_x0000_t202" not in vml:
        vml = vml.replace("</o:shapelayout>", "</o:shapelayout>\n" + _VML_TIPO, 1) \
            if "</o:shapelayout>" in vml else vml.replace("</xml>", _VML_TIPO + "</xml>")

    com = com.replace("<authors/>", "<authors></authors>").replace(
        "<commentList/>", "<commentList></commentList>")
    autores = re.findall(r"<author>(.*?)</author>", com, re.S)
    if _esc(AUTOR) in autores:
        autor_id = autores.index(_esc(AUTOR))
    else:
        autor_id = len(autores)
        com = com.replace("</authors>", f"<author>{_esc(AUTOR)}</author></authors>", 1)

    gravadas = 0
    for ref, texto in notas.items():
        letras, linha = _separar(ref)
        linha0, col0 = linha - 1, _num_coluna(letras) - 1
        cabeca = (f'<r><rPr><b/>{_FONTE}</rPr><t xml:space="preserve">{_esc(AUTOR)}:</t></r>'
                  f'<r><rPr>{_FONTE}</rPr><t xml:space="preserve">\n{_esc(texto)}</t></r>')
        existente = re.search(rf'<comment ref="{ref}"[^>]*>.*?</comment>', com, re.S)
        if existente:
            if _esc(texto) in existente.group(0):
                continue  # a mesma nota já está lá
            bloco = existente.group(0).replace(
                "</text>", f'<r><rPr>{_FONTE}</rPr><t xml:space="preserve">\n\n</t></r>'
                           + cabeca + "</text>", 1)
            com = com[:existente.start()] + bloco + com[existente.end():]
            vml = _aumentar_forma(vml, linha0, col0, _linhas_de_texto(texto) + 2)
        else:
            com = com.replace("</commentList>", f'<comment ref="{ref}" authorId="{autor_id}" '
                                                f'shapeId="0"><text>{cabeca}</text></comment>'
                                                "</commentList>", 1)
            maior_id += 1
            vml = vml.replace("</xml>", _forma_vml(maior_id, linha0, col0,
                                                   _linhas_de_texto(texto) + 1) + "</xml>")
        gravadas += 1
    pacote.gravar(com_nome, com)
    pacote.gravar(vml_nome, vml)
    return gravadas


# --------------------------------------------------------------------- principal
def gravar_planilha_atualizada(origem: str | Path, destino: str | Path,
                               renovacoes: list[Renovacao],
                               notas: dict[tuple[str, str], str] | None = None
                               ) -> tuple[int, int]:
    """Copia ``origem`` para ``destino`` com as novas datas e as notas.

    ``notas`` mapeia (aba, célula) -> texto, gravado como anotação do Excel
    (aparece ao passar o mouse sobre a célula).
    Retorna (datas gravadas, notas gravadas).
    """
    origem, destino = Path(origem), Path(destino)
    if origem.suffix.lower() not in (".xlsx", ".xlsm"):
        raise ErroGravacao("Só é possível gerar a planilha atualizada a partir de .xlsx.")

    with zipfile.ZipFile(origem) as z:
        abas = _caminhos_das_abas(z)
        base_1904 = _usa_1904(z)
        estilos_data = _estilos_de_data(z)
        pacote = _Pacote(z)

        por_arquivo: dict[str, dict[str, Renovacao]] = {}
        for ren in renovacoes:
            if ren.aba not in abas:
                raise ErroGravacao(f"A aba “{ren.aba}” não existe mais na planilha.")
            por_arquivo.setdefault(abas[ren.aba], {})[ren.celula] = ren
        for caminho, celulas in por_arquivo.items():
            xml = pacote.ler(caminho)
            for ref, ren in celulas.items():
                xml = _trocar_celula(xml, ref, _serial(ren.novo_vencimento, base_1904),
                                     estilos_data)
            pacote.gravar(caminho, xml)

        notas_por_aba: dict[str, dict[str, str]] = {}
        for (aba, ref), texto in (notas or {}).items():
            if aba in abas and texto.strip():
                notas_por_aba.setdefault(abas[aba], {})[ref] = texto.strip()
        n_notas = sum(_gravar_notas_na_aba(pacote, caminho, celulas)
                      for caminho, celulas in notas_por_aba.items())

        fd, tmp = tempfile.mkstemp(suffix=".xlsx", dir=destino.parent)
        os.close(fd)
        try:
            with zipfile.ZipFile(tmp, "w") as saida:
                for info in z.infolist():
                    dados = pacote.novos.get(info.filename)
                    if dados is None:
                        dados = z.read(info.filename)
                    saida.writestr(info, dados, compress_type=info.compress_type)
                for nome in sorted(set(pacote.novos) - pacote.originais):
                    saida.writestr(nome, pacote.novos[nome], compress_type=zipfile.ZIP_DEFLATED)
            os.replace(tmp, destino)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
    return sum(len(c) for c in por_arquivo.values()), n_notas
