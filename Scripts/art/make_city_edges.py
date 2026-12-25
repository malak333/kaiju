"""Builds what closes the level at its edges: the stone anchorage of the bridge, wreckage across the northern avenues, and old
piers and a ferry for the river in the west.

Run:  blender -b --factory-startup -P make_city_edges.py [-- --only Anchorage,Pilings] [--jobs 4] [--check]

Writes Art/Generated/City/SM_<Name>.fbx, imports every file again into an empty scene, measures it and prints a table.
Everything is modelled in metres with the front facing +X; the kits turn it into centimetres. Run the other make_city scripts
first: the wreckage is made of their buildings and cars.
"""
import math
import os
import subprocess
import sys
import time

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import city_towers_kit as K  # noqa: E402
from city_props_kit import Model, Shell, beam, box, catmull, cyl, lathe, loft, noise3, prism, rod, rot, slab, sweep, tube  # noqa: E402
from city_edges_kit import (Arch, Mound, bars, block, broken_slab, carved, crushed, dressed, finished, fragments, girder, joined, lay, moulding,  # noqa: E402
                            onto, outward, painted, piece_of, quoin, ragged_ball, ragged_box, rugged,
                            sides, stone, turned)

T0 = time.time()
OUT = os.path.normpath(os.path.join(HERE, "..", "..", "Art", "Generated", "City"))
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
EDGES = {}


def edge(size=None, tris=None):
    """Registers a maker. size: expected size in metres, tris: expected range; both are checked on the exported file."""
    def deco(fn):
        EDGES[fn.__name__] = (fn, size, tris)
        return fn
    return deco


# ================================================================================================ the anchorage of the bridge
STONE, DIM, PALE, DARK = "Limestone__A3A29C", "Limestone__8E8A80", "Limestone__B9B4AC", "Limestone__6C6B69"
WET = "Concrete__6F7565"
IRON = "PaintedMetal__2E2D2B"
GREEN = "PaintedMetal__70827E"
LAMP = "Light__FFD08A"
PAVING = "Concrete__8C8880"
RED = "Light__FF2A18"


def tones(st, rng, leaks=(), odd=0.10, repaired=0.012, main=STONE):
    """A slot for every stone: nearly all alike, some darker, a few newer ones, soot where water runs down, weed below the tide mark.
    leaks: (u, top, how far down, half the width)."""
    u, z = st[:, :2].mean(1), st[:, 2:].mean(1)
    r = rng.random(len(st))
    out = np.where(r < odd, DIM if main == STONE else STONE, np.where(r > 1 - repaired, PALE, main)).astype(object)
    for lu, top, far, wide in leaks:
        t = (top - z) / far
        hit = (t > -0.05) & (t < 1) & (np.abs(u - lu) < wide * (1 - 0.6 * t)) & (rng.random(len(st)) > 0.75 * t)
        out[hit] = np.where(rng.random(hit.sum()) < 0.5 * (1 - t[hit]), DARK, DIM)
    out[z < -0.7] = WET
    return out


def masonry(m, side, st, make, slots, high=1.0, start=0.2, d=0.0, angle=38, **more):
    """Adds the stones of a wall, sorted by slot."""
    for name in sorted(set(slots)):
        m.add(side.put(painted(make(st[slots == name], m.rng, **more), high, start), 0, d), name, angle=angle, drift=False)


def ringed(m, side, arch, d0, d1, n, slots=(DARK, STONE), longer=0.35, key=0.8, proud=0.25, jambs=1.0, start=0.2, edge_=0.05):
    """The stones round an arch: dark and light in turn, every second one longer, a keystone, and the stones of the jambs."""
    def put(poly, out, slot):
        m.add(side.put(stone(poly, d0, out, edge_)), slot, drift=False)
    arc = lambda r, a, b: [(arch.u + r * math.cos(t), arch.spring + r * math.sin(t)) for t in np.linspace(a, b, 4)]
    for i in range(n):
        gap = 0.012 / arch.half
        a, b = math.pi * i / n + gap, math.pi * (i + 1) / n - gap
        mid = i == n // 2
        R = arch.half + arch.ring + (key if mid else longer if i % 2 else 0.0)
        flare = 0.35 * (b - a) if mid else 0.0                  # the keystone widens upwards
        put(arc(arch.half, a, b) + arc(R, b + flare, a - flare), d1 + (proud if mid else 0.0), slots[0] if mid else slots[i % 2])
        if mid:
            put(arc(arch.half - 0.12, a + gap * 4, b - gap * 4) + arc(R - 0.45, b, a), d1 + 2 * proud, slots[0])
    z = arch.sill
    j = int(round((z - start) / jambs))
    while z < arch.spring - 0.05:
        zb = min(arch.spring, start + (j + 1) * jambs)
        w = arch.ring + (longer if j % 2 else 0.0)
        for s in (-1, 1):
            q = sorted((arch.u + s * arch.half, arch.u + s * (arch.half + w)))
            put([(q[0], z + 0.012), (q[1], z + 0.012), (q[1], zb - 0.012), (q[0], zb - 0.012)], d1, slots[1] if j % 2 else DIM)
        z, j = zb, j + 1


def standard(m, x, y, z, high=3.4, arms=(0.0,), lamp=LAMP):
    """An iron lamp post with one lantern on top, or with several on arms (degrees)."""
    at = (x, y, z)
    m.add(lathe([(0.42, 0), (0.42, 0.16), (0.30, 0.26), (0.24, 0.62), (0.28, 0.72), (0.17, 0.86), (0.13, high * 0.55), (0.17, high * 0.58),
                 (0.10, high * 0.62), (0.08, high)], 10).move(*at), IRON, angle=30)
    spots = [(0.0, 0.0, high)]
    if len(arms) > 1:
        spots = []
        for a in arms:
            c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
            t = np.linspace(0, 1, 7)
            m.add(tube(np.stack([c * 0.85 * t, s * 0.85 * t, high * 0.86 - 0.30 * np.sin(math.pi * t) + 0.12 * t], 1), 0.045, 5).move(*at), IRON)
            spots.append((c * 0.85, s * 0.85, high * 0.90))
        m.add(lathe([(0.10, high - 0.02), (0.05, high + 0.25), (0.12, high + 0.36), (0, high + 0.62)], 8).move(*at), IRON)
    for dx, dy, dz in spots:
        c = (x + dx, y + dy, z + dz)
        m.add(lathe([(0.10, 0), (0.20, 0.06), (0.22, 0.12), (0.16, 0.12), (0, 0.12)], 8).move(*c), IRON)
        m.add(lathe([(0, 0.12), (0.19, 0.13), (0.29, 0.62), (0, 0.63)], 8).move(*c), lamp, angle=60)
        m.add(lathe([(0.34, 0.61), (0.36, 0.66), (0.12, 0.86), (0.07, 0.92), (0.10, 1.0), (0, 1.12)], 8).move(*c), IRON)


def railing(m, path, mat=IRON, high=1.15, every=2.2, bars=0.0):
    """Iron railing: posts, two rails and, if asked for, upright bars."""
    p = np.asarray(path, float)
    for a, b in zip(p, p[1:]):
        L = np.linalg.norm(b - a)
        for h, w in ((high, 0.07), (0.16, 0.05)):
            m.add(beam(a + (0, 0, h), b + (0, 0, h), w, w), mat)
        n = max(1, int(round(L / every)))
        for i in range(n + 1):
            q = a + (b - a) * i / n
            m.add(slab(q[0] - 0.05, q[0] + 0.05, q[1] - 0.05, q[1] + 0.05, q[2] - 0.05, q[2] + high + 0.12), mat)
        if bars:
            k = int(L / bars)
            m.add(joined([box((0.025, 0.025, high - 0.16), a + (b - a) * (i + 0.5) / k + (0, 0, high / 2 + 0.08)) for i in range(k)]), mat)


def hollow(a, d0, d1, grow=0.0, sill=None):
    """The space of an arch from depth d0 out to d1, to cut with or to fill."""
    p = a.outline(20, grow, sill)
    return outward(loft([np.column_stack([p[:, 0], np.full(len(p), -d), p[:, 1]]) for d in (d0, d1)]))


def window(m, side, a, d, number, across=3, down=0.9):
    """An iron window that fills an arch at depth d. number: which room is behind it."""
    p = a.outline(10)
    lo, hi = p.min(0), p.max(0)
    q = np.column_stack([p[:, 0], np.full(len(p), -d), p[:, 1]])
    pane = outward(loft([q + (0, 0.14, 0), q]))
    pane.uv = [np.stack([number + 0.002 + 0.996 * (pane.v[list(f), 0] - lo[0]) / (hi[0] - lo[0]), 0.002 + 0.996 * (pane.v[list(f), 2] - lo[1]) / (hi[1] - lo[1])], 1) for f in pane.f]
    m.add(side.put(pane), "Glass", drift=False)
    for u in np.linspace(lo[0], hi[0], across + 1)[1:-1]:
        top = a.spring + math.sqrt(max(0.0, a.half ** 2 - (u - a.u) ** 2))
        m.add(side.put(box((0.08, 0.10, top - lo[1]), (u, -d - 0.02, (top + lo[1]) / 2))), IRON)
    for z in np.arange(lo[1] + down, hi[1] - 0.2, down):
        w = a.half if z < a.spring else math.sqrt(a.half ** 2 - (z - a.spring) ** 2)
        m.add(side.put(box((2 * w, 0.08, 0.07), (a.u, -d - 0.02, z))), IRON)


