"""Small modelling kit used by make_city_props.py: closed shells in metres, exported as FBX in centimetres.

A Shell is one closed surface. Its texture coordinates are metres, box-projected in the shell's own frame, so a tilted
beam keeps its grain. A Model collects shells with a material slot each and becomes one mesh.
"""
import math
import os

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


# ------------------------------------------------------------------------------------------------ mathematics
def unit(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def rot(ax=0, ay=0, az=0):
    """Rotation matrix from degrees about x, then y, then z."""
    ax, ay, az = np.radians([ax, ay, az])
    cx, sx, cy, sy, cz, sz = np.cos(ax), np.sin(ax), np.cos(ay), np.sin(ay), np.cos(az), np.sin(az)
    X = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Y = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Z = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Z @ Y @ X


def frame(direction, up=(0, 0, 1)):
    """Rotation whose z axis is `direction` and whose y axis is as close to `up` as possible."""
    z = unit(direction)
    up = np.asarray(up, float)
    if abs(z @ unit(up)) > 0.99:
        up = np.array([1.0, 0, 0]) if abs(z[0]) < 0.9 else np.array([0, 1.0, 0])
    x = unit(np.cross(up, z))
    return np.stack([x, np.cross(z, x), z], 1)


def curve(xs, ys):
    """Smooth interpolation without overshoot (monotone cubic)."""
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    h, d = np.diff(xs), np.diff(ys) / np.diff(xs)
    m = np.zeros(len(xs))
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(xs) - 1):
        if d[i - 1] * d[i] > 0:
            a, b = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (a + b) / (a / d[i - 1] + b / d[i])

    def f(x):
        x = np.clip(np.asarray(x, float), xs[0], xs[-1])
        i = np.clip(np.searchsorted(xs, x, side="right") - 1, 0, len(h) - 1)
        t = (x - xs[i]) / h[i]
        return ((1 + 2 * t) * (1 - t) ** 2 * ys[i] + t * (1 - t) ** 2 * h[i] * m[i]
                + t * t * (3 - 2 * t) * ys[i + 1] + t * t * (t - 1) * h[i] * m[i + 1])
    return f


def smooth(a, b, x):
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def catmull(points, step):
    """A smooth path through points, sampled about every `step` metres."""
    p = np.asarray(points, float)
    if len(p) == 2:
        n = max(1, int(round(np.linalg.norm(p[1] - p[0]) / step)))
        return p[0] + (p[1] - p[0]) * np.linspace(0, 1, n + 1)[:, None]
    q = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    for i in range(1, len(q) - 2):
        n = max(1, int(round(np.linalg.norm(q[i + 1] - q[i]) / step)))
        t = np.linspace(0, 1, n, endpoint=False)[:, None]
        a, b, c, d = q[i - 1:i + 3]
        out.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - 3 * c + d - a) * t ** 3))
    return np.vstack(out + [p[-1:]])


_rng = np.random.default_rng(23)
_LATTICE = _rng.uniform(-1, 1, (32, 32, 32, 3))


def noise3(p, freq=1.0, seed=0.0):
    """Smooth random vectors, about -1..1."""
    p = np.asarray(p, float) * freq + 7.3 + seed * 5.137
    i = np.floor(p).astype(int)
    f = p - i
    f = f * f * (3 - 2 * f)
    out = 0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                w = ((f[:, 0] if dx else 1 - f[:, 0]) * (f[:, 1] if dy else 1 - f[:, 1]) * (f[:, 2] if dz else 1 - f[:, 2]))
                out = out + w[:, None] * _LATTICE[(i[:, 0] + dx) & 31, (i[:, 1] + dy) & 31, (i[:, 2] + dz) & 31]
    return out


# ------------------------------------------------------------------------------------------------ shells
def by_size(faces):
    """Faces grouped by corner count: size -> (indices of the faces, array of vertex numbers)."""
    groups = {}
    for i, f in enumerate(faces):
        groups.setdefault(len(f), []).append(i)
    return {k: (np.array(ids), np.array([faces[i] for i in ids])) for k, ids in groups.items()}


def newell(p):
    q = np.roll(p, -1, 1)
    return np.cross(p, q).sum(1)


