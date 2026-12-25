"""Builds the low city blocks (20-40 m), the rubble mounds and the loose chunks, entirely from code.

Run:  blender -b --factory-startup -P make_city_low.py [-- --only Tenement_A,Rubble] [-- --out folder]

Writes Art/Generated/City/SM_{Tenement,Loft}_{A,B,C}, SM_Warehouse_{A,B}, each intact, _Damaged, _Stump and _Top,
SM_Rubble_1..5, SM_Chunk_1..10 and Buildings_low.json. The first Blender only starts workers, at most four at a time.

How it works
  1. A building's plan is a grid of cells with a height each. That gives one closed outer hull: walls, parapets, light
     wells, bulkheads. Windows are cut into its wall planes as real recesses, and every seam is split so that it welds.
  2. Rooms are closed inner shells (one per storey and house) with columns, partitions and a solid core left standing.
  3. Everything else (lintels, cornices, fire escapes, tanks) is added as small closed shells sunk into the hull.
  4. Damage: ragged blobs are subtracted; floors are made to stick out further than walls. Windows nearby are blown out,
     iron nearby is bent, joists and reinforcing bars are planted in the torn edges, and whatever hangs in the air goes.
  5. The damaged building is split by one ragged sheet into stump and top, so both sides match.
Lengths are metres until export; the files are in centimetres. UV0 is in metres, on glass in windows.
"""
import json
import math
import os
import subprocess
import sys
import time

import bmesh
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

T0 = time.time()
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "..", "Art", "Generated", "City"))
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if "--out" in ARGS:
    OUT = ARGS[ARGS.index("--out") + 1]
UP = np.array([0.0, 0.0, 1.0])
IRON = "PaintedMetal__2E2D2B"
CUT = "~Cut"                                       # torn surfaces while we work; exported as Inside


def log(*a):
    print("[low %6.1fs]" % (time.time() - T0), *a, flush=True)


# ------------------------------------------------------------------------------------------------ noise
_rng = np.random.default_rng(5)
_PERM = np.tile(_rng.permutation(256), 3).astype(np.int64)
_G = _rng.normal(size=(256, 3))
_G /= np.linalg.norm(_G, axis=1, keepdims=True)
_RAND = _rng.random(256)


def noise(p, freq=1.0, seed=0.0):
    """Gradient noise, about -1..1."""
    p = np.atleast_2d(np.asarray(p, float)) * freq + seed * 17.31 + 100.5
    i = np.floor(p)
    f = p - i
    i = i.astype(np.int64) & 255
    u = f * f * f * (f * (f * 6 - 15) + 10)
    res = 0
    for dx in (0, 1):
        wx = u[:, 0] if dx else 1 - u[:, 0]
        a = _PERM[i[:, 0] + dx]
        for dy in (0, 1):
            wy = wx * (u[:, 1] if dy else 1 - u[:, 1])
            b = _PERM[a + i[:, 1] + dy]
            for dz in (0, 1):
                g = _G[_PERM[b + i[:, 2] + dz]]
                d = g[:, 0] * (f[:, 0] - dx) + g[:, 1] * (f[:, 1] - dy) + g[:, 2] * (f[:, 2] - dz)
                res = res + d * wy * (u[:, 2] if dz else 1 - u[:, 2])
    return res * 1.6


def noise_vec(p, freq, seed):
    return np.stack([noise(p, freq, seed + k * 3.7) for k in range(3)], 1)


def cells(p, size, seed):
    """One random number 0..1 for every block of a grid whose rows are shifted like masonry."""
    q = np.asarray(p, float) / size
    q[:, 0] += 0.5 * (np.floor(q[:, 2]) % 2)
    q[:, 1] += 0.5 * (np.floor(q[:, 2]) % 2)
    i = np.floor(q).astype(np.int64) & 255
    return _RAND[_PERM[_PERM[_PERM[i[:, 0]] + i[:, 1]] + i[:, 2]] + int(seed * 7) % 256 & 255]


def rot(ax=0, ay=0, az=0):
    """Rotation matrix from degrees about x, then y, then z."""
    ax, ay, az = np.radians([ax, ay, az])
    cx, sx, cy, sy, cz, sz = np.cos(ax), np.sin(ax), np.cos(ay), np.sin(ay), np.cos(az), np.sin(az)
    X = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Y = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Z = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Z @ Y @ X


def unit(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


# ------------------------------------------------------------------------------------------------ geometry
BOX_FACES = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
BOX_CORNERS = np.array([(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]) / 2


def face_normal(p):
    q = np.roll(p, -1, 0)
    return np.cross(p, q).sum(0)


def box_uv(p, n=None):
    """Metres along the surface, V up on walls, never mirrored."""
    n = face_normal(p) if n is None else n
    a = np.abs(n)
    if a[2] > max(a[0], a[1]) * 1.05:
        return np.stack([p[:, 0], p[:, 1] * (1 if n[2] > 0 else -1)], 1)
    h = np.array([n[0], n[1]])
    h = h / max(math.hypot(*h), 1e-12)
    if max(abs(h)) > 0.995:
        h = np.round(h)
    return np.stack([-h[1] * p[:, 0] + h[0] * p[:, 1], p[:, 2]], 1)


class Geo:
    """A pile of closed shells. Faces are polygons with a slot name, a UV per corner and a smooth flag."""

    def __init__(self):
        self.V, self.F, self.M, self.UV, self.S = [], [], [], [], []
        self.soft = []                                    # per shell: (first vertex, end, weight) of iron that may bend
        self.n = 0

    def shell(self, v, f, mat, uv=None, smooth=False, void=False, soft=None):
        """mat: a name or one per face. uv: None, or per face None / a list. Turns the shell outward (inward if void)."""
        v = np.asarray(v, float)
        edges = {}
        for q in f:
            for i in range(len(q)):
                e = (q[i - 1], q[i])
                edges[e] = edges.get(e, 0) + 1
        bad = [e for e, c in edges.items() if c != 1 or (e[1], e[0]) not in edges]
        if bad:
            raise ValueError("%s shell is not closed at %s" % (mat if isinstance(mat, str) else "mixed", [v[list(e)].round(3).tolist() for e in bad[:4]]))
        vol = 0.0
        for q in f:
            a = v[q[0]]
            for i in range(1, len(q) - 1):
                b, c = v[q[i]], v[q[i + 1]]
                vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0]))
        flip = (vol < 0) != void
        for k, q in enumerate(f):
            t = uv[k] if uv is not None else None
            if flip:
                q = q[::-1]
                t = t[::-1] if t is not None else None
            self.F.append(tuple(int(i) + self.n for i in q))
            self.UV.append(np.asarray(t, float) if t is not None else box_uv(v[list(q)]))
            self.M.append(mat if isinstance(mat, str) else mat[k])
            self.S.append(smooth if isinstance(smooth, bool) else smooth[k])
        if soft is not None:
            self.soft.append((self.n, self.n + len(v), np.broadcast_to(soft, len(v))))
        self.V.append(v)
        self.n += len(v)

    def merge(self, other, R=None, t=(0, 0, 0), scale=1.0):
        """Adds another pile, turned and moved; its texture turns with it."""
        v = np.concatenate(other.V) * scale
        if R is not None:
            v = v @ np.asarray(R).T
        self.V.append(v + np.asarray(t, float))
        self.F += [tuple(i + self.n for i in q) for q in other.F]
        self.M += other.M
        self.UV += other.UV
        self.S += other.S
        self.soft += [(a + self.n, b + self.n, w) for a, b, w in other.soft]
        self.n += len(v)

    def box(self, c, s, mat, R=None, soft=None):
        v = BOX_CORNERS * np.asarray(s, float)
        if R is None:
            self.shell(v + np.asarray(c, float), BOX_FACES, mat, soft=soft)
        else:
            uv = [box_uv(v[list(q)]) for q in BOX_FACES]
            self.shell(v @ R.T + np.asarray(c, float), BOX_FACES, mat, uv=uv, soft=soft)

    def bar(self, p, q, w, h, mat, up=UP, soft=None):
        """A straight bar from p to q, w wide, h high. Thin ones get three sides."""
        if max(w, h) <= 0.05:
            return self.rod(p, q, max(w, h), mat, up, (soft[0], soft[1]) if soft is not None else (0, 0))
        p, q = np.asarray(p, float), np.asarray(q, float)
        x = q - p
        L = np.linalg.norm(x)
        x = x / L
        y = np.cross(up, x)
        if np.linalg.norm(y) < 1e-3:
            y = np.cross((1.0, 0, 0), x)
        y = unit(y)
        self.box((p + q) / 2, (L, w, h), mat, np.stack([x, y, np.cross(x, y)], 1), soft)

    def rod(self, p, q, t, mat, up=UP, soft=(0, 0)):
        """A thin three-sided bar, for iron that is only ever seen as a line (8 triangles)."""
        p, q = np.asarray(p, float), np.asarray(q, float)
        x = unit(q - p)
        y = np.cross(up, x)
        y = unit(y if np.linalg.norm(y) > 1e-3 else np.cross((1.0, 0.1, 0), x))
        z = np.cross(x, y)
        tri = [y * 0.62 * t - z * 0.4 * t, z * 0.7 * t, -y * 0.62 * t - z * 0.4 * t]
        v = np.array([p + c for c in tri] + [q + c for c in tri])
        self.shell(v, [(2, 1, 0), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5)], mat, soft=[soft[0]] * 3 + [soft[1]] * 3)

    def tube(self, pts, r, sides, mat, smooth=True, soft=None):
        """A round bar along a line of points."""
        pts = np.asarray(pts, float)
        t = unit(np.gradient(pts, axis=0))
        a = np.zeros_like(t)                              # a frame carried along the line, so that it never flips over
        a[0] = unit(np.cross(t[0], np.eye(3)[np.argmin(np.abs(t[0]))]))
        for i in range(1, len(t)):
            a[i] = unit(a[i - 1] - t[i] * (a[i - 1] @ t[i]))
        b = np.cross(t, a)
        ang = np.arange(sides) * 2 * math.pi / sides + math.pi / sides
        r = np.broadcast_to(r, len(pts))
        v = (pts[:, None] + r[:, None, None] * (np.cos(ang)[None, :, None] * a[:, None] + np.sin(ang)[None, :, None] * b[:, None])).reshape(-1, 3)
        f, uv = [], []
        run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
        for i in range(len(pts) - 1):
            for j in range(sides):
                k = (j + 1) % sides
                f.append((i * sides + j, i * sides + k, (i + 1) * sides + k, (i + 1) * sides + j))
                w = 2 * math.pi * float(r[i]) / sides
                uv.append([(j * w, run[i]), (j * w + w, run[i]), (j * w + w, run[i + 1]), (j * w, run[i + 1])])
        cap = [tuple(range(sides))[::-1], tuple(range((len(pts) - 1) * sides, len(pts) * sides))]
        self.shell(v, f + cap, mat, uv + [None, None], [smooth] * len(f) + [False, False], soft=soft)

    def lathe(self, c, profile, sides, mat, smooth=True, phase=0.0):
        """Turned about a vertical axis; profile: (radius, z) from bottom to top. Ends are capped, or pointed where radius is 0."""
        c = np.asarray(c, float)
        ang = np.arange(sides) * 2 * math.pi / sides + phase
        v, rings, f, uv, sm = [], [], [], [], []
        for r, z in profile:
            if r < 1e-6:
                rings.append([len(v)] * sides)
                v.append(c + (0, 0, z))
            else:
                rings.append(list(range(len(v), len(v) + sides)))
                v += [c + (r * math.cos(a), r * math.sin(a), z) for a in ang]
        run = 0.0
        for i in range(len(profile) - 1):
            (r0, z0), (r1, z1) = profile[i], profile[i + 1]
            step = math.hypot(r1 - r0, z1 - z0)
            w = 2 * math.pi * max(r0, r1) / sides
            flat = abs(z1 - z0) < 0.3 * step
            for j in range(sides):
                k = (j + 1) % sides
                q = [rings[i][j], rings[i][k], rings[i + 1][k], rings[i + 1][j]]
                t = [(j * w, run), (j * w + w, run), (j * w + w, run + step), (j * w, run + step)]
                keep = [m for m in range(4) if q[m] != q[m - 1]]
                f.append(tuple(q[m] for m in keep))
                uv.append([t[m] for m in keep])
                sm.append(smooth and not flat)
            run += step
        for ring, turn in ((rings[0], -1), (rings[-1], 1)):
            if ring[0] != ring[-1]:
                f.append(tuple(ring[::turn]))
                uv.append(None)
                sm.append(False)
        self.shell(np.array(v), f, mat, uv, sm)

    def prism(self, base, offset, mat, R=None, cap=None):
        """A polygon (3D points) pushed along a vector. cap: another slot for the two ends."""
        base, offset = np.asarray(base, float), np.asarray(offset, float)
        n = len(base)
        f = [tuple(range(n))[::-1], tuple(range(n, 2 * n))] + [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)]
        mats = [cap or mat] * 2 + ([mat] * n if isinstance(mat, str) else list(mat))
        self.shell(np.concatenate([base, base + offset]), f, mats)

    def cbox(self, lo, hi, ch, mat):
        """An upright box with chamfered edges (44 triangles)."""
        lo, hi = np.asarray(lo, float), np.asarray(hi, float)
        ch = min(ch, 0.45 * float((hi - lo).min()))
        v, idx = [], {}
        for corner in np.ndindex(2, 2, 2):
            for a in range(3):
                p = np.where(corner, hi, lo).astype(float)
                for b in range(3):
                    if b != a:
                        p[b] += -ch if corner[b] else ch
                idx[corner, a] = len(v)
                v.append(p)
        f = []
        for a in range(3):
            b, c = (a + 1) % 3, (a + 2) % 3
            for s in (0, 1):
                q = []
                for i, j in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    k = [0, 0, 0]
                    k[a], k[b], k[c] = s, i, j
                    q.append(idx[tuple(k), a])
                f.append(tuple(q if s else q[::-1]))
            for i in (0, 1):                               # the edge that runs along a
                for j in (0, 1):
                    k0, k1 = [0, 0, 0], [0, 0, 0]
                    k0[b], k0[c], k1[b], k1[c], k1[a] = i, j, i, j, 1
                    k0, k1 = tuple(k0), tuple(k1)
                    q = [idx[k0, b], idx[k1, b], idx[k1, c], idx[k0, c]]
                    f.append(tuple(q if i != j else q[::-1]))
        for corner in np.ndindex(2, 2, 2):
            q = [idx[corner, a] for a in range(3)]
            f.append(tuple(q if sum(corner) % 2 else q[::-1]))
        self.shell(np.array(v), f, mat)

    def mesh(self, name="geo"):
        me = bpy.data.meshes.new(name)
        me.from_pydata(np.concatenate(self.V), [], self.F)
        names = sorted(set(self.M))
        for m in names:
            me.materials.append(material(m))
        order = {m: i for i, m in enumerate(names)}
        me.polygons.foreach_set("material_index", np.array([order[m] for m in self.M], np.int32))
        me.polygons.foreach_set("use_smooth", np.array(self.S, bool))
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.concatenate(self.UV).astype(np.float32).ravel())
        me.update()
        return me


def material(name):
    return bpy.data.materials.get(name) or bpy.data.materials.new(name)


# ------------------------------------------------------------------------------------------------ hull and rooms
class Face:
    """A wall plane seen from outside: s runs to the right, z up, d outward."""

    def __init__(self, nx, ny, coord):
        self.n = np.array([nx, ny, 0.0])
        self.r = np.array([-ny, nx, 0.0])
        self.coord = round(float(coord), 3)
        self.key = (nx, ny, self.coord)

    def pt(self, s, z, d=0.0):
        return self.r * s + self.n * (self.coord + d) + UP * z

    def pts(self, rows):
        return np.array([self.pt(*r) for r in rows])

    def box(self, g, s0, s1, z0, z1, d0, d1, mat, soft=None):
        a, b = self.pt(s0, z0, d0), self.pt(s1, z1, d1)
        g.box((a + b) / 2, np.abs(b - a), mat, soft=soft)

    def cbox(self, g, s0, s1, z0, z1, d0, d1, mat, ch=0.03):
        a, b = self.pt(s0, z0, d0), self.pt(s1, z1, d1)
        g.cbox(np.minimum(a, b), np.maximum(a, b), ch, mat)

    def moulding(self, g, s0, s1, z, profile, mat):
        """A profile of (d, z) points drawn along the wall."""
        g.prism(self.pts([(s0, z + pz, d) for d, pz in profile]), self.r * (s1 - s0), mat)

    def ring(self, g, s0, s1, z0, z1, w, d0, d1, mat):
        """A window frame in one piece."""
        v = []
        for d in (d0, d1):
            v += [self.pt(s0, z0, d), self.pt(s1, z0, d), self.pt(s1, z1, d), self.pt(s0, z1, d)]
            v += [self.pt(s0 + w, z0 + w, d), self.pt(s1 - w, z0 + w, d), self.pt(s1 - w, z1 - w, d), self.pt(s0 + w, z1 - w, d)]
        f = []
        for i in range(4):
            j = (i + 1) % 4
            f += [(8 + i, 8 + j, 12 + j, 12 + i), (j, i, 4 + i, 4 + j), (i, j, 8 + j, 8 + i), (12 + i, 12 + j, 4 + j, 4 + i)]
        g.shell(np.array(v), f, mat)


