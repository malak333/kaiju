"""Builds what closes the level at its edges: the stone anchorage of the bridge, wreckage across the northern avenues, and old
piers and a ferry for the river in the west.

Run:  blender -b --factory-startup -P make_city_edges.py [-- --only Anchorage,Pilings] [--jobs 4] [--check]

Writes Art/Generated/City/SM_<Name>.fbx, imports every file again into an empty scene, measures it and prints a table.
Everything is modelled in metres; the kits turn it into centimetres. Fronts face +X where a maker says nothing else, and origins are
where make_map.py wants them. Run the other make_city scripts first: the wreckage is made of their buildings, cars and broken pieces.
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
from city_props_kit import Model, Shell, Surface, ball, beam, box, catmull, cyl, lathe, loft, noise3, prism, rod, rot, slab, sweep, text, tube, unit  # noqa: E402
from city_edges_kit import (Arch, Mound, Side, bar, bars, block, board, brick, broken_slab, carved, crushed, dressed, finished, gathered,  # noqa: E402
                            girder, joined, lay, lump, moulding, onto, outward, painted, pebble, piece_of, plate, quoin, ragged_ball, ragged_box, rock, rugged,
                            scored, seen_from_above, shard, sheet, sides, solid, stone, strewn, together, turned)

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


def in_place(m, turn=0.0, at=(0, 0, 0)):
    """Turns a finished model about its upright axis and moves it, so that make_map.py finds origin and heading where it expects them."""
    R = rot(0, 0, turn)
    m.V = [v @ R.T + at for v in m.V]
    return m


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


BEHIND = 0.03                                                   # how far a wall keeps behind the stones that line its openings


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


def boulder(size, rng, rough=0.28):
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
        m.add(boulder(c * np.array([1.5, 1.1, 0.8]), rng).put(rot(*rng.uniform(-20, 20, 2), rng.uniform(0, 180)), (x, y, z + 0.28 * c)), STONE if i % 4 else DARK)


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
    # Every opening is a little wider than the stones that line it, or the two would flicker through one another.
    vault = wall[west].put(hollow(portal, -15.0, 1.5, BEHIND))
    cuts = [wall[i].put(hollow(a, -2.0, 1.5, BEHIND, a.sill - 0.3)) for i in long_ for a in bays]
    cuts += [wall[i].put(hollow(niche, -1.3, 1.5, BEHIND, niche.sill - 0.3)) for i in corner]
    # Between the towers a shelf on which the girders of the approach rested.
    core = carved(prism(K.offset(plan, -0.12), 36.4 + 6.5, at=-6.5), vault, slab(X0 - 2, SHELF, -13.6, 13.6, 34.3, 40), *cuts)

    def lining(c, n):
        inside = c[0] < X0 + 15.2 and abs(c[1]) < 7.05 and c[0] > X0 - 0.05 and c[2] < 24.65
        return "BrickBrown" if inside and abs(n[0]) < 0.5 and n[2] < 0.5 else DARK
    m.add(core, lining, drift=False)
    # Beyond the corner of the bridge's own block the body goes on until it meets it.
    m.add(slab(X1 - 0.5, 33.2, -17.9, 17.9, -6.5, 36.4), DARK, drift=False)

    # ---- the foot: rock-faced, with cut corner stones, a moulded top and a terrace
    m.add(carved(prism(K.offset(foot, -0.15), TOP - 0.1 + 6.5, at=-6.5), wall[west].put(hollow(portal, -15.0 - BEHIND, 1.5, 2 * BEHIND, portal.sill - BEHIND))), DARK, drift=False)
    high, low = 1.5, -4.5
    boat = Arch(31.0, 2.6, -4.4, 0.0, 0.9)
    for i, s in enumerate(base):
        if i == 6:
            continue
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
                m.add(c, WET if z + high < 0.2 else STONE, drift=False)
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
                m.add(s.put(stone([(u - w, z + 0.015), (u + w, z + 0.015), (u + w, z + 0.985), (u - w, z + 0.985)], -0.4, 0.62 if j % 2 else 0.55, 0.06)),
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
            m.add(quoin(a, c, la, lb, z + 0.012, z + 0.988, 0.07), DIM if rng.random() < 0.15 else STONE, drift=False)

    # ---- arches: ring stones, sills, and the brick that closes them, with windows
    number = 0
    for i in long_:
        for k, a in enumerate(bays):
            ringed(m, wall[i], a, -1.8, 0.22, 15, key=0.9)
            m.add(wall[i].put(stone([(a.u - 5.9, 13.75), (a.u + 5.9, 13.75), (a.u + 5.9, 14.4), (a.u - 5.9, 14.4)], -1.8, 0.45, 0.10)), STONE, drift=False)
            holes = [Arch(a.u + x, 0.72, 16.2, 19.0, 0.3) for x in (-2.3, 0.0, 2.3)] if k % 2 == i // 4 else [Arch(a.u + x, 1.05, 16.2, 19.6, 0.3) for x in (-1.9, 1.9)]
            eye = Arch(a.u, 1.0, 23.0, 23.9, 0.3)
            fill = carved(hollow(a, -2.1, -1.1, 0.3), *[hollow(h, -1.75, 0.0, 0.0, h.sill - BEHIND) for h in holes + [eye]])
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
            wreath.append(leaf.put(rot(0, 90 - math.degrees(t) + 40 * tip, 0), (14 + r * math.cos(t), -0.42, 28.65 + r * math.sin(t))))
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
        m.add(boulder(rng.uniform(0.25, 0.6) * np.array([1.0, 1.5, 0.8]), rng).put(rot(*rng.uniform(-25, 25, 3)), c), STONE if i % 3 else DARK)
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
    lengthwise([(-14.35, -1.4), (14.35, -1.4), (14.35, -0.12), (-14.35, -0.12)], SHELF + 0.05, -11.05, DARK)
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
        m.add(carved(prism(K.offset(body, -0.12), 8.6, at=34.4), *[t.put(hollow(hole, -1.5, 1.0, BEHIND, hole.sill - 0.2)) for t in ss]), DARK, drift=False)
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
                m.add(quoin(t, ss[(k + 1) % 4], far(j, 1 - k % 2), far(j, (k + 1) % 2), z + 0.012, z + 0.788, 0.08), STONE, drift=False)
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
# Origin on the street in the middle of the avenue, front towards +X. Behind the edge of the arena the walls of the houses stand at y = -27
# and +27, and the rubble runs up against both. The outer avenues have a house on one side only and stand 3 m nearer to the water: there
# the first wreck (in the west) and the second one (in the east) reach further to the house, and on the other side down to the river bed.
CAR = {"PaintedMetal__1B1C1E": IRON, "Steel__E9D27A": "Steel", "Light__FFE6BC": "Steel", "Light__FF9A2E": "Steel", "Light__C81E12": "PaintedMetal__7E2F26", "Light__FFF0C8": "Steel"}
AMBER = "Light__FF7A2A"
DARKGLASS = "Steel__15181C"                                     # no light burns in a fallen house
QUAY = 25.0                                                     # along the shore the quay ends this far from the origin of a wreck


def source(name):
    """A model that the other scripts have made."""
    return finished(os.path.join(OUT, "SM_%s.fbx" % name))


def mound(seed, crest, line, front=11.5, back=-13.0, deep=0.6, river=0):
    """Rubble from house to house. crest: (y, height) along it, from end to end; line: (y, x) where the crest runs. deep: how far down it reaches.
    river: at this end there is no house, and it has slid down over the quay into the water."""
    (cy, cz), (ly, lx) = np.array(crest, float).T, np.array(line, float).T

    def height(X, Y):
        p = np.stack([X.ravel(), Y.ravel(), np.zeros(X.size)], 1)
        n = lambda f, k: noise3(p, f, seed + k)[:, 0].reshape(X.shape)
        top, ridge = np.interp(Y, cy, cz), np.interp(Y, ly, lx)
        toe = np.where(X > ridge, front + 2.4 * n(0.16, 1), back + 1.6 * n(0.16, 2))
        f = 1 - np.clip((X - ridge) / (toe - ridge), 0, 1.3) ** 1.2
        z = np.where(f > 0, top * (1 + 0.20 * n(0.2, 3)), 12.0) * f + np.clip(3 * f, 0, 1) * (0.9 * n(0.3, 4) + 0.55 * n(0.75, 5) + 0.3 * n(1.7, 6))
        for way, far in ((-1, Y - cy[0]), (1, cy[-1] - Y)):
            end = np.clip(far / (9.0 if way == river else 2.6), 0, 1)
            z = z * (end if way == river else end * (2 - end)) - (deep - 0.1) * (1 - end)
        return z
    return Mound(height, back - 2.5, front + 3.0, cy[0], cy[-1], floor=-deep)


def chunks(m, heap, n, kinds, slots=None, river=0):
    """The larger pieces that make_city_low.py has made for the game, SM_Chunk_1 to 10, on the slopes of a mound where nothing else lies yet.
    river: only at this end of it, down to the water."""
    rng, top, done = np.random.default_rng(n), seen_from_above(m), []
    low, steep = (-2.3, 0.55) if river else (0.3, 0.75)
    for _ in range(200 * n):
        x, y = rng.uniform(heap.x[0], heap.x[-1]), river * rng.uniform(QUAY, 33) if river else rng.uniform(heap.y[0], heap.y[-1])
        px, py = x + np.array([0, 1.4, -1.4, 0, 0]), y + np.array([0, 0, 0, 1.4, -1.4])
        z, up = heap.at(px, py), heap.normal(np.array([x]), np.array([y]))
        balances = z[1:].mean() < z[0] - 0.4                     # on a peak
        if z.min() < low or up[0][2] < steep or balances or (top(px, py) > z + 0.4).any() or any(math.hypot(x - a, y - b) < 2.9 for a, b in done):
            continue
        k = kinds[len(done) % len(kinds)]
        lie = rot({3: 90, 9: 68}.get(k, 0), 0, 0)                # in their files the column stands, and a floor on its stump: these have fallen over
        p = source("Chunk_%d" % k).recolour(slots or {}).put(onto(up)[0] @ rot(*rng.uniform(-16, 16, 2), rng.uniform(0, 360)) @ lie)
        p.put(None, (x, y, z[0] + 0.18 * np.ptp(p.v @ up[0]))).add(m, 30)
        done.append((x, y))
        if len(done) == n:
            return


def litter(m, heap, kinds, river=0):
    """Rubble falls from above and stays where it finds a hold: on the mound, on floors and fronts that lie flat enough, and a little of it on
    the street. kinds: (slot, shape, pieces per square metre, smallest and largest length). river: at this end it lies thick down to the water."""
    rng, top = np.random.default_rng(len(kinds)), seen_from_above(m)          # dice of its own: a change here leaves the rest of the wreck alone
    foot = np.where(heap.y * river > QUAY, -2.3, 0)              # under water, or on the street
    toe, back = (np.array([f(np.where(row > z, heap.x, -99 * way)) for row, z in zip(heap.z.T, foot)]) for f, way in ((np.max, 1), (np.min, -1)))
    for k, (slot, shape, much, low, high) in enumerate(kinds):
        n = int(2 * much * np.ptp(heap.x) * np.ptp(heap.y))
        x, y = rng.uniform(heap.x[0], heap.x[-1], n), rng.uniform(heap.y[0], heap.y[-1], n)
        s = low * (high / low) ** (rng.random(n) ** 2.2)
        drift = 0.5 + 0.8 * noise3(np.stack([x, y, 0 * x], 1), 0.3, 3 + k)[:, 0]          # each kind lies in drifts of its own
        out = x - np.interp(y, heap.y, toe)
        wet = y * river > QUAY
        drift *= np.exp(-np.clip(out, 0, 9) / 1.1) * np.where(np.abs(out) < 1.2, 1.6, 1.0) * np.where(x < 0.55 * np.interp(y, heap.y, back), 0.4, 1.0)   # few at the back, nobody gets there
        drift *= np.where(wet, 2.0, 1.0)
        ok = rng.random(n) < drift
        x, y, s, wet = x[ok], y[ok], s[ok], wet[ok]
        ground = heap.at(x, y)
        start = np.where(rng.random(len(x)) < 0.4, np.maximum(ground, 0) + 1.4, 99)         # some of it rolled in under what hangs over the slope
        d = np.maximum(0.12, 0.4 * s)
        z, a, b, c, e = (top(x + i * d, y + j * d, start) for i, j in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)))
        street = (np.abs(z - ground) < 0.05) & (z < 0.02) & (x > 0) & (y * river < 21.6)
        z, a, b, c, e = (np.where(street & (q < 0.02), 0.0, q) for q in (z, a, b, c, e))
        steep = np.where(z > ground + 0.3, 0.35, np.where(wet, 1.6, 0.9))         # what lies on the mound sinks in, on anything else it would slide
        flat = np.abs(np.stack([a, b, c, e]) - z).max(0) < steep * d + 0.05
        ok = np.nonzero(flat & (street | (z > 0.02) | wet & (z > -2.4)))[0]
        normal = unit(np.stack([a - b, c - e, 2 * d], 1))
        forms = [shape(rng, slot) for _ in range(9)]
        which = rng.integers(0, len(forms), len(ok))
        for i, p in enumerate(forms):
            q = ok[which == i]
            if len(q):
                thick = np.ptp(p.v[:, 2])
                R = onto(normal[q]) @ turned(len(q), rng, 12 + 60 * thick)
                strewn(p, np.stack([x[q], y[q], z[q] + 0.28 * thick * s[q]], 1), R, s[q], rng).add(m, 25)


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


def stand(m, heap, p, x, y, turn, base=2.8, track=1.5):
    """Puts a car with its four wheels on whatever lies there already, leaning as the ground does."""
    R = rot(0, 0, turn)
    g = np.array([(i * base / 2, j * track / 2, 0) for i in (-1, 1) for j in (-1, 1)]) @ R.T + (x, y, 0)
    low = np.maximum(heap.at(g[:, 0], g[:, 1]), 0)
    z = np.maximum(seen_from_above(m)(g[:, 0], g[:, 1], low + 1.5), low)
    a, b, c = np.linalg.lstsq(np.column_stack([g[:, :2] - (x, y), np.ones(4)]), z, rcond=None)[0]
    over = (g[:, :2] - (x, y)) @ (a, b) + c - z
    p.put(onto(unit(np.array([[-a, -b, 1.0]])))[0] @ R, (x, y, c - over.max() - 0.05)).add(m)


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


def at_the_edge(m):
    """make_map.py puts the origin of a wreck 15 m behind the edge of the arena, and nothing may stand in front of that."""
    return in_place(m, at=(15.0 - max(v[:, 0].max() for v in m.V), 0, 0))


@edge((33.5, 65, 19.5), (120000, 300000))
def StreetEnd_1():
    """A brick house has come down across the avenue: two corners of it lean over the floors that fell between them."""
    m = Model("SM_StreetEnd_1", 81)
    rng = m.rng
    heap = mound(3, [(-34, 6.0), (-26, 5.6), (-21, 6.3), (-16, 5.6), (-9, 4.6), (-3, 5.4), (3, 6.4), (8, 5.0), (15, 5.2), (21, 6.6), (27, 9.6), (31, 9.6)],
                 [(-28, -4), (-22, -3), (-8, -5.5), (0, -4), (8, -6), (22, -3), (28, -4)], deep=4.2, river=-1)
    heap.piece().add(m, 60)
    # Two corners of the house: one shows its front, the other its rooms.
    paint = {"Limestone__BFB6A4": "Limestone__E3DACA", "PaintedMetal__4A5A50": "PaintedMetal__2F4A5C"}
    a = broken_off("Tenement_C_Top", (7, -21, 14.5), (25, -6.5, 41), 5, [((7.5, -13, 28), (5, 6, 4.5)), ((24, -19, 16), (6, 5, 5)), ((6.6, -6.8, 29.8), (3.2, 2.8, 3.4))])
    set_down(m, a, rot(8, -15, 0) @ rot(0, 0, 108), (-2.0, -9.8, 0.2), heap)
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
    # The water tank of the roof, without the beams it stood on: the boards of its bottom show, and one of them has broken out.
    p = source("Loft_A_Top")
    lo, hi = p.boxes()
    tank = p.only((lo > (6.5, 2.0, 28.0)).all(1) & (hi < (11.5, 7.0, 36)).all(1) & (hi[:, 2] > 28.45)).put(None, (-9.0, -4.5, -31.3))
    end = Model("end", 1)
    end.add(cyl(2.0, 0.02, 24).move(0, 0, -2.91), DARKGLASS)
    end.add(lathe([(1.98, -2.88), (1.98, -3.07), (2.1, -3.07), (2.1, -2.88)], 24, closed=True), "Wood")
    for i in (0, 1, 2, 3, 5, 6, 7, 8):
        y = np.array([0.01, 0.43]) + 0.44 * i - 1.98
        x = np.sqrt(1.985 ** 2 - y ** 2)
        end.add(prism([(-x[0], y[0]), (x[0], y[0]), (x[1], y[1]), (-x[1], y[1])], 0.07, at=-2.97 - 0.01 * (i % 2)).bake(along=True), "Wood")
    set_down(m, together([tank, gathered(end)]), rot(0, 0, 140) @ rot(0, 82, 0), (8.6, -1.2, 2.9), heap)
    # The bus was thrown on its roof edge and leans on the slope with its windows up.
    bus = crushed(source("Bus").recolour(CAR), rng, 0.22, 1.7, 0.13)
    set_down(m, bus, rot(0, 0, 76) @ rot(118, 0, 0), (9.9, 9.4, 2.55), heap)
    stand(m, heap, crushed(source("Cab").recolour(CAR), rng), 11.4, -8.6, 200)
    stand(m, heap, crushed(source("Sedan").recolour({**CAR, "PaintedMetal__39424E": "PaintedMetal__7E2F26"}), rng, 0.8), 10.6, -16.4, 118)
    source("Lamp").put(rot(8, 26, 160), (12.2, 1.2, 0.0)).add(m)
    source("TrafficLight").recolour({"Light__FF2415": IRON, "Light__2EE57A": IRON, "Light__FF7A2A": AMBER, "Steel__9DA3A0": "Steel", "PaintedMetal__E4E4DE": "PaintedMetal__DCDDD8",
                                     "PaintedMetal__E2A90F": "PaintedMetal__F2B705"}).put(rot(0, 0, -62) @ rot(82, 0, 0), (13.6, -11.6, 0.35)).add(m)
    # The back, and the ends: a floor that leans on the house, a piece of the front under it, and on the other side what slid down to the water.
    floor(m, 8.4, 8.4, rot(57, 5, 8), (-2.4, 24.3, 9.6), 0.3, slot="Concrete__8E8F8D", ribs=3)
    f = broken_off("Loft_A_Top", (-6, -19, 8), (3.5, -14.8, 17.5), 37, rough=1.4, slots=paint)
    set_down(m, f, rot(7, -55, 11) @ rot(0, 0, 90), (6.9, 23.0, 3.7), heap)
    floor(m, 6.8, 6.0, rot(-13, 25, -17), (3.6, -22.6, 4.3), 0.3, slot="Concrete__8E8F8D", finish="Wood", ribs=2)
    spikes(m, heap, ((1.0, -24.5, -35, 44, 8.5, 0.55, 0.5), (3.5, 19.6, 25, 33, 7.5, 0.5, -0.5)))
    for x, y, t in ((14.0, -22.0, -10), (14.3, -13.5, 8), (14.9, -5.0, -6), (15.0, 3.0, 12), (14.2, 17.0, -9), (14.6, 24.5, 7)):
        warning(m, x, y, t)
    chunks(m, heap, 34, (2, 5, 7, 8, 3, 2, 10, 5, 7, 1, 2, 4, 5, 9))
    chunks(m, heap, 9, (5, 8, 2, 1, 3, 2, 9, 5, 2), river=-1)
    litter(m, heap, [("BrickRed", rock, 0.14, 0.7, 1.7), ("BrickBrown", rock, 0.11, 0.7, 1.6), ("Concrete__8E8F8D", rock, 0.11, 0.7, 1.7), ("Limestone__E3DACA", rock, 0.03, 0.5, 1.1),
                     ("BrickRed", lump, 0.5, 0.3, 0.75), ("BrickBrown", lump, 0.4, 0.3, 0.75), ("Concrete__8E8F8D", lump, 0.4, 0.3, 0.8),
                     ("Inside", plate, 0.3, 0.4, 1.5), ("Wood", board, 0.22, 1.0, 4.2), ("Rust", bar, 0.10, 1.5, 4.0),
                     ("BrickRed", brick, 1.9, 0.2, 0.3), ("BrickBrown", brick, 1.4, 0.2, 0.3), ("Inside", pebble, 1.6, 0.12, 0.42), ("Concrete__8E8F8D", pebble, 0.8, 0.15, 0.45)], river=-1)
    return at_the_edge(m)


def heaved(m, heap, spots, rng):
    """Plates of the roadway that the blow has pushed up. spots: (x, y, width, length, tilt away from the wreck, heading)."""
    for x, y, w, l, tilt, turn in spots:
        R, at = rot(rng.uniform(-6, 6), 0, turn) @ rot(0, tilt, 0), (x, y, max(0.0, float(heap.at(x, y))) + 0.42 * w * math.sin(math.radians(abs(tilt))))
        c = [(-w / 2 * rng.uniform(0.8, 1.1), -l / 2), (w / 2, -l / 2 * rng.uniform(0.7, 1.1)), (w / 2 * rng.uniform(0.8, 1.1), l / 2), (-w / 2, l / 2 * rng.uniform(0.7, 1.1))]
        s, _ = broken_slab(c, (1, 1, 1, 1), 0.5, rng, 0.8, 0.35)
        m.add(s.put(R, at), lambda q, n, up=R[:, 2]: "Asphalt" if n @ up > 0.9 else "Concrete__8E8F8D", angle=12)


def police(m, x, y, turn):
    """A police car with its lights on: the sedan in two colours, and a bar of lamps on its roof."""
    R, at = rot(0, 0, turn), np.array([x, y, 0.0])
    car = source("Sedan").recolour({**CAR, "Light__FFE6BC": LAMP, "Light__C81E12": RED, "PaintedMetal__39424E": "PaintedMetal__DCDDD8"})
    car = scored(car, x=(-1.15, 0.95), z=(0.95,))
    p = car.v[car.t].mean(1)
    body = np.bincount(car.shell[car.slot == "PaintedMetal__DCDDD8"]).argmax()
    skin = Surface(Shell(car.v, car.t[car.shell == body]))
    car.slot[(car.slot == "PaintedMetal__DCDDD8") & (np.abs(p[:, 0] + 0.1) < 1.05) & (p[:, 2] < 0.95)] = "PaintedMetal__274B73"
    for side in ("y+", "y-"):
        m.add(skin.letters(side, "POLICE", 0.21, (-0.1, 0.58)).put(R, at), "PaintedMetal__DCDDD8", angle=20)
    car.put(R, at).add(m)
    top = car.v[:, 2].max()
    m.add(slab(-0.32, 0.02, -0.62, 0.62, top - 0.05, top + 0.05, 0.02).put(R, at), IRON)
    for k, slot in ((-1, RED), (1, "Light__3A78FF")):
        m.add(slab(-0.28, -0.02, *sorted((k * 0.06, k * 0.60)), top + 0.04, top + 0.17, 0.03).put(R, at), slot)


def steel_frame(m, x, y, z, warp, slot, drop=0.2, floors=0.75):
    """Columns and beams between the crossings of three rows of distances, each moved by `warp`; some are gone, some of the floors still hang on."""
    rng = m.rng
    X, Y, Z = np.meshgrid(x, y, z, indexing="ij")
    P = warp(np.stack([X.ravel(), Y.ravel(), Z.ravel()], 1)).reshape(len(x), len(y), len(z), 3)

    def bar(a, b, w, h, sag):
        t = np.linspace(-0.03, 1.03, 6)
        p = a + (b - a) * t[:, None] + rng.normal(0, 1, 3) * sag * np.sin(math.pi * np.clip(t, 0, 1))[:, None]
        m.add(girder(p, w, h, np.linspace(0, rng.normal(0, 0.25), 6), torn=(0.15, 0.15), rng=rng), slot, angle=40)
    for i, j, k in np.ndindex(len(x), len(y), len(z)):
        a = P[i, j, k]
        high = k / (len(z) - 1)
        if k + 1 < len(z) and (k == 0 or rng.random() > drop * high):
            bar(a, P[i, j, k + 1], 0.44, 0.46, 0.18)
        if k and i + 1 < len(x) and rng.random() > drop:
            bar(a, P[i + 1, j, k], 0.26, 0.56, 0.22)
        if k and j + 1 < len(y) and rng.random() > drop:
            bar(a, P[i, j + 1, k], 0.30, 0.68, 0.25)
        elif k and j + 1 < len(y) and rng.random() < 0.7:       # torn in the middle and hanging
            d = P[i, j + 1, k] - a
            t = np.linspace(-0.03, 0.62, 6)
            bend = np.clip(t - 0.15, 0, 1) ** 1.6
            m.add(girder(a + d * (t - 0.25 * bend)[:, None] - np.array([0, 0, 1]) * (4.2 * bend)[:, None], 0.30, 0.68, rng.uniform(-1, 1) * bend, torn=(0, 0.6), rng=rng), slot, angle=40)
        if k and i + 1 < len(x) and j + 1 < len(y) and rng.random() < floors:
            c = [P[i, j, k], P[i + 1, j, k], P[i + 1, j + 1, k], P[i, j + 1, k]]
            ex, ey = unit(c[1] - c[0] + c[2] - c[3]), c[3] - c[0] + c[2] - c[1]
            n = unit(np.cross(ex, ey))
            R = np.stack([ex, np.cross(n, ex), n], 1)
            w, l = np.linalg.norm(c[1] - c[0]), np.linalg.norm(c[3] - c[0])
            floor(m, 1.08 * w, 1.06 * l, R, np.mean(c, 0) + n * 0.55, 0.26, slot="Concrete__8E8F8D", every=0.5, long=(0.4, 2.0))


def lift_shaft(m, R, at, w=7.8, d=5.4, high=15.5, storey=3.6):
    """The core of a tower that still stands: thick walls round two shafts, doors to them on every floor, and stumps of the floors."""
    rng = m.rng
    p = solid(slab(-d / 2, d / 2, -w / 2, w / 2, -3.0, high), "Concrete")
    for k in (-1, 1):
        p = p.within(slab(-d / 2 + 0.35, d / 2 - 0.35, *sorted((0.15 * k, k * (w / 2 - 0.35))), -4.0, high + 1), "Concrete__8C8880", inside=False)
        for z in np.arange(0, high, storey):
            p = p.within(slab(d / 2 - 1, d / 2 + 1, k * w / 4 - 0.75, k * w / 4 + 0.75, z + 0.02, z + 2.3), "Concrete__8E8F8D", inside=False)
    p = p.within(ragged_box((-d, -w, -5), (d, w, high - 0.6), 3, 1.1, 0.6)).within(ragged_ball((d / 2, w / 2, high), (3.4, 3.6, 4.2), 5, 0.8, 0.6), inside=False)
    p = p.within(ragged_ball((d / 2, -w / 2, 0.42 * high), (1.7, 1.6, 2.1), 8, 0.6, 0.5), inside=False)
    p.only(p.held()).put(R, at).add(m, 30)
    for k, z in enumerate(np.arange(0, high - 2, storey)):
        out = (rng.uniform(1.6, 3.2), rng.uniform(0.8, 2.2), rng.uniform(1.0, 2.6))
        lean = rot(rng.uniform(-4, 4), rng.uniform(3, 11), 0)
        floor(m, out[0] + 1.0, w + out[1] + out[2], R @ lean, R @ ((d + out[0]) / 2 - 0.3, (out[2] - out[1]) / 2, z) + at, 0.28, slot="Concrete__8E8F8D", every=0.42, long=(0.3, 1.5))


@edge((32.5, 65, 20.9), (120000, 300000))
def StreetEnd_2():
    """An office tower has folded up over the avenue: its steel frame leans over the street with the floors sliding off it."""
    m = Model("SM_StreetEnd_2", 82)
    rng = m.rng
    heap = mound(7, [(-31, 9.4), (-27, 9.4), (-21, 6.6), (-14, 5.6), (-6, 4.8), (3, 6.4), (9, 5.2), (16, 7.4), (21, 8.2), (26, 6.0), (34, 6.0)],
                 [(-28, -4), (-22, -3), (-8, -5), (4, -4.5), (12, -5), (22, -3), (28, -4)], deep=4.2, river=1)
    heap.piece().add(m, 60)

    def folded(p):
        x, y, z = p.T
        s = np.clip((y + 9) / 22, 0, 1)
        s = s * s * (3 - 2 * s)
        q = np.stack([x + (0.10 + 0.16 * s) * z, y - (0.22 + 0.16 * s) * z, z * (0.48 + 0.43 * s) + 0.10 * x], 1)
        return q + noise3(p, 0.21, 3) * (0.25 + 0.055 * z)[:, None]
    steel_frame(m, [-9.5, -4.5, 0.5], [-7.0, -1.5, 4.0, 9.5, 15.0], [-0.4, 4.0, 8.2, 12.4, 16.4], folded, "PaintedMetal__6E2C22")
    lift_shaft(m, rot(5, -7, -9), np.array([-9.6, -1.2, 1.4]))
    # Two of the floors stand on edge behind the frame: without them one would see the street go on.
    floor(m, 13.0, 10.6, rot(5, -73, 4), (-9.4, 6.6, 7.9), 0.34, slot="Concrete", every=0.4, long=(0.5, 2.2), ribs=4)
    floor(m, 8.5, 6.8, rot(-9, -61, -11), (-7.2, 11.6, 6.4), 0.34, slot="Concrete__8E8F8D", every=0.4, long=(0.5, 2.2), ribs=3)
    # A corner of its concrete front, and the glass of another side that came down in one piece.
    a = broken_off("Slab_A_Top", (-31.6, -18.6, 60), (-14, -6.6, 75), 5, [((-14, -14, 74), (5, 6, 5))])
    set_down(m, a, rot(-11, -21, 0) @ rot(0, 0, 100), (-2.5, -13.2, 0.8), heap)
    b = broken_off("Glass_A_Top", (4.5, -24.2, 120), (22.5, -13, 137), 9, [((5, -23, 124), (5, 4, 6)), ((22, -23, 136), (5, 5, 4))])
    set_down(m, b, rot(-8, -57, -12) @ rot(0, 0, 90), (6.0, 10.2, 0.4), heap)
    spikes(m, heap, ((5.5, -5.0, 30, 30, 9, 0.6, 0.5), (4, 1.5, -20, 22, 8, 0.5, -0.5), (-3, -3.5, 75, 58, 11, 0.7, 0.5), (3.5, -16.5, -30, 38, 7.5, 0.5, 0.6), (1.5, 18.0, 40, 50, 9, 0.6, -0.6)))
    truck = source("Truck").recolour({**CAR, "PaintedMetal__D9D4C6": "PaintedMetal__D9D5C6", "PaintedMetal__3B6B7A": "PaintedMetal__274B73"})
    bent = crushed(truck, rng, 0.12, 1.9, 0.18)
    k = np.clip((1.45 - bent.v @ (0, 1, 0)) / 0.8, 0, 1)         # the side it lies on has stayed flat
    bent.v[:, 1] += (1 - k) * (np.clip(bent.v[:, 1], None, 1.27) - bent.v[:, 1])
    set_down(m, bent, rot(0, 0, -64) @ rot(-91.5, 0, 0), (11.8, -4.4, 1.32), heap)
    box_ = source("Container").recolour({"Corrugated": "Corrugated__2F5878", "PaintedMetal__1B1C1E": IRON, "PaintedMetal__C9C6BC": "PaintedMetal__D9D5C6"})
    box_ = crushed(box_, rng, 0.45, 1.2, 0.14)
    set_down(m, box_, rot(9, -11, 24), (9.6, -15.6, 1.3), heap)
    stand(m, heap, crushed(source("Cab").recolour(CAR), rng, 0.8, 0.6), 13.2, 13.6, -28)
    source("Lamp").put(rot(0, 0, 0) @ rot(28, 0, 0) @ rot(0, 0, 150), (14.6, 2.6, 0.0)).add(m)
    # The back and the ends, as in the first wreck.
    floor(m, 7.8, 8.2, rot(-56, -4, -7), (-2.2, -24.3, 9.4), 0.34, every=0.4, long=(0.5, 2.2), ribs=3)
    floor(m, 7.0, 6.2, rot(9, 27, 15), (4.4, 22.8, 4.9), 0.34, slot="Concrete__8E8F8D", every=0.4, long=(0.5, 2.0), ribs=2)
    f = broken_off("Glass_A_Top", (-15, -24.2, 100), (-6, -20.4, 109), 19, rough=1.2)
    set_down(m, f, rot(-9, -57, 13) @ rot(0, 0, 90), (6.4, -22.6, 2.8), heap)
    spikes(m, heap, ((1.5, 25.0, 30, 42, 8, 0.55, -0.5),))
    for x, y, t in ((15.6, -23.0, 9), (15.6, -14.0, -8), (16.2, -7.0, 6), (16.4, 5.6, -5), (16.0, 17.0, 10), (15.4, 24.0, -7)):
        warning(m, x, y, t)
    chunks(m, heap, 30, (1, 6, 3, 9, 4, 1, 6, 3))
    chunks(m, heap, 9, (6, 1, 3, 9, 6, 4, 1, 6, 3), river=1)
    litter(m, heap, [("Concrete", rock, 0.18, 0.7, 1.9), ("Concrete__8E8F8D", rock, 0.15, 0.7, 1.9), ("Concrete", lump, 0.6, 0.3, 0.8), ("Concrete__8E8F8D", lump, 0.5, 0.3, 0.8),
                     ("Inside", plate, 0.4, 0.4, 1.7), ("Steel", sheet, 0.14, 0.8, 2.6), (DARKGLASS, shard, 0.35, 0.3, 1.3), ("Rust", bar, 0.28, 1.2, 4.5),
                     ("Inside", pebble, 2.4, 0.12, 0.45), ("Concrete__8E8F8D", pebble, 1.8, 0.12, 0.45)], river=1)
    return at_the_edge(m)


def copper_crown(rng):
    """The top of Spire_B, 45 m long, as it lies in the street: hollow, with its steel inside, holes torn into it, and its back broken.
    Still upright, with z = 200 m of the tower at the origin."""
    plan = K.cham(18.6, 21.6, 4.0)
    skin = [(-0.7, 209.7), (-1.3, 211.8), (-3.0, 218.2), (-4.4, 224.8), (-5.5, 231.6), (-6.0, 235.0)]      # how far the roof draws in, and where
    ring = lambda o, z: np.column_stack([K.offset(plan, o), np.full(len(plan), z)])
    space = outward(loft([ring(-1.9, 190.0), ring(-1.9, 208.9)] + [ring(o - 0.6, z) for o, z in skin]))
    p = source("Spire_B_Top").within(ragged_box((-25, -25, 200), (25, 25, 247), 7, 1.6, 0.9)).within(space, inside=False)
    holes = [((1.5, -7.6, 222.0), (4.6, 3.6, 4.8)), ((9.0, -5.0, 206.5), (3.4, 4.0, 4.4)), ((-9.5, -6, 203), (4, 5, 4)), ((3.6, -2.6, 229.5), (2.6, 2.6, 2.6))]
    for i, (c, r) in enumerate(holes):
        p = p.within(ragged_ball(c, r, 40 + i, 1.1, 0.6), inside=False)
    p = p.only(p.held())
    p.recolour({"Light__F0B060": DARKGLASS})

    bones = Model("bones", 1)
    levels = [(-2.3, 200.8), (-2.3, 209.0)] + [(o - 0.95, z) for o, z in skin[1:]]
    rows = [ring(o, z) for o, z in levels]
    for i in range(len(plan)):
        j = (i + 1) % len(plan)
        n = max(1, int(round(np.linalg.norm(rows[0][j] - rows[0][i]) / 2.3)))
        for q in np.arange(n) / n:
            for a, b in zip(rows, rows[1:]):
                bones.add(beam(a[i] + (a[j] - a[i]) * q, b[i] + (b[j] - b[i]) * q, 0.26 if q == 0 else 0.18, 0.34 if q == 0 else 0.22), "Rust")
    for a, b in zip(rows, rows[1:]):
        for f in (0.0, 0.5):
            r = a + (b - a) * f
            for i in range(len(r)):
                bones.add(beam(r[i], r[(i + 1) % len(r)], 0.16, 0.26), "Rust")
    for z, o in ((201.6, -2.0), (205.3, -2.0), (209.0, -2.0), (218.4, -3.7)):
        bones.add(prism(K.offset(plan, o), 0.3, at=z), "Concrete__8E8F8D")
    for (c, r), k in zip(holes, (9, 6, 5, 5)):                   # sheets of copper bent open round the holes
        c, r = np.array(c), np.array(r)
        away = np.array([c[0], c[1], 0]) / math.hypot(c[0], c[1])
        side = np.array([-away[1], away[0], 0])
        for i in range(k):
            t = 2 * math.pi * (i + rng.uniform(-0.3, 0.3)) / k
            out_ = side * math.cos(t) + np.array([0, 0, 1]) * math.sin(t)
            z = c[2] + r[2] * 0.95 * math.sin(t)
            o = np.interp(z, [q for _, q in skin], [q for q, _ in skin])
            foot = K.offset(plan, o)
            d = max((foot[j] @ away[:2]) for j in range(len(foot)))
            at = away * (d - 0.25) + out_ * r[2] * 1.0 * (1, 1, 0) + (0, 0, z)
            L, w = rng.uniform(1.2, 2.6), rng.uniform(0.7, 1.6)
            path = [at + out_ * 0.7, at + away * 0.1, at + away * 0.45 * L - out_ * 0.25 * L, at + away * 0.9 * L - out_ * rng.uniform(-0.2, 0.3) * L]
            bones.add(sweep(np.array(path), [(-w / 2, -0.035), (w / 2, -0.035), (w / 2, 0.035), (-w / 2, 0.035)], scale=[1, 1, 0.85, rng.uniform(0.3, 0.7)], up=tuple(away * 0.9 + 0.01)), "PaintedMetal__8FA99C", angle=20)
    p = scored(together([p, gathered(bones)]), z=np.arange(201.5, 246, 1.9))
    p.v = p.v + 0.17 * noise3(p.v, 0.35, 5) + 0.07 * noise3(p.v, 0.95, 6)                   # no sheet of it is flat any more
    t = np.clip((p.v[:, 2] - 218.2) / 6.6, 0, 1) * math.radians(9)  # the broken back
    d = p.v - (0, 0, 221.5)
    axis = np.array([0.88, 0.47, 0.0])                           # lies level when the crown lies down
    turn = d * np.cos(t)[:, None] + np.cross(axis, d) * np.sin(t)[:, None] + axis * (d @ axis)[:, None] * (1 - np.cos(t))[:, None]
    p.v = np.where(t[:, None] > 0, turn, d) + (0, 0, 21.5)
    return p


@edge((34.5, 58, 17.5), (100000, 300000))
def StreetEnd_3():
    """The copper crown of a skyscraper lies across the avenue, dented, torn open, and with its back broken."""
    m = Model("SM_StreetEnd_3", 83)
    rng = m.rng
    heap = mound(11, [(-29, 8.6), (-22, 7.4), (-15, 7.0), (-6, 5.6), (3, 4.8), (10, 6.0), (17, 8.4), (22, 9.4), (29, 10.6)], [(-22, -4), (-6, -3), (8, -4), (17, -6), (22, -6)], front=12.0)
    heap.piece().add(m, 60)
    set_down(m, copper_crown(rng), rot(0, 0, -21) @ rot(-93.5, 0, 0) @ rot(0, 0, 28), (-6.0, -18.6, 4.2), heap)
    heaved(m, heap, [(10.2, -15.0, 4.6, 5.4, 24, 8), (11.6, -8.8, 4.2, 5.0, 17, -12), (11.4, -3.0, 4.4, 4.6, 27, 5), (13.4, 1.8, 3.6, 4.4, 15, -20), (12.4, 7.0, 4.0, 4.4, 21, 14),
                     (13.6, 12.4, 3.4, 4.6, 13, -6), (9.4, -19.6, 3.6, 3.6, 19, 20)], rng)
    spikes(m, heap, ((6.5, 14.5, 60, 42, 7, 0.45, 0.6), (-2, 16, 100, 55, 8, 0.6, -0.4), (6.0, -17.5, 10, 40, 7.0, 0.55, 0.5), (7.6, -5.5, 35, 24, 6.0, 0.4, 0.5)))
    stand(m, heap, crushed(source("Cab").recolour(CAR), rng, 0.8, 0.65), 10.2, 10.0, 38)
    stand(m, heap, crushed(source("Van").recolour({**CAR, "PaintedMetal__2F5D50": "PaintedMetal__C9C6BC", "Wood__C9A24A": "Wood"}), rng, 0.35, 1.3), 12.2, -12.6, 150, 3.4, 1.7)
    source("Lamp").put(rot(0, 0, 10) @ rot(-31, 0, 0) @ rot(0, 0, -70), (15.2, -4.6, 0.0)).add(m)
    police(m, 15.6, 9.2, 118)
    # The back, and against the houses a floor on one side and on the other a piece of the brick shaft that carried the crown.
    floor(m, 7.2, 7.0, rot(-52, 7, 11), (1.6, -24.6, 7.6), 0.32, slot="Concrete__8E8F8D", ribs=2)
    f = broken_off("Spire_B_Top", (-6.5, -17.6, 141), (4.0, -13.0, 152.5), 51, rough=1.5)
    set_down(m, f, rot(-6, -50, -9) @ rot(0, 0, 90), (4.8, 22.0, 4.4), heap)
    for x, y, t in ((15.0, -22.6, -9), (15.8, -15.0, 6), (16.4, -8.0, -7), (16.6, -0.5, 9), (15.4, 16.8, -12), (14.8, 24.0, 8)):
        warning(m, x, y, t)
    chunks(m, heap, 30, (2, 8, 5, 7, 8, 3, 10, 2, 1, 7, 8, 4), {"BrickRed": "BrickBrown", "Limestone": "Limestone__B9B4AC"})
    litter(m, heap, [("BrickBrown", rock, 0.17, 0.7, 1.7), ("Limestone__B9B4AC", rock, 0.13, 0.6, 1.9), ("Concrete__8E8F8D", rock, 0.08, 0.7, 1.6),
                     ("BrickBrown", lump, 0.65, 0.3, 0.75), ("Limestone__B9B4AC", lump, 0.4, 0.3, 0.8), ("Concrete__8E8F8D", lump, 0.3, 0.3, 0.8),
                     ("Inside", plate, 0.3, 0.4, 1.5), ("PaintedMetal__8FA99C", sheet, 0.16, 0.8, 2.6), ("Rust", bar, 0.12, 1.2, 4.0),
                     ("BrickBrown", brick, 3.0, 0.2, 0.3), ("Inside", pebble, 1.6, 0.12, 0.42), ("Limestone__B9B4AC", pebble, 1.0, 0.12, 0.45)])
    return at_the_edge(m)


# ================================================================================================ the river in the west
# Modelled with the water line at z = 0 and the long side along X, then turned to lie as make_map.py places it. What stands in the river
# reaches 4 m below the water.
OLD, ROT, CRUST, DUNG = "Wood__6E675C", "Wood__4A443A", "Dirt__8E9C80", "Limestone__E3DACA"


def timber(m, a, b, w, h, slot=OLD, sag=0.04, torn=0.25, roll=0.0):
    """An old squared beam: not quite straight, its ends splintered."""
    rng = m.rng
    a, b = np.asarray(a, float), np.asarray(b, float)
    n = max(3, int(np.linalg.norm(b - a) / 1.6) + 1)
    t = np.linspace(0, 1, n)[:, None]
    p = a + (b - a) * t + rng.normal(0, 0.018, (n, 3)) - np.array([0, 0, sag]) * np.sin(math.pi * t)
    m.add(girder(p, w, h, roll, torn=(torn, torn), rng=rng, box_=True), slot, angle=30)


def post(m, x, y, top, r=0.2, lean=(0.0, 0.0), sound=False, dung=False, deep=4.0):
    """A pile: crusted with shells where the tide stands, grey above, its head split and hollow with rot unless a beam lies on it.
    lean: degrees about x and y, from the river bed up. Returns where its top is."""
    rng, n = m.rng, 9
    a = 2 * math.pi * np.arange(n) / n + rng.uniform(0, 6)
    ring = np.stack([np.cos(a), np.sin(a)], 1) * rng.uniform(0.9, 1.08, n)[:, None]
    zs = [z for z in (-deep, -0.8, -0.35, 0.05, 0.4, 1.1, 2.1) if z < top - 0.2] + [top - 0.12]
    rings = []
    for z in zs:
        crust = 0.055 * math.exp(-((z + 0.25) / 0.45) ** 2) + 0.02 * (z < 0)
        rings.append(np.column_stack([ring * (r * (1.0 - 0.02 * z) + crust * rng.uniform(0.4, 1.6, (n, 1))), z + rng.normal(0, 0.015, n)]))
    head = ring * r * (1.0 - 0.02 * top)
    if sound:
        rings.append(np.column_stack([head * 0.99, np.full(n, top)]))
    else:
        split = rng.uniform(0.05, 0.55) * rng.uniform(0, 1, n) ** 2.2
        split = 0.5 * (split + np.roll(split, 1))
        rings += [np.column_stack([head * 0.98, top + split]), np.column_stack([head * 0.70, top + 0.8 * split - 0.05]), np.column_stack([head * 0.45, np.full(n, top - rng.uniform(0.15, 0.4))])]
    tide = 0.33 + 0.14 * np.sin(2 * a + rng.uniform(0, 6))
    white = np.full(n, 99.0)
    if dung:                                                    # it has run down one side of the pile further than down the other
        own = np.random.default_rng(int(1e6 * a[0]))            # so that the dirt doesn't move the other piles
        white = zs[-1] - min(0.9, zs[-1] - zs[-2] - 0.05) * (0.48 + 0.30 * np.cos(a - own.uniform(0, 6)) + own.uniform(-0.12, 0.12, n))
        rings.insert(len(zs) - 1, np.column_stack([0.5 * (rings[len(zs) - 2][:, :2] + rings[len(zs) - 1][:, :2]), white]))

    def coat(c, normal):
        i = math.floor((math.atan2(c[1], c[0]) - a[0]) / (2 * math.pi) * n) % n
        if not sound and np.hypot(*c[:2]) < 0.62 * r:
            return ROT
        return CRUST if c[2] < tide[i] else DUNG if c[2] > 0.5 * (white[i] + white[(i + 1) % n]) else OLD
    R, foot = rot(*lean, 0), np.array([x, y, -deep])
    m.add(loft(rings, uv=True).move(0, 0, deep).put(R, foot), lambda c, normal: coat(R.T @ (c - foot) - (0, 0, deep), normal), angle=50)
    return R @ (0, 0, top + deep) + foot


def pile_field(m, long, wide, rows, lines, whole, tops, lean, bents, slipped, patch):
    """All that is left of a pier. whole: share of the piles that still stand, at both ends. tops: their height at both ends.
    bents: numbers of the rows that still carry their beam. slipped: (row, line) where a long beam hangs from a bent into the water.
    patch: rows between which some of the deck is left."""
    rng = m.rng
    X, Y = np.linspace(-long / 2 + 0.5, long / 2 - 0.5, rows), np.linspace(-wide / 2 + 0.6, wide / 2 - 0.6, lines)
    level = {}
    for i, x in enumerate(X):
        f = i / (rows - 1)
        if i in bents:
            z = level[i] = tops[1] - rng.uniform(0.35, 1.1)
            tilt = rng.uniform(-0.7, 0.7) * (patch is None or i not in range(patch[0], patch[1] + 1))
            js = [j for j in range(lines) if bents[i][0] <= j <= bents[i][1]]
            for j in js:
                post(m, x + rng.uniform(-0.05, 0.05), Y[j], z + tilt * Y[j] / wide, 0.20, rng.uniform(-0.6, 0.6, 2), sound=True)
            for s in (-1, 1):                                    # two beams, one on each side of the heads
                y0, y1 = Y[js[0]] - rng.uniform(0.3, 0.8), Y[js[-1]] + rng.uniform(0.3, 0.8)
                timber(m, (x + 0.30 * s, y0, z - 0.2 + tilt * y0 / wide), (x + 0.30 * s, y1, z - 0.2 + tilt * y1 / wide), 0.2, 0.36, sag=0.02)
            for j in js:
                m.add(cyl(0.035, 0.98, 6).put(rot(0, 90, 0), (x - 0.49, Y[j], z - 0.2 + tilt * Y[j] / wide)), "Rust")
            if len(js) > 2 and rng.random() < 0.8:               # one of the planks that stiffened the row
                k = rng.choice([-1, 1])
                timber(m, (x + 0.27, Y[js[0]] if k > 0 else Y[js[-1]], z - 0.7), (x + 0.27, Y[js[-1]] if k > 0 else Y[js[0]], -0.6), 0.10, 0.28, sag=0.0)
        else:
            js = []
        for j, y in enumerate(Y):
            if j in js or rng.random() > whole[0] + (whole[1] - whole[0]) * f:
                continue
            top = tops[0] + (tops[1] - tops[0]) * (0.75 * f + 0.25 * rng.random()) + rng.normal(0, 0.45)
            tip = rng.normal(0, lean, 2) * (3.0 if rng.random() < 0.10 else 1.0)
            post(m, x + rng.uniform(-0.25, 0.25), y + rng.uniform(-0.25, 0.25), float(np.clip(top, 0.6, tops[1])), rng.uniform(0.17, 0.24), tip, dung=rng.random() < 0.4)
    for i, j in slipped:
        way = 1 if i + 1 < rows else -1
        L = rng.uniform(5.0, 8.5)
        z = level[i] + 0.16
        drop = math.asin((z + 1.4) / L)
        timber(m, (X[i] - 0.6 * way * math.cos(drop), Y[j] + 0.33, z + 0.6 * math.sin(drop)), (X[i] + way * L * math.cos(drop), Y[j] + 0.33 + rng.uniform(-0.6, 0.6), z - L * math.sin(drop)), 0.24, 0.32, sag=0.05, torn=0.5)
    if patch:
        i0, i1 = patch
        ends = [level[i] + 0.16 for i in patch]
        for j in range(1, lines - 1):
            timber(m, (X[i0] - 0.7, Y[j], ends[0]), (X[i1] + 0.7, Y[j], ends[1]), 0.22, 0.32, sag=0.03)
        x = X[i0] - 0.5
        while x < X[i1] + 0.5:
            w = rng.uniform(0.24, 0.32)
            if rng.random() > 0.22:
                y0, y1 = Y[0] + rng.uniform(-0.3, 2.2), Y[-1] - rng.uniform(-0.3, 1.8)
                if rng.random() < 0.35:
                    y0, y1 = (y0, rng.uniform(0.5, 2.5)) if rng.random() < 0.5 else (rng.uniform(-2.5, -0.5), y1)
                z = np.interp(x, [X[i0], X[i1]], ends) + 0.20
                timber(m, (x, y0, z + rng.uniform(-0.01, 0.03)), (x, y1, z + rng.uniform(-0.01, 0.03)), w, 0.09, "Wood__7D7568", sag=0.0, torn=0.3, roll=rng.normal(0, 0.03))
            x += w + 0.03


@edge((14, 60, 7.8), (15000, 40000))
def Pilings():
    """What is left of a long pier: rows of old piles, a few of them still tied by their beams, and the last planks at the landward end (+Y).
    Origin at the water line."""
    m = Model("SM_Pilings", 91)
    bents = {1: (1, 4), 4: (0, 2), 6: (2, 6), 11: (1, 5), 12: (3, 6), 16: (0, 4), 19: (0, 6), 22: (0, 6), 23: (0, 6), 24: (0, 6), 25: (1, 6)}
    pile_field(m, 60, 13.6, 26, 7, (0.60, 0.92), (1.2, 3.6), 2.4, bents, ((1, 2), (6, 4), (12, 5), (16, 1), (19, 5), (22, 2)), (23, 25))
    return in_place(m, 90)


@edge((12.5, 31, 7.4), (6000, 30000))
def Pilings_2():
    """A shorter field, nearer to its end: few rows are still tied, and most of the piles have lost their heads. Lies like Pilings."""
    m = Model("SM_Pilings_2", 92)
    pile_field(m, 30, 11.6, 14, 6, (0.55, 0.85), (0.9, 3.2), 4.5, {3: (0, 2), 7: (2, 5), 11: (1, 5), 12: (0, 3)}, ((3, 1), (7, 4), (11, 3)), None)
    return in_place(m, 90)


COPPER, CREAM, IRONGREEN, SHEET, PLASTER = "PaintedMetal__8FA99C", "PaintedMetal__D9D5C6", "PaintedMetal__3A5A4A", "Corrugated__8FA39A", "Limestone__E3DACA"
WARM = "Light__FFD9A0"
HALL = "Light__1E140C"                                          # a wall inside that lamps shine on, seen from far away
LIT, LIT2 = "Light__765B3D", "Light__8F6A40"                     # lit panes: the material shines nine times as bright as its colour, as a bare lamp should


def pane(m, side, u0, u1, z0, z1, d, number, nu=0, nz=0, slot="Glass", frame=IRONGREEN, bar=0.08):
    """A window with nu upright and nz level bars. number: which room is behind it."""
    s = slab(u0, u1, -d, -d + 0.08, z0, z1)
    s.uv = [np.stack([number + 0.002 + 0.996 * (s.v[list(f), 0] - u0) / (u1 - u0), 0.002 + 0.996 * (s.v[list(f), 2] - z0) / (z1 - z0)], 1) for f in s.f]
    m.add(side.put(s), slot, drift=False)
    grid = [slab(u - bar / 2, u + bar / 2, -d - 0.05, -d + 0.02, z0, z1) for u in np.linspace(u0, u1, nu + 2)[1:-1]]
    grid += [slab(u0, u1, -d - 0.04, -d + 0.02, z - bar / 2, z + bar / 2) for z in np.linspace(z0, z1, nz + 2)[1:-1]]
    if grid:
        m.add(side.put(joined(grid)), frame)


def brace(side, u, d, z, out, down, way=(1, 0)):
    """A curved iron bracket from a column up to the beam over it. way: along the side, or out from it."""
    t = np.linspace(0, math.pi / 2, 6)
    p = np.stack([u + way[0] * out * (1 - np.cos(t)), np.full(6, -d) - way[1] * out * (1 - np.cos(t)), z - down * (1 - np.sin(t))], 1)
    return side.put(sweep(p, [(-0.05, -0.07), (0.05, -0.07), (0.05, 0.07), (-0.05, 0.07)], up=(way[1], way[0], 0.01)))


def flag(m, at, turn=0.0, long=2.6, high=1.4):
    """A red flag in a light wind. at: its upper corner on the pole; it blows towards +Y."""
    x = np.linspace(0, long, 9)
    bend, sink = 0.28 * np.sin(2.35 * x) * x / long, 0.11 * x ** 1.4
    ring = np.vstack([np.stack([bend - 0.02, x, -sink], 1), np.stack([bend + 0.02, x, -sink], 1)[::-1]])
    m.add(loft([ring - (0, 0, high * q / 3) for q in range(4)]).put(rot(0, 0, turn), at), "PaintedMetal__7E2F26", angle=60)


def shed_side(m, side, first, bay, n, number, shut=0.7, inner=0.0):
    """One wall of the shed with n bays: cargo doors below, a gallery in front of tall windows above, and the columns that carry it and the roof.
    inner: how far this gallery keeps inside the next one, so that their floors don't lie in one plane where they cross."""
    rng, L = m.rng, side.long
    G, E, D = 7.2 - inner, 11.55 - inner, 2.45 - inner          # floor of the gallery, eaves, how far the gallery stands out
    skin = lambda u0, u1, z0, z1, d=0.0: slab(u0, u1, -d, 0.34, z0, z1)
    cuts = [first + bay * i for i in range(n + 1)]
    walls = [skin(-0.02, cuts[0] + 0.9, 2.0, E), skin(cuts[-1] - 0.9, L + 0.02, 2.0, E)] + [skin(u - 0.9, u + 0.9, 2.0, E) for u in cuts[1:-1]]
    trims, iron, doors = [], [], []
    for i, u in enumerate(cuts[:-1]):
        a, b, c = u + 0.9, u + bay - 0.9, u + bay / 2
        walls += [skin(a, b, 5.7, 6.0), skin(a, b, 6.85, 8.15), skin(a, b, 10.75, E), skin(c - 0.25, c + 0.25, 8.1, 10.8)]
        trims += [slab(a - 0.1, b + 0.1, -0.10, 0.2, 8.02, 8.17), slab(a - 0.1, b + 0.1, -0.08, 0.2, 10.72, 10.9)]
        pane(m, side, a, b, 6.0, 6.85, -0.18, number + 3 * i, 7, 0)
        pane(m, side, a, c - 0.25, 8.15, 10.75, -0.18, number + 3 * i + 1, 2, 3)
        pane(m, side, c + 0.25, b, 8.15, 10.75, -0.18, number + 3 * i + 2, 2, 3)
        iron.append(slab(a - 0.3, b + 0.3, -0.16, -0.02, 5.72, 5.90))                        # the rail the doors hang on
        half = (b - a) / 2
        open_ = rng.random() > shut
        for k in (0, 1):
            x0 = a + k * half
            d = 0.02 + 0.11 * k
            if open_ and k:
                x0 -= half * rng.uniform(0.75, 1.0)
            x1 = x0 + half + 0.04
            doors.append(slab(x0 + 0.01, x1 - 0.01, -d - 0.03, -d + 0.03, 2.05, 5.71))
            iron += [slab(x0, x1, -d - 0.07, -d, z, z + 0.16) for z in (2.04, 3.80, 5.54)] + [slab(x, x + 0.16, -d - 0.06, -d, 2.04, 5.70) for x in (x0, x1 - 0.16)]
            iron.append(beam((x0 + 0.1, -d - 0.035, 2.15), (x1 - 0.1, -d - 0.035, 3.85), 0.06, 0.14, up=(0, 1, 0)))
        if open_:                                                # a lit hall, and what waits in it
            m.add(side.put(slab(a - 0.6, b + 0.6, 2.35, 2.40, 2.0, 6.9)), HALL)
            m.add(side.put(joined([slab(q - 0.1, q + 0.1, 2.05, 2.34, 2.0, 6.9) for q in np.arange(a - 0.3, b + 0.6, 1.3)] + [slab(a - 0.6, b + 0.6, 2.15, 2.34, z, z + 0.22) for z in (3.2, 4.9)])), "Wood")
            m.add(side.put(ball(0.16, 8, 5).move(c, 1.3, 5.3)), WARM, angle=80)
            m.add(side.put(rod((c, 1.3, 5.3), (c, 1.3, 7.1), 0.03, 4)), IRON)
            for _ in range(rng.integers(3, 7)):
                w, x, z = rng.uniform(0.7, 1.4, 3), rng.uniform(a, b), 2.0
                for _ in range(rng.integers(1, 3)):
                    m.add(side.put(box(w, (0, 0, 0), 0.02).put(rot(0, 0, rng.uniform(-14, 14)), (x, rng.uniform(0.9, 1.5), z + w[2] / 2))), "Wood" if rng.random() < 0.6 else "Wood__7D7568")
                    z, w = z + w[2], 0.8 * w
        if rng.random() < 0.45:                                  # freight on the apron
            x, k = rng.uniform(a, b), rng.integers(1, 4)
            for j in range(k):
                w = rng.uniform(0.8, 1.3, 3)
                m.add(side.put(box(w, (0, 0, 0), 0.02).put(rot(0, 0, rng.uniform(-20, 20)), (x + 1.25 * j, -1.15 + rng.uniform(-0.2, 0.2), 2.0 + w[2] / 2))), "Wood" if rng.random() < 0.6 else "Wood__7D7568")
    m.add(side.put(joined(walls)), SHEET)
    m.add(side.put(joined(trims)), CREAM)
    m.add(side.put(joined(doors)), "PaintedMetal__2F4438")
    m.add(side.put(joined(iron)), IRONGREEN)
    # The gallery with its columns, braces and railing.
    m.add(side.put(slab(-D - 0.2, L + D + 0.2, -D - 0.2, 0.1, G - 0.05, G + 0.16)), lambda q, k: "Wood" if abs(k[2]) > 0.7 else CREAM)
    m.add(side.put(joined([slab(-D - 0.12, L + D + 0.12, -D - 0.12, -D + 0.12, G - 0.45, G - 0.04), slab(-D - 0.12, L + D + 0.12, -D - 0.10, -D + 0.10, E - 0.42, E + 0.02)])), IRONGREEN)
    posts = [-D] + cuts + [L + D]
    post_ = joined([lathe([(0.26, 2.0), (0.26, 2.3), (0.16, 2.45), (0.13, 5.9), (0.20, 6.05), (0.15, 6.2), (0.28, 6.74), (0.28, 6.8)], 8),
                    lathe([(0.2, 7.3), (0.2, 7.6), (0.12, 7.7), (0.10, 10.3), (0.17, 10.45), (0.12, 10.6), (0.24, 11.1), (0.24, 11.16)], 8)])
    m.add(joined([side.put(post_.copy().move(u, -D)) for u in posts[1:]]), IRONGREEN)
    arms = []
    for u in posts[1:]:
        for z, down, out in ((6.78, 1.5, 1.9), (11.15, 1.3, 1.9)):
            for k in (-1, 1):
                if -D + 0.5 < u + k * out < L + D - 0.5 or (k == -1) == (u == L + D):
                    arms.append(brace(side, u + 0.1 * k, D, z, out, down, (k, 0)))
            if 0 <= u <= L:
                arms.append(brace(side, u, 0.02, z, D - 0.1, down, (0, 1)))
    m.add(joined(arms), IRONGREEN)
    railing(m, [side.at(u, D, G + 0.14) for u in (-D, L + D)], CREAM, 1.05, 1.75, 0.35)
    teeth = np.arange(-D - 0.3, L + D + 0.3, 0.42)               # the fringe of cut boards under the eaves
    low = [(u + q, E - (0.42 if q == 0.21 else 0.16)) for u in teeth for q in (0.0, 0.21)]
    m.add(side.put(prism([(low[0][0], E + 0.05)] + low + [(low[-1][0], E + 0.05)], 0.05, "y", -D - 0.42)), CREAM, angle=20)
    for u in cuts[:-1]:
        m.add(side.put(ball(0.17, 8, 5).move(u + bay / 2, -D + 0.75, G - 0.45)), WARM, angle=80)
        m.add(side.put(lathe([(0.05, 0.12), (0.30, 0.10), (0.30, 0.14), (0.05, 0.40)], 8).move(u + bay / 2, -D + 0.75, G - 0.45)), IRON)


