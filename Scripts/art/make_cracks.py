"""Paints broken asphalt for the street, seen from above, and makes the slabs that stand up in it: python Scripts/art/make_cracks.py

    python make_cracks.py --preview DIR     also shows each one in low sun, as a player sees it: 80 m away and 20 m up

T_Crack_<n>_Color.png (alpha is how much of the street it hides), _Normal.png and _ORM.png are for blows, T_Step_<n>_... for
the feet of a giant. The picture is square, the blow fell in its middle, and it fades out before its edge. All lengths here are
shares of half its width, so a blow of any size can use it.

SM_Crack_<n>.obj are the plates of T_Crack_<n> that were forced up, and rubble. Its X is right in the picture and its Y down, and
half the picture is a metre. T_Slab_Color.png and T_Slab_Normal.png are what a broken edge shows, from the street down.
"""
import argparse
from pathlib import Path
import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parents[2] / "Art" / "Generated"
SIZE = 2048
SMALL = 512             # where the plates between the cracks are told apart
# Seed, and how coarse everything is. A footprint is small: with the cracks of a crater nothing of it would be left at 80 m.
PICTURES = {"Crack_1": (11, 1.0), "Crack_2": (23, 1.0), "Crack_3": (38, 1.0), "Crack_4": (47, 1.0), "Step_1": (5, 3.0), "Step_2": (8, 3.0)}
UNIT = SIZE / 2         # pixels

# Linear light. The street itself is about 0.12.
DEEP = np.array([0.008, 0.0075, 0.007])
PLATE = np.array([0.105, 0.100, 0.097])
CRUSHED = np.array([0.270, 0.252, 0.228])
EARTH = np.array([0.055, 0.047, 0.038])


def ramp(x, a, b):
    """0 at a, 1 at b, smooth between. a > b turns it round."""
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def noise(rng, size, start, octaves, gain=0.55):
    """Smooth noise around 0, mostly within -1 to 1."""
    total, weight, power = np.zeros((size, size), np.float32), 1.0, 0.0
    for octave in range(octaves):
        cells = start * 2 ** octave
        if cells > size:
            break
        grid = Image.fromarray(rng.standard_normal((cells + 3, cells + 3)).astype(np.float32))
        total += weight * np.asarray(grid.resize((size, size), Image.BICUBIC))
        power += weight ** 2
        weight *= gain
    return total / np.sqrt(power) * 0.62


# ---- where the street breaks

def walk(rng, start, way, length, width, kink=0.32, grain=1.0):
    """One crack: straight pieces with a kink between them, that keeps its way as a whole and runs out to nothing."""
    points, widths, gone, heading = [np.array(start, float)], [width], 0.0, way
    while gone < length:
        step = rng.uniform(0.018, 0.055) * grain
        heading = way + (heading - way) * 0.45 + rng.normal(0, kink)
        points.append(points[-1] + step * np.array([np.cos(heading), np.sin(heading)]))
        gone += step
        widths.append(width * max(0.0, 1 - gone / length) ** 0.75 * rng.uniform(0.7, 1.25))
    widths[-1] = 0.0
    return points, widths