def arch_points(s0, s1, spring, top, n):
    """Points of an arch from its left to its right foot."""
    w, h = (s1 - s0) / 2, top - spring
    R = (w * w + h * h) / (2 * h)
    a = math.asin(min(w / R, 1.0))
    if h > w:
        a = math.pi - a
    t = np.linspace(-a, a, n + 1)
    p = np.stack([(s0 + s1) / 2 + R * np.sin(t), top - R + R * np.cos(t)], 1)
    p[0], p[-1], p[n // 2] = (s0, spring), (s1, spring), ((s0 + s1) / 2, top)
    return p


def merge_cells(label):
    """Greedy rectangles (i0, i1, j0, j1, label) over a 2D array of labels; -1 is empty."""
    label = label.copy()
    out = []
    for i in range(label.shape[0]):
        for j in range(label.shape[1]):
            m = label[i, j]
            if m < 0:
                continue
            j1 = j
            while j1 + 1 < label.shape[1] and label[i, j1 + 1] == m:
                j1 += 1
            i1 = i
            while i1 + 1 < label.shape[0] and (label[i1 + 1, j:j1 + 1] == m).all():
                i1 += 1
            label[i:i1 + 1, j:j1 + 1] = -1
            out.append((i, i1 + 1, j, j1 + 1, m))
    return out


def weld(polys):
    """Polygons [(points, slot, uv)] that meet along axis-parallel edges become one closed shell: every corner that lies on
    another polygon's edge is inserted there. Returns vertices, faces, slots, uvs."""
    ids, verts = {}, []

    def vid(p):
        k = tuple(np.round(p * 1000).astype(int).tolist())
        if k not in ids:
            ids[k] = len(verts)
            verts.append(p)
        return ids[k], k

    faces = [[vid(p) for p in np.asarray(pts, float)] for pts, _, _ in polys]
    lines = {}
    for k, i in ids.items():
        for a in range(3):
            lines.setdefault((a, k[(a + 1) % 3], k[(a + 2) % 3]), []).append((k[a], i))
    for v in lines.values():
        v.sort()
    F, M, T = [], [], []
    for (pts, mat, uv), q in zip(polys, faces):
        f, t = [], []
        for m in range(len(q)):
            (i, ki), (j, kj) = q[m], q[(m + 1) % len(q)]
            if i == j:
                continue
            f.append(i)
            if uv is not None:
                t.append(uv[m])
            same = [ki[a] == kj[a] for a in range(3)]
            if sum(same) == 2:
                a = same.index(False)
                lo, hi = min(ki[a], kj[a]), max(ki[a], kj[a])
                mid = [(c, v) for c, v in lines[a, ki[(a + 1) % 3], ki[(a + 2) % 3]] if lo < c < hi]
                for c, v in (mid if ki[a] < kj[a] else mid[::-1]):
                    f.append(v)
                    if uv is not None:
                        w = (c - ki[a]) / (kj[a] - ki[a])
                        t.append(np.asarray(uv[m]) * (1 - w) + np.asarray(uv[(m + 1) % len(q)]) * w)
        F.append(tuple(f))
        M.append(mat)
        T.append(t if uv is not None else None)
    return np.array(verts), F, M, T


def lines_of(values, lo, hi):
    lo, hi = round(float(lo), 3), round(float(hi), 3)
    v = sorted(set(round(float(x), 3) for x in values if lo <= round(float(x), 3) <= hi) | {lo, hi})
    return np.array(v)


class Hull:
    """The outer skin, from a height per plan cell, with openings cut into its walls."""

    def __init__(self, xs, ys, height, roof_mat, wall_mat):
        self.xs, self.ys = lines_of(xs, min(xs), max(xs)), lines_of(ys, min(ys), max(ys))
        self.height, self.roof_mat, self.wall_mat = height, roof_mat, wall_mat
        self.holes = {}
        self.splits = {}

    def opening(self, F, s0, s1, z0, z1, depth, back, uv=None, arch=0.0, seg=4, reveal=None, frame=None):
        """back: slot of the panel at the bottom of the recess; uv: (column, row, columns, rows) for glass.
        frame: (slot, width, thickness) of a window frame that steps out of the panel."""
        s0, s1, z0, z1 = (round(float(x), 3) for x in (s0, s1, z0, z1))
        self.holes.setdefault(F.key, []).append((F, s0, s1, z0, z1, depth, back, uv, arch, seg, reveal, frame))

    def split(self, F, s=(), z=()):
        a = self.splits.setdefault(F.key, ([], []))
        a[0].extend(s)
        a[1].extend(z)

    def build(self, g):
        xs, ys = self.xs, self.ys
        nx, ny = len(xs) - 1, len(ys) - 1
        H = np.zeros((nx + 2, ny + 2))
        names, polys = [], []
        roof = -np.ones((nx, ny), int)
        for i in range(nx):
            for j in range(ny):
                x, y = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
                H[i + 1, j + 1] = h = round(self.height(x, y), 3)
                if h > 0:
                    key = (self.roof_mat(x, y, h), h)
                    if key not in names:
                        names.append(key)
                    roof[i, j] = names.index(key)
        for lab, up in ((roof, True), (np.where(roof >= 0, 0, -1), False)):
            for i0, i1, j0, j1, m in merge_cells(lab):
                mat, z = names[m] if up else ("Inside", 0.0)
                p = np.array([(xs[i0], ys[j0], z), (xs[i1], ys[j0], z), (xs[i1], ys[j1], z), (xs[i0], ys[j1], z)])
                polys.append((p if up else p[::-1], mat, None))
        planes = {}
        for i in range(nx + 1):
            for j in range(ny):
                a, b = H[i, j + 1], H[i + 1, j + 1]
                if a != b:
                    F = Face(1 if a > b else -1, 0, xs[i] if a > b else -xs[i])
                    s = sorted((ys[j] * F.r[1], ys[j + 1] * F.r[1]))
                    planes.setdefault(F.key, (F, []))[1].append((s[0], s[1], min(a, b), max(a, b)))
        for i in range(nx):
            for j in range(ny + 1):
                a, b = H[i + 1, j], H[i + 1, j + 1]
                if a != b:
                    F = Face(0, 1 if a > b else -1, ys[j] if a > b else -ys[j])
                    s = sorted((xs[i] * F.r[0], xs[i + 1] * F.r[0]))
                    planes.setdefault(F.key, (F, []))[1].append((s[0], s[1], min(a, b), max(a, b)))
        for key, (F, rects) in planes.items():
            holes = self.holes.pop(key, [])
            more = self.splits.get(key, ([], []))
            R = np.array(rects)
            ss = lines_of(list(R[:, 0]) + list(R[:, 1]) + [x for h in holes for x in h[1:3]] + more[0], R[:, 0].min(), R[:, 1].max())
            zz = lines_of(list(R[:, 2]) + list(R[:, 3]) + [x for h in holes for x in h[3:5]] + more[1], R[:, 2].min(), R[:, 3].max())
            sm, zm = (ss[1:] + ss[:-1]) / 2, (zz[1:] + zz[:-1]) / 2
            lab = -np.ones((len(sm), len(zm)), int)
            mats = []
            for s0, s1, z0, z1 in rects:
                for i in np.nonzero((sm > s0) & (sm < s1))[0]:
                    for j in np.nonzero((zm > z0) & (zm < z1))[0]:
                        m = self.wall_mat(*F.pt(sm[i], zm[j], -0.05))
                        if m not in mats:
                            mats.append(m)
                        lab[i, j] = mats.index(m)
            for h in holes:
                i, j = (sm > h[1]) & (sm < h[2]), (zm > h[3]) & (zm < h[4])
                if (lab[np.ix_(i, j)] < 0).any():
                    raise ValueError("opening off the wall or overlapping: %s %s" % (key, h[1:5]))
                lab[np.ix_(i, j)] = -1
            for i0, i1, j0, j1, m in merge_cells(lab):
                polys.append((F.pts([(ss[i0], zz[j0]), (ss[i1], zz[j0]), (ss[i1], zz[j1]), (ss[i0], zz[j1])]), mats[m], None))
            for _, s0, s1, z0, z1, depth, back, uv, arch, seg, reveal, frame in holes:
                wall = self.wall_mat(*F.pt((s0 + s1) / 2, z1 + 0.02, -0.05))
                rim = [(s0, z0), (s1, z0)]
                if arch:
                    top = arch_points(s0, s1, z1 - arch, z1, seg)
                    rim += [tuple(p) for p in top[::-1]]
                    half = seg // 2
                    polys.append((F.pts([(s0, z1)] + [tuple(p) for p in top[:half + 1]]), wall, None))
                    polys.append((F.pts([(s1, z1)] + [tuple(p) for p in top[half:]]), wall, None))
                else:
                    rim += [(s1, z1), (s0, z1)]
                front = depth - (frame[2] if frame else 0.0)
                m = len(rim)
                for k in range(m):
                    a, b = rim[k], rim[(k + 1) % m]
                    polys.append((F.pts([(*a, 0), (*a, -front), (*b, -front), (*b, 0)][::-1]), reveal or wall, None))
                if frame:
                    cs, cz = (s0 + s1) / 2, (z0 + z1) / 2
                    ks, kz = 1 - 2 * frame[1] / (s1 - s0), 1 - 2 * frame[1] / (z1 - z0)
                    pane = [(cs + (s - cs) * ks, cz + (z - cz) * kz) for s, z in rim]
                    for k in range(m):
                        a, b, c, d = rim[k], rim[(k + 1) % m], pane[(k + 1) % m], pane[k]
                        polys.append((F.pts([(*a, -front), (*b, -front), (*c, -front), (*d, -front)]), frame[0], None))
                        polys.append((F.pts([(*d, -front), (*c, -front), (*c, -depth), (*d, -depth)]), frame[0], None))
                    rim = pane
                t = None
                if uv:
                    t = [(uv[0] + uv[2] * (s - s0) / (s1 - s0), uv[1] + uv[3] * (z - z0) / (z1 - z0)) for s, z in rim]
                polys.append((F.pts([(*p, -depth) for p in rim]), back, t))
        if self.holes:
            raise ValueError("openings on walls that do not exist: %s" % list(self.holes))
        v, f, m, t = weld(polys)
        g.shell(v, f, m, t)


def room(g, x0, x1, y0, y1, z0, z1, solids, mat="Inside"):
    """A closed hollow, with solid boxes (x0, x1, y0, y1) left standing from floor to ceiling."""
    xs = lines_of([v for b in solids for v in b[:2]], x0, x1)
    ys = lines_of([v for b in solids for v in b[2:]], y0, y1)
    free = np.zeros((len(xs) + 1, len(ys) + 1), int) - 1
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            x, y = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            if not any(b[0] < x < b[1] and b[2] < y < b[3] for b in solids):
                free[i + 1, j + 1] = 0
    polys = []
    for i0, i1, j0, j1, _ in merge_cells(free[1:-1, 1:-1]):
        for z in (z0, z1):
            polys.append((np.array([(xs[i0], ys[j0], z), (xs[i1], ys[j0], z), (xs[i1], ys[j1], z), (xs[i0], ys[j1], z)])[::1 if z == z0 else -1], mat, None))
    for i in range(1, len(xs) + 1):
        for j in range(1, len(ys) + 1):
            for di, dj in ((1, 0), (0, 1)):
                a, b = free[i - di, j - dj], free[i, j]
                if a == b:
                    continue
                if di:
                    p = [(xs[i - 1], ys[j - 1], z0), (xs[i - 1], ys[j], z0), (xs[i - 1], ys[j], z1), (xs[i - 1], ys[j - 1], z1)]
                    turn = b == 0
                else:
                    p = [(xs[i - 1], ys[j - 1], z0), (xs[i], ys[j - 1], z0), (xs[i], ys[j - 1], z1), (xs[i - 1], ys[j - 1], z1)]
                    turn = a == 0
                polys.append((np.array(p)[::1 if turn else -1], mat, None))
    v, f, m, t = weld(polys)
    g.shell(v, f, m, t, void=True)


# ------------------------------------------------------------------------------------------------ parts of buildings
_TEXT = {}


def text_mesh(text, bold):
    if (text, bold) not in _TEXT:
        cu = bpy.data.curves.new("t", "FONT")
        cu.body, cu.align_x, cu.align_y, cu.extrude, cu.resolution_u, cu.offset, cu.space_character = text, "CENTER", "CENTER", 0.5, 2, bold, 1.12
        ob = bpy.data.objects.new("t", cu)
        bpy.context.collection.objects.link(ob)
        me = bpy.data.meshes.new_from_object(ob)
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
        bmesh.ops.dissolve_limit(bm, angle_limit=0.02, verts=bm.verts, edges=bm.edges)
        bmesh.ops.triangulate(bm, faces=bm.faces)
        if any(len(e.link_faces) != 2 for e in bm.edges):
            raise ValueError("letters of %r are not closed" % text)
        bm.verts.index_update()
        _TEXT[text, bold] = (np.array([v.co for v in bm.verts]), [tuple(v.index for v in f.verts) for f in bm.faces])
        bpy.data.objects.remove(ob)
    return _TEXT[text, bold]


def letters(g, F, text, s, z, height, d, mat, width=None, thick=0.06, bold=0.0):
    """Solid letters standing on a wall plane, centred on (s, z)."""
    v, f = text_mesh(text, bold)
    lo, hi = v.min(0), v.max(0)
    k = height / (hi[1] - lo[1])
    kx = min(k, width / (hi[0] - lo[0])) if width else k
    c = (lo + hi) / 2
    g.shell(np.array([F.pt(s + (p[0] - c[0]) * kx, z + (p[1] - c[1]) * k, d + (p[2] + 0.5) * thick) for p in v]), f, mat)


def fire_escape(g, F, s0, s1, levels, iron, roof=None, drop=2.4, flip=0, soft=1.0):
    """Balconies at the given heights with zigzag stairs, brackets, a drop ladder and a goose-neck ladder to the roof."""
    D = 1.2                                               # depth of a balcony
    lane = (0.60, 1.10)                                   # the stairs run in the outer half

    def bar(p, q, a, b, up=UP):
        m, n = (min(1.0, max(0.0, e[2]) / D) * soft for e in (p, q))
        g.bar(F.pt(*p), F.pt(*q), a, b, iron, up=up, soft=[m, n, n, m, m, n, n, m])

    for k, z in enumerate(levels):
        side = (k + flip) % 2                              # the hole for the stair from below is at this end
        run = 0.0
        if k:
            run = min(0.70 * (z - levels[k - 1]), s1 - s0 - 1.3)
        a, b = s0, s1
        for d in (0.10, 0.25, 0.40, 0.55):           # grating, close to the wall
            bar((a, z, d), (b, z, d), 0.05, 0.035)
        ha, hb = (a, a + 1.0 + 0.45 * run) if side == 0 else (b - 1.0 - 0.45 * run, b)
        for d in (0.72, 0.88, 1.04):                 # and beside the stair hole
            if k == 0:
                bar((a, z, d), (b, z, d), 0.05, 0.035)
            elif side == 0:
                bar((hb, z, d), (b, z, d), 0.05, 0.035)
            else:
                bar((a, z, d), (ha, z, d), 0.05, 0.035)
        for s in (a, b):
            bar((s, z - 0.02, -0.05), (s, z - 0.02, D), 0.05, 0.10)
        bar((a, z - 0.02, D), (b, z - 0.02, D), 0.05, 0.12)
        n = max(2, int(round((b - a) / 2.0)))
        for i in range(n + 1):                             # brackets under it
            s = a + 0.08 + (b - a - 0.16) * i / n
            bar((s, z - 0.05, -0.05), (s, z - 0.05, D), 0.045, 0.06)
            bar((s, z - 0.95, -0.04), (s, z - 0.06, D * 0.85), 0.045, 0.045, up=F.r)
        for h, t in ((0.98, 0.05), (0.50, 0.03)):   # railing
            bar((a, z + h, D), (b, z + h, D), t, t)
            for s in (a, b):
                bar((s, z + h, -0.03), (s, z + h, D), t, t)
        m = int(round((b - a) / 0.34))
        for i in range(m + 1):
            s = a + (b - a) * i / m
            t = 0.055 if i % 5 == 0 or i == m else 0.026
            bar((s, z - 0.05, D), (s, z + 1.0, D), t, t, up=F.r)
        for s in (a, b):
            for d in (0.4, 0.8):
                bar((s, z, d), (s, z + 1.0, d), 0.026, 0.026, up=F.r)
        if k:                                              # stair up from the balcony below
            zb = levels[k - 1]
            top = a + 0.45 if side == 0 else b - 0.45
            sgn = 1 if side == 0 else -1
            foot = top + sgn * run
            for d in lane:
                bar((foot, zb, d), (top, z + 0.02, d), 0.035, 0.17)
                bar((foot, zb + 0.85, d), (top, z + 0.87, d), 0.035, 0.035)
                bar((foot, zb, d), (foot, zb + 0.87, d), 0.035, 0.035, up=F.r)
            steps = int(round((z - zb) / 0.30))
            for i in range(1, steps):
                t = i / steps
                at = foot + (top - foot) * t, zb + (z - zb) * t
                bar((*at, lane[0]), (*at, lane[1]), 0.20, 0.03)

    def ladder(s, za, zb, d, goose=False):
        for e in (-0.22, 0.22):
            bar((s + e, za, d), (s + e, zb, d), 0.045, 0.045, up=F.r)
            if goose:
                bar((s + e, zb - 0.03, d + 0.02), (s + e, zb - 0.03, -0.45), 0.045, 0.045)
                bar((s + e, zb, -0.42), (s + e, roof - 1.15, -0.42), 0.045, 0.045, up=F.r)
        for i in range(1, int((zb - za) / 0.33) + 1):
            z = za + i * 0.33 - 0.05
            bar((s - 0.22, z, d), (s + 0.22, z, d), 0.03, 0.03)

    end = s1 - 0.75 if flip == 0 else s0 + 0.75
    ladder(end, drop, levels[0] + 0.95, D - 0.04)
    if roof:
        side = (len(levels) + flip) % 2
        ladder(s0 + 0.5 if side == 0 else s1 - 0.5, levels[-1], roof + 0.85, D - 0.06, goose=True)


def water_tank(g, x, y, z, r, h, leg, P, seed=0):
    """A wooden tank on a steel stand: staves, hoops that sit closer near the bottom, a pointed roof."""
    turn = np.random.default_rng(seed).uniform(-12, 12)
    R = rot(0, 0, turn)
    t = Geo()
    e = r * 0.78
    for sx in (-1, 1):
        for sy in (-1, 1):
            t.box((sx * e, sy * e, leg / 2 - 0.1), (0.20, 0.20, leg + 0.2), P["iron"])
            t.box((sx * e, sy * e, 0.02), (0.55, 0.55, 0.16), P["stone"])
    for a in range(4):
        q = rot(0, 0, 90 * a)
        for z0, z1 in ((0.25, leg - 0.25), (leg - 0.25, 0.25)):
            t.bar(q @ (-e, -e, z0), q @ (e, -e, z1), 0.05, 0.09, P["iron"])
        t.bar(q @ (-e - 0.2, -e, leg - 0.12), q @ (e + 0.2, -e, leg - 0.12), 0.14, 0.26, P["iron"])
        t.bar(q @ (-e, -e, leg * 0.5), q @ (e, -e, leg * 0.5), 0.08, 0.10, P["iron"])
    n = 7
    for i in range(n):
        u = (i - (n - 1) / 2) * 2 * r / n
        t.box((u, 0, leg + 0.10), (0.16, 2 * math.sqrt(max(r * r * 1.08 - u * u, 0.3)), 0.24), P["wood"])
    b = leg + 0.20
    sides = 24
    t.lathe((0, 0, b), [(r, 0), (r * 0.965, h)], sides, P["wood"], smooth=False)
    k = 9
    for i in range(k):
        q = (i + 0.35) / k
        zz = h * (0.55 * q + 0.42 * q * q) + 0.05
        rr = r * (1 - 0.035 * zz / h)
        t.lathe((0, 0, b + zz), [(rr - 0.03, -0.045), (rr + 0.045, 0.0), (rr - 0.03, 0.045)], sides, P["iron"], smooth=False)
        a = 2 * math.pi * ((i * 5 % sides) + 0.5) / sides  # the lug that tightens the hoop
        t.box((math.cos(a) * (rr + 0.04), math.sin(a) * (rr + 0.04), b + zz), (0.14, 0.22, 0.12), P["iron"], rot(0, 0, math.degrees(a)))
    top = b + h
    t.lathe((0, 0, top), [(r * 0.90, -0.12), (r * 1.10, -0.10), (r * 1.10, 0.0), (r * 0.30, r * 0.62), (0, r * 0.74)], sides, P["roof"], smooth=False)
    t.lathe((0, 0, top + r * 0.60), [(0.22, 0), (0.26, 0.28), (0.40, 0.30), (0, 0.55)], 8, P["iron"])
    t.box((r * 0.55, 0, top + r * 0.36), (0.8, 0.7, 0.12), P["wood"], rot(0, 40, 0))
    for d in (-0.22, 0.22):                                # ladder up the side
        t.bar((r + 0.16, d, 0), (r + 0.16, d, top + 0.35), 0.05, 0.05, P["iron"], up=(1, 0, 0))
    for i in range(int((top - 0.1) / 0.38)):
        t.bar((r + 0.16, -0.22, 0.3 + i * 0.38), (r + 0.16, 0.22, 0.3 + i * 0.38), 0.035, 0.035, P["iron"])
    for zz in (b + 0.6, b + h * 0.8):
        t.bar((r - 0.1, 0, zz), (r + 0.18, 0, zz), 0.46, 0.05, P["iron"])
    t.tube([(0, 0, -0.1), (0, 0, leg + 0.25)], 0.17, 8, P["iron"])
    t.tube([(-0.5, 0.3, -0.1), (-0.5, 0.3, leg + 0.25)], 0.07, 6, P["iron"])
    g.merge(t, R, (x, y, z))
    return top + r * 0.74 + 0.5


def chimney(g, x, y, z, w, l, h, brick, stone, pots=2, along="x"):
    a, b = (l, w) if along == "x" else (w, l)
    g.box((x, y, z + h / 2 - 0.1), (a, b, h + 0.1), brick)
    for i, e in enumerate((0.06, 0.12)):
        g.box((x, y, z + h - 0.42 + i * 0.14), (a + 2 * e, b + 2 * e, 0.15), brick)
    g.cbox((x - a / 2 - 0.16, y - b / 2 - 0.16, z + h - 0.16), (x + a / 2 + 0.16, y + b / 2 + 0.16, z + h + 0.02), 0.03, stone)
    for i in range(pots):
        o = ((i + 0.5) / pots - 0.5) * l * 0.85
        px, py = (x + o, y) if along == "x" else (x, y + o)
        g.lathe((px, py, z + h - 0.05), [(0.20, 0), (0.15, 0.55), (0.21, 0.62), (0.17, 0.74)], 7, brick, smooth=False)


def aerial(g, x, y, z, h, turn, mat):
    """A comb-shaped TV aerial."""
    t = Geo()
    t.tube([(0, 0, -0.1), (0, 0, h)], 0.035, 5, mat)
    t.bar((-0.9, 0, h - 0.1), (0.9, 0, h - 0.1), 0.035, 0.035, mat)
    for i in range(7):
        e = 0.75 - 0.07 * i
        t.bar((-0.85 + i * 0.28, -e, h - 0.09), (-0.85 + i * 0.28, e, h - 0.09), 0.025, 0.025, mat)
    for a in (0, 120, 240):
        q = rot(0, 0, a) @ (0.9, 0, 0)
        t.bar((0, 0, h * 0.6), (q[0], q[1], -0.05), 0.018, 0.018, mat)
    g.merge(t, rot(0, 0, turn), (x, y, z))


def vent(g, x, y, z, r, h, mat):
    g.lathe((x, y, z - 0.1), [(r * 1.5, 0), (r, 0.22), (r, h), (r * 1.8, h + 0.06), (0, h + 0.15 + r * 0.8)], 7, mat)


def goose_vent(g, x, y, z, r, h, turn, mat):
    d = rot(0, 0, turn) @ (1, 0, 0)
    p = np.array([x, y, z])
    g.tube([p - (0, 0, 0.1), p + (0, 0, h), p + (0, 0, h + 0.3) + d * 0.12, p + (0, 0, h + 0.42) + d * 0.4, p + (0, 0, h + 0.25) + d * 0.7], r, 8, mat)


def condenser(g, x, y, z, turn, P, s=1.0):
    """A cooling unit on two rails."""
    t = Geo()
    for e in (-0.45, 0.45):
        t.box((0, e, 0.08), (1.5, 0.12, 0.3), P["iron"])
    t.cbox((-0.7, -0.6, 0.2), (0.7, 0.6, 1.35), 0.04, P["trim"])
    t.lathe((0, 0, 1.3), [(0.48, 0), (0.48, 0.14), (0.40, 0.14), (0.40, 0.09), (0.0, 0.09)], 12, P["iron"])
    for i in range(4):
        t.box((0, 0.6, 0.42 + i * 0.22), (1.2, 0.05, 0.05), P["iron"])
        t.box((0.7, 0, 0.42 + i * 0.22), (0.05, 1.0, 0.05), P["iron"])
    g.merge(t, rot(0, 0, turn), (x, y, z), s)


def skylight(g, x, y, z, a, b, P, col):
    """A pitched glass roof on a curb."""
    g.box((x, y, z + 0.18), (a + 0.24, b + 0.24, 0.56), P["trim"])
    h = 0.45 + b * 0.28
    z0 = z + 0.44
    v = np.array([(x - a / 2, y - b / 2, z0), (x + a / 2, y - b / 2, z0), (x + a / 2, y + b / 2, z0), (x - a / 2, y + b / 2, z0),
                  (x - a / 2 + 0.2, y, z0 + h), (x + a / 2 - 0.2, y, z0 + h)])
    f = [(0, 1, 5, 4), (2, 3, 4, 5), (1, 2, 5), (3, 0, 4), (3, 2, 1, 0)]
    n = max(2, round(a / 0.8))
    uv = [[(col, 0), (col + n, 0), (col + n, 1), (col, 1)], [(col + 20, 0), (col + 20 + n, 0), (col + 20 + n, 1), (col + 20, 1)], None, None, None]
    g.shell(v, f, ["Glass", "Glass", P["trim"], P["trim"], "Inside"], uv)
    for i in range(n + 1):
        s = i / n
        e = np.array([x - a / 2 + a * s, 0, 0])
        r = np.array([x - a / 2 + 0.2 + (a - 0.4) * s, y, z0 + h])
        for sy in (-1, 1):
            g.bar(e + (0, y + sy * b / 2, z0), r, 0.05, 0.06, P["trim"])
    g.bar((x - a / 2 + 0.1, y, z0 + h), (x + a / 2 - 0.1, y, z0 + h), 0.14, 0.12, P["trim"])


CORNICE = [(-0.12, -1.50), (0.14, -1.50), (0.16, -1.36), (0.07, -1.30), (0.07, -0.66), (0.20, -0.58), (0.22, -0.46), (0.74, -0.40),
           (0.76, -0.28), (0.86, -0.20), (0.96, -0.04), (0.96, 0.06), (-0.12, 0.16)]
BRACKET = [(-0.05, -1.34), (0.14, -1.30), (0.20, -1.12), (0.18, -0.92), (0.30, -0.76), (0.52, -0.66), (0.68, -0.56), (0.70, -0.36), (-0.05, -0.36)]


def cornice(g, F, s0, s1, z, mat, k=1.0, step=1.05, dentils=True, big=True):
    """A pressed-metal cornice with brackets; z is its top."""
    F.moulding(g, s0, s1, z, [(d * k if d > 0 else d, h * k) for d, h in CORNICE], mat)
    n = max(2, int(round((s1 - s0 - 0.5) / step)))
    B = [(d * k if d > 0 else d, h * k) for d, h in BRACKET]
    for i in range(n + 1):
        s = s0 + 0.25 + (s1 - s0 - 0.5) * i / n
        end = big and i in (0, n)
        w = 0.17 if end else 0.10
        prof = [(d * 1.12, h * 1.22 + 0.06) if end else (d, h) for d, h in B]
        F.moulding(g, s - w * k, s + w * k, z, prof, mat)
        if i < n:
            t = (s1 - s0 - 0.5) / n
            F.box(g, s + 0.28 * k, s + t - 0.28 * k, z - 1.18 * k, z - 0.78 * k, 0.0, 0.10 * k, mat)
    if dentils:
        m = int((s1 - s0 - 0.3) / 0.46)
        for i in range(m):
            s = s0 + 0.2 + (s1 - s0 - 0.4) * (i + 0.5) / m
            F.box(g, s - 0.11, s + 0.11, z - 0.58 * k, z - 0.44 * k, 0.1, 0.34 * k, mat)


def ac_unit(g, F, s, z, P):
    F.box(g, s - 0.34, s + 0.34, z, z + 0.42, -0.25, 0.38, P["iron2"])
    for i in range(3):
        F.box(g, s - 0.29, s + 0.29, z + 0.08 + 0.11 * i, z + 0.12 + 0.11 * i, 0.3, 0.41, P["iron"])
    g.bar(F.pt(s, z - 0.35, -0.03), F.pt(s, z + 0.03, 0.33), 0.04, 0.04, P["iron"], up=F.r)


def awning(g, F, s0, s1, z, P, depth=1.25, drop=0.85, stripes=True):
    """Striped canvas over a frame. z is the top edge."""
    n = max(2, int(round((s1 - s0) / 0.42)))
    for i in range(n):
        a, b = s0 + (s1 - s0) * i / n, s0 + (s1 - s0) * (i + 1) / n
        m = P["stone"] if stripes and i % 2 else P["trim"]
        lap = 0.0 if i % 2 else 0.004
        prof = [(-0.05, 0.0 + lap), (0.0, 0.02 + lap), (depth + lap, -drop + lap), (depth + lap, -drop - 0.26), ((depth - 0.03), -drop - 0.26), (depth - 0.03, -drop - 0.03), (-0.05, -0.05)]
        F.moulding(g, a, b, z, prof, m)
    for s in (s0 + 0.05, s1 - 0.05):
        g.bar(F.pt(s, z - drop - 0.05, -0.04), F.pt(s, z - drop - 0.05, depth - 0.01), 0.035, 0.035, P["iron"])


def lantern(g, F, s, z, P):
    """A wall lamp on a curved arm."""
    g.tube([F.pt(s, z, -0.03), F.pt(s, z + 0.22, 0.18), F.pt(s, z + 0.25, 0.40), F.pt(s, z + 0.12, 0.46)], 0.025, 5, P["iron"])
    c = F.pt(s, z - 0.16, 0.46)
    g.lathe(c, [(0.10, -0.12), (0.13, 0.12)], 6, P["light"], smooth=False)
    g.lathe(c, [(0.17, 0.11), (0.06, 0.26), (0, 0.32)], 6, P["iron"], smooth=False)


class Building:
    """Collects the shells of one building and what the damage needs to know about it."""

    def __init__(self, name, kind, P, seed):
        self.name, self.kind, self.P = name, kind, P
        self.g = Geo()
        self.rng = np.random.default_rng(seed)
        self.windows = []                                  # (Face, s0, s1, z0, z1, arch) that can be blown out
        self.slabs = []                                    # heights of floor tops
        self.col = 0
        self.hull = None

    def columns(self):
        """A fresh block of glass column numbers for another facade."""
        self.col += 100
        return self.col

    def window(self, F, s, z, w, h, col, row, style="flat", depth=0.24, arch=0.0, frame=None, sill=True, bars=1, mullions=0, plain=False):
        """A sash window. z is the sill height."""
        g, P = self.g, self.P
        s0, s1 = s - w / 2, s + w / 2
        fm = frame or P["frame"]
        self.hull.opening(F, s0, s1, z, z + h, depth, "Glass", (col, row, 1, 1), arch=arch, frame=None if plain else (fm, 0.075, 0.10))
        self.windows.append((F, s0, s1, z, z + h, arch))
        for i in range(bars):
            zz = z + (h - arch) * (i + 1) / (bars + 1)
            F.box(g, s0 - 0.01, s1 + 0.01, zz - 0.035, zz + 0.035, -depth - 0.03, -depth + 0.075, fm)
        for i in range(mullions):
            ss = s0 + w * (i + 1) / (mullions + 1)
            F.box(g, ss - 0.03, ss + 0.03, z, z + h - 0.02, -depth - 0.03, -depth + 0.065, fm)
        if sill:
            F.moulding(g, s0 - 0.12, s1 + 0.12, z, [(-depth - 0.02, -0.16), (0.10, -0.16), (0.12, -0.04), (0.10, 0.0), (-depth - 0.02, 0.04)], P["stone"])
        t = z + h
        if style == "flat":
            F.box(g, s0 - 0.16, s1 + 0.16, t + 0.005, t + 0.27, -0.1, 0.045, P["stone"])
        elif style == "hood":
            F.box(g, s0 - 0.14, s1 + 0.14, t + 0.005, t + 0.24, -0.1, 0.06, P["stone"])
            F.moulding(g, s0 - 0.24, s1 + 0.24, t + 0.24, [(-0.05, -0.02), (0.10, -0.02), (0.20, 0.08), (0.20, 0.13), (-0.05, 0.18)], P["stone"])
            if row == 1:
                for e in (s0 - 0.07, s1 + 0.07):
                    F.box(g, e - 0.07, e + 0.07, t - 0.10, t + 0.225, -0.05, 0.12, P["stone"])
        elif style == "peak":
            F.box(g, s0 - 0.16, s1 + 0.16, t + 0.005, t + 0.20, -0.1, 0.06, P["stone"])
            g.prism(F.pts([(s0 - 0.24, t + 0.19, -0.05), (s1 + 0.24, t + 0.19, -0.05), (s1 + 0.24, t + 0.27, -0.05), (s, t + 0.50, -0.05), (s0 - 0.24, t + 0.27, -0.05)]),
                    F.n * 0.21, P["stone"])
        elif style == "arch":
            self.archivolt(F, s0, s1, t - arch, t, 0.26, 0.06, P["stone"], key=True)

    def archivolt(self, F, s0, s1, spring, top, w, d, mat, key=False, seg=4):
        """A stone band over an arch."""
        inner = arch_points(s0, s1, spring, top, seg)
        c = np.array([(s0 + s1) / 2, spring - 0.5 * (s1 - s0) * 0.2])
        outer = inner + unit(inner - c) * w
        v, f = [], []
        for e in (-0.08, d):
            v += [F.pt(*p, e) for p in inner] + [F.pt(*p, e) for p in outer]
        n = seg + 1
        for i in range(seg):
            a, b = i, i + 1
            f += [(2 * n + a, 2 * n + b, 3 * n + b, 3 * n + a), (b, a, n + a, n + b), (a, b, 2 * n + b, 2 * n + a), (n + b, n + a, 3 * n + a, 3 * n + b)]
        f += [(0, 2 * n, 3 * n, n), (seg, n + seg, 3 * n + seg, 2 * n + seg)]
        # Lift it a hair off the opening's edge, so that it does not share its plane.
        self.g.shell(np.array(v), f, mat)
        if key:
            s = (s0 + s1) / 2
            self.g.prism(F.pts([(s - 0.09, top - 0.03, -0.05), (s + 0.09, top - 0.03, -0.05), (s + 0.14, top + w + 0.06, -0.05), (s - 0.14, top + w + 0.06, -0.05)]),
                         F.n * (d + 0.10), mat)

    def door(self, F, s, z, w, h, col, depth=0.45, arch=0.0, leaf=None):
        """A panelled door with a fanlight."""
        g, P = self.g, self.P
        s0, s1 = s - w / 2, s + w / 2
        leaf = leaf or P["trim"]
        self.hull.opening(F, s0, s1, z, z + h, depth, "Glass", (col, 0, 1, 1), arch=arch)
        t = z + h - max(arch, 0.55)
        F.box(g, s0 - 0.02, s1 + 0.02, z - 0.02, t, -depth - 0.03, -depth + 0.10, leaf)
        for e in (-1, 1):
            c = s + e * w / 4
            for a, b in ((0.18, 0.42), (0.48, 0.92)):
                F.box(g, c - w / 4 + 0.13, c + w / 4 - 0.10, z + (t - z) * a, z + (t - z) * b, -depth, -depth + 0.13, leaf)
        F.box(g, s - 0.02, s + 0.02, z, t, -depth, -depth + 0.13, P["iron"])
        F.box(g, s0 - 0.02, s1 + 0.02, t - 0.06, t + 0.06, -depth - 0.03, -depth + 0.18, leaf)


# ------------------------------------------------------------------------------------------------ tenements
def shopfront(b, F, s0, s1, top, col, sign, rng, cover, paint):
    """Glass between iron posts, a base, a sign with letters and an awning, blind or roller shutter."""
    g, P = b.g, dict(b.P, trim=b.P[paint])
    n = max(2, int(round((s1 - s0) / 1.7)))
    dep = 0.42
    b.hull.opening(F, s0, s1, 0.12, top, dep, "Glass", (col, 0, n, 1), reveal=P["trim"])
    door = int(rng.integers(0, n))
    for i in range(n + 1):
        s = s0 + (s1 - s0) * i / n
        F.box(g, s - 0.06, s + 0.06, 0.05, top + 0.05, -dep - 0.03, -dep + 0.16, P["trim"])
    for i in range(n):
        a, c = s0 + (s1 - s0) * i / n, s0 + (s1 - s0) * (i + 1) / n
        if i == door:
            F.ring(g, a + 0.05, c - 0.05, 0.10, 2.35, 0.13, -dep - 0.02, -dep + 0.10, P["iron"])
            F.box(g, a + 0.05, c - 0.05, 0.85, 0.98, -dep - 0.02, -dep + 0.12, P["iron"])
        else:
            F.box(g, a, c, 0.05, 0.72, -dep - 0.03, -dep + 0.22, P["trim"])
            F.box(g, a + 0.18, c - 0.18, 0.22, 0.60, -dep, -dep + 0.26, P["trim"])
    F.box(g, s0, s1, 2.38, 2.50, -dep - 0.03, -dep + 0.14, P["trim"])
    for s in (s0 - 0.16, s1 + 0.16):                       # iron pilasters
        F.cbox(g, s - 0.17, s + 0.17, -0.0, top + 0.06, -0.08, 0.14, P["trim"], 0.025)
        F.box(g, s - 0.21, s + 0.21, 0.0, 0.42, -0.08, 0.18, P["trim"])
        F.box(g, s - 0.21, s + 0.21, top - 0.20, top + 0.02, -0.08, 0.19, P["trim"])
    F.moulding(g, s0 - 0.36, s1 + 0.36, top, [(-0.08, 0.0), (0.16, 0.0), (0.18, 0.70), (0.26, 0.76), (0.34, 0.88), (0.34, 0.94), (-0.08, 1.0)], P["trim"])
    text, lit = sign
    letters(g, F, text, (s0 + s1) / 2, top + 0.36, 0.42, 0.145, P["light"] if lit else P["stone"], width=(s1 - s0) * 0.86)
    if cover == "awning":
        awning(g, F, s0 + 0.02, s1 - 0.02, top - 0.02, b.P, depth=1.15, drop=0.75)
    elif cover == "shutter":
        k = 13
        for i in range(k):
            z0 = 0.13 + (top - 0.13) * i / k
            F.moulding(g, s0 + 0.01, s1 - 0.01, z0, [(-0.22, 0.0), (-0.13, 0.03), (-0.10, 0.5 * top / k), (-0.13, top / k - 0.02), (-0.22, top / k + 0.004)], P["iron2"])
    else:
        for i in range(4):                                 # goose-neck lamps over the sign
            s = s0 + (s1 - s0) * (i + 0.5) / 4
            g.tube([F.pt(s, top + 0.85, 0.28), F.pt(s, top + 1.10, 0.45), F.pt(s, top + 1.05, 0.75), F.pt(s, top + 0.88, 0.80)], 0.02, 4, P["iron"])
            g.lathe(F.pt(s, top + 0.70, 0.80), [(0.17, 0), (0.05, 0.16), (0.03, 0.22)], 7, P["iron"], smooth=False)
            g.lathe(F.pt(s, top + 0.66, 0.80), [(0.0, 0), (0.09, 0.02), (0.09, 0.06)], 7, P["light"], smooth=False)


def stoop(b, F, s, w, h, run=0.27):
    """Stone steps with cheek walls and iron railings, up to a door at height h."""
    g, P = b.g, b.P
    n = int(round(h / 0.19))
    prof = [(-0.06, -h)]
    land = 0.55
    for i in range(n):
        d = land + run * (n - 1 - i)
        prof += [(d, -h + h * i / n), (d, -h + h * (i + 1) / n)]
    prof.append((-0.06, 0.0))
    F.moulding(g, s - w / 2, s + w / 2, h, prof, P["stone"])
    end = land + run * (n - 1)
    for e in (-1, 1):
        c = s + e * (w / 2 + 0.11)
        F.moulding(g, c - 0.13, c + 0.13, h, [(-0.06, -h), (end + 0.2, -h), (end + 0.2, -h + 0.45), (land, 0.24), (-0.06, 0.24)], P["stone"])
        F.cbox(g, c - 0.19, c + 0.19, 0, 1.05, end - 0.05, end + 0.33, P["stone"], 0.03)
        g.lathe(F.pt(c, 1.04, end + 0.14), [(0.16, 0), (0.07, 0.08), (0.15, 0.24), (0.10, 0.36), (0, 0.42)], 8, P["stone"])
        A, B = F.pt(c, 0.45, end + 0.1), F.pt(c, h + 0.22, land)
        C = F.pt(c, h + 0.22, 0.02)
        hi = UP * 0.72
        g.bar(A + hi, B + hi, 0.05, 0.05, P["iron"])
        g.bar(B + hi, C + hi - F.n * 0.06, 0.05, 0.05, P["iron"])
        for i in range(8):
            q = A + (B - A) * (i + 0.5) / 8
            g.bar(q - UP * 0.05, q + hi, 0.026, 0.026, P["iron"], up=F.r)
        for q in (B, C + F.n * 0.02):
            g.bar(q - UP * 0.05, q + hi, 0.045, 0.045, P["iron"], up=F.r)


def tenement(name, seed, n, H, floors, gf, P, houses, tanks, ghost, bites, cut):
    """A block of attached walk-ups: n houses along each street, back to back around light wells."""
    b = Building(name, "Tenement", P, seed)
    g, rng = b.g, b.rng
    W, D = 44.0, 32.0
    bounds = [-W / 2 + W * i / n for i in range(n + 1)]
    wy, wx = 3.6, 1.45                                     # half size of a light well
    para = 1.05
    HS = []
    for k, h in enumerate(houses):
        side, i = (-1, k) if k < n else (1, k - n)
        h = dict(h)
        h["side"], h["x0"], h["x1"] = side, bounds[i], bounds[i + 1]
        h["n"] = floors - h.get("less", 0)
        fh = (H - para - gf - 0.05) / floors
        h["fh"] = fh * h.get("k", 1.0)
        h["roof"] = round(gf + h["n"] * h["fh"], 3)
        h["top"] = round(min(h["roof"] + para + h.get("lift", 0.0), H), 3)
        h["levels"] = [gf + j * h["fh"] for j in range(h["n"] + 1)]
        HS.append(h)
    b.slabs = [0.3] + [gf + j * fh for j in range(floors + 1)]

    def house(x, y):
        i = min(max(int((x + W / 2) / (W / n)), 0), n - 1)
        return HS[i if y < 0 else i + n]

    def in_well(x, y, e=0.0):
        return abs(y) < wy + e and any(abs(x - c) < wx + e for c in bounds)

    well_top = gf + 0.35
    xs, ys = [], [0]
    for c in bounds:
        xs += [c, c - 0.32, c + 0.32, c - wx, c + wx, c - wx - 0.32, c + wx + 0.32]
    for s in (-1, 1):
        ys += [s * D / 2, s * (D / 2 - 0.35), s * wy, s * (wy + 0.32), s * 0.32]
    for h in HS:
        c = (h["x0"] + h["x1"]) / 2 + h.get("bulk", 0.0)
        h["bx"], h["by"] = (c - 1.3, c + 1.3), sorted((h["side"] * 5.0, h["side"] * 9.2))
        xs += h["bx"]
        ys += h["by"]
    xs = [x for x in xs if abs(x) <= W / 2]

    def height(x, y):
        if in_well(x, y):
            return well_top
        h = house(x, y)
        edge = min(x - h["x0"], h["x1"] - x) < 0.32 or abs(y) < 0.32 or abs(y) > D / 2 - 0.35 or in_well(x, y, 0.32)
        if edge:
            return h["top"]
        if h["bx"][0] < x < h["bx"][1] and h["by"][0] < y < h["by"][1]:
            return round(h["roof"] + 2.75, 3)
        return h["roof"]

    def roof_mat(x, y, z):
        h = house(x, y)
        return P["stone"] if abs(z - h["top"]) < 1e-3 and not in_well(x, y) else P["roof"]

    def wall_mat(x, y, z):
        h = house(x, y)
        front = abs(y) > D / 2 - 0.2
        if front and z < gf + 0.25 and h.get("base"):
            return P["stone"]
        return P[h["brick"]] if front or not in_well(x, y, 0.3) else P["brick1"]

    b.hull = Hull(xs, ys, height, roof_mat, wall_mat)

    for h in HS:
        F = Face(0, h["side"], D / 2)
        a, c = (h["x0"], h["x1"]) if h["side"] < 0 else (-h["x1"], -h["x0"])
        mid, w = (a + c) / 2, c - a
        col = b.columns()
        b.hull.split(F, s=[a, c], z=[gf + 0.25])
        k = h["win"]
        pitch = (w - 1.0) / k
        ww, wh = h.get("ww", 1.12), h.get("wh", 1.95)
        style, arch = h["style"], 0.28 if h["style"] == "arch" else 0.0
        span = h.get("span", 2)                            # windows behind the fire escape
        fe = h.get("fe", True)
        first = (k - span) // 2 + h.get("shift", 0)
        for j in range(h["n"]):
            zf = h["levels"][j]
            top = j == h["n"] - 1
            for i in range(k):
                s = a + 0.5 + pitch * (i + 0.5)
                st = style if not (top and h.get("toparch")) else "arch"
                b.window(F, s, zf + 0.72, ww, wh - 0.25 * top, col + i, j + 1, st, arch=0.28 if st == "arch" else 0.0, frame=P[h.get("frame", "trim")])
                covered = fe and first <= i < first + span
                if rng.random() < 0.13 and not covered:
                    ac_unit(g, F, s, zf + 0.75, P)
            if h.get("course") and j:
                F.moulding(g, a + 0.02, c - 0.02, zf + 0.50, [(-0.05, -0.05), (0.06, -0.05), (0.09, 0.02), (0.09, 0.05), (-0.05, 0.10)], P["stone"])
        if h.get("quoins"):
            for e, d in ((a, 1), (c, -1)):
                z = gf + 0.4
                i = 0
                while z < h["top"] - 1.7:
                    L = 0.62 if i % 2 else 0.38
                    lo, hi = sorted((e + d * 0.03, e + d * L))
                    F.box(g, lo, hi, z, z + 0.36, -0.05, 0.05, P["stone"])
                    z += 0.42
                    i += 1
        if h.get("piers"):
            for i in range(k + 1):
                s = min(max(a + 0.5 + pitch * i, a + 0.25), c - 0.25)
                F.box(g, s - 0.20, s + 0.20, gf + 0.55, h["top"] - 1.4, -0.05, 0.11, P[h["brick"]])
        # String course over the ground floor, then the cornice.
        F.moulding(g, a + 0.01, c - 0.01, gf + 0.25, [(-0.06, -0.12), (0.10, -0.12), (0.14, 0.0), (0.24, 0.08), (0.24, 0.14), (-0.06, 0.22)], P["stone"])
        cornice(g, F, a + 0.04, c - 0.04, h["top"], P[h.get("cap", "trim")], k=h.get("ck", 1.0), step=h.get("cs", 1.05),
                dentils=h.get("dentils", True))
        if h.get("pediment"):
            z = h["top"] + 0.08
            pw = h["pediment"]
            g.prism(F.pts([(mid - pw, z, -0.1), (mid + pw, z, -0.1), (mid + pw, z + 0.35, -0.1), (mid + pw * 0.45, z + 0.95, -0.1), (mid, z + 1.12, -0.1), (mid - pw * 0.45, z + 0.95, -0.1), (mid - pw, z + 0.35, -0.1)]),
                    F.n * 0.5, P[h.get("cap", "trim")])
            F.box(g, mid - pw * 0.55, mid + pw * 0.55, z + 0.18, z + 0.62, 0.3, 0.46, P[h.get("cap", "trim")])
        if fe:
            s0 = a + 0.5 + pitch * first + 0.12
            s1 = a + 0.5 + pitch * (first + span) - 0.12
            fire_escape(g, F, s0, s1, [z + 0.55 for z in h["levels"][:-1]], P["iron"], roof=h["top"] + 0.1, flip=h.get("flip", 0), drop=2.3)
        # Street level: a shop, and the door to the flats.
        ds = a + 1.25 if h.get("door", "l") == "l" else c - 1.25
        sa, sb = (a + 2.75, c - 0.60) if h.get("door", "l") == "l" else (a + 0.60, c - 2.75)
        if h.get("shop"):
            shopfront(b, F, sa, sb, gf - 0.95, col + 50, h["shop"], rng, h.get("cover", "awning"), h.get("paint", "trim"))
            b.door(F, ds, 0.16, 1.25, 2.75, col + 60)
            F.cbox(g, ds - 0.95, ds + 0.95, 0, 0.17, -0.05, 0.42, P["stone"], 0.03)
            F.moulding(g, ds - 0.85, ds + 0.85, 2.92, [(-0.05, 0.02), (0.12, 0.02), (0.28, 0.16), (0.28, 0.24), (-0.05, 0.34)], P["stone"])
            lantern(g, F, ds + 0.95 * (1 if h.get("door", "l") == "l" else -1), 2.45, P)
        else:
            z = 1.14
            ds = mid
            b.door(F, ds, z, 1.35, gf - z - 0.55, col + 60, arch=0.32)
            stoop(b, F, ds, 1.75, z)
            for e in (-1, 1):
                F.cbox(g, ds + e * 0.92 - 0.17, ds + e * 0.92 + 0.17, z, gf - 0.62, -0.06, 0.12, P["stone"], 0.03)
                lantern(g, F, ds + e * 1.25, 2.6, P)
            F.moulding(g, ds - 1.22, ds + 1.22, gf - 0.66, [(-0.05, 0.0), (0.14, 0.0), (0.18, 0.16), (0.36, 0.26), (0.36, 0.34), (-0.05, 0.42)], P["stone"])
            m = max(1, int((mid - 1.6 - a) / 2.0))
            for e in (-1, 1):
                for i in range(m):
                    s = mid + e * (2.35 + i * (w / 2 - 2.5) / m)
                    b.window(F, s, 1.35, 1.12, 1.75, col + 70 + i + 10 * (e > 0), 0, "flat")
                    for q in range(5):                     # iron bars
                        g.bar(F.pt(s - 0.42 + q * 0.21, 1.36, -0.08), F.pt(s - 0.42 + q * 0.21, 3.12, -0.08), 0.025, 0.025, P["iron"], up=F.r)
                    F.box(g, s - 0.5, s + 0.5, 0.0, 0.62, -0.05, 0.05, P["stone"])
                # Area railing
                r0, r1 = sorted((mid + e * 1.35, mid + e * (w / 2 - 0.3)))
                for zz in (0.18, 0.92):
                    g.bar(F.pt(r0, zz, 1.0), F.pt(r1, zz, 1.0), 0.04, 0.04, P["iron"])
                    g.bar(F.pt(r0 if e < 0 else r1, zz, -0.03), F.pt(r0 if e < 0 else r1, zz, 1.0), 0.04, 0.04, P["iron"])
                q = int((r1 - r0) / 0.28)
                for i in range(q + 1):
                    s = r0 + (r1 - r0) * i / q
                    g.bar(F.pt(s, 0.0, 1.0), F.pt(s, 1.08, 1.0), 0.03, 0.03, P["iron"], up=F.r)
                g.box(F.pt((r0 + r1) / 2, 0.04, 0.5), np.abs(F.r * (r1 - r0) + F.n * 1.15) + UP * 0.09, P["stone"])
        if h.get("blade"):                                 # a tall sign that sticks out
            text = h["blade"]
            s = c - 0.75 if h.get("door", "l") == "l" else a + 0.75
            z1 = h["levels"][1] + 2.6
            L = 0.62 * len(text) + 0.4
            F.cbox(g, s - 0.11, s + 0.11, z1 - L, z1, 0.32, 1.12, P["trim"], 0.03)
            for zz in (z1 - 0.35, z1 - L + 0.35):
                F.box(g, s - 0.04, s + 0.04, zz - 0.04, zz + 0.04, -0.05, 0.4, P["iron"])
            for e in (-1, 1):
                S = Face(int(e * F.r[0]), int(e * F.r[1]), 0)
                S.coord = float((F.pt(s, 0, 0) @ S.n) + 0.10)
                mid_s = float(F.pt(s, 0, 0.72) @ S.r)
                for i, ch in enumerate(text):
                    letters(g, S, ch, mid_s, z1 - 0.52 - 0.62 * i, 0.46, 0.0, P["light"], width=0.5, thick=0.06)

        # Light wells and end walls.
        for e in (-1, 1):
            edge = h["x0"] if e < 0 else h["x1"]
            outer = abs(edge) > W / 2 - 0.1
            S = Face(e, 0, e * edge - wx)
            wc = b.columns()
            for j in range(h["n"]):
                s = float(S.r[1]) * h["side"] * 1.95
                b.window(S, s, h["levels"][j] + 0.85, 0.95, 1.6, wc, j + 1, "flat" if outer else None, depth=0.18, sill=outer, plain=not outer)
            if outer:
                E = Face(e, 0, W / 2)
                b.hull.split(E, z=[gf + 0.25])
                for q, yy in enumerate((6.0, 13.6) if not h.get("blank") else (6.0,)):
                    for j in range(h["n"]):
                        b.window(E, float(E.r[1]) * h["side"] * yy, h["levels"][j] + 0.75, 1.0, 1.8, wc + 2 + q, j + 1, "flat")
                        if rng.random() < 0.15:
                            ac_unit(g, E, float(E.r[1]) * h["side"] * yy, h["levels"][j] + 0.78, P)
                s = float(E.r[1]) * h["side"] * 4.4            # rain pipe
                g.tube([E.pt(s, 0.1, 0.10), E.pt(s, h["top"] - 1.2, 0.10), E.pt(s, h["top"] - 0.95, -0.1)], 0.075, 6, P["iron"])
                for j in range(h["n"]):
                    E.box(g, s - 0.12, s + 0.12, h["levels"][j] + 0.9, h["levels"][j] + 0.98, -0.03, 0.19, P["iron"])
                for j in range(1, h["n"]):                 # iron anchor plates of the floor ties
                    for yy in (8.6, 11.2):
                        c0 = E.pt(float(E.r[1]) * h["side"] * yy, h["levels"][j], 0)
                        t = Geo()
                        t.box((0, 0, 0), (0.08, 0.42, 0.09), P["iron"])
                        t.box((0, 0, 0), (0.09, 0.09, 0.42), P["iron"])
                        g.merge(t, rot(45, 0, 0), c0 + E.n * 0.01)
                if ghost.get((e, h["side"])):
                    text = ghost[e, h["side"]]
                    letters(g, E, text, float(E.r[1]) * h["side"] * 9.8, h["levels"][-2] + h["fh"] * 0.5, 1.5, -0.02, P["stone"], width=5.6, thick=0.045)

        # Rooms.
        x0 = h["x0"] + (0.72 if h["x0"] < -W / 2 + 0.1 else 0.32)
        x1 = h["x1"] - (0.72 if h["x1"] > W / 2 - 0.1 else 0.32)
        y0, y1 = sorted((h["side"] * 0.32, h["side"] * (D / 2 - 0.72)))
        cx = (h["bx"][0] + h["bx"][1]) / 2
        core = (cx - 1.2, cx + 1.2, min(h["by"]) + 0.1, max(h["by"]) - 0.1)
        for j in range(-1, h["n"]):
            z0 = h["levels"][j] if j >= 0 else 0.3
            z1 = h["levels"][j + 1] - 0.42
            sol = [core]
            if j >= 0:
                for q in (h["x0"], h["x1"]):
                    sol.append((q - wx - 0.5, q + wx + 0.5, -wy - 0.5, wy + 0.5))
            ym = sorted((h["side"] * 10.9, h["side"] * 11.08))  # partitions with door gaps
            jog = 0.35 * ((j * 7 + int(h["x0"])) % 3)
            sol.append((x0, core[0] - 0.6 - jog, *ym) if j % 2 else (core[0] + 0.2 - jog, x1 - 1.6 - jog, *ym))
            for q in (0.27, 0.73)[j % 2::2]:
                cc = x0 + (x1 - x0) * q
                sol.append((cc - 0.17, cc + 0.17, h["side"] * 13.2 - 0.17, h["side"] * 13.2 + 0.17))
            room(g, core[0] + 0.28, core[1] - 0.28, core[2] + 0.28, core[3] - 0.28, z0, z1, [])
            room(g, x0, x1, y0, y1, z0, z1, sol)
        room(g, h["bx"][0] + 0.25, h["bx"][1] - 0.25, h["by"][0] + 0.25, h["by"][1] - 0.25, h["roof"] + 0.1, h["roof"] + 2.4, [])

        # Roof.
        R = h["roof"]
        bx, by = h["bx"], h["by"]
        g.box(((bx[0] + bx[1]) / 2, (by[0] + by[1]) / 2, R + 2.78), (3.0, 4.6, 0.16), P["trim"])
        S = Face(0, h["side"], h["side"] * (max(by) if h["side"] > 0 else min(by)))
        s = float(((bx[0] + bx[1]) / 2 + 0.3) * S.r[0])
        S.ring(g, s - 0.52, s + 0.52, R, R + 2.15, 0.09, -0.05, 0.07, P["trim"])
        S.box(g, s - 0.45, s + 0.45, R - 0.02, R + 2.08, -0.05, 0.035, P["iron2"])
        yc = h["side"] * rng.uniform(11.0, 12.0)
        chimney(g, h["x0"] + (0.9 if h["x0"] > -21 else 1.1), yc, R, 0.75, 1.9, rng.uniform(2.0, 2.9), P[h["brick"]], P["stone"], 3, "y")
        if h.get("chim2", True):
            chimney(g, h["x1"] - 0.95, h["side"] * 5.6, R, 0.7, 1.3, rng.uniform(1.7, 2.4), P["brick1"], P["stone"], 2, "y")
        if h.get("sky", True):
            skylight(g, (h["x0"] + h["x1"]) / 2 + (2.9 if rng.random() < 0.5 else -2.9), h["side"] * 7.4, R, 1.7, 2.4, P, col + 80)
        for q in range(3):
            vent(g, rng.uniform(h["x0"] + 1.6, h["x1"] - 1.6), h["side"] * rng.uniform(10.6, 14.6), R, rng.uniform(0.07, 0.14), rng.uniform(0.5, 1.2), P["iron2"])
        if rng.random() < 0.8:
            aerial(g, rng.uniform(h["x0"] + 1.5, h["x1"] - 1.5), h["side"] * rng.uniform(9.8, 10.6), R, rng.uniform(2.4, 3.6), rng.uniform(0, 180), P["iron"])
        if rng.random() < 0.5:
            condenser(g, rng.uniform(h["x0"] + 2.4, h["x1"] - 2.4), h["side"] * 13.6, R, rng.uniform(-5, 5), P, 0.9)

    tiers = [[W, D, 0, H]]
    for k, r, th, leg in tanks:
        h = HS[k]
        x = (h["x0"] + h["x1"]) / 2 + h.get("tx", 2.6)
        y = h["side"] * 13.0 if not h.get("ty") else h["side"] * h["ty"]
        t = water_tank(g, x, y, h["roof"], r, th, leg, P, k)
        tiers.append([round(2.2 * r, 2), round(2.2 * r, 2), round(H, 2), round(h["roof"] + t, 2), round(x, 2), round(y, 2)])
    b.hull.build(g)
    b.info = {"name": name, "type": "Tenement", "class": "Weak", "height": H, "size": [44, 34], "cut": cut, "tiers": tiers, "holes": [[*c, *r] for c, r, _ in bites]}
    b.bites, b.joists = bites, "wood"
    return b


# ------------------------------------------------------------------------------------------------ lofts and warehouses
def iron_column(b, F, s, z0, z1, r, mat, round_=True):
    """An engaged cast-iron column or pilaster with base and capital."""
    g = b.g
    F.box(g, s - r * 1.5, s + r * 1.5, z0, z1, -0.06, 0.06, mat)
    if round_:
        h = z1 - z0
        c = F.pt(s, z0, 0.06 + r * 0.55)
        g.lathe(c, [(r * 1.4, 0), (r * 1.3, 0.18), (r * 0.98, 0.32), (r * 0.86, h - 0.40), (r * 1.55, h - 0.10)], 8, mat, phase=math.pi / 8)
        F.box(g, s - r * 1.7, s + r * 1.7, z1 - 0.11, z1 + 0.01, -0.05, 0.10 + r * 2.1, mat)
    else:
        F.box(g, s - r * 1.05, s + r * 1.05, z0 + 0.5, z1 - 0.45, 0.0, 0.12, mat)
        F.box(g, s - r * 1.75, s + r * 1.75, z0, z0 + 0.34, -0.05, 0.16, mat)
        F.moulding(g, s - r * 1.8, s + r * 1.8, z1, [(-0.05, -0.34), (0.09, -0.34), (0.13, -0.22), (0.22, -0.08), (0.22, 0.01), (-0.05, 0.01)], mat)


BAND = [(-0.06, -0.10), (0.16, -0.10), (0.18, 0.18), (0.26, 0.24), (0.38, 0.34), (0.38, 0.42), (-0.06, 0.50)]


def dock(b, F, s0, s1, h, d, P, lights=True):
    """A loading platform of iron plates with rows of glass lenses, and steps at one end."""
    g = b.g
    F.box(g, s0, s1, h - 0.16, h, -0.05, d, P["iron"])
    n = max(2, int((s1 - s0) / 2.4))
    for i in range(n + 1):
        s = s0 + 0.15 + (s1 - s0 - 0.3) * i / n
        F.box(g, s - 0.12, s + 0.12, 0.0, h - 0.1, d - 0.36, d - 0.10, P["stone"])
        if i < n:
            F.box(g, s, s + (s1 - s0 - 0.3) / n, 0.0, h - 0.1, d - 0.52, d - 0.40, P["stone"])
    if lights:                                             # vault lights: small thick lenses in rows
        m = int((s1 - s0 - 0.4) / 0.62)
        for i in range(m):
            for k in range(2):
                c = F.pt(s0 + 0.5 + i * (s1 - s0 - 1.0) / max(m - 1, 1), h, d * (0.36 + 0.36 * k))
                g.lathe(c, [(0.17, -0.03), (0.17, 0.012), (0, 0.03)], 6, P["light"] if (i * 3 + k) % 4 == 0 else P["stone"], smooth=False)
    for i in range(4):
        F.box(g, s1 - 0.02, s1 + 0.28 * (4 - i), 0.0, h * (i + 1) / 5, 0.1, d - 0.15, P["stone"])
    for zz in (0.55, 1.0):
        g.bar(F.pt(s0 + 0.05, h + zz, d - 0.05), F.pt(s0 + 2.4, h + zz, d - 0.05), 0.045, 0.045, P["iron"])
    for i in range(3):
        g.bar(F.pt(s0 + 0.05 + i * 1.17, h - 0.05, d - 0.05), F.pt(s0 + 0.05 + i * 1.17, h + 1.0, d - 0.05), 0.045, 0.045, P["iron"], up=F.r)


def canopy(b, F, s0, s1, z, d, mat, P, lamps=3):
    """A flat iron canopy hung from rods."""
    g = b.g
    g.prism(F.pts([(s0, z, -0.06), (s0, z - 0.12, d), (s0, z - 0.02, d), (s0, z + 0.10, -0.06)]), F.r * (s1 - s0), mat)
    F.box(g, s0 - 0.04, s1 + 0.04, z - 0.24, z + 0.02, d - 0.04, d + 0.04, P["iron"])
    n = max(1, int((s1 - s0) / 3.0))
    for i in range(n + 1):
        s = s0 + 0.12 + (s1 - s0 - 0.24) * i / n
        F.box(g, s - 0.04, s + 0.04, z - 0.18, z + 0.02, -0.05, d, P["iron"])
        g.bar(F.pt(s, z - 0.02, d - 0.15), F.pt(s, z + 1.5, -0.04), 0.045, 0.045, P["iron"], up=F.r)
    for i in range(lamps):
        c = F.pt(s0 + (s1 - s0) * (i + 0.5) / lamps, z - 0.30, d * 0.5)
        g.lathe(c, [(0.20, 0), (0.06, 0.14), (0.03, 0.30)], 7, P["iron"], smooth=False)
        g.lathe(c - UP * 0.05, [(0, 0), (0.10, 0.02), (0.10, 0.07)], 7, P["light"], smooth=False)


def roller_door(b, F, s, z, w, h, P, lift=0.0):
    """A corrugated roller door in a deep opening; lift: how far it is open."""
    b.hull.opening(F, s - w / 2, s + w / 2, z, z + h, 0.5, "Inside")
    g = b.g
    F.box(g, s - w / 2 - 0.01, s + w / 2 + 0.01, z + lift, z + h - 0.35, -0.48, -0.36, P["door"])
    F.box(g, s - w / 2 - 0.01, s + w / 2 + 0.01, z + h - 0.42, z + h + 0.01, -0.52, -0.12, P["iron"])
    F.box(g, s - w / 2 - 0.01, s + w / 2 + 0.01, z + lift - 0.02, z + lift + 0.10, -0.49, -0.32, P["iron"])
    for e in (-1, 1):
        F.box(g, s + e * (w / 2 - 0.05) - 0.06, s + e * (w / 2 - 0.05) + 0.06, z - 0.01, z + h, -0.52, -0.28, P["iron"])
        F.box(g, s + e * (w / 2 + 0.10) - 0.08, s + e * (w / 2 + 0.10) + 0.08, 0.0, z + 1.1, -0.08, 0.10, P["iron"])


def duct(g, pts, w, h, mat, roof):
    """Sheet-metal duct along axis-parallel points, on feet that stand on the roof."""
    for p, q in zip(pts[:-1], pts[1:]):
        p, q = np.asarray(p, float), np.asarray(q, float)
        d = unit(q - p)
        g.bar(p - d * w / 2, q + d * w / 2, w, h, mat)
        n = int(np.linalg.norm(q - p) / 1.6)
        for i in range(1, n):
            c = p + (q - p) * i / n
            g.bar(c - d * 0.03, c + d * 0.03, w + 0.10, h + 0.10, mat)
            side = np.cross(UP, d) * (w / 2 - 0.05)
            for e in (-1, 1):
                foot = c + side * e
                g.box((foot[0], foot[1], (roof - 0.05 + c[2]) / 2), (0.08, 0.08, c[2] - roof + 0.05), mat)


def big_block(b, units, gf, D, para, door_side=1):
    """Hull and rooms for units that run through from street to street. A unit: x0, x1, top, n (upper floors), front (slot)."""
    P, W = b.P, 44.0
    xs, ys = [], [0]
    for u in units:
        u["roof"] = round(u["top"] - para, 3)
        u["fh"] = (u["roof"] - gf) / u["n"]
        u["levels"] = [gf + j * u["fh"] for j in range(u["n"] + 1)]
        c = (u["x0"] + u["x1"]) / 2 + u.get("bulk", 0.0)
        u["bx"], u["by"] = (c - 2.0, c + 2.0), (-3.0, 3.4)
        xs += [u["x0"], u["x0"] + 0.36, u["x1"] - 0.36, u["x1"], *u["bx"]]
        ys += u["by"]
    ys += [-D / 2, -D / 2 + 0.4, D / 2 - 0.4, D / 2]

    def at(x):
        return next(u for u in units if u["x0"] <= x <= u["x1"])

    def height(x, y):
        u = at(x)
        if min(x - u["x0"], u["x1"] - x) < 0.36 or abs(y) > D / 2 - 0.4:
            return u["top"]
        if u["bx"][0] < x < u["bx"][1] and u["by"][0] < y < u["by"][1] and u.get("house", True):
            return round(u["roof"] + 3.4, 3)
        return u["roof"]

    def roof_mat(x, y, z):
        return P["stone"] if abs(z - at(x)["top"]) < 1e-3 else P["roof"]

    def wall_mat(x, y, z):
        u = at(x)
        return P[u["front"]] if abs(y) > D / 2 - 0.2 else P[u.get("brick", "brick1")]

    b.slabs = [0.3] + units[0]["levels"]
    b.hull = Hull(xs, ys, height, roof_mat, wall_mat)
    for u in units:
        x0 = u["x0"] + (0.75 if u["x0"] < -W / 2 + 0.1 else 0.35)
        x1 = u["x1"] - (0.75 if u["x1"] > W / 2 - 0.1 else 0.35)
        core = (u["bx"][0] + 0.1, u["bx"][1] - 0.1, u["by"][0] + 0.1, u["by"][1] - 0.1)
        nx = max(2, int(round((x1 - x0) / 5.5)))
        for j in range(-1, u["n"]):
            z0, z1 = (u["levels"][j] if j >= 0 else 0.3), u["levels"][j + 1] - 0.48
            sol = [core]
            for i in range(1, nx):
                cx = x0 + (x1 - x0) * i / nx
                for yy in (-10.4, -5.6, 6.0, 10.8):
                    if abs(yy) > 8 or not core[0] - 0.8 < cx < core[1] + 0.8:
                        sol.append((cx - 0.19, cx + 0.19, yy - 0.19, yy + 0.19))
            if j % 3 == 1:
                sol.append((x0, x0 + (x1 - x0) * 0.33, 8.0, 8.2))
            room(b.g, x0, x1, -D / 2 + 0.85, D / 2 - 0.85, z0, z1, sol)
            room(b.g, core[0] + 0.3, core[1] - 0.3, core[2] + 0.3, core[3] - 0.3, z0, z1, [])
            for yy in (-10.4, -5.6, 6.0, 10.8):            # main beams over the columns, lighter ones across them
                b.g.box(((x0 + x1) / 2, yy, z1 - 0.17), (x1 - x0 + 0.2, 0.30, 0.40), "Inside")
            m = max(4, int((x1 - x0) / 2.4))
            for i in range(m):
                cx = x0 + (x1 - x0) * (i + 0.5) / m
                b.g.box((cx, -7.7, z1 - 0.10), (0.18, D / 2 - 1.2, 0.26), "Inside")
                b.g.box((cx, 8.1, z1 - 0.10), (0.18, D / 2 - 1.8, 0.26), "Inside")
        if u.get("house", True):
            room(b.g, u["bx"][0] + 0.3, u["bx"][1] - 0.3, u["by"][0] + 0.3, u["by"][1] - 0.3, u["roof"] + 0.1, u["roof"] + 3.05, [])
            b.g.box(((u["bx"][0] + u["bx"][1]) / 2, sum(u["by"]) / 2, u["roof"] + 3.44), (4.4, 6.8, 0.18), P["trim"])
            S = Face(0, -1, -u["by"][0])
            c = (u["bx"][0] + u["bx"][1]) / 2 - 0.9
            S.ring(b.g, c - 0.55, c + 0.55, u["roof"], u["roof"] + 2.2, 0.09, -0.05, 0.07, P["trim"])
            S.box(b.g, c - 0.47, c + 0.47, u["roof"] - 0.02, u["roof"] + 2.12, -0.05, 0.035, P["iron"])
            b.hull.opening(S, c + 1.2, c + 2.3, u["roof"] + 1.2, u["roof"] + 2.2, 0.15, "Glass", (b.columns(), 30, 1, 1))


def loft(name, seed, H, floors, gf, P, units, tanks, ghost, bites, cut):
    """Cast-iron fronts on both streets: columns, very tall windows, a heavy cornice; brick at the sides."""
    b = Building(name, "Loft", P, seed)
    g, rng = b.g, b.rng
    D, W, para = 32.0, 44.0, 1.2
    big_block(b, units, gf, D, para)
    for u in units:
        k = u["bays"]
        paint = P[u["front"]]
        for side in (-1, 1):
            F = Face(0, side, D / 2)
            a, c = (u["x0"], u["x1"]) if side < 0 else (-u["x1"], -u["x0"])
            col = b.columns()
            edge = 0.55
            pitch = (c - a - 2 * edge) / k
            ww = pitch - 0.92
            for j in range(u["n"]):
                zf = u["levels"][j]
                last = j == u["n"] - 1
                z = zf + 0.80
                h = u["fh"] - (1.18 if not last else 1.70)
                arch = u["arch"] if (u["arches"] == "all" or (u["arches"] == "top" and last)) else 0.0
                for i in range(k):
                    s = a + edge + pitch * (i + 0.5)
                    b.window(F, s, z, ww, h, col + i, j + 1, None, depth=0.42, arch=arch, frame=P[u["frame"]], sill=False, bars=1, mullions=1)
                    F.box(g, s - ww / 2 - 0.03, s + ww / 2 + 0.03, z - 0.10, z + 0.005, -0.43, 0.10, paint)
                    F.box(g, s - ww / 2 + 0.12, s + ww / 2 - 0.12, zf + 0.48, z - 0.13, -0.05, 0.07, paint)
                    if arch:
                        if u["round"]:
                            b.archivolt(F, s - ww / 2, s + ww / 2, z + h - arch, z + h, 0.15, 0.09, paint, key=u["key"])
                        else:
                            F.box(g, s - 0.12, s + 0.12, z + h - 0.05, zf + u["fh"] - 0.05, -0.05, 0.15, paint)
                for i in range(k + 1):
                    s = a + edge + pitch * i
                    iron_column(b, F, s, zf + 0.42, zf + u["fh"] - (0.10 if not last else 0.5), 0.19, paint, u["round"])
                F.moulding(g, a + 0.02, c - 0.02, zf, [(d * (1.25 if j == 0 else 1), q) for d, q in BAND], paint)
            for e in (a + 0.22, c - 0.22):                 # corner piers of stacked blocks
                n = int((u["top"] - 1.8 - 0.2) / 0.62)
                for i in range(n):
                    F.box(g, e - 0.21, e + 0.21, 0.02 + i * 0.62, 0.55 + i * 0.62, -0.05, 0.10, paint)
            cornice(g, F, a + 0.03, c - 0.03, u["top"] + 0.05, paint, k=u.get("ck", 1.25), step=pitch / (2 if pitch > 2.2 else 1), dentils=True)
            m = (a + c) / 2
            if u.get("year"):
                z = u["top"] + 0.05
                g.prism(F.pts([(m - 2.6, z, -0.1), (m + 2.6, z, -0.1), (m + 2.6, z + 0.5, -0.1), (m + 1.3, z + 0.7, -0.1), (m, z + 1.75, -0.1), (m - 1.3, z + 0.7, -0.1), (m - 2.6, z + 0.5, -0.1)]),
                        F.n * 0.55, paint)
                letters(g, F, u["year"], m, z + 0.72, 0.56, 0.43, P["iron"], thick=0.08)
            # Street level: iron columns with shops, loading doors and a dock between them.
            dock_bays = u["dock"] if side < 0 else u["dock2"]
            for i in range(k + 1):
                iron_column(b, F, a + edge + pitch * i, 0.0, gf - 0.12, 0.24, paint, True)
            i = 0
            while i < k:
                s = a + edge + pitch * (i + 0.5)
                if i in dock_bays:
                    roller_door(b, F, s, 1.05, pitch - 0.75, gf - 2.0, P, lift=rng.choice([0.0, 0.0, 0.9]))
                else:
                    z, h = 0.62, gf - 1.35
                    b.hull.opening(F, s - (pitch - 0.62) / 2, s + (pitch - 0.62) / 2, z, z + h, 0.45, "Glass", (col + 50 + i, 0, 1, 1), reveal=paint)
                    F.ring(g, s - (pitch - 0.62) / 2 - 0.01, s + (pitch - 0.62) / 2 + 0.01, z - 0.01, z + h + 0.01, 0.10, -0.48, -0.34, P[u["frame"]])
                    F.box(g, s - pitch / 2 + 0.3, s + pitch / 2 - 0.3, z + h * 0.72, z + h * 0.72 + 0.09, -0.48, -0.33, P[u["frame"]])
                    if i in u["doors"]:
                        F.box(g, s - 0.72, s + 0.72, 0.02, z + h * 0.72, -0.50, -0.30, P["trim"])
                        F.box(g, s - 0.03, s + 0.03, 0.1, z + h * 0.72, -0.45, -0.27, P["iron"])
                        for e in (-1, 1):
                            F.box(g, s + e * 0.37 - 0.2, s + e * 0.37 + 0.2, 1.1, z + h * 0.66, -0.45, -0.28, P["iron"])
                        F.box(g, s - 1.0, s + 1.0, 0.0, 0.16, -0.05, 0.75, P["stone"])
                    else:
                        F.box(g, s - pitch / 2 + 0.42, s + pitch / 2 - 0.42, 0.14, z - 0.10, -0.05, 0.07, paint)
                i += 1
            if dock_bays:
                d0, d1 = a + edge + pitch * min(dock_bays) - 0.2, a + edge + pitch * (max(dock_bays) + 1) + 0.2
                dock(b, F, d0, d1, 1.05, 1.5, P)
                canopy(b, F, d0 - 0.3, d1 + 0.3, gf - 0.62, 2.3, P["trim"], P)
            if u.get("sign"):
                text, c0 = u["sign"][0 if side < 0 else 1], m + u.get("signx", 0.0) * (1 if side < 0 else -1)
                half = 0.29 * len(text) + 0.35
                F.cbox(g, c0 - half, c0 + half, gf - 0.42, gf + 0.46, 0.2, 0.50, P["iron"], 0.03)
                letters(g, F, text, c0, gf + 0.02, 0.52, 0.49, P["light"], thick=0.07)
            if u.get("fe") is not None:
                q = u["fe"] if side < 0 else k - 2 - u["fe"]
                fire_escape(g, F, a + edge + pitch * q + 0.42, a + edge + pitch * (q + 2) - 0.42, [z + 0.86 for z in u["levels"][:-1]], P["iron"], roof=u["top"] + 0.1, flip=side > 0, drop=2.6)
        # Roof.
        R = u["roof"]
        x0, x1 = u["x0"], u["x1"]
        for q in range(u.get("sky", 2)):
            skylight(g, x0 + (x1 - x0) * (0.22 + 0.56 * q), -9.0, R, 3.0, 3.2, P, b.columns())
        cx = (u["bx"][0] + u["bx"][1]) / 2
        duct(g, [(cx + 2.3, 1.0, R + 0.75), (min(x1 - 1.6, cx + 5.5), 1.0, R + 0.75), (min(x1 - 1.6, cx + 5.5), 9.9, R + 0.75)], 0.8, 0.6, P["iron"], R)
        condenser(g, min(x1 - 1.6, cx + 5.5), 11.0, R, 0, P, 1.3)
        condenser(g, cx - 4.0, 12.5, R, 90, P, 1.1)
        chimney(g, x0 + 1.0, 7.0, R, 0.8, 2.2, 2.6, P[u.get("brick", "brick1")], P["stone"], 3, "y")
        for q in range(4):
            vent(g, rng.uniform(x0 + 1.6, x1 - 1.6), rng.uniform(5.5, 14.0) * (1 if q % 2 else -1), R, rng.uniform(0.09, 0.2), rng.uniform(0.6, 1.4), P["iron"])
        aerial(g, x1 - 2.2, -12.5, R, 3.4, 30, P["iron"])
    side_walls(b, units, D, ghost, gf)
    tiers = [[W, D, 0, H]]
    if len(units) > 1:
        tiers = [[round(u["x1"] - u["x0"], 2), D, 0, u["top"], round((u["x0"] + u["x1"]) / 2, 2), 0] for u in units]
    for i, x, y, r, th, leg in tanks:
        t = water_tank(g, x, y, units[i]["roof"], r, th, leg, P, seed + i)
        tiers.append([round(2.2 * r, 2), round(2.2 * r, 2), units[i]["roof"], round(units[i]["roof"] + t, 2), x, y])
    b.hull.build(g)
    b.info = {"name": name, "type": "Loft", "class": "Weak", "height": H, "size": [44, 34], "cut": cut, "tiers": tiers, "holes": [[*c, *r] for c, r, _ in bites]}
    b.bites, b.joists = bites, "steel"
    return b


def side_walls(b, units, D, ghost, gf, style="arch", shutters=False):
    """The brick ends: a few arched windows, rain pipes, floor ties, a painted name."""
    g, P = b.g, b.P
    for e, u in ((-1, units[0]), (1, units[-1])):
        E = Face(e, 0, 22.0)
        col = b.columns()
        for i, y in enumerate((-12.6, -9.8, 0.0, 9.8, 12.6)):
            for j in range(u["n"]):
                if abs(y) == 9.8 and (j + i) % 3 == 0:
                    continue                               # bricked up long ago
                s = float(E.r[1]) * y
                b.window(E, s, u["levels"][j] + 0.85, 1.25, min(2.5, u["fh"] - 1.45), col + i, j + 1, style, arch=0.26)
                if shutters:
                    shutter_pair(b, E, s, u["levels"][j] + 0.85, 1.25, min(2.5, u["fh"] - 1.45) - 0.26, P["trim"])
        for y in (-7.4, 7.4):
            s = float(E.r[1]) * y
            g.tube([E.pt(s, 0.1, 0.11), E.pt(s, u["top"] - 1.3, 0.11), E.pt(s, u["top"] - 1.0, -0.1)], 0.085, 6, P["iron"])
            for j in range(u["n"]):
                E.box(g, s - 0.14, s + 0.14, u["levels"][j] + 0.5, u["levels"][j] + 0.6, -0.03, 0.21, P["iron"])
        for j in range(1, u["n"]):
            for y in (-11.2, -5.0, 4.8, 11.2):
                star(g, E, float(E.r[1]) * y, u["levels"][j] - 0.1, P["iron"])
        if ghost.get(e):
            lines = ghost[e]
            for i, text in enumerate(lines):
                letters(g, E, text, float(E.r[1]) * 3.7 * (1 if e > 0 else -1), u["levels"][-2] + 0.55 * u["fh"] - i * 2.4, 1.7, -0.02, P["stone"], width=5.2, thick=0.045)


def star(g, F, s, z, mat):
    """A cast star that anchors a floor tie."""
    p = [(0.30 if i % 2 == 0 else 0.13, i * math.pi / 5 + math.pi / 2) for i in range(10)]
    v = [F.pt(s + r * math.cos(a), z + r * math.sin(a), -0.02) for r, a in p] + [F.pt(s, z, 0.10), F.pt(s, z, -0.03)]
    g.shell(np.array(v), [(i, (i + 1) % 10, 10) for i in range(10)] + [((i + 1) % 10, i, 11) for i in range(10)], mat)


def shutter_pair(b, F, s, z, w, h, mat, closed=False):
    """Iron shutters, folded back on the wall or shut over the window."""
    g, rng = b.g, b.rng
    for e in (-1, 1):
        hinge = s + e * (w / 2 + 0.03)
        a = rng.uniform(4, 16) if not closed else 180 - rng.uniform(0, 5)
        x = F.r * e * math.cos(math.radians(a)) + F.n * math.sin(math.radians(a))
        o = F.pt(hinge, z, 0.03 if not closed else 0.035)
        t = np.cross(UP, x)
        R = np.stack([x, t, UP], 1)
        g.box(o + x * w / 4 + UP * h / 2, (w / 2, 0.035, h), mat, R)
        for q in (0.12, 0.5, 0.88):
            g.box(o + x * w / 4 + UP * h * q, (w / 2 - 0.04, 0.09, 0.07), mat, R)


def warehouse(name, seed, H, floors, gf, P, saw, tanks, ghost, signs, bites, cut):
    """A brick waterfront warehouse: piers, arched windows with iron shutters, roller doors on a dock, hoists."""
    b = Building(name, "Warehouse", P, seed)
    g, rng = b.g, b.rng
    D, W, para = 32.0, 44.0, 1.1
    top = H - (3.1 if saw else 0.0)
    u = dict(x0=-W / 2, x1=W / 2, top=top, n=floors, front="brick1", house=not saw, bulk=6.0)
    big_block(b, [u], gf, D, para)
    bays = 9
    pitch = (W - 1.0) / bays
    for side in (-1, 1):
        F = Face(0, side, D / 2)
        col = b.columns()
        hoist = (2, 6) if side < 0 else (4,)
        for i in range(bays + 1):                          # piers with stone caps
            s = -W / 2 + 0.5 + pitch * i
            w = 0.46 if 0 < i < bays else 0.44
            F.box(g, s - w, s + w, 0.0, top - 1.35, -0.06, 0.24, P["brick1"])
            F.box(g, s - w - 0.05, s + w + 0.05, 0.0, 0.9, -0.06, 0.32, P["stone"])
            F.cbox(g, s - w - 0.06, s + w + 0.06, top - 1.42, top - 1.20, -0.06, 0.32, P["stone"], 0.03)
        for j in range(floors):
            zf = u["levels"][j]
            h = min(2.35, u["fh"] - 1.25)
            F.moulding(g, -W / 2 + 0.02, W / 2 - 0.02, zf + 0.42, [(-0.05, -0.10), (0.07, -0.10), (0.11, 0.0), (0.11, 0.08), (-0.05, 0.15)], P["stone"])
            for i in range(bays):
                s = -W / 2 + 0.5 + pitch * (i + 0.5)
                if i in hoist:                             # loading doors one above another
                    b.hull.opening(F, s - 0.95, s + 0.95, zf + 0.14, zf + 0.75 + h, 0.40, "Inside")
                    F.box(g, s - 0.97, s + 0.97, zf + 0.12, zf + 0.77 + h, -0.43, -0.28, P["trim"])
                    F.box(g, s - 0.03, s + 0.03, zf + 0.15, zf + 0.7 + h, -0.3, -0.24, P["iron"])
                    for e in (-1, 1):
                        for q in (0.25, 0.75):
                            F.box(g, s + e * 0.48 - 0.4, s + e * 0.48 + 0.4, zf + 0.14 + (h + 0.6) * q - 0.05, zf + 0.14 + (h + 0.6) * q + 0.05, -0.3, -0.23, P["iron"])
                    F.box(g, s - 1.25, s + 1.25, zf + 0.76 + h, zf + 1.05 + h, -0.1, 0.05, P["stone"])
                    F.box(g, s - 1.1, s + 1.1, zf + 0.02, zf + 0.15, -0.38, 0.34, P["stone"])
                    continue
                for e in (-1, 1):
                    c = s + e * 0.98
                    b.window(F, c, zf + 0.75, 1.05, h, col + 2 * i + (e > 0), j + 1, "arch", arch=0.30, depth=0.30, bars=2, mullions=1 if side < 0 else 0)
                r_ = rng.random()
                for e in (-1, 1):
                    if r_ < 0.80:
                        c = s + e * 0.98
                        shut = rng.random() < 0.16
                        w = 1.05
                        hh = h - 0.30
                        for q in ((-1, 1) if shut else (e,)):
                            hinge = c + q * (w / 2 + 0.03)
                            a = rng.uniform(5, 18) if not shut else 180 - rng.uniform(0, 6)
                            x = F.r * q * math.cos(math.radians(a)) + F.n * math.sin(math.radians(a))
                            o = F.pt(hinge, zf + 0.75, 0.03)
                            R = np.stack([x, np.cross(UP, x), UP], 1)
                            g.box(o + x * w / 4 + UP * hh / 2, (w / 2, 0.035, hh), P["trim"], R)
                            for t in (0.12, 0.5, 0.88):
                                g.box(o + x * w / 4 + UP * hh * t, (w / 2 - 0.04, 0.09, 0.07), P["trim"], R)
        for i in hoist:                                    # hoist beam, pulley and hook
            s = -W / 2 + 0.5 + pitch * (i + 0.5)
            z = u["levels"][-2] + 0.75 + min(2.35, u["fh"] - 1.25) + 0.65
            beam(g, F.pt(s, z, -0.4), F.pt(s, z, 2.0), 0.24, 0.32, P["iron"])
            for e in (-1, 1):
                g.bar(F.pt(s, z - 0.12, 1.5), F.pt(s + e * 0.8, z + 0.05, -0.03), 0.06, 0.06, P["iron"])
            g.lathe(F.pt(s, z - 0.52, 1.75), [(0.10, 0), (0.17, 0.1), (0.17, 0.26), (0.08, 0.40)], 8, P["iron"])
            g.tube([F.pt(s, z - 0.45, 1.75), F.pt(s, z - 3.4, 1.75), F.pt(s, z - 3.6, 1.88), F.pt(s, z - 3.75, 1.75), F.pt(s, z - 3.6, 1.64)], 0.035, 5, P["iron"])
        # Corbelled brick and stone at the top.
        F.moulding(g, -W / 2 + 0.01, W / 2 - 0.01, top - 1.2, [(-0.05, 0.0), (0.20, 0.0), (0.20, 0.20), (0.27, 0.22), (0.27, 0.42), (-0.05, 0.42)], P["brick1"])
        n = 62
        for i in range(n):
            s = -W / 2 + 0.36 + (W - 0.72) * i / (n - 1)
            F.box(g, s - 0.17, s + 0.17, top - 0.80, top - 0.34, -0.05, 0.27, P["brick1"])
        F.moulding(g, -W / 2 + 0.01, W / 2 - 0.01, top - 0.36, [(-0.05, 0.0), (0.33, 0.0), (0.33, 0.22), (0.44, 0.27), (0.44, 0.38), (-0.36, 0.44), (-0.36, 0.34), (-0.05, 0.34)], P["stone"])
        if not saw:                                        # a raised, stepped middle
            for a, z in ((9.0, 0.75), (6.2, 1.5), (3.2, 2.15)):
                F.box(g, -a, a, top - 0.1, top + z, -0.38, 0.02 + 0.02 * z, P["brick1"])
                F.box(g, -a - 0.08, a + 0.08, top + z - 0.02, top + z + 0.14, -0.44, 0.12 + 0.02 * z, P["stone"])
            letters(g, F, signs[1], 0.0, top + 0.62, 0.95, 0.05, P["stone"], thick=0.10)
        # Street level.
        for i in range(bays):
            s = -W / 2 + 0.5 + pitch * (i + 0.5)
            if i in ((1, 2, 3, 5, 6) if side < 0 else (0, 1, 7)):
                roller_door(b, F, s, 1.05, 3.1, gf - 1.75, P, lift=[0, 0, 1.1, 0, 0.5][i % 5])
            elif i == 4 and side < 0 or i == 4:
                b.door(F, s, 1.05, 1.7, gf - 1.95, col + 60, arch=0.4)
                F.box(g, s - 1.1, s + 1.1, gf - 0.86, gf - 0.62, -0.05, 0.12, P["stone"])
                lantern(g, F, s + 1.35, 3.1, P)
                if side > 0:
                    stoop(b, F, s, 1.9, 1.05)
            else:
                for e in (-1, 1):
                    b.window(F, s + e * 0.98, 1.45, 1.05, 2.0, col + 40 + 2 * i + (e > 0), 0, "arch", arch=0.30, depth=0.30, bars=2)
                    for q in range(4):
                        t = s + e * 0.98 - 0.36 + q * 0.24
                        g.bar(F.pt(t, 1.44, -0.12), F.pt(t, 3.3, -0.12), 0.04, 0.04, P["iron"], up=F.r)
        if side < 0:
            d0, d1 = -W / 2 + 0.5 + pitch * 1 - 0.3, -W / 2 + 0.5 + pitch * 7 + 0.3
            dock(b, F, d0, d1, 1.05, 1.7, P, lights=False)
            canopy(b, F, d0 - 0.2, d1 + 0.2, gf - 0.35, 2.6, P["door"], P, lamps=6)
        else:
            for a, c in ((0, 2), (7, 8)):
                dock(b, F, -W / 2 + 0.5 + pitch * a + 0.2, -W / 2 + 0.5 + pitch * c - 0.1 + (pitch if c == 8 else 0), 1.05, 1.5, P, lights=False)
        z = u["levels"][2] + 0.13
        half = 0.36 * len(signs[0]) + 0.5
        F.box(g, -half, half, z - 0.52, z + 0.52, -0.05, 0.30, P["trim"])
        F.ring(g, -half - 0.05, half + 0.05, z - 0.57, z + 0.57, 0.10, 0.1, 0.36, P["stone"])
        letters(g, F, signs[0], 0.0, z, 0.62, 0.29, P["stone"], thick=0.06)
    side_walls(b, [u], D, ghost, gf, "arch", shutters=True)
    R = u["roof"]
    if saw:                                                # saw-tooth roof: north light through steep glass
        n = 5
        y0, L = -D / 2 + 0.7, (D - 1.4) / n
        for i in range(n):
            a, c, h = y0 + L * i + 0.05, y0 + L * (i + 1) - 0.45, H - R
            x = W / 2 - 1.2
            tri = np.array([(-x, a, R - 0.06), (-x, c, R - 0.06), (-x, c, R + 0.55), (-x, c - 0.35, R + h), (-x, c - 0.75, R + h), (-x, a, R + 0.25)])
            f = [(0, 1, 2, 3, 4, 5), (6, 7, 8, 9, 10, 11)[::-1]] + [(k, k + 6, (k + 1) % 6 + 6, (k + 1) % 6) for k in range(6)]
            col = b.columns()
            m = 24
            uv = [None] * 8
            uv[2 + 2] = [(col, 0), (col + m, 0), (col + m, 1), (col, 1)]
            g.shell(np.concatenate([tri, tri + (2 * x, 0, 0)]), f, [P["brick2"]] * 2 + [P["roof"], P["trim"], "Glass", P["trim"], P["roof"], P["trim"]], uv)
            inner = tri * 1.0
            mid = inner.mean(0)
            inner[:, 1:] = mid[1:] + (inner[:, 1:] - mid[1:]) * (0.80, 0.72)
            inner[:, 0] += 0.3
            g.shell(np.concatenate([inner, inner + (2 * x - 0.6, 0, 0)]), f, "Inside", void=True)
            nrm = unit(np.array([0, h - 0.55, 0.35]))
            for k in range(m + 1):
                xx = -x + 2 * x * k / m
                g.bar(np.array([xx, c, R + 0.5]) , np.array([xx, c - 0.35, R + h]), 0.07, 0.10, P["trim"], up=nrm)
            for q in (0.36, 0.70):
                p = np.array([0, c - 0.35 * q, R + 0.55 + (h - 0.55) * q])
                g.bar(p - (x, 0, 0), p + (x, 0, 0), 0.06, 0.09, P["trim"], up=nrm)
            for q in range(3):
                vent(g, rng.uniform(-x + 2, x - 2), c - 0.55, R + h - 0.05, 0.22, 0.45, P["iron"])
    else:
        cx = 6.0
        for q in (-15.0, -7.5):
            skylight(g, q, -7.0, R, 4.2, 3.4, P, b.columns())
            skylight(g, q, 7.0, R, 4.2, 3.4, P, b.columns())
        duct(g, [(cx + 2.3, 0.5, R + 0.8), (17.0, 0.5, R + 0.8), (17.0, -9.5, R + 0.8)], 0.9, 0.7, P["iron"], R)
        condenser(g, 17.0, -10.6, R, 0, P, 1.4)
        for q in range(6):
            vent(g, rng.uniform(-19, 19), rng.uniform(10.5, 14.0) * (1 if q % 2 else -1), R, 0.2, rng.uniform(0.6, 1.2), P["iron"])
    chimney(g, -W / 2 + 1.3, 13.6, R, 1.1, 2.2, 5.0 if saw else 3.6, P["brick1"], P["stone"], 2, "y")
    b.hull.build(g)
    tiers = [[W, D, 0, round(top, 2)]]
    if saw:
        tiers = [[W, D, 0, H]]
    else:
        tiers.append([4.4, 6.8, R, round(R + 3.5, 2), 6.0, 0.2])
    for x, y, r, th, leg in tanks:
        t = water_tank(g, x, y, R, r, th, leg, P, seed)
        tiers.append([round(2.2 * r, 2), round(2.2 * r, 2), R, round(R + t, 2), x, y])
    b.info = {"name": name, "type": "Warehouse", "class": "Weak", "height": H, "size": [44, 34], "cut": cut, "tiers": tiers, "holes": [[*c, *r] for c, r, _ in bites]}
    b.bites, b.joists = bites, "steel"
    return b


# ------------------------------------------------------------------------------------------------ damage
_CUBES = {}


def cube_sphere(n):
    """Unit directions and outward quads of a cube with n x n cells on every side."""
    if n not in _CUBES:
        keys, quads, base = [], [], 0
        g = np.arange(n + 1)
        a, b = np.meshgrid(g, g, indexing="ij")
        idx = np.arange((n + 1) ** 2).reshape(n + 1, n + 1)
        q = np.stack([idx[:-1, :-1], idx[1:, :-1], idx[1:, 1:], idx[:-1, 1:]], -1).reshape(-1, 4)
        for axis in range(3):
            for side in (0, n):
                k = np.zeros((n + 1, n + 1, 3), int)
                k[..., axis], k[..., (axis + 1) % 3], k[..., (axis + 2) % 3] = side, a, b
                keys.append(k.reshape(-1, 3))
                quads.append((q if side else q[:, ::-1]) + base)
                base += (n + 1) ** 2
        keys = np.concatenate(keys)
        _, first, inv = np.unique((keys[:, 0] * (n + 1) + keys[:, 1]) * (n + 1) + keys[:, 2], return_index=True, return_inverse=True)
        _CUBES[n] = (unit(np.tan((keys[first] / n * 2 - 1) * math.pi / 4)), inv.reshape(-1)[np.concatenate(quads)])
    return _CUBES[n]


def tooth(p, amount, seed):
    """Moves points so that a torn surface follows masonry courses: whole blocks stay or go."""
    size = np.array([0.62, 0.62, 0.30])
    big = np.array([1.7, 1.7, 1.1])
    return (cells(p, size, seed) - 0.5) * amount + (cells(p + 3.1, big, seed + 2) - 0.5) * amount * 1.6


def blob(c, r, seed, slabs):
    """A ragged hole, bitten less deeply where floors are."""
    c, r = np.asarray(c, float), np.asarray(r, float)
    n = int(np.clip(max(r) * 2 * 1.3 / 0.36, 14, 44))
    d, q = cube_sphere(n)
    rad = (np.abs(d) ** 3.2).sum(1) ** (-1 / 3.2)
    rad = rad * (1 + 0.26 * noise(d, 1.5, seed) + 0.12 * noise(d, 4.0, seed + 5))
    p = c + d * rad[:, None] * r
    grow = np.zeros(len(p))
    for z in slabs:
        grow = np.maximum(grow, np.exp(-np.abs((p[:, 2] - (z - 0.22)) / 0.36) ** 4))
    side = p - c
    side[:, 2] = 0
    L = np.linalg.norm(side, axis=1)
    out = side / np.maximum(L, 1e-6)[:, None]
    hang = 0.55 + 1.0 * noise(np.stack([p[:, 0], p[:, 1], np.zeros(len(p))], 1), 0.45, seed + 9)
    p = p - out * (grow * np.clip(hang, 0.1, 1.7) * np.minimum(1.0, L / 2.0))[:, None]
    p += d * (tooth(p, 0.55, seed) * (1 - 0.5 * grow))[:, None]
    return p, q


def sheet(z, W, D, seed, floor):
    """Everything below a very ragged level: the cut between stump and top. Most of the floor under it (its height) stays."""
    step = 0.40
    nx, ny = int(W / step), int(D / step)
    x, y = np.meshgrid(np.linspace(-W / 2, W / 2, nx + 1), np.linspace(-D / 2, D / 2, ny + 1), indexing="ij")
    p = np.stack([x.ravel(), y.ravel(), np.zeros(x.size)], 1)
    big = 2.9 * noise(p, 0.13, seed) + 1.0 * noise(p, 0.38, seed + 1) + 0.25 * noise(p, 1.3, seed + 8)
    blk = p + noise_vec(p, 0.8, seed + 2) * 0.25
    h = big + 0.9 * (cells(blk, np.array([1.5, 1.5, 9.0]), seed) - 0.5) + 0.35 * (cells(blk, np.array([0.8, 0.8, 9.0]), seed + 4) - 0.5)
    h = np.clip(h, -2.9, 2.9)
    rooms = (np.abs(p[:, 0]) < 21.0) & (np.abs(p[:, 1]) < 15.0)
    hole = noise(p, 0.22, seed + 11) > 0.62
    p[:, 2] = z + np.where(rooms & ~hole, np.maximum(h, floor + 0.12 + 0.10 * noise(p, 0.9, seed + 12) - z), h)
    inner = (np.abs(p[:, 0]) < W / 2 - 0.1) & (np.abs(p[:, 1]) < D / 2 - 0.1)
    p[inner, :2] += noise_vec(p[inner], 1.7, seed + 6)[:, :2] * 0.08
    idx = np.arange(x.size).reshape(nx + 1, ny + 1)
    q = np.stack([idx[:-1, :-1], idx[1:, :-1], idx[1:, 1:], idx[:-1, 1:]], -1).reshape(-1, 4)
    rim = np.concatenate([idx[:, 0], idx[-1, 1:], idx[-2::-1, -1], idx[0, -2:0:-1]])
    low = p[rim].copy()
    low[:, 2] = -30.0
    base = len(p)
    f = [tuple(t) for t in q.tolist()]
    m = len(rim)
    f += [(int(rim[(i + 1) % m]), int(rim[i]), base + i, base + (i + 1) % m) for i in range(m)]
    f.append(tuple(range(base, base + m))[::-1])
    return np.concatenate([p, low]), f


def cutter(v, f):
    g = Geo()
    f = [tuple(int(i) for i in q) for q in f]
    g.shell(v, [t for q in f for t in ([(q[0], q[1], q[2]), (q[0], q[2], q[3])] if len(q) == 4 else [q])], CUT)
    return g.mesh("cutter")


def unfolded(me, voxel=0.27):
    """The same volume with a skin that nowhere passes through itself; a folded cutter would leave inside-out faces."""
    ob = bpy.data.objects.new("fold", me)
    bpy.context.collection.objects.link(ob)
    m = ob.modifiers.new("voxel", "REMESH")
    m.mode, m.voxel_size, m.adaptivity = "VOXEL", voxel, 0.0
    out = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(ob)
    v = np.empty(len(out.vertices) * 3)
    out.vertices.foreach_get("co", v)
    v = v.reshape(-1, 3)
    return cutter(v + noise_vec(v, 3.1, 4) * 0.05, [tuple(p.vertices) for p in out.polygons])


def split_warped(me):
    """Triangulates faces that are not flat; the boolean would hand them back as polygons that fold over."""
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    warped = [f for f in bm.faces if len(f.verts) > 3 and max(abs((v.co - f.verts[0].co).dot(f.normal)) for v in f.verts) > 2e-4]
    bmesh.ops.triangulate(bm, faces=warped)
    bm.to_mesh(me)
    bm.free()
    return me


def boolean(me, cut, op):
    """me minus / and cut, with Blender's manifold solver."""
    a, b = bpy.data.objects.new("a", me), bpy.data.objects.new("b", cut)
    for o in (a, b):
        bpy.context.collection.objects.link(o)
    b.hide_render = True
    m = a.modifiers.new("cut", "BOOLEAN")
    m.solver, m.operation, m.material_mode, m.object = "MANIFOLD", op, "TRANSFER", b
    out = bpy.data.meshes.new_from_object(a.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    for o in (a, b):
        bpy.data.objects.remove(o)
    return out


def triangulated(me):
    """Triangles; where two folded slivers cancel each other out, both go, so that the skin stays closed."""
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    bm.to_mesh(me)
    v, f, _ = arrays(me)
    _, inv, cnt = np.unique(np.sort(f, 1), axis=0, return_inverse=True, return_counts=True)
    twin = np.nonzero(cnt[inv.reshape(-1)] == 2)[0]
    if len(twin):
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.faces[i] for i in twin], context="FACES")
    bm.to_mesh(me)
    bm.free()
    return me


