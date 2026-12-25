"""Builds the small and middle-sized things of the city: vehicles, street furniture, trees, docks and park pieces.

Run:  blender -b --factory-startup -P make_city_props.py [-- --only Cab,Lamp] [--jobs 4]

Writes Art/Generated/City/SM_<Name>.fbx, imports every file again into an empty scene, measures it and prints a table.
Everything is modelled in metres with the front facing +X; city_props_kit.py turns it into centimetres.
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
from city_props_kit import (Model, Shell, Surface, angle_bar, ball, beam, box, catmull, curve, cut, cyl, frame,  # noqa: E402
                            ibeam, lathe, loft, noise3, prism, rect, rod, rot, rounded, slab, smooth, sweep,
                            text, tube, unit)
from city_trees_kit import UP, Crown, Mesh, Wood, bark, fallen, foliage, spread_out, tufts  # noqa: E402

T0 = time.time()
OUT = os.path.normpath(os.path.join(HERE, "..", "..", "Art", "Generated", "City"))
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

RUBBER = "PaintedMetal__1B1C1E"
GLASS = "Steel__15181C"
HEAD = "Light__FFE6BC"
TAIL = "Light__C81E12"
AMBER = "Light__FF9A2E"
PROPS = {}


def prop(size=None, tris=None, centred=True):
    """Registers a maker. size: expected size in metres, tris: expected range; both are checked on the exported file."""
    def deco(fn):
        PROPS[fn.__name__] = (fn, size, tris, centred)
        return fn
    return deco


def paint(rgb):
    return "PaintedMetal__" + rgb


# ================================================================================================ vehicles
def hull(length, rows, half, nose, tail, bow=(0.10, 0.06), proud=(), ends=(0.12, 0.10), stations=40, cols=6):
    """A car body skinned over cross-sections. rows(x) gives the right half of a section from the bottom centre to the top
    centre. nose, tail: height of the middle of the end faces. proud: {row: metres} pushed out at both ends (bumpers)."""
    t = np.linspace(-1, 1, stations)
    x = length / 2 * np.sign(t) * (1 - (1 - np.abs(t)) ** 1.5)
    # The last few stations carry the rounding of the ends.
    extra = [s * (length / 2 - e * k) for s, e in ((1, ends[0]), (-1, ends[1])) for k in (0.12, 0.4, 1.0)]
    x = np.unique(np.round(np.concatenate([x[np.abs(np.abs(x) - length / 2) > 1e-6], [-length / 2, length / 2], extra]), 4))
    keep = np.concatenate([[True], np.diff(x) > 0.012])
    keep[-1] = True
    x = x[keep]
    m = len(rows(0.0))
    push = np.zeros(m)
    for i, d in dict(proud).items():
        push[i] = d
    rings, sides = [], []
    for xi in x:
        p = np.array(rows(xi), float)
        front = xi > 0
        d, r = length / 2 - abs(xi), ends[0] if front else ends[1]
        e = r * (1 - math.sqrt(max(0, 1 - (1 - d / r) ** 2))) if d < r else 0.0
        zm = nose if front else tail
        hz = np.where(p[:, 1] > zm, p[:, 1].max() - zm, zm - p[:, 1].min())
        y = p[:, 0] * (1 - 0.8 * e / half)
        z = zm + (p[:, 1] - zm) * (1 - 0.8 * e / np.maximum(hz, 0.05))
        w = float(smooth(0.9, 0.0, d))
        s = 1 if front else -1
        xx = xi - s * w * (bow[0] if front else bow[1]) * (y / half) ** 2 + s * w * push
        right = np.stack([xx, y, z], 1)
        left = right[-2:0:-1] * (1, -1, 1)
        rings.append(np.vstack([right, left]))
        sides.append((front, right))
    body = loft(rings, (False, False))
    v, f = [body.v], list(body.f)
    n, count = len(rings[0]), len(body.v)
    for last in (False, True):
        base = (len(rings) - 1) * n if last else 0
        s, b = (1, bow[0]) if last else (-1, bow[1])
        right = rings[-1 if last else 0][:m]
        grid = []
        for i in range(1, m - 1):
            row = [base + i]
            for k in range(1, cols):
                y = right[i, 1] * (1 - 2 * k / cols)
                v.append([(right[i, 0] + s * b * ((right[i, 1] / half) ** 2 - (y / half) ** 2), y, right[i, 2])])
                row.append(count)
                count += 1
            row.append(base + n - i)
            grid.append(row)
        g = []
        for a, c in zip(grid, grid[1:]):
            g += [(a[k], c[k], c[k + 1], a[k + 1]) for k in range(cols)]
        g.append(tuple([base] + grid[0]))
        g.append(tuple([base + m - 1] + grid[-1][::-1]))
        f += g if last else [q[::-1] for q in g]
    return Shell(np.vstack([np.asarray(q, float).reshape(-1, 3) for q in v]), f)


def loop(xf, xr, hw, bow_f, bow_r, r, side=0.03, n=(6, 8)):
    """A rounded outline seen from above, counter-clockwise."""
    c = [(xf, -hw), (xf, hw), (xr, hw), (xr, -hw)]
    q = rounded(c, r, 3).reshape(4, -1, 2)
    p = []
    for i in range(4):
        p.append(q[i])
        k = n[i % 2]
        a, b = q[i][-1], q[(i + 1) % 4][0]
        p.append(a + (b - a) * (np.arange(1, k) / k)[:, None])
    p = np.vstack(p)
    xm, hl = (xf + xr) / 2, (xf - xr) / 2
    u = (p[:, 0] - xm) / hl
    bend = np.where(u > 0, bow_f, -bow_r) * np.abs(u) ** 3
    x = p[:, 0] - bend * (p[:, 1] / hw) ** 2
    y = p[:, 1] * (1 - side * u ** 2)
    return np.stack([x, y], 1)


def canopy(levels, bow_f, bow_r, r):
    """Glasshouse of a car: outlines (z, front, rear, half width) stacked up to the roof."""
    rings = []
    for z, xf, xr, hw in levels:
        k = min(1.0, hw / levels[2][3], (xf - xr) / (levels[4][1] - levels[4][2]))
        p = loop(xf, xr, hw, bow_f * k, bow_r * k, r * k)
        rings.append(np.column_stack([p, np.full(len(p), z)]))
    return loft(rings)


def arches(body, axles, radius, half, z, depth=0.30):
    cutters = []
    for x in axles:
        for s in (1, -1):
            c = cyl(radius, 0.8, 28).turn(rot(90)).move(x, 0.8 + (half - depth) if s > 0 else -(half - depth), z)
            cutters.append(c)
    return cut(body, *cutters)


def body_paint(axles, radius, half, z, main, under=0.30, belt=None):
    """Colours the faces of a body: paint outside, black underneath and in the wheel arches."""
    def pick(c, n):
        for x in axles:
            d = math.hypot(c[0] - x, c[2] - z)
            if (abs(c[1]) < half - 0.2 and d < radius and abs(n[1]) > 0.5) or (d < radius + 0.012 and abs(n[1]) < 0.35 and c[2] > under):
                return RUBBER
        if n[2] < -0.6 or c[2] < under:
            return RUBBER
        if belt and belt(c, n):
            return belt(c, n)
        return main
    return pick


def wheel(m, x, y, r, w, hub="Steel", style="holes", n=18, dish=0.05):
    """A tyre and its rim, outer face towards +y or -y."""
    s = 1 if y > 0 else -1
    q = 0.62 * r
    h = w / 2
    p = 0.5 if n % 4 else 0.0                                   # a corner of the tyre touches the ground
    tyre = lathe([(q, -h + 0.02), (q + 0.03, -h), (r - 0.03, -h - 0.004), (r, -h + 0.045), (r, h - 0.045),
                  (r - 0.03, h + 0.004), (q + 0.03, h), (q, h - 0.02)], n, True, p)
    out = h - 0.015
    rim = lathe([(0, -h + 0.05), (q + 0.005, -h + 0.05), (q + 0.005, out), (q - 0.03, out + 0.004),
                 (0.70 * q, out - dish), (0.42 * q, out - dish + 0.03), (0.24 * q, out - dish + 0.055), (0, out - dish + 0.055)], n)
    R = rot(-90) if s > 0 else rot(90)
    m.add(tyre.put(R, (x, y, r)), RUBBER)
    m.add(rim.put(R, (x, y, r)), hub, angle=30)
    if style == "holes":
        for k in range(8):
            a = math.pi * (k + 0.5) / 4
            d = cyl(0.115 * q, 0.012, 6).move(0.76 * q * math.cos(a), 0.76 * q * math.sin(a), out - dish * 0.62)
            m.add(d.put(R, (x, y, r)), RUBBER)
    elif style == "spokes":
        for k in range(5):
            a = 2 * math.pi * k / 5
            b = prism([(0.25 * q, -0.10 * q), (0.95 * q, -0.13 * q), (0.95 * q, 0.13 * q), (0.25 * q, 0.10 * q)], 0.035, at=out - 0.045)
            m.add(b.put(R @ rot(0, 0, math.degrees(a)), (x, y, r)), hub, angle=20)
    elif style == "nuts":
        for k in range(8):
            a = math.pi * k / 4
            d = cyl(0.045 * q, 0.03, 6).move(0.52 * q * math.cos(a), 0.52 * q * math.sin(a), out - dish)
            m.add(d.put(R, (x, y, r)), hub)


def number_plate(m, s, side, z, y=0.0, string=None):
    """A flat plate with a letter-and-number code, a little in front of the bumper."""
    p, _ = s.hit(side, [(y - 0.15, z), (y, z), (y + 0.15, z)])
    k = 1 if side == "x+" else -1
    x = k * (np.abs(p[:, 0]).max() + 0.018)
    m.add(box((0.03, 0.32, 0.155), (x, y, z), 0.008), "Steel__E9D27A")
    m.add(box((0.05, 0.20, 0.08), (x - k * 0.03, y, z)), RUBBER)
    if string:
        m.add(text(string, 0.08, 0.01, (x + k * 0.018, y, z), rot(0, 0, k * 90), detail=1), RUBBER, angle=20)


def mirror_pair(m, x, y, z, mat, size=(0.10, 0.20, 0.13)):
    for s in (1, -1):
        m.add(box(size, (x, s * (y + size[1] / 2 + 0.05), z), 0.03), mat)
        m.add(box((0.012, size[1] * 0.82, size[2] * 0.72), (x - size[0] / 2 - 0.003, s * (y + size[1] / 2 + 0.05), z)), "Steel")
        m.add(beam((x, s * (y - 0.06), z - 0.05), (x, s * (y + 0.10), z - 0.02), 0.05, 0.035), RUBBER)


def saloon(name, seed, main, spec):
    """The two cars share their build; numbers and trim differ."""
    m = Model(name, seed)
    L, hw, r, xf, xr = spec["L"], spec["hw"], spec["r"], spec["axles"][0], spec["axles"][1]
    zs, deck, plan = curve(*spec["shoulder"]), curve(*spec["deck"]), curve(*spec["plan"])
    z0, lift = spec["z0"], curve(*spec["sill"])

    def rows(x):
        W, s, d, lo = hw * float(plan(x)), float(zs(x)), float(deck(x)), z0 + float(lift(x))
        c = min(spec["crease"], s - 0.10)
        return [(0, lo), (0.55 * W, lo), (0.92 * W, lo + 0.02), (0.968 * W, lo + 0.07), (0.978 * W, lo + 0.13), (0.996 * W, 0.46), (1.0 * W, c - 0.03),
                (0.992 * W, c + 0.01), (0.965 * W, s - 0.07), (0.945 * W, s - 0.025), (0.90 * W, s), (0.78 * W, s + 0.35 * (d - s)),
                (0.5 * W, s + 0.8 * (d - s)), (0.2 * W, s + 0.98 * (d - s)), (0, d)]
    body = hull(L, rows, hw, spec["nose"], spec["tail"], spec["bow"], spec["proud"], spec["ends"], stations=30)
    ra = r + 0.055
    body = arches(body, (xf, xr), ra, hw, r)
    m.add(body, body_paint((xf, xr), ra, hw, r, main, 0.26), angle=32)
    roof = canopy(spec["roof"], spec["screen"][0], spec["screen"][1], spec["corner"])
    m.add(roof, main, angle=40)
    s = Surface(body, roof)
    # Glass: a black rubber plate, then panes a little prouder.
    for q, panes in spec["glass"]:
        m.add(s.plate(q, rounded(panes[0], 0.05), 0.013, step=0.07), RUBBER, both=q[0] == "y", angle=60)
        for p in panes[1:]:
            m.add(s.plate(q, rounded(p, 0.045), 0.020), GLASS, both=q[0] == "y", angle=60)
    # Shut lines, handles, wheel lips.
    for path in spec["lines"]:
        m.add(s.strip("y+", path, 0.016, 0.006, step=0.14), RUBBER, both=True)
    for x in spec["handles"]:
        p, _ = s.hit("y+", [(x, spec["crease"] + 0.10)])
        m.add(box((0.17, 0.035, 0.032), p[0] + (0, 0.018, 0), 0.012), spec["trim"], both=True)
    for x in (xf, xr):
        a = np.radians(np.linspace(-12, 192, 22))
        m.add(s.strip("y+", np.stack([x + (ra + 0.022) * np.cos(a), r + (ra + 0.022) * np.sin(a)], 1), 0.045, 0.014), main, both=True, angle=50)
    for path in spec["hood"]:
        m.add(s.strip("z+", path, 0.012), RUBBER, both=True)
    for x in (xf, xr):
        for y in (1, -1):
            wheel(m, x, y * (hw - 0.115), r, 0.21, style=spec["rim"])
    mirror_pair(m, spec["mirror"][0], spec["mirror"][1], spec["mirror"][2], spec["mirror"][3])
    # Under the car: exhaust, tank, axles, so that it is not empty when it is lifted.
    m.add(rod((-L / 2 + 0.02, 0.45, 0.25), (-0.4, 0.38, 0.24), 0.028, 8), "Steel")
    m.add(box((0.55, 0.22, 0.13), (-L / 2 + 0.55, 0.45, 0.25), 0.04), "Steel")
    for x in (xf, xr):
        m.add(rod((x, -hw + 0.2, r - 0.04), (x, hw - 0.2, r - 0.04), 0.045, 6), RUBBER)
    return m, s


@prop((5.1, 2.1, 1.72), (3000, 16000))
def Cab():
    main = paint("F2B705")
    m, s = saloon("SM_Cab", 1, main, dict(
        L=4.95, hw=0.94, r=0.335, axles=(1.46, -1.44), z0=0.20, crease=0.66, nose=0.58, tail=0.66, bow=(0.16, 0.10), ends=(0.10, 0.10),
        proud={3: 0.05, 4: 0.075, 5: 0.08}, corner=0.11, screen=(0.16, 0.12), trim=RUBBER, rim="holes",
        sill=([-2.48, -1.9, -1.0, 1.2, 1.9, 2.48], [0.12, 0.05, 0, 0, 0.04, 0.05]),
        shoulder=([-2.48, -2.2, -1.5, 0.9, 1.8, 2.48], [0.86, 0.91, 0.93, 0.905, 0.85, 0.76]),
        deck=([-2.48, -2.25, -1.6, 0.9, 1.7, 2.3, 2.48], [0.90, 1.005, 1.02, 0.965, 0.94, 0.87, 0.80]),
        plan=([-2.48, -2.1, -1.2, 0.8, 1.7, 2.2, 2.48], [0.90, 0.955, 1.0, 1.0, 0.975, 0.935, 0.88]),
        roof=[(0.80, 1.16, -1.82, 0.875), (0.95, 0.98, -1.68, 0.865), (1.15, 0.63, -1.46, 0.80), (1.33, 0.32, -1.26, 0.735), (1.405, 0.17, -1.16, 0.69),
              (1.455, 0.02, -1.04, 0.61), (1.482, -0.18, -0.86, 0.45), (1.492, -0.38, -0.66, 0.2)],
        glass=[("y+", [[(0.78, 0.955), (0.13, 1.365), (-1.12, 1.365), (-1.46, 0.955)],
                       [(0.52, 0.985), (0.52, 1.13), (0.16, 1.345), (-0.40, 1.345), (-0.40, 0.985)],
                       [(0.73, 0.985), (0.555, 1.08), (0.555, 0.985)],
                       [(-0.47, 0.985), (-0.47, 1.345), (-1.02, 1.345), (-1.12, 0.985)],
                       [(-1.17, 0.985), (-1.08, 1.32), (-1.12, 1.32), (-1.42, 0.985)]]),
               ("x+", [[(-0.80, 0.99), (0.80, 0.99), (0.655, 1.395), (-0.655, 1.395)], [(-0.765, 1.015), (0.765, 1.015), (0.63, 1.375), (-0.63, 1.375)]]),
               ("x-", [[(-0.77, 1.03), (0.77, 1.03), (0.64, 1.39), (-0.64, 1.39)], [(-0.735, 1.055), (0.735, 1.055), (0.615, 1.37), (-0.615, 1.37)]])],
        lines=[[(0.93, 0.93), (0.96, 0.62), (0.93, 0.33)], [(-0.435, 0.95), (-0.435, 0.33)], [(-1.45, 0.95), (-1.30, 0.80), (-1.02, 0.55), (-0.95, 0.33)],
               [(0.93, 0.335), (-0.95, 0.335)]],
        handles=[-0.27, -1.18], hood=[[(1.02, 0.77), (2.33, 0.70)], [(2.33, 0.70), (2.36, 0.0)], [(-1.80, 0.76), (-2.36, 0.72)]],
        mirror=(0.72, 0.80, 1.00, main)))
    # Checks: two rows of black squares along the doors.
    q = 0.075
    for i in range(29):
        for j in (0, 1):
            if (i + j) % 2:
                x, z = 1.03 - i * q, 0.70 + j * q
                m.add(s.plate("y+", [(x, z), (x - q, z), (x - q, z + q), (x, z + q)], 0.003, 0.008, rings=(), step=1), RUBBER, both=True)
    for path in ([(1.03, 0.692), (-1.145, 0.692)], [(1.03, 0.858), (-1.145, 0.858)]):
        m.add(s.strip("y+", path, 0.012, 0.004), RUBBER, both=True)
    for side, x in (("y+", 0.24), ("y-", 0.24)):
        m.add(s.letters(side, "TAXI", 0.15, (x, 0.52)), RUBBER, angle=20)
    m.add(s.strip("y+", [(0.92, 0.415), (-0.94, 0.415)], 0.05, 0.016), RUBBER, both=True)
    # Face.
    m.add(s.plate("x+", rounded([(-0.40, 0.60), (0.40, 0.60), (0.43, 0.765), (-0.43, 0.765)], 0.03), 0.006), "Steel")
    m.add(s.plate("x+", rounded([(-0.38, 0.615), (0.38, 0.615), (0.41, 0.75), (-0.41, 0.75)], 0.02), 0.011), RUBBER)
    for z in (0.645, 0.683, 0.72):
        m.add(s.strip("x+", [(-0.385, z), (0.385, z)], 0.012, 0.024), "Steel")
    m.add(s.strip("x+", [(0, 0.61), (0, 0.755)], 0.03, 0.028), "Steel")
    for sy in (1, -1):
        m.add(s.plate("x+", rounded([(sy * 0.46, 0.60), (sy * 0.80, 0.605), (sy * 0.80, 0.765), (sy * 0.46, 0.765)], 0.025), 0.007), "Steel")
        m.add(s.plate("x+", rounded([(sy * 0.48, 0.617), (sy * 0.70, 0.617), (sy * 0.70, 0.75), (sy * 0.48, 0.75)], 0.03), 0.016), HEAD)
        m.add(s.plate("x+", rounded([(sy * 0.715, 0.617), (sy * 0.79, 0.62), (sy * 0.79, 0.75), (sy * 0.715, 0.75)], 0.015), 0.014), AMBER)
        m.add(s.plate("x-", rounded([(sy * 0.42, 0.70), (sy * 0.79, 0.70), (sy * 0.79, 0.855), (sy * 0.42, 0.855)], 0.02), 0.012), TAIL)
        m.add(s.plate("x-", rounded([(sy * 0.32, 0.72), (sy * 0.40, 0.72), (sy * 0.40, 0.84), (sy * 0.32, 0.84)], 0.015), 0.012), HEAD)
        m.add(s.strip("x+", [(0, 0.42), (sy * 0.80, 0.42)], 0.06, 0.03), RUBBER)
        m.add(s.strip("x-", [(sy * 0.28, 0.44), (sy * 0.80, 0.44)], 0.06, 0.03), RUBBER)
    for side, z in (("x+", 0.44), ("x-", 0.76)):
        number_plate(m, s, side, z, string="7K42")
    # Wipers, aerial, roof light.
    for y0, y1 in ((0.10, 0.62), (-0.50, 0.02)):
        m.add(s.strip("x+", [(y0, 1.005), (y1, 1.05)], 0.018, 0.022), RUBBER)
    m.add(rod((-1.75, -0.6, 1.0), (-1.95, -0.62, 1.65), 0.006, 4), RUBBER)
    m.add(box((0.24, 0.96, 0.035), (-0.40, 0, 1.50), 0.01), RUBBER)
    lamp = loft([[(x * k - 0.40, y * j, z) for x, y in ((0.10, -0.45), (0.10, 0.45), (-0.10, 0.45), (-0.10, -0.45))]
                 for k, j, z in ((1.0, 1.0, 1.515), (1.0, 1.0, 1.54), (0.62, 0.93, 1.70), (0.45, 0.9, 1.715))])
    m.add(lamp, "Light__FFF0C8")
    for sy in (1, -1):
        m.add(box((0.18, 0.07, 0.10), (-0.40, sy * 0.47, 1.565), 0.02), AMBER)
    for R, dx in ((rot(0, 0, 90) @ rot(-13), 0.0915), (rot(0, 0, -90) @ rot(-13), -0.0915)):
        m.add(text("TAXI", 0.105, 0.012, (dx * 1.0 - 0.40, 0, 1.617), R), RUBBER, angle=20)
    return m


@prop((4.8, 2.1, 1.45), (3000, 13000))
def Sedan():
    main = paint("39424E")
    m, s = saloon("SM_Sedan", 2, main, dict(
        L=4.78, hw=0.925, r=0.34, axles=(1.42, -1.38), z0=0.17, crease=0.70, nose=0.52, tail=0.68, bow=(0.30, 0.16), ends=(0.17, 0.13),
        proud={3: 0.03, 4: 0.03, 5: 0.02}, corner=0.20, screen=(0.24, 0.18), trim="Steel", rim="spokes",
        sill=([-2.4, -1.8, -1.0, 1.2, 1.9, 2.4], [0.10, 0.04, 0, 0, 0.02, 0.03]),
        shoulder=([-2.4, -2.1, -1.3, 0.8, 1.7, 2.4], [0.90, 0.955, 0.95, 0.895, 0.82, 0.66]),
        deck=([-2.4, -2.2, -1.7, 0.8, 1.6, 2.15, 2.4], [0.96, 1.045, 1.055, 0.955, 0.90, 0.80, 0.68]),
        plan=([-2.4, -2.0, -1.2, 0.6, 1.5, 2.1, 2.4], [0.88, 0.955, 1.0, 0.985, 0.985, 0.92, 0.82]),
        roof=[(0.80, 1.36, -1.98, 0.86), (0.95, 1.10, -1.86, 0.85), (1.12, 0.72, -1.55, 0.79), (1.28, 0.32, -1.20, 0.715), (1.365, 0.06, -0.96, 0.65),
              (1.415, -0.12, -0.78, 0.555), (1.435, -0.26, -0.62, 0.38), (1.44, -0.36, -0.5, 0.16)],
        glass=[("y+", [[(0.92, 0.965), (0.12, 1.325), (-0.42, 1.345), (-0.92, 1.315), (-1.55, 1.0)],
                       [(0.55, 0.99), (0.55, 1.10), (0.12, 1.295), (-0.35, 1.315), (-0.35, 0.99)],
                       [(-0.42, 0.99), (-0.42, 1.315), (-0.88, 1.29), (-1.12, 1.17), (-1.12, 0.995)],
                       [(-1.17, 1.0), (-1.17, 1.14), (-1.42, 1.02)]]),
               ("x+", [[(-0.78, 1.0), (0.78, 1.0), (0.60, 1.36), (-0.60, 1.36)], [(-0.745, 1.02), (0.745, 1.02), (0.575, 1.345), (-0.575, 1.345)]]),
               ("x-", [[(-0.74, 1.07), (0.74, 1.07), (0.60, 1.35), (-0.60, 1.35)], [(-0.71, 1.09), (0.71, 1.09), (0.575, 1.335), (-0.575, 1.335)]])],
        lines=[[(0.95, 0.90), (1.00, 0.60), (0.92, 0.30)], [(-0.385, 0.97), (-0.40, 0.30)], [(-1.42, 0.98), (-1.22, 0.80), (-0.98, 0.52), (-0.93, 0.30)],
               [(0.92, 0.305), (-0.93, 0.305)]],
        handles=[-0.22, -1.10], hood=[[(1.10, 0.76), (1.95, 0.70), (2.16, 0.50)], [(-1.98, 0.70), (-2.30, 0.66)]],
        mirror=(0.72, 0.78, 0.99, main)))
    m.add(s.strip("y+", [(1.0, 0.36), (-0.95, 0.40)], 0.04, 0.010), RUBBER, both=True)
    m.add(s.plate("x+", rounded([(-0.36, 0.44), (0.36, 0.44), (0.47, 0.585), (-0.47, 0.585)], 0.04), 0.006), "Steel")
    m.add(s.plate("x+", rounded([(-0.34, 0.455), (0.34, 0.455), (0.44, 0.572), (-0.44, 0.572)], 0.03), 0.011), RUBBER)
    for z in (0.485, 0.515, 0.545):
        m.add(s.strip("x+", [(-0.36, z), (0.36, z)], 0.008, 0.02), "Steel")
    for sy in (1, -1):
        m.add(s.plate("x+", rounded([(sy * 0.50, 0.50), (sy * 0.76, 0.57), (sy * 0.76, 0.665), (sy * 0.52, 0.60)], 0.02), 0.008), RUBBER)
        m.add(s.plate("x+", rounded([(sy * 0.52, 0.525), (sy * 0.74, 0.585), (sy * 0.74, 0.65), (sy * 0.54, 0.59)], 0.02), 0.014), HEAD)
        m.add(s.plate("x-", rounded([(sy * 0.40, 0.80), (sy * 0.76, 0.78), (sy * 0.76, 0.90), (sy * 0.42, 0.89)], 0.02), 0.010), TAIL)
        m.add(s.plate("x+", rounded([(sy * 0.62, 0.29), (sy * 0.72, 0.29), (sy * 0.72, 0.35), (sy * 0.62, 0.35)], 0.02), 0.012), HEAD)
    for side, z in (("x+", 0.41), ("x-", 0.72)):
        number_plate(m, s, side, z)
    for y0, y1 in ((0.10, 0.62), (-0.50, 0.02)):
        m.add(s.strip("x+", [(y0, 1.01), (y1, 1.05)], 0.016, 0.02), RUBBER)
    return m


def tall_hull(m, L, hw, z0, belt, shoulder, deck, plan, main, axles, r, ends, bow, proud, nose, tail, crown=0.90, belt_fn=None, stations=30):
    """Van, bus and lorry cab: walls that rise well above the belt line."""
    zs, zd, pl = curve(*shoulder), curve(*deck), curve(*plan)

    def rows(x):
        W, s, d = hw * float(pl(x)), float(zs(x)), float(zd(x))
        b = min(belt, s - 0.11)
        up = [(W * (1 - (1 - crown) * k * k), b + (s - 0.07 - b) * k) for k in (0.35, 0.7, 1.0)]
        return [(0, z0), (0.55 * W, z0), (0.94 * W, z0 + 0.01), (0.98 * W, z0 + 0.05), (0.99 * W, z0 + 0.16), (W, z0 + 0.32), (W, b - 0.04), (0.998 * W, b)] + up + [
            (W * (crown - 0.025), s - 0.015), (W * (crown - 0.09), s + 0.35 * (d - s)), (0.55 * W, s + 0.8 * (d - s)), (0.25 * W, s + 0.96 * (d - s)), (0, d)]
    ra = r + 0.07
    body = arches(hull(L, rows, hw, nose, tail, bow, proud, ends, stations), axles, ra, hw, r, 0.36)
    m.add(body, body_paint(axles, ra, hw, r, main, z0 + 0.03, belt_fn), angle=32)
    s = Surface(body)
    for x in axles:
        a = np.radians(np.linspace(-8, 188, 22))
        m.add(s.strip("y+", np.stack([x + (ra + 0.025) * np.cos(a), r + (ra + 0.025) * np.sin(a)], 1), 0.05, 0.016), RUBBER, both=True, angle=50)
    return s


def quad(x0, x1, z0, z1):
    return [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]


@prop((5.7, 2.4, 2.55), (2500, 14000))
def Van():
    m = Model("SM_Van", 3)
    main = paint("C9C6BC")
    s = tall_hull(m, 5.6, 1.0, 0.26, 0.98, ([-2.8, 0.9, 1.35, 1.75, 2.1, 2.8], [2.18, 2.18, 1.98, 1.42, 1.09, 0.93]),
                  ([-2.8, -2.5, 0.75, 1.25, 1.70, 2.05, 2.5, 2.8], [2.24, 2.34, 2.36, 2.17, 1.55, 1.20, 1.10, 0.98]),
                  ([-2.8, -2.4, 1.5, 2.3, 2.8], [0.95, 1.0, 1.0, 0.95, 0.86]), main, (1.80, -1.62), 0.35,
                  (0.14, 0.06), (0.14, 0.02), {3: 0.05, 4: 0.07, 5: 0.04}, 0.66, 1.2, crown=0.92)
    m.add(s.plate("x+", rounded([(-0.86, 1.27), (0.86, 1.27), (0.72, 2.03), (-0.72, 2.03)], 0.06), 0.010, step=0.1), RUBBER, angle=60)
    m.add(s.plate("x+", rounded([(-0.82, 1.31), (0.82, 1.31), (0.69, 1.99), (-0.69, 1.99)], 0.05), 0.017), GLASS, angle=60)
    m.add(s.plate("y+", rounded([(1.52, 1.10), (1.05, 1.90), (0.32, 1.90), (0.32, 1.10)], 0.05), 0.004), RUBBER, both=True, angle=60)
    m.add(s.plate("y+", rounded([(1.44, 1.14), (1.02, 1.86), (0.36, 1.86), (0.36, 1.14)], 0.05), 0.010), GLASS, both=True, angle=60)
    for sy in (1, -1):
        q = quad(sy * 0.08, sy * 0.76, 1.22, 1.90)
        m.add(s.plate("x-", rounded(q, 0.06), 0.004), RUBBER)
        m.add(s.plate("x-", rounded(quad(sy * 0.12, sy * 0.72, 1.26, 1.86), 0.05), 0.010), GLASS)
        m.add(s.plate("x-", rounded(quad(sy * 0.80, sy * 0.90, 0.95, 1.40), 0.02), 0.014), TAIL)
        m.add(s.plate("x+", rounded([(sy * 0.50, 0.72), (sy * 0.80, 0.74), (sy * 0.80, 0.95), (sy * 0.52, 0.93)], 0.03), 0.008), RUBBER)
        m.add(s.plate("x+", rounded([(sy * 0.52, 0.745), (sy * 0.72, 0.755), (sy * 0.72, 0.925), (sy * 0.54, 0.91)], 0.03), 0.015), HEAD)
        m.add(s.plate("x+", rounded([(sy * 0.735, 0.76), (sy * 0.79, 0.765), (sy * 0.79, 0.93), (sy * 0.735, 0.925)], 0.015), 0.014), AMBER)
    m.add(s.plate("x+", rounded(quad(-0.46, 0.46, 0.72, 0.92), 0.03), 0.008), RUBBER)
    for z in (0.77, 0.82, 0.87):
        m.add(s.strip("x+", [(-0.44, z), (0.44, z)], 0.016, 0.022), "Steel")
    for x in (("x+", 0.46), ("x-", 0.44)):
        m.add(s.strip(x[0], [(-0.74, x[1]), (0.74, x[1])], 0.13, 0.03), RUBBER)
    for side, z in (("x+", 0.52), ("x-", 0.80)):
        number_plate(m, s, side, z)
    m.add(s.strip("x-", [(0, 0.60), (0, 2.12)], 0.016), RUBBER)
    m.add(s.strip("x-", [(-0.86, 0.60), (-0.86, 2.10), (0.86, 2.10), (0.86, 0.60)], 0.016), RUBBER)
    m.add(box((0.05, 0.24, 0.05), (-2.83, -0.14, 1.05), 0.015), RUBBER)
    for path in ([(1.50, 1.08), (1.42, 0.86), (1.32, 0.36)], [(0.26, 2.05), (0.26, 0.36)], [(-1.02, 2.05), (-1.02, 0.80)], [(0.26, 2.05), (1.0, 2.0)],
                 [(1.32, 0.36), (-1.02, 0.36)]):
        m.add(s.strip("y+", path, 0.016, 0.006, step=0.14), RUBBER, both=True)
    m.add(s.strip("y-", [(-0.05, 1.98), (-2.45, 1.98)], 0.04, 0.012), RUBBER)
    m.add(s.strip("y+", [(1.30, 0.62), (-1.15, 0.62)], 0.09, 0.018), RUBBER, both=True)
    for x, z in ((0.42, 0.98), (-0.02, 0.98)):
        m.add(box((0.17, 0.05, 0.04), (x, 1.01, z), 0.012), RUBBER, both=True)
    # A plain painted band and ladder rack: a tradesman's van without a name.
    for z, w in ((1.40, 0.16), (1.25, 0.05)):
        m.add(s.strip("y+", [(0.18, z), (-2.52, z)], w, 0.006), paint("2F5D50"), both=True)
    for x in (0.55, -0.70, -1.95):
        m.add(beam((x, -0.82, 2.46), (x, 0.82, 2.46), 0.05, 0.05), "Steel")
        m.add(beam((x, 0.78, 2.26), (x, 0.78, 2.45), 0.045, 0.045), "Steel", both=True)
    m.add(beam((0.75, 0.78, 2.50), (-2.15, 0.78, 2.50), 0.05, 0.05), "Steel", both=True)
    for y in (0.12, 0.50):
        m.add(beam((0.95, y, 2.52), (-2.35, y, 2.52), 0.035, 0.08), "Wood__C9A24A")
    for i in range(11):
        m.add(rod((0.80 - i * 0.3, 0.12, 2.52), (0.80 - i * 0.3, 0.50, 2.52), 0.016, 5), "Wood__C9A24A")
    for x in (1.80, -1.62):
        for y in (1, -1):
            wheel(m, x, y * 0.86, 0.35, 0.23, style="holes")
        m.add(rod((x, -0.75, 0.32), (x, 0.75, 0.32), 0.05, 6), RUBBER)
    mirror_pair(m, 1.28, 0.98, 1.22, RUBBER, (0.12, 0.18, 0.28))
    return m


@prop((8.2, 2.6, 3.55), (2500, 14000))
def Truck():
    m = Model("SM_Truck", 4)
    cab, side = paint("7E2F26"), paint("D9D4C6")
    # Cab: a short hull, moved to the front of the chassis.
    c = Model("cab", 4)
    s = tall_hull(c, 2.7, 1.05, 0.42, 1.28, ([-1.35, -0.15, 0.35, 0.62, 0.8, 1.35], [2.32, 2.32, 2.02, 1.52, 1.29, 1.12]),
                  ([-1.35, -1.1, -0.2, 0.28, 0.58, 0.8, 1.15, 1.35], [2.40, 2.47, 2.48, 2.24, 1.70, 1.42, 1.32, 1.20]),
                  ([-1.35, -1.0, 0.5, 1.0, 1.35], [0.98, 1.0, 1.0, 0.95, 0.87]), cab, (0.52,), 0.45, (0.12, 0.03), (0.16, 0.0),
                  {3: 0.05, 4: 0.09, 5: 0.06}, 0.86, 1.3, crown=0.93, stations=26)
    c.add(s.plate("x+", rounded([(-0.88, 1.50), (0.88, 1.50), (0.76, 2.16), (-0.76, 2.16)], 0.06), 0.010, step=0.1), RUBBER, angle=60)
    c.add(s.plate("x+", rounded([(-0.84, 1.54), (0.84, 1.54), (0.73, 2.12), (-0.73, 2.12)], 0.05), 0.017), GLASS, angle=60)
    c.add(s.plate("y+", rounded([(0.50, 1.36), (0.10, 2.10), (-0.72, 2.10), (-0.72, 1.36)], 0.05), 0.004), RUBBER, both=True, angle=60)
    c.add(s.plate("y+", rounded([(0.43, 1.40), (0.08, 2.06), (-0.68, 2.06), (-0.68, 1.40)], 0.05), 0.010), GLASS, both=True, angle=60)
    c.add(s.plate("x+", rounded(quad(-0.52, 0.52, 0.84, 1.13), 0.04), 0.008), "Steel")
    c.add(s.plate("x+", rounded(quad(-0.49, 0.49, 0.865, 1.105), 0.03), 0.013), RUBBER)
    for z in (0.91, 0.96, 1.01, 1.06):
        c.add(s.strip("x+", [(-0.48, z), (0.48, z)], 0.02, 0.026), "Steel")
    for sy in (1, -1):
        c.add(s.plate("x+", rounded(quad(sy * 0.60, sy * 0.82, 0.86, 1.09), 0.04), 0.014), HEAD)
        c.add(s.plate("x+", rounded(quad(sy * 0.835, sy * 0.885, 0.87, 1.08), 0.015), 0.013), AMBER)
    for path in ([(0.55, 1.30), (0.44, 1.05), (0.05, 0.96), (0.0, 0.50)], [(-0.80, 2.2), (-0.80, 0.50)], [(0.0, 0.50), (-0.80, 0.50)]):
        c.add(s.strip("y+", path, 0.016, 0.006, step=0.14), RUBBER, both=True)
    c.add(box((0.17, 0.05, 0.04), (-0.62, 1.055, 1.22), 0.012), RUBBER, both=True)
    m.V, m.F, m.UV, m.M = [v + (2.70, 0, 0.06) for v in c.V], c.F, c.UV, c.M
    m.A, m.S, m.n, m.shells, m.slots, m.open = c.A, c.S, c.n, c.shells, c.slots, c.open
    m.add(slab(3.98, 4.16, -1.02, 1.02, 0.50, 0.76, 0.04), "Steel")
    m.add(box((0.02, 0.32, 0.15), (4.17, 0, 0.63)), "Steel__E9D27A")
    for y in (-0.6, -0.2, 0.2, 0.6):
        m.add(box((0.06, 0.12, 0.05), (2.55, y, 2.56), 0.015), AMBER)
    mirror_pair(m, 3.05, 1.05, 1.95, RUBBER, (0.10, 0.20, 0.42))
    for sy in (1, -1):                                        # steps and tank
        m.add(box((0.70, 0.24, 0.05), (2.25, sy * 0.95, 0.52), 0.01), "Steel")
    m.add(lathe([(0.25, 0), (0.28, 0.03), (0.28, 0.87), (0.25, 0.9)], 14).turn(rot(0, 90)).move(0.75, 0.80, 0.70), "Steel")
    m.add(box((0.7, 0.4, 0.4), (1.1, -0.80, 0.70), 0.03), RUBBER)
    # Chassis.
    m.add(ibeam((-3.8, 0.42, 0.82), (3.6, 0.42, 0.82), 0.09, 0.24), RUBBER, both=True)
    for x in (-3.6, -2.0, -0.6, 0.8, 2.0):
        m.add(beam((x, -0.42, 0.82), (x, 0.42, 0.82), 0.12, 0.16), RUBBER)
    # Box body: posts and rails around flat panels with ribs.
    x0, x1, hw, z0, z1 = -3.98, 1.42, 1.22, 1.02, 3.55
    m.add(slab(x0 + 0.03, x1 - 0.03, -hw + 0.03, hw - 0.03, z0, z1 - 0.03), side)
    m.add(slab(x0, x1, -hw, hw, z0 - 0.06, z0 + 0.10, 0.015), "Steel")
    for y in (-hw + 0.04, hw - 0.04):
        m.add(slab(x0, x1, y - 0.045, y + 0.045, z1 - 0.13, z1, 0.02), "Steel")
        for x in (x0 + 0.05, x1 - 0.05):
            m.add(slab(x - 0.055, x + 0.055, y - 0.05, y + 0.05, z0, z1, 0.02), "Steel")
    for x in (x0 + 0.045, x1 - 0.045):
        m.add(slab(x - 0.045, x + 0.045, -hw, hw, z1 - 0.13, z1 + 0.002, 0.02), "Steel")
    for i in range(1, 13):
        x = x0 + (x1 - x0) * i / 13
        m.add(slab(x - 0.02, x + 0.02, hw - 0.035, hw - 0.008, z0 + 0.1, z1 - 0.13), side, both=True)
    for i in range(1, 6):
        m.add(slab(x1 - 0.034, x1 - 0.008, -hw + 2 * hw * i / 6 - 0.02, -hw + 2 * hw * i / 6 + 0.02, z0 + 0.1, z1 - 0.13), side)
    # A painted band along the sides, laid between the ribs.
    for i in range(13):
        a, b = x0 + (x1 - x0) * i / 13 + 0.022, x0 + (x1 - x0) * (i + 1) / 13 - 0.022
        a, b = max(a, x0 + 0.11), min(b, x1 - 0.11)
        m.add(slab(a, b, hw - 0.04, hw - 0.026, 1.75, 2.35), paint("3B6B7A"), both=True)
    m.add(text("MOVING & STORAGE", 0.36, 0.03, (-1.28, -hw + 0.001, 2.86), spacing=1.06), cab, angle=20)
    m.add(text("MOVING & STORAGE", 0.36, 0.03, (-1.28, hw - 0.001, 2.86), rot(0, 0, 180), spacing=1.06), cab, angle=20)
    # Roller door, lamps, tail lift.
    for i in range(9):
        z = z0 + 0.13 + i * 0.255
        m.add(slab(x0 - 0.004, x0 + 0.05, -1.05, 1.05, z, z + 0.245, 0.012), side)
    for sy in (1, -1):
        m.add(box((0.05, 0.10, 0.10), (x0 - 0.02, sy * 1.12, 3.38), 0.01), TAIL)
        m.add(box((0.06, 0.16, 0.28), (x0 - 0.01, sy * 0.95, 0.80), 0.02), TAIL)
        m.add(slab(x0 - 0.03, x0 + 0.03, sy * 1.02 - 0.03, sy * 1.02 + 0.03, 0.55, 1.0), "Steel")
        m.add(box((0.02, 0.55, 0.45), (-3.62, sy * 0.92, 0.42)), RUBBER)
    m.add(slab(x0 - 0.10, x0 + 0.02, -1.15, 1.15, 0.50, 0.62, 0.02), "Steel")
    m.add(box((0.02, 0.32, 0.15), (x0 - 0.11, 0.3, 0.56)), "Steel__E9D27A")
    for x in (3.22, -2.45):
        m.add(rod((x, -0.8, 0.45), (x, 0.8, 0.45), 0.08, 8), RUBBER)
    for sy in (1, -1):
        wheel(m, 3.22, sy * 0.90, 0.45, 0.26, "Steel", "nuts", dish=0.02)
        wheel(m, -2.45, sy * 1.03, 0.45, 0.25, "Steel", "holes", dish=0.13)
        wheel(m, -2.45, sy * 0.73, 0.45, 0.25, "Steel", None, dish=0.13)
        g = np.radians(np.linspace(15, 165, 9))
        arc = np.stack([-2.45 + 0.56 * np.cos(g), np.full(9, sy * 0.88), 0.45 + 0.545 * np.sin(g)], 1)
        m.add(sweep(arc, rect(0.02, 0.60), up=(0, 1, 0)), RUBBER)
    return m


@prop((12.8, 3.1, 3.3), (2500, 18000))
def Bus():
    m = Model("SM_Bus", 5)
    main, blue = paint("DCDDD8"), paint("274B73")
    L, hw = 12.1, 1.275

    def band(c, n):
        return blue if c[2] < 0.64 or c[2] > 2.86 else None
    s = tall_hull(m, L, hw, 0.32, 1.16, ([-6.05, 6.05], [2.93, 2.93]), ([-6.05, -5.8, 5.8, 6.05], [3.02, 3.10, 3.10, 3.02]),
                  ([-6.05, -5.7, 5.5, 6.05], [0.985, 1.0, 1.0, 0.965]), main, (3.45, -2.95), 0.48, (0.16, 0.12), (0.10, 0.03),
                  {3: 0.05, 4: 0.07, 5: 0.05}, 1.7, 1.7, crown=0.975, belt_fn=band, stations=32)

    # A row of windows on both sides; doors on the kerb side (-y).
    def panes(side, spans, z0=1.32, z1=2.52):
        m.add(s.plate(side, rounded(quad(spans[0][0] + 0.05, spans[-1][1] - 0.05, z0 - 0.05, z1 + 0.05), 0.08), 0.004, step=0.5), RUBBER, angle=60)
        for a, b in spans:
            m.add(s.plate(side, rounded(quad(a, b, z0, z1), 0.06, 3), 0.010, step=0.5, rings=(0.5,)), GLASS, angle=60)
            m.add(s.strip(side, [(a, z1 - 0.33), (b, z1 - 0.33)], 0.03, 0.016, step=2), RUBBER)
    xs = np.linspace(4.55, -4.75, 9)
    panes("y+", [(a - 0.03, b + 0.03) for a, b in zip(xs, xs[1:])])
    m.add(s.plate("y+", rounded(quad(5.72, 4.78, 1.20, 2.52), 0.08), 0.010, step=0.5), GLASS)
    front, back = np.linspace(4.35, 0.35, 4), np.linspace(-1.30, -4.75, 4)
    panes("y-", [(a - 0.03, b + 0.03) for a, b in zip(front, front[1:])])
    panes("y-", [(a - 0.03, b + 0.03) for a, b in zip(back, back[1:])])
    for a, b in ((5.68, 4.56), (0.12, -1.10)):
        m.add(s.plate("y-", rounded(quad(a, b, 0.42, 2.66), 0.06), 0.006, step=0.5), RUBBER, angle=60)
        mid = (a + b) / 2
        for c, d in ((a - 0.06, mid + 0.03), (mid - 0.03, b + 0.06)):
            m.add(s.plate("y-", rounded(quad(c, d, 0.55, 2.55), 0.08, 3), 0.014, step=0.5), GLASS, angle=60)
            m.add(rod((c - 0.07, -hw - 0.05, 0.9), (c - 0.07, -hw - 0.05, 1.7), 0.018, 6), paint("F2C21A"))
    # Front: wide screen, sign with an invented route, lamps, wipers, bicycle rack.
    m.add(s.plate("x+", rounded(quad(-1.05, 1.05, 1.12, 2.80), 0.12), 0.008), RUBBER, angle=60)
    for sy in (1, -1):
        m.add(s.plate("x+", rounded(quad(sy * 0.02, sy * 1.07, 1.18, 2.38), 0.10), 0.012), GLASS, angle=60)
        m.add(rod((6.10, sy * 0.15, 1.18), (6.09, sy * 0.72, 1.86), 0.014, 5), RUBBER)
        m.add(s.plate("x+", rounded(quad(sy * 0.72, sy * 1.04, 0.70, 0.90), 0.05), 0.012), RUBBER)
        m.add(s.plate("x+", rounded(quad(sy * 0.74, sy * 0.87, 0.72, 0.88), 0.05), 0.020), HEAD)
        m.add(s.plate("x+", rounded(quad(sy * 0.89, sy * 1.02, 0.72, 0.88), 0.05), 0.020), HEAD)
        m.add(s.plate("x+", rounded(quad(sy * 0.94, sy * 1.06, 1.00, 1.08), 0.02), 0.014), AMBER)
        for z in (0.95, 1.12, 1.29):
            m.add(s.plate("x-", rounded(quad(sy * 1.00, sy * 1.12, z, z + 0.13), 0.04), 0.016), TAIL if z < 1.2 else AMBER)
        m.add(box((0.05, 0.10, 0.05), (5.92, sy * 0.9, 3.05), 0.01), AMBER)
    m.add(s.plate("x+", rounded(quad(-0.95, 0.95, 2.46, 2.76), 0.03), 0.014), RUBBER)
    m.add(s.letters("x+", "B 17 HARBOR LOOP", 0.13, (0, 2.61), 0.022), AMBER, angle=20)
    m.add(s.plate("y-", quad(4.4, 3.2, 2.62, 2.82), 0.010, rings=(), step=2), RUBBER)
    m.add(s.letters("y-", "B 17", 0.13, (3.8, 2.72), 0.016), AMBER, angle=20)
    m.add(s.strip("x+", [(-1.10, 0.52), (1.10, 0.52)], 0.20, 0.02), RUBBER)
    for y in (-0.62, 0.62):
        m.add(tube(catmull([(6.10, y, 0.62), (6.62, y, 0.62), (6.66, y, 0.95)], 0.15), 0.02, 6), "Steel")
    for x in (6.35, 6.62):
        m.add(rod((x, -0.72, 0.64), (x, 0.72, 0.64), 0.02, 6), "Steel")
    # Rear: grilles and engine door.
    m.add(s.plate("x-", rounded(quad(-0.90, 0.90, 0.58, 1.60), 0.05), 0.012), blue)
    m.add(s.plate("x-", rounded(quad(-0.80, 0.80, 1.05, 1.50), 0.03), 0.018), RUBBER)
    for i in range(6):
        m.add(s.strip("x-", [(-0.78, 1.10 + 0.07 * i), (0.78, 1.10 + 0.07 * i)], 0.03, 0.035), "Steel")
    m.add(s.plate("x-", rounded(quad(-0.95, 0.95, 1.85, 2.60), 0.08), 0.010), GLASS)
    m.add(s.letters("x-", "17", 0.2, (0, 2.76), 0.012), AMBER, angle=20)
    # Roof: cooling units, hatches, pods.
    m.add(box((2.6, 1.7, 0.26), (-3.9, 0, 3.17), 0.06), main)
    for i in range(7):
        m.add(box((0.10, 1.4, 0.03), (-4.8 + 0.3 * i, 0, 3.30)), RUBBER)
    m.add(box((1.5, 1.5, 0.18), (2.2, 0, 3.14), 0.05), main)
    for x in (4.4, -0.6):
        m.add(box((0.75, 0.75, 0.08), (x, 0, 3.12), 0.03), RUBBER)
    # Side panel seams, reflectors.
    for x in (2.55, 1.35, 0.20, -1.15, -4.25):
        m.add(s.strip("y+", [(x, 1.12), (x, 0.42)], 0.014), RUBBER)
    for x in (2.55, 1.35, -4.25):
        m.add(s.strip("y-", [(x, 1.12), (x, 0.42)], 0.014), RUBBER)
    for side in ("y+", "y-"):
        for x in (5.0, 0.6, -5.4) if side == "y+" else (2.0, -5.4):
            m.add(s.plate(side, quad(x, x + 0.12, 0.92, 0.97), 0.012, rings=()), AMBER)
    m.add(s.strip("y+", [(5.6, 1.17), (-5.9, 1.17)], 0.035, 0.012, step=0.6), RUBBER)
    for a, b in ((4.5, 0.2), (-1.2, -5.9)):
        m.add(s.strip("y-", [(a, 1.17), (b, 1.17)], 0.035, 0.012, step=0.6), RUBBER)
    for sy in (1, -1):
        m.add(tube(catmull([(6.02, sy * 1.15, 2.80), (6.35, sy * 1.30, 2.78), (6.38, sy * 1.40, 2.50)], 0.15), 0.022, 6), RUBBER)
        m.add(box((0.10, 0.24, 0.42), (6.38, sy * 1.42, 2.28), 0.04), RUBBER)
        m.add(box((0.012, 0.19, 0.34), (6.325, sy * 1.42, 2.28)), "Steel")
        wheel(m, 3.45, sy * 1.10, 0.48, 0.28, "Steel", "nuts", dish=0.02)
        wheel(m, -2.95, sy * 1.10, 0.48, 0.28, "Steel", "holes", dish=0.12)
        wheel(m, -2.95, sy * 0.79, 0.48, 0.28, "Steel", None, dish=0.12)
    for x in (3.45, -2.95):
        m.add(rod((x, -0.95, 0.48), (x, 0.95, 0.48), 0.09, 8), RUBBER)
    return m


# ================================================================================================ street furniture
IRON = paint("27332D")
GALV = "Steel__9DA3A0"


def round_path(points, r, step=0.12):
    """A polyline with its corners rounded, in space."""
    p, out = np.asarray(points, float), []
    out.append(p[0])
    for i in range(1, len(p) - 1):
        a, b, c = p[i - 1], p[i], p[i + 1]
        d = min(r, 0.49 * np.linalg.norm(a - b), 0.49 * np.linalg.norm(c - b))
        s, e = b + unit(a - b) * d, b + unit(c - b) * d
        n = max(3, int(d * 1.6 / step))
        t = np.linspace(0, 1, n + 1)[:, None]
        out += list((1 - t) ** 2 * s + 2 * t * (1 - t) * b + t * t * e)
    out.append(p[-1])
    return np.array(out)


def handrail(m, path, mat, height=1.05, every=1.6, r=0.028, n=5, mids=(0.55,), kick=False):
    """Posts and rails along a path on the floor."""
    p = np.asarray(path, float)
    up = np.array([0, 0, 1.0])
    for h in tuple(mids) + (1.0,):
        q = p + up * height * h
        for a, b in zip(q, q[1:]):
            m.add(rod(a, b, r, n), mat, angle=60)
    for i, (a, b) in enumerate(zip(p, p[1:])):
        k = max(1, int(round(np.linalg.norm(b - a) / every)))
        for j in range(0 if i == 0 else 1, k + 1):
            c = a + (b - a) * j / k
            m.add(rod(c - up * 0.03, c + up * (height + r * 0.5), r, 4), mat)
        if kick:
            m.add(beam(a + up * 0.08, b + up * 0.08, 0.02, 0.15), mat)


def flight(m, a, b, width, mat, rise=0.22, rails=(1, -1), tread="Steel"):
    """A steel stair from a to b (centres of the first and last step)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    run = (b - a) * (1, 1, 0)
    side = np.cross((0, 0, 1), unit(run))
    n = max(2, int(round((b[2] - a[2]) / rise)))
    deep = np.linalg.norm(run) / n + 0.03
    R = np.stack([unit(run), side, (0, 0, 1)], 1)
    for i in range(n):
        m.add(box((deep, width, 0.04)).put(R, a + (b - a) * (i + 1) / n), tread)
    for s in (1, -1):
        o = side * s * (width / 2 + 0.03)
        m.add(beam(a + o, b + o, 0.05, 0.28), mat)
        if s in rails:
            handrail(m, [a + o, b + o], mat, 1.0, 1.4)