def network(rng, grain):
    """All cracks as (points, widths): long ones outwards, forks, and rungs between them that cut the street into plates."""
    count = rng.integers(9, 12) if grain == 1 else rng.integers(7, 9)
    turn = rng.uniform(0, 2 * np.pi)
    ways = turn + (np.arange(count) + rng.uniform(-0.28, 0.28, count)) / count * 2 * np.pi
    spokes, all_of_it = [], []
    for i, way in enumerate(ways):
        length = rng.uniform(0.72, 0.93) if i % 2 else rng.uniform(0.45, 0.72)
        spoke = walk(rng, 0.05 * np.array([np.cos(way), np.sin(way)]), way, length - 0.05, rng.uniform(0.017, 0.030) * grain, grain=grain ** 0.6)
        spokes.append(spoke)
        all_of_it.append(spoke)
        # Forks further out
        for _ in range(rng.integers(2, 5) if grain == 1 else rng.integers(0, 3)):
            at = rng.integers(min(3, len(spoke[0]) - 2), max(4, len(spoke[0]) - 2))
            side = rng.choice((-1, 1)) * rng.uniform(0.45, 1.0)
            all_of_it.append(walk(rng, spoke[0][at], way + side, rng.uniform(0.08, 0.30) * grain ** 0.4, spoke[1][at] * 0.6, grain=grain ** 0.6))
    for i, spoke in enumerate(spokes):
        beside = spokes[(i + 1) % count]
        reach = max(np.linalg.norm(spoke[0][-1]), np.linalg.norm(beside[0][-1])) * 0.85
        far = rng.uniform(0.09, 0.14) * grain
        while far < reach * 0.92:
            here, there = (min(range(len(s[0])), key=lambda k: abs(np.linalg.norm(s[0][k]) - r)) for s, r in ((spoke, far), (beside, far * rng.uniform(0.85, 1.18))))
            a, b = spoke[0][here], beside[0][there]
            pieces = max(2, int(np.linalg.norm(b - a) / 0.05))
            bow = rng.uniform(-0.06, 0.14) * np.linalg.norm(b - a)
            across = np.array([a[1] - b[1], b[0] - a[0]]) / max(np.linalg.norm(b - a), 1e-6)
            across *= np.sign(across @ (a + b)) or 1.0
            points = [a + (b - a) * t + across * (bow * 4 * t * (1 - t) + rng.normal(0, 0.016 * grain ** 0.5) * (0 < t < 1)) for t in np.linspace(0, 1, pieces + 1)]
            wide = min(spoke[1][here], beside[1][there]) * rng.uniform(0.35, 0.8) + 0.0012 * grain
            widths = [wide * rng.uniform(0.6, 1.2) for _ in points]
            if rng.random() < 0.22:
                # Not every one makes it to the other side.
                points, widths = points[:len(points) // 2 + 1], widths[:len(points) // 2] + [0.0]
            all_of_it.append((points, widths))
            far *= rng.uniform(1.24, 1.52) if grain == 1 else rng.uniform(1.45, 1.9)
    # The middle is broken small.
    for _ in range(46 if grain == 1 else 9):
        far, angle = 0.27 * rng.random() ** 0.7, rng.uniform(0, 2 * np.pi)
        all_of_it.append(walk(rng, far * np.array([np.cos(angle), np.sin(angle)]), rng.uniform(0, 2 * np.pi), rng.uniform(0.05, 0.16) * grain ** 0.7, rng.uniform(0.003, 0.009) * grain, 0.5, grain ** 0.6))
    return all_of_it


def gap_to_cracks(cracks, x, y, margin):
    """Distance to the nearest crack's edge, below 0 inside it, and how wide that crack is."""
    gap, wide = np.full(x.shape, margin, np.float32), np.zeros(x.shape, np.float32)
    for points, widths in cracks:
        for a, b, wa, wb in zip(points[:-1], points[1:], widths[:-1], widths[1:]):
            low = np.clip(((np.minimum(a, b) - margin - 0.03 + 1) * UNIT).astype(int), 0, SIZE)
            high = np.clip(((np.maximum(a, b) + margin + 0.03 + 1) * UNIT).astype(int), 0, SIZE)
            at = np.s_[low[1]:high[1], low[0]:high[0]]
            px, py = x[at] - a[0], y[at] - a[1]
            ab = b - a
            t = np.clip((px * ab[0] + py * ab[1]) / max(ab @ ab, 1e-9), 0, 1)
            width = (wa + (wb - wa) * t) * 0.5
            d = np.hypot(px - t * ab[0], py - t * ab[1]) - width
            nearer = d < gap[at]
            gap[at] = np.where(nearer, d, gap[at])
            wide[at] = np.where(nearer, width, wide[at])
    return gap, wide


def plates(open_street):
    """Numbers every piece of street that cracks cut off from the rest, and gives each pixel of a crack to a neighbour."""
    names = np.where(open_street, np.arange(open_street.size).reshape(open_street.shape) + 1, 0)

    def spread(a):
        out = a.copy()
        for shift, axis in ((1, 0), (-1, 0), (1, 1), (-1, 1)):
            out = np.maximum(out, np.roll(a, shift, axis))
        return out
    while True:
        wider = np.where(open_street, spread(names), 0)
        if (wider == names).all():
            break
        names = wider
    while (names == 0).any():
        names = np.where(names == 0, spread(names), names)
    return np.unique(names, return_inverse=True)[1].reshape(names.shape)


def lumps(rng, x, y, size, there):
    """Broken pieces of about one size lying side by side. there(x, y) says how likely one lies at a place; each is whole or not there.
    Returns how high the surface is, how far a pixel is from the piece's rim, and a random number for each piece."""
    cells = int(np.ceil(2.4 / size))
    seeds = rng.random((cells, cells, 6)).astype(np.float32)
    gx, gy = (x + 1.2) / size, (y + 1.2) / size
    ix, iy = np.floor(gx).astype(int), np.floor(gy).astype(int)
    near, second = np.full(x.shape, 9.0, np.float32), np.full(x.shape, 9.0, np.float32)
    who = np.zeros(x.shape + (2,), np.int32)
    for oy in (-1, 0, 1):
        for ox in (-1, 0, 1):
            cx, cy = np.clip(ix + ox, 0, cells - 1), np.clip(iy + oy, 0, cells - 1)
            one = seeds[cy, cx]
            d = np.hypot(gx - cx - 0.08 - 0.84 * one[..., 0], (gy - cy - 0.08 - 0.84 * one[..., 1]))
            closer = d < near
            second = np.where(closer, near, np.minimum(second, d))
            near = np.where(closer, d, near)
            who[closer] = np.dstack([cy, cx])[closer]
    one = seeds[who[..., 0], who[..., 1]]
    middle_x, middle_y = (who[..., 1] + 0.08 + 0.84 * one[..., 0]) * size - 1.2, (who[..., 0] + 0.08 + 0.84 * one[..., 1]) * size - 1.2
    lies = one[..., 2] < there(middle_x, middle_y)
    rim = np.where(lies, (second - near) * size, 0.0)
    # Flat faces that lean every way
    high = size * (0.18 + 0.30 * one[..., 3]) + (x - middle_x) * (one[..., 4] - 0.5) * 1.1 + (y - middle_y) * (one[..., 5] - 0.5) * 1.1
    return np.where(lies, high, 0.0), rim, one[..., 3], lies


# ---- what stands up

def slabs(rng, name):
    """Plates round the middle that were forced up, the inner side more than the outer one. Each is its corners, with their heights."""
    line = (np.arange(SMALL, dtype=np.float32) + 0.5) / SMALL * 2 - 1
    x, y = np.meshgrid(line, line)
    far = np.hypot(x, y)
    # Big plates break into more than one.
    seeds = []
    for k in rng.permutation(np.flatnonzero((far > 0.13) & (far < 0.50))):
        at = np.array([x.flat[k], y.flat[k]])
        if all(np.hypot(*(at - s[0])) > 0.085 + 0.17 * max(0, np.hypot(*at) - 0.13) for s in seeds):
            seeds.append((at, name.flat[k]))
    # The street that is still whole is a plate as well, and has no end.
    nearest, whose = np.full(x.shape, 0.14, np.float32), np.full(x.shape, -1)
    for i, (at, plate) in enumerate(seeds):
        d = np.where(name == plate, np.hypot(x - at[0], y - at[1]), 9.0)
        whose = np.where(d < nearest, i, whose)
        nearest = np.minimum(nearest, d)
    made = []
    for i in range(len(seeds)):
        there = whose == i
        middle = np.array([x[there].mean(), y[there].mean()])
        reach = []
        for angle in (np.arange(17) + rng.uniform(-0.3, 0.3, 17)) / 17 * 2 * np.pi:
            way = np.array([np.cos(angle), np.sin(angle)])
            r = np.arange(0.0, 0.15, 0.002)
            px, py = (((middle[:, None] + way[:, None] * r) + 1) * SMALL / 2).astype(int)
            outside = ~there[np.clip(py, 0, SMALL - 1), np.clip(px, 0, SMALL - 1)]
            reach.append((r[np.argmax(outside)] if outside.any() else r[-1]) * 0.98 * way)
        corners = middle + np.array(reach)
        if np.hypot(*np.array(reach).T).mean() < 0.024:
            continue
        out = np.hypot(*middle)
        close = ramp(out, 0.40, 0.17)
        if rng.random() > 0.30 + 0.70 * close:
            continue
        way = middle / out
        lean = np.tan(np.radians(rng.uniform(4, 9) + close * rng.uniform(12, 30)))
        roll = np.tan(np.radians(rng.normal(0, 3 + 6 * close)))
        high = ((corners @ way).max() - corners @ way) * lean + (corners - middle) @ np.array([-way[1], way[0]]) * roll
        high += 0.004 - high.min() - np.abs(rng.normal(0, 0.0015, len(high)))
        made.append((corners, high * min(1.0, 0.085 / high.max())))
    return made


def stand_up(rng, name, path):
    """Writes the slabs, with the walls where they broke, and loose rubble between them."""
    out = {"Top": [], "Broken": []}

    def face(slot, points, uvs, outwards):
        # Unreal turns Y round when it reads the file.
        a, b, c = np.array(points) * (1, -1, 1)
        normal = np.cross(b - a, c - a)
        if np.linalg.norm(normal) < 1e-9:
            return
        if normal @ (np.array(outwards) * (1, -1, 1)) < 0:
            a, b, c, normal, uvs = a, c, b, -normal, (uvs[0], uvs[2], uvs[1])
        out[slot].append(((a, b, c), uvs, normal / np.linalg.norm(normal)))

    for corners, high in slabs(rng, name):
        middle = corners.mean(0)
        top = np.column_stack([corners, high])
        heart = np.array([*middle, high.mean()])
        away = (corners - middle) / np.linalg.norm(corners - middle, axis=1, keepdims=True)
        # A broken edge is never a straight wall: it bulges, and rubble lies at its foot.
        belly = np.column_stack([corners + away * rng.uniform(-0.008, 0.004, (len(high), 1)), high * rng.uniform(0.40, 0.72, len(high))])
        foot = np.column_stack([corners + away * (rng.uniform(0.0, 0.10, (len(high), 1)) * high[:, None]), np.full(len(high), -0.012)])
        along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.roll(corners, -1, 0) - corners, axis=1))]) / 0.28 + rng.random()
        for i in range(len(high)):
            j = (i + 1) % len(high)
            face("Top", (heart, top[i], top[j]), [(p[0], p[1]) for p in (heart, top[i], top[j])], (0, 0, 1))
            for upper, lower in ((top, belly), (belly, foot)):
                corner = [(p, (along[k], np.clip((high[n] - p[2]) / 0.10, 0.004, 0.996))) for p, k, n in
                          ((upper[i], i, i), (upper[j], i + 1, j), (lower[j], i + 1, j), (lower[i], i, i))]
                for three in ((0, 1, 2), (0, 2, 3)):
                    face("Broken", [corner[k][0] for k in three], [corner[k][1] for k in three], (*(away[i] + away[j]), 0.0))

    gold = (1 + 5 ** 0.5) / 2
    ball = np.array([(-1, gold, 0), (1, gold, 0), (-1, -gold, 0), (1, -gold, 0), (0, -1, gold), (0, 1, gold), (0, -1, -gold), (0, 1, -gold),
                     (gold, 0, -1), (gold, 0, 1), (-gold, 0, -1), (-gold, 0, 1)]) / np.hypot(1, gold)
    sides = [(a, b, c) for a in range(12) for b in range(a) for c in range(b) if max(np.linalg.norm(ball[p] - ball[q]) for p, q in ((a, b), (b, c), (c, a))) < 1.1]
    for _ in range(90):
        far, angle, size = 0.34 * rng.random() ** 0.75, rng.uniform(0, 2 * np.pi), 0.0055 + 0.017 * rng.random() ** 2.5
        turn = np.linalg.qr(rng.standard_normal((3, 3)))[0]
        lump = (ball * rng.uniform(0.75, 1.15, (12, 1)) * (1.0, 0.75, 0.55)) @ turn * size
        heart = np.array([far * np.cos(angle), far * np.sin(angle), 0.25 * size])
        shift = rng.random(2)
        for three in sides:
            points = [heart + lump[k] for k in three]
            face("Broken", points, [(shift[0] + (p[0] + p[2]) / 0.28, 0.17 + 0.28 * np.clip(shift[1] * 0.6 + (p[1] - heart[1]) / 0.10 + 0.2, 0, 1)) for p in points], np.mean(points, 0) - heart)

    with open(path, "w", newline="\n") as file:
        file.write(f"mtllib SM_Crack.mtl\no {path.stem}\n")
        count = 0
        for slot, faces in out.items():
            file.write(f"usemtl {slot}\n")
            for points, uvs, normal in faces:
                for p, uv in zip(points, uvs):
                    file.write("v %.3f %.3f %.3f\nvt %.4f %.4f\nvn %.4f %.4f %.4f\n" % (*(p * 100), uv[0], 1 - uv[1], *normal))
                file.write("f %d/%d/%d %d/%d/%d %d/%d/%d\n" % tuple(count + 1 + k // 3 for k in range(9)))
                count += 3
    (path.parent / "SM_Crack.mtl").write_text("newmtl Top\nKd 0.1 0.1 0.1\nnewmtl Broken\nKd 0.3 0.3 0.3\n")
    return count // 3


def broken_edge():
    """Side view of a broken street: asphalt, the concrete under it, and earth."""
    rng = np.random.default_rng(4)
    size = 1024
    line = (np.arange(size, dtype=np.float32) + 0.5) / size
    x, y = np.meshgrid(line * 2 - 1, line * 2 - 1)
    down = np.repeat(line[:size:2, None], size, 1)
    x, y = x[:size // 2], y[:size // 2]
    fine, coarse, wild = (noise(rng, size, start, octaves, gain)[:size // 2] for start, octaves, gain in ((90, 4, 0.7), (5, 6, 0.6), (30, 6, 0.65)))
    down = down + 0.022 * coarse + 0.008 * wild
    asphalt, concrete = ramp(down, 0.135, 0.115), ramp(down, 0.50, 0.44)
    height, seen, tone = 0.030 * coarse + 0.012 * wild, 0.0, 0.0
    for piece, there in ((0.150, 0.30), (0.075, 0.45), (0.034, 0.6)):
        high, rim, own, lies = lumps(rng, x + 0.008 * wild, y + 0.008 * coarse, piece, lambda px, py: there * (0.35 + 0.65 * (py > -0.72)))
        solid = ramp(rim, 0.02 * piece, 0.2 * piece) * lies
        height, tone, seen = height + 0.55 * high * solid, np.where(solid > 0.5, own, tone), np.maximum(seen, solid)
    color = np.array([0.095, 0.078, 0.060]) * (1 + 0.35 * wild)[..., None]
    color += (np.array([0.300, 0.282, 0.255]) * (0.95 + 0.20 * wild + 0.10 * fine)[..., None] - color) * concrete[..., None]
    color += (np.array([0.052, 0.050, 0.050]) * (1 + 0.5 * np.maximum(fine, 0))[..., None] - color) * asphalt[..., None]
    color *= (1 + seen * (0.55 * tone - 0.12) - 0.35 * ramp(down, 0.5, 1.0))[..., None]
    gy, gx = np.gradient(height * size * 0.5)
    long = np.sqrt(gx ** 2 + gy ** 2 + 1)
    return color, np.dstack([-gx / long, -gy / long, 1 / long]) * 0.5 + 0.5


# ---- what that looks like

def crack(seed, grain):
    rng = np.random.default_rng(seed)
    step_print = grain > 1
    line = (np.arange(SIZE, dtype=np.float32) + 0.5) / UNIT - 1
    x, y = np.meshgrid(line, line)
    far = np.hypot(x, y)
    angle = np.arctan2(y, x)
    # Broken edges are ragged at every size.
    bent_x = x + 0.0055 * grain * noise(rng, SIZE, int(24 / grain), 6, 0.62)
    bent_y = y + 0.0055 * grain * noise(rng, SIZE, int(24 / grain), 6, 0.62)
    cracks = network(rng, grain)
    gap, wide = gap_to_cracks(cracks, bent_x, bent_y, 0.075 * grain)
    fine = noise(rng, SIZE, int(160 / grain), 4, 0.7)
    coarse = noise(rng, SIZE, 9, 6)
    gap += fine * (0.0011 * grain + wide * 0.10)
    open_wide = np.maximum(wide, 0.0014 * grain)

    # Plates tip towards the blow or away from it, more the nearer they are.
    step = SIZE // SMALL
    whole = gap.reshape(SMALL, step, SMALL, step).min((1, 3)) > 0.0008 * grain
    name = plates(whole)
    sums = np.bincount(name.ravel())
    middle_x = np.bincount(name.ravel(), x[::step, ::step].ravel()) / sums
    middle_y = np.bincount(name.ravel(), y[::step, ::step].ravel()) / sums
    out = np.hypot(middle_x, middle_y)
    loose = ramp(out, 0.92, 0.35) * (sums < 0.12 * SMALL ** 2)
    tip = rng.normal(0.05, 0.15, len(sums)) * loose
    aside = rng.normal(0, 0.10, len(sums)) * loose
    lift = rng.normal(0.003, 0.006, len(sums)) * loose
    big = np.repeat(np.repeat(name, step, 0), step, 1)
    ux, uy = middle_x[big] / np.maximum(out[big], 1e-3), middle_y[big] / np.maximum(out[big], 1e-3)
    dx, dy = x - middle_x[big], y - middle_y[big]
    height = lift[big] + tip[big] * (dx * ux + dy * uy) + aside[big] * (dy * ux - dx * uy)

    # Sunk in the middle, with a low wall of what was pushed out round it
    wild = far + (0.06 if grain == 1 else 0.035) * coarse
    if step_print:
        # Pressed in flat, with a steep edge
        height += -0.075 * ramp(wild, 0.50, 0.42) + 0.030 * np.exp(-((wild - 0.54) / 0.06) ** 2)
    else:
        height += -0.030 * ramp(far + 0.03 * coarse, 0.20, 0.03) + 0.012 * np.exp(-((far + 0.03 * coarse - 0.25) / 0.07) ** 2)

    # The cracks themselves, and edges that were crushed and forced up
    inside = ramp(gap / open_wide, 0.10, -0.55)
    lip = np.exp(-np.maximum(gap, 0) / (0.005 * grain + 1.0 * open_wide)) * (gap > -0.3 * open_wide)
    crumbs = np.clip(0.55 + 0.75 * noise(rng, SIZE, int(60 / grain), 6, 0.75), 0, 1)
    broken = lip * ramp(crumbs, 0.15, 0.70) * ramp(far, 0.95, 0.55)
    height += -np.minimum(open_wide * 1.7, 0.024 * grain) * inside + 0.0035 * grain * lip * ramp(open_wide, 0.0014 * grain, 0.008 * grain) * (0.4 + crumbs)

    # What broke off: big pieces in the middle, smaller ones round them and along the cracks, a few stones flung far out
    def at(field):
        return lambda px, py: field[np.clip(((py + 1) * UNIT).astype(int), 0, SIZE - 1), np.clip(((px + 1) * UNIT).astype(int), 0, SIZE - 1)]
    beside = np.exp(-np.maximum(gap, 0) / (0.030 * grain)) * ramp(open_wide, 0.0035 * grain, 0.011 * grain)
    pieces, seen, tone = np.zeros_like(height), np.zeros_like(height), np.zeros_like(height)
    if step_print:
        # A foot throws up its own edge and leaves the middle flat.
        edge = np.exp(-((wild - 0.53) / 0.075) ** 2)
        kinds = ((0.110, 0.55 * edge), (0.062, 0.60 * edge + 0.30 * beside * ramp(far, 0.8, 0.6) + 0.02 * ramp(far, 0.85, 0.6)),
                 (0.032, 0.60 * edge + 0.45 * beside * ramp(far, 0.9, 0.6) + 0.05 * ramp(far, 0.9, 0.6)))
    else:
        kinds = ((0.046, 0.95 * ramp(wild, 0.20, 0.09) + 0.30 * beside * ramp(far, 0.45, 0.2)),
                 (0.022, 0.80 * ramp(wild, 0.27, 0.12) + 0.70 * beside * ramp(far, 0.75, 0.3) + 0.012 * ramp(far, 0.7, 0.3)),
                 (0.010, 0.75 * ramp(wild, 0.32, 0.14) + 0.85 * beside * ramp(far, 0.9, 0.5) + 0.030 * ramp(far, 0.85, 0.3)))
    for size, there in kinds:
        high, rim, own, lies = lumps(rng, bent_x, bent_y, size, at(there))
        solid = ramp(rim, 0.02 * size, 0.16 * size) * lies
        above = high * solid > pieces
        pieces = np.where(above, high * solid, pieces)
        # Dark all round where it lies on something
        seen = np.where(above, solid, seen * (1 - 0.65 * lies * (1 - solid)))
        tone = np.where(above, own, tone)
    height = height * (1 - 0.8 * seen) + pieces

    # Colour: the deep is black, what is fresh broken is pale, and dust was blown outwards over the plates
    streak = np.zeros_like(height)
    for k in rng.integers(3, 40, 24):
        streak += np.cos(k * angle + rng.uniform(0, 6.28) + rng.uniform(-5, 5) * far) / 3.5
    dust = np.clip(0.55 + 0.50 * coarse + 0.12 * streak, 0, 1) * ramp(far + 0.12 * coarse - 0.10 * streak, 0.80, 0.18)
    if not step_print:
        dust = np.maximum(dust, 1.5 * np.clip(0.70 + 0.30 * coarse + 0.22 * streak, 0, 1) * ramp(far + 0.10 * coarse - 0.13 * streak, 0.66, 0.24) * ramp(wild, 0.12, 0.24))
    color = PLATE * (0.86 + 0.16 * fine + 0.10 * coarse)[..., None]
    color = color * (1 + 0.5 * (rng.random(len(sums))[big] - 0.5) * loose[big])[..., None]
    pale = np.clip(0.95 * broken + 0.50 * dust, 0, 1)
    color += (CRUSHED * (0.80 + 0.30 * crumbs)[..., None] - color) * pale[..., None]
    middle = ramp(wild, 0.24, 0.08) * (0.0 if step_print else 1.0)
    color += (EARTH * (0.7 + 0.9 * crumbs)[..., None] - color) * (0.75 * middle * (1 - seen))[..., None]
    color += (DEEP - color) * (inside * (0.80 + 0.20 * ramp(open_wide, 0.002 * grain, 0.006 * grain)))[..., None]
    lump = PLATE * 0.8 + (CRUSHED - PLATE * 0.8) * (0.15 + 0.85 * tone)[..., None]
    color += (lump * (0.75 + 0.45 * crumbs)[..., None] - color) * seen[..., None]
    if not step_print:
        # Little light finds the bottom.
        color *= (1 - 0.62 * ramp(wild, 0.23, 0.10))[..., None]
    # Light doesn't get down between plates that stand at different heights.
    shade = 1 - 0.45 * np.exp(-np.maximum(gap, 0) / (0.004 * grain)) * (1 - broken) * (1 - seen) * ramp(open_wide, 0.001 * grain, 0.004 * grain)
    if step_print:
        # The pressed street is dark, and darkest under its own edge.
        shade *= 1 - ramp(wild, 0.50, 0.44) * (0.30 + 0.35 * np.exp(-np.maximum(0.46 - wild, 0) / 0.05)) * (1 - seen)
    color *= shade[..., None]

    # What of the street is hidden: the cracks, their edges, and the plates as far as they are loose or dusty
    hides = np.maximum.reduce([inside, 0.95 * broken, seen, 0.92 * middle, 0.85 * loose[big] * ramp(far, 0.90, 0.45), 0.70 * dust,
                               0.75 * np.exp(-np.maximum(gap, 0) / (0.006 * grain)) * ramp(open_wide, 0.0012 * grain, 0.005 * grain),
                               0.90 * ramp(wild, 0.52, 0.47) * step_print])
    hides = np.clip(hides, 0, 1) * ramp(far + 0.02 * coarse, 0.98, 0.86)

    gy, gx = np.gradient(height * UNIT)
    # Never steeper than broken stone looks from far away
    slope = np.hypot(gx, gy)
    tame = np.tanh(slope * 0.9) / np.maximum(slope, 1e-6)
    gx, gy = gx * tame, gy * tame
    long = np.sqrt(gx ** 2 + gy ** 2 + 1)
    # DirectX: green points down the picture.
    normal = np.dstack([-gx / long, -gy / long, 1 / long]) * 0.5 + 0.5
    rough = np.clip(0.88 + 0.06 * fine - 0.05 * (1 - pale), 0.6, 1.0)
    orm = np.dstack([1 - 0.75 * inside, rough, np.zeros_like(rough)])
    return color, hides, normal, orm, name


def srgb(x):
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.maximum(x, 1e-9) ** (1 / 2.4) - 0.055)


def eight(x):
    return (np.clip(x, 0, 1) * 255 + 0.5).astype(np.uint8)


def preview(folder, name, reach, color, hides, normal, orm):
    """Lit by a low sun on plain asphalt, from above and from where a player stands. Reach is how many metres its half width is."""
    street = np.array([0.125, 0.121, 0.122]) * (1 + 0.10 * noise(np.random.default_rng(1), SIZE, 200, 3))[..., None]
    albedo = street + (color - street) * hides[..., None]
    bent = (normal * 2 - 1) * hides[..., None] + np.array([0, 0, 1.0]) * (1 - hides[..., None])
    bent /= np.linalg.norm(bent, axis=2, keepdims=True)
    sun = np.array([-0.93, 0.24, 0.27])
    sun /= np.linalg.norm(sun)
    lit = albedo * (np.array([5.2, 3.5, 2.2]) * np.maximum(bent @ sun, 0)[..., None] + np.array([0.75, 0.85, 1.0]) * (0.6 + 0.4 * bent[..., 2:]) * orm[..., :1])
    top = Image.fromarray(eight(srgb(lit * 0.8)))
    top.resize((1024, 1024), Image.LANCZOS).save(Path(folder) / f"{name}_top.png")
    # The picture of a street plane: eye 20 m up and 80 m back, 1440p with 60 degrees across
    wide, high = 1600, 500
    focal = 2560 / 2 / np.tan(np.radians(30))
    pitch = np.arctan2(20, 80)
    u, v = np.meshgrid((np.arange(wide * 2) - wide + 0.5) / 2, (np.arange(high * 2) - high + 0.5) / 2)
    down = np.sin(pitch) * focal + v * np.cos(pitch)
    along = np.cos(pitch) * focal - v * np.sin(pitch)
    t = 20 / np.maximum(down, 1e-3)
    gx, gy = u * t / reach, (80 - along * t) / reach
    px, py = ((gx + 1) * UNIT).astype(int), ((gy + 1) * UNIT).astype(int)
    seen = (px >= 0) & (px < SIZE) & (py >= 0) & (py < SIZE) & (down > 0)
    # Shrunk first, or stones as small as a pixel would sparkle
    soft = np.asarray(Image.fromarray(eight(srgb(lit * 0.8))).resize((SIZE // 2,) * 2, Image.BOX).resize((SIZE,) * 2, Image.BICUBIC))
    picture = np.where(seen[..., None], soft[np.clip(py, 0, SIZE - 1), np.clip(px, 0, SIZE - 1)], eight(srgb(lit * 0.8)).reshape(-1, 3)[:SIZE].mean(0).astype(np.uint8))
    Image.fromarray(picture.astype(np.uint8)).resize((wide, high), Image.BOX).save(Path(folder) / f"{name}_player.png")


if __name__ == "__main__":
    ask = argparse.ArgumentParser()
    ask.add_argument("--preview")
    ask.add_argument("--only", help="part of a name, such as Step")
    asked = ask.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (seed, grain) in PICTURES.items():
        if asked.only and asked.only not in name:
            continue
        color, hides, normal, orm, plates_of_it = crack(seed, grain)
        if grain == 1:
            print(stand_up(np.random.default_rng(seed), plates_of_it, OUT / f"SM_{name}.obj"), "triangles stand up in", name)
        # Coarse ones don't need all of it.
        small = SIZE // 2 if grain > 1 else SIZE
        fit = lambda image, size: image if image.width == size else image.resize((size, size), Image.BOX)
        fit(Image.fromarray(np.dstack([eight(srgb(color)), eight(hides)]), "RGBA"), small).save(OUT / f"T_{name}_Color.png")
        fit(Image.fromarray(eight(normal)), small).save(OUT / f"T_{name}_Normal.png")
        fit(Image.fromarray(eight(orm)), small // 2).save(OUT / f"T_{name}_ORM.png")
        if asked.preview:
            preview(asked.preview, name, (8 if grain > 1 else 25) / 0.92, color, hides, normal, orm)
        print(name, "ready", flush=True)
    color, normal = broken_edge()
    Image.fromarray(eight(srgb(color))).save(OUT / "T_Slab_Color.png")
    Image.fromarray(eight(normal)).save(OUT / "T_Slab_Normal.png")
