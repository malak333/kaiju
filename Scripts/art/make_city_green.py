"""Paints what trees and the park need beside the sets of make_city_textures.py, in the same way: bark, schist, lawn, gravel, and a sheet of leaves.

    python make_city_green.py [--only Bark]

T_Foliage.png holds no colours, because every kind of tree tints its own leaves. Red is how light a spot is (0.5 = as tinted), green how
much light comes through, blue how far it has turned brown. Rows from below: plane, elm, pear, locust; four different leaves in each.
A leaf fills its square as SHAPES in city_trees_kit.py says: x from -0.64 to 0.64, y from -0.067 (stalk) to 1.044.
T_Litter.png are leaves on the ground, 3 m square. Alpha is a number for each leaf, so that the lawn can show few or many of them.
"""
import argparse
import sys
import time

import numpy as np
from PIL import Image, ImageDraw

import make_city_textures as sets
from make_city_textures import F, MM, OUT, as_bytes, blur, check, cracks, fbm, lin, over, palette, per_id, ramp, rng_of, save, shade, warp, worley, write_set

sets.SETS.update({"BarkPlane": (1.2, 1024, False), "BarkElm": (1.2, 1024, False), "Schist": (3, 2048, False), "Lawn": (2, 1024, False), "Gravel": (2, 1024, False)})


def make_bark_plane():
    """Smooth and mottled: old plates peel off and leave the next younger colour, each with a thin dark edge."""
    name = k = "BarkPlane"
    n = sets.SETS[name][1]
    fine = fbm(n, (k, "fine"), 40, 400, 0.7)
    bx, by = fbm(n, (k, "bx"), 2, 50, 1.3, sy=1.7), fbm(n, (k, "by"), 2, 50, 1.3)
    h, age = np.zeros((n, n), F), np.zeros((n, n), F)
    rim = np.zeros((n, n), F)
    for i, (cells, high, share) in enumerate(((5, 3, 0.62), (8, 5, 0.55), (13, 8, 0.45), (22, 13, 0.35))):
        _, net, ids, _, _ = worley(n, (k, i), cells, high, wx=0.42 * bx, wy=0.42 * by)
        there = (per_id(ids, k, "on", i) < share).astype(F)
        plate = there * ramp(net + 0.03 * fine, 0.02, 0.10)
        rim = np.maximum(rim, there * ramp(np.abs(net - 0.06), 0.06, 0.0)) * (1 - 0.5 * plate)
        h = np.maximum(h, plate * (1.0 + 0.5 * i) * MM * 0.9)
        age = np.where(plate > 0.5, (i + 0.6 * per_id(ids, k, "age", i)) / 4, age)
    grain = fbm(n, (k, "grain"), 20, 300, 0.7, sy=0.5)
    pores = ramp(fbm(n, (k, "pore"), 80, 420, 0.4, sx=2.5), 1.7, 2.6)
    h += 0.25 * MM * grain + 0.12 * MM * fine - 0.5 * MM * pores
    # New bark is cream, then olive, grey-green, and brown-grey where it is oldest.
    col = palette(np.clip(age + 0.05 * grain + 0.10 * fbm(n, (k, "tone"), 2, 30), 0, 1), "B7AE8C", "A39F7C", "868767", "74705A", "61584A", "564B3F")
    shade(col, 1 + 0.05 * fine)
    over(col, "4A4033", 0.55 * rim + 0.35 * pores)
    over(col, "6E7A4F", 0.25 * ramp(fbm(n, (k, "green"), 3, 60, 1.0), 0.6, 1.8))
    write_set(name, h, col, 0.80 + 0.05 * age + 0.03 * fine, strength=1.3)