def arrays(me):
    v = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", v)
    f = np.empty(len(me.polygons) * 3, np.int32)
    me.polygons.foreach_get("vertices", f)
    m = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", m)
    return v.reshape(-1, 3), f.reshape(-1, 3), m


def shells_of(nv, f):
    """A shell number for every vertex."""
    lab = np.arange(nv)
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]]])
    while True:
        a, b = lab[e[:, 0]], lab[e[:, 1]]
        lo = np.minimum(a, b)
        new = lab.copy()
        np.minimum.at(new, a, lo)
        np.minimum.at(new, b, lo)
        new = new[new]
        while (new[new] != new).any():
            new = new[new]
        if (new == lab).all():
            return np.unique(lab, return_inverse=True)[1]
        lab = new


def drop_loose(me, ground):
    """Deletes every shell that is not held, through the shells it touches, by the main body (or by the ground)."""
    v, f, _ = arrays(me)
    lab = shells_of(len(v), f)
    n = lab.max() + 1
    fl = lab[f[:, 0]]
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    vol = np.bincount(fl, np.einsum("ij,ij->i", a, np.cross(b, c)) / 6, n)
    zmin = np.full(n, 1e9)
    np.minimum.at(zmin, lab, v[:, 2])
    tree = BVHTree.FromPolygons(v.tolist(), f.tolist(), all_triangles=True)
    pairs = np.array(tree.overlap(tree), np.int64).reshape(-1, 2)
    pairs = np.unique(np.sort(fl[pairs], 1), axis=0)
    pairs = pairs[pairs[:, 0] != pairs[:, 1]]
    held = np.zeros(n, bool)
    held[np.argmax(vol)] = True
    held |= vol < -1.0                                     # closed rooms: what touches their skin is fixed to the building
    if ground:
        held |= (zmin < 0.05) & (vol > 1.0)
    while True:
        new = held.copy()
        new[pairs[held[pairs[:, 0]], 1]] = True
        new[pairs[held[pairs[:, 1]], 0]] = True
        if (new == held).all():
            break
        held = new
    size = np.full((n, 3), -1e9)
    np.maximum.at(size, lab, v)
    low = np.full((n, 3), 1e9)
    np.minimum.at(low, lab, v)
    crumbs = ((size - low).max(1) < 0.16) & (vol > 0)       # splinters of window bars and the like
    gone = ~held | crumbs
    if gone.any():
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.verts.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.nonzero(gone[lab])[0]], context="VERTS")
        bm.to_mesh(me)
        bm.free()
    return int(gone.sum()), float(vol[gone].sum())