def pier_deck(m, X0, X1, Y):
    """Piles, the deck on them, and the timbers against which the ships lie."""
    m.add(slab(X0 + 1.6, X1 - 0.2, -Y + 1.7, Y - 1.7, -4.0, 1.2), ROT)
    m.add(slab(X0, X1, -Y, Y, 1.0, 2.0, 0.05), lambda q, n: "Wood__7D7568" if n[2] > 0.7 else PAVING)
    rim = [(X1, -Y), (X0, -Y), (X0, Y), (X1, Y)]
    for a, b in zip(rim, rim[1:]):
        a, b = np.array(a, float), np.array(b, float)
        L = np.linalg.norm(b - a)
        way = (b - a) / L
        out = np.array([-way[1], way[0]])
        for z in (1.62, 0.55):
            m.add(beam((*(a + out * 0.13), z), (*(b + out * 0.13), z), 0.30, 0.34), OLD, grain=True)
        for u in np.arange(0.8, L - 0.3, 3.4):
            q, lean = a + way * u + out * 0.42, m.rng.uniform(-0.05, 0.05, 2)
            top = m.rng.uniform(1.9, 2.6)
            m.add(tube([(*q, -4.0), (*q, -0.3), (*q, 0.45)], 0.19, 7, (1, 1.15, 1.02)), CRUST)
            m.add(tube([(*q, 0.40), (*(q + lean), top)], 0.185, 7), OLD, grain=True)
        for u in np.arange(5.0, L - 3.0, 14.0):
            q = a + way * u - out * 0.55
            m.add(lathe([(0.34, 1.98), (0.34, 2.06), (0.20, 2.12), (0.17, 2.45), (0.30, 2.58), (0.30, 2.68), (0, 2.76)], 9).move(*q), IRON)
    for y in (-Y - 0.6, Y + 0.6):                                # bundles of piles at the corners in the river
        for k in range(5):
            t = 2 * math.pi * k / 5
            c = np.array([X0 - 0.6 + 0.42 * math.cos(t), y + 0.42 * math.sin(t)])
            m.add(tube([(c[0] - math.cos(t) * 0.7, c[1] - math.sin(t) * 0.7, -4), (*c, 0.45)], 0.24, 8), CRUST)
            m.add(tube([(*c, 0.4), (c[0] + 0.03 * math.cos(t), c[1] + 0.03 * math.sin(t), 4.3 + 0.3 * m.rng.random())], 0.23, 8), OLD, grain=True)
        for z in (2.6, 3.4):
            m.add(lathe([(0.62, 0), (0.72, 0), (0.72, 0.16), (0.62, 0.16)], 12, closed=True).move(X0 - 0.6, y, z), "Rust")


