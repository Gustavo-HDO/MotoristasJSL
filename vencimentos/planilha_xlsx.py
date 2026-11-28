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


def gravar_planilha_atualizada(origem: str | Path, destino: str | Path,
                               renovacoes: list[Renovacao]) -> int:
    """Copia ``origem`` para ``destino`` com as novas datas. Retorna o nº de células."""
    origem, destino = Path(origem), Path(destino)
    if origem.suffix.lower() not in (".xlsx", ".xlsm"):
        raise ErroGravacao("Só é possível gerar a planilha atualizada a partir de .xlsx.")

    with zipfile.ZipFile(origem) as z:
        abas = _caminhos_das_abas(z)
        base_1904 = _usa_1904(z)
        estilos_data = _estilos_de_data(z)

        por_arquivo: dict[str, dict[str, Renovacao]] = {}
        for ren in renovacoes:
            if ren.aba not in abas:
                raise ErroGravacao(f"A aba “{ren.aba}” não existe mais na planilha.")
            por_arquivo.setdefault(abas[ren.aba], {})[ren.celula] = ren

        novos: dict[str, bytes] = {}
        for caminho, celulas in por_arquivo.items():
            xml = z.read(caminho).decode("utf-8")
            for ref, ren in celulas.items():
                xml = _trocar_celula(xml, ref, _serial(ren.novo_vencimento, base_1904),
                                     estilos_data)
            novos[caminho] = xml.encode("utf-8")

        fd, tmp = tempfile.mkstemp(suffix=".xlsx", dir=destino.parent)
        os.close(fd)
        try:
            with zipfile.ZipFile(tmp, "w") as saida:
                for info in z.infolist():
                    dados = novos.get(info.filename)
                    if dados is None:
                        dados = z.read(info.filename)
                    saida.writestr(info, dados, compress_type=info.compress_type)
            os.replace(tmp, destino)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
    return sum(len(c) for c in por_arquivo.values())
