"""Paints every tileable texture set of the city from nothing but numpy, and checks the result.

    python make_city_textures.py                    write Art/Generated/City/T_*.png, then print the check table
    python make_city_textures.py --only Brick       only the textures whose name contains this text
    python make_city_textures.py --preview DIR      also write 3 x 3 and 10 x 10 tilings and a wall of all sets into DIR
    python make_city_textures.py --check            do not paint, only check the files on disk
    python make_city_textures.py --jobs 6 --out DIR

Same seeds, same files. No photos are used.

How it works
  1. Every pattern lives on a torus: noise is shaped in the Fourier domain, cells, courses, stones and cracks wrap round
     the edges. So everything tiles without any blending at the seams.
  2. A set first gets its HEIGHT, in metres, at real scale: joints, chips, pits, stones, cracks.
  3. Colour, dirt and roughness are painted with the help of that height (dust in the hollows, wear on the edges,
     water runs that start at the ledges), so that all maps tell the same story.
  4. Normal (DirectX: green points down the image) and ambient occlusion are measured from the height.
  5. The very lowest frequencies of colour are held back, so that no stain catches the eye when ten tiles repeat.

Image top is V up. Colours in the recipes are sRGB hex; all painting is done in linear light.
"""
import argparse
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[2] / "Art" / "Generated" / "City"
MM = 0.001
F = np.float32

# name: (tile size in metres, pixels, tintable)
SETS = {
    "BrickRed": (4, 2048, False), "BrickBrown": (4, 2048, False), "BrickPale": (4, 2048, True),
    "Limestone": (6, 2048, True), "Concrete": (6, 2048, True), "Panel": (6, 2048, True),
    "Terracotta": (4, 2048, True), "PaintedMetal": (3, 1024, True), "Steel": (4, 1024, True),
    "Rust": (3, 1024, False), "Corrugated": (2.4, 1024, True), "RoofTar": (6, 1024, False),
    "Asphalt": (8, 2048, False), "Sidewalk": (6, 2048, False), "Cobble": (4, 1024, False),
    "Dirt": (6, 1024, False), "Grass": (4, 1024, False), "Wood": (3, 1024, True),
    "Bark": (2, 1024, False), "Leaves": (2, 1024, True), "Rubble": (8, 2048, False), "Inside": (6, 2048, False),
}
EXTRAS = ["Grime", "Water", "Clouds"]


# ---------------------------------------------------------------- small helpers

def rng_of(*key):
    return np.random.default_rng(zlib.crc32(repr(key).encode()))


def lin(hexcode):
    c = np.array([int(hexcode[i:i + 2], 16) for i in (0, 2, 4)], F) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(F)


def to_srgb(x):
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.maximum(x, 1e-6) ** (1 / 2.4) - 0.055)


def ramp(x, a, b):
    """0 below a, 1 above b, smooth between. a > b turns it round."""
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def mix(a, b, m):
    return a + (b - a) * m


def over(col, paint, mask):
    """Lays a paint (hex, 3 numbers, or an image) over the colour, where the mask says so."""
    if isinstance(paint, str):
        paint = lin(paint)
    col += (paint - col) * np.clip(mask, 0, 1)[..., None]
    return col


def shade(col, factor):
    col *= factor[..., None]
    return col


def flat(n, colour):
    return np.broadcast_to(lin(colour), (n, n, 3)).copy()


def per_id(ids, *key):
    """One random number 0..1 for each stone, brick, cell."""
    return rng_of(*key).random(int(ids.max()) + 1, F)[ids]


def palette(t, *hexes):
    """Picks between colours: t = 0 is the first, 1 the last."""
    table = np.stack([lin(h) for h in hexes])
    p = np.clip(t, 0, 0.99999) * (len(hexes) - 1)
    i = p.astype(np.int32)
    return table[i] + (table[i + 1] - table[i]) * (p - i)[..., None].astype(F)


# ---------------------------------------------------------------- noise and filters on the torus

def fbm(n, key, lo, hi, beta=1.0, sx=1.0, sy=1.0):
    """Noise between lo and hi cycles per tile, mean 0, deviation 1. beta 1 = as strong in every octave.
    sy > 1 stretches it upright by that factor, sx > 1 lengthwise."""
    X = np.fft.rfft2(rng_of("fbm", key).standard_normal((n, n), F))
    fy = np.fft.fftfreq(n, 1 / n)[:, None].astype(F) * sy
    fx = np.fft.rfftfreq(n, 1 / n)[None].astype(F) * sx
    f = np.hypot(fx, fy)
    f[0, 0] = 1
    w = f ** -beta / (1 + (lo / f) ** 8) / (1 + (f / hi) ** 8)
    w[0, 0] = 0
    if sy > 1:
        w[0] *= 0.35        # a streak must end somewhere, or it would run through all tiles
    if sx > 1:
        w[:, 0] *= 0.35
    x = np.fft.irfft2(X * w, (n, n)).astype(F)
    return x / x.std()


def blur(x, sigma, sigma_y=None):
    n = x.shape[0]
    fy = np.fft.fftfreq(n)[:, None]
    fx = np.fft.rfftfreq(n)[None]
    sy = sigma if sigma_y is None else sigma_y
    w = np.exp(-2 * np.pi ** 2 * ((fx * sigma) ** 2 + (fy * sy) ** 2))
    return np.fft.irfft2(np.fft.rfft2(x) * w, x.shape).astype(F)


def run_down(source, length):
    """Dirty water: whatever leaves the source runs down the wall and fades over that many pixels."""
    n = source.shape[0]
    k = np.exp(-np.arange(n) / length)
    K = np.fft.rfft(k / (1 - np.exp(-n / length)))
    return np.fft.irfft(np.fft.rfft(source, axis=0) * K[:, None], n, axis=0).astype(F)


def warp(img, dx, dy):
    """Moves an image by dx, dy pixels (arrays), bilinear."""
    n = img.shape[0]
    y, x = np.mgrid[0:n, 0:n].astype(F)
    x, y = x + dx, y + dy
    x0, y0 = np.floor(x), np.floor(y)
    fx, fy = x - x0, y - y0
    x0, y0 = x0.astype(np.int32) % n, y0.astype(np.int32) % n
    x1, y1 = (x0 + 1) % n, (y0 + 1) % n
    return ((img[y0, x0] * (1 - fx) + img[y0, x1] * fx) * (1 - fy)
            + (img[y1, x0] * (1 - fx) + img[y1, x1] * fx) * fy).astype(F)


def worley(n, key, kx, ky=None, wx=0.0, wy=0.0, jitter=0.95):
    """Cells round random points. Returns nearest distance, distance to the border between two cells, cell number, and the
    offset from the cell's point; all in cells. wx, wy bend the cells (in cells)."""
    ky = ky or kx
    r = rng_of("worley", key)
    px = (r.random((ky, kx), F) - 0.5) * jitter + 0.5
    py = (r.random((ky, kx), F) - 0.5) * jitter + 0.5
    x = np.broadcast_to((np.arange(n, dtype=F) + 0.5)[None] / n * kx, (n, n)) + wx
    y = np.broadcast_to((np.arange(n, dtype=F) + 0.5)[:, None] / n * ky, (n, n)) + wy
    cx, cy = np.floor(x).astype(np.int32), np.floor(y).astype(np.int32)
    fx, fy = x - cx, y - cy
    f1 = np.full((n, n), 9, F)
    f2 = np.full((n, n), 9, F)
    ids = np.zeros((n, n), np.int32)
    ox, oy = np.zeros((n, n), F), np.zeros((n, n), F)
    for j in (-1, 0, 1):
        for i in (-1, 0, 1):
            ax, ay = (cx + i) % kx, (cy + j) % ky
            dx, dy = fx - i - px[ay, ax], fy - j - py[ay, ax]
            d = dx * dx + dy * dy
            near = d < f1
            f2 = np.where(near, f1, np.minimum(f2, d))
            f1 = np.where(near, d, f1)
            ids = np.where(near, ay * kx + ax, ids)
            ox, oy = np.where(near, dx, ox), np.where(near, dy, oy)
    f1, f2 = np.sqrt(f1), np.sqrt(f2)
    return f1, f2 - f1, ids, ox, oy


def at_points(img, k, ox, oy):
    """The value of an image at the point of each worley cell: turns soft noise into polygons."""
    n = img.shape[0]
    y, x = np.mgrid[0:n, 0:n].astype(F)
    return img[np.round(y - oy * n / k).astype(np.int32) % n, np.round(x - ox * n / k).astype(np.int32) % n]


def facets(n, key, k, wobble=0.35):
    """A broken face: every cell is a small plane with its own tilt. About -0.5..0.5."""
    wx, wy = fbm(n, (key, "x"), k * 0.5, k * 8) * wobble * 0.5, fbm(n, (key, "y"), k * 0.5, k * 8) * wobble * 0.5
    _, _, ids, ox, oy = worley(n, key, k, wx=wx, wy=wy)
    a, b, c = per_id(ids, key, 1) - 0.5, per_id(ids, key, 2) - 0.5, per_id(ids, key, 3) - 0.5
    return 1.2 * (a * ox + b * oy) + 0.45 * c


# ---------------------------------------------------------------- masonry

class Courses:
    """Rows of blocks. breaks[r] = sorted joints of row r, 0..1 across the tile. All lengths come back in metres."""

    def __init__(self, n, tile, breaks, wx=0.0, wy=0.0, upright=False):
        rows = len(breaks)
        x = (np.arange(n, dtype=F) + 0.5)[None] / n + np.broadcast_to(np.asarray(wx, F) / tile, (n, n))
        y = (np.arange(n, dtype=F) + 0.5)[:, None] / n + np.broadcast_to(np.asarray(wy, F) / tile, (n, n))
        x = x % 1.0
        y = (y % 1.0) * rows
        r = np.minimum(y.astype(np.int32), rows - 1)
        fy = y - r
        flat_breaks, start = [], []
        for i, b in enumerate(breaks):
            b = np.sort(np.asarray(b, np.float64) % 1.0)
            start.append(len(flat_breaks))
            flat_breaks += list(np.concatenate([[b[-1] - 1], b, [b[0] + 1]]) + 4 * i)
        flat_breaks, start = np.array(flat_breaks), np.array(start)
        count = np.array([len(b) for b in breaks])
        k = np.searchsorted(flat_breaks, x.astype(np.float64) + 4.0 * r, "right") - 1
        left = (flat_breaks[k] - 4 * r).astype(F)
        right = (flat_breaks[k + 1] - 4 * r).astype(F)
        self.row = r
        self.id = (start[r] + np.where(k - start[r] == 0, count[r], k - start[r])).astype(np.int32)
        self.left, self.right = (x - left) * tile, (right - x) * tile
        self.up, self.down = fy * tile / rows, (1 - fy) * tile / rows       # to the upper and lower joint
        self.cx, self.cy = ((left + right) / 2) % 1.0, (r + 0.5) / rows
        self.u = (x - left) / (right - left) * 2 - 1                         # -1..1 along the block
        self.v = fy * 2 - 1
        self.dx = np.minimum(self.left, self.right)
        self.dy = np.minimum(self.up, self.down)

    def inside(self, gap, corner):
        """Distance in from the edge of the block, with round corners. Negative in the joint."""
        a, b = self.dx - gap, self.dy - gap
        round_off = corner - np.hypot(np.maximum(corner - a, 0), np.maximum(corner - b, 0))
        return np.where((a < corner) & (b < corner), round_off, np.minimum(a, b))

    def at_centre(self, img):
        n = img.shape[0]
        return img[(self.cy * n).astype(np.int32) % n, (self.cx * n).astype(np.int32) % n]


def bond(rows, per_row, key, shift=0.5, wobble=0.0, slip=0.0):
    """Joints of a running bond: each second row is moved by half a block."""
    r = rng_of("bond", key)
    out = []
    for i in range(rows):
        k = per_row[i % len(per_row)]
        b = (np.arange(k) + (shift if i % 2 else 0) + r.normal(0, wobble, k) + r.normal(0, slip)) / k
        out.append(b % 1.0)
    return out


# ---------------------------------------------------------------- cracks and stones

def cracks(n, key, count, length, width, wander=0.25, branch=0.02, heading=None, spread=0.5):
    """Thin wandering lines, 0..1. length and width in pixels."""
    r = rng_of("cracks", key)
    big = Image.new("L", (2 * n, 2 * n))
    draw = ImageDraw.Draw(big)
    todo = [(r.random(2) * 2 * n, r.uniform(0, 2 * np.pi) if heading is None else heading + r.normal(0, spread),
             length * r.uniform(0.5, 1.4), width * r.uniform(0.6, 1.2)) for _ in range(count)]
    while todo:
        p, a, left, w = todo.pop()
        home, total, step = a, left, 9
        while left > 0:
            a = home + (a - home) * 0.93 + r.normal(0, wander)
            q = p + step * np.array([np.cos(a), np.sin(a)])
            now = max(1, int(round(2 * w * min(1, 0.35 + left / total) * r.uniform(0.6, 1.3))))
            for ox in (0, -2 * n, 2 * n):
                for oy in (0, -2 * n, 2 * n):
                    if -20 < p[0] + ox < 2 * n + 20 and -20 < p[1] + oy < 2 * n + 20:
                        draw.line([p[0] + ox, p[1] + oy, q[0] + ox, q[1] + oy], fill=255, width=now)
            p = q % (2 * n)
            left -= step / 2
            if r.random() < branch and w > 0.5:
                todo.append((p, a + r.choice([-1, 1]) * r.uniform(0.4, 1.2), left * r.uniform(0.2, 0.7), w * 0.7))
    return np.asarray(big.reduce(2), F) / 255