def append(me, g):
    """me plus a pile of shells."""
    if not g.V:
        return me
    bm = bmesh.new()
    names = [m.name for m in me.materials]
    extra = g.mesh("extra")
    for m in extra.materials:
        if m.name not in names:
            names.append(m.name)
            me.materials.append(m)
    turn = [names.index(m.name) for m in extra.materials]
    idx = np.empty(len(extra.polygons), np.int32)
    extra.polygons.foreach_get("material_index", idx)
    extra.polygons.foreach_set("material_index", np.array(turn, np.int32)[idx])
    bm.from_mesh(me)
    bm.from_mesh(extra)
    bm.to_mesh(me)
    bm.free()
    return triangulated(me)


def torn_faces(me):
    """Centres, normals and areas of the torn surface."""
    v, f, m = arrays(me)
    names = [x.name for x in me.materials]
    if CUT not in names:
        return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0)
    f = f[m == names.index(CUT)]
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    n = np.cross(b - a, c - a)
    s = np.linalg.norm(n, axis=1)
    return (a + b + c) / 3, n / np.maximum(s, 1e-12)[:, None], s / 2


def spaced(p, order, gap, limit):
    keep = []
    for i in order:
        if all(np.linalg.norm(p[i] - p[j]) > gap for j in keep):
            keep.append(i)
            if len(keep) >= limit:
                break
    return keep