def signed_volume(v, faces):
    vol = 0.0
    for k, (_, a) in by_size(faces).items():
        p = v[a] - v.mean(0)
        for j in range(1, k - 1):
            vol += np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, j], p[:, j + 1])).sum()
    return vol / 6


class Shell:
    def __init__(self, v, f, uv=None):
        self.v, self.f, self.uv = np.asarray(v, float), [tuple(int(i) for i in x) for x in f], uv

    def copy(self):
        return Shell(self.v.copy(), self.f, self.uv)

    def bake(self, along=False):
        """Metric texture coordinates: seen from outside, u to the right and v up. along: v follows the longest side."""
        if self.uv is not None:
            return self
        uv = [None] * len(self.f)
        size = np.ptp(self.v, axis=0)
        longest = int(np.argmax(size))
        for k, (ids, a) in by_size(self.f).items():
            p = self.v[a]
            n = newell(p)
            ax = np.argmax(np.abs(n) * (1.0, 1.0, 1.001), 1)
            s = np.where(np.take_along_axis(n, ax[:, None], 1)[:, 0] < 0, -1.0, 1.0)[:, None]
            x, y, z = p[..., 0], p[..., 1], p[..., 2]
            u = np.where(ax[:, None] == 0, s * y, np.where(ax[:, None] == 1, -s * x, s * x))
            w = np.where(ax[:, None] == 2, y, z)
            if along:
                # Which of the two directions in the face is the long one?
                turn = ((ax == 0) & (longest == 1)) | ((ax == 1) & (longest == 0)) | ((ax == 2) & (longest == 0))
                u, w = np.where(turn[:, None], w, u), np.where(turn[:, None], u, w)
            c = np.stack([u, w], -1)
            for i, row in zip(ids, c):
                uv[i] = row
        self.uv = uv
        return self

    def move(self, x=0, y=0, z=0):
        return Shell(self.v + (x, y, z), self.f, self.uv)

    def turn(self, R):
        self.bake()
        return Shell(self.v @ np.asarray(R).T, self.f, self.uv)

    def put(self, R, at):
        return self.turn(R).move(*at)

    def mirror(self, axis=1):
        v = self.v.copy()
        v[:, axis] *= -1
        uv = None if self.uv is None else [u[::-1] for u in self.uv]
        return Shell(v, [f[::-1] for f in self.f], uv)

    def shift_uv(self, du, dv):
        self.bake()
        return Shell(self.v, self.f, [u + (du, dv) for u in self.uv])

    def scale_uv(self, su, sv):
        self.bake()
        return Shell(self.v, self.f, [u * (su, sv) for u in self.uv])


def box(size, at=(0, 0, 0), bevel=0.0):
    """A box around `at`; bevel cuts its edges at 45 degrees."""
    h = np.asarray(size, float) / 2
    b = min(bevel, h.min() * 0.9)
    S = [(sx, sy, sz) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    if b <= 0:
        v = np.array(S) * h
        f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        return Shell(v + at, f)
    v, idx = [], {}
    for s in S:
        for k in range(3):
            p = np.array(s) * (h - b)
            p[k] = s[k] * h[k]
            idx[s, k] = len(v)
            v.append(p)
    v, f = np.array(v), []

    def face(ids):
        p = v[list(ids)]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        f.append(tuple(ids) if n @ p.mean(0) > 0 else tuple(ids)[::-1])
    for k in range(3):
        i, j = (k + 1) % 3, (k + 2) % 3
        for sk in (-1, 1):
            q = []
            for si, sj in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                s = [0, 0, 0]
                s[k], s[i], s[j] = sk, si, sj
                q.append(idx[tuple(s), k])
            face(q)
        for si in (-1, 1):
            for sj in (-1, 1):
                q = []
                for sk, m in ((-1, i), (-1, j), (1, j), (1, i)):
                    s = [0, 0, 0]
                    s[k], s[i], s[j] = sk, si, sj
                    q.append(idx[tuple(s), m])
                face(q)
    for s in S:
        face([idx[s, 0], idx[s, 1], idx[s, 2]])
    return Shell(v + at, f)


def slab(x0, x1, y0, y1, z0, z1, bevel=0.0):
    return box((x1 - x0, y1 - y0, z1 - z0), ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), bevel)