def ladder(m, x, y, z0, z1, R, mat, width=0.45, step=0.33, r=0.025):
    """Two stiles and rungs; R turns it about its foot, its back is towards +y before turning."""
    at = np.array([x, y, 0.0])
    for s in (1, -1):
        m.add(rod((s * width / 2, 0, z0), (s * width / 2, 0, z1), r, 5).put(R, at), mat)
    for z in np.arange(z0 + step / 2, z1, step):
        m.add(rod((-width / 2, 0, z), (width / 2, 0, z), r * 0.8, 4).put(R, at), mat)


@prop((2.5, 0.5, 8.5), (900, 6000), False)
def Lamp():
    """The old crook-armed city lamp: fluted cast-iron post, curved arm with a scroll, bell-shaped lantern over the road (+X)."""
    m = Model("SM_Lamp", 10)
    m.add(lathe([(0.30, 0), (0.30, 0.10), (0.26, 0.14), (0.25, 0.55), (0.28, 0.60), (0.28, 0.66), (0.22, 0.72), (0.17, 1.15), (0.20, 1.19), (0.20, 1.26), (0.14, 1.32), (0.13, 1.40)], 8, phase=0.5), IRON, angle=30)
    m.add(box((0.02, 0.20, 0.34), (0.236, 0, 0.34), 0.008), IRON)

    def fluted(r):
        a = 2 * math.pi * np.arange(24) / 24
        q = r * np.where(np.arange(24) % 2, 0.86, 1.0)
        return np.stack([q * np.cos(a), q * np.sin(a)], 1)
    m.add(sweep([(0, 0, 1.35), (0, 0, 3.6), (0, 0, 6.0)], fluted(0.115), (1, 0.85, 0.70)), IRON, angle=25)
    for z, r in ((3.6, 0.13), (6.0, 0.13), (6.5, 0.10)):
        m.add(lathe([(r * 0.6, z - 0.10), (r, z - 0.05), (r * 1.12, z), (r, z + 0.05), (r * 0.6, z + 0.10)], 12), IRON)
    # The crook.
    a = np.radians(np.linspace(180, 8, 15))
    arc = np.stack([0.98 + 0.98 * np.cos(a), np.zeros(15), 7.38 + 1.05 * np.sin(a)], 1)
    path = np.vstack([[(0, 0, 5.9), (0, 0, 6.6), (0, 0, 7.1)], arc, [(1.965, 0, 7.38)]])
    m.add(tube(path, 0.062, 8, np.linspace(1.15, 0.72, len(path))), IRON, angle=60)
    # Scrolls inside the crook.
    for cx, cz, r0, turn0, sign, legs in ((0.60, 7.35, 0.42, 190, -1, 1.35), (0.27, 6.72, 0.22, 200, 1, 1.2)):
        t = np.linspace(0, 1, 22)
        ang = np.radians(turn0 + sign * 360 * legs * t)
        rad = r0 * (1 - 0.82 * t)
        m.add(sweep(np.stack([cx + rad * np.cos(ang), np.zeros(22), cz + rad * np.sin(ang)], 1), rect(0.05, 0.028), up=(0, 1, 0)), IRON, angle=50)
    m.add(ball(0.07, 8, 6).move(0.62, 0, 7.36), IRON)
    m.add(lathe([(0, 8.42), (0.045, 8.45), (0.025, 8.50), (0, 8.56)], 8).move(0.98, 0, 0), IRON)
    # Lantern.
    x = 1.96
    m.add(lathe([(0.03, 7.42), (0.055, 7.36), (0.05, 7.28), (0.10, 7.22), (0.14, 7.12), (0.15, 7.02), (0.27, 6.93), (0.30, 6.86), (0.28, 6.85), (0, 6.87)], 16).move(x), IRON, angle=45)
    m.add(lathe([(0.22, 6.90), (0.245, 6.80), (0.21, 6.66), (0.12, 6.57), (0, 6.54)], 14).move(x), "Light__FFD9A0", angle=80)
    # A small street sign on the post, and an old bill stuck around it.
    m.add(lathe([(0.119, 1.75), (0.124, 1.75), (0.122, 2.20), (0.117, 2.20)], 10, closed=True), paint("CFC7B0"))
    return m