def lump(size, rng, rough=0.28):
    """A broken stone: a box whose corners have been knocked about."""
    s = box(size)
    return Shell(s.v + rng.uniform(-rough, rough, s.v.shape) * np.asarray(size) * 0.5, s.f)


def waterside(m, base):
    """Piles against passing ships, a ladder, mooring rings, and at the steps a piece of the approach that came down."""
    rng = m.rng
    for sy in (-1, 1):
        for i, (dx, dy) in enumerate(((0, 0), (0.62, 0.1), (0.3, 0.6), (-0.1, 1.2), (0.55, 1.25))):
            x, y, z = -36.9 + dx, sy * (24.0 + dy), rng.uniform(2.2, 3.4)
            lean = rng.uniform(-0.12, 0.12, 2)
            m.add(tube([(x - lean[0], y - lean[1], -6.5), (x, y, -1.5), (x + lean[0], y + lean[1], z)], 0.27, 9), "Wood__6E675C", grain=True)
            m.add(lathe([(0.29, 0), (0.29, 0.1), (0.1, 0.34), (0, 0.35)], 9).move(x + lean[0], y + lean[1], z - 0.06), IRON)
        for z in (0.9, 1.15):
            m.add(lathe([(1.02, -0.07), (1.12, -0.07), (1.12, 0.07), (1.02, 0.07)], 14, closed=True).put(np.diag([0.82, 1.18, 1.0]), (-36.6, sy * 24.66, z)), "Rust")
    side = base[4]                                               # the ladder, on the slanting face
    for u in (3.9, 4.5):
        m.add(side.put(rod((u, -0.42, -4.0), (u, -0.42, 12.6), 0.05, 6)), "Rust")
        for z in np.arange(-3.0, 12, 2.4):
            m.add(side.put(rod((u, -0.45, z), (u, 0.1, z), 0.035, 5)), "Rust")
    m.add(side.put(joined([rod((3.9, -0.42, z), (4.5, -0.42, z), 0.03, 5) for z in np.arange(-3.6, 12.3, 0.36)])), "Rust")
    for i, us in ((3, (4.2,)), (5, (4.2,)), (0, (9.0, 20.0, 44.0, 56.0)), (2, (7.0, 19.0, 43.0, 54.0)), (8, (4.2,)), (9, (4.2,))):
        for u in us:
            if u < base[i].long - 0.6:
                m.add(base[i].put(lathe([(0.36, -0.06), (0.48, -0.06), (0.48, 0.06), (0.36, 0.06)], 14, closed=True).put(rot(78), (u, -0.34, 2.4))), "Rust")
                m.add(base[i].put(box((0.5, 0.5, 0.36), (u, -0.05, 2.9), 0.05)), "Rust")
    # A piece of the deck on the steps, one end in the water, with a girder under it and stones of the cornice beside it.
    R, at = rot(4, 0, -7) @ rot(0, -29, 0), (-35.1, 8.9, 0.55)
    corners, torn = [(-3.9, -3.2), (3.9, -3.4), (3.6, 3.1), (-4.1, 3.0)], [True] * 4
    s, _ = broken_slab(corners, torn, 0.5, rng, 0.55, 0.6)
    m.add(s.put(R, at), PAVING)
    m.add(bars(corners, torn, 0.5, rng, 0.42, (0.5, 1.9), 0.035).put(R, at), "Rust")
    s, _ = broken_slab([(-3.0, -2.6), (3.2, -2.9), (2.9, 2.5), (-3.3, 2.2)], torn, 0.13, rng, 0.5, 0.6)
    m.add(s.move(0, 0, 0.12).put(R, at), "Asphalt", drift=False)
    t = np.linspace(0, 1, 8)
    p = np.stack([-4.6 + 9.6 * t, 0.9 + 0.5 * t ** 2, -1.35 - 0.7 * np.sin(math.pi * t) * t], 1) @ R.T + at
    m.add(girder(p, 0.62, 1.7, 0.5 * t ** 2, 0.07, (0.9, 0.9), rng), GREEN, angle=50)
    p = [(-38.2, 6.2, -4.2), (-36.4, 5.0, -1.2), (-34.7, 3.9, 1.6), (-34.3, 3.6, 2.3), (-33.0, 2.2, 2.5), (-31.2, 0.6, 1.75), (-30.2, -0.4, 1.5)]
    m.add(girder(p, 0.5, 0.95, [0, 0.05, 0.1, 0.5, 0.9, 1.2, 1.25], 0.07, (0.3, 0.8), rng), GREEN, angle=30)
    for i in range(34):
        x, y = rng.uniform(-34.4, -30.2), rng.uniform(1.5, 12.8)
        c = rng.uniform(0.18, 0.55) if i > 5 else rng.uniform(0.7, 1.05)
        z = 1.2 if x > -34 else 1.2 + (x + 34) * 1.06
        m.add(lump(c * np.array([1.5, 1.1, 0.8]), rng).put(rot(*rng.uniform(-20, 20, 2), rng.uniform(0, 180)), (x, y, z + 0.28 * c)), STONE if i % 4 else DARK)