def loft(rings, cap=(True, True), close=True, uv=False):
    """Skin over rings of equal length. close: the rings are loops. uv: metres around and along instead of a box projection."""
    rings = np.asarray(rings, float)
    k, n = rings.shape[:2]
    v = rings.reshape(-1, 3)
    f, t = [], []
    m = n if close else n - 1
    if uv:
        seg = np.linalg.norm(np.diff(np.concatenate([rings, rings[:, :1]], 1), axis=1), axis=2).max(0)
        around = np.concatenate([[0], np.cumsum(seg)])
        along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(rings.mean(1), axis=0), axis=1)
                                               + np.abs(np.diff(np.linalg.norm(rings - rings.mean(1, keepdims=True), axis=2).mean(1))))])
    for i in range(k - 1):
        for j in range(m):
            j2 = (j + 1) % n
            f.append((i * n + j, i * n + j2, (i + 1) * n + j2, (i + 1) * n + j))
            if uv:
                t.append(np.array([(around[j], along[i]), (around[j + 1], along[i]), (around[j + 1], along[i + 1]), (around[j], along[i + 1])]))
    for on, i, order in ((cap[0], 0, -1), (cap[1], k - 1, 1)):
        if on:
            f.append(tuple(range(i * n, i * n + n))[::order])
            if uv:
                R = frame(newell(rings[i:i + 1])[0] + 1e-9)
                t.append(((rings[i] - rings[i].mean(0)) @ R[:, :2])[::order])
    return Shell(v, f, t if uv else None)


def lathe(profile, n=16, closed=False, phase=0.0):
    """Turn a profile of (radius, height) about z. Radius 0 makes a pole; closed joins the last point to the first."""
    v, rows, f, uv = [], [], [], []
    for r, z in profile:
        if r <= 1e-9:
            rows.append([len(v)] * n)
            v.append((0, 0, z))
        else:
            rows.append(list(range(len(v), len(v) + n)))
            a = 2 * math.pi * (np.arange(n) + phase) / n
            v += list(np.stack([r * np.cos(a), r * np.sin(a), np.full(n, z)], 1))
    pairs = list(range(len(rows) - 1)) + ([len(rows) - 1] if closed else [])
    s = 0.0
    for i in pairs:
        i2 = (i + 1) % len(rows)
        (r0, z0), (r1, z1) = profile[i], profile[i2]
        ds, rm = math.hypot(r1 - r0, z1 - z0), max(r0, r1)
        for j in range(n):
            j2 = (j + 1) % n
            u0, u1 = 2 * math.pi * rm * j / n, 2 * math.pi * rm * (j + 1) / n
            ids = [rows[i][j], rows[i][j2], rows[i2][j2], rows[i2][j]]
            t = [(u0, s), (u1, s), (u1, s + ds), (u0, s + ds)]
            keep = [q for q in range(4) if ids[q] != ids[q - 1]]
            if len(keep) >= 3:
                f.append(tuple(ids[q] for q in keep))
                uv.append(np.array([t[q] for q in keep]))
        s += ds
    if not closed:
        for i, order in ((0, -1), (len(rows) - 1, 1)):
            if profile[i][0] > 1e-9:
                f.append(tuple(rows[i][::order]))
                uv.append(np.array([v[q][:2] for q in rows[i][::order]]))
    return Shell(np.array(v), f, uv)


def cyl(r, h, n=12, r2=None, bevel=0.0):
    """A standing cylinder or cone from z = 0 to h."""
    r2 = r if r2 is None else r2
    if bevel:
        return lathe([(r - bevel, 0), (r, bevel), (r2, h - bevel), (r2 - bevel, h)], n)
    return lathe([(r, 0), (r2, h)], n)


def ball(r, n=12, m=8):
    a = np.linspace(-math.pi / 2, math.pi / 2, m + 1)
    return lathe([(0 if i in (0, m) else r * math.cos(t), r * math.sin(t)) for i, t in enumerate(a)], n)