def rods(g, rng, p, n, count, gap, mat, up=0.0, r=0.028):
    """Bent reinforcing bars growing out of a torn surface."""
    for i in spaced(p, rng.permutation(len(p)), gap, count):
        d = unit(n[i] * (1, 1, 0.6) + (0, 0, up) + rng.normal(0, 0.22, 3))
        side = unit(np.cross(d, UP + (0.01, 0, 0)))
        for k in range(rng.integers(1, 4)):
            L = rng.uniform(0.6, 2.1)
            bend = np.array([rng.normal(0, 0.35), rng.normal(0, 0.35), rng.uniform(-0.9, 0.25) if not up else rng.normal(0, 0.3)]) * L
            q = p[i] + side * (k - 1) * 0.22
            t = np.array([0.0, 0.45, 0.75, 1.0])[:, None]
            g.tube(np.concatenate([[q - d * 0.35], q + d * L * t + bend * t ** 2.2]), r, 4, mat, smooth=False)


def dress_tear(b, me, seed):
    """Joists or beams, reinforcing bars and heaps of broken masonry along the torn floors."""
    rng = np.random.default_rng(seed)
    p, n, a = torn_faces(me)
    g, P = Geo(), b.P
    if not len(p):
        return me
    lev = np.array(b.slabs[1:])
    dz = p[:, 2:3] - lev[None]
    slab = ((dz < 0.02) & (dz > -0.45)).any(1) & (np.abs(n[:, 2]) < 0.55)
    inside = (np.abs(p[:, 0]) < 21.0) & (np.abs(p[:, 1]) < 14.9)
    pick = np.nonzero(slab & inside)[0]
    if b.joists == "wood":
        for i in spaced(p[pick], rng.permutation(len(pick)), 0.75, 46):
            i = pick[i]
            z = lev[np.argmin(np.abs(p[i, 2] + 0.2 - lev))] - 0.36
            d = np.array([np.sign(n[i, 0]) or 1.0, 0, 0]) if abs(n[i, 0]) > 0.35 else np.array([0, np.sign(n[i, 1]) or 1.0, 0])
            L = rng.uniform(0.5, 2.3)
            e = d + (rng.normal(0, 0.06), rng.normal(0, 0.06), -abs(rng.normal(0, 0.16)))
            q = np.array([p[i, 0], p[i, 1], z])
            g.bar(q - unit(e) * 0.8, q + unit(e) * L, 0.13, 0.28, P["wood"])
    else:
        for i in spaced(p[pick], rng.permutation(len(pick)), 1.9, 16):
            i = pick[i]
            z = lev[np.argmin(np.abs(p[i, 2] + 0.2 - lev))] - 0.40
            d = unit(n[i] * (1, 1, 0) + 1e-6)
            L = rng.uniform(0.8, 2.6)
            e = d + (0, 0, -abs(rng.normal(0, 0.3)))
            q = np.array([p[i, 0], p[i, 1], z])
            beam(g, q - d * 0.8, q + unit(e) * L, 0.30, 0.42, P["iron"], twist=rng.normal(0, 14))
    if len(pick):
        rods(g, rng, p[pick], n[pick], 44, 0.8, P["iron"])
    tall = np.nonzero(~slab & inside & (np.abs(n[:, 2]) > 0.6))[0]
    if len(tall):
        rods(g, rng, p[tall], n[tall], 14, 1.5, P["iron"])
    litter(g, me, p[rng.permutation(len(p))[:500]], rng, b, 60)
    return append(me, g)


