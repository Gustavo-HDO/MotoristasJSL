"""Notas por documento (ex.: toxicológico do motorista X: "vai renovar semana que vem").

Ficam em %APPDATA%\\ControleVencimentos\\notas.json e são identificadas por
aba + nome + placa + documento, então continuam valendo se a linha mudar de
lugar ou se a planilha for trocada pela versão atualizada.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .core import Registro, normalizar


def _chave(reg: Registro, documento: str) -> str:
    return f"{reg.operacao}|{normalizar(reg.nome)}|{reg.placa}|{documento}"


@dataclass
class Nota:
    texto: str
    aba: str
    nome: str
    placa: str
    documento: str                  # chave do documento (ver core.DOCUMENTOS)
    atualizado_em: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    @property
    def data(self) -> str:
        try:
            return datetime.fromisoformat(self.atualizado_em).strftime("%d/%m/%Y")
        except ValueError:
            return ""


class ArmazemNotas:
    def __init__(self, arquivo: Path) -> None:
        self.arquivo = arquivo
        self.notas: dict[str, Nota] = {}
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            dados = {}
        for chave, d in dados.items():
            try:
                nota = Nota(**d)
            except TypeError:
                continue  # formato antigo (nota por motorista): descartado
            self.notas[chave] = nota

    def obter(self, reg: Registro, documento: str) -> Nota | None:
        return self.notas.get(_chave(reg, documento))

    def do_registro(self, reg: Registro) -> dict[str, Nota]:
        """Notas de todos os documentos de um motorista/veículo."""
        prefixo = _chave(reg, "")
        return {n.documento: n for k, n in self.notas.items() if k.startswith(prefixo)}

    def definir(self, reg: Registro, documento: str, texto: str) -> None:
        texto = texto.strip()
        chave = _chave(reg, documento)
        if texto:
            self.notas[chave] = Nota(texto, reg.operacao, reg.nome, reg.placa, documento)
        else:
            self.notas.pop(chave, None)
        self._salvar()

    def _salvar(self) -> None:
        tmp = self.arquivo.with_suffix(".tmp")
        dados = {k: asdict(n) for k, n in self.notas.items()}
        tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.arquivo)