def signal_head(m, at, yaw, lit, housing, tilt=0):
    """Three lenses with hoods, facing +X before turning."""
    R = rot(0, 0, yaw)
    at = np.asarray(at, float)
    m.add(box((0.24, 0.36, 1.06), bevel=0.03).put(R, at), housing)
    m.add(box((0.03, 0.50, 1.20), (0.05, 0, 0), 0.01).put(R, at), RUBBER)
    for i, on in enumerate(("Light__FF2415", "Light__FFB020", "Light__2EE57A")):
        z = 0.34 - 0.34 * i
        m.add(cyl(0.125, 0.03, 12).put(R @ rot(0, 90), at + R @ (0.115, 0, z)), on if i == lit else RUBBER)
        a = np.radians(np.linspace(-20, 200, 10))
        q = np.stack([0.145 * np.cos(a), 0.145 * np.sin(a)], 1)
        ring = np.vstack([q, q[::-1] * 0.92])
        hood = loft([np.column_stack([np.full(20, 0.10), ring[:, 0], ring[:, 1] + z]),
                     np.column_stack([0.27 + 0.09 * ring[:, 1] / 0.145, ring[:, 0], ring[:, 1] + z])])
        m.add(hood.put(R, at), RUBBER, angle=50)


@prop((7.5, 1.6, 7.4), (900, 6000), False)
def TrafficLight():
    """Octagonal post with a guyed mast arm over the road (+X). Red shows along +Y and -Y, green along the arm."""
    m = Model("SM_TrafficLight", 11)
    head = paint("E2A90F")
    m.add(lathe([(0.24, 0), (0.24, 0.06), (0.19, 0.10), (0.17, 0.60), (0.14, 0.66)], 8, phase=0.5), GALV, angle=30)
    m.add(lathe([(0.125, 0.5), (0.085, 7.05), (0.10, 7.08), (0.09, 7.16), (0, 7.24)], 8, phase=0.5), GALV, angle=30)
    m.add(box((0.02, 0.16, 0.30), (0.17, 0, 0.36), 0.006), GALV)
    m.add(tube([(0.05, 0, 5.55), (3.0, 0, 5.72), (6.9, 0, 5.88)], 0.075, 8, (1, 0.8, 0.6)), GALV)
    m.add(box((0.30, 0.30, 0.34), (0, 0, 5.55), 0.03), GALV)
    m.add(rod((0.05, 0, 7.02), (4.1, 0, 5.79), 0.018, 5), GALV)
    m.add(rod((0.05, 0, 6.90), (2.0, 0, 5.68), 0.014, 5), GALV)
    m.add(ball(0.07, 8, 5).move(6.92, 0, 5.88), GALV)
    for x in (3.55, 6.45):
        z = 5.55 + 0.05 * x
        m.add(box((0.12, 0.14, 0.12), (x, 0, z), 0.02), GALV)
        m.add(rod((x, 0, z - 0.62), (x, 0, z), 0.03, 6), GALV)
        for s in (1, -1):
            signal_head(m, (x, s * 0.17, z - 0.66), 90 * s, 0, head)
    for z, yaw, lit in ((3.45, 0, 2), (3.45, 180, 2), (3.0, 90, 0)):
        d = rot(0, 0, yaw) @ (0.30, 0, 0)
        signal_head(m, d + (0, 0, z), yaw, lit, head)
        for dz in (0.35, -0.35):
            m.add(rod((0, 0, z + dz), d + (0, 0, z + dz), 0.025, 6), GALV)
    # Walk signal, button, signs.
    m.add(box((0.24, 0.40, 0.40), (0, -0.34, 2.55), 0.03), head)
    for sx in (1, -1):
        m.add(box((0.02, 0.32, 0.32), (sx * 0.125, -0.34, 2.55)), RUBBER)
        hand = prism(rounded([(-0.06, -0.10), (0.06, -0.10), (0.09, 0.02), (0.06, 0.11), (-0.06, 0.11), (-0.09, 0.0)], 0.02, 2), 0.012, "x")
        m.add(hand.move(sx * 0.137 - 0.006, -0.34, 2.55), "Light__FF7A2A")
    m.add(rod((0, 0, 2.55), (0, -0.2, 2.55), 0.03, 6), GALV)
    green = paint("1E5B40")
    for z, yaw, word in ((6.42, 0, "HARBOR LN"), (6.20, 90, "GRANITE AV")):
        R = rot(0, 0, yaw)
        m.add(box((1.05, 0.02, 0.20), (0.62, 0, 0), 0.004).put(R, (0, 0, z)), green)
        m.add(text(word, 0.10, 0.008, (0.64, -0.014, 0), detail=1).put(R, (0, 0, z)), paint("E4E4DE"), angle=20)
        m.add(text(word, 0.10, 0.008, (0.64, 0.014, 0), rot(0, 0, 180), detail=1).put(R, (0, 0, z)), paint("E4E4DE"), angle=20)
    m.add(box((0.90, 0.02, 0.30), (0.62, -0.02, 4.62), 0.004), RUBBER)
    arrow = prism([(-0.36, -0.055), (0.12, -0.055), (0.12, -0.12), (0.36, 0), (0.12, 0.12), (0.12, 0.055), (-0.36, 0.055)], 0.012, "y")
    m.add(arrow.move(0.62, -0.038, 4.62), paint("E4E4DE"))
    m.add(arrow.move(0.62, -0.014, 4.62), paint("E4E4DE"))
    return m


@prop((0.5, 0.56, 0.95), (300, 2500))
def Hydrant():
    m = Model("SM_Hydrant", 12)
    black, top = RUBBER, "Steel"
    m.add(lathe([(0.21, 0), (0.21, 0.05), (0.13, 0.07), (0.125, 0.16), (0.12, 0.18), (0.115, 0.52), (0.15, 0.54), (0.15, 0.59), (0.12, 0.61), (0.12, 0.70)], 14), black, angle=30)
    for k in range(8):
        a = math.pi * k / 4
        m.add(cyl(0.018, 0.03, 6).move(0.175 * math.cos(a), 0.175 * math.sin(a), 0.045), top)
        m.add(cyl(0.014, 0.075, 6).move(0.135 * math.cos(a), 0.135 * math.sin(a), 0.53), black)
    m.add(lathe([(0.12, 0.66), (0.145, 0.67), (0.145, 0.71), (0.125, 0.74), (0.105, 0.82), (0.06, 0.87), (0.035, 0.875), (0.035, 0.94), (0, 0.945)], 14), top, angle=30)
    for yaw, r, l, z in ((0, 0.085, 0.24, 0.46), (90, 0.058, 0.23, 0.46), (-90, 0.058, 0.23, 0.46)):
        R = rot(0, 0, yaw) @ rot(0, 90)
        m.add(lathe([(r * 0.85, 0.08), (r * 0.85, l - 0.07), (r * 1.15, l - 0.06), (r * 1.15, l), (r * 0.5, l + 0.012), (r * 0.42, l + 0.05), (0, l + 0.05)], 12).put(R, (0, 0, z)), top, angle=30)
    return m


@prop((0.7, 0.7, 1.0), (400, 3000))
def Bin():
    """Green wire litter basket with a bag and rubbish."""
    m = Model("SM_Bin", 13)
    g = paint("24533F")
    for k in range(26):
        a = 2 * math.pi * k / 26
        c, s = math.cos(a), math.sin(a)
        m.add(beam((0.24 * c, 0.24 * s, 0.04), (0.33 * c, 0.33 * s, 0.93), 0.008, 0.032, up=(-s, c, 0)), g)
    for r, z, w in ((0.25, 0.06, 0.05), (0.283, 0.40, 0.035), (0.31, 0.66, 0.035), (0.337, 0.93, 0.06)):
        m.add(lathe([(r - 0.004, z - w / 2), (r + 0.010, z - w / 2), (r + 0.013, z + w / 2), (r - 0.001, z + w / 2)], 20, closed=True), g, angle=50)
    m.add(lathe([(0, 0.05), (0.22, 0.05), (0.30, 0.88), (0.35, 0.97), (0.335, 0.975), (0.28, 0.86), (0.22, 0.80), (0, 0.86)], 14), "Leaves__3A3A40", angle=70)
    for i in range(7):
        a, r = m.rng.uniform(0, 6.3), m.rng.uniform(0, 0.17)
        R = rot(*m.rng.uniform(-60, 60, 3))
        s = box((m.rng.uniform(0.08, 0.2), m.rng.uniform(0.08, 0.16), m.rng.uniform(0.05, 0.14)), bevel=0.015)
        m.add(s.put(R, (r * math.cos(a), r * math.sin(a), 0.89)), ["Wood", paint("CFC7B0"), "Steel"][i % 3])
    return m


@prop((0.63, 2.2, 0.97), (300, 3000))
def Bench():
    """Slatted park bench with hoop arms, facing +X."""
    m = Model("SM_Bench", 14)
    for y in (-0.95, 0, 0.95):
        m.add(tube(round_path([(0.28, y, 0), (0.28, y, 0.40), (-0.12, y, 0.38), (-0.30, y, 0.95)], 0.08), 0.024, 6), IRON)
        m.add(tube(round_path([(-0.30, y, 0), (-0.12, y, 0.38)], 0.05), 0.024, 6), IRON)
        a = 2 * math.pi * np.arange(18) / 18
        m.add(tube(np.stack([0.04 + 0.25 * np.cos(a), np.full(18, y), 0.50 + 0.20 * np.sin(a)], 1), 0.016, 5, closed=True), IRON)
    for i in range(5):
        x = 0.25 - i * 0.092
        m.add(box((0.075, 2.2, 0.04), (x, 0, 0.425 - 0.004 * i), 0.008), "Wood__B58A5E", grain=True)
    for i in range(4):
        t = 0.16 + i * 0.22
        m.add(box((0.032, 2.2, 0.095), (-0.105 - 0.18 * t * 1.0, 0, 0.42 + 0.53 * t), 0.008), "Wood__B58A5E", grain=True)
    return m


@prop((0.6, 0.6, 1.3), (200, 1500))
def Mailbox():
    m = Model("SM_Mailbox", 15)
    b = paint("2C4A78")
    a = np.radians(np.linspace(0, 180, 11))
    q = np.vstack([[(-0.27, 0.22), (0.27, 0.22)], np.stack([0.27 * np.cos(a), 1.02 + 0.27 * np.sin(a)], 1)])
    m.add(prism(q, 0.56, "y", -0.28), b, angle=30)
    for y in (-0.285, 0.275):
        m.add(prism(np.vstack([[(-0.285, 0.20), (0.285, 0.20)], np.stack([0.285 * np.cos(a), 1.02 + 0.285 * np.sin(a)], 1)]), 0.02, "y", y - 0.005), b, angle=30)
    for x in (0.23, -0.23):
        for y in (0.24, -0.24):
            m.add(box((0.06, 0.05, 0.24), (x, y, 0.12), 0.008), b)
    m.add(box((0.03, 0.40, 0.20), (0.265, 0, 1.08), 0.01).put(rot(0, -18), (0.32, 0, 0.02)).move(-0.29), b)
    m.add(rod((0.31, -0.13, 1.17), (0.31, 0.13, 1.17), 0.012, 6), "Steel")
    m.add(box((0.012, 0.36, 0.26), (0.274, 0, 0.66)), paint("D9DCDD"))
    m.add(box((0.014, 0.30, 0.03), (0.276, 0, 0.72)), b)
    m.add(box((0.014, 0.30, 0.03), (0.276, 0, 0.65)), b)
    return m


@prop((2.7, 3.9, 2.95), (600, 5000), False)
def Newsstand():
    m = Model("SM_Newsstand", 16)
    g = paint("24443A")
    paper = [paint(c) for c in ("8E3B30", "A98F4E", "46607A", "BDB8A8")]
    m.add(slab(-0.95, 0.95, -1.9, 1.9, 0, 0.12), "Concrete")
    m.add(slab(-0.90, -0.80, -1.85, 1.85, 0.12, 2.5, 0.02), g)
    for y in (-1.80, 1.80):
        m.add(slab(-0.92, 0.9, y - 0.06, y + 0.06, 0.12, 2.49, 0.02), g)
        for z in (0.45, 1.55):
            m.add(slab(-0.65, 0.65, y - 0.07, y + 0.07, z, z + 0.8, 0.02), g)
    m.add(slab(-0.1, 0.88, -1.75, 1.75, 0.12, 0.95, 0.02), g)
    m.add(slab(-0.2, 0.92, -1.78, 1.78, 0.95, 1.0, 0.01), "Steel")
    m.add(slab(-0.95, 0.95, -1.95, 1.95, 2.5, 2.62, 0.03), g)
    m.add(slab(-0.80, 0.85, -1.85, 1.85, 2.62, 2.95, 0.05), g)
    m.add(slab(0.82, 0.96, -1.85, 1.85, 2.18, 2.5, 0.02), g)
    m.add(text("NEWS", 0.26, 0.03, (0.88, 0, 2.785), rot(0, 0, 90)), "Light__FFE3B0", angle=20)
    m.add(text("CANDY  PAPERS  DRINKS", 0.15, 0.02, (0.975, 0, 2.34), rot(0, 0, 90), detail=1), paint("E4DCC0"), angle=20)
    # Awning, drooping and slightly uneven.
    ys = np.linspace(-1.9, 1.9, 9)
    top = [[(0.90, y, 2.50), (1.45, y, 2.26 - 0.03 * math.sin(y * 4)), (1.75, y, 2.06 - 0.03 * math.sin(y * 4)), (1.76, y, 1.88 - 0.02 * (i % 2)),
            (1.74, y, 1.88 - 0.02 * (i % 2)), (1.73, y, 2.04 - 0.03 * math.sin(y * 4)), (0.90, y, 2.47)] for i, y in enumerate(ys)]
    m.add(loft(top), paint("7B2F2A"), angle=60)
    for y in (-1.8, 1.8):
        m.add(rod((0.9, y, 1.75), (1.72, y, 2.04), 0.015, 5), "Steel")
    # Racks of papers.
    for row, (x, z) in enumerate(((0.90, 0.35), (0.90, 0.62))):
        for i in range(9):
            y = -1.5 + i * 0.375
            m.add(box((0.05, 0.27, 0.22), (x + 0.02, y, z), 0.004), paper[(i * 7 + row * 3) % 4])
    for i in range(8):
        y = -1.45 + i * 0.41
        h = 0.05 + 0.13 * m.rng.random()
        m.add(slab(0.45, 0.80, y - 0.15, y + 0.15, 1.0, 1.0 + h), paper[(i * 5 + 1) % 4])
    for j in range(3):
        for i in range(11):
            y = -1.55 + i * 0.31
            m.add(box((0.03, 0.24, 0.32), (-0.76, y, 1.25 + j * 0.38)), paper[(i * 3 + j) % 4])
    m.add(slab(-0.3, 0.5, -1.5, 1.5, 2.40, 2.48), "Light__FFE3B0")
    return m


@prop((6.9, 3.0, 3.9), (1500, 8000))
def Subway():
    """Stair down to the trains: open towards +X. The well is a shallow dark tray with drawn steps, because the street mesh is closed."""
    m = Model("SM_Subway", 17)
    g = paint("1D5139")
    L, W = 3.0, 1.25
    # Granite kerb on three sides.
    for y in (-W, W):
        m.add(slab(-L, L, y - 0.16, y + 0.16, 0, 0.22, 0.02), "Limestone__B9B4AC")
    m.add(slab(-L - 0.16, -L + 0.16, -W - 0.16, W + 0.16, 0, 0.222, 0.02), "Limestone__B9B4AC")
    # The well: every step a little darker, down to black.
    n = 14
    dark = "PaintedMetal__0B0B0C"
    x = L + 0.35
    for i in range(n):
        d = 0.40 if i < 3 else 0.42
        d = min(d, x - (-L + 0.16))
        if d <= 0.02 or i == n - 1:
            break
        tone = "Concrete__8C8880" if i < 3 else dark
        z = 0.125 - 0.0085 * i
        m.add(slab(x - d, x, -W + 0.16, W - 0.16, 0, z, 0.0), tone)
        if i < 8:
            m.add(slab(x - 0.075, x - 0.005, -W + 0.16, W - 0.16, z - 0.01, z + 0.006), "Steel" if i < 3 else "PaintedMetal__6E5320")
        x -= d
    m.add(slab(-L + 0.16, x, -W + 0.16, W - 0.16, 0, 0.02), dark)
    # Iron railing with closed panels below, as on the old entrances.
    top = 1.18
    run = [(L, -W, 0.2), (-L, -W, 0.2), (-L, W, 0.2), (L, W, 0.2)]
    for a, b in zip(run, run[1:]):
        a, b = np.array(a), np.array(b)
        l = np.linalg.norm(b - a)
        d = (b - a) / l
        for z, s in ((0.10, 0.06), (0.42, 0.045), (0.92, 0.05)):
            m.add(beam(a + (0, 0, z - 0.02), b + (0, 0, z - 0.02), 0.045, s), g)
        m.add(tube([a + (0, 0, top - 0.2), b + (0, 0, top - 0.2)], 0.035, 8), g)
        k = int(round(l / 1.2))
        for j in range(0 if a[0] > 0 and a[1] < 0 else 1, k + 1):
            c = a + d * l * j / k
            m.add(box((0.08, 0.08, 1.02), c + (0, 0, 0.51), 0.012), g)
            m.add(ball(0.055, 8, 5).move(*(c + (0, 0, 1.06))), g)
        for j in range(int(l / 0.13)):
            c = a + d * 0.13 * (j + 0.7)
            m.add(rod(c + (0, 0, 0.42), c + (0, 0, 0.92), 0.010, 4), g)
        for j in range(k):
            c, e = a + d * (l * j / k + 0.10), a + d * (l * (j + 1) / k - 0.10)
            m.add(beam(c + (0, 0, 0.25), e + (0, 0, 0.25), 0.02, 0.26), g)
    # Posts with globes and the sign between them.
    for y in (-W, W):
        m.add(lathe([(0.13, 0), (0.13, 0.30), (0.085, 0.36), (0.07, 0.5), (0.06, 2.95), (0.10, 2.98), (0.10, 3.03), (0.06, 3.08), (0.09, 3.16)], 10).move(L + 0.10, y), g, angle=30)
        m.add(ball(0.27, 16, 10).move(L + 0.10, y, 3.38), "Light__BFF2C8", angle=60)
        m.add(lathe([(0.279, 3.38), (0.279, 3.42), (0.274, 3.42), (0.274, 3.38)], 16, closed=True).move(L + 0.10, y), g)
        m.add(lathe([(0.10, 3.60), (0.12, 3.635), (0.05, 3.70), (0.025, 3.80), (0, 3.86)], 10).move(L + 0.10, y), g)
    m.add(slab(L + 0.05, L + 0.15, -W + 0.05, W - 0.05, 2.35, 2.85, 0.015), RUBBER)
    for s, yaw in ((1, 90), (-1, -90)):
        m.add(text("SUBWAY", 0.24, 0.015, (L + 0.10 + s * 0.058, 0, 2.60), rot(0, 0, yaw)), "Light__F4F2E6", angle=20)
        m.add(slab(L + 0.10 + s * 0.055 - 0.005, L + 0.10 + s * 0.055 + 0.005, -W + 0.12, W - 0.12, 2.77, 2.79), paint("D9D5C6"))
    m.add(tube(round_path([(L + 0.1, -W, 2.92), (L + 0.1, 0, 3.12), (L + 0.1, W, 2.92)], 0.8), 0.03, 6), g)
    # Notice board on the back rail, seen from the pavement.
    m.add(slab(-L - 0.09, -L - 0.04, -0.75, 0.75, 0.42, 1.12, 0.01), RUBBER)
    m.add(slab(-L - 0.10, -L - 0.085, -0.68, 0.68, 0.48, 1.06), paint("D9D5C6"))
    return m