def make_bark_elm():
    """Old bark, torn into long ridges that part and meet again, grey on top and red-brown in the furrows."""
    name = k = "BarkElm"
    n = sets.SETS[name][1]
    fine = fbm(n, (k, "fine"), 60, 480, 0.6)
    bx, by = fbm(n, (k, "bx"), 1.5, 14, 1.7, sy=2.0), fbm(n, (k, "by"), 1.5, 14, 1.7, sy=2.0)
    rag = fbm(n, (k, "rag"), 20, 300, 0.9, sy=2.5)
    x = (np.arange(n, dtype=F)[None] + 0.5) / n
    y = (np.arange(n, dtype=F)[:, None] + 0.5) / n
    # Two sets of slanting furrows cross in long diamonds.
    a = np.abs(np.sin(np.pi * (10 * x + 2 * y) + 0.95 * bx + 0.10 * rag))
    b = np.abs(np.sin(np.pi * (9 * x - 3 * y) + 0.95 * by + 0.10 * rag + 2))
    deep = np.minimum(ramp(a, 0.02, 0.75), ramp(b, 0.02, 0.75) + 0.45 * ramp(bx, 0.0, 1.2))
    _, net, ids, _, _ = worley(n, (k, "piece"), 14, 9, wx=0.22 * bx + 0.05 * rag, wy=0.2 * by + 0.05 * rag)
    cross = ramp(net, 0.0, 0.10)
    ridge = np.clip(deep * (0.70 + 0.30 * cross) + 0.05 * rag * deep, 0, 1)
    layer = fbm(n, (k, "layer"), 30, 400, 0.8, sy=5)
    h = (11 * ridge + 1.6 * (per_id(ids, k, 1) - 0.5) * ridge + 0.9 * layer * (0.4 + ridge) + 0.5 * fine) * MM
    col = palette(np.clip(0.08 + 0.72 * ridge + 0.08 * layer + 0.14 * (per_id(ids, k, 2) - 0.5), 0, 1), "2A2019", "42342A", "5E5145", "7A7065", "948C80")
    over(col, "76553C", 0.45 * ramp(ridge, 0.5, 0.2) * ramp(ridge, 0.02, 0.2))
    over(col, "7F8A66", 0.34 * ramp(fbm(n, (k, "lichen"), 4, 160, 0.9), 0.9, 2.0) * ridge)
    write_set(name, h, col, 0.90 + 0.03 * fine)