def head_house(m, x0, x1, Y):
    """The house at the landward end: an arch through which the carriages came, a clock over it, and a copper-roofed pavilion on each side."""
    T, P = 6.4, 0.7                                             # width of the pavilions and how far they stand out
    plan = [(x0, -Y), (x1 + P, -Y), (x1 + P, -Y + T), (x1, -Y + T), (x1, Y - T), (x1 + P, Y - T), (x1 + P, Y), (x0, Y)]
    ss = sides(np.array(plan, float))
    left, front, right, south, north = ss[1], ss[3], ss[5], ss[0], ss[6]
    mid = front.long / 2
    gate = Arch(mid, 5.0, 2.0, 6.5, 0.6)
    slits = [Arch(mid + k * 7.05, 0.75, 7.6, 9.6, 0.3) for k in (-1, 1)]
    doors = [Arch(mid + k * 7.05, 0.95, 2.0, 4.6, 0.3) for k in (-1, 1)]
    tall = Arch(T / 2, 1.35, 7.7, 9.9, 0.35)
    low = Arch(T / 2, 1.35, 2.0, 5.0, 0.35)
    flank = [Arch(u, 1.1, z, s, 0.3) for u in (2.6, 6.2, 9.8) for z, s in ((3.2, 5.0), (8.0, 9.7))]
    cut = lambda a: hollow(a, -0.45, 1.0, BEHIND, a.sill - BEHIND)
    cuts = [front.put(hollow(gate, -3.0, 1.0, BEHIND, 1.5))] + [front.put(cut(a)) for a in slits + doors]
    cuts += [t.put(cut(a)) for t in (left, right) for a in (tall, low)] + [t.put(cut(a)) for t in (south, north) for a in flank]
    m.add(carved(prism(plan, 11.0, at=1.95), *cuts), PLASTER, drift=False)
    number = 400
    for t, arches in ((front, slits + doors), (left, (tall, low)), (right, (tall, low)), (south, flank), (north, flank)):
        for a in arches:
            window(m, t, a, -0.40, number, 2, 0.75)
            number += 1
            ringed(m, t, a, -0.3, 0.10, 7, (COPPER, CREAM), longer=0.0, key=0.25, proud=0.12, jambs=9.0, start=a.sill)
            m.add(t.put(slab(a.u - a.half - 0.45, a.u + a.half + 0.45, -0.22, 0.3, a.sill - 0.22, a.sill)), CREAM) if a.sill > 2.5 else None
    # The great arch: a fan of glass, doors under it, and a glass roof over the pavement that hangs on rods.
    window(m, front, Arch(mid, 5.0, 6.3, 6.5, 0), -1.5, number, 1, 9.0)
    m.add(front.put(joined([beam((mid, 1.44, 6.6), (mid + 5.0 * math.cos(t), 1.44, 6.5 + 5.0 * math.sin(t)), 0.10, 0.12, up=(0, 1, 0)) for t in np.linspace(0, math.pi, 11)[1:-1]]
                           + [sweep([(mid + r * math.cos(t), 1.42, 6.5 + r * math.sin(t)) for t in np.linspace(0, math.pi, 17)], [(-0.05, -0.07), (0.05, -0.07), (0.05, 0.07), (-0.05, 0.07)], up=(0, 1, 0)) for r in (1.7, 3.4)])), IRONGREEN)
    m.add(front.put(slab(mid - 5.0, mid + 5.0, 1.1, 1.9, 5.7, 6.62)), IRONGREEN)
    for k in range(5):
        u = mid - 5.0 + 2.0 * k
        pane(m, front, u + 0.12, u + 1.88, 2.9 if k % 4 else 2.4, 5.7, -1.5, number + 1 + k, 1, 2, "Glass" if k % 4 else HALL)
        m.add(front.put(slab(u + 0.12, u + 1.88, 1.42, 1.56, 2.0, 2.95)), IRONGREEN)
        m.add(front.put(slab(u - 0.12, u + 0.12, 1.2, 1.8, 2.0, 5.75)), IRONGREEN)
    m.add(front.put(slab(mid + 4.88, mid + 5.02, 1.2, 1.8, 2.0, 5.75)), IRONGREEN)
    ringed(m, front, gate, -0.6, 0.18, 15, (COPPER, CREAM), longer=0.0, key=0.7, proud=0.3, jambs=1.15, start=2.0)
    m.add(front.put(prism([(-3.6, 5.95), (-3.6, 6.25), (0.2, 6.75), (0.2, 6.5)], 12.4, "x", mid - 6.2)), lambda q, n: "Steel__454E55" if abs(n[2]) > 0.7 else COPPER)
    m.add(front.put(joined([slab(u - 0.06, u + 0.06, -3.62, 0.1, 6.02, 6.12) for u in np.linspace(mid - 6.1, mid + 6.1, 8)])), COPPER)
    for u in np.linspace(mid - 5.9, mid + 5.9, 5):
        z = 6.5 + math.sqrt(5.3 ** 2 - (u - mid) ** 2) if abs(u - mid) < 5 else 9.4     # up to the ring of the arch, or to the wall
        m.add(front.put(rod((u, -3.3, 6.25), (u, 0.1, z), 0.04, 5)), IRON)
    m.add(front.put(joined([ball(0.10, 6, 4).move(u, -3.68, 5.92) for u in np.linspace(mid - 6.1, mid + 6.1, 25)])), WARM, angle=80)
    # Cornices, and the letters between them.
    skip = (len(plan) - 1,)
    m.add(joined(moulding(plan, [(-0.4, 6.95), (0.10, 6.95), (0.16, 7.05), (0.16, 7.25), (0.05, 7.35), (-0.4, 7.4)], 99, without=skip)), CREAM)
    m.add(joined(moulding(plan, [(-0.5, 11.55), (0.08, 11.55), (0.12, 11.75), (0.05, 11.85), (0.05, 12.35), (0.30, 12.45), (0.70, 12.60), (0.75, 12.95), (0.62, 13.05), (-0.5, 13.15)], 99, without=skip)), COPPER)
    for t in ss[:7]:
        n = int(t.long / 0.62)
        m.add(joined([t.put(slab(u - 0.13, u + 0.13, -0.42, 0.1, 12.12, 12.42)) for u in (np.arange(n) + 0.5) * t.long / n]), CREAM)
    m.add(front.put(slab(mid - 7.6, mid + 7.6, -0.16, 0.3, 13.0, 14.35)), IRONGREEN)
    m.add(front.put(text("GREY HERON LINE", 0.95, 0.12, (mid, -0.27, 13.68))), CREAM, angle=20)
    # The gable with the clock.
    t = np.linspace(0, 1, 9)
    edge_ = np.concatenate([np.stack([7.9 - 4.6 * np.sin(t * math.pi / 2), 14.3 + 1.6 * (1 - np.cos(t * math.pi / 2))], 1), [(3.0, 16.5)],
                            [(2.4 * math.cos(a), 16.5 + 1.5 * math.sin(a)) for a in np.linspace(0, math.pi / 2, 7)]])
    shape = np.vstack([edge_ + (mid, 0), (edge_[::-1] * (-1, 1))[1:] + (mid, 0), [(mid - 7.9, 13.1), (mid + 7.9, 13.1)]])
    m.add(front.put(prism(shape[::-1], 0.9, "y", 0.05)), PLASTER, drift=False)
    top = shape[:-2]
    m.add(front.put(sweep(np.column_stack([top[:, 0], np.full(len(top), 0.5), top[:, 1] + 0.05]), [(-0.12, -0.62), (0.16, -0.62), (0.16, 0.62), (-0.12, 0.62)], up=(0, 1, 0))), COPPER)
    face = lambda s: front.put(s.put(rot(90), (mid, 0, 16.05)))
    m.add(face(lathe([(1.12, -0.1), (1.42, -0.1), (1.42, 0.18), (1.30, 0.26), (1.12, 0.2)], 28, closed=True)), COPPER)
    m.add(face(cyl(1.15, 0.16, 28)), "Light__6E6658", angle=60)
    m.add(front.put(joined([box((0.07, 0.03, 0.2), (0, 0, 0.95)).put(rot(0, 30 * k, 0), (mid, -0.17, 16.05)) for k in range(12)]
                           + [box((0.10, 0.03, 0.95), (0, 0, 0.40)).put(rot(0, 128, 0), (mid, -0.18, 16.05)), box((0.13, 0.03, 0.68), (0, 0, 0.26)).put(rot(0, 215, 0), (mid, -0.18, 16.05))])), IRON)
    m.add(front.put(lathe([(0.45, 17.9), (0.45, 18.15), (0.2, 18.3), (0.12, 18.6), (0.3, 18.85), (0.3, 19.05), (0.06, 19.4), (0, 20.6)], 10).move(mid, 0.5)), COPPER)
    m.add(slab(x0 + 0.2, x1 - 0.5, -Y + 0.4, Y - 0.4, 12.9, 13.25), "RoofTar")
    # The roofs of the pavilions, each with a lantern and a flag.
    for k in (-1, 1):
        c = np.array([x1 + P - T / 2, k * (Y - T / 2)])
        body = K.rect(T, T, *c)
        for t in sides(body):
            m.add(t.put(slab(0.05, T - 0.05, -0.02, 0.5, 13.05, 14.2)), PLASTER, drift=False)
        m.add(block(K.rect(T + 0.7, T + 0.7, *c), 14.15, 14.55, 0.12), COPPER)
        h = [(3.35, 14.5), (2.85, 15.1), (2.45, 15.9), (2.15, 16.8), (1.95, 17.7), (1.95, 17.9)]
        m.add(outward(loft([np.column_stack([K.rect(2 * w, 2 * w, *c), np.full(4, z)]) for w, z in h])), COPPER, angle=30)
        seams = []
        for (w0, z0), (w1, z1) in zip(h[:-1], h[1:-1]):
            for a in (-0.66, -0.33, 0.0, 0.33, 0.66):
                for q in range(4):
                    turn = rot(0, 0, 90 * q)
                    seams.append(beam((w0 + 0.03, a * w0, z0), (w1 + 0.03, a * w1, z1), 0.07, 0.10).put(turn, (*c, 0)))
            for q in range(4):
                seams.append(beam((w0, w0, z0), (w1, w1, z1), 0.16, 0.16).put(rot(0, 0, 90 * q), (*c, 0)))
        m.add(joined(seams), COPPER)
        m.add(block(K.rect(4.5, 4.5, *c), 17.8, 18.05, 0.06), COPPER)
        railing(m, [(*q, 18.0) for q in (*K.rect(4.0, 4.0, *c), K.rect(4.0, 4.0, *c)[0])], IRON, 0.6, 1.0, 0.25)
        for t in sides(K.rect(2 * 2.62, 2 * 2.62, *c)):          # a round window in each slope
            m.add(t.put(lathe([(0.52, -0.5), (0.70, -0.5), (0.70, 0.12), (0.60, 0.2), (0.52, 0.12)], 14, closed=True).put(rot(90), (2.62, 0, 15.75))), COPPER)
            m.add(t.put(cyl(0.55, 0.5, 14).put(rot(90), (2.62, 0.45, 15.75))), LIT2, angle=60)
        m.add(rod((*c, 18.0), (*c, 24.0), 0.08, 6), CREAM)
        m.add(ball(0.18, 8, 5).move(*c, 24.05), COPPER)
        flag(m, (*c, 23.7), 0, 3.0, 1.65)
    for k in (-1, 1):
        standard(m, x1 + 2.0, k * 7.6, 2.0, 4.2)


