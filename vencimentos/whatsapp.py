"""Números de telefone e mensagens de WhatsApp."""
from __future__ import annotations

import re
from urllib.parse import quote

from .core import Pendencia, Situacao


def normalizar_telefone(texto: str) -> str | None:
    """Converte '19 99740-1425' em '5519997401425'. None se não der para usar.

    Se a célula tiver mais de um número ('19 9999-0000 / 19 98888-1111'),
    usa o primeiro.
    """
    if not texto:
        return None
    primeiro = re.split(r"[/;,]|\s+e\s+|\s+ou\s+", str(texto))[0]
    digitos = re.sub(r"\D", "", primeiro)
    if digitos.startswith("0"):           # 019 99740-1425 (com 0 de longa distância)
        digitos = digitos.lstrip("0")
    if len(digitos) in (12, 13) and digitos.startswith("55"):
        return digitos
    if len(digitos) in (10, 11) and digitos[:2] != "00":
        return "55" + digitos
    return None


def formatar_telefone(numero: str) -> str:
    """'5519997401425' -> '(19) 99740-1425'."""
    n = numero[2:] if numero.startswith("55") else numero
    ddd, resto = n[:2], n[2:]
    return f"({ddd}) {resto[:-4]}-{resto[-4:]}"


def nome_proprio(nome: str) -> str:
    """'JOSÉ RICARDO DE ALMEIDA' -> 'José Ricardo de Almeida'."""
    minusculas = {"da", "de", "do", "das", "dos", "e"}
    return " ".join(p.lower() if i and p.lower() in minusculas else p.capitalize()
                    for i, p in enumerate(nome.split()))


def primeiro_nome(nome: str) -> str:
    partes = nome.split()
    return partes[0].capitalize() if partes else ""


def _linha_pendencia(p: Pendencia) -> str:
    venc = p.vencimento.strftime("%d/%m/%Y")
    if p.situacao is Situacao.VENCIDO:
        return f"• {p.documento}: vencido desde {venc}"
    if p.situacao is Situacao.HOJE:
        return f"• {p.documento}: vence hoje ({venc})"
    falta = "amanhã" if p.dias == 1 else f"em {p.dias} dias"
    return f"• {p.documento}: vence {falta} ({venc})"


def montar_mensagem(pendencias: list[Pendencia], motorista: str, placa: str = "",
                    destinatario: str = "", para_proprietario: bool = False) -> str:
    """Mensagem pronta e educada, listando os documentos em situação irregular."""
    saudacao = f"Olá, {primeiro_nome(destinatario)}! Tudo bem?" if destinatario else \
        "Olá! Tudo bem?"
    if para_proprietario:
        alvo = f"do motorista {nome_proprio(motorista)}" if motorista else "do veículo"
        if placa:
            alvo += f" (placa {placa})"
        intro = f"Aqui é da equipe de documentação. Os seguintes documentos {alvo} " \
                f"estão com pendência no nosso controle:"
    else:
        intro = "Aqui é da equipe de documentação. No nosso controle, os seguintes " \
                "documentos estão com pendência:"
    itens = "\n".join(_linha_pendencia(p) for p in pendencias)
    fecho = ("Pode providenciar a renovação e nos enviar o documento atualizado, por favor? "
             "Qualquer dúvida, estamos à disposição. Obrigado!")
    return f"{saudacao}\n\n{intro}\n\n{itens}\n\n{fecho}"


def link_whatsapp(numero: str, mensagem: str) -> str:
    return f"https://wa.me/{numero}?text={quote(mensagem)}"