def make_schist():
    """Mica schist cut across its layers: hundreds of thin wavy leaves of grey, some lenses of white quartz, glittering scales."""
    name = k = "Schist"
    n = sets.SETS[name][1]
    fine = fbm(n, (k, "fine"), 120, 1000, 0.5)
    wave = fbm(n, (k, "wave"), 1.5, 40, 1.6, sx=2.2)
    fold = fbm(n, (k, "fold"), 4, 120, 1.2, sx=1.6)
    y = (np.arange(n, dtype=F)[:, None] + 0.5) / n
    v = y + (0.020 * wave + 0.0040 * fold)
    # Layers of different hardness: noise that only knows the height within the bed.
    depth = np.zeros((n, n), F)
    bed = np.zeros((n, n), F)
    r = rng_of(k, "beds")
    for waves, strong in ((14, 1.0), (37, 0.8), (90, 0.6), (210, 0.42)):
        line = r.standard_normal(waves)
        p = (v * waves) % waves
        i = np.floor(p).astype(np.int32) % waves
        f = ramp(p - np.floor(p), 0.55, 1.0)
        one = (line[i] * (1 - f) + line[(i + 1) % waves] * f).astype(F)
        depth += one * strong
        bed += one * strong * (waves < 100)
    depth /= depth.std()
    bed /= bed.std()
    grit = fbm(n, (k, "grit"), 30, 900, 0.6, sx=3)
    # Chips broken off along the layers.
    _, net, ids, _, _ = worley(n, (k, "chip"), 9, 26, wx=0.5 * fold, wy=0.35 * wave)
    chip = (per_id(ids, k, 1) - 0.5) * ramp(net, 0.0, 0.08)
    crack = np.maximum(cracks(n, k, 9, 700, 0.9, 0.10, 0.02, heading=np.pi / 2, spread=0.35), 0.6 * cracks(n, (k, 2), 26, 300, 0.7, 0.08, 0.01, heading=0.0, spread=0.12))
    crack = warp(crack, fine * 0.7, fold * 1.5)
    h = (3.2 * depth + 6.0 * chip + 0.9 * grit + 0.35 * fine - 9 * crack) * MM
    quartz = ramp(fbm(n, (k, "quartz"), 3, 90, 1.1, sx=7) + 0.25 * bed, 2.35, 2.75)
    h += 2.0 * MM * quartz
    col = palette(np.clip(0.46 + 0.13 * depth + 0.07 * grit + 0.10 * fbm(n, (k, "tone"), 2, 40), 0, 1), "3E4043", "55575A", "6C6E70", "85868A", "9C9C9C")
    over(col, "B9B4A8", 0.62 * quartz)
    over(col, "6B5A48", 0.42 * ramp(fbm(n, (k, "rust"), 3, 120, 1.0, sx=2), 0.9, 2.2))
    over(col, "2C2B2A", 0.75 * crack)
    # Scales of mica: single bright, smooth dots.
    _, _, ids, ox, oy = worley(n, (k, "mica"), 512)
    scale = (per_id(ids, k, "mica") < 0.055) * ramp(np.hypot(ox, oy * 1.6), 0.55, 0.35) * (1 - quartz)
    over(col, "C9CBD0", 0.55 * scale)
    lichen = ramp(fbm(n, (k, "lichen"), 5, 220, 0.9), 1.35, 1.9) * (1 - crack)
    over(col, "8D9484", 0.55 * lichen)
    over(col, "3A3B36", 0.5 * ramp(fbm(n, (k, "black"), 4, 160, 0.9, sy=2), 1.3, 2.3))
    write_set(name, h, col, np.clip(0.74 + 0.05 * grit - 0.05 * depth * 0.5 - 0.46 * scale + 0.12 * lichen, 0.2, 1), strength=1.0, keep=0.6)


# ---------------------------------------------------------------- the ground of the park