@prop((1.2, 1.2, 3.1), (400, 3000))
def Steam():
    """Orange and white steam chimney of a street works site; the steam itself belongs at z = 3.0."""
    m = Model("SM_Steam", 18)
    o, w = paint("E0561C"), paint("E2DED2")
    z = 0.22
    lean = lambda s, k: Shell(s.v + np.stack([0.035 * s.v[:, 2] + 0.012 * noise3(s.v, 1.7, 3)[:, 0], 0.02 * noise3(s.v, 1.3, 5)[:, 1], 0 * s.v[:, 2]], 1), s.f, s.uv)
    for i, h in enumerate((0.45, 0.45, 0.45, 0.45, 0.45, 0.45)):
        z1 = z + h
        prof = [(0.255, z), (0.268, z + 0.01), (0.268, z1 - 0.01), (0.255, z1)]
        if i == 5:
            prof = [(0.255, z), (0.268, z + 0.01), (0.268, z1), (0.28, z1 + 0.02), (0.25, z1 + 0.02), (0.24, z1 - 0.40), (0, z1 - 0.40)]
        m.add(lean(lathe(prof, 20), i), o if i % 2 == 0 else w, angle=40)
        z = z1
    m.add(lathe([(0.52, 0), (0.52, 0.07), (0.40, 0.12), (0.30, 0.30), (0.27, 0.32), (0.27, 0.1)], 20), o, angle=30)
    m.add(lathe([(0.27, 0.0), (0.27, 0.3), (0.0, 0.3)], 12), RUBBER)
    for k in range(3):
        a = 2 * math.pi * k / 3 + 0.4
        c, s = math.cos(a), math.sin(a)
        m.add(rod((0.57 * c, 0.57 * s, 0.03), (0.29 * c + 0.05, 0.29 * s, 1.55), 0.014, 5), "Steel")
        m.add(box((0.16, 0.16, 0.07), (0.55 * c, 0.55 * s, 0.035), 0.015), "Concrete")
    m.add(lathe([(0.27, 1.52), (0.285, 1.52), (0.285, 1.58), (0.27, 1.58)], 16, closed=True).move(0.054), "Steel")
    return m


@prop((1.8, 4.7, 2.9), (500, 4000))
def BusStop():
    """Glass shelter, open towards +X."""
    m = Model("SM_BusStop", 19)
    glass = "Steel__3C4A50"
    for y in (-2.0, 0.0, 2.0):
        m.add(slab(-0.72, -0.62, y - 0.05, y + 0.05, 0, 2.55, 0.012), GALV)
        m.add(prism([(-0.72, 2.45), (0.95, 2.62), (0.95, 2.68), (-0.72, 2.60)], 0.07, "y", y - 0.035), GALV)
    for y in (-2.0, 2.0):
        m.add(slab(0.55, 0.63, y - 0.04, y + 0.04, 0, 2.60, 0.012), GALV)
    m.add(prism([(-0.80, 2.60), (1.0, 2.70), (1.0, 2.74), (0.1, 2.72), (-0.80, 2.66)], 4.5, "y", -2.25), glass)
    m.add(prism([(0.97, 2.64), (1.03, 2.64), (1.03, 2.78), (0.97, 2.78)], 4.56, "y", -2.28), GALV)
    for y in (-1.0, 1.0):
        m.add(slab(-0.685, -0.665, y - 0.93, y + 0.93, 0.25, 2.40), glass)
        for z in (0.22, 2.40):
            m.add(slab(-0.70, -0.65, y - 0.95, y + 0.95, z, z + 0.05), GALV)
    m.add(slab(-0.60, 0.52, 1.99, 2.01, 0.25, 2.40), glass)
    # Lit panel with an abstract poster at the other end.
    m.add(slab(-0.62, 0.54, -2.08, -1.92, 0.30, 2.42, 0.02), GALV)
    for s in (1, -1):
        y = -2.0 + s * 0.082
        m.add(slab(-0.54, 0.46, y - 0.005, y + 0.005, 0.40, 2.32), "Light__E9E2CF")
        m.add(cyl(0.30, 0.01, 20).put(rot(90), (0.05, y + 0.011 if s > 0 else y - 0.001, 1.62)), paint("C8452B"))
        m.add(prism([(-0.54, 0.40), (0.46, 0.40), (0.46, 1.05), (-0.1, 1.45), (-0.54, 0.95)], 0.008, "y", y + (0.004 if s > 0 else -0.012)), paint("274B73"))
    m.add(slab(-0.55, -0.20, -1.6, 0.9, 0.44, 0.48, 0.01), "Wood__B58A5E", grain=True)
    for y in (-1.4, -0.35, 0.7):
        m.add(slab(-0.62, -0.18, y - 0.03, y + 0.03, 0.36, 0.44), GALV)
    m.add(rod((0.75, 2.6 - 0.35, 0), (0.75, 2.25, 2.9), 0.03, 8), GALV)
    m.add(box((0.03, 0.42, 0.60), (0.75, 2.03, 2.55), 0.008), paint("274B73"))
    m.add(text("BUS", 0.13, 0.012, (0.772, 2.03, 2.70), rot(0, 0, 90)), paint("E4E4DE"), angle=20)
    m.add(text("17", 0.18, 0.012, (0.772, 2.03, 2.44), rot(0, 0, 90)), paint("E4E4DE"), angle=20)
    m.add(slab(-0.5, 0.4, -0.9, 0.9, 2.44, 2.47), "Light__FFF0D0")
    return m


@prop((0.75, 2.5, 1.1), (100, 3500))
def Barrier():
    """Wooden police sawhorse, its board along Y."""
    m = Model("SM_Barrier", 20)
    b, w = "Wood__5E86B5", "Wood__F2EFE6"
    m.add(box((0.05, 2.44, 0.20), (0, 0, 0.93), 0.008), b, grain=True)
    for sx, yaw in ((1, 90), (-1, -90)):
        m.add(text("POLICE LINE  DO NOT CROSS", 0.095, 0.01, (sx * 0.029, 0, 0.93), rot(0, 0, yaw)), w, angle=20)
    for y in (-0.85, 0.85):
        for s in (1, -1):
            m.add(beam((s * 0.33, y, 0.0), (s * 0.035, y, 1.04), 0.09, 0.04, up=(0, 1, 0)).move(0, 0, 0.012), b, grain=True)
        m.add(box((0.42, 0.03, 0.09), (0, y + 0.06, 0.36), 0.005), b, grain=True)
    m.add(box((0.04, 1.66, 0.09), (0, 0, 0.36), 0.005), b, grain=True)
    return m


@prop((3.4, 12.2, 4.2), (1500, 9000))
def Scaffold():
    """Sidewalk shed: steel posts and braces, plank roof with a green plywood parapet, lamps below. Long side along Y."""
    m = Model("SM_Scaffold", 21)
    g, ply = paint("3A5A4A"), "Wood__4F7D62"
    xs, ys = (-1.45, 1.45), np.linspace(-5.85, 5.85, 6)
    for y in ys:
        for x in xs:
            m.add(rod((x, y, 0.03), (x, y, 2.95), 0.045, 8), GALV)
            m.add(box((0.22, 0.22, 0.03), (x, y, 0.015)), GALV)
            m.add(box((0.34, 0.34, 0.05), (x, y, 0.0), 0.0).move(0, 0, 0.025), "Wood")
            m.add(cyl(0.06, 0.10, 8).move(x, y, 1.45), "Rust")
        m.add(ibeam((-1.72, y, 2.85), (1.72, y, 2.85), 0.12, 0.22), g)
        for s in (1, -1):
            m.add(rod((s * 1.45, y, 2.2), (s * 0.75, y, 2.78), 0.022, 5), GALV)
    for x in xs:
        for i, (a, b) in enumerate(zip(ys, ys[1:])):
            m.add(rod((x, a, 2.55), (x, b, 2.55), 0.028, 6), GALV)
            if x < 0 or i % 2 == 0:
                m.add(rod((x + 0.05, a, 0.35), (x + 0.05, b, 2.50), 0.022, 5), GALV)
                m.add(rod((x + 0.09, b, 0.35), (x + 0.09, a, 2.50), 0.022, 5), GALV)
    for y in np.linspace(-5.9, 5.9, 13):
        m.add(beam((-1.7, y, 3.01), (1.7, y, 3.01), 0.07, 0.10), "Wood", grain=True)
    for i in range(12):
        x = -1.6 + i * 0.29
        m.add(box((0.27, 12.1, 0.05), (x, 0, 3.085 + 0.006 * (i % 3)), 0.0), "Wood", grain=True)
    # Parapet: sheets of painted plywood with battens, one patched.
    n = 5
    for sx in (1, -1):
        for i in range(n):
            y0 = -6.05 + 12.1 * i / n
            t = m.rng.uniform(-0.012, 0.012)
            m.add(slab(sx * 1.70 - 0.012 + t, sx * 1.70 + 0.012 + t, y0 + 0.008, y0 + 12.1 / n - 0.008, 3.0, 4.15), ply)
        for z in (3.08, 4.08):
            m.add(slab(sx * 1.755 - 0.03, sx * 1.755 + 0.03, -6.05, 6.05, z - 0.045, z + 0.045), ply)
        for y in np.linspace(-5.9, 5.9, 11):
            m.add(beam((sx * 1.66, y, 3.05), (sx * 1.66, y, 4.12), 0.045, 0.09, up=(1, 0, 0)), "Wood")
    for sy in (1, -1):
        for x0 in (-1.70, 0.01):
            m.add(slab(x0, x0 + 1.68, sy * 6.06 - 0.012, sy * 6.06 + 0.012, 3.0, 4.15), ply)
        m.add(slab(-1.72, 1.72, sy * 6.09 - 0.02, sy * 6.09 + 0.02, 4.03, 4.12), ply)
    m.add(slab(1.715, 1.735, 2.6, 3.9, 3.25, 3.95), paint("D9D5C6"))
    m.add(text("HARD HAT AREA", 0.105, 0.012, (1.737, 3.25, 3.72), rot(0, 0, 90), detail=1), paint("B8412F"), angle=20)
    m.add(slab(1.735, 1.741, 2.75, 3.75, 3.36, 3.56), paint("E0A21C"))
    for y in ys[:-1] + 1.17:                                 # caged lamps on a loose cable
        m.add(rod((0, y, 2.62), (0, y, 2.96), 0.012, 4), RUBBER)
        m.add(lathe([(0.03, 2.64), (0.06, 2.60), (0.075, 2.52), (0.05, 2.45), (0, 2.43)], 10).move(0, y), "Light__FFD9A0", angle=80)
    for a, b in zip(ys[:-1] + 1.17, ys[1:-1] + 1.17):
        t = np.linspace(0, 1, 7)
        m.add(tube(np.stack([0 * t, a + (b - a) * t, 2.90 - 0.5 * t * (1 - t)], 1), 0.010, 4), RUBBER)
    return m


@prop((4.75, 14.4, 10.1), (1000, 8000), False)
def Billboard():
    """Rooftop hoarding: 14 x 7 m picture facing +X on a braced steel frame."""
    m = Model("SM_Billboard", 22)
    f = "Rust"
    z0, H, W = 2.9, 7.0, 14.0
    ys = np.linspace(-6.4, 6.4, 6)
    for y in ys:
        m.add(ibeam((0.0, y, 0), (0.0, y, z0 + H - 0.1), 0.22, 0.24, up=(1, 0, 0)), f)
        m.add(ibeam((-2.6, y, 0), (-2.6, y, z0 + 1.2), 0.18, 0.18, up=(1, 0, 0)), f)
        m.add(angle_bar((-2.6, y, z0 + 1.1), (-0.1, y, z0 + H - 0.6), 0.14), f)
        m.add(angle_bar((-2.6, y, 0.3), (-0.1, y, z0 + 0.9), 0.11), f)
        m.add(angle_bar((-2.6, y, z0 + 1.0), (-0.1, y, z0 + 1.0), 0.11), f)
        for x in (0, -2.6):
            m.add(box((0.5, 0.5, 0.06), (x, y, 0.03)), "Steel")
    for a, b, i in zip(ys, ys[1:], range(9)):
        m.add(angle_bar((-0.02, a, 0.4), (-0.02, b, z0 - 0.2), 0.10, up=(1, 0, 0)), f)
        m.add(angle_bar((-0.12, b, 0.4), (-0.12, a, z0 - 0.2), 0.10, up=(1, 0, 0)), f)
        m.add(angle_bar((-2.6, a, 0.3), (-2.6, b, z0 + 1.0), 0.09, up=(1, 0, 0)), f)
    for z in (z0 + 0.3, z0 + 2.4, z0 + 4.6, z0 + 6.7):
        m.add(ibeam((0.18, -W / 2, z), (0.18, W / 2, z), 0.10, 0.14), f)
    # Picture: flat colours only. An invented evening harbour of plain shapes.
    c = dict(sky="Panel__E3A457", sun="Panel__E8E0C8", sea="Panel__2D5566", far="Panel__7A4A44", near="Panel__23303A")
    x = 0.28
    n = 7
    for i in range(n):
        y0 = -W / 2 + W * i / n
        m.add(slab(x, x + 0.05, y0 + 0.006, y0 + W / n - 0.006, z0, z0 + H), c["sky"], drift=False)

    def shape(poly, level, col):
        m.add(prism([(p[0], z0 + p[1]) for p in poly], 0.012, "x", x + 0.046 + 0.010 * level), c[col], drift=False)
    a = 2 * math.pi * np.arange(36) / 36
    shape(np.stack([-2.6 + 1.9 * np.cos(a), 3.7 + 1.9 * np.sin(a)], 1), 1, "sun")
    shape([(-6.95, 0.05), (6.95, 0.05), (6.95, 3.1), (5.6, 3.1), (5.6, 4.4), (4.7, 4.4), (4.7, 3.4), (3.6, 3.4), (3.6, 5.6), (3.0, 6.3), (2.4, 5.6), (2.4, 3.0), (1.2, 3.0),
           (1.2, 3.9), (0.2, 3.9), (0.2, 2.6), (-3.8, 2.6), (-3.8, 3.3), (-4.9, 3.3), (-4.9, 2.7), (-6.95, 2.7)], 2, "far")
    wave = np.linspace(-6.95, 6.95, 40)
    shape(np.vstack([[(6.95, 0.05)], np.stack([wave[::-1], 1.9 + 0.22 * np.sin(wave[::-1] * 1.5)], 1), [(-6.95, 0.05)]]), 3, "sea")
    shape([(-5.6, 1.0), (1.4, 1.0), (2.2, 2.0), (-0.6, 2.0), (-0.6, 2.7), (-2.2, 2.7), (-2.2, 2.0), (-6.1, 2.0)], 4, "near")
    shape([(-1.7, 2.6), (-1.0, 2.6), (-0.9, 3.7), (-1.6, 3.7)], 5, "near")
    for k in range(3):
        shape(np.stack([-6.9 + 13.8 * np.concatenate([np.linspace(0, 1, 30), np.linspace(1, 0, 30)]),
                        0.35 + 0.42 * k + np.concatenate([0.06 * np.sin(np.linspace(0, 1, 30) * 26 + k), 0.09 + 0.06 * np.sin(np.linspace(1, 0, 30) * 26 + k)])], 1), 5, "sun")
    m.add(text("BY THE SEA", 0.72, 0.02, (x + 0.072, -3.4, z0 + 6.25), rot(0, 0, 90)), c["near"], angle=20)
    # Frame, catwalk, floodlights.
    for z in (z0 - 0.08, z0 + H + 0.08):
        m.add(slab(x - 0.06, x + 0.16, -W / 2 - 0.16, W / 2 + 0.16, z - 0.08, z + 0.08, 0.015), "Steel")
    for y in (-W / 2 - 0.08, W / 2 + 0.08):
        m.add(slab(x - 0.06, x + 0.16, y - 0.08, y + 0.08, z0, z0 + H, 0.015), "Steel")
    m.add(slab(0.40, 1.20, -W / 2, W / 2, z0 - 0.42, z0 - 0.36), "Steel")
    for y in ys:
        m.add(angle_bar((0, y, z0 - 0.46), (1.2, y, z0 - 0.46), 0.10), f)
        m.add(rod((1.18, y + 0.5, z0 - 0.38), (1.75, y + 0.5, z0 + 0.10), 0.03, 6), "Steel")
        m.add(box((0.22, 0.55, 0.16), bevel=0.03).put(rot(0, -40), (1.78, y + 0.5, z0 + 0.14)), "Steel")
        m.add(box((0.02, 0.48, 0.11)).put(rot(0, -40), (1.70, y + 0.5, z0 + 0.215)), "Light__FFE9C4")
    handrail(m, [(1.18, -W / 2, z0 - 0.36), (1.18, W / 2, z0 - 0.36)], "Steel", 1.0, 2.0, 0.022)
    ladder(m, -0.35, -5.2, 0.0, z0 + H, rot(0, 0, 90), "Steel")
    return m


# ================================================================================================ docks
def ribbed(width, height, seed, levels=3, dent=0.03, depth=0.045):
    """A corrugated steel wall facing -Y, centred on x, from z = 0 up. The ribs sit exactly on those of the texture (0.3 m)."""
    k = int(width / 0.3) + 2
    start = -math.ceil(width / 0.6) * 0.3
    x, y = [-width / 2], [0.0]
    for i in range(k):
        for u, d in ((0.047, 0.0), (0.094, -depth), (0.197, -depth), (0.253, 0.0)):
            q = start + 0.3 * i + u
            if -width / 2 + 0.01 < q < width / 2 - 0.01:
                x.append(q)
                y.append(d)
    x.append(width / 2)
    y.append(0.0)
    n = len(x)
    x, y = np.array(x), np.array(y)
    rings = []
    for z in np.linspace(0, height, levels + 1):
        front = np.stack([x, y, np.full(n, z)], 1)
        if 0 < z < height:                                     # knocks from years of handling
            front[:, 1] += dent * noise3(front, 0.9, seed)[:, 1] * np.minimum(1, (width / 2 - np.abs(x)) / 0.4)
        rings.append(np.vstack([front, [(width / 2, 0.07, z), (-width / 2, 0.07, z)]]))
    return loft(rings)


def plain(shell):
    """Texture coordinates that stay on one flat rib of `Corrugated`, for posts and rails of the same colour."""
    shell.bake()
    uv = []
    for t in shell.uv:
        t = np.array(t)
        if np.ptp(t[:, 0]) > np.ptp(t[:, 1]):
            t = t[:, ::-1] * (-1, 1)
        w = max(np.ptp(t[:, 0]), 1e-6)
        t[:, 0] = 0.145 + (t[:, 0] - t[:, 0].mean()) * min(1, 0.07 / w)
        uv.append(t)
    return Shell(shell.v, shell.f, uv)


@prop((12.2, 2.44, 2.6), (3000, 9000))
def Container():
    """40-foot container, doors at +X. Everything that takes the game's colour is in the slot Corrugated."""
    m = Model("SM_Container", 30)
    C, L, W, H = "Corrugated", 6.1, 1.22, 2.6
    add = lambda s: m.add(plain(s), C, drift=False)
    for yaw, seed in ((0, 1), (180, 2)):
        m.add(ribbed(2 * L - 0.26, H - 0.30, seed).put(rot(0, 0, yaw), (0, -W + 0.075 if yaw == 0 else W - 0.075, 0.17)), C, drift=False, angle=30)
    m.add(ribbed(2 * W - 0.26, H - 0.30, 3).put(rot(0, 0, -90), (-L + 0.075, 0, 0.17)), C, drift=False, angle=30)
    # Roof: shallow ribs across, sagging a little.
    k = 40
    xs = np.linspace(-L + 0.08, L - 0.08, k * 2 + 1)
    rings = []
    for i, x in enumerate(xs):
        z = H - 0.045 + (0.022 if i % 2 else 0.0)
        ys = np.array([-W + 0.06, -0.6, 0, 0.6, W - 0.06])
        sag = -0.025 * (1 - (ys / W) ** 2) + 0.012 * noise3(np.stack([np.full(5, x), ys, 0 * ys], 1), 0.6, 4)[:, 2]
        rings.append(np.vstack([np.stack([np.full(5, x), ys, z + sag], 1), [(x, W - 0.06, H - 0.12), (x, -W + 0.06, H - 0.12)]]))
    roof = loft(rings)
    roof.bake()
    m.add(Shell(roof.v, roof.f, [np.stack([0.145 + t[:, 1] * 0.0 + (t[:, 1] % 0.3) * 0.2, t[:, 0]], 1) for t in roof.uv]), C, drift=False, angle=25)
    add(slab(-L + 0.05, L - 0.05, -W + 0.05, W - 0.05, 0.10, 0.17))
    for x in (-L + 0.085, L - 0.085):
        for y in (-W + 0.085, W - 0.085):
            add(box((0.17, 0.17, H - 0.2), (x, y, H / 2), 0.02))
            for z in (0.06, H - 0.06):
                m.add(box((0.19, 0.17, 0.12), (x + (0.004 if x > 0 else -0.004), y, z), 0.012), C if z > 1 else "Rust", drift=False)
                m.add(box((0.012, 0.07, 0.05), (x + (0.10 if x > 0 else -0.10), y, z)), RUBBER)
                m.add(box((0.08, 0.012, 0.05), (x, y + (0.086 if y > 0 else -0.086), z)), RUBBER)
        add(box((0.13, 2 * W - 0.2, 0.15), (x, 0, 0.10), 0.015))
        add(box((0.12, 2 * W - 0.2, 0.13), (x, 0, H - 0.075), 0.015))
    for y in (-W + 0.05, W - 0.05):
        add(box((2 * L - 0.2, 0.10, 0.16), (0, y, 0.10), 0.015))
        add(box((2 * L - 0.2, 0.08, 0.08), (0, y, H - 0.05), 0.012))
    for i in range(20):
        add(slab(-5.75 + i * 0.6, -5.69 + i * 0.6, -W + 0.1, W - 0.1, 0.03, 0.10))
    for x in (-1.0, 1.0):                                     # fork pockets
        for y in (-W + 0.0, W - 0.0):
            m.add(box((0.36, 0.012, 0.11), (x, y, 0.10)), RUBBER)
    # Doors.
    for s in (1, -1):
        y0, y1 = (0.012, W - 0.18) if s > 0 else (-W + 0.18, -0.012)
        add(slab(L - 0.10, L - 0.055, y0, y1, 0.18, H - 0.15, 0.008))
        for i in range(5):
            z = 0.36 + i * 0.45
            add(slab(L - 0.06, L - 0.030, y0 + 0.07, y1 - 0.07, z, z + 0.26, 0.012))
        for y in (y0 + 0.24, y1 - 0.24):
            m.add(rod((L - 0.012, y, 0.10), (L - 0.012, y, H - 0.08), 0.019, 6), "Steel")
            for z in (0.24, 0.80, 1.72, H - 0.22):
                m.add(box((0.045, 0.10, 0.07), (L - 0.018, y, z), 0.006), "Steel")
            dz = 0.05 if y > (y0 + y1) / 2 else -0.05
            m.add(beam((L + 0.012, y, 1.12 + dz), (L + 0.012, y + (0.42 if y < s * 0.6 and s > 0 or y < -0.6 and s < 0 else -0.42), 1.10 + dz), 0.018, 0.035), "Steel")
        for z in (0.35, 0.95, 1.55, 2.15):
            m.add(box((0.05, 0.10, 0.12), (L - 0.03, s * (W - 0.16), z), 0.01), "Steel")
        m.add(slab(L - 0.056, L - 0.048, s * 0.012 - 0.012, s * 0.012 + 0.012, 0.18, H - 0.15), RUBBER)
    m.add(box((0.01, 0.34, 0.20), (L - 0.025, 0.66, 1.83)), paint("C9C6BC"))
    m.add(box((0.01, 0.20, 0.28), (L - 0.025, -0.60, 1.42)), "Steel")
    for w, h, y, z in ((0.70, 0.14, -W + 0.020, 2.18), (0.70, 0.14, W - 0.020, 2.18)):     # number boards
        for x in ((4.9,) if y < 0 else (-4.9,)):
            m.add(box((w, 0.05, h), (x, y, z)), paint("C9C6BC"))
    return m