@edge((131.5, 32.5, 28.2), (60000, 150000))
def PierShed():
    """An old finger pier with a shed of two storeys: cargo doors below, a gallery for the passengers above. Its head house stands at the -X end
    and faces the city from there. Origin on the deck, which is level with the street and 2 m over the water."""
    m = Model("SM_PierShed", 93)
    X0, X1, Y = -65.0, 65.0, 15.0
    pier_deck(m, X0, X1, Y)
    W, a, b = 11.6, -61.4, 50.6
    plan = np.array([(a, -W), (b, -W), (b, W), (a, W)])
    ss = sides(plan)
    m.add(slab(a + 2.4, b + 0.5, -W + 2.4, W - 2.4, 1.95, 7.3), HALL)
    m.add(slab(a + 0.3, b + 0.5, -W + 0.3, W - 0.3, 6.9, 11.6), "Inside")
    shed_side(m, ss[0], 0.0, 7.0, 16, 0)
    shed_side(m, ss[2], 0.0, 7.0, 16, 100)
    shed_side(m, ss[3], 1.1, 7.0, 3, 200, 1.0, 0.015)
    # The roof, its seams, the lantern of windows along the ridge, and the ventilators on it.
    e, r = W + 3.1, 4.1
    roof = [(-e, 11.52), (e, 11.52), (e, 11.72), (r, 13.4), (-r, 13.4), (-e, 11.72)]
    m.add(prism(roof, b + 0.4 - (a - 3.1), "x", a - 3.1), lambda q, n: "Wood" if n[2] < -0.7 else "Corrugated__7C7B78" if n[2] > 0.5 else CREAM)
    seams = [beam((x, k * e, 11.74), (x, k * r, 13.42), 0.09, 0.10) for x in np.arange(a - 2.6, b + 0.2, 1.75) for k in (-1, 1)]
    m.add(joined(seams), "Corrugated__7C7B78")
    m.add(slab(a + 1.0, b + 0.3, -r + 0.35, r - 0.35, 13.2, 14.75), SHEET)
    m.add(prism([(-r - 0.35, 14.7), (r + 0.35, 14.7), (r + 0.35, 14.85), (0, 15.6), (-r - 0.35, 14.85)], b + 0.4 - a, "x", a), lambda q, n: "Corrugated__7C7B78" if n[2] > 0.5 else CREAM)
    for k, t in enumerate((sides(np.array([(a + 1.0, -r + 0.35), (b, -r + 0.35), (b, r - 0.35), (a + 1.0, r - 0.35)]))[q] for q in (0, 2, 3))):
        for i in range(int(t.long / 3.5)):
            pane(m, t, 3.5 * i + 0.3, 3.5 * i + 3.2, 13.62, 14.52, 0.06, 300 + 40 * k + i, 3, 0)
    for x in np.arange(a + 7, b, 14.0):
        m.add(lathe([(0.55, 15.3), (0.55, 16.0), (0.85, 16.1), (0.85, 16.6), (0.95, 16.65), (0.35, 17.05), (0.12, 17.15), (0, 17.5)], 12).move(x, 0), "Steel__7F868A")
    head_house(m, b, 62.4, Y)
    return in_place(m, 180, (0, 0, -1.97))                      # the planks lie on the coping of the quay, not in one plane with it