def torn_road(m, level, x0):
    """What is left of the approach from the city: girders, the deck on them, and a bus that stopped just in time."""
    rng = m.rng
    for y, far in ((-11.0, 5.0), (-5.5, 8.4), (0.0, 6.0), (5.5, 9.2), (11.0, 4.4)):
        m.add(slab(x0 - 1.7, x0 - 0.3, y - 0.8, y + 0.8, 34.2, 34.75, 0.06), DIM)
        t = np.linspace(0, 1, 9)
        sag, aside = rng.uniform(1.2, 3.4) * far / 9, rng.uniform(-0.9, 0.9)
        p = np.stack([x0 - 0.1 - (2.4 + far) * t, y + aside * t ** 3, 35.84 - sag * np.clip(t - 0.3, 0, 1) ** 2 * 2], 1)
        roll = rng.uniform(0.3, 0.9) * rng.choice([-1, 1]) * np.clip((t - 0.35) / 0.65, 0, 1) ** 2
        m.add(girder(p, 0.62, 2.1, roll, 0.07, (0, 0.9), rng), GREEN, angle=50)
        for x in np.arange(x0 - 0.6, x0 - 2.4 - 0.3 * far, -1.4):
            for k in (-1, 1):
                m.add(slab(x - 0.05, x + 0.05, *sorted((y + k * 0.03, y + k * 0.28)), 34.86, 36.8), GREEN)
    for x in (x0 - 0.9, x0 - 3.4):                              # what ties the girders together
        for y in (-8.25, -2.75, 2.75, 8.25):
            m.add(beam((x, y - 2.72, 35.1), (x, y + 2.72, 36.5), 0.14, 0.14), GREEN)
            m.add(beam((x, y - 2.72, 36.5), (x, y + 2.72, 35.1), 0.14, 0.14), GREEN)
    # The deck in three pieces. Each is broken off at another place and sags by itself.
    x1 = x0 - 0.4
    for y0, y1, far, dip in ((-13.6, -4.6, 5.6, 4.0), (-4.55, 4.2, 7.4, 1.5), (4.25, 13.6, 5.0, 7.5)):
        R, at = rot(0, -dip), (x1, 0, level(x1) - 0.12)
        corners, torn = [(-far, y0), (0, y0), (0, y1), (-far, y1)], [False, False, False, True]
        s, _ = broken_slab(corners, torn, 0.48, rng, 0.55, 0.6)
        m.add(s.put(R, at), PAVING)
        m.add(bars(corners, torn, 0.48, rng, 0.38, (0.5, 2.2), 0.035).put(R, at), "Rust")
        y0, y1 = max(y0, -12.1), min(y1, 12.1)
        s, _ = broken_slab([(-far + 1.1, y0), (0, y0), (0, y1), (-far + 1.1, y1)], torn, 0.13, rng, 0.5, 0.7)
        m.add(s.move(0, 0, 0.12).put(R, at), "Asphalt", drift=False)
        if y1 > 11 or y0 < -11:                                 # footway and railing on the outer pieces
            k = 1 if y1 > 11 else -1
            s, _ = broken_slab([(-far + 0.5, 10.9), (0, 10.9), (0, 13.6), (-far + 0.5, 13.6)], torn, 0.34, rng, 0.5, 0.3)
            s = s if k > 0 else outward(Shell(s.v * (1, -1, 1), s.f, None))
            m.add(s.move(0, 0, 0.33).put(R, at), PAVING)
            last = -far + 0.3
            path = [(0, k * 13.4, 0.33), (last * 0.6, k * 13.4, 0.33), (last, k * 13.9, 0.05), (last - 1.3, k * 14.8, -0.7)]
            path = np.array(path) @ R.T + at
            for q, r in zip(path, path[1:]):
                for h, w in ((1.15, 0.09), (0.62, 0.06), (0.18, 0.06)):
                    m.add(beam(q + (0, 0, h), r + (0, 0, h), w, w), GREEN)
                for f in (0.05, 0.5, 0.95):
                    c = q + (r - q) * f
                    m.add(slab(c[0] - 0.06, c[0] + 0.06, c[1] - 0.06, c[1] + 0.06, c[2] - 0.05, c[2] + 1.25), GREEN)
    s = outward(loft([[(x, y, level(x) + h) for y, h in ((-0.45, -0.1), (0.45, -0.1), (0.3, 0.85), (-0.3, 0.85))] for x in (-29.3, -11.02)]))
    m.add(s, PAVING)
    # Torn cables and a piece of the deck that still hangs on its bars.
    for y, out, z in ((-9.3, 4.6, 36.65), (-3.4, 6.4, 36.8), (2.2, 6.1, 36.8), (11.9, 4.0, 36.4)):
        t, drop, w = np.linspace(0, 1, 13), rng.uniform(4, 10), rng.uniform(0.5, 1.1, 2)
        p = np.stack([x1 - out - 1.2 * np.sin(math.pi * t * w[0]) - 0.25 * np.sin(7 * t), y + w[1] * np.sin(4.2 * t) * t, z - drop * t ** 1.4 + 0.9 * np.clip(t - 0.86, 0, 1) * drop], 1)
        m.add(tube(p, 0.045, 5), IRON)
    corners, torn = [(-1.3, -1.9), (1.3, -1.9), (1.3, 1.9), (-1.3, 1.9)], [True] * 4
    R, at = rot(12, -74, 8), (x0 - 7.6, -1.0, 33.0)
    s, _ = broken_slab(corners, torn, 0.42, rng, 0.5, 0.4)
    m.add(s.put(R, at), PAVING)
    for y in (-2.0, -1.1, -0.2):
        m.add(tube([(x0 - 7.0, y, 36.6), (x0 - 7.9, y + 0.05, 36.1), (x0 - 7.8, y + 0.1, 34.6), (x0 - 7.7, y + 0.1, 33.6)], 0.04, 5), "Rust")
    # A street lamp of the bridge leans out over the edge.
    p = catmull([(x0 - 3.2, 12.6, 37.3), (x0 - 3.8, 12.9, 39.0), (x0 - 6.4, 13.5, 41.4), (x0 - 9.4, 13.8, 42.2)], 0.6)
    m.add(tube(p, 0.10, 8, np.linspace(1.2, 0.7, len(p))), GREEN)
    m.add(box((1.3, 0.42, 0.2)).put(rot(20, 12, -12), (x0 - 9.9, 13.85, 42.1)), GREEN)
    m.add(box((0.9, 0.3, 0.1)).put(rot(20, 12, -12), (x0 - 9.92, 13.8, 41.97)), LAMP)
    bus = source("Bus").recolour({
        "PaintedMetal__274B73": "PaintedMetal__7E2F26", "PaintedMetal__DCDDD8": "PaintedMetal__C9C3B2", "PaintedMetal__1B1C1E": IRON, "PaintedMetal__F2C21A": "PaintedMetal__C9C3B2",
        "Light__FFE6BC": LAMP, "Light__FF9A2E": LAMP, "Light__C81E12": RED, "Steel": IRON})
    bus.put(rot(0, 0, 174) @ rot(-2, 11, 0), (x0 - 2.6, -7.4, 37.15)).add(m)
    # Lane signals on a light frame: closed.
    for k in (-1, 1):
        for x in (-19.0, -18.0):
            m.add(beam((x, k * 11.6, 37.5), (x, k * 11.6, 44.2), 0.16, 0.16), GREEN)
        for i in range(6):
            z = 38.0 + i
            m.add(beam((-19.0, k * 11.6, z), (-18.0, k * 11.6, z + 1.0), 0.07, 0.07), GREEN)
    for x in (-19.0, -18.0):
        for z in (43.0, 44.2):
            m.add(beam((x, -11.7, z), (x, 11.7, z), 0.15, 0.15), GREEN)
        for i in range(20):
            y = -11.6 + 1.16 * i
            m.add(beam((x, y, 43.0 if i % 2 else 44.2), (x, y + 1.16, 44.2 if i % 2 else 43.0), 0.07, 0.07), GREEN)
    for y in (-9.0, -3.8, 3.8, 9.0):
        m.add(slab(-19.35, -19.0, y - 0.95, y + 0.95, 42.6, 44.5, 0.04), IRON)
        for a in (45, -45):
            m.add(box((0.10, 2.1, 0.22)).put(rot(a), (-19.36, y, 43.55)), RED)


