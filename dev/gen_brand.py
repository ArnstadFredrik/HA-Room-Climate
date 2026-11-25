"""Generer brand-bilder for Room Climate (HACS brand-sjekk)."""
import os

from PIL import Image, ImageDraw

BG = (30, 90, 158)  # HA-blaa tone
FG = (255, 255, 255)
OUT = "/config/brand_out"
os.makedirs(OUT, exist_ok=True)


def draw_icon(size: int, rounded: bool) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if rounded:
        d.rounded_rectangle([0, 0, size - 1, size - 1], radius=size // 5, fill=BG + (255,))
    else:
        d.rectangle([0, 0, size - 1, size - 1], fill=BG + (255,))
    # Enkel termometer-figur: sirkel + stilk
    cx, r = size // 2, size // 6
    bulb_r = size // 5
    stem_w = size // 10
    stem_top = int(size * 0.18)
    bulb_cy = int(size * 0.68)
    d.rounded_rectangle(
        [cx - stem_w // 2, stem_top, cx + stem_w // 2, bulb_cy],
        radius=stem_w // 2,
        fill=FG + (255,),
    )
    d.ellipse(
        [cx - bulb_r, bulb_cy - bulb_r, cx + bulb_r, bulb_cy + bulb_r],
        fill=FG + (255,),
    )
    return img


draw_icon(256, True).save(f"{OUT}/icon.png")
draw_icon(512, True).save(f"{OUT}/icon@2x.png")
draw_icon(256, False).save(f"{OUT}/logo.png")
draw_icon(512, False).save(f"{OUT}/logo@2x.png")
print("brand-bilder skrevet til", OUT)