BLUE = paint("4A7396")


@prop((103, 24, 61), (45000, 92000), False)
def Crane():
    """Ship-to-shore gantry crane. The boom reaches out over the water along +X; the rails run along Y."""
    m = Model("SM_Crane", 31)
    b, y_, st = BLUE, paint("D8A21E"), "Steel"
    XL, XW, Y = -14.0, 14.0, 9.0
    ZT = 39.0

    def girder(a, c, w, h, mat=b, every=2.4, up=(0, 0, 1), plates=True):
        """A box girder with flanges and stiffeners."""
        a, c = np.asarray(a, float), np.asarray(c, float)
        l = np.linalg.norm(c - a)
        R = frame(c - a, up)
        mid = (a + c) / 2
        m.add(box((w, h, l), bevel=0.05).put(R, mid), mat)
        for s in (1, -1):
            m.add(box((w + 0.24, 0.07, l), (0, s * h / 2, 0)).put(R, mid), mat)
        if plates:
            n = max(1, int(l / every))
            for i in range(n + 1):
                z = -l / 2 + 0.05 + (l - 0.1) * i / n
                for s in (1, -1):
                    m.add(box((0.10, h * 0.96, 0.04), (s * (w / 2 + 0.05), 0, z)).put(R, mid), mat)
    # Travelling gear: at each corner eight wheels in four trucks under two equalisers.
    for x in (XL, XW):
        for sy in (1, -1):
            yc = sy * Y
            girder((x, yc - 3.3, 2.75), (x, yc + 3.3, 2.75), 0.9, 0.9, b, 1.6)
            m.add(box((1.3, 1.5, 0.9), (x, yc, 3.3), 0.08), b)
            for dy in (-2.4, 2.4):
                q = prism([(-1.7, 1.30), (-1.45, 0.95), (1.45, 0.95), (1.7, 1.30), (0.45, 2.15), (-0.45, 2.15)], 0.8, "x", -0.4)
                m.add(q.move(x, yc + dy, 0), y_)
                m.add(rod((x - 0.55, yc + dy, 2.1), (x + 0.55, yc + dy, 2.1), 0.18, 10), st)
                for d2 in (-1.05, 1.05):
                    m.add(box((0.62, 1.5, 0.45), (x, yc + dy + d2, 0.80), 0.06), b)
                    for d3 in (-0.40, 0.40):
                        w = lathe([(0, -0.10), (0.12, -0.13), (0.30, -0.13), (0.34, -0.09), (0.40, -0.09), (0.40, -0.06), (0.36, -0.05), (0.36, 0.05), (0.40, 0.06), (0.40, 0.09), (0.34, 0.09), (0.30, 0.13), (0.12, 0.13), (0, 0.10)], 18)
                        for dx in (-0.16, 0.16):
                            m.add(w.put(rot(0, 90), (x + dx, yc + dy + d2 + d3, 0.40)), "Rust", angle=30)
                        m.add(cyl(0.11, 0.70, 8).put(rot(0, 90), (x - 0.35, yc + dy + d2 + d3, 0.40)), st)
            m.add(cyl(0.22, 0.5, 12).put(rot(sy * 90), (x, yc + sy * 3.95 - sy * 0.0, 0.95)), y_)
            m.add(box((1.0, 0.7, 0.6), (x + 0.75, yc + sy * 1.2, 1.6), 0.05), y_)
    # Sills, legs, portal and upper frames.
    for x in (XL, XW):
        girder((x, -Y - 0.8, 4.35), (x, Y + 0.8, 4.35), 1.5, 1.6)
        for sy in (1, -1):
            for z0, z1, w0, w1 in ((5.1, 14.0, 1.75, 1.45), (14.0, 26.5, 1.45, 1.35), (26.5, ZT, 1.35, 1.35)):
                r0, r1 = w0 / 2, w1 / 2
                sq = np.array([(-1, -1), (1, -1), (1, 1), (-1, 1)])
                m.add(loft([np.column_stack([x + sq[:, 0] * r0, sy * Y + sq[:, 1] * r0, np.full(4, z0)]), np.column_stack([x + sq[:, 0] * r1, sy * Y + sq[:, 1] * r1, np.full(4, z1)])]), b)
                m.add(box((w1 + 0.24, w1 + 0.24, 0.10), (x, sy * Y, z1)), b)
                for t in np.linspace(z0 + 1.2, z1 - 1.0, max(2, int((z1 - z0) / 2.4))):   # stiffener bands
                    w = w0 + (w1 - w0) * (t - z0) / (z1 - z0)
                    m.add(box((w + 0.10, w + 0.10, 0.05), (x, sy * Y, t)), b)
        girder((x, -Y, 14.8), (x, Y, 14.8), 1.1, 1.5)
        girder((x, -Y - 0.9, ZT + 0.8), (x, Y + 0.9, ZT + 0.8), 1.4, 1.7)
        for sy in (1, -1):                                    # corner gussets
            for z, s in ((14.05, -1), (15.55, 1), (ZT, -1)):
                m.add(prism([(sy * (Y - 0.6), z), (sy * (Y - 2.6), z), (sy * (Y - 0.6), z + s * 2.2)], 0.5, "x", x - 0.25), b)
    for sy in (1, -1):
        girder((XL, sy * Y, 14.8), (XW, sy * Y, 14.8), 1.1, 1.7)
        girder((XL, sy * Y, ZT + 0.8), (XW, sy * Y, ZT + 0.8), 0.9, 1.2)
        for a, c in (((XL, sy * Y, 15.6), (0, sy * Y, ZT + 0.2)), ((XW, sy * Y, 15.6), (0, sy * Y, ZT + 0.2))):
            m.add(tube([a, c], 0.42, 14), b)
            d = unit(np.array(c, float) - a)
            for e, s in ((np.array(a, float), 1), (np.array(c, float), -1)):
                m.add(tube([e + d * s * 1.6, e + d * s * 1.75], 0.56, 14), b)
        m.add(tube([(XL, sy * Y, 27.0), (XL / 2, sy * Y, 27.6)], 0.22, 10), b)
        m.add(tube([(XW, sy * Y, 27.0), (XW / 2, sy * Y, 27.6)], 0.22, 10), b)
    for sy in (1, -1):                                        # rear frame against sway
        m.add(tube([(XL, sy * (Y - 0.5), 15.8), (XL, 0, ZT - 0.1)], 0.34, 12), b)
    # Main girders and boom: two boxes with a lattice above.
    G, GZ, HX, TIP, TAIL_X = 3.4, 42.0, 18.0, 66.0, -34.0
    for sy in (1, -1):
        girder((TAIL_X, sy * G, GZ), (HX - 0.25, sy * G, GZ), 1.0, 2.2, every=2.0)
        girder((HX + 0.25, sy * G, GZ), (54.0, sy * G, GZ), 1.0, 2.2, every=2.0)
        rings = []
        for x, h in ((54.0, 2.2), (60.0, 1.7), (TIP, 1.1)):
            rings.append([(x, sy * G - 0.5, GZ + 1.1 - h), (x, sy * G + 0.5, GZ + 1.1 - h), (x, sy * G + 0.5, GZ + 1.1), (x, sy * G - 0.5, GZ + 1.1)])
        m.add(loft(rings), b)
        for i in range(4):                                    # warning stripes at the tip
            m.add(slab(60.4 + i * 1.4, 61.1 + i * 1.4, sy * G + sy * 0.49 - 0.02, sy * G + sy * 0.49 + 0.03, GZ + 0.12, GZ + 0.95), paint("DADAD2"))
        m.add(cyl(0.45, 1.5, 14).put(rot(90), (HX, sy * G + 0.75, GZ + 1.0)), st)            # hinge
        m.add(box((1.6, 1.3, 0.9), (HX, sy * G, GZ + 1.1), 0.1), b)
        m.add(slab(TAIL_X, TIP - 0.5, sy * (G - 0.62) - 0.12, sy * (G - 0.62) + 0.12, GZ - 0.95, GZ - 0.78), st)   # trolley rail
        for x in (XL, XW):
            m.add(box((1.8, 1.4, 0.55), (x, sy * G, GZ - 1.3), 0.05), b)
    ties = list(np.arange(TAIL_X, HX - 1, 4.0)) + list(np.arange(HX + 1.5, TIP, 4.0))
    for i, x in enumerate(ties):
        m.add(ibeam((x, -G, GZ + 1.0), (x, G, GZ + 1.0), 0.28, 0.36), b)
        if i + 1 < len(ties):
            s = 1 if i % 2 else -1
            m.add(tube([(x, s * G, GZ + 1.0), (ties[i + 1], -s * G, GZ + 1.0)], 0.11, 6), b)
    m.add(ibeam((TIP - 0.2, -G - 0.5, GZ + 0.6), (TIP - 0.2, G + 0.5, GZ + 0.6), 0.5, 0.9), b)
    # Mast above the waterside legs, back stays and boom stays.
    AX, AZ, AY = 11.5, 59.2, 2.4
    for sy in (1, -1):
        m.add(tube([(XW, sy * (Y - 1.0), ZT + 1.4), (AX, sy * AY, AZ)], 0.52, 14), b)
        m.add(tube([(XL, sy * (Y - 1.0), ZT + 1.4), (AX - 0.6, sy * AY, AZ - 0.4)], 0.40, 12), b)
        m.add(tube([(XW - 1.2, sy * 5.0, 49.3), (XL * 0.28, sy * 4.9, 50.1)], 0.18, 8), b)
        for x0, w in ((38.0, 0.30), (58.0, 0.26)):
            a, c = np.array([AX, sy * AY, AZ]), np.array([x0, sy * G, GZ + 1.5])
            n = 3 if x0 < 50 else 5
            for i in range(n):                                # flat bars, pinned together
                p, q = a + (c - a) * i / n, a + (c - a) * (i + 1) / n
                m.add(beam(p, q, 0.10, w), b)
                m.add(cyl(0.30, 0.34, 10).put(rot(90), q + (0, 0.17, 0)), st)
            m.add(box((1.1, 0.7, 1.2), (x0, sy * G, GZ + 1.45), 0.1), b)
        a, c = np.array([AX - 0.8, sy * AY, AZ - 0.2]), np.array([-30.0, sy * G, GZ + 1.3])
        m.add(beam(a, c, 0.10, 0.28), b)
        m.add(box((1.1, 0.7, 1.0), (-30.0, sy * G, GZ + 1.4), 0.1), b)
    m.add(tube([(XW - 1.2, -5.0, 49.3), (XW - 1.2, 5.0, 49.3)], 0.22, 8), b)
    girder((AX, -AY - 0.9, AZ), (AX, AY + 0.9, AZ), 1.2, 1.1, every=1.2)
    m.add(slab(AX - 1.8, AX + 1.8, -AY - 1.4, AY + 1.4, AZ + 0.55, AZ + 0.62), st)
    c = [(AX - 1.8, -AY - 1.4, AZ + 0.62), (AX + 1.8, -AY - 1.4, AZ + 0.62), (AX + 1.8, AY + 1.4, AZ + 0.62), (AX - 1.8, AY + 1.4, AZ + 0.62)]
    handrail(m, c + c[:1], y_, 1.0, 1.3)
    for sy in (-1, 0, 1):
        for x in (-0.5, 0.5):
            wheel_ = lathe([(0.12, -0.07), (0.50, -0.07), (0.55, -0.09), (0.55, -0.05), (0.47, 0), (0.55, 0.05), (0.55, 0.09), (0.50, 0.07), (0.12, 0.07)], 16, closed=True)
            m.add(wheel_.put(rot(90), (AX + x, sy * 1.2, AZ + 1.15)), st)
        m.add(box((1.6, 0.10, 0.9), (AX, sy * 1.2 + 0.2, AZ + 0.95)), b)
        # Hoist ropes for lifting the boom.
        for d in (-0.35, 0.35):
            m.add(rod((AX + 0.9, sy * 1.2 + d * 0.4, AZ + 1.1), (47.0, sy * 1.2 + d, GZ + 1.5), 0.035, 4), RUBBER)
            m.add(rod((AX - 0.9, sy * 1.2 + d * 0.4, AZ + 1.1), (-13.5, sy * 1.2 + d, 48.2), 0.035, 4), RUBBER)
    girder((47.0, -G, GZ + 1.3), (47.0, G, GZ + 1.3), 0.6, 0.5, every=1.5)
    for sy in (1, -1):
        m.add(cyl(0.10, 0.5, 8).move(AX, sy * (AY + 1.2), AZ + 0.62), RUBBER)
        m.add(ball(0.20, 10, 6).move(AX, sy * (AY + 1.2), AZ + 1.25), "Light__FF2A18", angle=80)
        m.add(ball(0.20, 10, 6).move(TIP + 0.1, sy * G, GZ + 1.45), "Light__FF2A18", angle=80)
        m.add(cyl(0.08, 0.3, 8).move(TIP + 0.1, sy * G, GZ + 1.05), RUBBER)
    # Machinery house and electrical room on the tail.
    x0, x1, yh, z0, z1 = -29.0, -13.0, 4.6, 43.4, 48.6
    m.add(slab(x0 - 1.1, x1 + 1.1, -yh - 1.1, yh + 1.1, z0 - 0.18, z0), st)
    m.add(slab(x0, x1, -yh, yh, z0, z1), "Corrugated__D5D6D0")
    m.add(prism([(-yh - 0.2, z1), (yh + 0.2, z1), (0, z1 + 0.7)], x1 - x0 + 0.4, "x", x0 - 0.2), st)
    for y in (-yh - 0.02, yh + 0.02):
        for x in (-26.5, -21.0, -15.6):
            m.add(box((2.0, 0.10, 1.5), (x, y, z1 - 1.5), 0.02), st)
            for i in range(6):
                m.add(box((1.8, 0.10, 0.14), (0, 0, 0)).put(rot(35 if y > 0 else -35), (x, y + math.copysign(0.05, y), z1 - 2.08 + i * 0.23)), st)
        m.add(box((1.1, 0.10, 2.1), (-23.8, y, z0 + 1.05), 0.02), b)
    for z in (z0 + 0.25, z1 - 0.12):
        for y in (-yh - 0.03, yh + 0.03):
            m.add(box((x1 - x0 + 0.1, 0.08, 0.18), ((x0 + x1) / 2, y, z)), b)
    m.add(box((3.2, 2.4, 1.0), (-25.0, 0, z1 + 0.9), 0.05), st)
    m.add(cyl(0.45, 1.3, 14).move(-18.0, 1.5, z1 + 0.2), st)
    c = [(x0 - 1.05, -yh - 1.05, z0), (x1 + 1.05, -yh - 1.05, z0), (x1 + 1.05, yh + 1.05, z0), (x0 - 1.05, yh + 1.05, z0)]
    handrail(m, c + c[:1], y_, 1.05, 1.6)
    # Walkways along girders and boom, grating on brackets.
    for sy in (1, -1):
        for a, c in ((x1 + 1.2, HX - 0.8), (HX + 1.0, TIP - 0.4)):
            yo, yi = sy * (G + 1.65), sy * (G + 0.55)
            m.add(slab(a, c, min(yo, yi), max(yo, yi), GZ + 0.92, GZ + 0.98), st)
            handrail(m, [(a, yo, GZ + 0.98), (c, yo, GZ + 0.98)], y_, 1.05, 1.5, kick=True)
            for x in np.arange(a + 0.3, c, 2.0):
                m.add(beam((x, yi, GZ + 0.2), (x, yo, GZ + 0.86), 0.07, 0.07), b)
        x = np.linspace(HX + 1.0, TIP - 2, 30)                 # power cable in loops
        if sy > 0:
            m.add(ibeam((XL, G + 1.95, GZ + 0.1), (TIP - 1, G + 1.95, GZ + 0.1), 0.12, 0.16), st)
            t = np.linspace(0, 1, 9)
            for p, q in zip(x, x[1:]):
                m.add(tube(np.stack([p + (q - p) * t, np.full(9, G + 1.95), GZ - 0.05 - 4.6 * t * (1 - t)], 1), 0.05, 5), RUBBER)
            for p in np.arange(HX, TIP - 2, 3.4):
                m.add(beam((p, G + 0.5, GZ + 0.4), (p, G + 1.95, GZ + 0.2), 0.06, 0.08), b)
    # Trolley, cabin, ropes, spreader and the box it carries.
    TX = 37.0
    for sy in (1, -1):
        m.add(box((6.4, 0.7, 0.8), (TX, sy * (G - 0.62), GZ - 1.45), 0.06), y_)
        for dx in (-2.4, 2.4):
            m.add(cyl(0.36, 0.3, 14).put(rot(90), (TX + dx, sy * (G - 0.62) + 0.15, GZ - 0.62 - 0.5)), "Rust")
    for dx in (-2.8, 0, 2.8):
        m.add(ibeam((TX + dx, -G + 0.4, GZ - 1.55), (TX + dx, G - 0.4, GZ - 1.55), 0.3, 0.56), y_)
    m.add(slab(TX - 3.1, TX + 3.1, -G + 0.9, -0.9, GZ - 1.28, GZ - 1.22), st)
    m.add(slab(TX + 3.0, TX + 6.0, -1.5, 1.1, GZ - 2.1, GZ - 1.9), y_)
    m.add(prism([(TX + 3.2, -4.9), (TX + 5.6, -4.9), (TX + 6.15, -4.0), (TX + 6.15, -2.0), (TX + 3.2, -2.0)], 2.1, "y", -1.2).move(0, 0, GZ - 0.3), paint("DADAD2"))
    for dx, dz, sx, sz in ((4.6, -3.0, 2.2, 1.2),):
        for y in (-1.22, 0.92):
            m.add(box((sx, 0.06, sz), (TX + dx, y, GZ - 0.3 + dz), 0.02), GLASS)
    m.add(box((0.06, 1.8, 1.6), (TX + 6.16, -0.15, GZ - 0.3 - 3.0), 0.02), GLASS)
    m.add(box((0.06, 1.8, 0.95)).put(rot(0, 31.4), (TX + 5.89, -0.15, GZ - 0.3 - 4.47)), GLASS)
    for y in (-1.0, 0.7):
        for x in (TX + 3.4, TX + 5.6):
            m.add(rod((x, y, GZ - 2.4), (x, y, GZ - 1.9), 0.09, 8), y_)
    SZ = 21.5
    for sx in (-1, 1):
        for sy in (-1, 1):
            for d in (0.0, 0.35):
                m.add(rod((TX + sx * (1.3 + d), sy * 2.3, GZ - 1.6), (TX + sx * (0.55 + d), sy * 1.7, SZ + 1.2), 0.035, 4), RUBBER)
            m.add(cyl(0.38, 0.16, 14).put(rot(90), (TX + sx * 0.72, sy * 1.7 + 0.08, SZ + 1.15)), st)
    m.add(box((1.9, 4.2, 0.7), (TX, 0, SZ + 0.65), 0.08), y_)
    m.add(box((1.2, 11.8, 0.45), (TX, 0, SZ + 0.12), 0.05), y_)
    for sy in (1, -1):
        m.add(box((2.44, 0.5, 0.45), (TX, sy * 5.85, SZ + 0.05), 0.05), y_)
        for sx in (1, -1):
            m.add(prism([(-0.02, -0.75), (0.02, -0.75), (0.05, 0.1), (-0.05, 0.1)], 0.35, "y", -0.17).move(TX + sx * 1.24, sy * 5.6, SZ), y_)
    small_box(m, (TX, 0, SZ - 2.85), "Corrugated__D5D6D0", along="y", ribs=True)
    # Stairs up the landside leg.
    x, z, side = XL - 1.8, 4.9, 1
    ys = (Y + 1.35, Y + 2.35)
    m.add(slab(XL - 2.6, XL + 2.6, Y + 0.85, Y + 2.9, z - 0.08, z), st)
    k = 0
    while z < ZT - 0.5:
        rise = min(3.45, ZT + 0.9 - z)
        a, c = (XL - 1.7, XL + 1.7) if k % 2 == 0 else (XL + 1.7, XL - 1.7)
        yy = ys[k % 2]
        flight(m, (a, yy, z), (c, yy, z + rise), 0.75, b, 0.23)
        z += rise
        e = XL + math.copysign(2.25, c - XL)
        m.add(slab(e - 0.55, e + 0.55, Y + 0.9, Y + 2.8, z - 0.07, z), st)
        m.add(beam((e, Y + 0.6 if abs(e - XL) < 0.7 else Y, z - 0.2), (e, Y + 2.8, z - 0.12), 0.10, 0.14), b)
        o = e + math.copysign(0.55, c - XL)
        handrail(m, [(e - math.copysign(0.4, c - XL), Y + 2.8, z), (o, Y + 2.8, z), (o, Y + 0.9, z)], y_, 1.0, 1.0)
        if k % 2 == 0:
            m.add(beam((XL - 2.7, Y + 0.95, z - 0.12), (XL + 2.7, Y + 0.95, z - 0.12), 0.10, 0.16), b)
        k += 1
    for sx in (-2.75, 2.75):
        for yy in (Y + 0.92, Y + 2.84):
            m.add(rod((XL + sx, yy, 4.8), (XL + sx, yy, ZT + 1.6), 0.06, 6), b)
    m.add(slab(XL + 2.0, XL + 3.0, G + 1.5, Y + 1.0, z - 0.07, z), st)
    handrail(m, [(XL + 3.0, Y + 1.0, z), (XL + 3.0, G + 1.5, z)], y_, 1.0, 1.4)
    ladder(m, AX + 1.2, 3.2, GZ + 1.6, AZ + 0.6, rot(0, 0, 90), y_)
    ladder(m, XL + 0.9, -Y - 1.0, 0.8, 5.2, rot(0, 0, 180), y_)
    # Portal walkway, floodlights, cable reel, number.
    for sy in (1, -1):
        m.add(slab(XL + 0.8, XW - 0.8, sy * (Y + 0.95) - 0.4, sy * (Y + 0.95) + 0.4, 15.72, 15.78), st)
        handrail(m, [(XL + 0.8, sy * (Y + 1.33), 15.78), (XW - 0.8, sy * (Y + 1.33), 15.78)], y_, 1.05, 1.6)
        for x in (-9, -3, 3, 9):
            m.add(box((0.7, 0.4, 0.5), (x, sy * (Y - 0.7), 13.8), 0.05), st)
            m.add(box((0.6, 0.32, 0.03), (x, sy * (Y - 0.7), 13.54)), "Light__FFF0CC")
    for x in (24, 32, 44, 52, 60):
        for sy in (1, -1):
            m.add(box((0.7, 0.4, 0.4), (x, sy * (G + 0.75), GZ - 1.2), 0.05), st)
            m.add(box((0.6, 0.32, 0.03), (x, sy * (G + 0.75), GZ - 1.41)), "Light__FFF0CC")
    m.add(cyl(1.7, 0.5, 28).put(rot(0, 90), (XW + 1.0, 3.2, 6.4)), y_)
    m.add(lathe([(0.3, 0), (1.95, 0), (1.95, 0.05), (0.3, 0.05)], 28, closed=True).put(rot(0, 90), (XW + 0.95, 3.2, 6.4)), st)
    m.add(lathe([(0.3, 0), (1.95, 0), (1.95, 0.05), (0.3, 0.05)], 28, closed=True).put(rot(0, 90), (XW + 1.5, 3.2, 6.4)), st)
    m.add(box((0.6, 0.6, 2.4), (XW + 0.9, 3.2, 5.6), 0.05), b)
    m.add(box((2.2, 1.4, 2.0), (XL + 0.2, -4.5, 6.2), 0.05), st)
    for sy, yaw in ((-1, 0), (1, 180)):
        m.add(text("4", 1.6, 0.05, (0, sy * (Y + 0.57), 14.8), rot(0, 0, yaw)), paint("DADAD2"), angle=20)
        m.add(text("HARBOR 4", 1.5, 0.05, (6, sy * (G + 0.53), GZ - 0.05), rot(0, 0, yaw)), paint("DADAD2"), angle=20)
    return m


def small_box(m, at, mat, along="x", ribs=False, detail=True):
    """A container seen from far: at = middle of its floor."""
    L, W, H = 12.19, 2.44, 2.59
    R = rot() if along == "x" else rot(0, 0, 90)
    at = np.asarray(at, float)

    def put(s, uv=True):
        m.add(s.put(R, at), mat, drift=False)
    if ribs:
        for yaw in (0, 180):
            put(ribbed(L - 0.3, H - 0.3, 5 + yaw, 1).put(rot(0, 0, yaw), (0, -W / 2 + 0.07 if yaw == 0 else W / 2 - 0.07, 0.15)))
    j = int(m.rng.integers(0, 8)) * 0.3
    core = box((L - 0.10, W - (0.18 if ribs else 0.08), H - 0.08), (0, 0, H / 2)).shift_uv(j + 0.0, m.rng.integers(0, 8) * 0.3)
    put(core)
    if detail:
        for x in (-L / 2 + 0.08, L / 2 - 0.08):
            for y in (-W / 2 + 0.08, W / 2 - 0.08):
                put(plain(box((0.16, 0.16, H), (x, y, H / 2))))