def litter(g, me, pts, rng, b, count, big=0.55, reach=4.5, planks=0.0):
    """Broken masonry (and fallen joists) lying on the floors below the given points."""
    v, f, _ = arrays(me)
    tree = BVHTree.FromPolygons(v.tolist(), f.tolist(), all_triangles=True)
    done = 0
    for q in pts:
        q = q + rng.normal(0, 1.3, 3) * (1, 1, 0.3)
        hit, nn, _, _ = tree.ray_cast(tuple(q), (0, 0, -1), reach)
        if hit is None or nn[2] < 0.8:
            continue
        if rng.random() < planks:                          # leaning on whatever is near
            L = rng.uniform(1.5, 4.0)
            a = rng.uniform(0, 2 * math.pi)
            d = np.array([math.cos(a), math.sin(a), rng.uniform(0.0, 0.5)])
            o = np.array(hit) + (0, 0, 0.02)
            far = np.abs(np.array([o - d * 0.3, o + d * L]))
            if (far[:, 0] > 21.0).any() or (far[:, 1] > 14.8).any():
                continue                                   # it would stick out through the street wall
            if b.joists == "wood":
                g.bar(o - d * 0.3, o + d * L, 0.13, 0.26, b.P["wood"])
            else:
                beam(g, o - d * 0.3, o + d * L, 0.26, 0.36, b.P["iron"], twist=rng.normal(0, 18))
        for _ in range(rng.integers(1, 5)):
            s = rng.uniform(0.18, big)
            o = np.array(hit) + (rng.normal(0, 0.4), rng.normal(0, 0.4), 0.5)
            h2, n2, _, _ = tree.ray_cast(tuple(o), (0, 0, -1), 1.2)
            if h2 is not None and n2[2] > 0.8:
                rock(g, (o[0], o[1], h2[2] + 0.12 * s), s, rng, CUT if rng.random() < 0.55 else b.P["brick1"])
        done += 1
        if done > count:
            break


def rock(g, c, s, rng, mat, n=2, flat=0.7):
    """A broken lump."""
    d, q = cube_sphere(n)
    k = rng.integers(0, 1000)
    v = d * (0.5 + 0.22 * noise(d, 1.4, k) + rng.uniform(-0.07, 0.07, len(d)))[:, None] * s * np.array([1.25, 1.0, flat]) * rng.uniform(0.8, 1.2, 3)
    lab = q.tolist()
    g.shell(v @ rot(*rng.uniform(-25, 25, 2), rng.uniform(0, 360)).T + np.asarray(c, float), lab, mat)


def beam(g, p, q, w, h, mat, twist=0.0, sag=0.0, parts=1, t=0.045):
    """A steel I-beam from p to q, twisted (degrees) and sagging, in steps small enough that the thin plates stay flat."""
    parts = max(parts, int(abs(twist) / 5) + 1)
    p, q = np.asarray(p, float), np.asarray(q, float)
    x = unit(q - p)
    y = np.cross(UP, x)
    y = unit(y) if np.linalg.norm(y) > 1e-3 else np.array([0, 1.0, 0])
    z = np.cross(x, y)
    prof = np.array([(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, -h / 2 + t), (t / 2, -h / 2 + t), (t / 2, h / 2 - t), (w / 2, h / 2 - t),
                     (w / 2, h / 2), (-w / 2, h / 2), (-w / 2, h / 2 - t), (-t / 2, h / 2 - t), (-t / 2, -h / 2 + t), (-w / 2, -h / 2 + t)])
    n, v, f = len(prof), [], []
    for i in range(parts + 1):
        u = i / parts
        a = math.radians(twist * u)
        c, s = math.cos(a), math.sin(a)
        o = p + (q - p) * u - z * sag * 4 * u * (1 - u)
        v += [o + y * (c * k - s * m) + z * (s * k + c * m) for k, m in prof]
        if i:
            f += [((i - 1) * n + j, (i - 1) * n + (j + 1) % n, i * n + (j + 1) % n, i * n + j) for j in range(n)]
    # End caps in three convex parts each, so that they triangulate cleanly.
    f += [tuple(range(n))[::-1], tuple(range(parts * n, parts * n + n))]
    g.shell(np.array(v), f, mat)


def lobes(bites):
    """A hole is never one round bite: a second one runs down or sideways from it."""
    out = []
    for c, r, seed in bites:
        c, r = np.asarray(c, float), np.asarray(r, float)
        out.append((c, r, seed))
        if min(r) > 2.5:
            rng = np.random.default_rng(seed)
            a = rng.uniform(-1, 1)
            side = np.array([1.0, 0, 0]) if abs(c[1]) > 12 else np.array([0, 1.0, 0])
            out.append((c + side * r * a * 0.95 - UP * r[2] * rng.uniform(0.5, 0.95), r * rng.uniform(0.45, 0.62, 3), seed + 100))
    return out


def make_versions(b):
    """Intact, damaged, stump and top."""
    b.bites = lobes(b.bites)
    log(b.name, "shells ready")
    intact = triangulated(b.g.mesh("intact"))
    # Bend the iron near the holes.
    g = b.g
    v = np.concatenate(g.V)
    for a, e, w in g.soft:
        ends = [np.array([0, 3, 4, 7]), np.array([1, 2, 5, 6])] if e - a == 8 else [np.arange(3), np.arange(3, 6)]
        for c, r, _ in b.bites:
            q = v[a:e].copy()                              # each end moves as a whole, so that thin bars stay straight and flat
            for t in ends:
                q[t] = q[t].mean(0)
            dist = np.linalg.norm((q - c) / (np.asarray(r) + 1.2), axis=1)
            k = np.exp(-np.maximum(0, dist - 0.85) ** 2 / 0.10) * w
            out = unit((q - c) * (1, 1, 0) * (0.15, 1, 0))
            v[a:e] += out * (k * (0.7 + 0.6 * noise(q, 0.5, 3)))[:, None] + noise_vec(q, 0.45, 8) * (0.55 * k)[:, None] - UP * (k * 0.9)[:, None]
    keep = g.V
    g.V = [v]
    me = split_warped(g.mesh("bent"))
    g.V = keep
    rng = np.random.default_rng(b.bites[0][2])
    for c, r, seed in b.bites:
        me = boolean(me, unfolded(cutter(*blob(c, r, seed, b.slabs))), "DIFFERENCE")
    # Blow out windows around the holes, right through the wall.
    holes = Geo()
    for F, s0, s1, z0, z1, arch in b.windows:
        m = F.pt((s0 + s1) / 2, (z0 + z1) / 2, -0.4)
        near = min(np.linalg.norm((m - c) / (np.asarray(r) + 2.2)) for c, r, _ in b.bites)
        if rng.random() < 1.5 - 1.05 * near:
            rim = [(s0, z0), (s1, z0)] + ([tuple(p) for p in arch_points(s0, s1, z1 - arch, z1, 4)[::-1]] if arch else [(s1, z1), (s0, z1)])
            mid = np.array([(s0 + s1) / 2, (z0 + z1) / 2])
            rim = mid + (np.array(rim) - mid) * rng.uniform(0.88, 0.97, (len(rim), 1))
            holes.prism(F.pts([(*p, -1.0) for p in rim]), F.n * 0.87, CUT)
    if holes.V:
        me = boolean(me, holes.mesh("holes"), "DIFFERENCE")
    me = triangulated(me)
    lost = drop_loose(me, True)
    me = dress_tear(b, me, b.bites[0][2] + 1)
    lost2 = drop_loose(me, True)
    log(b.name, "damaged: %d loose shells removed (%.1f m3), then %d" % (*lost, lost2[0]))
    seed = b.bites[0][2] + 7
    W, D = 52.0, 42.0
    below = sheet(b.info["cut"], W, D, seed, max(z for z in b.slabs if z < b.info["cut"]))
    parts = []
    for op, ground, up in (("INTERSECT", True, 1.0), ("DIFFERENCE", False, -0.8)):
        piece = triangulated(boolean(me.copy(), cutter(*below), op))
        lost = drop_loose(piece, ground)
        p, n, _ = torn_faces(piece)
        z = np.abs(p[:, 2] - b.info["cut"]) < 3.2
        ok = z & (n[:, 2] * up > 0.5) & (np.abs(p[:, 0]) < 21.8) & (np.abs(p[:, 1]) < 15.8)
        r = Geo()
        if ok.any():
            more = np.random.default_rng(seed + 1)
            rods(r, more, p[ok], n[ok], 55, 1.1, b.P["iron"], up=up)
            if ground:
                litter(r, piece, p[ok][more.permutation(ok.sum())[:400]] + (0, 0, 0.6), more, b, 130, big=0.95, reach=9.0, planks=0.45)
        piece = append(piece, r)
        drop_loose(piece, ground)
        parts.append(piece)
        log(b.name, "stump" if ground else "top", "lost %d shells, %.1f m3" % lost)
    for suffix, m in (("", intact), ("_Damaged", me), ("_Stump", parts[0]), ("_Top", parts[1])):
        export(m, b.name + suffix)