def oval(l, b, n=48):
    """The outline of a deck that is alike at both ends: straight sides, round ends. l and b: half its length and breadth."""
    t = 2 * math.pi * (np.arange(n) + 0.5) / n
    return np.stack([l * np.sign(np.cos(t)) * np.abs(np.cos(t)) ** 0.5, b * np.sin(t)], 1)


def walk(line, step, closed=True, shift=0.5):
    """Places at equal distances along an outline: a matrix (x along it, y inwards) and the point."""
    p = np.vstack([line, line[:1]]) if closed else np.asarray(line, float)
    far = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    n = max(1, int(round(far[-1] / step)))
    out = []
    for u in (np.arange(n) + shift) * far[-1] / n:
        a, b = (np.array([np.interp(q, far, p[:, k]) for k in (0, 1)]) for q in (max(u - 0.4, 0), min(u + 0.4, far[-1])))
        t = (b - a) / np.hypot(*(b - a))
        out.append((np.array([[t[0], -t[1], 0], [t[1], t[0], 0], [0, 0, 1.0]]), np.array([*(a + b) / 2, 0.0])))
    return out


def lit_row(m, line, step, z0, z1, w, trim, skip=lambda p: False):
    """A row of windows along a wall, most of them lit."""
    frames, panes = [], {}
    for i, (R, at) in enumerate(walk(line, step)):
        if skip(at):
            continue
        frames.append(slab(-w / 2 - 0.12, w / 2 + 0.12, -0.05, 0.3, z0 - 0.12, z1 + 0.12).put(R, at))
        r = m.rng.random()
        if r < 0.22:
            s = slab(-w / 2, w / 2, -0.09, 0.2, z0, z1)
            s.uv = [np.stack([600 + i + 0.5 + 0.99 * s.v[list(f), 0] / w, 0.005 + 0.99 * (s.v[list(f), 2] - z0) / (z1 - z0)], 1) for f in s.f]
            m.add(s.put(R, at), "Glass", drift=False)
        else:
            panes.setdefault(LIT if r < 0.8 else LIT2, []).append(slab(-w / 2, w / 2, -0.09, 0.2, z0, z1).put(R, at))
        frames.append(slab(-0.04, 0.04, -0.13, 0.1, z0, z1).put(R, at))
        frames.append(slab(-w / 2, w / 2, -0.12, 0.1, z0 + 0.62 * (z1 - z0) - 0.03, z0 + 0.62 * (z1 - z0) + 0.03).put(R, at))
    m.add(joined(frames), trim)
    for slot, s in panes.items():
        m.add(joined(s), slot)