@prop((181, 32, 52), (30000, 100000), False)
def Ship():
    """Container ship, bow at +X, origin at the waterline amidships."""
    m = Model("SM_Ship", 32)
    red, hullc, white = paint("6E2C22"), paint("22313F"), paint("CFCCC0")
    paints = ["Corrugated__" + c for c in ("8E3527", "2F5878", "4C6B4F", "B9B3A2")]
    B, D = 15.0, -6.0
    zs = np.array([-6.0, -5.7, -4.2, -2.0, 0.0, 0.7, 2.5, 5.0, 7.5, 9.0])
    stem = curve([-6, -4.0, -2.2, 0.0, 0.7, 5, 9.0, 13.0], [80.5, 86.5, 85.5, 80.5, 80.8, 84.2, 87.6, 90.0])
    stern = curve([-6, -4, -1, 1, 5, 13], [-74, -78, -84, -87.5, -89.6, -90.0])
    s = np.concatenate([np.linspace(0, 0.12, 6)[:-1], np.linspace(0.12, 0.70, 14)[:-1], np.linspace(0.70, 1.0, 22)])
    rings, tops = [], []
    for t in s:
        lift = 3.6 * float(smooth(0.875, 0.905, t)) + 0.4 * float(smooth(0.5, 1, t))
        right = []
        for i, z in enumerate(zs):
            zz = z + lift * max(0, (z - 2.5) / 6.5)
            k = (z - D) / 15.0                                 # 0 keel, 1 deck
            x = float(stern(zz)) + (float(stem(zz)) - float(stern(zz))) * t
            full = [0.60, 0.86, 0.97, 1, 1, 1, 1, 1, 1, 1][i]
            start = 0.60 + 0.16 * k ** 1.5
            w = 1 - max(0, (t - start) / (1 - start)) ** (1.7 + 1.0 * k)
            aft = 0.30 + 0.70 * float(smooth(-0.02, 0.24 - 0.17 * k, t)) if k < 0.75 else 0.90 + 0.10 * float(smooth(0, 0.1, t))
            bulb = 0.085 * math.exp(-((z + 3.8) / 1.5) ** 2) * float(smooth(0.8, 0.97, t)) * (1 - float(smooth(0.985, 1.0, t)) * 0.75)
            right.append((x, B * max(0.012, w * full * aft) + B * bulb, zz))
        right = np.array(right)
        rings.append(np.vstack([[(right[0, 0], 0, right[0, 2])], right, [(right[-1, 0], 0, right[-1, 2] + 0.0)], right[::-1] * (1, -1, 1)]))
        tops.append(right[-1])
    hull_ = loft(rings)

    def coat(c, n):
        return "Rust" if n[2] > 0.75 and c[2] > 5 else red if c[2] < 0.35 else hullc
    m.add(hull_, coat, angle=28)
    surf = Surface(hull_)
    tops = np.array(tops)
    # Bulwark round the bow, rubbing strakes, rails.
    f = tops[s > 0.885]
    for sy in (1, -1):
        q = f * (1, sy, 1)
        ring = [np.array([p + (0, 0, 0), p + (0, 0, 1.25), p + (-0.05, -sy * 0.18, 1.25), p + (-0.05, -sy * 0.18, 0)]) for p in q]
        m.add(loft(ring), hullc)
        mid = tops[(s > 0.02) & (s < 0.88)] * (1, sy, 1)
        mid = mid[::2] - (0, sy * 0.25, 0)
        handrail(m, mid, white, 1.1, 3.2, 0.035, 4)
        m.add(slab(-60, 40, sy * 15.0 - 0.10, sy * 15.0 + 0.10, 7.2, 7.5), hullc)
        # Draught marks and hull openings, anchor.
        x = 78.0
        p, _ = surf.hit("y+", [(x, 7.6)])
        m.add(cyl(0.75, 0.5, 14).put(rot(90), (x, sy * p[0, 1] + 0.25, 7.6)), hullc)
        m.add(rod((x + 0.4, sy * (p[0, 1] + 0.18), 7.4), (x + 0.6, sy * (p[0, 1] - 0.2), 4.9), 0.18, 8), "Rust")
        m.add(tube([(x - 0.7, sy * (p[0, 1] - 0.05), 5.8), (x + 0.6, sy * (p[0, 1] - 0.15), 4.9), (x + 1.9, sy * (p[0, 1] - 0.35), 5.8)], 0.22, 8), "Rust")
    for side in ("y+", "y-"):
        m.add(surf.letters(side, "GREY HERON", 2.0, (64.5, 6.9), 0.16, 0.12, 1.1), white, angle=20)
    m.add(text("GREY HERON", 1.3, 0.12, (-89.9, 0, 6.6), rot(0, 0, -90)), white, angle=20)
    # Forecastle: winches, mast, breakwater.
    top = 13.0
    m.add(slab(71.2, 71.6, -9.8, 9.8, 12.0, 15.6), white)
    m.add(rod((79, 0, top - 0.3), (79, 0, 23.5), 0.28, 8), white)
    m.add(slab(78.6, 79.4, -1.6, 1.6, 20.0, 20.15), white)
    m.add(ball(0.2, 8, 5).move(79, 0, 23.6), "Light__FFF0CC", angle=80)
    for sy in (1, -1):
        m.add(cyl(0.7, 2.2, 12).put(rot(90), (74.8, sy * 3.4 + 1.1, top + 0.9)), "Rust")
        m.add(box((1.8, 2.8, 0.6), (74.8, sy * 3.4, top + 0.3), 0.05), hullc)
        for x in (72.8, 77.5, 82):
            for d in (0, 0.9):
                m.add(cyl(0.22, 0.8, 8).move(x + d, sy * max(0.8, 7.0 - (x - 72) * 0.55), top - 0.05), hullc)
    # Hatches, containers and lashing bridges.
    deck = 9.0
    pitch, first = 13.35, -45.4
    bays = [first + i * pitch for i in range(9)] + [-83.2]
    heights = [6, 6, 5, 6, 5, 6, 5, 4, 3, 4]
    for b, xb in enumerate(bays):
        i = np.argmin(np.abs(tops[:, 0] - (xb + 6.2)))
        half = min(14.2, tops[i][1] - 0.3)
        rows = 2 * int((half - 1.25) / 2.5) + 1
        zb = deck + 1.7
        m.add(slab(xb - 6.3, xb + 6.3, -rows * 1.25, rows * 1.25, deck - 0.2, zb - 0.15), hullc)
        m.add(slab(xb - 6.4, xb + 6.4, -rows * 1.25 - 0.1, rows * 1.25 + 0.1, zb - 0.15, zb), "Rust")
        base = heights[b]
        for r in range(rows):
            yb = (r - rows // 2) * 2.5
            tall = base - int(m.rng.choice([0, 0, 0, 1, 1, 2])) - (1 if abs(r - rows // 2) == rows // 2 and m.rng.random() < 0.5 else 0)
            c = int(m.rng.integers(0, 4))
            for t in range(max(1, tall)):
                if m.rng.random() < 0.75:
                    c = int(m.rng.integers(0, 4))
                edge = r in (0, rows - 1) or t == tall - 1
                small_box(m, (xb + m.rng.uniform(-0.03, 0.03), yb + m.rng.uniform(-0.03, 0.03), zb + t * 2.6), paints[c], detail=edge)
        if xb > -80 and b < 9:                                # lashing bridge behind each bay
            x = xb + pitch / 2
            w = rows * 1.25 + 0.2
            for z in (zb + 2.4, zb + 5.0):
                m.add(slab(x - 0.35, x + 0.35, -w, w, z, z + 0.12), white)
            for y in np.linspace(-w + 0.2, w - 0.2, 7):
                m.add(slab(x - 0.12, x + 0.12, y - 0.12, y + 0.12, deck, zb + 6.1), white)
            for sy in (1, -1):
                m.add(rod((x, sy * (w - 0.2), zb + 0.2), (x, sy * w * 0.65, zb + 5), 0.09, 4), white)
    # Accommodation block with the bridge on top.
    x0, x1, w = -73.5, -58.5, 12.5
    z = deck - 0.2
    n = 8
    for i in range(n):
        h = 3.0 if i else 3.4
        inset = 0.0 if i < 6 else 0.4
        m.add(slab(x0 + inset * 2, x1 - inset, -w, w, z, z + h), white)
        m.add(slab(x0 - 0.9, x1 + (0.9 if i % 2 else 0.35), -w - 1.4, w + 1.4, z + h - 0.12, z + h + 0.06), white)
        if 0 < i < n - 1:
            for y in np.linspace(-w + 1.3, w - 1.3, 12):      # cabin windows
                m.add(box((0.10, 0.85, 1.05), (x1 - inset + 0.01, y, z + 1.7), 0.02), GLASS)
                m.add(box((0.10, 0.85, 1.05), (x0 + inset * 2 - 0.01, y, z + 1.7), 0.02), GLASS)
            for x in np.linspace(x0 + 1.6, x1 - 1.6, 6):
                m.add(box((0.85, 0.10, 1.05), (x, w + 0.01, z + 1.7), 0.02), GLASS, both=True)
            for sy in (1, -1):
                handrail(m, [(x0 - 0.8, sy * (w + 1.3), z + 0.0), (x1 + 0.3, sy * (w + 1.3), z + 0.0)], white, 1.1, 1.9, 0.03, 4)
                s0, s1 = (x0 + 0.5, x0 + 4.4) if i % 2 else (x0 + 4.4, x0 + 0.5)
                m.add(beam((s0, sy * (w + 0.75), z), (s1, sy * (w + 0.75), z + h - 0.05), 0.8, 0.14), white)
        z += h
    zb = z
    m.add(slab(x1 - 8.0, x1 + 0.8, -15.8, 15.8, zb, zb + 0.35), white)
    m.add(slab(x1 - 7.6, x1 + 0.4, -15.6, 15.6, zb + 0.3, zb + 1.35), white)
    m.add(slab(x1 - 7.5, x1 + 0.3, -9.5, 9.5, zb + 1.3, zb + 3.1), white)
    m.add(slab(x1 - 7.8, x1 + 0.9, -10.0, 10.0, zb + 3.0, zb + 3.3), white)
    for y in np.linspace(-8.75, 8.75, 11):
        m.add(box((0.14, 1.45, 1.15), bevel=0.02).put(rot(0, 8), (x1 + 0.32, y, zb + 2.15)), GLASS)
    for x in np.linspace(x1 - 6.6, x1 - 0.6, 4):
        m.add(box((1.45, 0.12, 1.15), (x, 9.52, zb + 2.15), 0.02), GLASS, both=True)
    for sy in (1, -1):
        handrail(m, [(x1 - 7.6, sy * 9.5, zb + 1.35), (x1 - 7.6, sy * 15.6, zb + 1.35), (x1 + 0.4, sy * 15.6, zb + 1.35)], white, 0.5, 1.6, 0.03, 4, mids=())
        m.add(ball(0.16, 8, 5).move(x1 - 3, sy * 15.75, zb + 0.9), "Light__FFF0CC", angle=80)
        m.add(tube([(x1 - 4, sy * 12.4, zb - 6), (x1 - 4, sy * 15.0, zb)], 0.22, 6), white)
    # Masts, radars, funnel, boats.
    zt = zb + 3.3
    xm = x1 - 4
    for sy in (1, -1):
        m.add(rod((xm - 1.2, sy * 1.6, zt), (xm - 0.4, sy * 0.35, zt + 7), 0.16, 8), white)
    m.add(rod((xm + 0.9, 0, zt), (xm, 0, zt + 9.5), 0.16, 8), white)
    for h, l in ((4.0, 4.6), (6.6, 3.2)):
        m.add(slab(xm - 0.9, xm + 0.9, -1.3, 1.3, zt + h - 0.4, zt + h - 0.3), white)
        m.add(box((0.35, l, 0.32), (xm + 0.4, 0, zt + h + 0.25), 0.05), white)
    m.add(ball(0.9, 14, 8).move(xm - 1.5, 5.5, zt + 1.3), white, angle=80)
    m.add(ball(0.65, 12, 8).move(xm - 1.5, -5.5, zt + 1.0), white, angle=80)
    for y in (5.5, -5.5):
        m.add(cyl(0.18, 0.7, 8).move(xm - 1.5, y, zt), white)
    m.add(ball(0.2, 8, 5).move(xm, 0, zt + 9.6), "Light__FFF0CC", angle=80)
    fun = [np.column_stack([loop(-76.6 + dx, -80.2 + dx * 0.6, 3.4 - k, 0.5, 0.3, 1.1), np.full(40, zz)]) for zz, dx, k in ((deck, 0, 0), (30, 0, 0), (30.05, 0.12, -0.1), (32.6, 0.0, -0.1), (32.65, -0.12, 0), (36.0, -0.5, 0.2))]
    m.add(loft(fun), lambda c, n: paints[0] if 30 < c[2] < 32.7 else hullc if c[2] >= 32.7 else white, angle=40)
    for x, y in ((-78.5, 1.0), (-78.5, -1.0), (-79.6, 0)):
        m.add(cyl(0.38, 1.4, 10).move(x, y, 35.9), "Rust")
    m.add(slab(-76.8, -73.0, -4.5, 4.5, deck - 0.1, 24.0), white)
    for sy in (1, -1):
        boat = [np.column_stack([np.full(12, x), sy * 15.2 + r * 1.25 * np.cos(np.radians(np.arange(12) * 30)), 20.0 + r * 1.2 * np.sin(np.radians(np.arange(12) * 30))])
                for x, r in ((-70.8, 0.25), (-70.2, 0.75), (-69.0, 1.0), (-65.0, 1.0), (-63.8, 0.75), (-63.2, 0.25))]
        m.add(loft(boat), paints[0], angle=60)
        for x in (-69.2, -64.8):
            m.add(tube(round_path([(x, sy * 12.4, 18.6), (x, sy * 14.0, 22.4), (x, sy * 15.3, 22.2)], 1.0, 0.4), 0.16, 6), white)
            m.add(rod((x, sy * 15.25, 22.2), (x, sy * 15.25, 21.0), 0.04, 4), white)
    for y in np.linspace(-11, 11, 5):                         # deck floods under the bridge front
        m.add(box((0.3, 0.5, 0.35), (x1 + 0.7, y, zb - 0.3), 0.03), "Light__FFF0CC")
    return m


@prop((26.1, 9.7, 17), (4000, 20000), False)
def Tug():
    """Harbour tug, bow at +X, origin at the waterline amidships."""
    m = Model("SM_Tug", 33)
    hullc, red, white, buff = RUBBER, paint("6E2C22"), paint("C9C3B2"), paint("B9892F")
    zs = [-2.4, -2.2, -1.2, 0.0, 0.3, 1.2, 2.0]
    rings, tops = [], []
    for t in np.concatenate([np.linspace(0, 0.2, 6)[:-1], np.linspace(0.2, 0.6, 7)[:-1], np.linspace(0.6, 1, 14)]):
        sheer = 0.35 * (1 - t) ** 3 + 2.0 * max(0, t - 0.35) ** 1.8 * 1.6
        right = []
        for i, z in enumerate(zs):
            zz = z + sheer * max(0, z) / 2.0
            k = (z + 2.4) / 4.4
            xa, xb = -9.0 - 3.6 * k ** 0.6, 9.5 + 3.3 * k
            w = 4.5 * (0.35 + 0.65 * k ** 0.35 if i else 0.25)
            a = (1 - max(0, (t - 0.5) / 0.5) ** (2.0 + 0.8 * k)) ** 0.9
            c = 1 - 0.62 * max(0, 1 - t / 0.20) ** 2.2
            right.append((xa + (xb - xa) * t, max(0.06, w * a * c), zz))
        right = np.array(right)
        rings.append(np.vstack([[(right[0, 0], 0, right[0, 2])], right, [(right[-1, 0], 0, right[-1, 2])], right[::-1] * (1, -1, 1)]))
        tops.append(right[-1])
    m.add(loft(rings), lambda c, n: "Wood" if n[2] > 0.75 and c[2] > 1 else red if c[2] < 0.15 else hullc, angle=30)
    tops = np.array(tops)
    edge = np.vstack([tops[::-1] * (1, -1, 1), tops])           # bulwark with rubber fendering, once round
    out = []
    way = unit(np.gradient(edge * (1, 1, 0), axis=0))
    for p, w in zip(edge, way):
        n = np.array([-w[1], w[0], 0.0])
        n = n if n @ (p * (0.3, 1, 0) + (0.2 * (p[0] > 10), 0, 0)) > 0 else -n
        out.append(np.array([p - (0, 0, 0.05), p + n * 0.12 + (0, 0, 0.95), p - n * 0.06 + (0, 0, 0.95), p - n * 0.16 - (0, 0, 0.05)]))
    m.add(loft(out), hullc)
    m.add(tube(edge + (0, 0, 0.0), 0.20, 8), RUBBER)
    a = np.radians(np.linspace(-85, 85, 11))
    m.add(tube(np.stack([11.75 + 0.85 * np.cos(a), 1.25 * np.sin(a), np.full(11, tops[-1][2] + 0.45)], 1), 0.40, 10), RUBBER)
    tyre = lathe([(0.28, -0.13), (0.45, -0.13), (0.52, -0.06), (0.52, 0.06), (0.45, 0.13), (0.28, 0.13)], 14, closed=True)
    for p in edge[2:-2:2]:
        if -9 < p[0] < 9.5:
            s = math.copysign(1, p[1])
            m.add(tyre.put(rot(90), p + (0, s * 0.22, -0.55)), RUBBER)
            m.add(rod(p + (0, s * 0.12, 0.5), p + (0, s * 0.25, -0.1), 0.02, 4), "Rust")
    # Deckhouse, wheelhouse, funnel, mast, winches.
    d = 2.2

    def house(xa, xb, w, z0, z1, mat, r=0.9):
        q = loop(xb, xa, w, 0.35, 0.1, r, 0.0)
        m.add(loft([np.column_stack([q, np.full(len(q), z)]) for z in (z0, z1)]), mat, angle=40)
        q = loop(xb + 0.35, xa - 0.35, w + 0.35, 0.35, 0.1, r, 0.0)
        m.add(loft([np.column_stack([q, np.full(len(q), z)]) for z in (z1 - 0.02, z1 + 0.14)]), white, angle=40)
    house(-4.5, 6.0, 2.7, d - 0.4, 4.9, buff)
    house(-1.0, 5.6, 2.2, 5.0, 7.2, white)
    house(1.6, 5.2, 1.9, 7.3, 9.7, buff)
    for a in np.linspace(-1.35, 1.35, 5):
        m.add(box((0.08, 0.58, 0.95), (5.2 - 0.35 * (a / 1.9) ** 2 + 0.0, a, 8.75), 0.02), GLASS)
    for x in (2.6, 3.7, 4.5):
        m.add(box((0.7, 0.10, 0.95), (x, 1.88, 8.75), 0.02), GLASS, both=True)
    for y in (-0.9, 0.0, 0.9):
        m.add(box((0.08, 0.6, 0.8), (1.6, y, 8.8), 0.02), GLASS)
    for x in (-3.4, -1.6, 0.4, 2.2, 4.0):
        m.add(cyl(0.22, 0.12, 12).put(rot(90), (x, 2.76, 3.6)), GLASS, both=True)
    for x in (0.4, 2.6, 4.2):
        m.add(box((0.6, 0.10, 0.8), (x, 2.2, 6.2), 0.02), GLASS, both=True)
    m.add(box((0.8, 0.10, 1.8), (-2.6, 2.7, 3.2), 0.02), white, both=True)
    m.add(lathe([(0.9, 5.0), (0.9, 8.2), (0.98, 8.22), (0.98, 8.6), (0.85, 8.62), (0.80, 9.4), (0.62, 9.4), (0.62, 9.0), (0, 9.0)], 18).move(-2.7), lambda c, n: red if 7.2 < c[2] < 8.21 else hullc, angle=35)
    m.add(lathe([(0.915, 6.6), (0.925, 6.6), (0.925, 7.3), (0.915, 7.3)], 18, closed=True).move(-2.7), white)
    m.add(rod((1.9, 0, 9.8), (1.5, 0, 14.6), 0.10, 8), white)
    m.add(rod((1.7, -1.4, 12.2), (1.7, 1.4, 12.2), 0.05, 6), white)
    m.add(box((0.25, 1.9, 0.22), (2.1, 0, 10.9), 0.04), white)
    for z in (11.6, 12.6, 13.6):
        m.add(ball(0.13, 8, 5).move(1.85 - 0.08 * (z - 10), 0, z), "Light__FFF0CC", angle=80)
    m.add(ball(0.12, 8, 5).move(4.0, 1.95, 7.6), "Light__2EE57A", angle=80)
    m.add(ball(0.12, 8, 5).move(4.0, -1.95, 7.6), "Light__FF2A18", angle=80)
    for x, z, w in ((-4.6, 5.05, 2.9), (-1.0, 7.35, 2.4)):
        handrail(m, [(1.2 if z > 7 else -1.2, w, z), (x, w, z), (x, -w, z), (1.2 if z > 7 else -1.2, -w, z)], white, 0.95, 1.3, 0.025, 4)
    m.add(cyl(0.55, 1.7, 14).put(rot(90), (-6.8, 0.85, d + 0.75)), "Rust")
    m.add(box((1.6, 2.2, 0.5), (-6.8, 0, d + 0.2), 0.05), hullc)
    m.add(cyl(0.45, 1.4, 12).put(rot(90), (8.4, 0.7, 3.4)), "Rust")
    for x, y in ((-9.0, 1.2), (-9.0, -1.2), (10.0, 0.6), (10.0, -0.6)):
        m.add(cyl(0.18, 1.5, 8).move(x, y, 1.9), hullc)
    m.add(rod((-9.0, -1.6, 3.0), (-9.0, 1.6, 3.0), 0.15, 8), hullc)
    for s, yaw in ((-1, 0), (1, 180)):
        m.add(text("OTTER", 0.42, 0.04, (3.4, s * 1.945, 8.0), rot(0, 0, yaw)), white, angle=20)
    return m


@prop((20, 4.6, 7.0), (2000, 9000), False)
def Quay():
    """20 m of quay wall along X, front facing -Y at y = -2; top at z = 0, foot at z = -6. Pieces join end to end."""
    m = Model("SM_Quay", 34)
    con, wet = "Concrete", "Concrete__6F7565"
    m.add(slab(-10, 10, -1.75, 2, -4.1, -0.55), con, drift=False)
    m.add(slab(-10, 10, -1.80, 2, -6.0, -4.1), wet, drift=False)
    m.add(slab(-10, 10, -2.0, 2, -0.55, 0.0, 0.03), con, drift=False)
    m.add(slab(-10, 10, -2.03, -1.90, -0.14, 0.012, 0.02), "Rust")
    m.add(slab(-9.98, 9.98, -1.86, -1.74, -4.25, -3.95, 0.03), "Limestone__8E8A80")
    for x in (-7.5, -2.5, 2.5, 7.5):
        m.add(slab(x - 0.35, x + 0.35, -1.95, -1.70, -6.0, -0.5, 0.06), con)
        m.add(slab(x - 0.36, x + 0.36, -1.98, -1.70, -6.0, -4.1, 0.06), wet)
        # Fender: tyres on chains in front of two timbers.
        for dx in (-0.2, 0.2):
            m.add(box((0.30, 0.28, 4.4), (x + dx * 0.9, -2.08, -2.9), 0.03), "Wood__7D7568", grain=True)
        ty = lathe([(0.36, -0.22), (0.62, -0.24), (0.80, -0.14), (0.84, 0), (0.80, 0.14), (0.62, 0.24), (0.36, 0.22), (0.44, 0.10), (0.44, -0.10)], 20, closed=True)
        for z in (-1.35, -3.2):
            m.add(ty.put(rot(90) , (x, -2.42, z)), RUBBER, angle=40)
        for s in (1, -1):
            m.add(tube([(x + s * 0.35, -2.0, -0.35), (x + s * 0.30, -2.35, -0.55), (x + s * 0.18, -2.42, -0.95)], 0.035, 5), "Rust")
            m.add(rod((x + s * 0.2, -2.42, -1.95), (x + s * 0.2, -2.42, -2.55), 0.035, 5), "Rust")
    for x in (-5.0, 5.0):
        m.add(lathe([(0.42, 0), (0.42, 0.05), (0.26, 0.09), (0.22, 0.30), (0.24, 0.46), (0.38, 0.56), (0.40, 0.66), (0.33, 0.74), (0, 0.77)], 16).move(x, -1.25), paint("2B2C2C"), angle=40)
        for k in range(6):
            a = math.pi * k / 3
            m.add(cyl(0.035, 0.05, 6).move(x + 0.35 * math.cos(a), -1.25 + 0.35 * math.sin(a), 0.045), "Rust")
    for x in (0.0,):
        for s in (1, -1):
            m.add(tube(round_path([(x + s * 0.24, -1.55, 0.0), (x + s * 0.24, -1.55, 0.75), (x + s * 0.24, -2.12, 0.75), (x + s * 0.24, -2.12, -5.6)], 0.22), 0.03, 6), "Rust")
        for z in np.arange(-5.4, -0.1, 0.32):
            m.add(rod((x - 0.24, -2.12, z), (x + 0.24, -2.12, z), 0.02, 5), "Rust")
        for z in (-0.4, -2.4, -4.6):
            for s in (1, -1):
                m.add(beam((x + s * 0.24, -2.12, z), (x + s * 0.24, -1.7, z), 0.05, 0.05), "Rust")
    for x in (-9.2, -3.9, 4.6):                               # drains
        m.add(lathe([(0.17, 0), (0.17, 0.42), (0.13, 0.42), (0.13, 0.12), (0, 0.12)], 12).put(rot(90), (x, -1.70, -1.05)), "Rust")
    m.add(tube(catmull([(-10, -1.79, -0.9), (-6, -1.80, -0.98), (-2, -1.80, -0.92), (3, -1.80, -1.0), (10, -1.79, -0.9)], 1.0), 0.05, 6), RUBBER)
    return m


@prop((41, 19, 13.6), (2500, 12000))
def Shed():
    """Long dock shed, ridge along X, rolling doors at both ends and along -Y and +Y."""
    m = Model("SM_Shed", 35)
    wall, trim, door = "Corrugated__8FA39A", "Steel__7E8583", "Corrugated__6B7F8C"
    L, W, E, R = 20.0, 9.0, 8.4, 12.0
    body = prism([(-W, 0), (W, 0), (W, E), (0, R - 0.25), (-W, E)], 2 * L, "x", -L)
    holes, doors = [], []
    for sy in (1, -1):
        for x in (-13.5, -4.5, 4.5, 13.5):
            holes.append(slab(x - 2.2, x + 2.2, min(sy * (W - 0.4), sy * (W + 1)), max(sy * (W - 0.4), sy * (W + 1)), 0.35, 5.2))
            doors.append((x, sy))
    for sx in (1, -1):
        holes.append(slab(min(sx * (L - 0.5), sx * (L + 1)), max(sx * (L - 0.5), sx * (L + 1)), -3.0, 3.0, 0.05, 6.2))
    body = cut(body, *holes)

    def skin(c, n):
        if abs(c[1]) < W - 0.05 and abs(c[0]) < L - 0.05 and c[2] < 6.3:
            return door if abs(n[2]) < 0.5 and (abs(abs(c[1]) - (W - 0.4)) < 0.02 or abs(abs(c[0]) - (L - 0.5)) < 0.02) else trim
        return wall
    m.add(body, skin, drift=False)
    # Roof sheets with an overhang, ridge vent, skylights, gutters.
    s = math.atan2(R - E, W)
    for sy in (1, -1):
        p = lambda t, z: (sy * (W * (1 - t) + 0.55 * (1 - t) * 1.0), E + (R - E) * t + z - (0.21 if t == 0 else 0))
        q = [p(0, 0.0), p(1, 0.0), p(1, 0.16), p(0, 0.16)]
        roof = prism(q, 2 * L + 0.9, "x", -L - 0.45)
        m.add(roof, "Corrugated__7C7B78", drift=False)
        for x in (-15, -9, -3, 3, 9, 15):
            c0, c1 = np.array((x, *p(0.25, 0.17))), np.array((x, *p(0.80, 0.17)))
            m.add(beam(c0, c1, 1.7, 0.10, up=(0, 0, 1)), "Steel__A9B7B4")
            for dx in (-0.9, 0.9):
                m.add(beam(c0 + (dx, 0, 0.02), c1 + (dx, 0, 0.02), 0.10, 0.16, up=(0, 0, 1)), trim)
        g = np.array([(-0.14, 0.16), (-0.14, -0.02), (0.14, -0.02), (0.14, 0.16), (0.10, 0.16), (0.10, 0.03), (-0.10, 0.03), (-0.10, 0.16)])
        m.add(prism(g + (sy * (W + 0.70), E - 0.28), 2 * L + 0.9, "x", -L - 0.45), trim)
        for x in (-19.0, -9.0, 0.0, 9.0, 19.0):
            m.add(tube(round_path([(x, sy * (W + 0.66), E - 0.265), (x, sy * (W + 0.66), E - 0.7), (x, sy * (W + 0.12), E - 1.2), (x, sy * (W + 0.12), 0.25)], 0.2), 0.075, 7), "Rust")
        for x in np.linspace(-L + 0.15, L - 0.15, 10):         # steel frames showing outside
            if all(abs(x - q[0]) > 2.45 for q in doors):
                m.add(slab(x - 0.12, x + 0.12, sy * W - 0.10, sy * W + 0.10, 0, E - 0.25, 0.02), trim)
    m.add(prism([(-1.3, R - 0.45), (1.3, R - 0.45), (1.3, R + 0.75), (0, R + 1.15), (-1.3, R + 0.75)], 30.0, "x", -15.0), "Corrugated__7C7B78", drift=False)
    for sy in (1, -1):
        for i in range(4):
            m.add(box((29.6, 0.05, 0.16)).put(rot(sy * 40), (0, sy * 1.33, R + 0.02 + 0.18 * i)), trim)
    for x in (-10, 0, 10):
        m.add(lathe([(0.42, R + 0.9), (0.42, R + 1.45), (0.60, R + 1.5), (0.60, R + 1.62), (0, R + 1.85)], 14).move(x), "Rust")
    # Door tracks, frames, lamps, loading ledge, end windows.
    for x, sy in doors:
        y = sy * (W + 0.02)
        for dx in (-2.30, 2.30):
            m.add(slab(x + dx - 0.12, x + dx + 0.12, y - 0.10, y + 0.10, 0.3, 5.45, 0.02), trim)
        m.add(slab(x - 2.6, x + 2.6, y - 0.22, y + 0.22, 5.2, 5.75, 0.03), trim)
        for z in np.arange(0.9, 5.0, 0.62):
            m.add(slab(x - 2.18, x + 2.18, sy * (W - 0.40) - 0.03, sy * (W - 0.40) + 0.03, z, z + 0.06), door)
        m.add(rod((x, y, 6.6), (x, sy * (W + 0.75), 6.75), 0.035, 6), trim)
        m.add(lathe([(0, 6.78), (0.10, 6.74), (0.30, 6.55), (0.28, 6.54), (0, 6.62)], 12).move(x, sy * (W + 0.75)), trim)
        m.add(ball(0.10, 8, 5).move(x, sy * (W + 0.75), 6.54), "Light__FFD9A0", angle=80)
    for sy in (1, -1):
        m.add(slab(-L + 0.4, L - 0.4, min(sy * W, sy * (W + 0.45)), max(sy * W, sy * (W + 0.45)), 0, 0.35, 0.04), "Concrete")
    for sx in (1, -1):
        x = sx * (L + 0.02)
        for y in (-3.10, 3.10):
            m.add(slab(x - 0.12, x + 0.12, y - 0.12, y + 0.12, 0, 6.45, 0.02), trim)
        m.add(slab(x - 0.28, x + 0.28, -3.5, 3.5, 6.2, 6.9, 0.03), trim)
        for z in np.arange(0.7, 6.0, 0.62):
            m.add(slab(sx * (L - 0.5) - 0.03, sx * (L - 0.5) + 0.03, -2.98, 2.98, z, z + 0.06), door)
        for y in (-6.2, 6.2):
            m.add(slab(x - 0.08, x + 0.08, y - 1.3, y + 1.3, 3.2, 5.4, 0.02), trim)
            for i in range(4):
                for j in range(3):
                    m.add(box((0.05, 0.52, 0.58), (x + sx * 0.075, y - 0.9 + 0.6 * i, 3.63 + 0.67 * j)), GLASS)
        m.add(text("PIER 9", 1.25, 0.06, (x + sx * 0.02, 0, 8.6), rot(0, 0, 90 * sx)), paint("D9D5C6"), angle=20)
    return m


@prop((11.4, 60.6, 13.3), (5000, 16000), False)
def Pier():
    """Wooden finger pier: starts at y = 0 and runs 60 m along -Y; deck at z = 0."""
    m = Model("SM_Pier", 36)
    wd, dark = "Wood", "Wood__6E675C"
    y = -0.02
    i = 0
    while y > -59.9:
        w = m.rng.uniform(0.27, 0.33)
        w = min(w, 60 + y)
        sag = m.rng.uniform(-0.02, 0.0)
        e0, e1 = m.rng.uniform(-0.08, 0.08, 2)
        if m.rng.random() > 0.012:
            m.add(slab(-5 + e0, 5 + e1, y - w + 0.018, y, -0.10 + sag, sag), wd, grain=True)
        y -= w
        i += 1
    for x in (-4.6, -2.3, 0, 2.3, 4.6):
        m.add(slab(x - 0.15, x + 0.15, -60, 0, -0.45, -0.115), dark, grain=True)
    for k in range(13):
        yb = -0.6 - k * 4.9
        m.add(box((10.3, 0.36, 0.38), (0, yb, -0.63), 0.03), dark, grain=True)
        for x in (-4.6, -1.6, 1.6, 4.6):
            dx, dy = m.rng.uniform(-0.12, 0.12, 2)
            m.add(tube([(x + dx * 2, yb + dy * 2, -7.5), (x, yb, -0.78)], 0.19, 9, (1.1, 0.95)), dark)
        for s in (1, -1):
            m.add(beam((s * 4.4, yb + s * 0.22, -1.0), (-s * 1.4, yb + s * 0.22, -4.4), 0.10, 0.24), dark, grain=True)
    for sx in (1, -1):
        m.add(slab(sx * 4.86 - 0.14, sx * 4.86 + 0.14, -59.9, -0.1, 0.10, 0.38, 0.03), wd, grain=True)          # kerb timber
        for y in np.arange(-0.8, -59.5, -2.45):
            m.add(slab(sx * 4.86 - 0.12, sx * 4.86 + 0.12, y - 0.25, y + 0.25, 0.0, 0.11), dark)
        for k in range(6):                                    # mooring posts, some in threes
            yb = -4.0 - k * 10.6
            tilt = m.rng.uniform(-0.12, 0.12, 2)
            top = m.rng.uniform(1.0, 1.5)
            m.add(tube([(sx * 5.32, yb, -7.5), (sx * 5.30, yb, 0), (sx * 5.30 + tilt[0], yb + tilt[1], top)], 0.21, 10), dark)
            m.add(lathe([(0.215, 0), (0.235, 0.02), (0.235, 0.16), (0.215, 0.18)], 10, closed=True).move(sx * 5.30 + tilt[0] * 0.6, yb + tilt[1] * 0.6, top * 0.6), "Rust")
    for x in (-5.4, -4.9, 4.9, 5.4, 0.3, -0.3):
        for d in ((0, 0),):
            m.add(tube([(x * 1.02, -60.4, -7.5), (x, -60.15, 0), (x * 0.985, -60.05, 1.5 + 0.3 * math.sin(x * 5))], 0.22, 10), dark)
    for sx, yb in ((-1, -9.0), (1, -27.0), (-1, -45.0)):      # lamp posts
        x = sx * 4.45
        m.add(box((0.18, 0.18, 5.6), (x, yb, 2.8), 0.02), dark, grain=True)
        m.add(tube(round_path([(x, yb, 5.2), (x, yb, 5.75), (x - sx * 1.0, yb, 5.75), (x - sx * 1.0, yb, 5.5)], 0.25), 0.03, 6), "Rust")
        m.add(lathe([(0, 5.52), (0.08, 5.50), (0.27, 5.32), (0.25, 5.31), (0, 5.40)], 12).move(x - sx * 1.0, yb), "Steel")
        m.add(ball(0.09, 8, 5).move(x - sx * 1.0, yb, 5.31), "Light__FFD9A0", angle=80)
    for s in (0.23, -0.23):
        m.add(rod((5.12, -33 + s, -5.5), (5.12, -33 + s, 0.9), 0.03, 6), "Rust")
    for z in np.arange(-5.3, 0.1, 0.33):
        m.add(rod((5.12, -33.23, z), (5.12, -32.77, z), 0.02, 5), "Rust")
    for x, y, s in ((-3.6, -50.5, 1.0), (-3.5, -51.7, 0.85), (-2.5, -50.9, 0.9)):
        m.add(box((s, s, s * 0.9), (x, y, s * 0.45), 0.02), wd)
    for x, y in ((3.2, -15.0), (3.75, -15.5), (3.1, -15.8)):
        m.add(lathe([(0.27, 0), (0.30, 0.05), (0.31, 0.30), (0.33, 0.32), (0.31, 0.34), (0.31, 0.58), (0.33, 0.60), (0.31, 0.62), (0.30, 0.86), (0.27, 0.90)], 14).move(x, y), "Rust")
    t = np.linspace(0, 1, 60)
    m.add(tube(np.stack([-3.4 + (0.55 - 0.15 * t) * np.cos(t * 26), -20 + (0.55 - 0.15 * t) * np.sin(t * 26), 0.05 + 0.20 * t], 1), 0.04, 5), "Wood__B9A67E")
    return m


# ================================================================================================ park
@prop((11.6, 11.6, 6.0), (3000, 14000))
def Fountain():
    """Two-tiered stone fountain in an eight-sided pool."""
    m = Model("SM_Fountain", 40)
    st, water = "Limestone__D9D4C8", "Steel__26343A"
    m.add(lathe([(6.25, 0), (6.25, 0.18), (5.95, 0.20), (5.95, 0.36), (5.80, 0.38), (5.75, 0.52), (5.62, 0.62), (5.62, 0.78), (5.85, 0.84), (5.85, 0.98), (5.20, 1.0), (5.10, 0.92), (5.10, 0.30), (0, 0.30)], 8, phase=0.5), st, angle=25)
    m.add(lathe([(0, 0.32), (5.12, 0.32), (5.12, 0.70), (0, 0.70)], 24), water)
    for k in range(8):
        a = math.pi * (k + 0.5) / 4
        R = rot(0, 0, math.degrees(a))
        m.add(box((0.62, 0.62, 1.12), (5.72, 0, 0.56), 0.04).put(R, (0, 0, 0)), st)
        m.add(lathe([(0.20, 1.10), (0.12, 1.20), (0.26, 1.34), (0.30, 1.50), (0.22, 1.66), (0.10, 1.74), (0.06, 1.86), (0, 1.90)], 10).move(5.72).put(R, (0, 0, 0)), st)
    # Fluted foot, great bowl, stem, small bowl, finial.
    m.add(lathe([(1.7, 0.4), (1.7, 0.95), (1.45, 1.05), (1.35, 1.25), (0.95, 1.40)], 16), st, angle=25)

    def flute(r0, r1, z0, z1, n=12, depth=0.86):
        a = 2 * math.pi * np.arange(n * 2) / (n * 2)
        rings = []
        for t in np.linspace(0, 1, 6):
            r = r0 + (r1 - r0) * t - 0.10 * math.sin(math.pi * t) * r0
            q = r * np.where(np.arange(n * 2) % 2, depth, 1)
            rings.append(np.stack([q * np.cos(a), q * np.sin(a), np.full(n * 2, z0 + (z1 - z0) * t)], 1))
        m.add(loft(rings), st, angle=30)

    def bowl(R, z, h, n=32):
        a = 2 * math.pi * np.arange(n) / n
        prof = [(0.18, -h), (0.45, -h * 0.90), (0.75, -h * 0.55), (0.93, -h * 0.15), (0.97, -0.02), (1.0, 0.02), (1.0, 0.10), (0.94, 0.12), (0.90, 0.02), (0.75, -h * 0.30)]
        rings = []
        for i, (r, dz) in enumerate(prof):
            lobes = 1 + (0.035 * np.abs(np.sin(a * 6)) if 0 < i < 5 else 0 * a)
            rings.append(np.stack([R * r * lobes * np.cos(a), R * r * lobes * np.sin(a), np.full(n, z + dz)], 1))
        m.add(loft(rings), st, angle=35)
        m.add(lathe([(0, z - h * 0.2), (R * 0.90, z - h * 0.2), (R * 0.93, z + 0.045), (0, z + 0.045)], n), water)
    flute(0.95, 0.70, 1.35, 2.35)
    m.add(lathe([(0.72, 2.3), (0.95, 2.38), (0.95, 2.48), (0.6, 2.56)], 16), st, angle=25)
    bowl(2.6, 3.15, 0.72)
    flute(0.52, 0.36, 3.1, 4.25, 10)
    bowl(1.35, 4.75, 0.55, 24)
    m.add(lathe([(0.24, 4.7), (0.20, 5.05), (0.30, 5.14), (0.30, 5.22), (0.15, 5.30), (0.24, 5.48), (0.27, 5.62), (0.18, 5.80), (0.07, 5.92), (0, 6.0)], 14), st)
    # Falling threads of water around both bowls.
    for R, z0, z1, n in ((2.6, 3.2, 0.72, 24), (1.35, 4.8, 3.2, 14)):
        for k in range(n):
            a = 2 * math.pi * (k + 0.3 * m.rng.random()) / n
            c, s = math.cos(a), math.sin(a)
            t = np.linspace(0, 1, 5)
            r = R + 0.04 + 0.30 * t
            m.add(tube(np.stack([r * c, r * s, z0 - 0.10 + (z1 - z0) * t ** 2 + 0.12 * (1 - t) * t], 1), 0.022, 4, (1, 0.8, 0.7, 0.7, 0.9)), "Steel__B9C6C8")
    return m


@prop((0.12, 5.0, 1.0), (300, 2500))
def Lawnfence():
    """5 m of low iron park fence along Y; pieces join end to end."""
    m = Model("SM_Lawnfence", 41)
    for y in (-1.25, 1.25):
        m.add(box((0.055, 0.055, 0.98), (0, y, 0.49), 0.008), IRON)
        m.add(ball(0.045, 8, 5).move(0, y, 1.0), IRON)
        m.add(box((0.16, 0.16, 0.05), (0, y, 0.025), 0.01), "Concrete")
    for z in (0.16, 0.72):
        m.add(box((0.022, 5.0, 0.035), (0, 0, z)), IRON)
    for i in range(38):
        y = -2.435 + i * 0.1316
        if abs(abs(y) - 1.25) > 0.05:
            m.add(rod((0, y, 0.10), (0, y, 0.80), 0.009, 4), IRON)
    for i in range(19):                                       # hoops on top
        y = -2.37 + i * 0.2632
        if abs(abs(y) - 1.25) > 0.02:
            a = np.radians(np.linspace(0, 180, 7))
            m.add(tube(np.stack([0 * a, y + 0.066 * np.cos(a), 0.79 + 0.075 * np.sin(a)], 1), 0.009, 4), IRON)
    return m


@prop((0.30, 5.0, 0.27), (100, 1500))
def Lawnkerb():
    """5 m of granite kerb round the lawn, along Y; it stands a hand above the grass, which lies at height 0."""
    m = Model("SM_Lawnkerb", 43)
    for i in range(4):
        y, tilt = -1.875 + i * 1.25, m.rng.uniform(-0.006, 0.006)
        m.add(slab(-0.15 + tilt, 0.15 + tilt, y - 0.619, y + 0.619, -0.20, 0.07 + tilt, 0.018), "Granite")
    return m


@prop(None, (150000, 420000), False)
def Rock():
    """Outcrop of mica schist as the ice left it: a long smooth back, blocks broken away in steps at the far end, thin layers that
    stand on edge. The lawn is at height 0. Corner colours: hollows, moss, earth, fresh breaks."""
    rng = np.random.default_rng(42)
    cell, wide, deep = 0.05, 8.2, 5.6
    x, y = np.meshgrid(np.arange(-wide, wide, cell), np.arange(-deep, deep, cell), indexing="ij")
    q = np.stack([x, y, 0 * x], -1).reshape(-1, 3)

    def noise(scale, seed, stretch=(1, 1)):
        return noise3(q * (stretch[0], stretch[1], 1), scale, seed)[:, 0].reshape(x.shape)

    def back(x, y, wave=0.0):
        """The smooth hump: gentle where the ice came from, steep at the other end."""
        u = np.where(x < 1.0, (x - 1.0) / 7.6, (x - 1.0) / 5.6)
        r = np.hypot(u, (y + 0.05 * x) / 4.0 * (1 + 0.12 * np.sin(x * 0.7)))
        return 3.6 * np.clip(1 - r ** 1.7, -1, 1) - 0.45 + wave
    low = 0.55 * noise(0.28, 1) + 0.22 * noise(0.75, 2)
    whale = back(x, y, low) + 0.07 * noise(0.9, 3, (0.22, 1.9)) + 0.035 * noise(1.9, 4, (0.16, 2.1))
    # Joints cut the rock into blocks, and the ice pulled out those at the far end. A block's top follows the layers.
    turn = math.radians(24)
    s, t = x * math.cos(turn) + y * math.sin(turn), -x * math.sin(turn) + y * math.cos(turn)
    si, ti = np.meshgrid(np.arange(-8, 9), np.arange(-9, 10), indexing="ij")
    seeds = np.stack([(si + rng.uniform(-0.32, 0.32, si.shape) + 0.35 * (ti % 2)) * 1.55, (ti + rng.uniform(-0.3, 0.3, ti.shape)) * 1.05], -1).reshape(-1, 2)
    bend = 0.10 * noise(1.3, 5), 0.10 * noise(1.3, 6)
    first, second, own = np.full(x.shape, 9.0), np.full(x.shape, 9.0), np.zeros(x.shape, int)
    for i, (a, b) in enumerate(seeds):
        d = np.maximum(np.abs(s + bend[0] - a) / 0.78, np.abs(t + bend[1] - b) / 0.53)
        near = d < first
        second = np.where(near, first, np.minimum(second, d))
        first, own = np.where(near, d, first), np.where(near, i, own)
    cx, cy = seeds[own, 0] * math.cos(turn) - seeds[own, 1] * math.sin(turn), seeds[own, 0] * math.sin(turn) + seeds[own, 1] * math.cos(turn)
    lost = rng.random(len(seeds))[own]
    drop = np.clip((cx - 0.4) * 0.46 + (lost - 0.5) * 1.3 + 0.10 * np.abs(cy), 0, 2.6) * (cx > -0.6)
    top = np.floor((back(cx, cy) - drop) / 0.46) * 0.46 + 0.34 + 0.15 * (x - cx) - 0.12 * (y - cy) + 0.03 * noise(2.6, 7)
    broken = (cx > -0.6) & (drop > 0.10)
    gap = np.clip((second - first) / 0.10, 0, 1)
    top = top - 0.16 * (1 - gap) ** 2
    high = np.where(broken, np.minimum(whale - 0.03 * (1 - gap), top), whale - 0.10 * (1 - np.clip((second - first) / 0.05, 0, 1)) * np.clip(noise(0.5, 8) * 3 + 0.8, 0, 1))
    # The same rock comes up again here and there in the grass around.
    humps = ((-6.6, 3.7, 1.7, 0.8, 0.5), (5.9, -4.0, 1.5, 0.85, 0.42), (6.9, 2.6, 1.0, 0.6, 0.34), (-4.6, -4.6, 1.1, 0.5, 0.26))
    for a, b, long, thin, h in humps:
        r = np.hypot((x - a) / long, (y - b) / thin)
        high = np.maximum(high, h * (1 - r ** 2.6) + (0.45 * low + 0.10 * noise(1.1, 19)) * (r < 2))
    high = np.maximum(high, -1.0)

    # A closed block of it, made of small even squares, so that steep faces get as much detail as flat ones.
    n, k = x.shape
    v = np.vstack([np.stack([x, y, high], -1).reshape(-1, 3), np.stack([x, y, 0 * x - 1.6], -1).reshape(-1, 3)])
    i, j = np.meshgrid(np.arange(n - 1), np.arange(k - 1), indexing="ij")
    face = np.stack([i * k + j, (i + 1) * k + j, (i + 1) * k + j + 1, i * k + j + 1], -1).reshape(-1, 4)
    rim = np.concatenate([np.arange(n) * k, (n - 1) * k + np.arange(1, k), np.arange(n - 2, -1, -1) * k + k - 1, np.arange(k - 2, 0, -1)])
    wall = np.stack([np.roll(rim, -1), rim, rim + n * k, np.roll(rim, -1) + n * k], -1)
    me = bpy.data.meshes.new("rock")
    me.from_pydata(v.tolist(), [], np.vstack([face, face[:, ::-1] + n * k, wall]).tolist())
    ob = bpy.data.objects.new("rock", me)
    bpy.context.scene.collection.objects.link(ob)
    small = ob.modifiers.new("even", "REMESH")
    small.mode, small.voxel_size = "VOXEL", 0.042
    me = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    me.calc_loop_triangles()
    v = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", v)
    v = v.reshape(-1, 3).astype(float)
    f = np.empty(len(me.loop_triangles) * 3, np.int32)
    me.loop_triangles.foreach_get("vertices", f)
    f = f.reshape(-1, 3)
    bpy.data.objects.remove(ob)

    def normals_of(v):
        g = np.zeros_like(v)
        c = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        for e in range(3):
            np.add.at(g, f[:, e], c)
        return unit(g)

    def blurred(a, times):
        e = np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
        count = np.maximum(np.bincount(e[:, 0], minlength=len(a)), 1).reshape(-1, *[1] * (a.ndim - 1))
        for _ in range(times):
            total = np.zeros_like(a)
            np.add.at(total, e[:, 0], a[e[:, 1]])
            a = (a + total / count) / 2
        return a
    fresh = np.clip((v[:, 0] + 0.4) / 1.6 + 0.4 * noise3(v, 0.6, 13)[:, 0], 0, 1)
    for a, b, long, thin, _ in humps:
        fresh = fresh * smooth(1.2, 1.7, np.hypot((v[:, 0] - a) / long, (v[:, 1] - b) / thin))
    v = v + (blurred(v, 5) - v) * (1 - 0.72 * fresh)[:, None]
    # The layers stand on edge and weather out as ribs, stronger where the rock is broken than where the ice polished it.
    out = unit(blurred(normals_of(v), 6))
    across_ = unit((0.24, 0.60, 0.76))
    depth = v @ across_ + 0.16 * noise3(v, 0.45, 11)[:, 0] + 0.04 * noise3(v, 1.6, 12)[:, 0]

    step = 0.42 - 0.27 * fresh

    def ribs(waves, seed):
        p = depth * waves
        i = np.floor(p)
        w = np.clip((p - i - 1 + step) / step, 0, 1)
        return _hash(i + seed) * (1 - w) + _hash(i + 1 + seed) * w
    edge = np.sqrt(np.clip(1 - (out @ across_) ** 2, 0, 1))
    worn = np.clip(0.55 + 0.75 * noise3(v, 0.35, 20)[:, 0], 0.15, 1.2) * (1 - fresh)
    # Two old joints run across, deep in one place and closed in the next.
    crack = np.min([np.abs(v @ unit(n) - at + 0.45 * noise3(v, 0.45, 21)[:, i] + 0.10 * noise3(v, 1.9, 22)[:, i]) for i, (n, at) in enumerate((((0.9, -0.42, 0.1), -3.7), ((0.72, 0.66, 0.2), -0.6)))], axis=0)
    crack = 0.075 * np.exp(-(crack / 0.045) ** 2) * smooth(-0.25, 0.45, noise3(v, 0.7, 23)[:, 0]) * (1 - 0.6 * fresh)
    v = v + out * ((0.085 * worn + 0.25 * fresh) * edge * ribs(2.7, 3) + (0.040 * worn + 0.12 * fresh) * edge * ribs(7.9, 5) + 0.022 * edge * ribs(19, 9)
                   + (0.05 - 0.02 * fresh) * noise3(v, 1.1, 14)[:, 0] + 0.012 * noise3(v, 4.2, 15)[:, 0] - crack)[:, None]
    out = normals_of(v)
    hollow = np.clip(((blurred(v, 14) - v) * out).sum(1) / 0.05, -1, 1)
    wet = np.clip(1.1 - v[:, 2] / 0.9, 0, 1)
    moss = np.clip(0.55 * hollow + 0.55 * noise3(v, 0.5, 16)[:, 0] + 0.35 * noise3(v, 2.2, 17)[:, 0] + 0.55 * wet + 0.35 * (out[:, 2] - 0.6) - 0.22, 0, 1)
    earth = np.clip(1.15 - v[:, 2] / 0.22 + 0.5 * noise3(v, 1.5, 18)[:, 0], 0, 1) + np.clip(hollow - 0.25, 0, 1) * (out[:, 2] > 0.5)
    colour = np.stack([0.5 + 0.5 * hollow, moss, np.clip(earth, 0, 1), fresh], 1)
    keep = (v[f][:, :, 2] > -0.75).any(1)
    f = f[keep]
    # Texture from three sides, square to the layers wherever the face allows it. Metres; one repeat is 3 m.
    along = unit(np.cross(across_, (0, 0, 1)))
    down = np.cross(across_, along)
    c = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    side = np.argmax(np.abs(np.stack([unit(c) @ along, unit(c) @ down, unit(c) @ across_ * 0.72], 1)), 1)
    m = Mesh("SM_Rock")
    for one, (a, b) in enumerate(((down, across_), (along, across_), (along, down))):
        mine = f[side == one]
        used, back_ = np.unique(mine, return_inverse=True)
        m.add(v[used], back_.reshape(-1, 3), np.stack([v[used] @ a, v[used] @ b], 1) / 3, out[used], colour[used], "Schist")
    # Uncut grass where it comes out of the lawn, and leaves in the corners.
    rim = v[(np.abs(v[:, 2]) < 0.03) & (out[:, 2] > -0.2)]
    rim = rim[rng.permutation(len(rim))[:520]] * (1, 1, 0)
    tufts(m, "Leaf_Grass", rim + rng.normal(0, 0.10, rim.shape) * (1, 1, 0), rng.uniform(0.08, 0.30, len(rim)), rng)
    nook = v[(hollow > 0.2) & (out[:, 2] > 0.75) & (v[:, 2] > 0.02)]
    fallen(m, "Leaf_Fallen", "elm", nook[rng.permutation(len(nook))[:170]], 0.11, rng)
    return m


def _hash(i):
    return np.modf(np.abs(np.sin(np.asarray(i) * 12.9898) * 43758.5453))[0] - 0.5


# ================================================================================================ trees
def trunk_line(top, wander, seed):
    z = np.arange(-0.2, top, 0.2)
    w = noise3(np.stack([0 * z, 0 * z, z], 1), 0.4, seed)
    return np.stack([wander * (w[:, 0] - w[1, 0]), wander * (w[:, 1] - w[1, 1]), z], 1)


def ring_of_lobes(rng, count, middle, out, up, radius, low=-0.55, high=0.6, squash=0.95):
    """Lobes of leaves round the middle of a crown, each at another height."""
    lobes = []
    for i in range(count):
        a, h, r = i * 2.4 + rng.uniform(-0.4, 0.4), rng.uniform(low, high), rng.uniform(*radius)
        k = math.sqrt(1 - h * h) * out
        lobes.append((k * math.cos(a), k * math.sin(a), middle + h * up, r, r, r * squash))
    return lobes


def plane(name, seed, limbs, out, up, middle, lean):
    """Street plane tree, 11 m: rising limbs that each carry leaves of their own, big lobed leaves, bark that peels in pale plates."""
    rng = np.random.default_rng(seed)
    lobes = ring_of_lobes(rng, limbs, middle, out, up, (0.95, 1.7), -0.8, 0.8, 0.85)
    crown = Crown(lobes + [(0.2, -0.1, middle - 0.3, 1.6, 1.6, 2.4), (0.6 * lean, 0.4 * lean, middle + 2.8, 1.4, 1.4, 1.5)], seed, 0.6, 1.2)
    wood = Wood(trunk_line(4.6, 0.10 + 0.12 * lean, seed))
    wood.grow(spread_out(rng, crown.points(rng, 0.6, 1.5), 17, 1.7), 0.22, 0.45, 15, 1.2, 0.10, 0.75, 0.6)
    wood.grow(crown.fill(rng, 0.85, 0.2, 9), 0.15, 0.3, 15, 0.9, 0.05, 0.15)
    wood.grow(crown.fill(rng, 0.36, -0.05, 1.2), 0.11, 0.2, 15, 0.9, 0.05, 0.05, 1.5, 1.5)
    wood.ease().thicken(0.0035, 0.19, 11).sag(0.12, 0.03).kill(rng, 6, 0.006, 0.016, 6.5)
    m = Mesh(name)
    shade = foliage(m, "Leaf_Plane", "Bark_Plane", "plane", wood, rng, (0, 0, middle - 0.8), 0.120, 0.074, 0.006, 0.04, 0.55, 0.72, 0.7, 0.10)
    bark(m, "Bark_Plane", wood, rng, shade)
    return m


@prop(None, (150000, 480000), False)
def Tree_1():
    return plane("SM_Tree_1", 51, 13, 2.75, 3.2, 6.9, 1.0)


@prop(None, (150000, 480000), False)
def Tree_5():
    """A second plane tree, broader and lower, that stands in for every other one of the first."""
    return plane("SM_Tree_5", 58, 12, 3.2, 2.6, 6.5, -1.4)


@prop(None, (150000, 520000), False)
def Tree_2():
    """Honey locust turning yellow, 9 m: open, in loose layers, feathery leaves that hang."""
    rng = np.random.default_rng(62)
    lobes = ring_of_lobes(rng, 11, 6.1, 2.0, 2.3, (0.9, 1.45), -0.7, 0.85, 0.55)
    crown = Crown(lobes + [(0.2, 0, 7.6, 1.3, 1.3, 0.9)], 62, 0.5)
    wood = Wood(trunk_line(3.8, 0.12, 62))
    wood.grow(spread_out(rng, crown.points(rng, 0.45, 1.2), 14, 1.5), 0.2, 0.4, 11, 1.1, 0.02, 0.6, 0.6)
    wood.grow(crown.fill(rng, 0.72, 0.15, 9), 0.14, 0.26, 11, 0.8, 0.02, 0.0)
    wood.grow(crown.fill(rng, 0.36, -0.05, 9), 0.10, 0.2, 11, 0.8, 0.0, 0.0, 1.3, 1.5)
    wood.ease().thicken(0.003, 0.14, 8).sag(0.16, 0.025).kill(rng, 5, 0.005, 0.014, 6.0)
    m = Mesh("SM_Tree_2")
    shade = foliage(m, "Leaf_Locust", "Bark_Elm", "locust", wood, rng, (0, 0, 4.6), 0.205, 0.066, 0.006, 0.01, 0.75, 0.55, 0.45, 0.60)
    bark(m, "Bark_Elm", wood, rng, shade)
    return m


@prop(None, (250000, 620000), False)
def Tree_3():
    """Broad old park elm, 15 m: the trunk forks low into limbs that rise like a fountain, twigs hang at the outside."""
    rng = np.random.default_rng(73)
    lobes = ring_of_lobes(rng, 13, 8.9, 3.9, 4.3, (1.5, 2.4), -0.62, 0.62, 0.85)
    crown = Crown(lobes + [(0.8, 0.4, 11.4, 3.2, 3.2, 3.0), (0.5, -0.6, 8.6, 3.2, 3.2, 3.0)], 73, 0.8).bite(rng, 7, 0.9, 1.5)
    wood = Wood(trunk_line(4.2, 0.12, 73))
    wood.grow(spread_out(rng, crown.points(rng, 1.0, 2.6), 24, 2.4), 0.28, 0.6, 15, 1.5, 0.08, 0.95, 0.5)
    wood.grow(crown.fill(rng, 1.15, 0.3, 9), 0.2, 0.42, 15, 1.0, 0.04, 0.2)
    wood.grow(crown.fill(rng, 0.42, -0.05, 1.3), 0.13, 0.24, 15, 0.9, 0.0, 0.05, 1.5, 1.8)
    wood.ease().thicken(0.0032, 0.40, 9).sag(0.20, 0.03).kill(rng, 9, 0.008, 0.03, 9.0)
    m = Mesh("SM_Tree_3")
    shade = foliage(m, "Leaf_Elm", "Bark_Elm", "elm", wood, rng, (0, 0, 7.2), 0.15, 0.046, 0.006, 0.012, 0.35, 0.8, 0.95, 0.12)
    bark(m, "Bark_Elm", wood, rng, shade, lambda t, h: 0.05 * np.sin(9 * t + 1.7 * h) * np.exp(-h / 3.0))
    return m


def pear(name, seed, wide, tall):
    """Narrow young pear, 8 m: many steep limbs, glossy round leaves in tufts."""
    rng = np.random.default_rng(seed)
    crown = Crown([(0, 0, 4.6, wide, wide, 2.1), (0.1, 0, tall - 1.6, 0.7 * wide, 0.7 * wide, 1.7)] + ring_of_lobes(rng, 9, 4.7, 0.85 * wide, 1.9, (0.5, 0.95)), seed, 0.38, 1.5)
    wood = Wood(trunk_line(4.4, 0.06, seed))
    wood.grow(spread_out(rng, crown.points(rng, 0.35, 0.9), 18, 0.95), 0.18, 0.35, 10, 1.2, 0.18, 1.5, 0.6)
    wood.grow(crown.fill(rng, 0.52, 0.12, 9), 0.12, 0.2, 10, 0.9, 0.12, 0.4)
    wood.grow(crown.fill(rng, 0.25, -0.05, 9), 0.09, 0.14, 10, 0.9, 0.10, 0.1, 1.5, 1.1)
    wood.ease().thicken(0.003, 0.10, 8).sag(0.05, 0.02).kill(rng, 3, 0.005, 0.01, 4.5)
    m = Mesh(name)
    shade = foliage(m, "Leaf_Pear", "Bark_Elm", "pear", wood, rng, (0, 0, 4.4), 0.095, 0.045, 0.0055, 0.03, 0.25, 0.35, 0.15, 0.06)
    bark(m, "Bark_Elm", wood, rng, shade)
    return m


@prop(None, (90000, 300000), False)
def Tree_4():
    return pear("SM_Tree_4", 84, 1.25, 7.8)


@prop(None, (90000, 300000), False)
def Tree_6():
    """A second pear, wider and shorter."""
    return pear("SM_Tree_6", 86, 1.6, 7.0)


def bed(name, seed, kind, size, count, wide):
    """What lies under a tree in the park: earth where the grass gave up, a few tufts at the trunk, fallen leaves. The rim dips under the
    lawn, and its corner colours say "lawn" there, so that nobody sees where it ends. The lawn is at height 0."""
    rng = np.random.default_rng(seed)
    n, k = 72, 26
    t, r = np.meshgrid(2 * math.pi * np.arange(n) / n, np.linspace(0.02, 1, k), indexing="ij")
    round_ = np.stack([np.cos(t), np.sin(t), 0 * t], -1)
    reach = wide * (1 + 0.20 * noise3(round_.reshape(-1, 3), 1.1, seed)[:, 0].reshape(t.shape))
    v = (round_ * (r * reach)[..., None]).reshape(-1, 3)
    share = r.ravel()
    v[:, 2] = 0.085 * (1 - share ** 1.6) - 0.025 + 0.022 * noise3(v, 0.9, seed)[:, 0] * (1 - share ** 3) + 0.012 * noise3(v, 3.5, seed)[:, 1] * (1 - share ** 3)
    i, j = np.meshgrid(np.arange(n), np.arange(k - 1), indexing="ij")
    a, b = i * k + j, (i + 1) % n * k + j
    f = np.concatenate([np.stack([a, b + 1, a + 1], -1).reshape(-1, 3), np.stack([a, b, b + 1], -1).reshape(-1, 3)])
    turn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])[:, 2] < 0
    f[turn] = f[turn][:, ::-1]
    normal = np.zeros_like(v)
    for e in range(3):
        np.add.at(normal, f[:, e], np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]))
    rough = 0.24 * noise3(v, 0.7, seed + 1)[:, 0] + 0.12 * noise3(v, 2.2, seed + 1)[:, 1]
    bare = smooth(0.46, 0.14, share + 0.6 * rough)
    colour = np.stack([1 - bare, 1 - 0.85 * smooth(0.76, 0.05, share + rough) ** 1.3, 0 * bare, 0 * bare + 1], 1)
    m = Mesh(name)
    m.add(v, f, v[:, :2] / 4, unit(normal), colour, "Lawn")

    def ground(p):
        near = np.hypot(p[:, 0], p[:, 1]) / wide
        return np.c_[p[:, :2], 0.085 * (1 - np.clip(near, 0, 1) ** 1.6) - 0.02]
    a, d = rng.uniform(0, 2 * math.pi, count), wide * 1.1 * rng.random(count) ** 0.9
    fallen(m, "Leaf_Fallen", kind, ground(np.stack([d * np.cos(a), d * np.sin(a)], 1)), size, rng)
    a, d = rng.uniform(0, 2 * math.pi, 34), np.where(rng.random(34) < 0.6, rng.uniform(0.25, 0.55, 34), rng.uniform(0.3, 0.9, 34) * wide)
    tufts(m, "Leaf_Grass", ground(np.stack([d * np.cos(a), d * np.sin(a)], 1)), rng.uniform(0.10, 0.24, 34), rng)
    return m