class Pile:
    """Loose things dropped on the ground one after another. Everything in pixels; the height too."""

    def __init__(self, ground):
        self.z = ground.astype(F).copy()
        self.n = ground.shape[0]
        self.id = np.zeros_like(self.z, np.int32)
        self.edge = np.zeros_like(self.z)          # how far from the rim of the thing on top
        self.u = np.zeros_like(self.z)
        self.v = np.zeros_like(self.z)
        self.count = 0

    def window(self, x, y, r):
        r = int(min(np.ceil(r) + 1, self.n // 2 - 1))
        ix, iy = np.arange(int(x) - r, int(x) + r + 1), np.arange(int(y) - r, int(y) + r + 1)
        return np.ix_(iy % self.n, ix % self.n), (ix - x).astype(F)[None], (iy - y).astype(F)[:, None]

    def put(self, w, h, inside, u, v, base):
        z = self.z[w]
        top = np.where(inside > 0, base + h, -1e9)
        wins = top > z
        self.count += 1
        self.z[w] = np.where(wins, top, z)
        self.id[w] = np.where(wins, self.count, self.id[w])
        self.edge[w] = np.where(wins, inside, self.edge[w])
        self.u[w] = np.where(wins, u, self.u[w])
        self.v[w] = np.where(wins, v, self.v[w])

    def stone(self, x, y, angles, dists, slopes, top, tilt, sink=0.3):
        """A lump cut by upright-ish planes and one tilted top plane."""
        w, dx, dy = self.window(x, y, max(dists) * 1.45)
        inside = np.full(np.broadcast_shapes(dx.shape, dy.shape), 1e9, F)
        h = top + tilt[0] * dx + tilt[1] * dy
        for a, d, s in zip(angles, dists, slopes):
            e = d - np.cos(a) * dx - np.sin(a) * dy
            inside = np.minimum(inside, e)
            h = np.minimum(h, e * s)
        c, s = np.cos(angles[0]), np.sin(angles[0])
        z = self.z[w]
        base = np.percentile(z[inside > 0], 55) if (inside > 0).any() else 0
        self.put(w, h, inside, c * dx + s * dy, -s * dx + c * dy, base - sink * top)

    def rod(self, x, y, heading, length, radius, r, lift=1.0, bend=0.06):
        """A bent bar, a branch, a cable."""
        a, step = heading, radius * 0.6
        for i in range(int(length / step)):
            w, dx, dy = self.window(x, y, radius * 1.6)
            q = dx * dx + dy * dy
            inside = radius - np.sqrt(q)
            h = np.sqrt(np.maximum(radius * radius - q, 0))
            c = self.count
            if i == 0:
                base = float(self.z[int(y) % self.n, int(x) % self.n]) + lift
            base = max(base - 0.02 * step, float(np.median(self.z[w])) - 0.4 * radius) if i % 6 == 0 else base
            self.put(w, h, inside, dx, dy, base)
            self.count = c if i else self.count         # one bar, one number
            a += r.normal(0, bend * 0.65)
            x, y = (x + np.cos(a) * step) % self.n, (y + np.sin(a) * step) % self.n
        return self.count


def rough_stone(r, size, flat_top=0.6):
    k = int(r.integers(5, 9))
    angles = np.sort((np.arange(k) + r.uniform(-0.35, 0.35, k)) / k * 2 * np.pi + r.uniform(0, 7))
    return dict(angles=angles, dists=size * r.uniform(0.62, 1.05, k), slopes=r.uniform(0.7, 2.6, k),
                top=size * r.uniform(0.35, 0.8) * flat_top, tilt=r.normal(0, 0.16, 2))


# ---------------------------------------------------------------- from height to files

def normals(h, tile, strength=1.0):
    px = tile / h.shape[0]
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / (2 * px) * strength
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) / (2 * px) * strength
    inv = 1 / np.sqrt(1 + dx * dx + dy * dy)
    return np.stack([-dx * inv, -dy * inv, inv], -1)        # DirectX: +y runs down the image, like the rows


def halve(x):
    n = x.shape[0]
    return x.reshape(n // 2, 2, n // 2, 2, *x.shape[2:]).mean((1, 3))


def occlusion(h, tile, reach=(1, 2, 4, 7, 12, 20, 34)):
    """Looks round from every pixel in eight directions and measures how much sky the surroundings take away."""
    px = tile / h.shape[0]
    total = np.zeros_like(h)
    for dx, dy in ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)):
        unit = np.hypot(dx, dy)
        top = np.zeros_like(h)
        for d in reach:
            s = (np.roll(h, (-dy * d, -dx * d), (0, 1)) - h) / (d * unit * px)
            np.maximum(top, s * (1 - d / (reach[-1] * 1.4)), out=top)
        total += top / np.sqrt(1 + top * top)
    return 1 - total / 8


def even_out(col, keep=0.45, below=2.5):
    """Holds back what is broader than a few parts of the tile: that is what the eye finds again ten tiles long."""
    n = col.shape[0]
    f = np.hypot(np.fft.fftfreq(n, 1 / n)[:, None], np.fft.rfftfreq(n, 1 / n)[None])
    w = keep + (1 - keep) * ramp(f, below * 0.6, below * 1.6)
    w[0, 0] = 1
    lum = col.mean(-1)
    calm = np.fft.irfft2(np.fft.rfft2(lum) * w, lum.shape).astype(F)
    return shade(col, np.clip(calm / np.maximum(lum, 1e-4), 0.6, 1.6))


def save(path, img):
    Image.fromarray(img).save(path, compress_level=7)


def as_bytes(x):
    return (np.clip(x, 0, 1) * 255 + 0.5).astype(np.uint8)


def write_set(name, h, col, rough, metal=0.0, strength=1.0, keep=0.45, ao=1.0):
    tile, n, _ = SETS[name]
    col = np.clip(even_out(col, keep), 0.02, 0.6)
    save(OUT / f"T_{name}_Color.png", as_bytes(to_srgb(col)))
    save(OUT / f"T_{name}_Normal.png", as_bytes(normals(h, tile, strength) * 0.5 + 0.5))
    small = halve(h)
    shadow = np.clip(1 - ao * (1 - occlusion(small, tile)), 0, 1)
    metal = np.broadcast_to(np.asarray(metal, F), h.shape)
    save(OUT / f"T_{name}_ORM.png",
         as_bytes(np.stack([shadow, np.clip(halve(rough), 0.05, 1), halve(metal)], -1)))


def hollows(h, sigma, depth):
    """Where dust and soot stay: lower than the surroundings. 0..1"""
    return np.clip((blur(h, sigma) - h) / depth, 0, 1)


# ================================================================ the sets
# ---------------------------------------------------------------- brick

def brick(name, tones, mortar, soot, coat=None):
    tile, n, _ = SETS[name]
    rows, k = 60, name
    edge = fbm(n, (k, "edge"), 50, 700, 0.8)
    breaks = bond(rows, [19], k, wobble=0.012, slip=0.02)
    for i in range(3, rows, 6):                         # common bond: every sixth course shows the ends of the bricks
        breaks[i] = bond(1, [38], (k, i), wobble=0.02, slip=0.05)[0]
    c = Courses(n, tile, breaks, fbm(n, (k, "wx"), 6, 60) * 1.2 * MM, fbm(n, (k, "wy"), 4, 60) * 1.3 * MM)
    a, b, d, e = (per_id(c.id, k, i) for i in range(4))
    gap = (4.2 + 2.6 * a) * MM
    inside = c.inside(gap, 5 * MM) + edge * 0.7 * MM
    chipped = (d > 0.72) * np.maximum(fbm(n, (k, "chip"), 20, 160) - 0.4, 0) * 7 * MM * ramp(c.inside(gap, 20 * MM), 22 * MM, 0)
    inside = inside - chipped
    face = ramp(inside, -0.8 * MM, 1.6 * MM)

    grain = fbm(n, (k, "grain"), 250, 1000, 0.4)
    clay = fbm(n, (k, "clay"), 40, 500, 0.9)
    drag = fbm(n, (k, "drag"), 60, 700, 0.8, sy=7)      # marks of the wire that cut the clay
    pits = ramp(fbm(n, (k, "pits"), 90, 500, 0.5), 1.7, 2.6)
    old = fbm(n, (k, "old"), 2, 24)                     # where the wall has suffered more
    joint = fbm(n, (k, "joint"), 5, 90)
    sand = fbm(n, (k, "sand"), 300, 1000, 0.2)

    spall = ((e < 0.035) | ((e < 0.14) & (c.at_centre(old) > 0.8))) * ramp(fbm(n, (k, "spall"), 12, 200, 1.1) + 0.7, 0, 0.35)
    spall = spall * ramp(inside, 0, 5 * MM)
    brick_h = (a - 0.5) * 3 * MM + (b - 0.5) * c.v * 2.4 * MM + (d - 0.5) * c.u * 2.6 * MM
    brick_h += 1.6 * MM * (ramp(inside, -1 * MM, 7 * MM) - 1)
    brick_h += (clay * 0.32 + drag * 0.10 + grain * 0.10 - pits * 1.3) * MM
    brick_h -= spall * (5.0 + 1.2 * fbm(n, (k, "spall2"), 25, 700, 1.1)) * MM
    mortar_h = (-6.0 + 1.5 * joint + 0.30 * sand + 0.4 * clay - 2.6 * ramp(old, 0.9, 2.2)) * MM
    mortar_h = np.minimum(mortar_h, -1.2 * MM)
    h = mix(mortar_h, brick_h, face)

    # colour
    area = c.at_centre(fbm(n, (k, "area"), 1.5, 14, 0.9))
    repair = (area > 1.55).astype(F)                    # a few places were rebuilt with another batch
    tone = np.clip(0.5 + (b - 0.5) * 0.75 + 0.07 * area + 0.10 * clay * (0.4 + a), 0, 1)
    bricks = palette(np.where(repair > 0, tone * 0.55 + 0.45, tone), *tones)
    shade(bricks, 1 + 0.16 * (a - 0.5) + 0.05 * grain + 0.05 * drag)
    burnt = (e > 0.86) * ramp(c.u * np.where(a > 0.5, 1, -1) + 0.3 * clay, -0.2, 0.8)
    over(bricks, tones[0], 0.55 * burnt)
    over(bricks, "3A2C28", 0.55 * pits)
    over(bricks, tones[-1], spall * 0.65)
    shade(bricks, 1 + spall * 0.12 * fbm(n, (k, "spall3"), 100, 700, 0.7))
    mort = palette(np.clip(0.45 + 0.16 * joint + 0.35 * (repair - 0.2), 0, 1), *mortar)
    shade(mort, 1 + 0.10 * sand + 0.05 * clay)
    col = mix(mort, bricks, face[..., None])
    smear = face * ramp(inside, 14 * MM, 0) * ramp(joint + 0.4 * clay, 0.6, 1.8)      # mortar smeared over the edges
    over(col, mortar[1], 0.4 * smear)
    rough = mix(0.95, 0.84 + 0.04 * clay - 0.05 * (b - 0.5), face)

    if coat:                                            # old paint over everything, flaking off
        h_soft = blur(h, 1.6)
        weak = fbm(n, (k, "peel"), 8, 160, 1.0) + 0.20 * old + 0.7 * hollows(h, 6, 5 * MM) + 0.55 * (d - 0.5)
        gone = ramp(weak, 1.95, 2.12)
        near = ramp(weak, 1.6, 2.0) * (1 - gone)
        brush = fbm(n, (k, "brush"), 60, 800, 0.7, sx=5)
        paint = palette(np.clip(0.5 + 0.22 * fbm(n, (k, "tone"), 3, 90) + 0.16 * (b - 0.5), 0, 1), *coat)
        shade(paint, 1 + 0.02 * brush + 0.02 * grain)
        h = mix(h_soft + (0.7 + 0.06 * brush + 0.5 * near) * MM, h, gone)
        col = mix(paint, col, gone[..., None])
        rough = mix(0.72 + 0.05 * clay, rough, gone)

    # soot, water and salt
    streak = fbm(n, (k, "streak"), 6, 160, 0.9, sy=9)
    deep = hollows(h, 8, 7 * MM)
    dirt = np.clip(0.42 + 0.26 * old + 0.24 * streak + 0.10 * clay, 0, 1.3)
    shade(col, 1 - soot * dirt * (0.5 + 0.5 * deep))
    over(col, "2E2A27", soot * 0.45 * ramp(dirt + 0.3 * deep, 0.75, 1.35))
    salt = ramp(fbm(n, (k, "salt"), 4, 60, 1.1) + 0.30 * clay + 0.6 * streak, 1.2, 3.6)
    over(col, "B9B0A4", 0.34 * salt * (1 - 0.4 * deep))
    write_set(name, h, col, rough + 0.03 * salt)


def make_brick_red():
    brick("BrickRed", ("4A302A", "694036", "7B4A3D", "8B5746", "A2725B"), ("6A6056", "8B8174", "A89D8D"), 0.42)


def make_brick_brown():
    brick("BrickBrown", ("352B27", "4B3B33", "5E4A3E", "6C5647", "86705C"), ("57504A", "6F675E", "8D8478"), 0.38)