def make_lawn():
    """Mown grass from above. It stands in tufts, light at the tips and dark between them, because from the shoulder of a monster nobody
    sees blades any more, but tufts are still there."""
    name = k = "Lawn"
    tile, n, _ = sets.SETS[name]
    r = rng_of(k)
    big = 2 * n
    fine, lump = fbm(n, (k, "fine"), 80, 500, 0.4), fbm(n, (k, "lump"), 6, 120, 1.0)
    dry = fbm(n, (k, "dry"), 5, 40, 1.0)
    thatch = palette(np.clip(0.5 + 0.18 * lump + 0.16 * fine, 0, 1), "2C2A1A", "413C26", "5D5436")
    paint = Image.fromarray(as_bytes(sets.to_srgb(thatch))).resize((big, big))
    high = Image.fromarray((3 * MM * lump + 2 * MM * fine).astype(F)).resize((big, big))
    colours, heights = ImageDraw.Draw(paint), ImageDraw.Draw(high)
    greens = np.stack([lin(c) for c in ("38451F", "4A5727", "5D6931", "73793D", "8F8A50", "AC9F6E")])

    def blade(x, y, a, long, tone, light, z):
        """Three pieces, from the dark foot to the light tip, that lean over more and more."""
        c = greens[int(tone)] + (greens[int(tone) + 1] - greens[int(tone)]) * (tone - int(tone))
        bend = r.normal(0, 0.30)
        for i, (part, lit, wide) in enumerate(((0.40, 0.50, 4), (0.34, 0.92, 4), (0.26, 1.18, 3))):
            x1, y1 = x + np.cos(a + bend * i) * long * part, y + np.sin(a + bend * i) * long * part
            fill = tuple(int(v) for v in as_bytes(sets.to_srgb(np.clip(c * lit * light, 0, 1))))
            for ox in ((0,) if 90 < x < big - 90 else (0, -big, big)):
                for oy in ((0,) if 90 < y < big - 90 else (0, -big, big)):
                    colours.line([x + ox, y + oy, x1 + ox, y1 + oy], fill=fill, width=wide)
                    heights.line([x + ox, y + oy, x1 + ox, y1 + oy], fill=z + (0.012, 0.020, 0.017)[i], width=wide)
            x, y = x1, y1
    for i in range(3600):
        x, y = r.random(2) * big
        here = dry[int(y / 2) % n, int(x / 2) % n]
        size, z, light = r.uniform(0.030, 0.058), 0.016 * i / 3600 + r.uniform(0, 0.006), (0.62 + 0.42 * i / 3600) * r.uniform(0.86, 1.14)
        tone = 1.7 + 0.30 * here + r.normal(0, 0.42)
        lean, much = r.uniform(0, 2 * np.pi), r.uniform(0, 0.8)
        for a in r.uniform(0, 2 * np.pi, 26):
            long = size * r.uniform(0.55, 1.1) * (1 + much * np.cos(a - lean)) / tile * big
            blade(x + r.normal(0, 7), y + r.normal(0, 7), a, long, np.clip(tone + r.normal(0, 0.45), 0, 2.99) + 2 * (r.random() < 0.07), light, z)
    col = np.asarray(paint, F) / 255
    col = sets.halve(np.where(col <= 0.04045, col / 12.92, ((col + 0.055) / 1.055) ** 2.4)).astype(F)
    h = sets.halve(np.asarray(high, F))
    write_set(name, h, col, 0.85 + 0.03 * fine, strength=0.6, keep=0.2, ao=0.8)


def make_gravel():
    """Crushed stone, trodden into its own dust."""
    name = k = "Gravel"
    tile, n, _ = sets.SETS[name]
    r = rng_of(k)
    px = tile / n
    fine, lump = fbm(n, (k, "fine"), 120, 500, 0.3), fbm(n, (k, "lump"), 8, 160, 1.0)
    ground = 1.6 * MM * lump + 0.9 * MM * fine
    pile = sets.Pile(ground / px)
    sets.scatter(pile, r, 26000, 1.5, 7.5, 2.4, lambda r, s: dict(sets.rough_stone(r, s), sink=0.45))
    stone = ramp(pile.edge, 0.1, 0.9) * (pile.id > 0)
    # Dust fills the gaps and covers whatever lies low.
    dust = ramp(pile.z * px - ground, 2.4 * MM, 0.6 * MM) * ramp(lump, -1.6, 1.0)
    stone = stone * (1 - 0.85 * dust)
    h = np.where(stone > 0.05, pile.z * px, ground)
    col = palette(np.clip(0.5 + 0.12 * lump + 0.14 * fine, 0, 1), "69645A", "807A6E", "96907F")
    over(col, palette(per_id(pile.id, k, "tone"), "5B5A57", "7A776F", "9A958A", "877E70", "B2ADA2", "706C66"), 0.92 * stone)
    shade(col, 1 - 0.30 * sets.hollows(h, 3, 3 * MM))
    write_set(name, h, col, 0.90 - 0.10 * stone + 0.02 * fine, strength=0.8, keep=0.3)


# ---------------------------------------------------------------- leaves

