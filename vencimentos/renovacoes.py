"""Renovações registradas no app.

Ficam salvas em %APPDATA%\\ControleVencimentos\\renovacoes.json, separadas
por planilha, e são aplicadas por cima do que foi lido do arquivo até que a
própria planilha passe a ter a nova data (aí a renovação é dada como concluída).
"""
from __future__ import annotations

import calendar
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path

from .core import Registro, normalizar

#: Validade sugerida (em meses) ao renovar. Sempre editável na tela.
VALIDADE_MESES = {
    "aso": 12,
    "seg_motorista": 12,
    "toxicologico": 30,   # 2 anos e 6 meses
    "cnh": 120,           # 10 anos (5 anos a partir dos 50, 3 a partir dos 70)
    "seg_veiculo": 12,
    "crlv": 12,
    "opacidade": 12,
    "crono": 24,          # verificação periódica do Inmetro
}


def somar_meses(d: date, meses: int) -> date:
    total = d.month - 1 + meses
    ano, mes = d.year + total // 12, total % 12 + 1
    return date(ano, mes, min(d.day, calendar.monthrange(ano, mes)[1]))


def sugerir_vencimento(chave: str, renovado_em: date) -> date:
    return somar_meses(renovado_em, VALIDADE_MESES.get(chave, 12))


@dataclass
class Renovacao:
    aba: str
    linha: int
    celula: str                 # célula da planilha que recebe a nova data (ex.: "M50")
    chave: str                  # documento (ver core.DOCUMENTOS)
    nome: str
    placa: str
    vencimento_anterior: str    # como estava na planilha
    novo_vencimento: date
    data_renovacao: date
    registrado_em: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def para_dict(self) -> dict:
        d = asdict(self)
        d["novo_vencimento"] = self.novo_vencimento.isoformat()
        d["data_renovacao"] = self.data_renovacao.isoformat()
        return d

    @classmethod
    def de_dict(cls, d: dict) -> "Renovacao":
        d = dict(d)
        d["novo_vencimento"] = date.fromisoformat(d["novo_vencimento"])
        d["data_renovacao"] = date.fromisoformat(d["data_renovacao"])
        return cls(**d)

    @property
    def identidade(self) -> tuple:
        return (self.aba, self.linha, self.chave)


def _mesmo_registro(reg: Registro, ren: Renovacao) -> bool:
    return normalizar(reg.nome) == normalizar(ren.nome) and reg.placa == ren.placa


def aplicar(registros: list[Registro], renovacoes: list[Renovacao]
            ) -> tuple[list[Renovacao], list[Renovacao], list[Renovacao]]:
    """Aplica as renovações nos registros (altera os registros recebidos).

    Retorna ``(pendentes, concluidas, nao_localizadas)``:
    - pendentes: aplicadas aqui, mas ainda não gravadas na planilha original;
    - concluidas: a planilha já tem a nova data, não precisam mais ser guardadas;
    - nao_localizadas: a linha mudou de lugar e não foi achada pelo nome/placa.
    """
    por_linha = {(r.operacao, r.linha): r for r in registros}
    pendentes, concluidas, perdidas = [], [], []
    for ren in renovacoes:
        reg = por_linha.get((ren.aba, ren.linha))
        if reg is None or not _mesmo_registro(reg, ren) or ren.chave not in reg.celulas:
            # A linha pode ter mudado de lugar (linhas inseridas na planilha).
            reg = next((r for r in registros if r.operacao == ren.aba
                        and _mesmo_registro(r, ren) and ren.chave in r.celulas), None)
            if reg is None:
                perdidas.append(ren)
                continue
            ren.linha, ren.celula = reg.linha, reg.celulas[ren.chave]
        if reg.datas.get(ren.chave) == ren.novo_vencimento:
            concluidas.append(ren)
            continue
        reg.datas[ren.chave] = ren.novo_vencimento
        reg.corrigidas.pop(ren.chave, None)
        reg.ilegiveis.pop(ren.chave, None)
        reg.renovados[ren.chave] = ren
        pendentes.append(ren)
    return pendentes, concluidas, perdidas


class ArmazemRenovacoes:
    """Guarda as renovações em JSON, por planilha."""

    def __init__(self, arquivo: Path) -> None:
        self.arquivo = arquivo
        try:
            self.dados: dict[str, list[dict]] = json.loads(arquivo.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.dados = {}

    @staticmethod
    def _chave(planilha: Path) -> str:
        return os.path.normcase(os.path.abspath(planilha))

    def listar(self, planilha: Path) -> list[Renovacao]:
        itens = []
        for d in self.dados.get(self._chave(planilha), []):
            try:
                itens.append(Renovacao.de_dict(d))
            except (KeyError, TypeError, ValueError):
                continue
        return itens

    def salvar(self, planilha: Path, renovacoes: list[Renovacao]) -> None:
        chave = self._chave(planilha)
        if renovacoes:
            self.dados[chave] = [r.para_dict() for r in renovacoes]
        else:
            self.dados.pop(chave, None)
        tmp = self.arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.dados, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.arquivo)