def make_brick_pale():
    brick("BrickPale", ("857261", "9A8570", "A8937C", "B4A08A", "C2B29D"), ("827A6E", "A0978A", "B8B0A2"), 0.30,
          coat=("BDB7AC", "CBC6BB", "D5D1C8"))


# ---------------------------------------------------------------- stone and concrete walls

def make_limestone():
    name = k = "Limestone"
    tile, n, _ = SETS[name]
    c = Courses(n, tile, bond(8, [4], k), fbm(n, (k, "wx"), 4, 80) * 0.8 * MM, fbm(n, (k, "wy"), 4, 80) * 0.8 * MM)
    a, b, d, e = (per_id(c.id, k, i) for i in range(4))
    fine = fbm(n, (k, "fine"), 250, 1000, 0.5)
    worn = fbm(n, (k, "worn"), 12, 300, 1.0)
    bed = fbm(n, (k, "bed"), 10, 260, 0.9, sx=6)        # the layers of the old sea floor
    inside = c.inside(3.4 * MM, 4 * MM) + 0.9 * MM * fbm(n, (k, "edge"), 60, 600, 0.8)
    nick = np.maximum(fbm(n, (k, "nick"), 14, 200, 1.0) - 1.1, 0) * 16 * MM * ramp(inside, 40 * MM, 0)
    inside = inside - nick
    face = ramp(inside, -1.0 * MM, 2.0 * MM)
    holes = ramp(fbm(n, (k, "holes"), 80, 420, 0.6) + 0.35 * bed, 2.1, 3.0)
    tool = fbm(n, (k, "tool"), 120, 700, 0.6, sy=14)    # drove chisel, upright strokes
    face_h = (a - 0.5) * 3 * MM + (b - 0.5) * c.u * 2 * MM + (d - 0.5) * c.v * 2 * MM
    face_h += 2.6 * MM * (ramp(inside, 0, 15 * MM) - 1)
    face_h += (0.55 * worn + 0.22 * bed + 0.12 * fine + 0.20 * tool * (0.4 + e) - 1.8 * holes) * MM
    h = mix((-9 + 1.2 * worn + 0.3 * fine) * MM, face_h, face)
    crack = cracks(n, k, 6, 260, 0.6, 0.22) * face
    h -= 1.6 * MM * crack

    col = palette(np.clip(0.5 + 0.55 * (b - 0.5) + 0.13 * bed + 0.10 * worn, 0, 1), "B0A898", "BFB7A8", "CBC4B6", "D3CEC3")
    shade(col, 1 + 0.10 * (a - 0.5) + 0.03 * fine)
    over(col, "8C8375", 0.55 * holes + 0.5 * crack)
    over(col, "857D71", (1 - face) * 0.75)
    # rain: soot gathers under each ledge and joint and runs down; where much water runs, the stone is washed clean
    lip = ramp(c.up, 26 * MM, 0) * ramp(fbm(n, (k, "lip"), 8, 300, 0.7, sy=30), 0.1, 1.8)
    runs = run_down(lip * ramp(per_id(c.id, k, 9), 0.15, 0.9), 0.36 / tile * n)
    runs = runs / np.percentile(runs, 99.5)
    streak = fbm(n, (k, "streak"), 8, 220, 0.8, sy=12)
    broad = fbm(n, (k, "broad"), 2, 30, 1.0)
    dirt = np.clip(0.30 + 0.20 * broad + 0.16 * streak + 0.55 * runs + 0.35 * hollows(h, 9, 5 * MM), 0, 1)
    shade(col, 1 - 0.30 * dirt)
    over(col, "4B463F", 0.50 * ramp(dirt, 0.55, 1.05))
    over(col, "DAD5CA", 0.35 * ramp(streak - 0.4 * broad, 1.3, 2.4) * face)
    over(col, "9A7F58", 0.16 * ramp(fbm(n, (k, "iron"), 4, 60) + 0.3 * streak, 1.4, 2.4))
    rough = mix(0.95, 0.80 + 0.04 * worn + 0.05 * dirt, face)
    write_set(name, h, col, rough)


def make_concrete():
    name = k = "Concrete"
    tile, n, _ = SETS[name]
    r = rng_of(k)
    boards = [np.sort(r.random(2) * 0.3 + [0, 0.5]) + r.random() for _ in range(40)]
    c = Courses(n, tile, boards, 0.0, fbm(n, (k, "wy"), 3, 30) * 1.0 * MM)
    a, b, d = (per_id(c.id, k, i) for i in range(3))
    fine = fbm(n, (k, "fine"), 200, 1000, 0.5)
    cloud = fbm(n, (k, "cloud"), 4, 200, 1.0)
    wood = fbm(n, (k, "wood"), 30, 700, 0.8, sx=16)
    shown = ramp(fbm(n, (k, "shown"), 2.5, 16), -0.9, 1.0)      # the boards show more here, less there
    seam = np.minimum(c.dy, c.dx)
    fin = ramp(seam + 0.6 * MM * fbm(n, (k, "fin"), 40, 500, 0.6), 3.0 * MM, 0.4 * MM) * ramp(fbm(n, (k, "fin2"), 6, 60), -0.8, 0.8)
    h = ((a - 0.5) * 3.4 + (b - 0.5) * c.v * 2.4 + 0.34 * wood) * MM * (0.25 + 0.75 * shown)
    h += (2.2 * fin * (0.35 + 0.65 * shown) + 0.55 * cloud + 0.10 * fine) * MM
    # air bubbles, small and few large
    for i, (cells, share, size, deep) in enumerate(((150, 0.13, 0.26, 1.7), (60, 0.10, 0.22, 3.2))):
        f1, _, ids, _, _ = worley(n, (k, "air", i), cells, wx=0.05 * fine)
        size = size * (0.45 + 0.75 * per_id(ids, k, "r", i))
        bubble = (per_id(ids, k, "s", i) < share * (0.5 + 0.7 * ramp(cloud, -1, 1.5))) * ramp(f1, size, size * 0.55)
        h -= bubble * deep * MM
        holes = bubble if i == 0 else np.maximum(holes, bubble)
    # a day's pour ends every 3 m: a small lip, and pebbles showing where the mix was thin
    y = (np.arange(n, dtype=F)[:, None] + 0.5) / n * tile + fbm(n, (k, "lift"), 2, 16, 1.4) * 9 * MM
    to_lift = (y - 0.45) % 3.0
    to_lift = np.where(to_lift > 1.5, to_lift - 3.0, to_lift)
    h += 1.8 * MM * ramp(to_lift, 2 * MM, -2 * MM) * ramp(to_lift, -0.5, 0)
    lift_line = np.exp(-(to_lift / (4 * MM)) ** 2)
    f1, _, ids, _, _ = worley(n, (k, "pebble"), 260, wx=0.1 * fine)
    thin = ramp(fbm(n, (k, "thin"), 5, 80) - np.abs(to_lift) * 7, 0.9, 1.7)
    h += thin * (4.5 * np.clip(0.5 - f1, 0, 1) - 3.0) * MM
    # holes of the form ties, 1.5 m apart, filled long ago
    gx = (np.arange(n)[None] + 0.5) / n * tile
    gx = (gx - 0.75 + 0.75) % 1.5 - 0.75
    gy = ((np.arange(n)[:, None] + 0.5) / n * tile - 0.3) % 1.5 - 0.75
    tie = np.hypot(gx, gy).astype(F)
    plug = ramp(tie + 0.7 * MM * cloud, 17 * MM, 14 * MM)
    h -= plug * (3.4 + 0.5 * cloud) * MM
    line = np.maximum(cracks(n, k, 9, 620, 0.55, 0.16, 0.012), 0.8 * cracks(n, (k, 2), 16, 200, 0.4, 0.3, 0.02))
    line = warp(line, fine * 0.6, cloud * 0.6)
    h -= 1.6 * MM * line

    col = palette(np.clip(0.5 + 0.13 * cloud + 0.60 * (d - 0.5) * (0.4 + 0.6 * shown) + 0.08 * wood * shown, 0, 1),
                  "99948B", "ACA79E", "B9B5AC", "C6C2BA")
    shade(col, 1 + 0.03 * fine)
    band = per_id((np.floor((y - 0.45) / 3.0) % 2).astype(np.int32), k, "band") - 0.5
    shade(col, 1 + 0.09 * band)
    over(col, "6D675F", 0.75 * holes + 0.35 * plug + 0.55 * line + 0.4 * lift_line)
    over(col, palette(per_id(ids, k, "pc"), "7D776E", "A59C8E", "8E8A86"), 0.6 * thin * ramp(f1, 0.5, 0.3))
    streak = fbm(n, (k, "streak"), 5, 200, 0.9, sy=11)
    broad = fbm(n, (k, "broad"), 2, 24, 1.0)
    source = lift_line * ramp(fbm(n, (k, "src"), 8, 260, 0.7, sy=30), 0.4, 2.0) + 0.5 * line * ramp(cloud, 0, 1.5)
    runs = run_down(source, 0.8 / tile * n)
    runs = np.clip(runs / np.percentile(runs, 99.3), 0, 1.2)
    dirt = np.clip(0.30 + 0.20 * broad + 0.22 * streak + 0.5 * runs, 0, 1.1)
    shade(col, 1 - 0.32 * dirt)
    over(col, "48443F", 0.42 * ramp(dirt, 0.6, 1.1))
    over(col, "D6D3CB", 0.30 * ramp(fbm(n, (k, "lime"), 6, 200, 0.9, sy=6), 1.5, 2.8))
    tie_rust = run_down(ramp(tie, 11 * MM, 5 * MM) * ramp(broad, -0.4, 1.4), 0.16 / tile * n)
    over(col, "7E5636", 0.35 * np.clip(warp(tie_rust, 2.5 * cloud, 0) / 7, 0, 1))
    rough = 0.84 + 0.04 * cloud + 0.06 * dirt - 0.05 * (d - 0.5)
    write_set(name, h, col, rough, strength=1.15)


def make_panel():
    name = k = "Panel"
    tile, n, _ = SETS[name]
    c = Courses(n, tile, [np.arange(4) / 4, np.arange(4) / 4])
    a, b, d, e = (per_id(c.id, k, i) for i in range(4))
    fine = fbm(n, (k, "fine"), 200, 1000, 0.4)
    cloud = fbm(n, (k, "cloud"), 3, 200, 1.0)
    inside = c.inside(7 * MM, 3 * MM) + 0.5 * MM * fbm(n, (k, "edge"), 50, 500, 0.8)
    inside -= np.maximum(fbm(n, (k, "nick"), 12, 200, 1.0) - 1.7, 0) * 14 * MM * ramp(inside, 25 * MM, 0)
    face = ramp(inside, -0.6 * MM, 2.2 * MM)
    # crushed stone in the face, washed out by the acid of the works and by fifty years of rain
    f1, border, ids, _, _ = worley(n, (k, "chips"), 420, wx=0.12 * fine)
    chip = ramp(f1, 0.62, 0.3) * (per_id(ids, k, "on") > 0.35)
    h = (0.9 * chip + 0.10 * fine + 0.5 * cloud) * MM
    h += ((a - 0.5) * 4 + (b - 0.5) * c.u * 5 + (d - 0.5) * c.v * 5) * MM
    h += 1.5 * MM * (ramp(inside, 0, 9 * MM) - 1)
    seal = (-11 + 0.8 * cloud + 2 * ramp(np.abs(np.minimum(c.dx, c.dy)), 7 * MM, 0)) * MM
    h = mix(seal, h, face)
    line = cracks(n, k, 4, 420, 0.5, 0.18, 0.02) * face
    h -= 1.2 * MM * line

    col = palette(np.clip(0.5 + 0.7 * (e - 0.5) + 0.09 * cloud, 0, 1), "B3AEA5", "BDB9B0", "C6C2BA", "CDCAC3")
    grit = palette(per_id(ids, k, "col"), "8F8A83", "C9C3B8", "D8D4CC", "A79C8D")
    over(col, grit, 0.42 * chip)
    over(col, "57524C", (1 - face) * 0.95)
    lip = ramp(c.up, 24 * MM, 0) * ramp(fbm(n, (k, "lip"), 8, 260, 0.7, sy=40), 0.0, 2.0)
    side = ramp(c.dx, 90 * MM, 0) * ramp(fbm(n, (k, "side"), 5, 80, 0.9, sy=6), 0.2, 2.0)
    runs = run_down(lip, 0.85 / tile * n)
    runs = np.clip(runs / np.percentile(runs, 99.5), 0, 1.1)
    streak = fbm(n, (k, "streak"), 6, 240, 0.8, sy=14)
    broad = fbm(n, (k, "broad"), 2, 24, 1.0)
    dirt = np.clip(0.22 + 0.17 * broad + 0.14 * streak + 0.50 * runs + 0.35 * side, 0, 1) * face
    shade(col, 1 - 0.34 * dirt)
    over(col, "47433E", 0.45 * ramp(dirt, 0.5, 1.0) + 0.4 * line)
    over(col, "D9D6CF", 0.25 * ramp(streak, 1.6, 2.8) * face)
    write_set(name, h, col, mix(0.7, 0.80 + 0.03 * cloud + 0.06 * dirt, face))