def sweep(path, section, scale=None, up=(0, 0, 1), cap=(True, True), closed=False):
    """Move a 2D loop along a path. The section's second axis stays near `up` at the start and then turns with the path."""
    p, sec = np.asarray(path, float), np.asarray(section, float)
    k = len(p)
    if closed:
        t = unit(np.roll(p, -1, 0) - np.roll(p, 1, 0))
    else:
        t = unit(np.gradient(p, axis=0)) if k > 2 else np.repeat(unit(p[1:] - p[:1]), 2, 0)
    R = frame(t[0], up)
    x = R[:, 0]
    rings = []
    s = np.ones(k) if scale is None else np.broadcast_to(np.asarray(scale, float), (k,))
    for i in range(k):
        x = unit(x - t[i] * (x @ t[i]))
        y = np.cross(t[i], x)
        rings.append(p[i] + s[i] * (sec[:, :1] * x + sec[:, 1:] * y))
    if closed:
        rings.append(rings[0])
        out = loft(rings, (False, False), uv=True)
        n, m = len(sec), len(sec) * k
        return Shell(out.v[:m], [tuple(i % m for i in f) for f in out.f], out.uv)
    return loft(rings, cap, uv=True)


def circle(r, n, phase=0.5):
    a = 2 * math.pi * (np.arange(n) + phase) / n
    return np.stack([r * np.cos(a), r * np.sin(a)], 1)


def tube(path, r, n=8, scale=None, closed=False):
    return sweep(path, circle(r, n), scale, closed=closed)


def rod(a, b, r, n=6):
    return sweep([a, b], circle(r, n))


def rect(w, h):
    return np.array([(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)])


def beam(a, b, w, h, up=(0, 0, 1), bevel=0.0):
    """A square bar between two points, w wide and h high."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    s = box((w, h, np.linalg.norm(b - a)), bevel=bevel)
    return s.put(frame(b - a, up), (a + b) / 2)


def ibeam(a, b, w, h, t=None, up=(0, 0, 1)):
    """A rolled I section between two points."""
    t = t or 0.12 * min(w, h)
    x, y = w / 2, h / 2
    sec = [(-x, -y), (x, -y), (x, -y + t), (t / 2, -y + t), (t / 2, y - t), (x, y - t), (x, y), (-x, y), (-x, y - t),
           (-t / 2, y - t), (-t / 2, -y + t), (-x, -y + t)]
    return sweep([a, b], sec, up=up)


def angle_bar(a, b, w, t=None, up=(0, 0, 1)):
    t = t or 0.15 * w
    return sweep([a, b], np.array([(0, 0), (w, 0), (w, t), (t, t), (t, w), (0, w)]) - w / 3, up=up)


def prism(poly, h, axis="z", at=0.0):
    """Extrude a flat outline by h. axis z: outline (x, y); axis y: outline (x, z); axis x: outline (y, z)."""
    p = np.asarray(poly, float)
    n = len(p)
    lo, hi = np.full((n, 1), at), np.full((n, 1), at + h)
    pick = {"z": lambda q, s: np.hstack([q, s]), "y": lambda q, s: np.hstack([q[:, :1], s, q[:, 1:]]),
            "x": lambda q, s: np.hstack([s, q])}[axis]
    return loft([pick(p, lo), pick(p, hi)])


def rounded(poly, r, n=3):
    """Round the corners of a flat outline."""
    p, out = np.asarray(poly, float), []
    r = np.broadcast_to(r, (len(p),))
    for i in range(len(p)):
        a, b, c = p[i - 1], p[i], p[(i + 1) % len(p)]
        u, w = unit(a - b), unit(c - b)
        half = math.acos(np.clip(u @ w, -1, 1)) / 2
        d = min(r[i] / math.tan(half), 0.49 * np.linalg.norm(a - b), 0.49 * np.linalg.norm(c - b))
        s, e = b + u * d, b + w * d
        t = np.linspace(0, 1, n + 1)[:, None]
        out.append((1 - t) ** 2 * s + 2 * t * (1 - t) * b + t * t * e)
    return np.vstack(out)


def resample(poly, step):
    """Put more points on the long sides of an outline."""
    p, out = np.asarray(poly, float), []
    for i in range(len(p)):
        a, b = p[i], p[(i + 1) % len(p)]
        n = max(1, int(math.ceil(np.linalg.norm(b - a) / step)))
        out.append(a + (b - a) * np.linspace(0, 1, n, endpoint=False)[:, None])
    return np.vstack(out)


_FONT = {}


def text(string, height, depth=0.03, at=(0, 0, 0), R=None, spacing=1.0, detail=2):
    """Letters from Blender's built-in font: centred, standing in the xz plane, readable from -y (front at y = 0)."""
    cu = bpy.data.curves.new("text", "FONT")
    cu.body, cu.size, cu.extrude, cu.resolution_u = string, 1.0, 0.5, detail
    cu.align_x, cu.align_y, cu.space_character = "CENTER", "CENTER", spacing
    ob = bpy.data.objects.new("text", cu)
    bpy.context.scene.collection.objects.link(ob)
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=1e-5)
    v = np.array([x.co[:] for x in bm.verts])
    f = [tuple(q.index for q in x.verts) for x in bm.faces]
    bm.free()
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    bpy.data.meshes.remove(me)
    k = height / 0.70
    v = np.stack([v[:, 0] * k, (0.5 - v[:, 2]) * depth, v[:, 1] * k], 1)
    s = Shell(v, f)
    if R is not None:
        s = s.turn(R)
    return s.move(*at)


