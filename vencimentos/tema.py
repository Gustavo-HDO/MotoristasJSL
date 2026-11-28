"""Cores compartilhadas pela interface."""
from .core import Situacao

BG = "#F3F5F8"
SUPERFICIE = "#FFFFFF"
BORDA = "#DDE2E8"
TEXTO = "#1F2933"
SUAVE = "#5F6B7A"
PRIMARIA = "#1F5FAD"
PRIMARIA_ATIVA = "#184C8C"
WHATSAPP = "#128C4A"
WHATSAPP_ATIVO = "#0E6E3A"
ERRO = "#A61B1B"

CORES = {  # situação -> (texto, fundo)
    Situacao.VENCIDO: ("#A61B1B", "#FDECEC"),
    Situacao.HOJE: ("#B3470A", "#FFE8D6"),
    Situacao.PROXIMO: ("#7A5B00", "#FFF8DB"),
}