@edge((73, 56, 59), (120000, 250000))
def Anchorage():
    """Where the bridge comes ashore. Origin at street level in the middle; the bridge leaves towards +X, the vault opens towards -X."""
    m = Model("SM_Anchorage", 71)
    rng = m.rng
    X0, X1, Y, W, P = -29.0, 31.8, 22.0, 8.0, 0.6               # body, width of the corner towers and how far they stand out
    TOP, BASE, HEAD = 11.6, 13.2, 30.2                           # of the foot, of the plinth, and where the cornice begins
    SHELF = -26.6
    plan = np.array([(X0 - P, -Y - P), (X0 + W, -Y - P), (X0 + W, -Y), (X1, -Y), (X1, Y), (X0 + W, Y), (X0 + W, Y + P), (X0 - P, Y + P),
                     (X0 - P, Y - W), (X0, Y - W), (X0, W - Y), (X0 - P, W - Y)])
    wall = sides(plan)
    foot = np.array([(-29, -28), (34, -28), (34, 28), (-29, 28), (-35, 22), (-35, 13.5), (-28.5, 13.5), (-28.5, -13.5), (-35, -13.5), (-35, -22)], float)
    base = sides(foot)
    long_, west, corner = (2, 4), 9, (0, 6, 7, 11)

    # The solid behind the stones, with the hollows of the arches in it.
    bays = [Arch(6.6 + 13.2 * i, 4.4, 14.4, 23.6, 1.1) for i in range(4)]
    portal = Arch(14.0, 7.0, 1.2, 17.6, 1.5)
    niche = Arch(4.3, 1.7, 15.0, 25.6, 0.8)
    vault = wall[west].put(hollow(portal, -15.0, 1.5))
    cuts = [wall[i].put(hollow(a, -2.0, 1.5, sill=a.sill - 0.3)) for i in long_ for a in bays]
    cuts += [wall[i].put(hollow(niche, -1.3, 1.5, sill=niche.sill - 0.3)) for i in corner]
    # Between the towers a shelf on which the girders of the approach rested.
    core = carved(prism(K.offset(plan, -0.12), 36.4 + 6.5, at=-6.5), vault, slab(X0 - 2, SHELF, -13.6, 13.6, 34.3, 40), *cuts)

    def lining(c, n):
        inside = c[0] < X0 + 15.2 and abs(c[1]) < 7.05 and c[0] > X0 - 0.05 and c[2] < 24.65
        return "BrickBrown" if inside and abs(n[0]) < 0.5 and n[2] < 0.5 else DARK
    m.add(core, lining, drift=False)
    # Beyond the corner of the bridge's own block the body goes on until it meets it.
    m.add(slab(X1 - 0.5, 33.2, -17.9, 17.9, -6.5, 36.4), DARK, drift=False)

    # ---- the foot: rock-faced, with cut corner stones, a moulded top and a terrace
    m.add(carved(prism(K.offset(foot, -0.15), TOP - 0.1 + 6.5, at=-6.5), vault), DARK, drift=False)
    high, low = 1.5, -4.5
    boat = Arch(31.0, 2.6, -4.4, 0.0, 0.9)
    for i, s in enumerate(base):
        if i == 6:
            continue
        ends = (lambda za, zb, s=s, k=0: None)
        turn = lambda j, k: 2.1 if (j + k) % 2 else 1.2          # corner stones, long and short in turn
        course = lambda z: int(round((z - low) / high))
        gaps = [lambda za, zb, i=i: (-1, turn(course(za), i % 2)) if i != 7 else None,
                lambda za, zb, i=i, s=s: (s.long - turn(course(za), 1 - i % 2), s.long + 1) if i != 5 else None]
        if i in (0, 2):
            gaps.append(boat.gap)
        spans = [(0, 9), (s.long - 9, s.long)] if i == 1 else [(0, s.long)]
        for a, b in spans:
            st = lay(a, b, low, 10.5, high, gaps, low)
            leaks = [(u, 10.4, rng.uniform(4, 9), 1.6) for u in rng.uniform(0, s.long, int(s.long // 12) + 1)]
            masonry(m, s, st, rugged, tones(st, rng, leaks, 0.16, 0.0, DIM), high, low, angle=24)
        if i not in (5, 6):                                      # the corner after this side
            q = base[(i + 1) % len(base)]
            for j in range(10):
                z = low + j * high
                c = quoin(s, q, turn(j, 1 - i % 2), turn(j, (i + 1) % 2), z + 0.02, z + high - 0.02, 0.14, 0.5, 0.09)
                m.add(painted(c, high, low), WET if z + high < 0.2 else STONE, drift=False)
    crown = [(-0.5, 10.4), (0.16, 10.45), (0.22, 10.6), (0.42, 10.75), (0.5, 11.0), (0.42, 11.25), (0.26, 11.36), (0.26, TOP + 0.05), (-0.5, TOP + 0.1)]
    m.add(joined(moulding(foot, crown, 2.6, without=(6,))), STONE, drift=False)
    m.add(carved(prism(K.offset(foot, -0.3), 0.3, at=TOP - 0.22), slab(X0 - 0.2, 40, 0.2 - Y, Y - 0.2, 5, 20)), "Sidewalk", drift=False)
    for i in (0, 2):
        ringed(m, base[i], boat, -1.2, 0.30, 9, longer=0.0, key=0.4, proud=0.12, jambs=1.5, start=low)
        m.add(base[i].put(hollow(boat, -0.6, -0.14)), IRON)
        for u in np.arange(boat.u - 2.3, boat.u + 2.4, 0.46):
            m.add(base[i].put(rod((u, 0.05, -4.4), (u, 0.05, math.sqrt(max(0.0, 2.6 ** 2 - (u - boat.u) ** 2)) + 0.05), 0.05, 5)), "Rust")
        for z in (-1.4, 0.2):
            m.add(base[i].put(box((5.1, 0.12, 0.10), (boat.u, 0.05, z))), "Rust")

    # ---- plinth, walls and pilasters
    plinth = [(-0.4, TOP - 0.1), (0.6, TOP - 0.1), (0.6, 12.6), (0.5, 12.75), (0.14, BASE - 0.05), (-0.4, BASE)]
    m.add(joined(moulding(plan, plinth, 2.6, without=(3, 8, 9, 10))), DIM, drift=False)
    turn = lambda j, k: 1.45 if (j + k) % 2 else 0.85
    course = lambda z: int(round(z - 0.2))
    for i, s in enumerate(wall):
        if s.long < 1 or i == 3:
            continue
        pil = [13.2, 26.4, 39.6] if i in long_ else [3.4, 24.6] if i == west else []
        gaps = [(lambda za, zb, u=u: (u - 1.0, u + 1.0)) for u in pil]
        gaps += [a.gap for a in (bays if i in long_ else [portal] if i == west else [niche])]
        # Corner stones of the towers and of the far end.
        before, after = {0: (1, 1), 2: (0, 1), 4: (1, 0), 6: (1, 1), 7: (1, 1), 9: (0, 0), 11: (1, 1)}[i]
        if before:
            gaps.append(lambda za, zb, i=i: (-1, turn(course(za), i % 2)))
        if after:
            gaps.append(lambda za, zb, i=i, s=s: (s.long - turn(course(za), 1 - i % 2), s.long + 1))
        st = lay(0, s.long, 1.2 if i == west else BASE, HEAD, 1.0, gaps)
        leaks = [(a.u + k * (a.half + 0.6), a.spring + a.half * 0.5, rng.uniform(5, 9), 0.9) for a in (bays if i in long_ else []) for k in (-1, 1) if rng.random() < 0.6]
        leaks += [(u, HEAD, rng.uniform(3, 8), 1.3) for u in rng.uniform(1, s.long - 1, max(1, int(s.long // 9)))]
        masonry(m, s, st, dressed, tones(st, rng, leaks))
        for u in pil:                                            # banded: every second course stands out a little
            for j, z in enumerate(np.arange(1.2 if i == west else BASE, HEAD - 1.05, 1.0)):
                w = 1.25 if j % 2 else 1.18
                m.add(s.put(painted(stone([(u - w, z + 0.015), (u + w, z + 0.015), (u + w, z + 0.985), (u - w, z + 0.985)], -0.4, 0.62 if j % 2 else 0.55, 0.06))),
                      PALE if rng.random() < 0.03 else DIM if rng.random() < 0.12 else STONE, drift=False)
            for z0, z1, w, d in ((HEAD - 1.0, HEAD - 0.72, 1.42, 0.78), (HEAD - 0.74, HEAD - 0.3, 1.30, 0.66), (HEAD - 0.32, HEAD + 0.02, 1.62, 0.95)):
                m.add(s.put(stone([(u - w, z0), (u + w, z0), (u + w, z1), (u - w, z1)], -0.4, d, 0.07)), STONE, drift=False)
            if i in long_:
                m.add(s.put(stone([(u - 1.6, TOP - 0.1), (u + 1.6, TOP - 0.1), (u + 1.6, BASE), (u - 1.6, BASE)], -0.4, 1.05, 0.12)), DIM, drift=False)
    for i in (0, 2, 3, 5, 6, 7, 10, 11):                         # the stones of the outer corners
        a, c = wall[i], wall[(i + 1) % 12]
        for j in range(17):
            z = BASE + j
            la = min(turn(j + 13, 1 - i % 2), a.long)
            lb = min(turn(j + 13, (i + 1) % 2), c.long)
            m.add(painted(quoin(a, c, la, lb, z + 0.012, z + 0.988, 0.07)), DIM if rng.random() < 0.15 else STONE, drift=False)

    # ---- arches: ring stones, sills, and the brick that closes them, with windows
    number = 0
    for i in long_:
        for k, a in enumerate(bays):
            ringed(m, wall[i], a, -1.8, 0.22, 15, key=0.9)
            m.add(wall[i].put(stone([(a.u - 5.9, 13.75), (a.u + 5.9, 13.75), (a.u + 5.9, 14.4), (a.u - 5.9, 14.4)], -1.8, 0.45, 0.10)), STONE, drift=False)
            holes = [Arch(a.u + x, 0.72, 16.2, 19.0, 0.3) for x in (-2.3, 0.0, 2.3)] if k % 2 == i // 4 else [Arch(a.u + x, 1.05, 16.2, 19.6, 0.3) for x in (-1.9, 1.9)]
            eye = Arch(a.u, 1.0, 23.0, 23.9, 0.3)
            fill = carved(hollow(a, -2.1, -1.1, 0.3), *[hollow(h, -1.75, 0.0) for h in holes + [eye]])
            m.add(wall[i].put(fill), "BrickBrown" if (k + i) % 3 else "BrickRed", drift=False)
            for h in holes + [eye]:
                window(m, wall[i], h, -1.62, number)
                number += 1
                m.add(wall[i].put(stone([(h.u - h.half - 0.25, h.sill - 0.28), (h.u + h.half + 0.25, h.sill - 0.28), (h.u + h.half + 0.25, h.sill), (h.u - h.half - 0.25, h.sill)], -1.75, -0.95, 0.03)), STONE, drift=False)
    for i in corner:
        ringed(m, wall[i], niche, -1.2, 0.18, 9, key=0.6, longer=0.25)
        m.add(wall[i].put(stone([(1.3, 14.4), (7.3, 14.4), (7.3, 15.0), (1.3, 15.0)], -1.2, 0.4, 0.08)), STONE, drift=False)
        window(m, wall[i], niche, -0.85, number, 4, 1.02)
        number += 1

    # ---- the vault behind its gates
    s = wall[west]
    ringed(m, s, portal, -2.6, 0.45, 23, key=1.5, longer=0.6, proud=0.35)
    for d in (-6.0, -9.5, -13.0):                                # ribs
        for a0, a1 in zip(np.linspace(0, math.pi, 17), np.linspace(0, math.pi, 17)[1:]):
            q = [(14 + r * math.cos(t), 17.6 + r * math.sin(t)) for r, t in ((6.55, a0), (7.05, a0), (7.05, a1), (6.55, a1))]
            m.add(s.put(stone(q, d, d + 0.9, 0.03)), DARK, drift=False)
        for u in (7.2, 20.8):
            m.add(s.put(stone([(u - 0.25, 1.2), (u + 0.25, 1.2), (u + 0.25, 17.6), (u - 0.25, 17.6)], d, d + 0.9, 0.03)), DARK, drift=False)
    for d, z in ((-4.4, 15.0), (-11.2, 15.0)):                   # lanterns on long rods, so that it is seen to be deep
        m.add(s.put(rod((14, -d, z + 1.1), (14, -d, 24.55), 0.04, 6)), IRON)
        m.add(s.put(lathe([(0, 0.05), (0.42, 0.10), (0.55, 1.0), (0, 1.02)], 8).move(14, -d, z)), LAMP, angle=60)
        m.add(s.put(lathe([(0.62, 1.0), (0.64, 1.08), (0.15, 1.4), (0, 1.5)], 8).move(14, -d, z)), IRON)
        m.add(s.put(lathe([(0, -0.15), (0.5, 0.0), (0.46, 0.10), (0, 0.10)], 8).move(14, -d, z)), IRON)
    gate, sill = 1.7, 1.2                                        # depth of the gates, height of the threshold
    lift = 11.4
    for k in (-1, 1):
        lo, hi = sorted((14 + k * 0.12, 14 + k * 6.95))
        for u in (lo + 0.12, hi - 0.12):
            m.add(s.put(slab(u - 0.12, u + 0.12, gate - 0.12, gate + 0.12, sill + 0.05, lift)), IRON)
        for z in (sill + 0.25, sill + 3.1, sill + 3.5, lift - 1.3, lift - 0.1):
            m.add(s.put(slab(lo, hi, gate - 0.08, gate + 0.08, z - 0.09, z + 0.09)), IRON)
        n = 17
        m.add(s.put(joined([box((0.075, 0.075, lift - sill - 0.1), (lo + (hi - lo) * (i + 0.5) / n, gate, (lift + sill) / 2)) for i in range(n)])), IRON)
        for i in range(n):                                       # rings between the rails
            u = lo + (hi - lo) * (i + 0.5) / n
            m.add(s.put(lathe([(0.11, -0.03), (0.17, -0.03), (0.17, 0.03), (0.11, 0.03)], 10, closed=True).put(rot(90), (u, gate, sill + 3.3))), IRON)
        c = np.array([(lo + hi) / 2, gate, 7.6])                 # a wheel in the middle of each leaf
        for r in (1.55, 1.1, 0.35):
            m.add(s.put(lathe([(r - 0.07, -0.07), (r + 0.07, -0.07), (r + 0.07, 0.07), (r - 0.07, 0.07)], 24, closed=True).put(rot(90), c)), IRON)
        for i in range(8):
            t = math.pi * i / 4
            m.add(s.put(rod(c + (0.35 * math.cos(t), 0, 0.35 * math.sin(t)), c + (1.5 * math.cos(t), 0, 1.5 * math.sin(t)), 0.05, 5)), IRON)
    m.add(s.put(slab(7.05, 20.95, gate - 0.2, gate + 0.2, lift, lift + 0.45)), IRON)
    for r in (2.2, 4.2, 6.85):                                   # the fan over the gates: spokes and hoops
        t = np.linspace(0, math.pi, 25)
        m.add(s.put(sweep(np.stack([14 + r * np.cos(t), np.full(25, gate), 17.6 + r * np.sin(t)], 1), [(-0.08, -0.08), (0.08, -0.08), (0.08, 0.08), (-0.08, 0.08)], up=(0, 1, 0))), IRON)
    for t in np.linspace(0, math.pi, 17):
        m.add(s.put(rod((14 + 2.2 * math.cos(t), gate, 17.6 + 2.2 * math.sin(t)), (14 + 6.85 * math.cos(t), gate, 17.6 + 6.85 * math.sin(t)), 0.055, 5)), IRON)
    for u in np.linspace(7.4, 20.6, 20):
        m.add(s.put(rod((u, gate, lift + 0.3), (u, gate, 17.6 + math.sqrt(max(0.0, 2.2 ** 2 - (u - 14) ** 2))), 0.05, 5)), IRON)
    m.add(s.put(slab(7.1, 20.9, gate - 0.1, gate + 0.1, 17.5, 17.7)), IRON)
    # The tablet over the arch: a worn stone in a moulded frame. Nobody can read it any more.
    for z0, z1, w, d in ((27.35, 29.95, 4.9, 0.30), (27.6, 29.7, 4.6, 0.42)):
        m.add(s.put(stone([(14 - w, z0), (14 + w, z0), (14 + w, z1), (14 - w, z1)], -0.4, d, 0.10)), STONE if d < 0.4 else DIM, drift=False)

    wreath = []
    for i in range(26):
        t = 2 * math.pi * i / 26
        for r, tip in ((0.70, 0.5), (0.86, -0.5)):
            leaf = loft([[(x * w, y * w, z) for x, y in ((-0.11, -0.05), (0.11, -0.05), (0.07, 0.06), (-0.07, 0.06))] for z, w in ((-0.17, 0.4), (0.0, 1.0), (0.19, 0.25))])
            wreath.append(leaf.put(rot(0, 90 - math.degrees(t) - 90 * 0 + 40 * tip, 0), (14 + r * math.cos(t), -0.42, 28.65 + r * math.sin(t))))
    m.add(s.put(joined(wreath)), STONE, drift=False)
    for k in (-1, 1):                                            # and what may have been two ropes, before the rain
        t = np.linspace(0, 1, 12)
        p = np.stack([14 + k * (1.15 + 3.0 * t), np.full(12, -0.40), 28.95 - 0.75 * np.sin(math.pi * t)], 1)
        m.add(s.put(tube(p, 0.13, 6, 0.8 + 0.35 * np.sin(math.pi * t))), STONE, drift=False)
        m.add(s.put(lathe([(0, -0.10), (0.26, -0.06), (0.30, 0.04), (0.16, 0.12), (0.10, 0.18), (0, 0.18)], 12).put(rot(90), (14 + k * 4.15, -0.42, 29.0))), STONE, drift=False)

    # ---- the landing: steps down into the water between two cheeks
    m.add(slab(-34.0, -13.9, -13.6, 13.6, -6.4, 1.05), DARK, drift=False)
    for i in range(9):
        for k in range(8):
            q = rng.uniform(0, 0.015)
            m.add(slab(-34.02 + 0.7 * i, -33.34 + 0.7 * i, -13.5 + 3.375 * k + 0.01, -13.5 + 3.375 * (k + 1) - 0.01, 0.8, 1.19 - q, 0.03), STONE if rng.random() < 0.8 else DIM, drift=False)
    for i in range(14):
        z, x = 1.2 - 0.34 * (i + 1), -34.0 - 0.32 * (i + 1)
        for k in range(9):
            m.add(slab(x, x + 0.9, -13.5 + 3 * k + 0.01, -10.5 + 3 * k - 0.01, z - 0.5, z - rng.uniform(0, 0.02), 0.03), WET if z < -1 else DIM, drift=False)
    m.add(slab(-38.4, -33.8, -13.5, 13.5, -6.4, -3.6), DARK, drift=False)
    for y in (-14.6, 14.6):
        for j, (x, z) in enumerate(((-38.7, -0.9), (-37.4, 0.6), (-36.0, 2.1))):
            m.add(painted(block([(x, y - 1.1), (-34.6, y - 1.1), (-34.6, y + 1.1), (x, y + 1.1)], -6.4 if not j else z - 1.5, z, 0.08), 1.5, low), WET if z < 0 else STONE, drift=False)
        m.add(block([(-36.1, y - 1.25), (-34.7, y - 1.25), (-34.7, y + 1.25), (-36.1, y + 1.25)], 2.1, 2.5, 0.08), STONE, drift=False)
        standard(m, -35.4, y, 2.5, 4.2, (90, -90))

    waterside(m, base)

    # ---- cornice with brackets
    m.add(joined(moulding(plan, [(-0.4, HEAD), (0.2, HEAD), (0.2, 30.75), (0.32, 30.82), (0.32, 31.1), (-0.4, 31.1)], 2.6, without=(3,))), STONE, drift=False)
    m.add(joined(moulding(plan, [(-0.4, 31.1), (0.02, 31.1), (0.02, 32.6), (-0.4, 32.6)], 2.6, without=(3,))), DIM, drift=False)
    corona = [(-0.5, 32.6), (1.45, 32.6), (1.45, 32.72), (1.56, 32.76), (1.56, 33.42), (1.7, 33.55), (1.96, 33.92), (2.02, 34.18), (-0.5, 34.5)]
    # The falling approach took some of the cornice with it.
    gone = lambda c: c[0] < X0 + 1 and 1.2 < c[1] < 8.2
    m.add(joined([q for q in moulding(plan, corona, 2.2, without=(3,)) if not gone(q.v.mean(0))]), STONE, drift=False)
    for i in range(26):
        c = (X0 + rng.uniform(-0.5, 0.35), rng.uniform(0.6, 8.8), rng.uniform(32.7, 34.3))
        m.add(lump(rng.uniform(0.25, 0.6) * np.array([1.0, 1.5, 0.8]), rng).put(rot(*rng.uniform(-25, 25, 3)), c), STONE if i % 3 else DARK)
    curl = [(0.3, 31.12), (0.0, 31.12), (-0.28, 31.2), (-0.46, 31.5), (-0.62, 31.95), (-0.95, 32.12), (-1.28, 32.2), (-1.3, 32.6), (0.3, 32.6)]
    for i, s in enumerate(wall):
        if s.long < 1 or i == 3:
            continue
        n = max(3, int(round(s.long / 1.65)))
        for k in range(n):
            u = (k + 0.5) * s.long / n
            if i != west or not gone(s.at(u, 0, 32)) or k % 3 == 0:
                m.add(s.put(prism(curl, 0.58, "x", u - 0.29)), STONE if rng.random() < 0.85 else DIM, drift=False)

    # ---- attic and balustrade along the road, with a lamp over every pilaster
    rail = 40.7
    for i in long_:
        s = wall[i]
        m.add(s.put(slab(0, s.long, 0.12, 1.3, 34.0, 37.5)), DARK, drift=False)
        posts = [13.2 * k + (1.35 if k == 0 else -1.35 if k == 4 else 0) for k in range(5)]
        gaps = [(lambda za, zb, u=u: (u - 1.2, u + 1.2)) for u in posts]
        st = lay(0, s.long, 34.3, 37.5, 0.8, gaps, 34.3)
        masonry(m, s, st, dressed, tones(st, rng, [(u, 37.4, 3.0, 1.4) for u in rng.uniform(2, s.long - 2, 6)]), 0.8, 34.3)
        for u in posts:
            m.add(s.put(stone([(u - 1.3, 34.2), (u + 1.3, 34.2), (u + 1.3, rail), (u - 1.3, rail)], -1.5, 0.35, 0.10)), STONE, drift=False)
            m.add(s.put(stone([(u - 0.85, 35.2), (u + 0.85, 35.2), (u + 0.85, 39.6), (u - 0.85, 39.6)], 0.2, 0.45, 0.07)), DIM, drift=False)
            m.add(s.put(slab(u - 1.55, u + 1.55, -0.6, 1.75, rail, rail + 0.4, 0.10)), STONE, drift=False)
            c = s.at(u, -0.575, rail + 0.4)
            standard(m, *c, 3.6, (0, 90, 180, 270))
        for a, b in zip(posts, posts[1:]):
            a, b = a + 1.3, b - 1.3
            n = int(round((b - a) / 3.4))
            for k in range(n):
                p, q = a + (b - a) * k / n + 0.01, a + (b - a) * (k + 1) / n - 0.01
                m.add(s.put(slab(p, q, -0.28, 1.4, 37.5, 37.95, 0.08)), STONE, drift=False)
                m.add(s.put(slab(p, q, -0.12, 1.24, 40.0, rail, 0.10)), STONE, drift=False)
            n = int(round((b - a) / 0.8))
            shape = [(0.27, 0), (0.27, 0.14), (0.17, 0.24), (0.27, 0.62), (0.29, 0.85), (0.20, 1.35), (0.13, 1.66), (0.20, 1.78), (0.26, 1.92), (0.26, 2.07)]
            one = lathe(shape, 10)
            m.add(s.put(joined([one.move(a + (b - a) * (k + 0.5) / n, 0.56, 37.94) for k in range(n)])), STONE, angle=50)
        m.add(s.put(slab(0.0, s.long, 1.3, 7.7, 36.3, 37.45)), "Sidewalk")

    # ---- the road goes on to the west front, and there it is torn off
    level = lambda x: 37.6 + 0.00774 * (x + 11.0)
    def lengthwise(section, x0, x1, slot, **more):
        """A strip along the road: its outline (y, height over the road)."""
        m.add(outward(loft([[(x, y, level(x) + h) for y, h in section] for x in (x0, x1)])), slot, **more)
    lengthwise([(-14.35, -1.4), (14.35, -1.4), (14.35, -0.12), (-14.35, -0.12)], SHELF + 0.05, -11.02, DARK)
    lengthwise([(-12.1, -0.3), (12.1, -0.3), (12.1, 0.0), (-12.1, 0.0)], -27.0, -11.02, "Asphalt", drift=False)
    for k in (-1, 1):
        lengthwise([(k * 10.8, -0.4), (k * 14.4, -0.4), (k * 14.4, 0.32), (k * 10.9, 0.32), (k * 10.8, 0.24)], -27.2, -11.02, PAVING)
        lengthwise([(k * 12.2, 0.2), (k * 14.5, 0.2), (k * 14.5, 1.0), (k * 14.4, 1.1), (k * 12.3, 1.1), (k * 12.2, 1.0)], -21.2, -11.02, STONE)
    torn_road(m, level, SHELF)

    # ---- the corner towers above the cornice
    for sy in (-1, 1):
        c = np.array([X0 - P + (W + P) / 2, sy * (Y + P - (W + P) / 2)])
        sq = lambda h: K.rect(2 * h, 2 * h, *c)
        m.add(joined(moulding(sq(4.3), [(-0.6, 34.2), (0.1, 34.2), (0.1, 35.1), (0.0, 35.25), (-0.3, 35.45), (-0.6, 35.5)], 2.2)), STONE, drift=False)
        hole = Arch(3.9, 1.35, 37.1, 40.2, 0.6)
        body = K.rect(7.8, 7.8, *c)
        ss = sides(body)
        m.add(carved(prism(K.offset(body, -0.12), 8.6, at=34.4), *[t.put(hollow(hole, -1.5, 1.0, sill=hole.sill - 0.2)) for t in ss]), DARK, drift=False)
        for k, t in enumerate(ss):
            far = lambda j, q: 1.35 if (j + q) % 2 else 0.8
            gaps = [hole.gap, lambda za, zb, k=k: (-1, far(int(round((za - 35.4) / 0.8)), k % 2)), lambda za, zb, k=k: (7.8 - far(int(round((za - 35.4) / 0.8)), 1 - k % 2), 9)]
            st = lay(0, 7.8, 35.4, 42.6, 0.8, gaps, 35.4, least=0.3)
            masonry(m, t, st, dressed, tones(st, rng, [(3.9, 37.0, 2.4, 1.2)]), 0.8, 35.4)
            ringed(m, t, hole, -1.3, 0.16, 9, key=0.45, longer=0.2, jambs=0.8, start=35.4)
            m.add(t.put(stone([(1.7, 36.7), (6.1, 36.7), (6.1, 37.1), (1.7, 37.1)], -1.3, 0.3, 0.06)), STONE, drift=False)
            for z in np.arange(37.35, 41.3, 0.42):               # louvres
                w = 1.32 if z < 40.2 else math.sqrt(max(0.05, 1.35 ** 2 - (z - 40.2) ** 2))
                m.add(t.put(box((2 * w, 0.62, 0.06)).put(rot(38), (3.9, 0.95, z))), GREEN)
            for j in range(9):
                z = 35.4 + 0.8 * j
                m.add(painted(quoin(t, ss[(k + 1) % 4], far(j, 1 - k % 2), far(j, (k + 1) % 2), z + 0.012, z + 0.788, 0.08), 0.8, 35.4), STONE, drift=False)
        m.add(joined(moulding(body, [(-0.5, 42.6), (0.22, 42.6), (0.22, 43.0), (0.5, 43.2), (0.95, 43.35), (0.95, 43.85), (1.15, 44.0), (1.2, 44.25), (-0.5, 44.5)], 2.0)), STONE, drift=False)
        for t in ss:
            for u in np.arange(0.65, 7.8, 1.3):
                m.add(t.put(prism([(0.2, 42.62), (-0.35, 42.66), (-0.5, 42.9), (-0.85, 43.05), (-0.85, 43.36), (0.2, 43.36)], 0.42, "x", u - 0.21)), STONE, drift=False)
        z, h = 44.3, 3.75
        for k in range(6):                                       # a stepped roof
            m.add(painted(block(sq(h), z, z + 0.78, 0.09), 0.8, 35.4), STONE if k % 2 else DIM, drift=False)
            z, h = z + 0.76, h - 0.52
        m.add(lathe([(0.85, 0), (0.95, 0.12), (0.7, 0.3), (0.5, 0.75), (0.62, 0.9), (0.62, 1.05), (0, 1.1)], 12).move(*c, z), GREEN)
        for k in range(6):
            a = math.pi * k / 3
            m.add(rod((c[0] + 0.5 * math.cos(a), c[1] + 0.5 * math.sin(a), z + 1.0), (c[0] + 0.5 * math.cos(a), c[1] + 0.5 * math.sin(a), z + 2.5), 0.06, 6), GREEN)
        m.add(lathe([(0, 1.1), (0.36, 1.15), (0.36, 2.35), (0, 2.4)], 10).move(*c, z), LAMP, angle=60)
        m.add(lathe([(0.72, 2.45), (0.75, 2.6), (0.45, 3.0), (0.16, 3.4), (0.1, 3.9), (0.2, 4.05), (0.05, 4.3), (0, 5.4)], 12).move(*c, z), GREEN)
    return m


# ================================================================================================ wreckage across an avenue
# Origin on the street in the middle of the avenue, front towards +X, the houses stand at y = -20 and +20.
CAR = {"PaintedMetal__1B1C1E": IRON, "Steel__E9D27A": "Steel", "Light__FFE6BC": "Steel", "Light__FF9A2E": "Steel", "Light__C81E12": "PaintedMetal__7E2F26", "Light__FFF0C8": "Steel"}
AMBER = "Light__FF7A2A"
DARKGLASS = "Steel__15181C"                                     # no light burns in a fallen house


def source(name):
    """A model that the other scripts have made."""
    return finished(os.path.join(OUT, "SM_%s.fbx" % name))


def mound(seed, crest, line, front=11.5, back=-13.0):
    """Rubble from house to house. crest: (y, height) along it; line: (y, x) where the crest runs."""
    (cy, cz), (ly, lx) = np.array(crest, float).T, np.array(line, float).T

    def height(X, Y):
        p = np.stack([X.ravel(), Y.ravel(), np.zeros(X.size)], 1)
        n = lambda f, k: noise3(p, f, seed + k)[:, 0].reshape(X.shape)
        top, ridge = np.interp(Y, cy, cz), np.interp(Y, ly, lx)
        toe = np.where(X > ridge, front + 2.4 * n(0.16, 1), back + 1.6 * n(0.16, 2))
        f = 1 - np.clip((X - ridge) / (toe - ridge), 0, 1.3) ** 1.2
        z = top * f * (1 + 0.20 * n(0.2, 3)) + np.clip(3 * f, 0, 1) * (0.9 * n(0.3, 4) + 0.55 * n(0.75, 5) + 0.3 * n(1.7, 6))
        end = np.clip((22.4 - np.abs(Y)) / 2.6, 0, 1)
        return z * end * (2 - end) - 0.5 * (1 - end)
    return Mound(height, back - 2.5, front + 3.0, -22.4, 22.4)


def litter(m, heap, n, kinds, size=(0.22, 1.25), x=(-14, 14), loose=0.10):
    """Lumps all over a mound, and a few that rolled down onto the street. kinds: slot -> (share, length, width, height)."""
    rng = m.rng
    px, py = rng.uniform(*x, 4 * n), rng.uniform(-21.6, 21.6, 4 * n)
    z = heap.at(px, py)
    ok = np.nonzero((z > 0.15) | (rng.random(4 * n) < loose) & (px > 0))[0][:n]
    px, py, z = px[ok], py[ok], np.maximum(z[ok], 0.0)
    names = list(kinds)
    share = np.array([kinds[k][0] for k in names], float)
    pick = rng.choice(len(names), len(ok), p=share / share.sum())
    s = size[0] * (size[1] / size[0]) ** (rng.random(len(ok)) ** 2.2)
    dims = np.array([kinds[k][1:] for k in names], float)[pick] * s[:, None] * rng.uniform(0.75, 1.3, (len(ok), 3))
    R = onto(heap.normal(px, py)) @ turned(len(ok), rng, 42)
    at = np.stack([px, py, z + 0.22 * dims[:, 2]], 1)
    fragments(at, dims, R, [names[k] for k in pick], rng).add(m, 30)


def broken_off(name, lo, hi, seed, bites=(), rough=2.0, slots=None):
    """A piece of a finished building between two corners, with ragged ends, its origin in the middle of the lower side.
    bites: (centre, radius) of holes in it. What nothing holds any more is left out."""
    p = source(name).within(ragged_box(lo, hi, seed, rough, 0.8))
    for i, (c, r) in enumerate(bites):
        p = p.within(ragged_ball(c, r, seed + 3 + i), inside=False)
    p = p.only(p.held())
    return p.put(None, (-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2])).recolour({"Glass": DARKGLASS, **(slots or {})})


def set_down(m, p, R, at, heap=None):
    """Puts a piece in its place, without what would be under the street or buried in the mound."""
    p = p.put(R, at)
    if p.v[:, 2].min() < -0.8:
        p = p.within(slab(-60, 60, -60, 60, -0.5, 60))
    if heap:
        seen = np.zeros(int(p.shell.max()) + 1, bool)
        seen[p.shell[(p.v[p.t][..., 2] > heap.at(p.v[p.t][..., 0], p.v[p.t][..., 1]) + 0.03).any(1)]] = True
        p = p.only(seen)
    p.only(p.held()).add(m)


def floor(m, w, l, R, at, t=0.34, torn=(1, 1, 1, 1), slot="Concrete", finish=None, every=0.42, long=(0.4, 1.8), ribs=0):
    """A piece of a concrete floor, w along x and l along y, with its bars. finish: what was laid on it. ribs: beams under it."""
    rng = m.rng
    c = [(-w / 2, -l / 2), (w / 2, -l / 2), (w / 2, l / 2), (-w / 2, l / 2)]
    c = [(x + rng.uniform(-0.06, 0.06) * w, y + rng.uniform(-0.06, 0.06) * l) for x, y in c]
    s, _ = broken_slab(c, torn, t, rng, 0.75, 0.55)
    m.add(s.put(R, at), slot, angle=12)
    b = bars(c, torn, t, rng, every, long, 0.034)
    if b:
        m.add(b.put(R, at), "Rust")
    if finish:
        c = [(x * 0.82 + rng.uniform(-0.05, 0.05) * w, y * 0.86) for x, y in c]
        s, _ = broken_slab(c, (1, 1, 1, 1), 0.07, rng, 0.8, 0.6)
        m.add(s.move(0, 0, 0.06).put(R, at), finish, angle=12)
    for i in range(ribs):
        y = (i + 0.5) / ribs * l - l / 2
        a, b = (-w / 2 + rng.uniform(0.2, 1.2), y, -t - 0.18), (w / 2 - rng.uniform(0.2, 1.2), y, -t - 0.18)
        m.add(girder([a, b], 0.3, 0.42, 0, torn=(0.3, 0.3), rng=rng, box_=True).put(R, at), slot)


def warning(m, x, y, turn=0.0, z=0.0):
    """A police barrier with an amber lamp at each end."""
    R = rot(0, 0, turn)
    source("Barrier").put(R, (x, y, z)).add(m)
    for k in (-0.95, 0.95):
        c = R @ (0, k, 1.02) + (x, y, z)
        m.add(cyl(0.05, 0.12, 6).move(*c), IRON)
        m.add(lathe([(0, 0.12), (0.14, 0.13), (0.14, 0.32), (0.08, 0.40), (0, 0.41)], 8).move(*c), AMBER, angle=60)


def spikes(m, heap, rows, slot="Rust"):
    """Steel beams that stand out of the rubble. rows: (x, y, heading, rise in degrees, length, height of the section, bend)."""
    rng = m.rng
    for x, y, turn, rise, L, h, bend in rows:
        t = np.linspace(-0.25, 1, 9)
        a, b = math.radians(turn), math.radians(rise)
        way, side = np.array([math.cos(a) * math.cos(b), math.sin(a) * math.cos(b), math.sin(b)]), np.array([-math.sin(a), math.cos(a), 0])
        k = np.clip(t - 0.35, 0, 1) ** 2
        p = np.array([x, y, float(heap.at(x, y))]) + way * (L * t)[:, None] + side * (bend * L * 0.5 * k)[:, None] - np.array([0, 0, 1]) * (abs(bend) * L * 0.55 * k)[:, None]
        m.add(girder(p, 0.55 * h, h, rng.uniform(-0.4, 0.4) + rng.uniform(-1.4, 1.4) * k, torn=(0.1, 0.6), rng=rng), slot, angle=40)


@edge((33, 46, 16.5), (120000, 300000))
def StreetEnd_1():
    """A brick house has come down across the avenue: two corners of it lean over the floors that fell between them."""
    m = Model("SM_StreetEnd_1", 81)
    rng = m.rng
    heap = mound(3, [(-22.4, 6.5), (-16, 5.6), (-9, 4.6), (-3, 5.4), (3, 6.4), (8, 5.0), (15, 5.2), (22.4, 6.4)], [(-22.4, -3), (-8, -5.5), (0, -4), (8, -6), (22.4, -3)])
    heap.piece().add(m, 60)
    litter(m, heap, 4200, {"BrickRed": (5, 1.2, 0.8, 0.6), "BrickBrown": (4, 1.2, 0.8, 0.6), "Concrete__8E8F8D": (3, 1.2, 1.0, 0.6), "Limestone__E3DACA": (0.5, 1.4, 0.7, 0.6),
                           "Wood": (2, 4.0, 0.35, 0.18), "Inside": (1.5, 1.6, 1.2, 0.25)}, x=(-9, 14))
    # Two corners of the house: one shows its front, the other its rooms.
    paint = {"Limestone__BFB6A4": "Limestone__E3DACA", "PaintedMetal__4A5A50": "PaintedMetal__2F4A5C"}
    a = broken_off("Tenement_C_Top", (7, -21, 14.5), (25, -6.5, 41), 5, [((7.5, -13, 28), (5, 6, 4.5)), ((24, -19, 16), (6, 5, 5))])
    set_down(m, a, rot(8, -15, 0) @ rot(0, 0, 108), (-2.5, -11.0, 0.2), heap)
    b = broken_off("Loft_A_Top", (-24, -19, 13), (-6, -7, 41), 9, [((-7, -14, 24), (5, 6, 5))], slots=paint)
    set_down(m, b, rot(-12, -11, 0) @ rot(0, 0, -103), (-3.5, 11.5, 0.6), heap)
    c = broken_off("Tenement_C_Top", (-24, -21, 19), (-9, -8, 37), 15, [((-10, -19, 21), (4, 5, 4))])
    set_down(m, c, rot(-10, -46, 0) @ rot(0, 0, 80), (-4.6, 0.2, 2.2), heap)
    # Floors that fell flat on one another.
    for i, (x, y, z, ax, ay, az) in enumerate(((1.5, 0.3, 3.4, 4, 12, 4), (0.4, 1.4, 4.7, 7, 17, -14), (-1.0, 0.0, 6.4, -4, 24, 9), (-2.4, 1.6, 8.0, 9, 19, -21))):
        floor(m, 9.0 - 0.7 * i, 8.6 - 0.4 * i, rot(ax, ay, az), (x, y, z), 0.3, slot="Concrete__8E8F8D", ribs=3)
    # Pieces of the fronts on the slope.
    f = broken_off("Tenement_C_Top", (-16, -20, 19), (-7, -14.6, 27.5), 31, rough=1.4)
    set_down(m, f, rot(6, -64, 14) @ rot(0, 0, 90), (8.4, -14.6, 1.6), heap)
    f = broken_off("Loft_A_Top", (8, -19, 17), (15.5, -15.6, 25), 33, rough=1.4, slots=paint)
    set_down(m, f, rot(-9, -52, -16) @ rot(0, 0, 90), (6.2, -5.4, 2.6), heap)
    f = broken_off("Tenement_C_Top", (18, -15, 22), (24, -7, 30), 35, rough=1.2)
    set_down(m, f, rot(-14, -66, -20), (6.5, 16.5, 1.2), heap)
    spikes(m, heap, ((-1, -3.5, 65, 48, 11, 0.7, 0.5), (0.5, 3.6, 25, 34, 9, 0.55, -0.7), (-3, 4.6, 110, 62, 10, 0.6, 0.6), (4, -7.5, -40, 26, 7.5, 0.5, 0.4), (-2, -1.0, 170, 70, 8, 0.45, -0.5)))
    # The water tank of the roof.
    p = source("Loft_A_Top")
    lo, hi = p.boxes()
    tank = p.only((lo > (6.5, 2.0, 28.0)).all(1) & (hi < (11.5, 7.0, 36)).all(1)).put(None, (-9.0, -4.5, -31.3))
    set_down(m, tank, rot(0, 0, 140) @ rot(0, 82, 0), (8.6, -1.2, 2.9), heap)
    bus = source("Bus").recolour(CAR)
    set_down(m, bus, rot(0, 0, 76) @ rot(94, 0, 0), (10.4, 9.4, 1.5), heap)
    crushed(source("Cab").recolour(CAR), rng).put(rot(4, 6, 200), (11.4, -8.6, 0.05)).add(m)
    crushed(source("Sedan").recolour({**CAR, "PaintedMetal__39424E": "PaintedMetal__7E2F26"}), rng, 0.8).put(rot(-6, 16, 118), (10.6, -16.4, 0.55)).add(m)
    source("Lamp").put(rot(8, 26, 160), (12.2, 1.2, 0.0)).add(m)
    source("TrafficLight").recolour({"Light__FF2415": IRON, "Light__2EE57A": IRON, "Light__FF7A2A": AMBER, "Steel__9DA3A0": "Steel", "PaintedMetal__E4E4DE": "PaintedMetal__DCDDD8",
                                     "PaintedMetal__E2A90F": "PaintedMetal__F2B705"}).put(rot(0, 0, -62) @ rot(82, 0, 0), (13.6, -11.6, 0.35)).add(m)
    for x, y, t in ((14.3, -13.5, 8), (14.9, -5.0, -6), (15.0, 3.0, 12), (14.2, 17.0, -9)):
        warning(m, x, y, t)
    return m


# ================================================================================================ run
def make(names):
    bpy.context.scene.unit_settings.scale_length = 0.01
    for name in names:
        t = time.time()
        m = EDGES[name][0]()
        path, tris = m.export(OUT)
        print("[edges %6.1fs] %-13s %6d triangles, %4d shells, %d open, %2d slots, %.1f MB, %.1f s" % (
            time.time() - T0, name, tris, m.shells, m.open, len(m.slots), os.path.getsize(path) / 1e6, time.time() - t), flush=True)


def check(names):
    """Imports the files as they are on disk and measures them."""
    print("\n%-16s %7s  %-26s %-17s %5s %5s %5s  %s" % ("file", "tris", "size, m", "low .. high", "open", "loose", "MB", "slots"))
    bad = 0
    for name in names:
        _, size, tris = EDGES[name]
        path = os.path.join(OUT, "SM_%s.fbx" % name)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.fbx(filepath=path)
        obs = list(bpy.data.objects)
        ob, me = obs[0], obs[0].data
        v = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", v)
        M = np.array(ob.matrix_world)
        v = v.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
        whole = all(len(p.vertices) == 3 for p in me.polygons)
        q = np.array([p.vertices[:] for p in me.polygons]) if whole else np.zeros((0, 3), int)
        e = np.concatenate([q[:, [0, 1]], q[:, [1, 2]], q[:, [2, 0]]]).astype(np.int64)
        fwd, back = np.sort(e[:, 0] * len(v) + e[:, 1]), np.sort(e[:, 1] * len(v) + e[:, 0])
        open_ = 0 if (fwd == back).all() else int((~np.isin(fwd, back)).sum())
        p = v[q]
        vol = np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])).sum() / 6
        ext = np.ptp(v, axis=0)
        slots = [s.name for s in me.materials]
        notes = []
        piece = piece_of(me, M)                                  # does everything stand on the ground, or on something that does?
        low, high = piece.boxes()
        loose = np.nonzero(~piece.held(low[:, 2] < 0.02, 0.10))[0]
        if len(loose):
            i = loose[np.argmax((high - low)[loose].max(1))]
            notes.append("IN THE AIR, the largest at %s" % np.round((low[i] + high[i]) / 2, 1))
        if len(obs) != 1 or not whole:
            notes.append("NOT ONE TRIANGULATED OBJECT")
        if vol <= 0 or open_:
            notes.append("NOT CLOSED OR TURNED INSIDE OUT")
        if len(set(p.material_index for p in me.polygons)) != len(slots):
            notes.append("EMPTY SLOTS")
        if len(me.uv_layers) != 1 or not np.isfinite(v).all():
            notes.append("UV")
        if size and (np.abs(ext - size) > 0.08 * np.array(size) + 0.1).any():
            notes.append("SIZE, expected %s" % (size,))
        if tris and not tris[0] <= len(q) <= tris[1]:
            notes.append("TRIANGLES, expected %s" % (tris,))
        if os.path.getsize(path) > 40e6:
            notes.append("TOO LARGE")
        bad += bool(notes)
        print("%-16s %7d  %7.2f x%7.2f x%7.2f %7.2f ..%7.2f %5d %5d %5.1f  %d: %s %s" % (
            "SM_" + name, len(q), *ext, v[:, 2].min(), v[:, 2].max(), open_, len(loose), os.path.getsize(path) / 1e6, len(slots), " ".join(slots),
            " ".join("<-- " + s for s in notes)))
    print("%d files, %d with remarks" % (len(names), bad), flush=True)


def main():
    names = ARGS[ARGS.index("--only") + 1].split(",") if "--only" in ARGS else list(EDGES)
    os.makedirs(OUT, exist_ok=True)
    if "--worker" in ARGS:
        make(names)
        return
    if "--check" not in ARGS:
        jobs = min(int(ARGS[ARGS.index("--jobs") + 1]) if "--jobs" in ARGS else 4, len(names))
        todo, running, failed = list(names), [], []
        while todo or running:
            while todo and len(running) < jobs:
                n = todo.pop(0)
                running.append((n, subprocess.Popen([bpy.app.binary_path, "-b", "--factory-startup", "--python-exit-code", "1", "-P", os.path.abspath(__file__), "--",
                                                     "--worker", "--only", n], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)))
            n, p = running.pop(0)
            lines = p.communicate()[0].splitlines()
            print("\n".join(lines if p.returncode else [q for q in lines if q.startswith("[edges")]), flush=True)
            if p.returncode:
                failed.append(n)
        if failed:
            sys.exit("failed: " + ", ".join(failed))
    check(names)
    print("done in %.0f s" % (time.time() - T0))


if __name__ == "__main__":
    main()