def rail(m, line, z, step, slot, high=1.05, closed=True):
    """A ship's railing: posts and three wires."""
    p = [at for _, at in walk(line, step, closed, 0.0 if closed else 0.5)]
    m.add(joined([box((0.06, 0.06, high + 0.05), (q[0], q[1], z + high / 2)) for q in p]), slot)
    pairs = list(zip(p, p[1:] + p[:1])) if closed else list(zip(p, p[1:]))
    m.add(joined([beam(a + (0, 0, z + h), b + (0, 0, z + h), 0.05, 0.05) for a, b in pairs for h in (high, 0.7 * high, 0.38 * high)]), slot)


def passenger(rng, crowd, R, at, coat):
    """Somebody on deck. Two of three have both hands on the rail in front of them (-y), the others stand about behind.
    crowd: shells by material."""
    near = rng.random() < 0.67
    turn = rot(0, 0, rng.uniform(-20, 20) if near else rng.uniform(-180, 180))
    at = at + R @ (rng.uniform(-0.2, 0.2), 0 if near else rng.uniform(0.35, 0.8), 0)
    ring = lambda w, d, z: [(w * math.cos(t), d * math.sin(t), z) for t in np.arange(6) * math.pi / 3]
    skin = ("Limestone__C9B394", "Wood__B58A5E", "PaintedMetal__4A4038")[rng.integers(3)]
    parts = [(coat, loft([ring(0.17, 0.13, 0.60), ring(0.17, 0.12, 0.98), ring(0.24, 0.13, 1.36), ring(0.20, 0.11, 1.48), ring(0.07, 0.07, 1.55)])),
             (skin, ball(0.12, 6, 4).move(0, -0.03, 1.66))]
    hand = (0.22, -0.40, 1.03) if near else (0.27, -0.07, 0.82)
    for k in (-1, 1):
        parts.append((IRON, rod((0.09 * k, 0, 0), (0.09 * k, 0, 0.7), 0.085, 4)))
        parts.append((coat, tube([(0.25 * k, 0, 1.38), (0.31 * k, -0.04, 1.10), (hand[0] * k, *hand[1:])], 0.06, 4)))
    size = rng.uniform(0.9, 1.05)
    for slot, s in parts:
        crowd.setdefault(slot, []).append(s.put(R @ turn * size, at))


