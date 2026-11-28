"""Gera assets/app.ico (usado no .exe e na janela). Requer Pillow (só no build)."""
from pathlib import Path

from PIL import Image, ImageDraw

DESTINO = Path(__file__).resolve().parent.parent / "assets" / "app.ico"


def desenhar(t: int = 256) -> Image.Image:
    img = Image.new("RGBA", (t, t), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = t / 256
    d.rounded_rectangle((8 * s, 8 * s, 248 * s, 248 * s), radius=48 * s, fill="#1F5FAD")
    # calendário
    d.rounded_rectangle((52 * s, 64 * s, 204 * s, 204 * s), radius=16 * s, fill="white")
    d.rectangle((52 * s, 96 * s, 204 * s, 104 * s), fill="#1F5FAD")
    for x in (88, 168):
        d.rounded_rectangle(((x - 8) * s, 44 * s, (x + 8) * s, 84 * s), radius=6 * s,
                            fill="white", outline="#1F5FAD", width=int(4 * s) or 1)
    # alerta
    d.ellipse((150 * s, 150 * s, 230 * s, 230 * s), fill="#D93025", outline="white",
              width=int(8 * s) or 1)
    d.rounded_rectangle((184 * s, 166 * s, 196 * s, 198 * s), radius=5 * s, fill="white")
    d.ellipse((183 * s, 204 * s, 197 * s, 218 * s), fill="white")
    return img


if __name__ == "__main__":
    DESTINO.parent.mkdir(exist_ok=True)
    desenhar().save(DESTINO, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                                    (128, 128), (256, 256)])
    print(f"Ícone gerado: {DESTINO}")