def make_terracotta():
    name = k = "Terracotta"
    tile, n, _ = SETS[name]
    c = Courses(n, tile, bond(12, [8], k, wobble=0.003), fbm(n, (k, "wx"), 5, 40) * 0.7 * MM, fbm(n, (k, "wy"), 5, 40) * 0.7 * MM)
    a, b, d, e = (per_id(c.id, k, i) for i in range(4))
    fine = fbm(n, (k, "fine"), 200, 1000, 0.5)
    wave = fbm(n, (k, "wave"), 8, 60, 1.2)
    inside = c.inside(2.6 * MM, 7 * MM) + 0.5 * MM * fbm(n, (k, "edge"), 60, 500, 0.8)
    face = ramp(inside, -0.8 * MM, 1.4 * MM)
    pillow = -5.5 * MM * (1 - np.sqrt(np.clip(1 - (1 - np.clip(inside / (16 * MM), 0, 1)) ** 2, 0, 1)))
    glaze_h = pillow + ((a - 0.5) * 3 + (b - 0.5) * c.u * 2.6 + (d - 0.5) * c.v * 2.2 + 0.40 * wave + 0.03 * fine) * MM
    # crazing: a net of hair cracks in the glaze
    _, net, _, _, _ = worley(n, (k, "net"), 130, wx=0.2 * wave, wy=0.2 * fine)
    _, net2, _, _, _ = worley(n, (k, "net2"), 48, wx=0.3 * wave, wy=0.12 * fine)
    craze = np.maximum(0.6 * ramp(net, 0.05, 0.0), ramp(net2, 0.03, 0.0)) * ramp(per_id(c.id, k, "cz") + 0.15 * wave, 0.2, 0.8)
    # glaze knocked off: mostly along the edges, down to the baked clay
    weak = fbm(n, (k, "weak"), 10, 260, 1.0) + 1.25 * ramp(inside, 26 * MM, 0) + 0.7 * (e - 0.5)
    chip = ramp(weak, 2.35, 2.5) * face
    glaze_h = glaze_h - craze * 0.35 * MM - chip * (2.3 + 0.6 * fbm(n, (k, "chip"), 60, 600, 0.8)) * MM
    joint = (-6.5 + 1.0 * fbm(n, (k, "j"), 20, 400, 0.8) + 0.3 * fine) * MM
    h = mix(joint, glaze_h, face)
    col = palette(np.clip(0.5 + 0.7 * (b - 0.5) + 0.10 * wave, 0, 1), "BDB6A8", "C8C2B5", "D0CBC0", "D8D4CB")
    over(col, "C2B59C", 0.35 * ramp(inside, 14 * MM, 2 * MM))       # the glaze is thin over the edges
    over(col, "6F675C", 0.55 * craze)
    over(col, palette(np.clip(0.5 + 0.2 * fine, 0, 1), "8E6A52", "A9866A"), 0.9 * chip)
    over(col, "6A635A", (1 - face) * 0.9)
    lip = ramp(c.up, 18 * MM, 0) * ramp(fbm(n, (k, "lip"), 8, 260, 0.7, sy=40), 0.3, 2.0)
    runs = run_down(lip, 0.22 / tile * n)
    runs = np.clip(runs / np.percentile(runs, 99.5), 0, 1.1)
    streak = fbm(n, (k, "streak"), 6, 240, 0.9, sy=10)
    broad = fbm(n, (k, "broad"), 2, 24, 1.0)
    dirt = np.clip(0.18 + 0.17 * broad + 0.18 * streak + 0.5 * runs + 0.5 * hollows(h, 10, 5 * MM), 0, 1)
    shade(col, 1 - 0.30 * dirt)
    over(col, "453F38", 0.42 * ramp(dirt, 0.5, 1.0))
    rough = 0.26 + 0.30 * dirt + 0.05 * wave + 0.2 * craze + 0.05 * (a - 0.5)
    rough = mix(0.92, mix(rough, 0.88, chip), face)
    write_set(name, h, col, rough)


# ---------------------------------------------------------------- metal

def rust_colour(n, k, t):
    return palette(np.clip(t, 0, 1), "33231D", "4A2F23", "643E2B", "7C5035", "946B47")


def make_painted_metal():
    name = k = "PaintedMetal"
    tile, n, _ = SETS[name]
    fine = fbm(n, (k, "fine"), 100, 500, 0.5)
    lump = fbm(n, (k, "lump"), 6, 120, 1.1)
    brush = fbm(n, (k, "brush"), 40, 500, 0.7, sy=10)
    scar = fbm(n, (k, "scar"), 8, 330, 0.9)
    layer = ramp(fbm(n, (k, "layer"), 10, 200, 1.0), 1.25, 1.35)        # an older coat has flaked under the newer one
    chip = ramp(scar + 0.25 * fine, 2.05, 2.2)
    bite = ramp(blur(chip, 3) + 0.15 * scar, 0.45, 0.8)
    f1, _, ids, _, _ = worley(n, (k, "spots"), 34, wx=0.12 * fine, wy=0.1 * lump)
    spot = (per_id(ids, k, "s") < 0.07) * ramp(f1 + 0.04 * scar, 0.20, 0.08)
    rust = np.clip(np.maximum(bite, spot), 0, 1)
    line = cracks(n, k, 26, 90, 0.4, 0.06, 0.0)                        # scratches
    h = (0.35 * lump + 0.07 * brush + 0.03 * fine - 0.40 * layer - 0.7 * chip) * MM
    h += rust * (0.55 + 0.35 * fine) * MM - 0.25 * line * MM
    col = palette(np.clip(0.5 + 0.13 * lump + 0.03 * brush, 0, 1), "C6C4BF", "CFCDC9", "D8D6D2")
    shade(col, 1 - 0.10 * layer + 0.01 * fine)
    over(col, "8D8880", 0.55 * line + 0.45 * chip)
    over(col, rust_colour(n, k, 0.55 + 0.2 * fine + 0.15 * scar), 0.9 * rust)
    runs = run_down(rust * ramp(fbm(n, (k, "src"), 10, 200, 0.6), 0, 1.5), 0.10 / tile * n)
    runs = np.clip(warp(runs, 1.5 * lump, 0) / np.percentile(runs, 99.6), 0, 1)
    over(col, "7C4E2C", 0.42 * runs * (1 - rust))
    streak = fbm(n, (k, "streak"), 6, 180, 0.9, sy=22)
    broad = fbm(n, (k, "broad"), 2, 60, 1.1)
    dirt = np.clip(0.28 + 0.20 * broad + 0.16 * streak + 0.05 * fine, 0, 1)
    shade(col, 1 - 0.34 * dirt)
    over(col, "4A453E", 0.35 * ramp(dirt, 0.5, 1.0))
    rough = 0.42 + 0.05 * lump + 0.30 * dirt + 0.05 * brush
    rough = np.maximum(rough, 0.85 * rust)
    write_set(name, h, col, rough, metal=0.35 * line * (1 - rust))


def make_steel():
    name = k = "Steel"
    tile, n, _ = SETS[name]
    fine = fbm(n, (k, "fine"), 100, 500, 0.4)
    hair = fbm(n, (k, "hair"), 60, 500, 0.4, sy=24)
    lump = fbm(n, (k, "lump"), 3, 60, 1.2)
    streak = fbm(n, (k, "streak"), 5, 200, 0.9, sy=12)
    stain = fbm(n, (k, "stain"), 4, 160, 1.0)
    line = cracks(n, k, 40, 110, 0.4, 0.05, 0.0)
    h = (0.45 * lump + 0.05 * hair + 0.02 * fine - 0.12 * line) * MM
    col = palette(np.clip(0.5 + 0.12 * stain + 0.09 * hair, 0, 1), "AFAFAE", "BABAB9", "C4C4C3")
    dirt = np.clip(0.20 + 0.18 * stain + 0.22 * streak, 0, 1)
    shade(col, 1 - 0.38 * dirt)
    over(col, "7A756E", 0.45 * ramp(dirt, 0.3, 1.1))
    spot = ramp(fbm(n, (k, "spot"), 20, 300, 0.8) + 0.5 * dirt, 2.7, 3.2)
    over(col, "6B452B", 0.7 * spot)
    rough = 0.42 + 0.05 * hair + 0.02 * stain + 0.20 * dirt + 0.3 * spot
    write_set(name, h, col, rough, metal=np.clip(1 - 0.15 * ramp(dirt, 0.3, 1.1) - 0.9 * spot, 0, 1))


def make_rust():
    name = k = "Rust"
    tile, n, _ = SETS[name]
    fine = fbm(n, (k, "fine"), 90, 500, 0.5)
    mid = fbm(n, (k, "mid"), 10, 260, 0.9)
    streak = fbm(n, (k, "streak"), 6, 160, 0.9, sy=7)
    # scale comes off in plates, layer under layer
    plates = np.zeros((n, n), F)
    for i, (lo, cut) in enumerate(((5, 0.3), (8, 0.7), (12, 1.0))):
        p = ramp(fbm(n, (k, "plate", i), lo, 240, 1.15), cut, cut + 0.12)
        plates += p
    pits = ramp(fbm(n, (k, "pits"), 50, 330, 0.6), 1.3, 2.4)
    blister = ramp(fbm(n, (k, "blister"), 25, 200, 0.9), 0.9, 2.6)
    h = (-1.5 * plates + 0.30 * mid + 0.16 * fine - 1.0 * pits + 0.9 * blister) * MM
    broad = fbm(n, (k, "broad 2"), 4, 200, 1.1)
    tone = 0.44 + 0.12 * broad + 0.07 * mid + 0.08 * streak + 0.05 * fine - 0.10 * (plates - 0.7) + 0.14 * blister - 0.25 * pits
    col = rust_colour(n, k, tone)
    over(col, "2A2220", 0.35 * ramp(fbm(n, (k, "dark"), 8, 200, 0.9) - 0.3 * streak, 0.8, 2.4))
    over(col, "A8703A", 0.45 * ramp(fbm(n, (k, "bright"), 6, 200, 0.9) + 0.5 * streak, 1.5, 2.8))
    shade(col, 1 - 0.20 * hollows(h, 5, 1.5 * MM))
    write_set(name, h, col, 0.86 + 0.05 * fine - 0.12 * ramp(tone, 0.4, 0.1), metal=0.25 * ramp(tone, 0.32, 0.08), strength=1.3)


def make_corrugated():
    name = k = "Corrugated"
    tile, n, _ = SETS[name]
    fine = fbm(n, (k, "fine"), 100, 500, 0.5)
    lump = fbm(n, (k, "lump"), 3, 80, 1.2)
    bend = fbm(n, (k, "bend"), 2, 12, 1.5, sy=2)
    x = (np.arange(n, dtype=F)[None] + 0.5) / n * 8 + 0.006 * bend
    wave = np.abs((x % 1.0) * 2 - 1)                    # 1 at the valley's middle, 0 on the crown
    rib = ramp(wave, 0.70, 0.36)
    rib = blur(np.broadcast_to(rib, (n, n)), 2.2)
    f1, _, ids, _, _ = worley(n, (k, "dent"), 5, wx=0.2 * lump * 0.5)
    dent = (per_id(ids, k, "d") < 0.45) * ramp(f1, 0.5, 0.0)
    h = 34 * MM * rib + (1.2 * lump + 2.0 * bend + 0.04 * fine) * MM - 9 * MM * dent * (0.4 + 0.6 * rib)
    corner = np.exp(-((wave - 0.42) / 0.07) ** 2)       # paint wears off along the folds
    scar = fbm(n, (k, "scar"), 10, 330, 0.9) + 0.55 * corner * (1 + 0.4 * lump) + 0.35 * dent
    long = fbm(n, (k, "long"), 10, 300, 0.8, sx=9)      # scraped by the neighbour's corner
    chip = ramp(scar + 0.3 * np.maximum(long, 0) * rib, 2.15, 2.35)
    rust = np.clip(ramp(blur(chip, 2.5), 0.22, 0.6), 0, 1)
    h += (-0.35 * chip + 0.5 * rust * (0.5 + 0.5 * fine)) * MM
    scrape = ramp(long, 2.3, 2.9) * ramp(rib, 0.6, 0.95)
    col = palette(np.clip(0.5 + 0.14 * lump + 0.05 * fine, 0, 1), "C3C1BC", "CECCC8", "D7D5D1")
    over(col, "A8A49C", 0.6 * scrape)
    over(col, rust_colour(n, k, 0.52 + 0.2 * fine + 0.12 * lump), 0.92 * rust)
    runs = run_down(rust * ramp(fbm(n, (k, "src"), 12, 200, 0.6), 0.2, 1.6), 0.24 / tile * n)
    runs = np.clip(warp(runs, 1.2 * lump, 0) / np.percentile(runs, 99.4), 0, 1)
    over(col, "7A4826", 0.50 * runs * (1 - rust))
    streak = fbm(n, (k, "streak"), 8, 200, 0.9, sy=12)
    dirt = np.clip(0.24 + 0.16 * fbm(n, (k, "broad"), 2, 24) + 0.22 * streak + 0.22 * (1 - rib), 0, 1)
    shade(col, 1 - 0.36 * dirt)
    over(col, "48423A", 0.35 * ramp(dirt, 0.5, 1.0))
    rough = np.maximum(0.46 + 0.05 * lump + 0.26 * dirt, 0.86 * rust)
    write_set(name, h, col, rough, metal=0.3 * scrape * (1 - rust))


# ---------------------------------------------------------------- roofs and ground

