"""Makes the water that giants throw up: python Scripts/art/make_spray.py [folder for a preview]

T_Spray.png is one plume from the moment it leaves the surface until it has fallen back: 16 pictures, four by four, base at
the bottom of each. Red and green are the surface normal, blue how open to the sky, alpha how much hides what is behind.
T_Foam.png is the lace of bubbles it leaves on the water. It repeats in both directions.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parents[2] / "Art" / "Generated"
CELL, FRAMES = 512, 16
# In heights of a picture and lifetimes: the fastest drops get to 0.9, two fifths of the way through
TOP, PEAK = 0.9, 0.42
GRAVITY = 2 * TOP / PEAK ** 2


def blur(image, radius):
    f = np.fft.rfftfreq(CELL * 2), np.fft.fftfreq(CELL * 2)
    keep = np.exp(-2 * (np.pi * radius) ** 2 * (f[0][None, :] ** 2 + f[1][:, None] ** 2))
    return np.maximum(np.fft.irfft2(np.fft.rfft2(image, (CELL * 2,) * 2) * keep)[:CELL, :CELL], 0)


def splat(x, y, weight):
    """Adds points to a picture. x is across from the middle, y up from the base, both in heights of a picture."""
    u, v = (x + 0.5) * CELL - 0.5, (0.985 - y) * CELL - 0.5
    i, j = np.floor(u).astype(int), np.floor(v).astype(int)
    a, b = u - i, v - j
    out = np.zeros(CELL * CELL)
    for di, dj, w in ((0, 0, (1 - a) * (1 - b)), (1, 0, a * (1 - b)), (0, 1, (1 - a) * b), (1, 1, a * b)):
        k, l = i + di, j + dj
        inside = (k >= 0) & (k < CELL) & (l >= 0) & (l < CELL)
        out += np.bincount((l * CELL + k)[inside], (w * weight)[inside], CELL * CELL)
    return out.reshape(CELL, CELL)


class Plume:
    def __init__(self, rng):
        fast = GRAVITY * PEAK
        # Jets that tear into drops: every jet has a direction, and its drops leave with every speed up to its own.
        jets, each = 34, 2600
        lean = np.sort(rng.normal(0, 0.23, jets))
        reach = np.clip(1.0 - 0.9 * np.abs(lean) - rng.uniform(0, 0.42, jets) ** 1.3, 0.25, 1)
        which = np.repeat(np.arange(jets), each)
        n = len(which)
        share = rng.beta(1.7, 1.35, n)
        way = lean[which] + rng.normal(0, 0.018, n) + 0.05 * np.sin(share * 9 + which)
        speed = fast * reach[which] * share * rng.uniform(0.94, 1.03, n)
        self.x0 = lean[which] * 0.32 + rng.normal(0, 0.016, n)
        self.vx, self.vy = speed * np.sin(way), speed * np.cos(way)
        # Small drops lose their way in the air and hang there as mist.
        self.size = np.exp(rng.normal(-0.3, 0.8, n))
        self.drag = 1.5 / (self.size + 0.25)
        self.born = rng.uniform(0, 0.05, n)

    def at(self, t):
        s = np.maximum(t - self.born, 0)
        k = self.drag
        gone = (1 - np.exp(-k * s)) / k
        x = self.x0 + self.vx * gone
        y = (self.vy + GRAVITY / k) * gone - GRAVITY / k * s
        return x, y, s > 0

    def picture(self, t):
        sharp = np.zeros((CELL, CELL))
        steps = 7
        for i in range(steps):                                 # what the eye sees while it passes
            x, y, out = self.at(t + (i / steps - 0.5) * 0.022)
            sharp += splat(x[out & (y > 0)], y[out & (y > 0)], (self.size ** 1.4)[out & (y > 0)] / steps)
        mist = blur(sharp, 5) * 1.1 + blur(sharp, 14) * 0.7
        return sharp, mist


def sheet():
    plume = Plume(np.random.default_rng(12))
    cells = []
    edge = np.clip(np.minimum(np.linspace(0, 1, CELL), np.linspace(1, 0, CELL)) / 0.06, 0, 1)
    for f in range(FRAMES):
        t = 0.03 + 0.70 * f / (FRAMES - 1)
        sharp, mist = plume.picture(t)
        # The fewer drops are left, the more each of them counts: they are what is seen of it.
        thick = (0.30 * sharp + 0.42 * mist) * (1 + 1.6 * f / FRAMES)
        high = np.linspace(1, 0, CELL)
        alpha = (1 - np.exp(-thick)) * edge[None, :] * (np.clip((1 - high) / 0.05, 0, 1) * np.clip((high - 0.012) / 0.05, 0, 1))[:, None]
        shape = np.log1p(blur(sharp, 3) * 1.6) * 0.10 + np.log1p(blur(sharp, 11)) * 0.16
        dy, dx = np.gradient(shape, 1 / 40)
        long = np.sqrt(dx ** 2 + dy ** 2 + 1)
        light = np.clip(0.62 + 0.5 * np.tanh((blur(sharp, 1) - mist * 0.5) * 0.9) - 0.12 * np.tanh(mist * 0.25), 0, 1)
        cells.append(np.dstack([-dx / long * 0.5 + 0.5, dy / long * 0.5 + 0.5, light, alpha]))
    rows = [np.hstack(cells[r * 4:r * 4 + 4]) for r in range(4)]
    return (np.clip(np.vstack(rows), 0, 1) * 255 + 0.5).astype(np.uint8)


def lace(size=512):
    """Cells of clear water between threads of bubbles, in three sizes."""
    rng = np.random.default_rng(3)
    y, x = np.mgrid[0:size, 0:size] / size

    def drift(waves):
        """Smooth noise that repeats, about -1 to 1"""
        f = np.hypot(np.fft.rfftfreq(size, 1 / size)[None, :], np.fft.fftfreq(size, 1 / size)[:, None])
        field = np.fft.irfft2(np.fft.rfft2(rng.standard_normal((size, size))) * np.exp(-(f / waves) ** 2) * (f > 0), (size, size))
        return field / field.std() / 2
    # The water has pulled every thread along.
    x, y = [(k + 0.030 * drift(4) + 0.012 * drift(11) + 0.004 * drift(30)) % 1 for k in (x, y)]
    out = np.zeros((size, size))
    for count, gain in ((26, 1.0), (110, 0.8), (420, 0.55)):
        px, py = rng.random(count), rng.random(count)
        near = np.full((2, size, size), 9.0)
        for a, b in zip(px, py):
            dx, dy = np.abs(x - a), np.abs(y - b)
            d = np.hypot(np.minimum(dx, 1 - dx), np.minimum(dy, 1 - dy))
            closer = d < near[0]
            near[1] = np.where(closer, near[0], np.minimum(near[1], d))
            near[0] = np.where(closer, d, near[0])
        thread = np.exp(-(near[1] - near[0]) * np.sqrt(count) * 5.5)
        out = np.maximum(out, gain * thread) + 0.18 * gain * thread
    out *= 0.85 + 0.3 * drift(6)
    out += 0.05 * rng.standard_normal((size, size))
    return (np.clip(out / 1.35, 0, 1) * 255 + 0.5).astype(np.uint8)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    spray = sheet()
    Image.fromarray(spray, "RGBA").save(OUT / "T_Spray.png")
    foam = lace()
    Image.fromarray(foam, "L").save(OUT / "T_Foam.png")
    if len(sys.argv) > 1:
        a = spray[..., 3:4] / 255.0
        ground = np.array([44, 58, 62])[None, None]
        seen = (spray[..., 2:3] / 255.0 * 0.6 + 0.4) * 235 * a + ground * (1 - a)
        Image.fromarray(seen.astype(np.uint8)).resize((1600, 1600), Image.LANCZOS).save(Path(sys.argv[1]) / "spray.png")
        Image.fromarray(np.tile(foam, (2, 2))).save(Path(sys.argv[1]) / "foam.png")
    print("spray and foam ready")