# ------------------------------------------------------------------------------------------------ things that lie on a surface
AXES = {"x": (0, (1, 2)), "y": (1, (0, 2)), "z": (2, (0, 1))}


class Surface:
    """A body on which plates, strips and letters can be laid. Directions are 'x+', 'x-', 'y+', 'y-', 'z+', 'z-'."""

    def __init__(self, *shells):
        v, f, n = [], [], 0
        for s in shells:
            v.append(s.v)
            f += [tuple(i + n for i in q) for q in s.f]
            n += len(s.v)
        self.tree = BVHTree.FromPolygons([Vector(p) for p in np.vstack(v)], f, epsilon=0.0)
        self.missed = 0

    def hit(self, side, p2):
        """Where a ray against the given side meets the body: points and normals."""
        ax, (i, j) = AXES[side[0]]
        s = 1.0 if side[1] == "+" else -1.0
        P, N, d = [], [], Vector([-s if q == ax else 0.0 for q in range(3)])
        for a, b in np.asarray(p2, float):
            o = [0.0, 0.0, 0.0]
            o[ax], o[i], o[j] = s * 50, a, b
            co, no, _, _ = self.tree.ray_cast(Vector(o), d)
            if co is None:
                self.missed += 1
                o[ax] = s * 0.8
                co, no, _, _ = self.tree.find_nearest(Vector(o))
            if no.dot(d) > 0:
                no = -no
            P.append(co[:])
            N.append(no[:])
        return np.array(P), np.array(N)

    def plate(self, side, outline, lift=0.004, sink=0.012, rings=None, step=0.17):
        """A thin closed plate that follows the body inside an outline."""
        p = resample(outline, step)
        if rings is None:
            size = np.ptp(p, axis=0).max()
            rings = () if size < 0.3 else (0.55,) if size < 0.75 else (0.72, 0.38)
        c = p.mean(0)
        layers = [p] + [c + (p - c) * r for r in rings] + [c[None]]
        n = len(p)
        P, N = self.hit(side, np.vstack(layers))
        N = unit(N + unit(N.mean(0)))                            # half a common direction keeps the rim clean on bends
        front = P + N * lift
        back = P[:n] - N[:n] * sink
        v = np.vstack([front, back, P[-1:] - unit(N.mean(0)) * max(0.02, 0.05 * np.ptp(p, axis=0).max())])
        f = []
        k = len(rings) + 1
        for a in range(k - 1):
            f += [(a * n + j, a * n + (j + 1) % n, (a + 1) * n + (j + 1) % n, (a + 1) * n + j) for j in range(n)]
        mid = k * n
        f += [((k - 1) * n + j, (k - 1) * n + (j + 1) % n, mid) for j in range(n)]
        b = mid + 1
        f += [(b + j, b + (j + 1) % n, (j + 1) % n, j) for j in range(n)]
        f += [(b + (j + 1) % n, b + j, b + n) for j in range(n)]  # the back is a shallow cone, hidden in the body
        return Shell(v, f)

    def strip(self, side, path, width, lift=0.004, sink=0.012, step=0.25, closed=False):
        """A thin closed band along a flat path."""
        p = np.asarray(path, float)
        p = resample(p, step) if closed else np.vstack([resample(np.vstack([p[i:i + 2]]), step)[:-1][:max(1, int(math.ceil(
            np.linalg.norm(p[i + 1] - p[i]) / step)))] for i in range(len(p) - 1)] + [p[-1:]])
        t = unit(np.roll(p, -1, 0) - np.roll(p, 1, 0)) if closed else unit(np.gradient(p, axis=0))
        q = np.stack([-t[:, 1], t[:, 0]], 1) * width / 2
        P, N = self.hit(side, np.vstack([p + q, p - q]))
        n = len(p)
        a, b = slice(0, n), slice(n, 2 * n)
        M = unit(N[a] + N[b])
        N = unit(np.vstack([M, M]) + unit(M.mean(0)) * 0.5) if not closed else np.vstack([M, M])
        rings = np.stack([P[a] + N[a] * lift, P[b] + N[b] * lift, P[b] - N[b] * sink, P[a] - N[a] * sink], 1)
        if closed:
            rings = np.concatenate([rings, rings[:1]])
            s = loft(rings, (False, False))
            m = 4 * n
            return Shell(s.v[:m], [tuple(i % m for i in f) for f in s.f])
        return loft(rings)

    def letters(self, side, string, height, at, lift=0.006, sink=0.01, spacing=1.0, detail=2):
        """Letters that follow the body, readable from that side."""
        s = text(string, height, 1.0, spacing=spacing, detail=detail)
        flip = {"y-": 1, "x+": 1, "y+": -1, "x-": -1}[side]
        front = s.v[:, 1] < 0.5
        P, N = self.hit(side, np.stack([at[0] + flip * s.v[:, 0], at[1] + s.v[:, 2]], 1))
        return Shell(np.where(front[:, None], P + N * lift, P - N * sink), s.f)