def make_roof_tar():
    name = k = "RoofTar"
    tile, n, _ = SETS[name]
    r = rng_of(k)
    fine = fbm(n, (k, "fine"), 120, 500, 0.3)
    lump = fbm(n, (k, "lump"), 4, 120, 1.1)
    # felt 1 m wide, rolled out along V, each roll lapped over the last and glued with tar
    c = Courses(n, tile, [np.sort((np.arange(2) / 2 + r.uniform(-0.15, 0.15, 2) + r.random()) % 1.0) for _ in range(6)],
                fbm(n, (k, "wy"), 3, 60) * 5 * MM, fbm(n, (k, "wx"), 3, 60) * 5 * MM)
    row_t, up, left, ids = c.row.T, c.up.T, np.minimum(c.left, c.right).T, c.id.T
    lap = ramp(up, 14 * MM, 6 * MM)
    glue = ramp(up + 7 * MM * fbm(n, (k, "glue"), 2, 60, 1.3), 52 * MM, 44 * MM)
    glue = np.maximum(glue, ramp(left + 7 * MM * fbm(n, (k, "glue2"), 2, 60, 1.3), 48 * MM, 40 * MM))
    h = (3.0 * ramp(up, 0, 10 * MM) - 5.0 * up / 1.0 + 1.6 * lump + 0.45 * fine) * MM
    blister = ramp(fbm(n, (k, "blister"), 8, 40, 1.0), 1.5, 3.0)
    h += 9 * MM * blister
    col = palette(np.clip(0.45 + 0.55 * (per_id(ids, k, 1) - 0.5) + 0.13 * lump + 0.07 * fine, 0, 1), "2F2E2D", "3D3B39", "4C4A47", "5C5955")
    gone = ramp(fbm(n, (k, "gone"), 4, 300, 1.0), 0.5, 2.4)             # the grit has washed away
    over(col, "262524", 0.7 * gone)
    # patches cut from other felt
    patch, rim = np.zeros((n, n), F), np.zeros((n, n), F)
    bend = fbm(n, (k, "bend"), 3, 60, 1.3)
    y, x = np.mgrid[0:n, 0:n].astype(F) / n * tile
    for i in range(4):
        cx, cy, w, l, a = r.uniform(0, tile), r.uniform(0, tile), r.uniform(0.2, 0.55), r.uniform(0.2, 0.6), r.normal(0, 0.12)
        dx, dy = (x - cx + tile / 2) % tile - tile / 2, (y - cy + tile / 2) % tile - tile / 2
        q = np.minimum(w - np.abs(dx * np.cos(a) + dy * np.sin(a)), l - np.abs(dy * np.cos(a) - dx * np.sin(a)))
        q = q + 4 * MM * bend
        patch, rim = np.maximum(patch, ramp(q, 0, 5 * MM)), np.maximum(rim, ramp(q, -46 * MM, -36 * MM) * ramp(q, 40 * MM, 30 * MM))
    h += 3.2 * MM * patch
    over(col, "474542", 0.30 * patch)
    tar = np.clip(np.maximum(glue, 0.5 * rim), 0, 1)
    h += tar * (1.6 + 0.8 * lump) * MM - 0.4 * tar * fine * MM
    over(col, "201F1E", 0.85 * tar)
    # puddles dry from the rim inwards and leave their silt
    pool = fbm(n, (k, "pool"), 2.5, 50, 1.9)
    silt = ramp(pool, 0.7, 1.5)
    ring = np.exp(-((pool - 0.75) / 0.07) ** 2) + 0.6 * np.exp(-((pool - 1.15) / 0.05) ** 2)
    over(col, "7D766B", 0.22 * silt * (0.7 + 0.3 * ramp(fine, -1, 1)) + 0.25 * np.clip(ring, 0, 1))
    over(col, "8A8479", 0.18 * ramp(fbm(n, (k, "dust"), 3, 200, 0.9), 0.6, 2.4))
    line = cracks(n, k, 12, 180, 0.6, 0.3, 0.05)
    h -= 1.5 * MM * line
    over(col, "1C1B1A", 0.6 * line)
    rough = 0.90 - 0.34 * tar * (1 - 0.6 * silt) - 0.14 * gone + 0.03 * lump
    write_set(name, h, col, rough)


def make_asphalt():
    name = k = "Asphalt"
    tile, n, _ = SETS[name]
    r = rng_of(k)
    fine = fbm(n, (k, "fine"), 300, 1000, 0.2)
    lump = fbm(n, (k, "lump"), 4, 120, 1.1)
    broad = fbm(n, (k, "broad"), 1.5, 12, 1.0)
    f1, _, ids, _, _ = worley(n, (k, "stone"), 560, wx=0.1 * fine)
    s, t = per_id(ids, k, 1), per_id(ids, k, 2)
    stone = ramp(f1, 0.66, 0.30)
    polish = ramp(fbm(n, (k, "polish"), 1.6, 20, 1.2, sy=3) + 0.25 * lump, -0.4, 1.4)      # tyres rub the stones bare
    bare = stone * ramp(s + 0.40 * polish + 0.05 * lump, 0.35, 0.95)
    ravel = ramp(fbm(n, (k, "ravel"), 4, 160, 0.9), 1.3, 2.4)                              # stones lost, a rough hollow left
    h = (1.5 * stone * (0.4 + 0.6 * s) + 0.25 * fine) * MM * (1 - 0.45 * polish)
    h += (2.0 * lump + 3.5 * broad) * MM - ravel * (2.8 + 0.9 * stone) * MM

    # cuts for pipes, filled with fresh asphalt
    y, x = np.mgrid[0:n, 0:n].astype(F) / n * tile
    patch, seam, age = np.zeros((n, n), F), np.zeros((n, n), F), np.zeros((n, n), F)
    for i, (cx, cy, w, l, dark) in enumerate(((1.7, 2.2, 0.55, 1.25, 0.9), (5.6, 5.4, 0.95, 0.60, 0.55),
                                              (6.6, 1.0, 0.42, 0.45, 0.7), (3.3, 6.7, 0.45, 0.8, 0.35))):
        a = r.normal(0, 0.05)
        dx, dy = (x - cx + tile / 2) % tile - tile / 2, (y - cy + tile / 2) % tile - tile / 2
        q = np.minimum(w - np.abs(dx * np.cos(a) + dy * np.sin(a)), l - np.abs(dy * np.cos(a) - dx * np.sin(a)))
        q = q + 9 * MM * lump + 4 * MM * fine
        m = ramp(q, -4 * MM, 4 * MM)
        patch, age = np.maximum(patch, m), np.maximum(age, m * dark)
        seam = np.maximum(seam, ramp(np.abs(q + 6 * MM), 24 * MM, 14 * MM) * ramp(lump, -1.8, -0.4))
    h += patch * (4 + 2.0 * broad) * MM - ramp(seam, 0, 1) * 1.0 * MM

    # cracks: long ones, and crazed areas where the ground gives
    long = np.maximum(cracks(n, k, 10, 900, 1.7, 0.17, 0.018), 0.9 * cracks(n, (k, 2), 30, 280, 0.9, 0.24, 0.03))
    wx, wy = fbm(n, (k, "ax"), 6, 200, 1.6), fbm(n, (k, "ay"), 6, 200, 1.6)
    _, net, _, _, _ = worley(n, (k, "net"), 46, wx=0.22 * wx, wy=0.22 * wy)
    tired = ramp(fbm(n, (k, "tired"), 2, 16, 1.0) - 0.7 * patch, 0.7, 1.7)
    crazed = ramp(net, 0.075 * tired + 0.0001, 0.02 * tired) * ramp(tired, 0.0, 0.35)
    line = np.clip(np.maximum(warp(long, 1.4 * wx, 1.4 * wy), crazed) * (1 - 0.75 * patch), 0, 1)
    near = np.clip(blur(line, 5) * 2.6, 0, 1)
    h -= (7 * line + 1.6 * near) * MM
    snake = cracks(n, (k, "snake"), 4, 700, 6.0, 0.16, 0.01)            # cracks sealed with hot tar
    snake = ramp(blur(snake, 1.5) + 0.10 * lump, 0.45, 0.65)
    h += snake * (1.8 + 0.4 * lump) * MM - 0.8 * snake * stone * MM

    col = palette(np.clip(0.48 + 0.10 * lump + 0.12 * broad + 0.06 * fine, 0, 1), "48474A", "57565A", "656465", "737170")
    grit = palette(t, "5B5A5C", "7C7A78", "9A9791", "857B70", "6A6C72")
    over(col, grit, 0.55 * bare)
    over(col, "39393B", 0.50 * age * (1 - 0.35 * bare))
    over(col, "7F7A72", 0.30 * near * (1 - line) + 0.35 * ravel)        # dust along the cracks
    over(col, "232324", 0.80 * line)
    over(col, "29292A", 0.85 * snake + 0.55 * seam)
    f1, _, ids, _, _ = worley(n, (k, "oil"), 11, wx=0.10 * lump, wy=0.10 * wx)
    size = 0.08 + 0.26 * per_id(ids, k, "o") ** 2
    oil = (per_id(ids, k, "on") < 0.42) * ramp(f1, size, size * 0.35)
    over(col, "2D2C2C", 0.42 * oil)
    over(col, "8C877E", 0.16 * ramp(fbm(n, (k, "dust"), 3, 200, 0.9) + 0.8 * hollows(h, 8, 4 * MM), 0.7, 2.4))
    rough = 0.90 - 0.13 * polish * stone + 0.03 * lump
    rough = mix(rough, 0.55, 0.8 * snake)
    rough = mix(rough, 0.62, 0.6 * oil)
    write_set(name, h, col, rough, strength=1.1, keep=0.4)


def make_sidewalk():
    name = k = "Sidewalk"
    tile, n, _ = SETS[name]
    c = Courses(n, tile, [np.arange(4) / 4] * 4, fbm(n, (k, "wx"), 3, 60) * 1.4 * MM, fbm(n, (k, "wy"), 3, 60) * 1.4 * MM)
    a, b, d, e = (per_id(c.id, k, i) for i in range(4))
    fine = fbm(n, (k, "fine"), 250, 1000, 0.3)
    lump = fbm(n, (k, "lump"), 4, 160, 1.0)
    inside = c.inside(4.5 * MM, 8 * MM) + 0.8 * MM * fbm(n, (k, "edge"), 40, 500, 0.8)
    inside -= np.maximum(fbm(n, (k, "nick"), 10, 200, 1.0) - 1.3, 0) * 22 * MM * ramp(inside, 40 * MM, 0)
    face = ramp(inside, -2 * MM, 3 * MM)
    broom = np.where(b > 0.5, fbm(n, (k, "broom"), 100, 900, 0.5, sx=20), fbm(n, (k, "broom2"), 100, 900, 0.5, sy=20))
    trowel = ramp(inside, 62 * MM, 54 * MM)                             # the smooth border left by the edging iron
    worn = ramp(fbm(n, (k, "worn"), 3, 60, 1.0), 0.2, 1.8)              # sand and stones show where feet have rubbed
    f1, _, ids, _, _ = worley(n, (k, "sand"), 520, wx=0.1 * fine)
    h = ((a - 0.5) * 7 + (b - 0.5) * c.u * 7 + (d - 0.5) * c.v * 7 + 0.9 * lump) * MM
    h += (0.22 * broom * (1 - trowel) * (1 - 0.7 * worn) + 0.10 * fine + worn * 0.9 * ramp(f1, 0.6, 0.3)) * MM
    h += 3.0 * MM * (ramp(inside, 0, 11 * MM) - 1)
    h = mix((-13 + 2.4 * lump + 0.5 * fine) * MM, h, face)
    line = np.maximum(cracks(n, k, 9, 520, 1.1, 0.20, 0.02), 0.6 * cracks(n, (k, 2), 22, 160, 0.6, 0.3))
    line = warp(line, 1.2 * lump, 0.8 * fine) * (e > 0.3) * face
    h -= 4 * MM * line

    col = palette(np.clip(0.5 + 0.60 * (e - 0.5) + 0.11 * lump, 0, 1), "7E7A73", "8B877F", "98938B", "A6A199")
    shade(col, 1 + 0.05 * fine)
    over(col, palette(per_id(ids, k, 5), "6D6862", "A39A8D", "8A8078"), 0.5 * worn * ramp(f1, 0.6, 0.3))
    over(col, "45403A", (1 - face) * 0.85 + 0.65 * line)
    # chewing gum, trodden flat and black
    f1, _, ids, _, _ = worley(n, (k, "gum"), 38, wx=0.05 * lump, wy=0.05 * fine)
    size = 0.075 + 0.075 * per_id(ids, k, "g")
    gum = (per_id(ids, k, "on") < 0.34) * ramp(f1, size, size * 0.8) * face
    h += gum * 0.8 * MM
    over(col, palette(per_id(ids, k, "gc"), "35322F", "4A4641", "6E6A65"), 0.72 * gum)
    f1, _, ids, _, _ = worley(n, (k, "spill"), 7, wx=0.16 * lump, wy=0.14 * fbm(n, (k, "sw"), 5, 90))
    size = 0.12 + 0.30 * per_id(ids, k, "o") ** 2
    spill = (per_id(ids, k, "on2") < 0.5) * (0.6 * ramp(f1, size, size * 0.8) + 0.5 * np.exp(-((f1 - size * 0.9) / 0.012) ** 2))
    broad = fbm(n, (k, "broad"), 2, 30, 1.0)
    dirt = np.clip(0.34 + 0.20 * broad + 0.14 * lump + 0.45 * hollows(h, 16, 9 * MM) + 0.25 * ramp(inside, 90 * MM, 0), 0, 1)
    shade(col, 1 - 0.32 * dirt)
    over(col, "403B35", 0.36 * ramp(dirt, 0.55, 1.05) + 0.28 * np.clip(spill, 0, 1))
    rough = mix(0.96, 0.84 + 0.04 * lump - 0.08 * trowel, face) - 0.22 * gum - 0.10 * np.clip(spill, 0, 1)
    write_set(name, h, col, rough)


