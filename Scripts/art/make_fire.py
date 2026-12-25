"""Makes the flames of burning floors: python Scripts/art/make_fire.py [folder for a preview]

T_Fire.png is a fire 6 m wide and 9 m high that burns for two seconds and begins again: 64 pictures, eight by eight, base at
the bottom of each. White is how much of the flame lies behind one another. The color comes from the material, thick is hotter.
It is the flow of hot gas in three planes, worked out step by step, which is why the tongues curl and tear off as they do.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parents[2] / "Art" / "Generated"
CELL, ACROSS, FRAMES = 256, 8, 64
# The first pictures are mixed with those that follow the last one, so nobody sees where it begins.
MIXED, WARM = 14, 45
PER_METRE = 44
W, H = 9 * PER_METRE, 12 * PER_METRE
STEPS = 4
DT = 1 / 30 / STEPS
# Seconds until a flame has burnt out, m/s² that hot gas is lifted, and m/s that the air rises by itself: down at the fire, and more with every metre
LIFE, LIFT, RISE, PULL = 0.56, 17.0, 3.4, 1.05

Y, X = np.mgrid[0:H, 0:W].astype("f4")
KX = np.repeat(2 * np.pi * np.fft.rfftfreq(W)[None, :], H, 0)
KY = np.repeat(2 * np.pi * np.fft.fftfreq(H)[:, None], W // 2 + 1, 1)
K2 = KX ** 2 + KY ** 2
KX[:, -1] = KY[H // 2] = 0
PRESS = (KX ** 2 + KY ** 2 > 0) / np.maximum(KX ** 2 + KY ** 2, 1e-9)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def back(image):
    return np.fft.irfft2(image, (H, W)).astype("f4")


def look(field, x, y):
    """The field at other places, and the least and most there is around each"""
    x, y = np.clip(x, 0, W - 1.001), np.clip(y, 0, H - 1.001)
    i, j = x.astype("i4"), y.astype("i4")
    a, b, n, flat = x - i, y - j, j * W + i, field.ravel()
    p, q, r, s = flat[n], flat[n + 1], flat[n + W], flat[n + W + 1]
    return (p * (1 - a) + q * a) * (1 - b) + (r * (1 - a) + s * a) * b, np.minimum(np.minimum(p, q), np.minimum(r, s)), np.maximum(np.maximum(p, q), np.maximum(r, s))


def carry(fields, u, v):
    """Along with the flow, and back again to find out what got smeared on the way"""
    far = DT * PER_METRE
    u, v = (look(f, X - u * far / 2, Y - v * far / 2)[0] * far for f in (u, v))
    for field in fields:
        there, least, most = look(field, X - u, Y - v)
        yield np.clip(there + 0.5 * (field - look(there, X + u, Y + v)[0]), least, most)


def pressed(u, v, grows):
    """Gas gives way instead of piling up, only burning makes it more."""
    a, b = np.fft.rfft2(u), np.fft.rfft2(v)
    push = (KX * a + KY * b + 1j * np.fft.rfft2(grows / PER_METRE)) * PRESS
    return back(a - KX * push), back(b - KY * push)


def gusts(rng, waves):
    f = np.hypot(np.fft.rfftfreq(W, 1 / W)[None, :], np.fft.fftfreq(H, 1 / H)[:, None])
    field = back(np.fft.rfft2(rng.standard_normal((H, W))) * f * np.exp(-(f / waves) ** 2))
    return field / field.std()


def burn(seed):
    """What of the gas in one plane still burns, from 1 where it comes out down to 0"""
    rng = np.random.default_rng(seed)
    u, v, hot, fire = (np.zeros((H, W), "f4") for _ in range(4))
    x, y = (X - W / 2) / PER_METRE, Y / PER_METRE
    beds = [(rng.uniform(-1.5, 1.5), rng.uniform(0.25, 0.6), rng.uniform(0.7, 1.7), rng.uniform(0, 7)) for _ in range(7)]
    edge = (np.clip(np.minimum(np.minimum(X, W - 1 - X) / (0.7 * PER_METRE), (H - 1 - Y) / PER_METRE), 0, 1) ** 0.3).astype("f4")
    # What burns above draws the air in from the sides, and that pulls the flames into tongues.
    calm = (-PULL * x).astype("f4"), (RISE + PULL * y).astype("f4")
    winds = [(gusts(rng, waves), gusts(rng, waves), share) for waves, share in ((7, 0.6), (7, 0.6), (16, 0.45), (16, 0.45))]
    smear = np.exp(-0.5 * 0.5 ** 2 * K2)
    kept = []
    for step in range((WARM + FRAMES + MIXED) * STEPS):
        t = step * DT
        bed = np.zeros((H, W), "f4")
        for at, big, beat, phase in beds:
            pulse = 0.72 + 0.38 * np.sin(t * beat * 6.28 + phase) + 0.22 * np.sin(t * beat * 15.1 + phase * 3)
            bed = np.maximum(bed, np.clip(pulse * 1.15, 0.15, 1.25) * np.exp(-(((x - at - 0.3 * np.sin(t * 2.1 + phase)) / big) ** 2 + ((y - 0.9) / 0.35) ** 2) ** 2))
        fire, hot = np.maximum(fire, bed), np.maximum(hot, bed)
        warm = np.minimum(hot, 1)
        v += DT * LIFT * warm
        for n, (across, up, share) in enumerate(winds):
            way = int(t * PER_METRE * (4 + 1.7 * n)), 37 * n
            u += DT * 28 * share * warm * np.roll(across, way, (0, 1))
            v += DT * 28 * share * warm * np.roll(up, way, (0, 1))
        # Whirls that are finer than the cells would die at once, so they get a little back.
        turn = np.gradient(v, axis=1) - np.gradient(u, axis=0)
        gx, gy = np.gradient(np.abs(turn), axis=1), np.gradient(np.abs(turn), axis=0)
        long = (np.hypot(gx, gy) + 1e-3) / (0.24 * DT * PER_METRE)
        u, v = pressed((u + gy / long * turn) * edge, (v - gx / long * turn) * edge, 5 * np.minimum(bed, 1))
        u, v, hot, fire = carry((u, v, hot, fire), u + calm[0], v + calm[1])
        hot = hot * (1 - 1.4 * DT)
        fire = np.maximum(fire - DT / LIFE * (0.5 + 0.5 * fire), 0)
        if step % STEPS == STEPS - 1:
            fire = np.maximum(back(np.fft.rfft2(fire) * smear), 0)
            if step // STEPS >= WARM:
                kept.append(fire[int(0.45 * PER_METRE):int(9.45 * PER_METRE), W // 2 - 3 * PER_METRE:W // 2 + 3 * PER_METRE])
    return np.array(kept)


def sheet():
    with ProcessPoolExecutor(3) as pool:
        planes = list(pool.map(burn, (1, 2, 3)))
    cells = []
    high = np.linspace(0, 9, planes[0].shape[1])[:, None]
    side = np.linspace(-3, 3, planes[0].shape[2])[None, :]
    # Round and thin at the foot: a straight edge there would show that it is only a picture.
    foot = np.hypot(side / 2.3, np.minimum(high - 3.4, 0) / 3.2)
    frame = smooth(1.0, 0.0, foot) * smooth(9.0, 6.5, high) * smooth(3.0, 2.6, np.abs(side))
    # A sheet of flame shines least where it is still gas, and ends in a sharp edge.
    shine = [smooth(0.02, 0.2, p) * (0.3 + 0.7 * smooth(0, 0.6, p)) * (1 - 0.7 * smooth(0.7, 1.2, p)) for p in planes]
    for f in range(FRAMES):
        thick = 0
        for one, share in zip(shine, (0.75, 0.6, 0.5)):
            now = one[f] if f >= MIXED else one[f] * (f / MIXED) + one[FRAMES + f] * (1 - f / MIXED)
            thick = thick + share * now
        picture = Image.fromarray((thick * frame / 1.8)[::-1].astype("f4"))
        cells.append(np.asarray(picture.resize((CELL, CELL), Image.BOX if picture.width % CELL == 0 else Image.LANCZOS)))
    rows = [np.hstack(cells[r * ACROSS:(r + 1) * ACROSS]) for r in range(FRAMES // ACROSS)]
    return (np.clip(np.vstack(rows), 0, 1) * 255 + 0.5).astype(np.uint8)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    fire = sheet()
    Image.fromarray(fire, "L").save(OUT / "T_Fire.png")
    if len(sys.argv) > 1:
        n = fire[..., None] / 255.0 * 1.8
        color = n * (np.array([1.0, 0.10, 0.008]) * (1 - np.clip(n * 0.7, 0, 1)) + np.array([1.0, 0.42, 0.08]) * np.clip(n * 0.7, 0, 1)) * 2.2 + 0.05 * np.exp(-1.6 * n)
        Image.fromarray((np.clip(color / (color + 0.6) * 1.25, 0, 1) ** 0.45 * 255).astype(np.uint8)).save(Path(sys.argv[1]) / "fire.png")
    print("fire ready")