@prop(None, (3000, 60000), False)
def Treebed_1():
    return bed("SM_Treebed_1", 151, "plane", 0.14, 260, 4.0)


@prop(None, (3000, 60000), False)
def Treebed_2():
    return bed("SM_Treebed_2", 162, "elm", 0.07, 280, 3.6)


@prop(None, (3000, 60000), False)
def Treebed_3():
    return bed("SM_Treebed_3", 173, "elm", 0.12, 460, 5.6)


@prop(None, (3000, 60000), False)
def Treebed_4():
    return bed("SM_Treebed_4", 184, "pear", 0.08, 170, 2.4)


@prop(None, (2000, 20000), False)
def Treepit():
    """Where a street tree stands: a bed of earth in the sidewalk, longer along X, edged with old granite setts. The sidewalk is at height 0."""
    rng = np.random.default_rng(191)
    m = Mesh("SM_Treepit")
    long, wide = 0.92, 0.62
    x, y = np.meshgrid(np.linspace(-long, long, 24), np.linspace(-wide, wide, 17), indexing="ij")
    v = np.stack([x, y, 0 * x], -1).reshape(-1, 3)
    near = np.exp(-(np.hypot(v[:, 0], v[:, 1]) / 0.42) ** 2)
    v[:, 2] = 0.015 + 0.07 * near + 0.016 * noise3(v, 3.0, 191)[:, 0] + 0.008 * noise3(v, 9.0, 192)[:, 0]
    i, j = np.meshgrid(np.arange(23), np.arange(16), indexing="ij")
    a = (i * 17 + j).ravel()
    f = np.vstack([np.stack([a, a + 17, a + 18], 1), np.stack([a, a + 18, a + 1], 1)])
    normal = np.zeros_like(v)
    for e in range(3):
        np.add.at(normal, f[:, e], np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]))
    m.add(v, f, v[:, :2] / 4, unit(normal), np.tile((0.0, 0.45, 0, 1), (len(v), 1)), "Lawn")
    for side in (-1, 1):
        for run, across_, turned_ in ((long + 0.12, side * (wide + 0.055), False), (wide, side * (long + 0.055), True)):
            at = -run
            while at < run - 0.05:
                step = min(rng.uniform(0.17, 0.26), run - at)
                size, middle = np.array([step - 0.012, 0.115, 0.16]), np.array([at + step / 2, across_ + rng.normal(0, 0.005), rng.uniform(-0.024, -0.008)])
                stone = box(size[[1, 0, 2]] if turned_ else size, (0, 0, 0), 0.014).turn(rot(*rng.normal(0, 1.6, 3)))
                m.hard(stone.move(*(middle[[1, 0, 2]] if turned_ else middle)), "Granite")
                at += step
    at = rng.uniform((-long, -wide, 0), (long, wide, 0), (46, 3))
    fallen(m, "Leaf_Fallen", "elm", at + UP * 0.03, 0.09, rng)
    at = rng.uniform((-long, -wide, 0), (long, wide, 0), (60, 3))
    tufts(m, "Leaf_Grass", at[np.maximum(np.abs(at[:, 0]) / long, np.abs(at[:, 1]) / wide) > 0.72] + UP * 0.02, 0.13, rng)
    return m