def make_cobble():
    name = k = "Cobble"
    tile, n, _ = SETS[name]
    r = rng_of(k)
    breaks = []
    for i in range(32):
        w = r.uniform(0.75, 1.3, 17)
        breaks.append((np.cumsum(w) / w.sum() + r.random()) % 1.0)
    c = Courses(n, tile, breaks, fbm(n, (k, "wx"), 6, 60) * 5 * MM, fbm(n, (k, "wy"), 4, 60) * 6 * MM)
    a, b, d, e = (per_id(c.id, k, i) for i in range(4))
    fine = fbm(n, (k, "fine"), 120, 500, 0.3)
    lump = fbm(n, (k, "lump"), 20, 260, 0.9)
    inside = c.inside((6 + 5 * a) * MM, 24 * MM) + 2.2 * MM * fbm(n, (k, "edge"), 30, 300, 0.9)
    face = ramp(inside, -3 * MM, 5 * MM)
    dome = -22 * MM * (1 - np.clip(inside / (42 * MM), 0, 1)) ** 2.2
    h = dome + ((a - 0.5) * 13 + (b - 0.5) * c.u * 9 + (d - 0.5) * c.v * 9 + 2.0 * lump + 0.5 * fine) * MM
    fill = (-24 + 5 * fbm(n, (k, "fill"), 5, 80) + 1.5 * lump + 1.0 * fine) * MM
    h = np.maximum(mix(fill - 0.006, h, face), fill)
    dirt = ramp(h - fill, 9 * MM, 0)
    col = palette(np.clip(e * 0.9 + 0.05 + 0.05 * lump, 0, 1), "4F4F52", "66656A", "7A7672", "85786C", "6E6E6C", "8E8A85")
    over(col, "B5B0A8", 0.35 * ramp(fine + 0.5 * lump, 1.0, 2.2))       # feldspar and mica
    over(col, "2F2F32", 0.50 * ramp(fbm(n, (k, "mica"), 150, 500, 0.2), 1.0, 2.2))
    over(col, palette(np.clip(0.5 + 0.2 * lump + 0.12 * fine, 0, 1), "3B352E", "514940", "675D50"), 0.92 * dirt)
    over(col, "4C5236", 0.35 * dirt * ramp(fbm(n, (k, "moss"), 4, 80), 0.6, 1.8))
    shade(col, 1 - 0.14 * ramp(fbm(n, (k, "broad"), 2, 40), -1, 2))
    rough = mix(0.62 + 0.05 * lump + 0.04 * fine + 0.12 * (b - 0.5), 0.95, dirt)
    write_set(name, h, col, rough)


def scatter(pile, r, count, smallest, largest, power, make):
    """Drops things of many sizes, the large ones first; small ones are far more common."""
    u = r.random(count)
    sizes = (smallest ** -power + u * (largest ** -power - smallest ** -power)) ** (-1 / power)
    out = []
    for s in np.sort(sizes)[::-1]:
        pile.stone(r.random() * pile.n, r.random() * pile.n, **make(r, s))
        out.append(s)
    return out


def make_dirt():
    name = k = "Dirt"
    tile, n, _ = SETS[name]
    r = rng_of(k)
    px = tile / n
    fine = fbm(n, (k, "fine"), 100, 500, 0.4)
    lump = fbm(n, (k, "lump"), 5, 200, 1.0)
    ground = 14 * MM * fbm(n, (k, "ground"), 2, 40, 1.3) + 2.6 * MM * lump + 2.0 * MM * fine
    clod = ramp(fbm(n, (k, "clod"), 30, 300, 0.7), 0.7, 2.0)
    ground += clod * 6 * MM
    pile = Pile(ground / px)
    scatter(pile, r, 9000, 1.3, 11, 2.2, lambda r, s: dict(rough_stone(r, s), sink=0.42))
    stone = ramp(pile.edge, 0.1, 1.0) * (pile.id > 0)
    bury = ramp(fbm(n, (k, "bury"), 4, 60), -0.3, 1.0)
    stone = stone * ramp(pile.z * px - ground - bury * 4 * MM, 0, 2 * MM)
    h = mix(ground, pile.z * px, stone)
    _, net, _, _, _ = worley(n, (k, "net"), 34, wx=0.3 * lump, wy=0.2 * fine)
    dry = ramp(fbm(n, (k, "dry"), 2, 14), 0.6, 1.8)
    line = ramp(net, 0.05 * dry + 1e-4, 0) * dry * (1 - stone)
    h -= 5 * MM * line
    col = palette(np.clip(0.48 + 0.14 * lump + 0.09 * fine + 0.10 * clod + 0.12 * fbm(n, (k, "tone"), 2, 30), 0, 1),
                  "453A2E", "5B4D3D", "6F604E", "857660")
    over(col, palette(per_id(pile.id, k, "c"), "66615B", "857E74", "9A9184", "77695B"), 0.85 * stone)
    over(col, "2F2820", 0.6 * line)
    shade(col, 1 - 0.22 * hollows(h, 6, 8 * MM))
    write_set(name, h, col, 0.94 - 0.12 * stone + 0.02 * fine)


def make_grass():
    name = k = "Grass"
    tile, n, _ = SETS[name]
    r = rng_of(k)
    lump = fbm(n, (k, "lump"), 5, 120, 1.0)
    fine = fbm(n, (k, "fine"), 100, 500, 0.4)
    bare = ramp(fbm(n, (k, "bare"), 3, 40, 1.0) + 0.2 * fine, 1.15, 2.0)
    dry = fbm(n, (k, "dry"), 2, 40, 1.1)
    soil = palette(np.clip(0.5 + 0.15 * lump + 0.15 * fine, 0, 1), "32291F", "463A2D", "5A4C3B")
    big = 2 * n
    paint = Image.fromarray(as_bytes(to_srgb(soil))).resize((big, big))
    depth = Image.fromarray((10 * MM * lump + 3 * MM * fine).astype(F)).resize((big, big))
    d_col, d_z = ImageDraw.Draw(paint), ImageDraw.Draw(depth)
    count = 120000
    greens = np.stack([lin(c) for c in ("3C4A22", "4C5B2A", "5B6A31", "6B7539", "7F7F47", "9A8F5C")])
    order = np.sort(r.random(count))
    for i in range(count):
        x, y = r.random(2) * big
        xi, yi = int(x / 2) % n, int(y / 2) % n
        if r.random() < 0.985 * bare[yi, xi]:
            continue
        a, length = r.uniform(0, 2 * np.pi), r.uniform(0.022, 0.062) / tile * big * (1 - 0.35 * bare[yi, xi])
        t = np.clip(0.36 + 0.13 * dry[yi, xi] + 0.10 * lump[yi, xi] + r.normal(0, 0.15), 0, 0.999) * 5
        c = greens[int(t)] + (greens[int(t) + 1] - greens[int(t)]) * (t - int(t))
        c = c * (0.55 + 0.55 * order[i])
        lo, hi = (tuple(int(v) for v in as_bytes(to_srgb(c * f))) for f in (0.72, 1.12))
        a2 = a + r.normal(0, 0.45)
        x1, y1 = x + np.cos(a) * length * 0.5, y + np.sin(a) * length * 0.5
        x2, y2 = x1 + np.cos(a2) * length * 0.5, y1 + np.sin(a2) * length * 0.5
        z = float(order[i]) * 0.022
        for ox in ((0,) if 50 < x < big - 50 else (0, -big, big)):
            for oy in ((0,) if 50 < y < big - 50 else (0, -big, big)):
                d_col.line([x + ox, y + oy, x1 + ox, y1 + oy], fill=lo, width=3)
                d_col.line([x1 + ox, y1 + oy, x2 + ox, y2 + oy], fill=hi, width=2)
                d_z.line([x + ox, y + oy, x1 + ox, y1 + oy], fill=z, width=3)
                d_z.line([x1 + ox, y1 + oy, x2 + ox, y2 + oy], fill=z + 0.004, width=2)
    col = np.asarray(paint, F) / 255
    col = halve(np.where(col <= 0.04045, col / 12.92, ((col + 0.055) / 1.055) ** 2.4)).astype(F)
    h = halve(np.asarray(depth, F)) + 12 * MM * fbm(n, (k, "roll"), 2, 20, 1.3)
    write_set(name, h, col, 0.80 + 0.12 * bare + 0.03 * lump, strength=0.7, ao=0.8)


def make_wood():
    name = k = "Wood"
    tile, n, _ = SETS[name]
    r = rng_of(k)
    # planks run along V: laid out as courses and turned by 90 degrees
    c = Courses(n, tile, [np.array([r.random()]) for _ in range(12)])
    ids, across, along = c.id.T, c.up.T, np.minimum(c.left, c.right).T
    dy, v = c.dy.T, c.v.T
    a, b, d, e = (per_id(ids, k, i) for i in range(4))
    fine = fbm(n, (k, "fine"), 100, 500, 0.4)
    # grain: rings of the tree cut lengthwise, bent round knots
    x = (np.arange(n, dtype=F)[None] + 0.5) / n * tile
    y = (np.arange(n, dtype=F)[:, None] + 0.5) / n * tile
    knot, push = np.zeros((n, n), F), np.zeros((n, n), F)
    for i in range(17):
        row = int(r.integers(12))
        cx, cy, s = (row + r.uniform(0.2, 0.8)) * tile / 12, r.random() * tile, r.uniform(0.011, 0.026)
        dx, dv = (x - cx + tile / 2) % tile - tile / 2, (y - cy + tile / 2) % tile - tile / 2
        mine = c.row.T == row
        q = np.hypot(dx, dv / 1.35) / s
        knot = np.maximum(knot, mine * ramp(q, 1.15, 0.85))
        push += mine * np.sign(dx) * s * 1.6 * np.exp(-(dx / (3 * s)) ** 2 - (dv / (5 * s)) ** 2)
    bend = fbm(n, (k, "bend"), 1.5, 30, 1.4, sy=6)
    rings = (x + push + 0.012 * bend + 0.35 * a) * (150 + 170 * b)
    ring = 0.5 + 0.5 * np.sin(rings + 1.2 * fbm(n, (k, "ring"), 10, 200, 1.0, sy=16))
    fibre = fbm(n, (k, "fibre"), 60, 500, 0.5, sy=30)
    gap = (2.0 + 2.5 * d) * MM
    inside = np.minimum(dy, along) - gap + 0.7 * MM * fbm(n, (k, "edge"), 20, 300, 0.9)
    face = ramp(inside, -1.5 * MM, 1.5 * MM)
    split = cracks(n, k, 34, 170, 0.8, 0.035, 0.0, heading=np.pi / 2, spread=0.03)
    split = np.maximum(split, 0.7 * ramp(fibre + 0.4 * ramp(along, 0.3, 0), 2.5, 3.1))
    h = ((a - 0.5) * 5 + (b - 0.5) * v * 3 - 2.4 * v * v * (0.4 + d) + 0.55 * ring + 0.28 * fibre + 0.08 * fine) * MM
    h += (1.0 * knot - 2.8 * split) * MM + 2.2 * MM * (ramp(inside, 0, 7 * MM) - 1)
    h = mix(-16 * MM, h, face)
    # two nails where planks cross the beams, every 0.75 m
    beam = (y - 0.2) % 0.75 - 0.375
    nail = np.full((n, n), 9, F)
    for side in (0.06, 0.19):
        nail = np.minimum(nail, np.hypot((x + 0.004 * bend) % 0.25 - side, beam + 0.012 * (a - 0.5)))
    head = ramp(nail, 5.5 * MM, 3.5 * MM)
    h -= 1.6 * MM * head
    col = palette(np.clip(0.5 + 0.9 * (e - 0.5) + 0.12 * fbm(n, (k, "tone"), 3, 60, sy=4) + 0.10 * fibre - 0.20 * (ring - 0.5), 0, 1),
                  "8C8378", "9F968A", "B0A79A", "BEB6AA")
    over(col, "A58A6A", 0.40 * ramp(fbm(n, (k, "warm"), 2, 60, sy=3) + 1.2 * (d - 0.5), 0.3, 1.6))    # less grey where it is sheltered
    over(col, "5C4C3E", 0.7 * knot)
    over(col, "453D35", 0.75 * split + 0.9 * (1 - face))
    over(col, "4A3428", 0.9 * head)
    over(col, "57483B", 0.35 * np.clip(run_down(head, 0.05 / tile * n) / 6, 0, 1))
    dirt = np.clip(0.25 + 0.22 * fbm(n, (k, "dirt"), 3, 120, 1.0, sy=3) + 0.4 * ramp(inside, 18 * MM, 0), 0, 1)
    shade(col, 1 - 0.30 * dirt)
    write_set(name, h, col, 0.84 + 0.04 * fibre + 0.05 * dirt - 0.05 * knot)


