"""Gera assets/app.ico (ícone do .exe e da janela) a partir do símbolo da JSL.

Requer Pillow (instalado só no ambiente de build).
"""
from pathlib import Path

from PIL import Image

ASSETS = Path(__file__).resolve().parent.parent / "assets"
ORIGEM = ASSETS / "simbolo_jsl.png"
DESTINO = ASSETS / "app.ico"

if __name__ == "__main__":
    simbolo = Image.open(ORIGEM).convert("RGBA").resize((256, 256), Image.LANCZOS)
    simbolo.save(DESTINO, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                                 (128, 128), (256, 256)])
    print(f"Ícone gerado: {DESTINO}")
