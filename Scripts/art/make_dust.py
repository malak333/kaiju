"""Makes the dust texture and the piece of broken street: python Scripts/art/make_dust.py

T_Dust.png holds four puffs, two by two. Red and green are the surface normal, blue how open to the sky, alpha the thickness.
"""
from pathlib import Path
import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parents[2] / "Art" / "Generated"
CELL = 512


def noise(rng, size, start, octaves):
    """Smooth noise around 0, about -1 to 1."""
    total = np.zeros((size, size))
    gain = 1.0
    for octave in range(octaves):
        cells = start * 2 ** octave
        grid = Image.fromarray(rng.standard_normal((cells + 3, cells + 3)).astype(np.float32))
        total += gain * np.asarray(grid.resize((size, size), Image.BICUBIC))
        gain *= 0.52
    return total / 1.6


def puff(seed):
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[-1:1:CELL * 1j, -1:1:CELL * 1j]
    x = x + 0.07 * noise(rng, CELL, 4, 5)
    y = y + 0.07 * noise(rng, CELL, 4, 5)
    height = np.zeros((CELL, CELL))
    thick = np.zeros((CELL, CELL))
    # A heap of round billows, big ones in the middle and small ones at the rim.
    for _ in range(90):
        far = 0.62 * rng.random() ** 0.6
        angle = rng.random() * 2 * np.pi
        size = (0.40 - 0.42 * far) * rng.uniform(0.6, 1.1)
        cx, cy, cz = far * np.cos(angle), far * np.sin(angle), rng.uniform(0, 0.35) * (1 - far)
        deep = np.sqrt(np.maximum(0.0, size ** 2 - (x - cx) ** 2 - (y - cy) ** 2))
        height = np.where(deep > 0, np.maximum(height, deep + cz), height)
        thick += deep
    height += 0.02 * noise(rng, CELL, 12, 4) * (thick > 0)
    soft = np.asarray(Image.fromarray(height.astype(np.float32)).resize((CELL // 4,) * 2, Image.BOX).resize((CELL,) * 2, Image.BICUBIC))
    dy, dx = np.gradient(soft * 0.6 + height * 0.4, 2 / CELL)
    long = np.sqrt((dx * 0.7) ** 2 + (dy * 0.7) ** 2 + 1)
    open_sky = np.clip(0.55 + (height - soft) * 9 + 0.35 * height / height.max(), 0, 1)
    rim = np.clip((1 - np.hypot(*np.mgrid[-1:1:CELL * 1j, -1:1:CELL * 1j])) / 0.35, 0, 1)
    alpha = (1 - np.exp(-thick * 2.4)) * rim ** 1.5 * np.clip(0.85 + 0.25 * noise(rng, CELL, 6, 5), 0, 1)
    # Up in the picture is up in the world.
    cell = np.dstack([-dx * 0.7 / long * 0.5 + 0.5, dy * 0.7 / long * 0.5 + 0.5, open_sky, alpha])
    return (np.clip(cell, 0, 1) * 255 + 0.5).astype(np.uint8)


def rock(path):
    """One rough lump about a metre wide."""
    rng = np.random.default_rng(5)
    gold = (1 + 5 ** 0.5) / 2
    points = [np.array(p, float) for p in [(-1, gold, 0), (1, gold, 0), (-1, -gold, 0), (1, -gold, 0), (0, -1, gold), (0, 1, gold),
                                           (0, -1, -gold), (0, 1, -gold), (gold, 0, -1), (gold, 0, 1), (-gold, 0, -1), (-gold, 0, 1)]]
    faces = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
             (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    for _ in range(2):
        middle, split = {}, []
        for a, b, c in faces:
            def between(p, q):
                key = (min(p, q), max(p, q))
                if key not in middle:
                    middle[key] = len(points)
                    points.append((points[p] + points[q]) / 2)
                return middle[key]
            ab, bc, ca = between(a, b), between(b, c), between(c, a)
            split += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        faces = split
    shape = np.array(points)
    shape /= np.linalg.norm(shape, axis=1, keepdims=True)
    # Broken stone is flat where it broke.
    for _ in range(11):
        way = rng.standard_normal(3)
        way /= np.linalg.norm(way)
        over = np.maximum(0, shape @ way - rng.uniform(0.45, 0.75))
        shape -= over[:, None] * way
    shape = shape * (0.62, 0.5, 0.42) + rng.normal(0, 0.012, shape.shape)
    with open(path, "w", newline="\n") as out:
        out.write("o SM_Grit\n")
        for p in shape * 100:
            out.write("v %.3f %.3f %.3f\n" % tuple(p))
        for p in shape:
            out.write("vt %.4f %.4f\n" % (p[0] + 0.5, p[1] + 0.5))
        for a, b, c in faces:
            out.write("f %d/%d %d/%d %d/%d\n" % (a + 1, a + 1, b + 1, b + 1, c + 1, c + 1))


OUT.mkdir(parents=True, exist_ok=True)
sheet = np.vstack([np.hstack([puff(1), puff(2)]), np.hstack([puff(3), puff(4)])])
Image.fromarray(sheet, "RGBA").save(OUT / "T_Dust.png")
rock(OUT / "SM_Grit.obj")
print("dust and grit ready")
