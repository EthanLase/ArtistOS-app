"""Genera los iconos de ArtistOS (logo «Clips») en assets/.

Reproducible: `python docs/branding/make_icons.py` (necesita Pillow).
La geometría es la de logos/icono-clips.svg (lienzo de 64 unidades, cinco clips).

Salidas (nombres que busca `flet build` 0.25.0):
  assets/icon.png          1024x1024, fondo a sangre (Windows y por defecto)
  assets/icon_android.png  1024x1024, solo el símbolo sobre transparente: primer
                           plano del icono adaptable (el fondo es un color, ver
                           pyproject.toml). Zona segura de Android: 66 % central.
  assets/splash.png        768x768, símbolo sobre transparente (el color de fondo
                           de la pantalla de arranque está en pyproject.toml)
"""
from pathlib import Path

from PIL import Image, ImageDraw

BG = "#0E1013"      # grafito
BRAND = "#19C2C9"   # cian
# (x, y, ancho, alto) en unidades de un lienzo de 64
CLIPS = [(26, 10, 12, 8), (20, 22, 24, 8), (14, 34, 36, 8), (8, 46, 16, 8), (40, 46, 16, 8)]
RADIUS = 1.5
SS = 4  # supermuestreo para bordes suaves

OUT = Path(__file__).resolve().parents[2] / "assets"


def symbol(size, frac, bg=None):
    """Símbolo centrado ocupando `frac` del lado, sobre `bg` o transparente."""
    big = size * SS
    img = Image.new("RGBA", (big, big), bg or (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    unit = big * frac / 64
    off = big * (1 - frac) / 2
    for x, y, w, h in CLIPS:
        d.rounded_rectangle(
            [off + x * unit, off + y * unit, off + (x + w) * unit, off + (y + h) * unit],
            radius=RADIUS * unit, fill=BRAND)
    return img.resize((size, size), Image.LANCZOS)


def main():
    OUT.mkdir(exist_ok=True)
    symbol(1024, 0.62, BG).convert("RGB").save(OUT / "icon.png")
    symbol(1024, 0.62).save(OUT / "icon_android.png")
    symbol(768, 0.62).save(OUT / "splash.png")
    print("Iconos escritos en", OUT)


if __name__ == "__main__":
    main()