def strip(name, seed):
    """5 m of uncut grass on both sides of a fence, with leaves that the wind left there."""
    rng = np.random.default_rng(seed)
    y = rng.uniform(-2.5, 2.5, 150)
    thick = 0.5 + 0.5 * noise3(np.stack([y, 0 * y, 0 * y], 1), 0.8, seed)[:, 0]
    y = y[rng.random(150) < 0.25 + 1.1 * thick]
    at = np.stack([rng.normal(0, 0.11, len(y)), y, 0 * y], 1)
    m = Mesh(name)
    tufts(m, "Leaf_Grass", at, rng.uniform(0.10, 0.34, len(y)) * (0.7 + 0.5 * thick[:len(y)]), rng)
    n = 60
    fallen(m, "Leaf_Fallen", "elm", np.stack([rng.normal(0, 0.22, n), rng.uniform(-2.5, 2.5, n), 0 * y[0] + np.zeros(n)], 1), 0.11, rng)
    fallen(m, "Leaf_Fallen", "plane", np.stack([rng.normal(0, 0.22, 24), rng.uniform(-2.5, 2.5, 24), np.zeros(24)], 1), 0.15, rng)
    return m


@prop(None, (2000, 40000), False)
def Tufts_1():
    return strip("SM_Tufts_1", 201)


@prop(None, (2000, 40000), False)
def Tufts_2():
    return strip("SM_Tufts_2", 202)


def shrub(name, seed, high, wide, leaf, size, yellow):
    """Many thin stems from one foot in uneven clumps, one side higher than the other, with long shoots that nobody has cut."""
    rng = np.random.default_rng(seed)
    lobes = ring_of_lobes(rng, 7, high * 0.44, wide * 0.38, high * 0.34, (wide * 0.12, wide * 0.25), -0.8, 1.0)
    crown = Crown(lobes + [(wide * 0.10, wide * 0.05, high * 0.48, wide * 0.21, wide * 0.21, high * 0.36)], seed, 0.20, 2.2)
    wood = Wood(np.array([(0, 0, -0.10), (0.01, 0, 0.0), (0, 0.01, 0.06)]))
    wood.grow(spread_out(rng, crown.points(rng, 0.02, 0.35), 16, 0.40), 0.11, 0.17, 1, 1.0, 0.1, 0.9)
    wood.grow(crown.fill(rng, 0.19, -0.02, 9), 0.09, 0.10, 1, 0.9, 0.12, 0.3)
    tips = rng.permutation(np.flatnonzero(wood.p[:, 2] > high * 0.55))[:22]
    wood.grow(wood.p[tips] + rng.normal(0, 0.12, (len(tips), 3)) + UP * rng.uniform(0.15, 0.45, (len(tips), 1)), 0.07, 0.05, 1, 1.2, 0.3)
    wood.ease().thicken(0.0025, 0.04, 1).sag(0.10, 0.012)
    m = Mesh(name)
    shade = foliage(m, leaf, "Bark_Shrub", "pear", wood, rng, (0, 0, high * 0.35), size, size * 0.60, 0.007, 0.012, 0.35, 0.8, 0.7, yellow)
    bark(m, "Bark_Shrub", wood, rng, shade)
    return m


@prop(None, (15000, 110000), False)
def Shrub_1():
    """Privet, 1.5 m."""
    return shrub("SM_Shrub_1", 311, 1.5, 2.1, "Leaf_Privet", 0.088, 0.10)


@prop(None, (15000, 110000), False)
def Shrub_2():
    """Spindle bush in its red autumn dress, 1.2 m."""
    return shrub("SM_Shrub_2", 322, 1.2, 1.8, "Leaf_Spindle", 0.080, 0.35)


# ================================================================================================ running
def make(names):
    bpy.context.scene.unit_settings.scale_length = 0.01
    for name in names:
        t = time.time()
        m = PROPS[name][0]()
        path, tris = m.export(OUT)
        print("[props %6.1fs] %-13s %6d triangles, %4d shells, %d open, %2d slots, %.1f MB, %.1f s" % (
            time.time() - T0, name, tris, m.shells, m.open, len(m.slots), os.path.getsize(path) / 1e6, time.time() - t), flush=True)


def check(names):
    """Imports the files as they are on disk and measures them."""
    print("\n%-20s %7s  %-26s %7s %5s %5s  %s" % ("file", "tris", "size, m", "low", "open", "MB", "slots"))
    bad = 0
    for name in names:
        _, size, tris, centred = PROPS[name]
        path = os.path.join(OUT, "SM_%s.fbx" % name)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.fbx(filepath=path)
        obs = list(bpy.data.objects)
        ob, me = obs[0], obs[0].data
        v = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", v)
        M = np.array(ob.matrix_world)
        v = v.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
        q = np.array([p.vertices[:] for p in me.polygons]) if all(len(p.vertices) == 3 for p in me.polygons) else np.zeros((0, 3), int)
        e = np.concatenate([q[:, [0, 1]], q[:, [1, 2]], q[:, [2, 0]]]).astype(np.int64)
        k = len(v)
        fwd, back = np.sort(e[:, 0] * k + e[:, 1]), np.sort(e[:, 1] * k + e[:, 0])
        loose = 0 if (fwd == back).all() else int((~np.isin(fwd, back)).sum())
        p = v[q]
        vol = np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])).sum() / 6
        ext, low, mid = np.ptp(v, axis=0), v[:, 2].min(), (v.max(0) + v.min(0)) / 2
        slots = [s.name for s in me.materials]
        notes = []
        leafy = any(s.startswith("Leaf_") for s in slots)         # a leaf has no inside
        if len(obs) != 1 or not len(q):
            notes.append("NOT ONE TRIANGULATED OBJECT")
        if vol <= 0 and not leafy or loose and not leafy:
            notes.append("NOT CLOSED OR TURNED INSIDE OUT")
        if len(slots) > 10 or len(set(p.material_index for p in me.polygons)) != len(slots):
            notes.append("SLOTS")
        if len(me.uv_layers) != 1 or not np.isfinite(v).all():
            notes.append("UV")
        if size and (np.abs(ext - size) > np.maximum(0.12 * np.array(size), 0.12)).any():
            notes.append("SIZE, expected %s" % (size,))
        if tris and not tris[0] <= len(q) <= tris[1]:
            notes.append("TRIANGLES, expected %s" % (tris,))
        if centred and (np.abs(mid[:2]) > 0.06 * ext.max() + 0.1).any():
            notes.append("OFF CENTRE %.2f %.2f" % tuple(mid[:2]))
        bad += bool(notes)
        print("%-20s %7d  %7.2f x%7.2f x%7.2f %7.2f %5d %5.1f  %s %s" % (
            "SM_" + name, len(q), *ext, low, loose, os.path.getsize(path) / 1e6, " ".join(slots), " ".join("<-- " + s for s in notes)))
    print("%d files, %d with remarks" % (len(names), bad), flush=True)


def main():
    names = [n for n in PROPS]
    if "--only" in ARGS:
        names = ARGS[ARGS.index("--only") + 1].split(",")
    os.makedirs(OUT, exist_ok=True)
    if "--worker" in ARGS:
        make(names)
        return
    if "--check" not in ARGS:
        jobs = min(int(ARGS[ARGS.index("--jobs") + 1]) if "--jobs" in ARGS else 4, 4, len(names))
        # The heavy ones first, each to the emptiest worker.
        load, share = [0] * jobs, [[] for _ in range(jobs)]
        for n in sorted(names, key=lambda n: -(PROPS[n][2] or (0, 5000))[1]):
            i = load.index(min(load))
            load[i] += (PROPS[n][2] or (0, 5000))[1] + 3000
            share[i].append(n)
        run = [subprocess.Popen([bpy.app.binary_path, "-b", "--factory-startup", "--python-exit-code", "1", "-P", os.path.abspath(__file__), "--",
                                 "--worker", "--only", ",".join(s)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for s in share]
        fail = 0
        for p in run:
            out = p.communicate()[0]
            lines = out.splitlines()
            print("\n".join(lines if p.returncode else [q for q in lines if q.startswith("[props")]))
            fail += p.returncode != 0
        if fail:
            sys.exit("%d worker(s) failed" % fail)
    check(names)
    print("done in %.0f s" % (time.time() - T0))


if __name__ == "__main__":
    main()