def cut(shell, *cutters):
    """Boolean difference."""
    obs = []
    for s in (shell,) + cutters:
        f = s.f if signed_volume(s.v, s.f) > 0 else [q[::-1] for q in s.f]
        me = bpy.data.meshes.new("cut")
        me.from_pydata([tuple(p) for p in s.v], [], f)
        ob = bpy.data.objects.new("cut", me)
        bpy.context.scene.collection.objects.link(ob)
        obs.append(ob)
    for c in obs[1:]:
        m = obs[0].modifiers.new("cut", "BOOLEAN")
        m.operation, m.solver, m.object = "DIFFERENCE", "MANIFOLD", c
    me = bpy.data.meshes.new_from_object(obs[0].evaluated_get(bpy.context.evaluated_depsgraph_get()))
    v = np.array([p.co[:] for p in me.vertices])
    f = [tuple(p.vertices) for p in me.polygons]
    for ob in obs:
        d = ob.data
        bpy.data.objects.remove(ob)
        bpy.data.meshes.remove(d)
    bpy.data.meshes.remove(me)
    return Shell(v, f)


# ------------------------------------------------------------------------------------------------ models
class Model:
    def __init__(self, name, seed=1):
        self.name, self.rng = name, np.random.default_rng(seed)
        self.V, self.F, self.UV, self.M, self.A, self.S = [], [], [], [], [], []
        self.n, self.shells, self.slots = 0, 0, []
        self.N = {}
        self.open = 0

    def slot(self, name):
        if name not in self.slots:
            self.slots.append(name)
        return self.slots.index(name)

    def add(self, shell, mat, angle=38, both=False, grain=False, drift=True, normals=None, sheet=False):
        """mat: a slot name, or a function (face centre, unit face normal) -> name. angle: edges sharper than this stay hard.
        both: also add the copy mirrored in y. grain: v runs along the longest side. drift: slide the texture at random.
        normals: one per vertex, instead of the computed ones. sheet: the shell may have open edges."""
        s = shell.copy()
        if not sheet and signed_volume(s.v, s.f) < 0:
            s = Shell(s.v, [q[::-1] for q in s.f], None if s.uv is None else [u[::-1] for u in s.uv])
        if not sheet:
            self.check(s)
        s.bake(grain)
        if drift:
            s = s.shift_uv(*(self.rng.integers(0, 40, 2) * 0.25))
        if callable(mat):
            ids = []
            for q in s.f:
                p = s.v[list(q)]
                ids.append(self.slot(mat(p.mean(0), unit(newell(p[None])[0]))))
        else:
            ids = [self.slot(mat)] * len(s.f)
        for t in ([s, s.mirror()] if both else [s]):
            if normals is not None:
                self.N[self.n] = normals
            self.V.append(t.v)
            self.F += [tuple(i + self.n for i in q) for q in t.f]
            self.UV += t.uv
            self.M += ids
            self.A += [angle] * len(t.f)
            self.S += [self.shells] * len(t.f)
            self.n += len(t.v)
            self.shells += 1
        return s

    def check(self, s):
        """Every edge must be used once in each direction."""
        e = np.concatenate([np.stack([a, np.roll(a, -1, 1)], -1).reshape(-1, 2) for _, a in by_size(s.f).values()])
        k = len(s.v)
        fwd, back = np.sort(e[:, 0] * k + e[:, 1]), np.sort(e[:, 1] * k + e[:, 0])
        if len(fwd) != len(back) or (fwd != back).any() or (np.diff(fwd) == 0).any():
            self.open += 1

    def build(self):
        me = bpy.data.meshes.new(self.name)
        v = np.vstack(self.V)
        me.from_pydata((v * 100).tolist(), [], self.F)
        for s in self.slots:
            me.materials.append(bpy.data.materials.get(s) or bpy.data.materials.new(s))
        me.polygons.foreach_set("material_index", np.array(self.M, np.int32))
        me.polygons.foreach_set("use_smooth", np.ones(len(self.F), bool))
        layer = me.uv_layers.new(name="UVMap")
        layer.uv.foreach_set("vector", np.concatenate(self.UV).astype(np.float32).ravel())
        # Hard edges, from the angle that each shell asked for.
        fn = np.zeros((len(self.F), 3))
        for k, (ids, a) in by_size(self.F).items():
            fn[ids] = unit(newell(v[a]))
        loops = np.zeros(len(me.loops), np.int32)
        me.loops.foreach_get("edge_index", loops)
        face = np.repeat(np.arange(len(self.F)), [len(f) for f in self.F])
        order = np.argsort(loops, kind="stable")
        e, face = loops[order], face[order]
        first = np.nonzero(np.r_[True, e[1:] != e[:-1]])[0]
        pair = first[np.r_[np.diff(first), len(e) - first[-1]] == 2]
        a, b = face[pair], face[pair + 1]
        lim = np.cos(np.radians(np.array(self.A)))[a]
        sharp = np.zeros(len(me.edges), bool)
        sharp[e[pair]] = (fn[a] * fn[b]).sum(1) < lim
        at = me.attributes.new("sharp_edge", "BOOLEAN", "EDGE")
        at.data.foreach_set("value", sharp)
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.triangulate(bm, faces=bm.faces, quad_method="SHORT_EDGE", ngon_method="BEAUTY")
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)
        bpy.context.view_layer.objects.active = ob
        for o in bpy.context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        m = ob.modifiers.new("n", "WEIGHTED_NORMAL")             # large faces stay flat, bevels carry the bend
        m.mode, m.weight, m.keep_sharp = "FACE_AREA", 50, True
        bpy.ops.object.modifier_apply(modifier="n")
        if self.N:                                               # foliage brings its own normals
            vi = np.zeros(len(me.loops), np.int32)
            me.loops.foreach_get("vertex_index", vi)
            cn = np.zeros(len(me.loops) * 3, np.float32)
            me.corner_normals.foreach_get("vector", cn)
            cn = cn.reshape(-1, 3).copy()
            own = np.zeros((len(v), 3), np.float32)
            for start, nn in self.N.items():
                own[start:start + len(nn)] = nn
            has = np.abs(own).sum(1) > 0
            cn[has[vi]] = own[vi][has[vi]]
            me.normals_split_custom_set(cn.tolist())
        return ob

    def export(self, folder):
        ob = self.build()
        path = os.path.join(folder, self.name + ".fbx")
        bpy.ops.export_scene.fbx(
            filepath=path, use_selection=True, object_types={"MESH"}, mesh_smooth_type="FACE", axis_forward="-Z", axis_up="Y",
            apply_unit_scale=True, use_tspace=False, bake_anim=False, use_metadata=False)
        tris = len(ob.data.polygons)
        me = ob.data
        bpy.data.objects.remove(ob)
        bpy.data.meshes.remove(me)
        return path, tris