def distance(x, y, a, b):
    """How far each point lies from the line a-b, and how far along (0 to 1)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = np.clip(((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy), 0, 1)
    return np.hypot(x - a[0] - t * dx, y - a[1] - t * dy), t


def veins(x, y, foot, tip, side, slant, reach, thick=0.011):
    """A rib with side ribs that leave it at the angle `slant` (radians) every 1 / side of its length."""
    d, t = distance(x, y, foot, tip)
    main = ramp(d, thick * 1.5, thick * 0.4) * (1 - 0.4 * t)
    long = np.hypot(tip[0] - foot[0], tip[1] - foot[1])
    ax, ay = (tip[0] - foot[0]) / long, (tip[1] - foot[1]) / long
    along, off = (x - foot[0]) * ax + (y - foot[1]) * ay, np.abs((x - foot[0]) * -ay + (y - foot[1]) * ax)
    p = (along / long - off / long / np.tan(slant)) * side + 1.6 * (off / long) ** 2
    near = np.abs(p - np.round(p)) / side * long * np.sin(slant)
    rib = ramp(near, thick * 0.9, thick * 0.2) * ramp(off, reach, reach * 0.4) * (along > 0) * (along < long) * (p > 0.2)
    return np.maximum(main, 0.55 * rib)


def make_foliage():
    n, cell = 1024, 256
    sheet = np.zeros((n, n, 3), F)
    big = 2 * cell
    y, x = np.mgrid[0:big, 0:big].astype(F)
    x = ((x + 0.5) / big - 0.5) * 1.28
    y = (1 - (y + 0.5) / big - 0.06) / 0.9
    for row, kind in enumerate(("plane", "elm", "pear", "locust")):
        for column in range(4):
            k = ("leaf", kind, column)
            soft, fine = fbm(big, (k, 1), 2, 20, 1.2), fbm(big, (k, 2), 30, 250, 0.6)
            if kind == "plane":
                rib = np.maximum.reduce([veins(x, y, (0, 0), tip, 8, 0.85, 0.16) for tip in ((0, 1), (-0.56, 0.60), (0.56, 0.60), (-0.50, 0.16), (0.50, 0.16))])
                edge = np.hypot(x, (y - 0.42) * 1.05) / 0.62
            elif kind == "locust":
                t = (y - 0.10) / 0.86 * 9
                p = np.round(np.clip(t, 0, 9))
                at = 0.10 + 0.86 * p / 9
                d, _ = distance(np.abs(x), y - at, (0, 0), (0.17, 0.024))
                rib = np.maximum(ramp(np.abs(x), 0.010, 0.004), 0.8 * ramp(d, 0.006, 0.002))
                edge = np.clip(d / 0.026, 0, 1) * 0.9
            else:
                rib = veins(x, y, (0, 0), (0, 1), 13 if kind == "elm" else 8, 0.80 if kind == "elm" else 1.0, 0.36, 0.013)
                edge = np.maximum(np.abs(x) / 0.31, np.abs(y - 0.48) / 0.53)
            pucker = blur(rib, 5) / max(blur(rib, 5).max(), 1e-3)
            # Spots and a dry edge, more on some leaves than on others.
            ill = rng_of(k).random()
            brown = np.clip(ramp(fbm(big, (k, 3), 5, 60, 0.9), 2.5 - ill, 3.1 - ill) + (0.25 + 0.55 * ill) * ramp(edge + 0.10 * soft + 0.05 * fine, 0.93, 1.12), 0, 1)
            light = 0.50 + 0.045 * soft + 0.03 * fine + 0.20 * rib - 0.09 * pucker - 0.07 * ramp(edge, 0.6, 1.0)
            through = 0.80 + 0.05 * soft - 0.42 * rib - 0.10 * pucker - 0.35 * brown
            one = np.stack([light, through, brown], -1)
            one = one.reshape(cell, 2, cell, 2, 3).mean((1, 3))
            top = n - (row + 1) * cell
            sheet[top:top + cell, column * cell:(column + 1) * cell] = one
    save(OUT / "T_Foliage.png", as_bytes(sheet))


def make_litter():
    n, big = 1024, 2048
    r = rng_of("litter")
    paint, number = np.zeros((big, big, 3), F), np.zeros((big, big), F)
    paint[:] = lin("6B4A26")
    lobes = np.array([(0, 1.0), (0.17, 0.80), (0.24, 0.56), (0.58, 0.60), (0.33, 0.28), (0.52, 0.16), (0.30, -0.05), (0, 0)])
    oval = np.array([(0, 1.0), (0.14, 0.85), (0.25, 0.6), (0.27, 0.35), (0.16, 0.10), (0, 0)])
    small = np.array([(0, 1.0), (0.20, 0.75), (0.24, 0.4), (0.13, 0.08), (0, 0)])
    for _ in range(1500):
        kind = r.choice(3, p=(0.30, 0.36, 0.34))
        size = (r.uniform(0.11, 0.17), r.uniform(0.07, 0.12), r.uniform(0.03, 0.045))[kind] / 3 * big
        shape = (lobes, oval, small)[kind] * (r.uniform(0.7, 1.0), 1)
        rim = np.vstack([shape, shape[-2:0:-1] * (-1, 1)]) - (0, 0.45)
        rim = rim * size * (1 + r.normal(0, 0.05, (len(rim), 1)))
        a = r.uniform(0, 2 * np.pi)
        turn = np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
        cx, cy, half = r.integers(big), r.integers(big), int(size * 0.8) + 3
        ys, xs = np.mgrid[-half:half + 1, -half:half + 1].astype(F)
        p = np.stack([xs, ys], -1) @ turn.T
        inside = np.zeros(xs.shape, bool)
        for (ax, ay), (bx, by) in zip(rim, np.roll(rim, -1, 0)):
            cross = ((ay > p[..., 1]) != (by > p[..., 1])) & (p[..., 0] < (bx - ax) * (p[..., 1] - ay) / (by - ay + 1e-9) + ax)
            inside ^= cross
        rib = np.abs(p[..., 0]) < max(size * 0.018, 0.8)
        lit = 1 + 0.30 * np.clip(p[..., 0] / size * 2, -1, 1) * r.choice((-1, 1)) - 0.35 * np.clip(np.hypot(p[..., 0], p[..., 1]) / size * 1.6 - 0.4, 0, 1)
        tone = palette(np.full((1, 1), r.beta(1.6, 1.4), F), "4A3220", "6E4A28", "91662F", "B48A36", "C2A044")[0, 0] if r.random() > 0.08 else lin("7C8038")
        color = tone * r.uniform(0.75, 1.15) * lit[..., None] * np.where(rib, 1.25, 1.0)[..., None]
        at = (cy + ys.astype(np.int32)) % big, (cx + xs.astype(np.int32)) % big
        paint[at] = np.where(inside[..., None], color, paint[at])
        number[at] = np.where(inside, 0.10 + 0.90 * r.random(), number[at])
    # Colour runs on under the rims, so that no dark seam shows round a leaf.
    there = (number > 0).astype(F)
    spread = np.stack([blur(paint[..., c] * there, 4) for c in range(3)], -1) / np.maximum(blur(there, 4), 0.02)[..., None]
    paint = np.where(there[..., None] > 0, paint, np.where(blur(there, 4)[..., None] > 0.02, spread, paint))
    small_paint, small_number = paint.reshape(n, 2, n, 2, 3).mean((1, 3)), number.reshape(n, 2, n, 2).mean((1, 3))
    save(OUT / "T_Litter.png", np.dstack([as_bytes(sets.to_srgb(small_paint)), as_bytes(small_number)]))


MAKERS = {"BarkPlane": make_bark_plane, "BarkElm": make_bark_elm, "Schist": make_schist, "Lawn": make_lawn, "Gravel": make_gravel, "Foliage": make_foliage, "Litter": make_litter}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--only", default="")
    args = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    names = [m for m in MAKERS if args.only in m]
    for name in names:
        t = time.time()
        MAKERS[name]()
        print(f"[green] {name} ({time.time() - t:.0f} s)", flush=True)
    sys.exit(1 if check([m for m in names if m in sets.SETS]) else 0)


if __name__ == "__main__":
    main()