@edge((85, 20, 23), (20000, 80000))
def Ferry():
    """A double-ended passenger ferry, alike at both ends: green hull, cream decks with lit windows, an ochre funnel. Long side along X."""
    m = Model("SM_Ferry", 94)
    GREENHULL, CREAM_, TRIM, OCHRE, DECK = "PaintedMetal__24533F", "PaintedMetal__E4DCC0", "PaintedMetal__CFCCC0", "PaintedMetal__B9892F", "Wood__7D7568"
    L, B = 42.5, 10.0
    # The hull: narrow in the water, wide at the guard that takes the knocks of the landing.
    rows = [(-2.4, 0.30, 0.86), (-2.1, 0.55, 0.92), (-0.9, 0.74, 0.965), (0.12, 0.78, 0.975), (0.32, 0.785, 0.977), (0.9, 0.86, 0.985), (1.2, 0.97, 0.995), (1.25, 1.0, 1.0), (1.72, 1.0, 1.0), (1.78, 0.985, 0.996), (2.0, 0.985, 0.996)]
    m.add(outward(loft([np.column_stack([oval(L * l, B * w), np.full(48, z)]) for z, w, l in rows])),
          lambda q, n: DECK if n[2] > 0.8 else "PaintedMetal__6E2C22" if q[2] < 0.15 else TRIM if q[2] < 0.34 else IRON if 1.2 < q[2] < 1.75 else GREENHULL, angle=30)
    # The deck house of the main deck, open at both ends where the passengers walk on.
    E = 33.5
    low = np.clip(oval(36.5, 9.2), -E, E)
    ways = [(k, y) for k in (-1, 1) for y in (-3.3, 0.0, 3.3)]
    halls = [slab(*sorted((k * (E - 5), k * (E + 1))), y - 1.35, y + 1.35, 1.0, 5.0) for k, y in ways]
    m.add(carved(prism(low, 4.0, at=1.95), *halls), lambda q, n: CREAM_ if q[2] > 3.05 or abs(q[0]) < E - 0.01 and abs(q[1]) < 6 else GREENHULL, angle=40)
    m.add(prism(np.clip(oval(36.6, 9.3), -E - 0.1, E + 0.1), 0.14, at=3.0), TRIM)
    lit_row(m, low, 1.95, 3.45, 4.95, 1.15, TRIM, lambda p: abs(p[0]) > E - 0.6)
    for k, y in ways:                                            # the ways in: a lobby with lit doors at its end, and a lattice gate drawn across half of it
        m.add(joined([slab(*sorted((k * (E - 1), k * (E + 0.16))), y + a, y + a + 0.16, 1.98, 5.16) for a in (-1.5, 1.34)] + [slab(*sorted((k * (E - 1), k * (E + 0.17))), y - 1.51, y + 1.51, 4.98, 5.18)]), TRIM)
        m.add(joined([beam((k * (E + f), y - 1.3 + 0.32 * (i + c), 2.0), (k * (E + f), y - 1.3 + 0.32 * (i + 1.4 - c), 3.4), 0.04, 0.05) for i in range(6) for f, c in ((0.08, 0), (0.10, 1.4))]), IRON)
        t = Side((k * (E - 5), y - 1.35 * k), (k * (E - 5), y + 1.35 * k))
        m.add(t.put(joined([slab(0.12 + 1.24 * i, 1.34 + 1.24 * i, -0.08, 0.1, 1.98, 4.4) for i in (0, 1)])), GREENHULL)
        m.add(t.put(joined([slab(0.34 + 1.24 * i, 1.12 + 1.24 * i, -0.10, 0.1, 2.95, 4.2) for i in (0, 1)] + [slab(0.12, 2.58, -0.06, 0.1, 4.52, 4.88)])), LIT2)
        m.add(ball(0.16, 8, 5).move(k * (E - 2), y, 4.92), WARM, angle=80)
    # Upper deck: a promenade round a second house, and the roof over both.
    m.add(prism(oval(41.0, 9.9), 0.32, at=5.92), lambda q, n: DECK if n[2] > 0.8 else TRIM, angle=40)
    m.add(prism(oval(41.08, 9.98), 0.14, at=6.0), GREENHULL)
    high = oval(33.5, 7.4)
    m.add(prism(high, 3.1, at=6.15), CREAM_, angle=40)
    lit_row(m, high, 1.85, 7.15, 8.65, 1.2, TRIM)
    m.add(prism(oval(38.6, 9.6), 0.26, at=9.2), lambda q, n: "RoofTar" if n[2] > 0.8 else TRIM, angle=40)
    m.add(prism(oval(38.68, 9.68), 0.10, at=9.27), GREENHULL)
    stands = walk(oval(38.2, 9.35), 3.6)
    m.add(joined([box((0.13, 0.13, 3.1), (at[0], at[1], 7.7)) for _, at in stands] + [box((0.16, 0.16, 4.0), (at[0], at[1], 3.95)) for _, at in walk(oval(40.4, 9.6), 3.6) if abs(at[0]) > 34.6]), TRIM)
    m.add(joined([beam(at + (0, 0, 8.6) + 0.02 * R[:, 0], at + (0, 0, 9.22) + k * 0.62 * R[:, 0], 0.07, 0.10) for R, at in stands for k in (-1, 1)]), TRIM)
    rail(m, oval(40.6, 9.65), 6.22, 1.9, TRIM)
    rail(m, oval(38.2, 9.35), 9.44, 2.4, TRIM, 0.95)
    for R, at in walk(oval(37.0, 8.4), 5.2):                     # lamps under both roofs
        m.add(ball(0.13, 6, 4).move(at[0], at[1], 9.12), WARM, angle=80)
    # The two bridges, each with cabins behind it.
    for k in (-1, 1):
        flip = np.diag([k, k, 1.0])
        here = lambda s: s.put(flip, (0, 0, 0))
        house = np.array([(25.6, -2.5), (29.6, -2.5), (31.0, -1.5), (31.5, 0), (31.0, 1.5), (29.6, 2.5), (25.6, 2.5)])
        m.add(here(prism(house, 3.0, at=9.4)), lambda q, n: CREAM_ if q[2] > 10.4 or abs(n[2]) > 0.5 else GREENHULL)
        m.add(here(prism(K.offset(house, 0.05), 0.12, at=10.42)), TRIM)
        for j, (a, b) in enumerate(zip(house, house[1:])):
            t = Side(k * a, k * b)
            n = max(1, int(round(t.long / 1.4)))
            for i in range(n):
                u0, u1 = t.long * i / n + 0.12, t.long * (i + 1) / n - 0.12
                pane(m, t, u0, u1, 10.8, 11.95, 0.05, 700 + 40 * (k > 0) + 4 * j + i)
                m.add(t.put(slab(u0 - 0.1, u1 + 0.1, -0.03, 0.2, 10.72, 12.03)), TRIM)
        m.add(here(prism(K.offset(house, 0.55), 0.16, at=12.35)), GREENHULL)
        m.add(here(prism(K.offset(house, 0.35), 0.14, at=12.48)), TRIM)
        m.add(here(prism(K.offset(house, -0.9), 0.3, at=12.58)), "RoofTar")
        m.add(here(slab(17.4, 25.7, -2.2, 2.2, 9.4, 11.7)), CREAM_)
        m.add(here(slab(17.2, 25.7, -2.45, 2.45, 11.65, 11.85)), lambda q, n: "RoofTar" if n[2] > 0.8 else TRIM)
        for sy in (-1, 1):
            for i, x in enumerate((18.7, 20.7, 22.7, 24.5)):
                if m.rng.random() < 0.5:
                    m.add(here(slab(x - 0.42, x + 0.42, *sorted((sy * 2.0, sy * 2.25)), 10.3, 11.2)), LIT)
                else:
                    pane(m, Side((k * x, k * sy * 2.2), (k * (x - sy), k * sy * 2.2)), -0.42, 0.42, 10.3, 11.2, 0.05, 800 + 20 * (k > 0) + 10 * (sy > 0) + i)
            m.add(here(box((0.34, 0.5, 0.42), (28.6, sy * 2.72, 12.1))), IRON)
            m.add(here(ball(0.17, 8, 5).move(28.75, sy * 2.95, 12.1)), RED if sy * k > 0 else "Light__2EE57A", angle=80)
        m.add(here(cyl(0.22, 0.5, 10).put(rot(0, 90, 0), (30.2, 0, 13.35))), IRON)      # the searchlight
        m.add(here(cyl(0.19, 0.06, 10).put(rot(0, 90, 0), (30.68, 0, 13.35))), "Light__FFF0D8", angle=60)
        m.add(here(rod((30.4, 0, 12.8), (30.4, 0, 13.2), 0.05, 6)), IRON)
        m.add(here(tube([(23.6, 0, 11.8), (23.6, 0, 17.0), (23.6, 0, 20.4)], 0.13, 7, (1, 0.8, 0.5))), OCHRE)
        m.add(here(rod((23.6, -2.3, 17.2), (23.6, 2.3, 17.2), 0.06, 6)), OCHRE)
        m.add(here(ball(0.18, 8, 5).move(23.6, 0, 20.5)), "Light__FFF0D8", angle=80)
        for sy in (-1, 1):
            m.add(here(rod((23.6, 0, 19.6), (16.0, sy * 8.6, 9.5), 0.025, 4)), IRON)
            m.add(here(rod((23.6, sy * 2.2, 17.2), (23.6, sy * 9.0, 9.5), 0.02, 4)), IRON)
        m.add(here(rod((37.6, 0, 9.4), (38.4, 0, 14.2), 0.06, 6)), CREAM_)
        flag(m, (k * 38.33, 0, 13.9), 12 * k)
    # The funnel on its casing, the ventilators, and the boats.
    m.add(prism(K.cham(13.0, 5.4, 0.9), 1.9, at=9.4), CREAM_)
    m.add(prism(K.cham(13.4, 5.8, 1.0), 0.16, at=11.25), TRIM)
    ring = lambda a, z: np.column_stack([a * 1.85 * np.cos(np.arange(24) * math.pi / 12), a * 1.32 * np.sin(np.arange(24) * math.pi / 12), np.full(24, z)])
    m.add(outward(loft([ring(a, z) for a, z in ((1.12, 11.2), (1.12, 11.5), (1.0, 11.8), (0.985, 13.6), (0.98, 14.6), (0.97, 16.2), (0.96, 17.9), (1.03, 17.95), (1.03, 18.15), (0.88, 18.15), (0.86, 17.0))])),
          lambda q, n: IRON if q[2] > 16.2 else GREENHULL if 13.6 < q[2] < 14.6 else OCHRE, angle=50)
    for x in (-2.15, 2.15):
        m.add(tube([(x, 0, 11.3), (x, 0, 18.4)], 0.14, 7), "Steel")
    for x, y in ((-8.6, 3.6), (-8.6, -3.6), (8.6, 3.6), (8.6, -3.6), (13.8, 0.0), (-13.8, 0.0)):
        k = 1 if x > 0 else -1
        m.add(tube([(x, y, 9.4), (x, y, 11.0), (x + 0.12 * k, y, 11.4), (x + 0.42 * k, y, 11.62), (x + 0.62 * k, y, 11.64)], 0.34, 10, (1, 1, 1.1, 1.5, 1.7)), CREAM_)
        m.add(tube([(x + 0.60 * k, y, 11.64), (x + 0.66 * k, y, 11.642)], 0.50, 10), "PaintedMetal__7E2F26")
    for x in (-15.5, 0.0, 15.5):
        for sy in (-1, 1):
            t = np.linspace(-1, 1, 11)
            sec = [(-1.0, 0.92), (-0.86, 0.35), (-0.45, 0.04), (0.0, -0.05), (0.45, 0.04), (0.86, 0.35), (1.0, 0.92), (0.5, 1.12), (0.0, 1.2), (-0.5, 1.12)]
            boat = [[(x + 3.5 * q, sy * 7.7 + 1.05 * max(0.05, 1 - abs(q) ** 2.6) * a, 10.35 + 0.35 * q * q + b * (0.75 + 0.25 * (1 - q * q))) for a, b in sec] for q in t]
            m.add(outward(loft(np.array(boat))), lambda q, n: "Wood__B9A67E" if n[2] > 0.55 else CREAM_, angle=40)
            for dx in (-2.4, 2.4):
                m.add(tube([(x + dx, sy * 6.2, 9.4), (x + dx, sy * 6.2, 11.6), (x + dx, sy * 6.6, 12.5), (x + dx, sy * 7.7, 12.75)], 0.08, 6), TRIM)
                m.add(rod((x + dx, sy * 7.7, 12.75), (x + dx, sy * 7.7, 11.2), 0.025, 4), IRON)
                m.add(slab(x + dx - 0.12, x + dx + 0.12, *sorted((sy * 7.0, sy * 8.4)), 9.4, 10.5), TRIM)
    for sy in (-1, 1):                                           # the name on both sides
        m.add(slab(-6.4, 6.4, *sorted((sy * 9.70, sy * 9.80)), 6.25, 7.45), GREENHULL)
        m.add(text("SANDPIPER", 0.86, 0.06, (0, sy * 9.85, 6.84), rot(0, 0, 0 if sy < 0 else 180)), CREAM_, angle=20)
    coats = (IRON, "PaintedMetal__1B1C1E", "PaintedMetal__274B73", "Steel__3A3632", GREENHULL, DECK, "Wood__B9A67E", "PaintedMetal__7E2F26", TRIM)
    crowd = {}
    for line, z, n in ((oval(40.12, 9.2), 6.24, 170), (oval(37.72, 8.88), 9.46, 60)):    # people at the rails, looking back at the city
        for R, at in walk(line, 0.8):
            if m.rng.random() < n / 230 * (0.75 if abs(at[0]) > 30 else 0.45):
                passenger(m.rng, crowd, R, at + (0, 0, z), coats[m.rng.integers(len(coats))])
    for slot, shells in crowd.items():
        m.add(joined(shells), slot, angle=60)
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