def tidy(me):
    """Torn surfaces become Inside with fresh UVs; unused slots go."""
    names = [m.name for m in me.materials]
    v, f, m = arrays(me)
    uv = np.empty(len(f) * 6, np.float32)
    layer = me.uv_layers[0]
    layer.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 3, 2)
    if CUT in names:
        t = m == names.index(CUT)
        p = v[f[t]]
        n = np.abs(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]))
        ax = np.argmax(n, 1)
        uv[t] = np.where((ax == 2)[:, None, None], p[..., [0, 1]], np.where((ax == 0)[:, None, None], p[..., [1, 2]], p[..., [0, 2]]))
        names[names.index(CUT)] = "Inside"
    used = sorted(set(names[i] for i in np.unique(m)))
    order = np.array([used.index(x) if x in used else 0 for x in names], np.int32)
    sm = np.empty(len(f), bool)
    me.polygons.foreach_get("use_smooth", sm)
    v, f, src, uv = bisect(*uncrowd(v, f), uv)
    m, sm = m[src], sm[src]
    out = bpy.data.meshes.new(me.name + "_out")
    out.from_pydata(v * 100.0, [], f.tolist())
    for x in used:
        out.materials.append(material(x))
    out.polygons.foreach_set("material_index", order[m])
    out.polygons.foreach_set("use_smooth", sm)
    out.uv_layers.new(name="UVMap").data.foreach_set("uv", uv.astype(np.float32).ravel())
    out.update()
    return out


def uncrowd(v, f):
    """Where four triangles share an edge, gives each pair its own corners, so that every edge has exactly two."""
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    face = np.tile(np.arange(len(f)), 3)
    _, inv, cnt = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    bad = np.unique(e[cnt[inv.reshape(-1)] > 2])
    if not len(bad):
        return v, f
    f, extra = f.copy(), []
    near = np.nonzero(np.isin(f, bad).any(1))[0]
    around = {int(b): [] for b in bad}
    for i in near:
        for c in f[i]:
            if int(c) in around:
                around[int(c)].append(int(i))
    old = f.copy()
    pair = {}
    for i in near:
        for k in range(3):
            a, b = int(old[i, k]), int(old[i, (k + 1) % 3])
            pair.setdefault((min(a, b), max(a, b)), ([], []))[a < b].append(int(i))
    for c, fs in around.items():
        group = {i: i for i in fs}

        def root(i):
            while group[i] != i:
                i = group[i]
            return i
        for (a, b), (one, two) in pair.items():
            if c in (a, b):
                for i, j in zip(one, two):
                    group[root(i)] = root(j)
        roots = sorted(set(root(i) for i in fs))
        for r in roots[1:]:
            n = len(v) + len(extra)
            extra.append(v[c])
            for i in fs:
                if root(i) == r:
                    f[i, list(old[i]).index(c)] = n
    return np.concatenate([v, extra]) if extra else v, f


def bisect(v, f, uv):
    """What uncrowd could not part (both ends hang together elsewhere): one pair of triangles gets a corner in the middle."""
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, inv, cnt = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    inv = inv.reshape(-1)
    v, f, uv, src = v.tolist(), f.tolist(), uv.tolist(), list(range(len(f)))
    n = len(f)
    for k in np.nonzero(cnt == 4)[0]:
        at = np.nonzero(inv == k)[0]
        one, two = [x for x in at if e[x, 0] < e[x, 1]], [x for x in at if e[x, 0] > e[x, 1]]
        mid = len(v)
        v.append([(p + q) / 2 for p, q in zip(v[e[at[0], 0]], v[e[at[0], 1]])])
        for x in (one[0], two[0]):
            i, a, b = int(x % n), int(e[x, 0]), int(e[x, 1])
            i = next(j for j in range(len(f)) if src[j] == i and a in f[j] and b in f[j])
            c, d = f[i].index(a), f[i].index(b)
            o = 3 - c - d
            half = [(p + q) / 2 for p, q in zip(uv[i][c], uv[i][d])]
            old, t = f[i], uv[i]
            f[i], uv[i] = [old[c], mid, old[o]], [t[c], half, t[o]]
            f.append([mid, old[d], old[o]])
            uv.append([half, t[d], t[o]])
            src.append(src[i])
    return np.array(v), np.array(f, np.int32), np.array(src), np.array(uv, np.float32)


def export(me, name, closed=True):
    out = tidy(me)
    v, f, _ = arrays(out)
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
    _, cnt = np.unique(e, axis=0, return_counts=True)
    if closed and (cnt != 2).any():
        log("WARNING", name, "has %d open or crowded edges" % (cnt != 2).sum())
    if len(out.materials) > 10:
        log("WARNING", name, "has %d slots" % len(out.materials))
    ob = bpy.data.objects.new("SM_" + name, out)
    bpy.context.collection.objects.link(ob)
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    path = os.path.join(OUT, "SM_%s.fbx" % name)
    bpy.ops.export_scene.fbx(filepath=path, use_selection=True, object_types={"MESH"}, mesh_smooth_type="FACE", axis_forward="-Z", axis_up="Y",
                             apply_unit_scale=True, use_tspace=False, bake_anim=False, use_metadata=False)
    log("SM_%s: %d triangles, %d slots, %.1f MB" % (name, len(f), len(out.materials), os.path.getsize(path) / 1e6))
    bpy.data.objects.remove(ob)


# ------------------------------------------------------------------------------------------------ rubble
class Plate:
    """A broken flat piece (wall or floor) lying in the xy plane, as a grid of cells with a torn outline and holes."""

    def __init__(self, w, l, t, seed, cell=(0.40, 0.30), holes=(), rough=0.6, jitter=0.10, bow=0.0):
        nx, ny = int(round(w / cell[0])), int(round(l / cell[1]))
        x, y = np.linspace(-w / 2, w / 2, nx + 1), np.linspace(-l / 2, l / 2, ny + 1)
        cx, cy = np.meshgrid((x[1:] + x[:-1]) / 2, (y[1:] + y[:-1]) / 2, indexing="ij")
        p = np.stack([cx.ravel(), cy.ravel(), np.zeros(cx.size)], 1)
        edge = np.minimum(w / 2 - np.abs(p[:, 0]), l / 2 - np.abs(p[:, 1]))
        keep = (edge - rough * (0.75 + 1.1 * noise(p, 0.55, seed) + 0.55 * noise(p, 1.6, seed + 3)) > 0).reshape(nx, ny)
        for h in holes:
            keep &= ~((cx > h[0]) & (cx < h[1]) & (cy > h[2]) & (cy < h[3]))
        # Only the largest connected part, and no cells that touch at a corner alone.
        lab = np.zeros((nx, ny), int)
        best, n = 0, 0
        for i, j in zip(*np.nonzero(keep)):
            if lab[i, j]:
                continue
            n += 1
            todo, size = [(i, j)], 0
            lab[i, j] = n
            while todo:
                a, b = todo.pop()
                size += 1
                for c, d in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
                    if 0 <= c < nx and 0 <= d < ny and keep[c, d] and not lab[c, d]:
                        lab[c, d] = n
                        todo.append((c, d))
            if size > best:
                best, main = size, n
        keep = lab == main
        while True:
            a, b, c, d = keep[:-1, :-1], keep[1:, 1:], keep[1:, :-1], keep[:-1, 1:]
            bad = (a & b & ~c & ~d) | (~a & ~b & c & d)
            if not bad.any():
                break
            i, j = np.argwhere(bad)[0]
            keep[i:i + 2, j:j + 2] = True
        self.keep, self.x, self.y, self.t, self.seed, self.jitter, self.bow = keep, x, y, t, seed, jitter, bow

    def add(self, g, top, bottom, rim):
        keep, x, y, t = self.keep, self.x, self.y, self.t
        nx, ny = keep.shape
        gx, gy = np.meshgrid(x, y, indexing="ij")
        m = (nx + 1) * (ny + 1)
        flat = np.stack([gx.ravel(), gy.ravel(), np.zeros(m)], 1)
        pad = np.pad(keep, 1)
        inner = (pad[:-1, :-1] & pad[1:, :-1] & pad[:-1, 1:] & pad[1:, 1:]).ravel()
        v = []
        for k, z in enumerate((-t / 2, 0.0, t / 2)):
            q = flat.copy()
            move = noise_vec(flat + (0, 0, k * 5.0), 1.9, self.seed + k)[:, :2] * self.jitter * (1.0 if k != 1 else 2.0)
            q[:, :2] += np.where(inner[:, None], 0, move)
            q[:, 2] = z + self.bow * (noise(flat, 0.22, self.seed + 20) + 0.4 * noise(flat, 0.6, self.seed + 21))
            v.append(q)
        v = np.concatenate(v)
        idx = lambda i, j, k: k * m + i * (ny + 1) + j
        f, mats = [], []
        for i, j in np.argwhere(keep):
            f += [(idx(i, j, 2), idx(i + 1, j, 2), idx(i + 1, j + 1, 2), idx(i, j + 1, 2)), (idx(i, j, 0), idx(i, j + 1, 0), idx(i + 1, j + 1, 0), idx(i + 1, j, 0))]
            mats += [top, bottom]
            for di, dj, a, b in ((-1, 0, (i, j + 1), (i, j)), (1, 0, (i + 1, j), (i + 1, j + 1)), (0, -1, (i, j), (i + 1, j)), (0, 1, (i + 1, j + 1), (i, j + 1))):
                if not pad[i + 1 + di, j + 1 + dj]:
                    for k in (0, 1):
                        f.append((idx(*a, k), idx(*b, k), idx(*b, k + 1), idx(*a, k + 1)))
                        mats.append(rim)
        used, inv = np.unique(np.concatenate([np.array(q) for q in f]), return_inverse=True)
        inv = inv.reshape(-1, 4)
        # Bricks keep running straight although the plate is bowed: UVs come from the flat pattern.
        base = np.concatenate([flat, flat, flat])[used]
        uv = [np.stack([base[list(q), 0], base[list(q), 1]], 1) if n != rim else None for q, n in zip(inv.tolist(), mats)]
        g.shell(v[used], [tuple(q) for q in inv.tolist()], mats, uv)

    def rim_points(self):
        """Points and outward directions along the torn edge."""
        out = []
        pad = np.pad(self.keep, 1)
        for i, j in np.argwhere(self.keep):
            c = np.array([(self.x[i] + self.x[i + 1]) / 2, (self.y[j] + self.y[j + 1]) / 2, 0.0])
            for di, dj in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                if not pad[i + 1 + di, j + 1 + dj]:
                    out.append((c, np.array([di, dj, 0.0])))
        return out


def slab_piece(rng, w, l, t=0.32, layers=1, rebar=10):
    """A piece of floor, or two floors still held together by columns, with bars at the torn edge."""
    g = Geo()
    gap = 2.3
    for k in range(layers):
        s = Geo()
        pl = Plate(w * (1 - 0.18 * k), l * (1 - 0.15 * k), t, int(rng.integers(1, 9999)), cell=(0.42, 0.42), rough=0.8, jitter=0.16, bow=0.10)
        pl.add(s, "Concrete", "Concrete", "Inside")
        edge = pl.rim_points()
        for i in rng.permutation(len(edge))[:rebar]:
            c, d = edge[i]
            L = rng.uniform(0.35, 1.1)
            b = np.array([rng.normal(0, 0.25), rng.normal(0, 0.25), rng.normal(-0.1, 0.35)]) * L
            u = np.array([0, 0.5, 1.0])[:, None]
            s.tube(np.concatenate([[c - d * 0.2], c + d * (0.2 + L * u) + b * u ** 2]), 0.022, 3, "Rust", smooth=False)
        g.merge(s, rot(rng.normal(0, 3) * k, rng.normal(0, 3) * k, 0), (rng.normal(0, 0.3) * k, rng.normal(0, 0.3) * k, k * (gap + t)))
    if layers > 1:
        for x, y in ((-w * 0.24, -l * 0.18), (w * 0.22, l * 0.16), (w * 0.2, -l * 0.2)):
            g.box((x, y, gap / 2 + t / 2), (0.42, 0.42, gap + t * 0.8), "Concrete", rot(rng.normal(0, 2), rng.normal(0, 2), 0))
    else:
        g.box((rng.uniform(-0.2, 0.2) * w, 0, -t / 2 - 0.18), (0.34, l * 0.62, 0.44), "Concrete")
    return g


def wall_piece(rng, w, l, brick, windows=2, frames=True):
    """A piece of brick wall lying on its back, with its windows, lintels and sills. Up the wall is +y."""
    g = Geo()
    t = 0.45
    holes = []
    step = (w - 1.0) / max(windows, 1)
    for i in range(windows):
        c = -w / 2 + 0.5 + step * (i + 0.5)
        holes.append((c - 0.6, c + 0.6, -0.95, 1.05))
    pl = Plate(w, l, t, int(rng.integers(1, 9999)), cell=(0.40, 0.25), holes=holes, rough=0.55, jitter=0.045, bow=0.05)
    pl.add(g, brick, "Inside", brick)
    for a, b, c, d in holes:
        g.cbox((a - 0.2, d - 0.03, -0.1), (b + 0.2, d + 0.28, t / 2 + 0.07), 0.03, "Limestone")
        g.cbox((a - 0.2, c - 0.17, -0.1), (b + 0.2, c + 0.02, t / 2 + 0.12), 0.03, "Limestone")
        if frames and rng.random() < 0.8:
            R = rot(rng.normal(0, 4), rng.normal(0, 4), rng.normal(0, 3))
            f = Geo()
            for x in (a + 0.06, b - 0.06):
                f.box((x - (a + b) / 2, 0, 0), (0.09, d - c + 0.06, 0.10), "Wood")
            for y in ((c - d) / 2 + 0.04, 0.0, (d - c) / 2 - 0.04):
                if rng.random() < 0.85:
                    f.box((0, y, 0), (b - a + 0.06, 0.08, 0.09), "Wood")
            g.merge(f, R, ((a + b) / 2, (c + d) / 2, 0.0))
    return g


def column_piece(rng, L, r=0.24):
    """A broken concrete column with bars at both ends."""
    g = Geo()
    n = 9
    ang = np.arange(12) * 2 * math.pi / 12
    ring = np.stack([np.clip(np.cos(ang) * 1.25, -1, 1), np.clip(np.sin(ang) * 1.25, -1, 1)], 1) * r
    v = []
    for i in range(n):
        z = L * (i / (n - 1) - 0.5)
        ends = 1.0 if 0 < i < n - 1 else 0.72
        for k, (x, y) in enumerate(ring):
            j = 0.035 if 0 < i < n - 1 else 0.05
            v.append((x * ends + rng.normal(0, j * 0.3), y * ends + rng.normal(0, j * 0.3), z + (rng.uniform(-0.16, 0.16) if i in (0, n - 1) else 0)))
    f = [(i * 12 + k, i * 12 + (k + 1) % 12, (i + 1) * 12 + (k + 1) % 12, (i + 1) * 12 + k) for i in range(n - 1) for k in range(12)]
    c0, c1 = len(v), len(v) + 1
    v += [(0, 0, -L / 2 - 0.05), (0, 0, L / 2 + 0.05)]
    f += [((k + 1) % 12, k, c0) for k in range(12)] + [((n - 1) * 12 + k, (n - 1) * 12 + (k + 1) % 12, c1) for k in range(12)]
    g.shell(np.array(v), f, ["Inside" if min(q) < 12 or max(q) >= (n - 1) * 12 else "Concrete" for q in f])
    for e in (-1, 1):
        for x in (-1, 1):
            for y in (-1, 1):
                p = np.array([x * r * 0.55, y * r * 0.55, e * (L / 2 - 0.25)])
                h = rng.uniform(0.5, 1.2)
                b = np.array([rng.normal(0, 0.35), rng.normal(0, 0.35), 0]) * h
                g.tube([p, p + (0, 0, e * 0.35), p + b * 0.4 + (0, 0, e * (0.35 + h * 0.55)), p + b + (0, 0, e * (0.35 + h * 0.9))], 0.022, 3, "Rust", smooth=False)
    return g


def lump(rng, s, mat, n=7, blocky=0.0):
    """A larger broken lump with flat faces."""
    d, q = cube_sphere(n)
    N = unit(rng.normal(size=(13, 3)))
    D = rng.uniform(0.62, 1.0, 13)
    rad = 1 / np.maximum((d @ N.T / D).max(1), 0.8)
    k = rng.integers(0, 999)
    rad = rad * (1 + 0.08 * noise(d, 2.2, k) + 0.05 * noise(d, 5.0, k + 1))
    v = d * rad[:, None] * s / 2 * np.array([1.25, 1.0, 0.8])
    if blocky:
        v += d * ((cells(v + 50, np.array([0.21, 0.21, 0.075]) * 2, k) - 0.5) * blocky)[:, None]
    g = Geo()
    g.shell(v, [tuple(x) for x in q.tolist()], mat)
    return g


