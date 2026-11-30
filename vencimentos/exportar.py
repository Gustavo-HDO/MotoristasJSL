"""Exporta a lista de vencimentos filtrada para Excel."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from .core import Alerta, Situacao, descrever_prazo

_CORES = {
    Situacao.VENCIDO: "FDECEC",
    Situacao.HOJE: "FFE8D6",
    Situacao.PROXIMO: "FFF8DB",
}


def exportar_xlsx(alertas: list[tuple[Alerta, list]], destino: str | Path,
                  hoje: date, janela: int, nota_de=None) -> int:
    """Grava uma linha por documento pendente. Retorna o total de linhas."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Vencimentos"
    ws["A1"] = f"Vencimentos até {janela} dias — gerado em {hoje:%d/%m/%Y}"
    ws["A1"].font = Font(bold=True, size=13)

    cab = ["Motorista", "CPF", "Placa", "Operação", "Seção", "Linha na planilha",
           "Documento", "Vencimento", "Dias", "Prazo", "Situação", "Observação", "Notas"]
    ws.append([])
    ws.append(cab)
    for c in range(1, len(cab) + 1):
        cel = ws.cell(row=3, column=c)
        cel.font = Font(bold=True, color="FFFFFF")
        cel.fill = PatternFill("solid", fgColor="3D3D3D")
        cel.alignment = Alignment(vertical="center")

    total = 0
    for alerta, pendencias in alertas:
        r = alerta.registro
        for p in pendencias:
            nota = nota_de(r, p.chave) if nota_de else ""
            ws.append([r.nome or "—", r.cpf, r.placa, r.operacao, r.secao, r.linha,
                       p.documento, p.vencimento, p.dias, descrever_prazo(p.dias),
                       p.situacao.rotulo, p.observacao, nota])
            linha = ws.max_row
            ws.cell(row=linha, column=8).number_format = "DD/MM/YYYY"
            fill = PatternFill("solid", fgColor=_CORES[p.situacao])
            for c in range(1, len(cab) + 1):
                ws.cell(row=linha, column=c).fill = fill
            total += 1

    larguras = [38, 16, 11, 18, 22, 10, 24, 12, 7, 18, 12, 45, 45]
    for i, w in enumerate(larguras, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A4"
    ws.auto_filter.ref = f"A3:{get_column_letter(len(cab))}{max(ws.max_row, 3)}"
    wb.save(destino)
    return total
