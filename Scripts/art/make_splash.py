"""Makes the start-up picture and the window's icon out of two pictures taken in the game.

  LONGEST=700 COUNT=8 EVERY=0.3 bash Scripts/shoot.sh key 7 "KaijuPlace -17 -10 0, KaijuRivalPlace 34 -8 180, KaijuEye 2 92 3 14 -90 66,
      KaijuAfter 6 KaijuUltimate Fenrir 1, KaijuAfter 6.6 KaijuRivalPress Ultimate, KaijuAfter 7.6 KaijuPress Heavy"
  LONGEST=700 COUNT=6 EVERY=0.35 bash Scripts/shoot.sh icon 8.2 "KaijuPlace -60 -10 0, KaijuRivalPlace 34 -8 180, KaijuEye -24 12 20 9 -33 38,
      KaijuAfter 6 KaijuUltimate Fenrir 1, KaijuAfter 6.6 KaijuRivalPress Ultimate"
  python Scripts/art/make_splash.py Saved/Pictures/key_06.png Saved/Pictures/icon_05.png

Needs Pillow and numpy. UE is the folder Unreal is in; its Roboto is the lettering of the menus.
"""
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "..", "Content", "Splash")
FONTS = os.path.join(os.environ.get("UE", "E:/UE_5.9"), "Engine", "Content", "Slate", "Fonts")
NIGHT, PAPER, FOG, EMBER = (8, 11, 15), (241, 238, 232), (185, 194, 202), (232, 105, 42)
WIDE, HIGH = 1120, 630


def spaced(draw, at, text, font, fill, gap):
    """Letters further apart than the font sets them. Returns where the line ends."""
    x, y = at
    for letter in text:
        draw.text((x, y), letter, font=font, fill=fill, anchor="ls")
        x += draw.textlength(letter, font=font) + gap
    return x - gap


def splash(picture):
    # Between the two, with enough street under them for the name.
    big = picture.convert("RGB").crop((250, 40, 1900, 40 + 928)).resize((WIDE * 2, HIGH * 2), Image.LANCZOS)
    a = np.asarray(big, float) / 255
    y, x = np.mgrid[0:1:HIGH * 2j, 0:1:WIDE * 2j]
    dark = np.clip((y - 0.55) / 0.45, 0, 1) ** 1.3 * 0.93
    dark = np.maximum(dark, 0.45 * np.clip(np.hypot((x - 0.5) * 1.1, (y - 0.42) * 1.15) - 0.42, 0, 1))
    a = a * (1 - dark[..., None]) + np.array(NIGHT) / 255 * dark[..., None]
    big = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))
    draw = ImageDraw.Draw(big)
    left = 96
    end = spaced(draw, (left - 8, 1106), "KAIJU", ImageFont.truetype(os.path.join(FONTS, "Roboto-Black.ttf"), 190), PAPER, 17)
    draw.rectangle((left, 1138, end, 1141), fill=EMBER)
    spaced(draw, (left, 1190), "Golem against Fenrir. The city stays broken.", ImageFont.truetype(os.path.join(FONTS, "Roboto-Light.ttf"), 32), FOG, 1)
    big.resize((WIDE, HIGH), Image.LANCZOS).save(os.path.join(OUT, "Splash.png"), optimize=True)


def icon(picture):
    head = picture.convert("RGB").crop((500, 0, 1500, 1000)).resize((512, 512), Image.LANCZOS)
    y, x = np.mgrid[-1:1:512j, -1:1:512j]
    a = np.asarray(head, float) / 255
    # Whatever is not blue steps back, so that it still reads as a wolf's head at the size of a fingernail.
    blue = np.clip((a[..., 2] - a[..., 0]) * 6 + (a.min(-1) - 0.8) * 5, 0, 1)
    blue = np.asarray(Image.fromarray((blue * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(5)), float) / 255
    a = a * (0.30 + 0.85 * blue[..., None])
    a = np.clip(a, 0, 1) ** 0.86
    corner = np.clip((np.maximum(np.abs(x), np.abs(y)) - 0.0), 0, 1)
    inside = np.hypot(np.maximum(np.abs(x) - 0.78, 0), np.maximum(np.abs(y) - 0.78, 0)) < 0.2
    rgba = np.dstack([a * (1 - 0.25 * corner[..., None] ** 3), inside.astype(float)])
    made = Image.fromarray((rgba * 255).astype(np.uint8), "RGBA").resize((256, 256), Image.LANCZOS)
    made.save(os.path.join(OUT, "Kaiju.ico"), sizes=[(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
    return made


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    splash(Image.open(sys.argv[1]))
    icon(Image.open(sys.argv[2]))
    print("made", os.path.normpath(OUT))