def rubble(i):
    """A mound of a fallen building. Nothing on it is steeper than a giant can walk."""
    rng = np.random.default_rng(700 + i)
    H = [3.3, 4.4, 3.3, 3.5, 3.6][i - 1]                    # of the heap; pieces stand out a little more
    X, Y = 15.0, 12.0
    bricks = ["BrickRed", "BrickBrown"] if i % 2 else ["BrickBrown", "BrickRed"]
    peaks = [(rng.uniform(-4, 4), rng.uniform(-2.5, 2.5), rng.uniform(0.8, 1.0)) for _ in range(2)]

    def height(p, fine=True):
        p = np.atleast_2d(np.asarray(p, float))
        q = np.concatenate([p[:, :2], np.zeros((len(p), 1))], 1)
        a = np.arctan2(q[:, 1] / Y, q[:, 0] / X)
        ring = np.stack([np.cos(a), np.sin(a), np.zeros(len(a))], 1)
        lim = 0.86 + 0.14 * noise(ring, 1.6, 40 + i) + 0.07 * noise(ring, 5.0, 44 + i) + 0.035 * noise(ring, 14.0, 45 + i)
        h = np.zeros(len(q))
        for x, y, k in peaks:                              # cones that reach the rim on every side
            d = np.hypot((q[:, 0]) / X, (q[:, 1]) / Y) / lim
            dd = np.hypot((q[:, 0] - x * np.clip(1 - d, 0, 1)) / X, (q[:, 1] - y * np.clip(1 - d, 0, 1)) / Y) / lim
            t = np.clip(1 - dd, 0, 1)
            h = np.maximum(h, k * (t + 0.10 * np.sin(math.pi * t)) / (1 + 0.35 * np.maximum(0, t - 0.7)))
        fade = np.clip(h * 5, 0, 1)
        z = H * h + fade * (0.60 * noise(q, 0.21, 50 + i) + 0.30 * noise(q, 0.55, 51 + i))
        if fine:
            blk = q + noise_vec(q, 0.7, 52 + i) * 0.35
            blk[:, 2] = 0
            z = z + fade * (0.22 * (cells(blk, np.array([1.1, 1.1, 1]), i) - 0.5) + 0.16 * (cells(blk + 7, np.array([0.5, 0.5, 1]), i + 3) - 0.5) + 0.07 * noise(q, 2.1, 53 + i))
        return np.where(h > 0, z, 0.0) - 0.16 * (1 - np.clip(h * 14, 0, 1))

    def at(x, y):
        return float(height((x, y, 0), False)[0])

    def normal(x, y, e=1.2):
        return unit(np.array([at(x - e, y) - at(x + e, y), at(x, y - e) - at(x, y + e), 2 * e]))

    g = Geo()
    # The heap itself, open underneath.
    step = 0.27
    nx, ny = int(2 * X / step), int(2 * Y / step)
    x, y = np.meshgrid(np.linspace(-X, X, nx + 1), np.linspace(-Y, Y, ny + 1), indexing="ij")
    p = np.stack([x.ravel(), y.ravel(), np.zeros(x.size)], 1)
    p[:, :2] += noise_vec(p, 2.3, 60 + i)[:, :2] * 0.09
    z = height(p)
    p[:, 2] = z
    idx = np.arange(x.size).reshape(nx + 1, ny + 1)
    q = np.stack([idx[:-1, :-1], idx[1:, :-1], idx[1:, 1:], idx[:-1, 1:]], -1).reshape(-1, 4)
    q = q[(z[q] > -0.15).any(1)]
    used, inv = np.unique(q, return_inverse=True)
    v = p[used]
    inv = inv.reshape(-1, 4)
    g.V.append(v)
    g.F += [tuple(int(a) + g.n for a in f) for f in inv.tolist()]
    g.UV += list(v[inv][:, :, :2])
    g.M += ["Rubble"] * len(inv)
    g.S += [True] * len(inv)
    g.n += len(v)

    def put(piece, x, y, yaw, lift=0.0, tilt=6.0, flat=0.75, pitch=0.0):
        """Lays a piece on the heap, following its slope."""
        n = unit(normal(x, y) * flat + UP * (1 - flat) + rng.normal(0, math.radians(tilt), 3) * (1, 1, 0))
        a = unit(np.cross((0, 1.0, 0), n))
        R = np.stack([a, np.cross(n, a), n], 1) @ rot(pitch, 0, yaw)
        g.merge(piece, R, (x, y, at(x, y) + lift))

    def spot(lo, hi):
        """A place between two shares of the radius."""
        a, r = rng.uniform(0, 2 * math.pi), rng.uniform(lo, hi)
        return X * r * math.cos(a), Y * r * math.sin(a)

    turn = rng.uniform(0, 360)
    # Large pieces, spread around the heap.
    for k in range(3):
        a = math.radians(turn + 120 * k + rng.uniform(-20, 20))
        r = rng.uniform(0.28, 0.42)
        put(slab_piece(rng, rng.uniform(5.0, 7.2), rng.uniform(4.0, 5.4), layers=2 if k == 0 else 1, rebar=14), X * r * math.cos(a), Y * r * math.sin(a),
            rng.uniform(0, 360), lift=-1.75 if k == 0 else 0.22, tilt=5)
    for k in range(4):
        a = math.radians(turn + 60 + 90 * k + rng.uniform(-22, 22))
        r = rng.uniform(0.40, 0.60)
        w = rng.uniform(4.6, 7.4)
        put(wall_piece(rng, w, rng.uniform(3.6, 4.8), bricks[k % 2 if k < 3 else 0], windows=max(1, int(w / 2.2))), X * r * math.cos(a), Y * r * math.sin(a),
            rng.uniform(0, 360), lift=0.30, tilt=5)
    for k in range(4):
        x, y = spot(0.15, 0.62)
        put(column_piece(rng, rng.uniform(2.6, 4.6)), x, y, rng.uniform(0, 360), lift=0.16, tilt=8, pitch=90 + rng.normal(0, 7))
    for k in range(6):
        x, y = spot(0.1, 0.7)
        L = rng.uniform(3.0, 6.0)
        b = Geo()
        beam(b, (-L / 2, 0, 0), (L / 2, 0, 0), 0.26, 0.40, "Rust" if k % 3 else IRON, twist=rng.normal(0, 70), sag=rng.normal(0, 0.35), parts=8)
        put(b, x, y, rng.uniform(0, 360), lift=0.18, tilt=9)
    # What it was: a piece of cornice, a crushed fire escape, a tank.
    F = Face(0, -1, 0)
    if i in (1, 3, 5):
        c = Geo()
        cornice(c, F, -2.6, 2.6, 0.0, "Limestone", dentils=False)
        c.box((0, 0.25, -0.75), (5.0, 0.55, 1.5), bricks[0])
        x, y = spot(0.35, 0.5)
        put(c, x, y, rng.uniform(0, 360), lift=0.45, tilt=8, pitch=-80)
    if i in (1, 2, 4):
        c = Geo()
        fire_escape(c, F, -2.2, 2.2, [0.0, 3.1], IRON, drop=-1.6)
        w = np.concatenate(c.V)
        w += noise_vec(w, 0.30, 3 + i) * (0.55, 0.3, 0.5)
        w[:, 1] *= 0.55 + 0.25 * np.sin(w[:, 2])
        c.V = [w]
        x, y = spot(0.40, 0.55)
        put(c, x, y, rng.uniform(0, 360), lift=0.55, tilt=7, pitch=-84)
    if i in (2, 5):
        c = Geo()                                          # half a tank: staves and hoops
        for k in range(15):
            a = math.pi * (k + 0.5) / 15
            if k in (4, 11):
                continue
            L = 3.2 + rng.normal(0, 0.25)
            c.box((1.7 * math.cos(a), rng.normal(0, 0.1), -1.7 * math.sin(a) + 1.1), (0.345, L, 0.07), "Wood", rot(0, 90 + math.degrees(a) + rng.normal(0, 3), rng.normal(0, 2)))
        for y in (-1.2, -0.7, 0.1, 1.1):
            a = np.linspace(-0.15, math.pi + 0.15, 14)
            c.tube(np.stack([1.77 * np.cos(a), y + 0.05 * np.sin(5 * a), 1.1 - 1.77 * np.sin(a)], 1), 0.03, 4, IRON, smooth=False)
        x, y = spot(0.40, 0.5)
        put(c, x, y, rng.uniform(0, 360), lift=0.35, tilt=8)
    # Middle-sized lumps, planks, pipes.
    for k in range(52):
        x, y = spot(0.05, 0.86) if k < 26 else spot(0.6, 0.98)
        s = rng.uniform(0.7, 1.7) * (1.15 - 0.55 * math.hypot(x / X, y / Y))
        mat = rng.choice(["Concrete", "Inside", bricks[0], "Limestone"], p=[0.35, 0.25, 0.3, 0.1])
        put(lump(rng, s, str(mat), 4, 0.10 if "Brick" in mat else 0.0), x, y, rng.uniform(0, 360), lift=0.12 * s, tilt=25)
    for k in range(34):
        x, y = spot(0.1, 0.85)
        L = rng.uniform(1.2, 4.2)
        b = Geo()
        b.box((0, 0, 0), (rng.choice([0.13, 0.25]), L, rng.choice([0.05, 0.26])), "Wood")
        put(b, x, y, rng.uniform(0, 360), lift=0.10, tilt=9, pitch=rng.normal(0, 6))
    for k in range(9):
        x, y = spot(0.1, 0.8)
        L = rng.uniform(2.0, 4.5)
        b = Geo()
        b.tube([(0, -L / 2, 0), (0, 0, rng.normal(0, 0.2)), (rng.normal(0, 0.3), L * 0.3, 0.1), (rng.normal(0, 0.5), L / 2, rng.uniform(0, 0.6))], rng.uniform(0.05, 0.10), 6, "Rust")
        put(b, x, y, rng.uniform(0, 360), lift=0.12, tilt=6)
    for k in range(26):                                    # tufts of bars
        x, y = spot(0.05, 0.8)
        b = Geo()
        for _ in range(rng.integers(2, 6)):
            L = rng.uniform(0.6, 2.0)
            d = unit(rng.normal(size=3) * (1, 1, 0.5) + (0, 0, 0.7))
            e = rng.normal(0, 0.5, 3) * L
            o = rng.normal(0, 0.15, 3)
            b.tube([o - d * 0.3, o + d * L * 0.4, o + d * L * 0.75 + e * 0.35, o + d * L * 0.9 + e], 0.02, 3, "Rust", smooth=False)
        put(b, x, y, 0, tilt=1)
    # Heaps of bricks: they gather in fans, thick in the middle.
    count = 1150
    fans = [(*spot(0.15, 0.8), rng.uniform(0.7, 2.0), str(rng.choice(bricks, p=[0.75, 0.25]))) for _ in range(13)]
    pts, mats = [], []
    for k in range(count):
        if k % 4 == 0:
            pts.append(spot(0.0, 0.97) if k % 8 else spot(0.7, 1.0))
            mats.append(bricks[k % 10 // 5])
        else:
            x, y, r, m = fans[k % len(fans)]
            pts.append((x + rng.normal(0, r), y + rng.normal(0, r)))
            mats.append(m)
    pts = np.array([(*q, 0.0) for q in pts])
    zs = height(pts)
    for (x, y, _), z, m in zip(pts, zs, mats):
        if math.hypot(x / X, y / Y) > 1.02:
            continue
        s = rng.uniform(1.15, 1.7)
        R = rot(rng.normal(0, 25), rng.normal(0, 25), rng.uniform(0, 360))
        g.box((x, y, max(z, 0.0) + 0.045 * s), (0.215 * s * rng.choice([1, 1, 0.55]), 0.10 * s, 0.07 * s), m, R)
    for k in range(330):                                   # and small broken stone
        x, y = spot(0.0, 1.0) if k % 2 else spot(0.72, 1.0)
        s = rng.uniform(0.18, 0.55)
        rock(g, (x, y, max(float(height((x, y, 0))[0]), 0) + 0.10 * s), s, rng, str(rng.choice(["Inside", "Concrete", bricks[0]], p=[0.5, 0.3, 0.2])))
    me = triangulated(g.mesh("rubble"))
    v, _, _ = arrays(me)
    log("rubble %d: %.1f x %.1f m, %.1f m high" % (i, *(v.max(0) - v.min(0))[:2], v[:, 2].max()))
    export(me, "Rubble_%d" % i, closed=False)


def chunk(i):
    """Loose pieces that fly and roll."""
    rng = np.random.default_rng(900 + i)
    F = Face(0, -1, 0)
    if i == 1:
        g = slab_piece(rng, 3.4, 2.8, 0.34, rebar=9)
    elif i == 2:
        g = wall_piece(rng, 3.8, 3.0, "BrickRed", 0)
    elif i == 3:
        g = column_piece(rng, 3.6, 0.27)
    elif i == 4:
        g = Geo()
        beam(g, (-2.3, 0, 0), (2.3, 0, 0), 0.30, 0.46, "Rust", twist=75, sag=0.45, parts=12)
    elif i == 5:
        g = wall_piece(rng, 3.8, 4.4, "BrickBrown", 1)
    elif i == 6:
        g = lump(rng, 1.5, "Concrete", 9)
        for _ in range(5):
            d = unit(rng.normal(size=3))
            e = rng.normal(0, 0.25, 3)
            g.tube([d * 0.35, d * 0.8, d * 1.05 + e * 0.4, d * 1.2 + e], 0.022, 4, "Rust", smooth=False)
    elif i == 7:
        g = lump(rng, 1.5, "BrickRed", 10, 0.16)
    elif i == 8:
        g = Geo()
        cornice(g, F, -1.35, 1.35, 0.0, "Limestone", dentils=False)
        g.merge(lump(rng, 2.0, "BrickRed", 6, 0.12), None, (0.1, 0.35, -0.75))
    elif i == 9:
        g = slab_piece(rng, 4.6, 2.4, 0.30, rebar=8)
        g.merge(column_piece(rng, 1.6, 0.22), rot(6, 4, 0), (0.6, 0.1, -0.85))
    else:
        g = Geo()
        fire_escape(g, F, -1.6, 1.6, [0.0], IRON, drop=-0.9)
        w = np.concatenate(g.V)
        g.V = [w + noise_vec(w, 0.4, 5) * (0.30, 0.22, 0.42)]
    v = np.concatenate(g.V)
    g.V = [v - (v.max(0) + v.min(0)) / 2]
    export(triangulated(split_warped(g.mesh("chunk"))), "Chunk_%d" % i)


# ------------------------------------------------------------------------------------------------ the list
def tenement_a():
    P = dict(brick1="BrickRed", brick2="BrickPale__D8B98C", stone="Limestone__D9CDB8", iron=IRON, iron2=IRON, trim="PaintedMetal__3E5A48", frame="PaintedMetal__3E5A48",
             roof="RoofTar", wood="Wood", light="Light__FFB45A")
    houses = [
        dict(brick="brick1", win=4, style="hood", shop=("DELI", True), cover="awning", quoins=True, frame="stone"),
        dict(brick="brick2", win=4, style="arch", shop=("LAUNDRY", False), cover="lamps", k=0.965, course=True, flip=1, door="r", cap="stone", paint="iron", frame="iron"),
        dict(brick="brick1", win=5, style="flat", less=1, k=1.04, span=3, course=True, pediment=1.6, ww=1.0),
        dict(brick="brick1", win=4, style="peak", shop=("PIZZA", True), cover="awning", k=0.985, flip=1, door="r", blade="HOTEL", cap="iron", frame="stone"),
        dict(brick="brick2", win=4, style="flat", shop=("HARDWARE", False), cover="shutter", k=0.98, quoins=True, flip=1, frame="iron"),
        dict(brick="brick1", win=5, style="arch", ww=1.0, k=0.955, pediment=1.4, cap="stone", frame="stone", fe=False),
        dict(brick="brick1", win=4, style="hood", shop=("BOOKS", False), cover="awning", less=1, k=1.03, course=True, door="r"),
        dict(brick="brick2", win=4, style="peak", shop=("COFFEE", True), cover="lamps", piers=True, flip=1, cap="iron", paint="iron", frame="stone"),
    ]
    return tenement("Tenement_A", 11, 4, 22.0, 5, 4.1, P, houses, [(1, 1.75, 3.5, 2.6)], {(1, -1): "FURNITURE", (-1, 1): "STORAGE"},
                    [((-20.5, -14.5, 14.5), (5.2, 4.6, 4.2), 31), ((3.5, -16.5, 10.5), (4.2, 4.0, 3.2), 32), ((13.0, 16.0, 14.5), (4.8, 4.4, 4.0), 33),
                     ((-10.4, -16.4, 21.8), (3.0, 2.2, 2.3), 34)], 6.0)


def tenement_b():
    P = dict(brick1="BrickBrown", brick2="BrickRed", stone="Limestone__C9B394", iron=IRON, iron2=IRON, trim="PaintedMetal__6B2A22", frame="PaintedMetal__6B2A22",
             roof="RoofTar", wood="Wood", light="Light__FFC27A")
    houses = [
        dict(brick="brick2", win=4, style="peak", shop=("PHARMACY", True), cover="lamps", quoins=True, k=0.99, cap="trim", frame="stone", blade="DRUGS"),
        dict(brick="brick1", win=5, style="hood", ww=1.0, span=3, pediment=1.7, course=True, cap="stone", frame="stone", k=0.975),
        dict(brick="brick2", win=4, style="arch", shop=("BAKERY", True), cover="awning", less=1, k=1.05, piers=True, flip=1, cap="iron", frame="iron"),
        dict(brick="brick1", win=4, style="flat", shop=("BOOKS", False), cover="awning", door="r", course=True, flip=1, paint="iron"),
        dict(brick="brick1", win=4, style="hood", shop=("TAILOR", False), cover="lamps", k=0.97, cap="iron", frame="stone", paint="iron"),
        dict(brick="brick2", win=4, style="flat", shop=("WINES", True), cover="shutter", door="r", flip=1, toparch=True, k=1.0),
        dict(brick="brick1", win=5, style="peak", ww=1.0, pediment=1.5, less=1, k=1.03, cap="stone", fe=False),
        dict(brick="brick2", win=4, style="arch", shop=("FLOWERS", False), cover="awning", quoins=True, k=0.98, frame="stone"),
    ]
    return tenement("Tenement_B", 23, 4, 26.0, 6, 4.1, P, houses, [(0, 1.85, 3.8, 3.0), (6, 1.6, 3.2, 2.4)], {(1, 1): "PIANOS", (-1, -1): "HATS"},
                    [((20.0, -14.0, 16.5), (5.4, 5.0, 4.8), 41), ((-6.0, -16.2, 12.0), (4.6, 4.4, 3.6), 42), ((-14.0, 16.0, 17.0), (5.0, 4.4, 4.2), 43),
                     ((-19.5, -16.2, 25.0), (3.4, 2.4, 2.4), 44)], 6.0)


def tenement_c():
    P = dict(brick1="BrickRed", brick2="BrickBrown", stone="Limestone__E3DACA", iron=IRON, iron2=IRON, trim="PaintedMetal__2F4A5C", frame="PaintedMetal__2F4A5C",
             roof="RoofTar", wood="Wood", light="Light__FF7A3C")
    houses = [
        dict(brick="brick2", win=5, style="hood", shop=("PAWN SHOP", True), cover="awning", span=2, course=True, frame="stone", k=0.98),
        dict(brick="brick1", win=6, style="arch", ww=1.0, span=2, pediment=2.2, quoins=True, cap="stone", frame="stone"),
        dict(brick="brick2", win=5, style="peak", shop=("DINER", True), cover="lamps", door="r", less=1, k=1.04, piers=True, flip=1, cap="iron", paint="iron", blade="ROOMS"),
        dict(brick="brick1", win=5, style="flat", shop=("SHOES", False), cover="shutter", door="r", toparch=True, k=0.985, quoins=True),
        dict(brick="brick2", win=5, style="arch", shop=("GROCERY", True), cover="awning", less=1, k=1.05, cap="stone", frame="stone", flip=1),
        dict(brick="brick1", win=6, style="hood", ww=1.0, span=2, pediment=2.0, course=True, k=0.975, cap="trim"),
    ]
    return tenement("Tenement_C", 37, 3, 30.0, 7, 4.2, P, houses, [(1, 2.0, 4.2, 3.4), (3, 1.7, 3.4, 2.6)], {(-1, -1): "ALES", (1, 1): "MOVING"},
                    [((-19.5, -14.0, 18.0), (6.0, 5.2, 5.6), 51), ((6.5, -16.2, 12.5), (4.8, 4.4, 4.0), 52), ((14.0, 15.5, 20.0), (5.6, 5.0, 5.0), 53),
                     ((-2.0, -16.2, 29.3), (3.6, 2.4, 2.4), 54)], 6.5)


def loft_a():
    P = dict(brick1="BrickRed", front="PaintedMetal__CFC6B0", stone="Limestone__BFB6A4", iron=IRON, iron2=IRON, trim="PaintedMetal__4A5A50", frame="PaintedMetal__4A5A50",
             door="PaintedMetal__4A5A50", roof="RoofTar", wood="Wood", light="Light__FFC27A")
    u = dict(x0=-22.0, x1=22.0, top=26.0, n=5, front="front", bays=15, round=True, arches="top", arch=0.75, key=False, frame="trim", dock=(1, 2, 3), dock2=(10, 11, 12),
             doors=(7,), year="1884", fe=10, sky=2, bulk=-5.0)
    return loft("Loft_A", 61, 26.0, 5, 4.9, P, [u], [(0, 9.0, 4.5, 2.1, 4.2, 3.4)], {-1: ["PAPER", "TWINE"], 1: ["BUTTONS"]},
                [((21.0, -14.5, 15.0), (5.6, 5.0, 4.8), 71), ((-9.0, -16.0, 11.5), (5.0, 4.4, 3.8), 72), ((-12.0, 15.8, 17.5), (5.6, 4.6, 4.4), 73),
                 ((-4.0, -16.2, 25.2), (3.6, 2.4, 2.4), 74)], 6.5)


def loft_b():
    P = dict(brick1="BrickBrown", front="PaintedMetal__D9D6CC", front2="PaintedMetal__5E7285", stone="Limestone__BFB6A4", iron=IRON, iron2=IRON, trim=IRON, frame=IRON,
             door=IRON, roof="RoofTar", wood="Wood", light="Light__FFB45A")
    u = [dict(x0=-22.0, x1=-1.0, top=32.0, n=6, front="front", bays=7, round=True, arches="all", arch=0.55, key=True, frame="iron", dock=(4, 5), dock2=(1, 2), doors=(1,),
              year="1879", fe=2, sky=1, bulk=0.0),
         dict(x0=-1.0, x1=22.0, top=30.4, n=6, front="front2", bays=8, round=False, arches="top", arch=0.6, key=True, frame="iron", dock=(1, 2, 3), dock2=(), doors=(6,),
              fe=3, sky=1, ck=1.35, bulk=0.0, sign=("GALLERY", "STUDIOS"), signx=7.0)]
    return loft("Loft_B", 67, 32.0, 6, 5.0, P, u, [(1, 5.0, -10.5, 2.0, 4.0, 3.2), (0, -17.0, 10.5, 1.8, 3.6, 2.8)], {-1: ["SILKS"], 1: ["CORSETS", "GLOVES"]},
                [((-20.5, -14.5, 18.5), (5.8, 5.0, 5.4), 81), ((9.0, -16.0, 13.5), (5.2, 4.6, 4.4), 82), ((3.0, 15.8, 21.0), (5.8, 4.8, 5.0), 83),
                 ((14.0, -16.2, 29.8), (3.8, 2.4, 2.4), 84)], 6.8)


def loft_c():
    P = dict(brick1="BrickRed", front="PaintedMetal__8E4A35", stone="Limestone__CDC2AC", iron=IRON, iron2=IRON, trim="PaintedMetal__D8CDB4", frame="PaintedMetal__D8CDB4",
             door="PaintedMetal__D8CDB4", roof="RoofTar", wood="Wood", light="Light__FFC27A")
    u = dict(x0=-22.0, x1=22.0, top=38.0, n=8, front="front", bays=15, round=False, arches="all", arch=0.62, key=True, frame="trim", dock=(9, 10, 11), dock2=(2, 3),
             doors=(4, 7), year="1901", fe=1, sky=2, bulk=4.0, sign=("FURNITURE", "FURNITURE"), signx=-4.6, ck=1.4)
    return loft("Loft_C", 73, 38.0, 8, 5.2, P, [u], [(0, -9.0, 5.0, 2.2, 4.4, 3.8), (0, 14.5, -6.0, 1.9, 3.8, 3.0)], {-1: ["DRY", "GOODS"], 1: ["TOYS", "LAMPS"]},
                [((-20.5, 14.0, 22.5), (6.2, 5.4, 6.4), 91), ((6.0, -15.8, 16.0), (5.8, 4.8, 5.2), 92), ((20.5, -14.0, 26.5), (6.0, 5.0, 5.2), 93),
                 ((-8.0, -16.2, 37.2), (4.4, 2.6, 2.8), 94)], 7.0)


def warehouse_a():
    P = dict(brick1="BrickRed", brick2="BrickBrown", stone="Limestone__B8AE9C", iron=IRON, iron2=IRON, trim="PaintedMetal__4E6B5E", frame="PaintedMetal__4E6B5E",
             door="Corrugated__8C9AA0", roof="RoofTar", light="Light__FFB45A")
    return warehouse("Warehouse_A", 83, 20.0, 3, 4.8, P, True, [], {-1: ["COFFEE", "SUGAR"], 1: ["SPICES"]}, ("BONDED STORES", ""),
                     [((-20.5, -14.5, 11.5), (5.6, 5.0, 4.2), 101), ((9.0, -16.0, 11.0), (5.0, 4.4, 3.6), 102), ((-6.0, 16.0, 12.0), (5.2, 4.6, 4.0), 103),
                      ((18.0, 15.8, 16.6), (3.6, 2.6, 2.4), 104)], 5.8)


def warehouse_b():
    P = dict(brick1="BrickBrown", brick2="BrickBrown", stone="Limestone__CFC4AE", iron=IRON, iron2=IRON, trim="PaintedMetal__7A3428", frame="PaintedMetal__7A3428",
             door="Corrugated__B0A48C", roof="RoofTar", wood="Wood", light="Light__FFC27A")
    return warehouse("Warehouse_B", 89, 25.0, 5, 4.8, P, False, [(-1.0, 6.5, 2.2, 4.2, 3.0)], {-1: ["ROPE", "TAR"], 1: ["COTTON"]}, ("COLD STORAGE", "PIER 9"),
                     [((20.5, -14.5, 14.5), (5.8, 5.0, 4.8), 111), ((-8.0, -16.0, 12.0), (5.2, 4.6, 4.0), 112), ((10.0, 16.0, 16.0), (5.6, 4.8, 4.4), 113),
                      ((-19.0, 15.8, 23.8), (3.8, 2.6, 2.6), 114)], 6.4)


BUILDINGS = {"Tenement_A": tenement_a, "Tenement_B": tenement_b, "Tenement_C": tenement_c, "Loft_A": loft_a, "Loft_B": loft_b, "Loft_C": loft_c,
             "Warehouse_A": warehouse_a, "Warehouse_B": warehouse_b}


def fresh():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.scale_length = 0.01


def work(names):
    for name in names:
        fresh()
        if name == "Rubble":
            for i in range(1, 6):
                rubble(i)
            for i in range(1, 11):
                chunk(i)
        else:
            b = BUILDINGS[name]()
            make_versions(b)
            with open(os.path.join(OUT, ".low_%s.json" % name), "w") as f:
                json.dump(b.info, f)


def main():
    os.makedirs(OUT, exist_ok=True)
    if "--work" in ARGS:
        return work(ARGS[ARGS.index("--work") + 1].split(","))
    names = list(BUILDINGS) + ["Rubble"]
    if "--only" in ARGS:
        names = ARGS[ARGS.index("--only") + 1].split(",")
    todo, running, failed = list(names), [], []
    while todo or running:
        while todo and len(running) < 4:
            name = todo.pop(0)
            running.append((name, subprocess.Popen([bpy.app.binary_path, "-b", "--factory-startup", "--python-exit-code", "1", "-P", os.path.abspath(__file__),
                                                    "--", "--work", name, "--out", OUT], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)))
        name, p = running.pop(0)
        text = p.communicate()[0]
        print("\n".join(x for x in text.splitlines() if x.startswith("[low") or p.returncode), flush=True)
        if p.returncode:
            failed.append(name)
    path = os.path.join(OUT, "Buildings_low.json")
    info = {}
    if os.path.exists(path):
        with open(path) as f:
            info = {b["name"]: b for b in json.load(f)}
    for name in BUILDINGS:
        part = os.path.join(OUT, ".low_%s.json" % name)
        if os.path.exists(part):
            with open(part) as f:
                info[name] = json.load(f)
            os.remove(part)
    with open(path, "w", newline="\n") as f:
        f.write("[\n" + ",\n".join("  " + json.dumps(info[n]) for n in BUILDINGS if n in info) + "\n]\n")
    log("FAILED: " + ", ".join(failed) if failed else "all done")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
