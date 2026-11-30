"""Notas livres sobre cada motorista (ex.: "vai renovar semana que vem").

Ficam em %APPDATA%\\ControleVencimentos\\notas.json e são identificadas por
aba + nome + placa, então continuam valendo se a linha mudar de lugar ou se a
planilha for trocada pela versão atualizada.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .core import Registro, normalizar


def chave_registro(reg: Registro) -> str:
    return f"{reg.operacao}|{normalizar(reg.nome)}|{reg.placa}"


@dataclass
class Nota:
    texto: str
    aba: str
    nome: str
    placa: str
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
            for chave, d in json.loads(arquivo.read_text(encoding="utf-8")).items():
                self.notas[chave] = Nota(**d)
        except (OSError, ValueError, TypeError):
            pass

    def obter(self, reg: Registro) -> Nota | None:
        return self.notas.get(chave_registro(reg))

    def definir(self, reg: Registro, texto: str) -> None:
        texto = texto.strip()
        chave = chave_registro(reg)
        if texto:
            self.notas[chave] = Nota(texto, reg.operacao, reg.nome, reg.placa)
        else:
            self.notas.pop(chave, None)
        self._salvar()

    def _salvar(self) -> None:
        tmp = self.arquivo.with_suffix(".tmp")
        dados = {k: asdict(n) for k, n in self.notas.items()}
        tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.arquivo)
