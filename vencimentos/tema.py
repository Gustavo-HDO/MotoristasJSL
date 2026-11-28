"""Identidade visual (cores da marca JSL) e caminho dos arquivos de imagem."""
import sys
from pathlib import Path

from .core import Situacao

# Cores da marca
JSL_VERMELHO = "#E30613"
JSL_VERMELHO_ATIVO = "#B8050F"
JSL_CINZA = "#7A7A7A"
JSL_GRAFITE = "#3D3D3D"

BG = "#F4F4F5"
SUPERFICIE = "#FFFFFF"
BORDA = "#DEDEE0"
TEXTO = "#262626"
SUAVE = "#666666"
PRIMARIA = JSL_VERMELHO
PRIMARIA_ATIVA = JSL_VERMELHO_ATIVO
PRIMARIA_DESABILITADA = "#F09CA1"
SELECAO = "#4A4A4A"          # linha selecionada na tabela (neutro, não confunde com "vencido")
CABECALHO_TABELA = "#ECECEC"
CABECALHO_TABELA_ATIVO = "#E0E0E0"
RODAPE = JSL_GRAFITE
RODAPE_TEXTO = "#E6E6E6"
WHATSAPP = "#128C4A"
WHATSAPP_ATIVO = "#0E6E3A"
ERRO = "#B3261E"

CORES = {  # situação -> (texto, fundo)
    Situacao.VENCIDO: ("#B3261E", "#FDECEC"),
    Situacao.HOJE: ("#B3470A", "#FFE8D6"),
    Situacao.PROXIMO: ("#7A5B00", "#FFF8DB"),
}

CREDITOS = ("Gestão de Agregados - João Victor", "App Desenvolvido - Gustavo Oliveira")


def asset(nome: str) -> Path:
    """Caminho de um arquivo em assets/, também dentro do .exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "assets" / nome