def make_bark():
    name = k = "Bark"
    tile, n, _ = SETS[name]
    fine = fbm(n, (k, "fine"), 60, 500, 0.6)
    bx, by = fbm(n, (k, "bx"), 3, 40, 1.5, sy=2.5), fbm(n, (k, "by"), 3, 40, 1.4)
    f1, net, ids, ox, oy = worley(n, k, 24, 6, wx=0.26 * bx, wy=0.22 * by)
    _, net2, ids2, _, _ = worley(n, (k, 2), 56, 30, wx=0.3 * bx, wy=0.2 * by)
    a, b = per_id(ids, k, 1), per_id(ids, k, 2)
    ridge = np.sqrt(np.clip(net / 0.55, 0, 1))
    small = ramp(net2, 0.0, 0.18) * 0.6 + 0.4 * ramp(net2, 0, 0.5)
    fibre = fbm(n, (k, "fibre"), 30, 500, 0.7, sy=8)
    h = (14 * ridge + 1.6 * small * ridge + 4 * (a - 0.5) * ridge + 1.1 * fibre + 0.7 * fine) * MM
    flake = ramp(fbm(n, (k, "flake"), 12, 200, 0.9, sy=2), 0.8, 0.95) * ridge
    h -= 2.2 * MM * flake
    col = palette(np.clip(0.18 + 0.62 * ridge + 0.22 * (b - 0.5) + 0.07 * fibre + 0.06 * fine, 0, 1), "2A231D", "463B31", "645749", "7E7263", "918776")
    over(col, "74543A", 0.40 * flake)
    over(col, "7C8568", 0.38 * ramp(fbm(n, (k, "lichen"), 5, 200, 0.9), 1.1, 2.0) * ridge)
    over(col, "231D18", 0.5 * ramp(ridge, 0.35, 0.0))
    write_set(name, h, col, 0.92 + 0.02 * fine)


def make_leaves():
    name = k = "Leaves"
    tile, n, _ = SETS[name]
    r = rng_of(k)
    px = tile / n
    pile = Pile(-20 + 5 * fbm(n, (k, "g"), 5, 40))
    count = 7600
    droop = fbm(n, (k, "droop"), 3, 12)
    for i in range(count):
        x, y = r.random(2) * n
        length, wide = r.uniform(15, 27), r.uniform(0.36, 0.52)
        a = np.pi / 2 + r.normal(0, 0.95) + 0.3 * droop[int(y), int(x)]     # tips hang down
        w, dx, dy = pile.window(x, y, length * 1.05)
        u, v = (np.cos(a) * dx + np.sin(a) * dy) / length, (-np.sin(a) * dx + np.cos(a) * dy) / length
        half = wide * np.sqrt(np.clip(1 - u * u, 0, 1)) * (1 - 0.45 * u) * (1 + 0.05 * np.sin(u * 26))
        inside = (half - np.abs(v)) * length
        tilt = r.normal(0, 0.42, 2)
        lay = tilt[0] * dx + tilt[1] * dy - 0.35 * length * u * u + 0.45 * np.abs(v) * length
        lay = lay + 0.5 * np.sin((np.abs(v) * 1.2 - u) * 21) * np.clip(np.abs(v) * 5, 0, 1)
        pile.put(w, lay, inside, u, v, 26 * (i / count) + 4 * r.normal())
    t, s = per_id(pile.id, k, 1), per_id(pile.id, k, 2)
    fine = fbm(n, (k, "fine"), 60, 500, 0.7)
    vein = ramp(np.abs(pile.v), 0.045, 0.012) + 0.45 * ramp(np.abs(np.sin((np.abs(pile.v) * 1.2 - pile.u) * 10.5)), 0.22, 0.05)
    col = palette(np.clip(t + 0.06 * fine, 0, 1), *LEAF_TONES)
    shade(col, (0.80 + 0.4 * s) * (1 + 0.03 * fine))
    over(col, LEAF_TONES[-1], 0.30 * np.clip(vein, 0, 1))
    over(col, "7D6A45", 0.55 * ramp(fbm(n, (k, "spot"), 60, 300, 0.7) + (s > 0.9), 2.2, 2.9))
    over(col, "30331F", 0.8 * (pile.id == 0))
    deep = ramp(pile.z, np.percentile(pile.z, 25), np.percentile(pile.z, 2))
    shade(col, 1 - 0.45 * deep)
    write_set(name, pile.z * px, col, 0.55 + 0.15 * s + 0.03 * fine, strength=0.8, ao=0.9)


# Pale sage: green enough to be used as it is, light enough to be tinted
LEAF_TONES = ("7E8A5E", "8D986C", "9CA67C", "ABB38C", "B8BF9C")


# ---------------------------------------------------------------- what is left when a building comes down

def make_rubble():
    name = k = "Rubble"
    tile, n, _ = SETS[name]
    r = rng_of(k)
    px = tile / n
    fine = fbm(n, (k, "fine"), 250, 1000, 0.4)
    lump = fbm(n, (k, "lump"), 8, 250, 1.0)
    hill = 45 * MM * fbm(n, (k, "hill"), 2, 14, 1.3)
    ground = hill + 7 * MM * lump
    for i, (cells, size) in enumerate(((90, 26), (210, 11))):           # small stuff everywhere
        _, border, ids, ox, oy = worley(n, (k, "bits", i), cells, wx=0.08 * lump, wy=0.08 * lump)
        g = [per_id(ids, k, i, j) - 0.5 for j in range(3)]
        ground = np.maximum(ground, hill + size * (np.minimum(border * 1.3, 0.5) + 1.3 * (g[0] * ox + g[1] * oy) + 0.9 * g[2] - 0.25) * MM)
    pile = Pile(ground / px)
    kinds = [0]                                          # 1 concrete, 2 brick, 3 plaster, 4 wood, 5 steel, 6 a piece of brick wall

    def lumpy(r, s):
        kinds.append(1 if r.random() < 0.86 else 3)
        return dict(rough_stone(r, s, 0.75), sink=0.25)

    def whole_brick(r, s):
        kinds.append(2)
        a, half = r.uniform(0, 7), np.array([0.105, 0.052]) / px * r.uniform(0.75, 1.0)
        cut = half[0] * (1 if r.random() < 0.35 else r.uniform(0.1, 0.9))
        angles, dists = [a, a + np.pi / 2, a + np.pi, a + 1.5 * np.pi], [half[0], half[1], cut, half[1]]
        if r.random() < 0.7:                             # a broken corner
            angles.append(a + r.uniform(0, 7))
            dists.append(half[0] * r.uniform(0.6, 0.9))
        return dict(angles=angles, dists=dists, slopes=[3.0] * len(angles), top=0.050 / px, tilt=r.normal(0, 0.28, 2), sink=0.35)

    def slab(r, s):
        kinds.append(1)
        a = r.uniform(0, 7)
        angles = a + np.array([0, 0.5, 1, 1.5]) * np.pi + r.normal(0, 0.12, 4)
        return dict(angles=np.append(angles, a + r.uniform(0, 7)), dists=s * np.append(r.uniform(0.55, 1.0, 4), 0.9),
                    slopes=[2.6] * 5, top=min(0.12 / px, s * 0.45), tilt=r.normal(0, 0.13, 2), sink=0.3)

    def wall(r, s):
        kinds.append(6)
        a = r.uniform(0, 7)
        angles = a + (np.arange(7) + r.uniform(-0.3, 0.3, 7)) / 7 * 2 * np.pi
        return dict(angles=np.append(a, angles), dists=s * np.append(1.0, r.uniform(0.5, 1.0, 7)), slopes=[3.0] * 8,
                    top=min(0.10 / px, s * 0.5), tilt=r.normal(0, 0.16, 2), sink=0.25)

    def splinter(r, s):
        kinds.append(4)
        a, l, w = r.uniform(0, 7), s, r.uniform(0.012, 0.035) / px
        angles = a + np.array([0, 0.5, 1, 1.5]) * np.pi + r.normal(0, 0.03, 4)
        return dict(angles=angles, dists=[l, w, l, w], slopes=[2] * 4, top=0.02 / px, tilt=r.normal(0, 0.06, 2), sink=0.0)

    scatter(pile, r, 26, 0.24 / px, 0.52 / px, 1.5, slab)
    scatter(pile, r, 46, 0.14 / px, 0.42 / px, 1.5, wall)
    scatter(pile, r, 700, 0.06 / px, 0.26 / px, 1.8, lumpy)
    scatter(pile, r, 300, 1, 2, 1, whole_brick)
    for i in range(26):                                  # reinforcing bars, twisted out of the concrete
        pile.rod(r.random() * n, r.random() * n, r.uniform(0, 7), r.uniform(0.25, 1.2) / px, r.uniform(0.007, 0.012) / px, r, 0.03 / px, 0.05)
        kinds.append(5)
    scatter(pile, r, 34, 0.10 / px, 0.40 / px, 1.4, splinter)
    scatter(pile, r, 15000, 0.012 / px, 0.075 / px, 1.9, lambda r, s: (whole_brick if r.random() < 0.012 else lumpy)(r, s))
    kind = np.array(kinds)[pile.id]
    a, b = per_id(pile.id, k, 1), per_id(pile.id, k, 2)
    solid = (kind > 0) & (kind != 5)
    course = pile.v * px / 0.067                         # brick courses on the pieces of wall
    along = pile.u * px / 0.21 + 0.5 * (np.floor(course) % 2)
    joint = 1 - ramp(np.minimum(0.067 * (0.5 - np.abs(course % 1 - 0.5)), 0.21 * (0.5 - np.abs(along % 1 - 0.5))), 3 * MM, 7 * MM)
    number = ((np.floor(course) * 7 + np.floor(along) * 13 + pile.id * 5) % 97).astype(np.int32)
    walled = kind == 6
    crust = ramp(pile.edge * px, 0.012, 0)
    h = pile.z * px + solid * (0.8 * fine + 2.2 * lump * (1 - (kind == 2))) * MM - solid * crust * 3 * MM * np.maximum(fbm(n, (k, "cr"), 60, 600, 0.8), 0)
    h -= walled * joint * 6 * MM
    # dust fills the hollows between the pieces
    level = blur(np.minimum(h, blur(h, 14) + 0.02), 9) - 19 * MM + 11 * MM * fbm(n, (k, "level"), 4, 60, 1.0) + 1.5 * MM * fine
    dust = ramp(level - h, -3 * MM, 3 * MM)
    h = mix(h, level, dust)

    col = palette(np.clip(0.5 + 0.18 * lump + 0.10 * fine, 0, 1), "6E675D", "857D71", "999184")
    piece = palette(np.clip(a + 0.05 * lump, 0, 1), "6F6B65", "837F78", "95918A", "A49F96", "7C746A")
    stones = ramp(fbm(n, (k, "agg"), 90, 700, 0.5), 0.9, 1.5)
    over(piece, palette(b, "5F5A54", "A39A8B", "7B6E60"), 0.35 * stones)
    red = palette(np.clip(b + 0.10 * lump, 0, 1), "5E3429", "7E4635", "93553F", "A5694E")
    over(red, "9C9385", 0.65 * ((per_id(pile.id, k, 3) > 0.55) * ramp(fbm(n, (k, "mort"), 10, 200), 0.1, 0.5)))      # old mortar still on it
    laid = palette(np.clip(per_id(number, k, "laid") + 0.10 * lump, 0, 1), "5E3A2F", "7A493A", "8C5846", "A07159")
    over(laid, "958C7F", 0.9 * joint)
    over(col, laid, walled * 0.95)
    for which, paint in ((1, piece), (2, red), (3, "B4AEA2"), (4, palette(b, "5A4834", "7C674C", "917F66")), (5, palette(np.clip(0.4 + 0.2 * fine, 0, 1), "3A251B", "64402A", "7B5233"))):
        over(col, paint, (kind == which) * 0.95)
    shade(col, 1 + 0.05 * fine * solid)
    settled = np.clip(0.26 + 0.20 * lump + 0.25 * fbm(n, (k, "settle"), 3, 40), 0, 0.85) * (kind != 5)
    film = np.maximum(dust * 0.95, settled * (0.35 + 0.65 * ramp(normals(h, tile)[..., 2], 0.80, 0.97)))
    over(col, palette(np.clip(0.5 + 0.13 * lump + 0.10 * fine, 0, 1), "80786B", "948C7F", "A59E91"), film)
    shade(col, 1 - 0.25 * hollows(h, 10, 40 * MM))
    rough = np.where(kind == 5, 0.75, 0.90) + 0.04 * film + 0.02 * fine
    write_set(name, h, col, rough, metal=0.4 * (kind == 5) * (1 - film), strength=0.9)


def make_inside():
    name = k = "Inside"
    tile, n, _ = SETS[name]
    fine = fbm(n, (k, "fine"), 250, 1000, 0.4)
    lump = fbm(n, (k, "lump"), 6, 260, 1.0)
    # the way concrete breaks: facets on facets, down to the pebbles
    relief = 190 * facets(n, (k, 1), 6, 0.22) + 85 * facets(n, (k, 2), 13, 0.25) + 30 * facets(n, (k, 3), 30, 0.25) + 9 * facets(n, (k, 4), 75, 0.25)
    h = (relief + 1.4 * lump + 0.38 * fine) * MM
    broken = fbm(n, (k, "broken"), 3, 60, 1.0)
    pebble, tone, colour = np.zeros((n, n), F), 0.0, None
    for i, (cells, size) in enumerate(((130, 15), (260, 8))):
        f1, _, ids, ox, oy = worley(n, (k, "agg", i), cells, wx=0.12 * lump + 0.05 * fine, wy=0.12 * broken)
        s, t = per_id(ids, k, "s", i), per_id(ids, k, "t", i)
        big = 0.28 + 0.24 * t
        dome = np.sqrt(np.clip(1 - (f1 / big) ** 2, 0, 1))
        there = (s < 0.42) * (0.35 + 0.65 * ramp(broken, -1.2, 0.8))
        socket = (s > 0.86) * dome                       # a stone was pulled out and left its bed
        h += (size * 0.55 * dome * there - size * 0.45 * socket) * MM
        now = ramp(dome, 0.05, 0.5) * there
        c = palette(per_id(ids, k, "c", i), "5E5B58", "8D877E", "A79C8C", "7A6A5B", "6D7074", "B0AAA0")
        colour = c if colour is None else mix(colour, c, now[..., None])
        pebble = np.maximum(pebble, now)
    # plaster still holds on here and there, with a broken edge
    _, _, _, ox, oy = worley(n, (k, "bite"), 44, wx=0.10 * lump, wy=0.10 * broken)
    field = fbm(n, (k, "plaster"), 3, 60, 1.35)
    plate = 0.35 * field + 0.65 * at_points(field, 44, ox - 0.10 * lump, oy - 0.10 * broken)       # it breaks off in pieces
    skin = ramp(plate, 1.32, 1.35)
    coat = ramp(plate, 1.08, 1.11)                       # rough undercoat, showing as a rim
    smooth = blur(h, 40)
    h = mix(h, mix(h, smooth, 0.75) + (7 + 1.3 * lump + 0.6 * fine) * MM, coat)
    h = mix(h, smooth + (12 + 0.8 * fbm(n, (k, "trowel"), 5, 90, 1.2)) * MM, skin)
    line = np.maximum(cracks(n, k, 14, 420, 1.0, 0.28, 0.04), 0.7 * cracks(n, (k, 2), 40, 130, 0.6, 0.35))
    line = warp(line, 1.5 * lump, 1.0 * broken)
    h -= 5 * MM * line

    col = palette(np.clip(0.5 + 0.11 * lump + 0.09 * fine + 0.10 * broken + 0.0025 * relief, 0, 1), "77736C", "8A867E", "9C978E", "ADA89F")
    over(col, colour, 0.72 * pebble)
    over(col, palette(np.clip(0.5 + 0.2 * lump + 0.1 * fine, 0, 1), "867C6D", "9A8F7F"), 0.85 * coat)
    over(col, palette(np.clip(0.5 + 0.18 * lump, 0, 1), "958F85", "A39D93", "AEA89E"), 0.88 * skin)
    over(col, "4B4641", 0.7 * line)
    over(col, "7E5338", 0.32 * ramp(fbm(n, (k, "rust"), 4, 160, 0.9, sy=2.5), 1.7, 2.7) * (1 - skin))     # from the bars within
    over(col, "7D4B3A", 0.45 * ramp(fbm(n, (k, "brick"), 5, 80, 1.1), 1.9, 2.1) * (1 - coat))             # brick filling behind
    low = np.clip((blur(h, 14) - h) / (26 * MM), 0, 1.4)
    dust = np.clip(0.22 + 0.55 * low + 0.18 * fbm(n, (k, "dust"), 3, 60), 0, 0.9)
    over(col, "A29C91", 0.55 * dust)
    shade(col, 1 - 0.30 * ramp(low, 0.4, 1.4))
    over(col, "57524B", 0.28 * ramp(fbm(n, (k, "soot"), 2, 40, 1.0, sy=2), 0.7, 2.2))
    write_set(name, h, col, 0.92 + 0.03 * fine - 0.10 * pebble * (1 - dust) - 0.05 * skin)


# ---------------------------------------------------------------- helpers of the game's materials

def make_grime():
    n = 2048
    def spread(x):
        """Evens the histogram: the material may then threshold it as it likes."""
        order = np.sort(x[::4, ::4].ravel())
        return np.interp(x, order, np.linspace(0, 1, len(order))).astype(F)
    a, b = fbm(n, "ga", 2, 40, 1.2), fbm(n, "gb", 3, 200, 1.0)
    big = spread(warp(fbm(n, "g1", 1.5, 260, 1.7), 16 * fbm(n, "gd", 2, 12, 1.8), 16 * fbm(n, "gc", 2, 12, 1.8)) + 0.10 * b)
    source = ramp(fbm(n, "g2", 20, 500, 0.6), 1.4, 3.0) * ramp(a, -0.6, 1.4)
    runs = sum(run_down(source * m, l) / 1.0 for l, m in ((60, ramp(b, 0.6, -0.6)), (190, 0.6), (420, 0.25 * ramp(b, -0.6, 0.6))))
    runs = warp(blur(runs, 0.8, 2.5), 5 * fbm(n, "g3", 4, 40, 1.4, sy=3), 0)
    streaks = spread(np.log1p(runs) / np.log1p(runs).std() + 0.75 * fbm(n, "g4", 6, 420, 0.9, sy=11))
    specks = ramp(fbm(n, "g5", 100, 800, 0.4) + 0.5 * b, 1.3, 2.6)
    fine = 0.78 * spread(fbm(n, "g6", 10, 900, 1.05) + 0.3 * b) + 0.30 * specks
    save(OUT / "T_Grime.png", as_bytes(np.stack([big, streaks, fine], -1)))


def make_water():
    """Harbour chop: wind waves of many lengths, crests sharpened, small ripples carried on the large waves. About 12 m a tile."""
    n, tile = 1024, 12.0
    fy, fx = np.fft.fftfreq(n, 1 / n)[:, None], np.fft.rfftfreq(n, 1 / n)[None]
    f = np.hypot(fx, fy)
    f[0, 0] = 1
    h = np.zeros((n, n), F)
    for i, (wind, lo, hi, amp, tight) in enumerate(((0.5, 3, 14, 0.050, 1.3), (1.15, 9, 50, 0.018, 0.8), (-0.3, 30, 200, 0.0042, 0.35))):
        X = np.fft.rfft2(rng_of("water", i).standard_normal((n, n)))
        turn = np.cos(np.arctan2(fy, fx) - wind) ** 2
        x = np.fft.irfft2(X * f ** -1.9 * turn ** tight / (1 + (lo / f) ** 8) / (1 + (f / hi) ** 8), (n, n)).astype(F)
        x /= x.std()
        x = warp(x, -14 / (i + 1) * np.roll(x, 9, 1), -7 / (i + 1) * np.roll(x, 9, 0)) if i < 2 else x
        crest = x - 0.28 * np.abs(x) ** 1.3 * np.sign(-x)
        h += amp * crest * (1 if i < 2 else ramp(h, -0.09, 0.07))
    save(OUT / "T_Water_Normal.png", as_bytes(normals(blur(h, 0.7), tile) * 0.5 + 0.5))


def make_clouds():
    n = 1024
    a, b = fbm(n, "ca", 2, 10, 2.0), fbm(n, "cb", 2, 10, 2.0)
    base = warp(fbm(n, "c1", 1.8, 300, 1.75), 9 * a, 9 * b)
    puff = 1 - np.abs(warp(fbm(n, "c2", 4, 200, 1.7), 6 * b, 6 * a))
    x = base + 0.35 * puff
    x = (x - np.percentile(x, 0.3)) / (np.percentile(x, 99.7) - np.percentile(x, 0.3))
    x = as_bytes(ramp(x, -0.05, 1.05))
    save(OUT / "T_Clouds.png", np.stack([x, x, x], -1))


MAKERS = {
    "BrickRed": make_brick_red, "BrickBrown": make_brick_brown, "BrickPale": make_brick_pale, "Limestone": make_limestone,
    "Concrete": make_concrete, "Panel": make_panel, "Terracotta": make_terracotta, "PaintedMetal": make_painted_metal,
    "Steel": make_steel, "Rust": make_rust, "Corrugated": make_corrugated, "RoofTar": make_roof_tar, "Asphalt": make_asphalt,
    "Sidewalk": make_sidewalk, "Cobble": make_cobble, "Dirt": make_dirt, "Grass": make_grass, "Wood": make_wood,
    "Bark": make_bark, "Leaves": make_leaves, "Rubble": make_rubble, "Inside": make_inside,
    "Grime": make_grime, "Water": make_water, "Clouds": make_clouds,
}


# ================================================================ checks and previews

def load(path):
    return np.asarray(Image.open(path).convert("RGB"), F) / 255


def seam(img):
    """The step across the wrap, compared with the largest step between any two neighbouring rows or columns. A joint may lie on
    the seam, so 1 is allowed; a texture that does not tile would be far above."""
    d = lambda a, b, axis: np.abs(a - b).mean((axis, 2))
    rows, cols = d(img[1:], img[:-1], 1), d(img[:, 1:], img[:, :-1], 0)
    return max(float(np.abs(img[0] - img[-1]).mean() / rows.max()), float(np.abs(img[:, 0] - img[:, -1]).mean() / cols.max()))


def files_of(name):
    if name == "Water":
        return ["T_Water_Normal.png"]
    return [f"T_{name}.png"] if name in EXTRAS else [f"T_{name}_{m}.png" for m in ("Color", "Normal", "ORM")]


def check(names):
    total, bad = 0, 0
    print(f"{'set':13}{'px':>5}{'MB':>6}{'albedo':>8}{'p1':>6}{'p99':>6}{'spots':>7}{'worst':>7}{'slope':>7}{'AO':>6}{'rough':>7}{'metal':>7}{'seam C/N/O':>18}")
    for name in names:
        paths = [OUT / f for f in files_of(name)]
        size = sum(p.stat().st_size for p in paths) / 1e6
        total += size
        imgs = [load(p) for p in paths]
        seams = [seam(i) for i in imgs]
        ok = max(seams) < 1.15
        if name in EXTRAS:
            print(f"{name:13}{imgs[0].shape[0]:>5}{size:>6.1f}   mean {np.round(imgs[0].mean((0, 1)), 2)}   seam {seams[0]:.2f}")
        else:
            col, nor, orm = imgs
            want = SETS[name][1]
            c = np.where(col <= 0.04045, col / 12.92, ((col + 0.055) / 1.055) ** 2.4)
            lum = c @ np.array([0.2126, 0.7152, 0.0722], F)
            soft = blur(lum, want / 14) / lum.mean()        # what is left at a glance from far away
            slope = np.degrees(np.arccos(np.clip(nor[..., 2] * 2 - 1, -1, 1))).mean()
            ok &= col.shape[0] == nor.shape[0] == want and orm.shape[0] == want // 2 and c.min() > 0.017 and c.max() < 0.61
            tight = abs(np.linalg.norm(nor * 2 - 1, axis=-1).mean() - 1) < 0.02
            ok &= tight and np.abs(soft - 1).max() < 0.35
            print(f"{name:13}{want:>5}{size:>6.1f}{lum.mean():>8.3f}{np.percentile(lum, 1):>6.2f}{np.percentile(lum, 99):>6.2f}"
                  f"{soft.std():>7.3f}{np.abs(soft - 1).max():>7.2f}{slope:>6.1f}d{orm[..., 0].mean():>6.2f}{orm[..., 1].mean():>7.2f}{orm[..., 2].mean():>7.2f}"
                  f"{'/'.join('%.2f' % s for s in seams):>18}" + ("" if ok else "   <-- look at this"))
        bad += not ok
    print(f"{len(names)} texture sets, {total:.0f} MB, {bad} to look at")
    return bad


def preview(names, folder):
    folder.mkdir(parents=True, exist_ok=True)
    cards = []
    for name in names:
        img = Image.open(OUT / files_of(name)[0]).convert("RGB")
        for times, side in ((3, 1200), (10, 1000)):
            one = img.resize((side // times,) * 2, Image.LANCZOS)
            sheet = Image.new("RGB", (side // times * times,) * 2)
            for i in range(times):
                for j in range(times):
                    sheet.paste(one, (i * one.width, j * one.height))
            sheet.save(folder / f"{name}_{times}x{times}.png")
        cards.append(sheet.resize((330, 330), Image.LANCZOS))
    across = 6
    wall = Image.new("RGB", (across * 340, -(-len(cards) // across) * 340), (20, 20, 20))
    for i, c in enumerate(cards):
        wall.paste(c, (i % across * 340 + 5, i // across * 340 + 5))
    wall.save(folder / "all_10x10.png")


def work(job):
    name, out = job
    global OUT
    OUT = Path(out)
    t = time.time()
    MAKERS[name]()
    return name, time.time() - t


def main():
    global OUT
    p = argparse.ArgumentParser()
    p.add_argument("--only", default="")
    p.add_argument("--out", default=str(OUT))
    p.add_argument("--jobs", type=int, default=6)
    p.add_argument("--preview")
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    OUT = Path(args.out)
    OUT.mkdir(parents=True, exist_ok=True)
    names = [m for m in MAKERS if any(w in m for w in args.only.split(","))]
    t = time.time()
    if not args.check:
        with ProcessPoolExecutor(min(args.jobs, len(names))) as pool:
            for name, took in pool.map(work, [(m, str(OUT)) for m in names]):
                print(f"[textures {time.time() - t:6.1f}s] {name} ({took:.0f} s)", flush=True)
    bad = check(names)
    if args.preview:
        preview(names, Path(args.preview))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
