"""Builds the medium class of the city: prewar apartment houses, art-deco offices and 1960s slabs, 62-118 m tall.

Run:  blender -b --factory-startup -P make_city_mid.py [-- --only Prewar_A,Deco_B] [--jobs 4] [--out DIR]

Writes Art/Generated/City/SM_<Name>{,_Damaged,_Stump,_Top}.fbx and Buildings_mid.json.

How it works
  1. Everything with square corners (walls, window reveals, frames, slabs, columns, rooms, piers) is painted as boxes into
     one block grid with uneven spacing. The surface of the painted cells is one exact, closed solid: no overlapping
     parts, no T-junctions. Flat areas are then covered with as few triangles as possible.
  2. Everything else (cornices, tanks, fire escapes, signs) is a closed shell of its own, sunk a little into the solid.
  3. Damage is cut out with rough volumes which know where the floors and columns are, so those stick out of the holes.
     Bent rebar, hanging slabs and debris are then grown from the broken faces.
  4. One rough sheet divides the damaged building into stump and top. Whatever is left hanging in the air is removed.
  5. Texture coordinates are a function of place and direction, so they always line up, also on the broken versions.
Units are metres in here and centimetres in the files.
"""
import json
import math
import os
import subprocess
import sys
import time

import bpy
import numpy as np
import openvdb
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import delaunay_2d_cdt

T0 = time.time()
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "..", "Art", "Generated", "City"))
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if "--out" in ARGS:
    OUT = ARGS[ARGS.index("--out") + 1]

AIR, PART, VOID = 0, 254, 255       # codes in the block grid; 1..253 are materials
WALL = 0.8                          # thickness of outer walls
SLAB = 0.45                         # thickness of floors


def log(*a):
    print("[mid %6.1fs]" % (time.time() - T0), *a, flush=True)


# ------------------------------------------------------------------------------------------------ noise
_rng = np.random.default_rng(5)
_PERM = np.tile(_rng.permutation(256), 3).astype(np.int32)
_G = _rng.normal(size=(256, 3))
_G = (_G / np.linalg.norm(_G, axis=1, keepdims=True)).astype(np.float32)


def noise(p, freq=1.0, seed=0.0):
    """Gradient noise, about -1..1."""
    p = np.asarray(p, np.float32) * freq + np.float32(seed * 17.31 + 300.5)
    i = np.floor(p)
    f = p - i
    i = i.astype(np.int32) & 255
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


def noise2(x, y, freq, seed):
    return noise(np.stack([x, y, np.full_like(x, seed * 3.17)], 1), freq, seed)


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


# ------------------------------------------------------------------------------------------------ small closed shells
def ears(poly):
    """Triangles of a simple counter-clockwise polygon: always cut off the best shaped corner that is free."""
    pts = [tuple(p) for p in poly]
    idx, out = list(range(len(pts))), []

    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    while len(idx) > 3:
        best, score = 0, -1e9
        for k in range(len(idx)):
            a, b, c = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            area = cross(pts[a], pts[b], pts[c])
            long = max(math.dist(pts[a], pts[b]), math.dist(pts[b], pts[c]), math.dist(pts[c], pts[a]))
            shape = area / max(long * long, 1e-12)
            if area <= 1e-12 or any(cross(pts[a], pts[b], pts[q]) > 1e-12 and cross(pts[b], pts[c], pts[q]) > 1e-12
                                    and cross(pts[c], pts[a], pts[q]) > -1e-12 for q in idx if q not in (a, b, c)):
                shape -= 10
            if shape > score:
                best, score = k, shape
        out.append((idx[best - 1], idx[best], idx[(best + 1) % len(idx)]))
        idx.pop(best)
    out.append(tuple(idx))
    turned = min(cross(*(pts[q] for q in t)) for t in out)
    if turned < -1e-5:
        log("WARNING: a cap has a face turned inside out (%.5f)" % turned)
    return out


def loft(rings, closed=False):
    """Rings of points (each a closed loop) joined to a solid; the ends are capped, or joined to each other when closed."""
    n, m = len(rings[0]), len(rings)
    V = np.concatenate([np.asarray(r, float) for r in rings])
    F = []
    for i in range(m if closed else m - 1):
        a, b = i * n, ((i + 1) % m) * n
        for k in range(n):
            l = (k + 1) % n
            F += [(a + k, a + l, b + l), (a + k, b + l, b + k)]
    if not closed:
        for r, base, flip in ((rings[0], 0, True), (rings[-1], (m - 1) * n, False)):
            r = np.asarray(r, float)
            # flatten the ring to 2D along its own normal
            nrm = np.zeros(3)
            for k in range(n):
                nrm += np.cross(r[k] - r[0], r[(k + 1) % n] - r[0])
            nrm = unit(nrm)
            x = unit(np.cross(nrm, (0.31, 0.77, 0.55)))
            y = np.cross(nrm, x)
            for t in ears(np.stack([r @ x, r @ y], 1)):
                F.append(tuple(base + q for q in (t[::-1] if flip else t)))
    return V, np.array(F, int)


def volume(V, F):
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    return float((a * np.cross(b, c)).sum() / 6)


BOX_F = np.array([(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4), (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6),
                  (1, 3, 5), (3, 7, 5)])


def rock(rng, r, n=9):
    """A little broken lump: hull of a few points."""
    import bmesh
    bm = bmesh.new()
    p = rng.normal(size=(n, 3))
    p = p / np.linalg.norm(p, axis=1, keepdims=True) * rng.uniform(0.7, 1.0, (n, 1)) * np.asarray(r)
    for q in p:
        bm.verts.new(q)
    res = bmesh.ops.convex_hull(bm, input=bm.verts)
    for v in [v for v in bm.verts if not v.link_faces]:
        bm.verts.remove(v)
    bm.verts.index_update()
    V = np.array([v.co for v in bm.verts])
    F = np.array([[v.index for v in f.verts] for f in bm.faces if len(f.verts) == 3], int)
    bm.free()
    return V, F


_TEXT = {}


def text_shape(s, size, depth):
    """Letters as closed solids: x along the line, y up, z out of the wall. Centred in x."""
    key = (s, size, depth)
    if key not in _TEXT:
        c = bpy.data.curves.new("t", "FONT")
        c.body, c.size, c.resolution_u, c.align_x, c.fill_mode = s, size, 5 if size > 2 else 2, "CENTER", "FRONT"
        o = bpy.data.objects.new("t", c)
        bpy.context.collection.objects.link(o)
        me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        me.calc_loop_triangles()
        V = np.array([v.co for v in me.vertices])
        F = np.array([t.vertices for t in me.loop_triangles])
        P = V[F]
        turn = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])[:, 2]
        F[turn < 0] = F[turn < 0][:, ::-1]
        # The outline is made of the edges that belong to one triangle only; walls stand on those.
        e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
        have = {tuple(k) for k in e.tolist()}
        rim = np.array([k for k in have if k[::-1] not in have])
        rim = rim[np.lexsort(rim.T)]
        n = len(V)
        side = np.concatenate([np.stack([rim[:, 0] + n, rim[:, 1] + n, rim[:, 1]], 1), np.stack([rim[:, 0] + n, rim[:, 1], rim[:, 0]], 1)])
        F = np.concatenate([F, F[:, ::-1] + n, side])
        V = np.concatenate([V + (0, 0, depth / 2), V - (0, 0, depth / 2)])
        assert open_edges(F) == 0, "letters are not closed: " + s
        _TEXT[key] = (V, F)
        bpy.data.objects.remove(o)
    return _TEXT[key]


# ------------------------------------------------------------------------------------------------ building: what is painted where
class Building:
    def __init__(self, name, kind, seed):
        self.name, self.type, self.rng = name, kind, np.random.default_rng(seed)
        self.mats = ["Inside"]                          # code 1
        self.ops, self.shells, self.glass = [], [], []
        self.slabs, self.columns, self.cores = [], [], []
        self.facades = 0
        self.bites, self.small = [], []
        self.lost = []                                  # places where only ornament is torn off

    def m(self, name):
        if name not in self.mats:
            self.mats.append(name)
        return self.mats.index(name) + 1

    # --- block grid. mode: all, air (only empty cells), solid (only full ones), void (only rooms), part (only partitions)
    def paint(self, x0, x1, y0, y1, z0, z1, code, mode="all"):
        if isinstance(code, str):
            code = self.m(code)
        q = [round(v * 1000) for v in (x0, x1, y0, y1, z0, z1)]
        if q[0] < q[1] and q[2] < q[3] and q[4] < q[5]:
            self.ops.append((*q, code, mode))

    # --- shells
    def shell(self, V, F, mat):
        V, F = np.asarray(V, float), np.asarray(F, int)
        if volume(V - V.mean(0), F) < 0:
            F = F[:, ::-1]
        self.shells.append((V, F, self.m(mat)))

    def box(self, x0, x1, y0, y1, z0, z1, mat):
        V = np.array([(x, y, z) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)], float)
        self.shell(V, BOX_F, mat)

    def bar(self, p, q, w, h, mat, up=(0, 0, 1)):
        """Straight bar with a rectangular section, w across and h along `up`."""
        p, q = np.asarray(p, float), np.asarray(q, float)
        t = unit(q - p)
        s = np.cross(t, up)
        if np.linalg.norm(s) < 1e-3:
            s = np.cross(t, (0, 1, 0))
        s = unit(s) * w / 2
        u = unit(np.cross(s, t)) * h / 2
        self.shell(*loft([[c - s - u, c + s - u, c + s + u, c - s + u] for c in (p, q)]), mat)

    def pipe(self, pts, r, mat, n=6):
        pts = np.asarray(pts, float)
        T = np.gradient(pts, axis=0) if len(pts) > 2 else np.repeat((pts[1] - pts[0])[None], 2, 0)
        T /= np.linalg.norm(T, axis=1, keepdims=True)
        s = np.cross(T[0], (0.3, 0.2, 0.93) if abs(T[0][2]) < 0.8 else (0.9, 0.3, 0.1))
        rings = []
        a = np.arange(n) / n * 2 * math.pi
        for p, t in zip(pts, T):
            s = unit(s - t * (s @ t))
            u = np.cross(t, s)
            rings.append(p + r * (np.cos(a)[:, None] * s + np.sin(a)[:, None] * u))
        self.shell(*loft(rings), mat)

    def lathe(self, x, y, prof, mat, n=16, turn=0.0):
        """Solid of revolution about the upright axis at x, y; prof = [(radius, z), ...] from bottom to top."""
        a = (np.arange(n) + turn) / n * 2 * math.pi
        self.shell(*loft([np.stack([x + r * np.cos(a), y + r * np.sin(a), np.full(n, z)], 1) for r, z in prof]), mat)

    def sweep(self, path, prof, mat, closed=True):
        """Moulding: the section prof = [(outward, z), ...] swept along a flat path that has the building on its left."""
        path = np.asarray(path, float)
        n, rings = len(path), []
        for i in range(n):
            a = path[i] - path[i - 1] if closed or i else path[1] - path[0]
            b = path[(i + 1) % n] - path[i] if closed or i < n - 1 else path[-1] - path[-2]
            na, nb = (np.array([v[1], -v[0]]) / np.linalg.norm(v) for v in (a, b))
            o = (na + nb) / (1 + na @ nb)
            rings.append([(*(path[i] + o * d), z) for d, z in prof])
        self.shell(*loft(rings, closed), mat)

    def text(self, face, s, u, d, z, size, mat, depth=0.12):
        V, F = text_shape(s, size, depth)
        self.shell(np.array([face.p(u + v[0], d + v[2], z + v[1]) for v in V]), F, mat)


class Face:
    """A flat piece of facade. u runs to the right as seen from outside, d outwards, z up."""

    def __init__(self, b, side, plane, u0, u1, kind="street"):
        self.b, self.side, self.plane, self.u0, self.u1, self.kind = b, side, plane, u0, u1, kind
        b.facades += 1
        self.first = 100 * b.facades

    def p(self, u, d, z):
        s, q = self.side, self.plane
        return {"-y": (u, q - d, z), "+y": (-u, q + d, z), "+x": (q + d, u, z), "-x": (q - d, -u, z)}[s]

    def _box(self, u0, u1, d0, d1, z0, z1):
        a, b = self.p(u0, d0, z0), self.p(u1, d1, z1)
        return min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1]), z0, z1

    def add(self, u0, u1, d0, d1, z0, z1, mat, mode="all"):
        self.b.paint(*self._box(u0, u1, d0, d1, z0, z1), mat, mode)

    def cut(self, u0, u1, d0, d1, z0, z1):
        self.b.paint(*self._box(u0, u1, d0, d1, z0, z1), AIR)

    def pane(self, u0, u1, d, z0, z1, col, row, rec=None, cols=1, rows=1):
        """Glass whose outside lies at d. rec: the whole window this pane belongs to."""
        self.add(u0, u1, d - 0.06, d, z0, z1, "Glass")
        r = rec or (u0, u1, z0, z1)
        self.b.glass.append((self.side, self.plane, d, *r, self.first + col, row, cols, rows))

    def shell_box(self, u0, u1, d0, d1, z0, z1, mat):
        self.b.box(*self._box(u0, u1, d0, d1, z0, z1), mat)

    def prof(self, u0, u1, pts, mat):
        """Section [(d, z), ...] pulled along u."""
        self.b.shell(*loft([[self.p(u, d, z) for d, z in pts] for u in (u0, u1)]), mat)

    def plate(self, pts, d0, d1, mat):
        """Outline [(u, z), ...] pulled along d."""
        self.b.shell(*loft([[self.p(u, d, z) for u, z in pts] for d in (d0, d1)]), mat)

    def pipe(self, pts, r, mat, n=6):
        self.b.pipe([self.p(*q) for q in pts], r, mat, n)

    def bar(self, a, c, w, h, mat, up=(0, 0, 1)):
        self.b.bar(self.p(*a), self.p(*c), w, h, mat, up)


# ------------------------------------------------------------------------------------------------ block grid -> triangles
def _corner_table():
    """For the 8 cells round a grid point: is the surface there a single sheet?"""
    def one(cells):
        cells = set(cells)
        if not cells:
            return True
        todo = [cells.pop()]
        while todo:
            c = todo.pop()
            for bit in (1, 2, 4):
                if c ^ bit in cells:
                    cells.discard(c ^ bit)
                    todo.append(c ^ bit)
        return not cells
    return np.array([not (one(i for i in range(8) if k >> i & 1) and one(i for i in range(8) if not k >> i & 1))
                     for k in range(256)])


def mesh_grid(b):
    A = [np.array(sorted({o[i] for o in b.ops} | {o[i + 1] for o in b.ops})) for i in (0, 2, 4)]
    at = [{v: k + 1 for k, v in enumerate(a)} for a in A]
    M = np.zeros([len(a) + 1 for a in A], np.uint8)
    for x0, x1, y0, y1, z0, z1, code, mode in b.ops:
        s = M[at[0][x0]:at[0][x1], at[1][y0]:at[1][y1], at[2][z0]:at[2][z1]]
        if mode == "all":
            s[...] = code
        elif mode == "air":
            s[s == AIR] = code
        elif mode == "void":
            s[s == VOID] = code
        elif mode == "part":
            s[s == PART] = code
        else:
            s[(s != AIR) & (s != VOID)] = code
    M[M == PART] = 1
    size = [np.concatenate([[1e6], np.diff(a) / 1000.0, [1e6]]) for a in A]
    full = lambda q: (q != AIR) & (q != VOID)
    STEP = 96                                           # work in slices along x, the whole grid can be gigabytes
    # Where cells only meet along an edge or at a corner, fill the smallest gap.
    bad, filled = _corner_table(), []
    for _ in range(40):
        where = []
        for i0 in range(0, M.shape[0] - 1, STEP):
            S = full(M[i0:i0 + STEP + 1])
            code = np.zeros([n - 1 for n in S.shape], np.uint8)
            for k in range(8):
                dx, dy, dz = k & 1, k >> 1 & 1, k >> 2 & 1
                code |= (S[dx:S.shape[0] - 1 + dx, dy:S.shape[1] - 1 + dy, dz:S.shape[2] - 1 + dz].astype(np.uint8) << k)
            where += [(i + i0, j, k) for i, j, k in np.argwhere(bad[code])]
        if not where:
            break
        for i, j, k in where:
            cells = [(i + (q & 1), j + (q >> 1 & 1), k + (q >> 2 & 1)) for q in range(8)]
            empty = [c for c in cells if M[c] in (AIR, VOID)]
            solid = [c for c in cells if M[c] not in (AIR, VOID)]
            if not empty or not solid:
                continue
            c = min(empty, key=lambda c: size[0][c[0]] * size[1][c[1]] * size[2][c[2]])
            filled.append(size[0][c[0]] * size[1][c[1]] * size[2][c[2]])
            M[c] = 1 if M[c] == VOID else M[min(solid, key=lambda f: abs(f[0] - c[0]) + abs(f[1] - c[1]) + abs(f[2] - c[2]))]
    else:
        log(b.name, "WARNING: grid still not clean")

    # Signed labels of the faces between neighbouring cells (+ when the solid is on the low side), and the grid points where
    # the surface turns or changes its material. Both are kept as lists.
    found, points, leak = [[], [], []], [], 0

    def labels(m, a):
        lo, hi = [slice(None)] * 3, [slice(None)] * 3
        lo[a], hi[a] = slice(0, m.shape[a] - 1), slice(1, m.shape[a])
        lo, hi = m[tuple(lo)], m[tuple(hi)]
        sl, sh = full(lo), full(hi)
        lab = np.zeros(lo.shape, np.int16)
        t = sl & ~sh
        lab[t] = np.where(hi[t] == VOID, 1, lo[t]).astype(np.int16)
        t = sh & ~sl
        lab[t] = -np.where(lo[t] == VOID, 1, hi[t]).astype(np.int16)
        t = ~sl & ~sh
        return lab, int((lo[t] != hi[t]).sum())
    for i0 in range(0, M.shape[0] - 1, STEP):
        m = M[i0:i0 + STEP + 1]
        (FX, l0), (FY, l1), (FZ, l2) = (labels(m, a) for a in range(3))
        leak += l0 + l1 + l2
        EX = (FY[:, :, :-1] != FY[:, :, 1:]) | (FZ[:, :-1] != FZ[:, 1:])
        EY = (FX[:, :, :-1] != FX[:, :, 1:]) | (FZ[:-1, :, :] != FZ[1:, :, :])
        EZ = (FX[:, :-1] != FX[:, 1:]) | (FY[:-1] != FY[1:])
        e = [EX[:-1], EX[1:], EY[:, :-1], EY[:, 1:], EZ[:, :, :-1], EZ[:, :, 1:]]
        cnt = sum(q.astype(np.uint8) for q in e)
        need = (cnt > 0) & ~((cnt == 2) & ((e[0] & e[1]) | (e[2] & e[3]) | (e[4] & e[5])))
        points.append(np.argwhere(need) + (i0, 0, 0))
        for a, lab in enumerate((FX, FY[:-1], FZ[:-1])):
            w = np.argwhere(lab)
            found[a].append(np.concatenate([w + (i0, 0, 0), lab[tuple(w.T)][:, None]], 1).astype(np.int32))
    log(b.name, "grid", M.shape, "filled", len(filled), "biggest %.3f m3" % max(filled, default=0), "leaks", leak)
    points = np.concatenate(points)
    shape = tuple(n - 1 for n in M.shape)
    cells = M.shape
    del M

    def by_plane(rows, axis):
        rows = rows[np.argsort(rows[:, axis], kind="stable")]
        i, first = np.unique(rows[:, axis], return_index=True)
        return dict(zip(i.tolist(), np.split(rows, first[1:])))
    C = [a / 1000.0 for a in A]
    keys, mats = [], []
    for axis, u, v in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
        turns = by_plane(points, axis)
        for i, rows in by_plane(np.concatenate(found[axis]), axis).items():
            lab = np.zeros((cells[u], cells[v]), np.int32)
            lab[rows[:, u], rows[:, v]] = rows[:, 3]
            nd = np.zeros((shape[u], shape[v]), bool)
            nd[turns[i][:, u], turns[i][:, v]] = True
            segs = []
            for flip in (False, True):
                q, w = (lab.T, nd.T) if flip else (lab, nd)
                run = q[1:-1, :-1] != q[1:-1, 1:]       # cell along u, grid line in v
                g, c = np.nonzero(run.T)                # line, cell (cell c spans points c..c+1)
                start, end = w[c, g], w[c + 1, g]
                p0 = np.stack([c[start], g[start]], 1)
                p1 = np.stack([c[end] + 1, g[end]], 1)
                assert len(p0) == len(p1)
                if flip:
                    p0, p1 = p0[:, ::-1], p1[:, ::-1]
                segs.append(np.stack([p0, p1], 1))
            segs = np.concatenate(segs)
            pts, inv = np.unique(segs.reshape(-1, 2), axis=0, return_inverse=True)
            inv = inv.reshape(-1, 2)
            co = np.stack([C[u][pts[:, 0]], C[v][pts[:, 1]]], 1)
            vs, _, fs, orig, _, _ = delaunay_2d_cdt([Vector(q) for q in co], inv.tolist(), [], 0, 1e-6, True)
            assert len(vs) == len(co), "the triangulation moved points"
            back = np.array([o[0] for o in orig])
            fs = np.array(fs)
            mid = np.array(vs)[fs].mean(1)
            t = lab[np.searchsorted(C[u], mid[:, 0]), np.searchsorted(C[v], mid[:, 1])]
            keep = t != 0
            fs, t = back[fs[keep]], t[keep]
            fs[t < 0] = fs[t < 0][:, ::-1]
            grid = np.zeros((len(pts), 3), np.int64)
            grid[:, axis], grid[:, u], grid[:, v] = i, pts[:, 0], pts[:, 1]
            keys.append(np.ravel_multi_index(grid[fs.reshape(-1)].T, shape))
            mats.append(np.abs(t))
    keys, mats = np.concatenate(keys), np.concatenate(mats)
    code, F = np.unique(keys, return_inverse=True)
    ijk = np.stack(np.unravel_index(code, shape), 1)
    V = np.stack([C[a][ijk[:, a]] for a in range(3)], 1)
    return V, F.reshape(-1, 3), mats.astype(np.int32)


# ------------------------------------------------------------------------------------------------ mesh tools
def join(parts):
    V, F, M, n = [], [], [], 0
    for v, f, m in parts:
        if len(f):
            V.append(v)
            F.append(np.asarray(f) + n)
            M.append(np.broadcast_to(m, len(f)))
            n += len(v)
    if not V:
        return np.zeros((0, 3)), np.zeros((0, 3), int), np.zeros(0, int)
    return np.concatenate(V), np.concatenate(F), np.concatenate(M).astype(np.int32)


def compact(V, F, M):
    used, inv = np.unique(F, return_inverse=True)
    return V[used], inv.reshape(-1, 3), M


def open_edges(F):
    """Number of directed edges which do not have exactly one partner running the other way."""
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]).astype(np.int64)
    n = int(F.max()) + 1 if len(F) else 1
    a, ca = np.unique(e[:, 0] * n + e[:, 1], return_counts=True)
    r = np.unique(e[:, 1] * n + e[:, 0])
    return int((ca > 1).sum() + len(np.setxor1d(a, r)))


def islands(F, n):
    lab = np.arange(n)
    while True:
        lo = lab[F].min(1)
        new = lab.copy()
        for k in range(3):
            np.minimum.at(new, F[:, k], lo)
        new = new[new]
        if (new == lab).all():
            break
        lab = new
    return np.unique(lab[F[:, 0]], return_inverse=True)[1]


def island_volumes(V, F, isl):
    c = V.mean(0)
    a, b, d = V[F[:, 0]] - c, V[F[:, 1]] - c, V[F[:, 2]] - c
    return np.bincount(isl, (a * np.cross(b, d)).sum(1) / 6)


def to_mesh(name, V, F, M, mats):
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", (np.asarray(V) * 100).astype(np.float32).ravel())
    me.loops.add(len(F) * 3)
    me.loops.foreach_set("vertex_index", np.asarray(F, np.int32).ravel())
    me.polygons.add(len(F))
    me.polygons.foreach_set("loop_start", np.arange(len(F), dtype=np.int32) * 3)
    for m in mats:
        me.materials.append(bpy.data.materials.get(m) or bpy.data.materials.new(m))
    me.polygons.foreach_set("material_index", (np.asarray(M) - 1).astype(np.int32))
    me.polygons.foreach_set("use_smooth", np.zeros(len(F), bool))
    me.update(calc_edges=True)
    return me


def boolean(A, B, op, mats):
    """A minus or cut with B (fast manifold solver). Faces that come from B keep B's material numbers."""
    if not len(A[1]):
        return A
    assert open_edges(A[1]) == 0 and open_edges(B[1]) == 0, "boolean needs closed solids"
    names = mats + ["Cut"]
    oa, ob = (bpy.data.objects.new(n, to_mesh(n, *q, names)) for n, q in (("a", A), ("b", B)))
    for o in (oa, ob):
        bpy.context.collection.objects.link(o)
    mod = oa.modifiers.new("b", "BOOLEAN")
    mod.operation, mod.solver, mod.object = op, "MANIFOLD", ob
    try:
        mod.material_mode = "INDEX"
    except (AttributeError, TypeError):
        pass
    ev = oa.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    V = np.zeros(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", V)
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    F, P = np.zeros(n * 3, np.int32), np.zeros(n, np.int32)
    me.loop_triangles.foreach_get("vertices", F)
    me.loop_triangles.foreach_get("polygon_index", P)
    M = np.zeros(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", M)
    ev.to_mesh_clear()
    for o in (oa, ob):
        d = o.data
        bpy.data.objects.remove(o)
        bpy.data.meshes.remove(d)
    return V.reshape(-1, 3).astype(float) / 100, F.reshape(-1, 3), M[P] + 1


def drop_loose(V, F, M, name):
    """Keep only what is joined to the biggest piece, through any chain of touching shells."""
    isl = islands(F, len(V))
    vol = island_volumes(V, F, isl)
    n = len(vol)
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    main = int(np.argmax(vol))
    for k in np.nonzero(vol < 0)[0]:                    # rooms belong to the solid round them
        parent[find(int(k))] = find(main)
    core = np.isin(isl, np.nonzero(vol < 0)[0]) | (isl == main)
    rest = np.nonzero(~core)[0]
    base = np.nonzero(core)[0]
    if len(rest):
        vs = V.tolist()
        t0 = BVHTree.FromPolygons(vs, F[base].tolist(), all_triangles=True, epsilon=0.0)
        t1 = BVHTree.FromPolygons(vs, F[rest].tolist(), all_triangles=True, epsilon=0.0)
        for a, c in np.unique(isl[rest[np.array(t1.overlap(t1), int).reshape(-1, 2)]], axis=0):
            parent[find(int(a))] = find(int(c))
        for a in np.unique(isl[rest[np.array(t1.overlap(t0), int).reshape(-1, 2)[:, 0]]]):
            parent[find(int(a))] = find(main)
    keep = np.array([find(k) == find(main) for k in range(n)])
    gone = vol[~keep]
    if len(gone):
        log("  %s: removed %d loose pieces, biggest %.1f m3" % (name, len(gone), gone.max()))
        for q in np.nonzero(~keep)[0] if "--debug" in ARGS else ():
            p = V[F[isl == q]].reshape(-1, 3)
            print("   loose", int(M[isl == q][0]), p.min(0).round(2), p.max(0).round(2))
    k = keep[isl]
    return compact(V, F[k], M[k])


# ------------------------------------------------------------------------------------------------ texture coordinates
def face_uv(b, V, F, M, mats):
    P = V[F]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    a = np.abs(n)
    square = a.max(1) > 0.9995
    names = np.array(mats)[M - 1]
    boxed = square | (names == "Inside")
    ax = np.argmax(a, 1)
    s = np.sign(np.take_along_axis(n, ax[:, None], 1))[:, 0]
    # Right-hand direction T and up direction B of every face as seen from outside.
    T, B = np.zeros_like(n), np.zeros_like(n)
    T[(ax == 0), 1] = s[ax == 0]
    T[(ax == 1), 0] = -s[ax == 1]
    B[(ax != 2), 2] = 1
    T[(ax == 2), 0] = 1
    B[(ax == 2), 1] = 1
    t = np.stack([-n[:, 1], n[:, 0], np.zeros(len(n))], 1)
    flat = a[:, 2] > 0.94
    t[flat] = (1, 0, 0)
    t -= n * (t * n).sum(1, keepdims=True)
    t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
    T[~boxed], B[~boxed] = t[~boxed], np.cross(n, t)[~boxed]
    uv = np.stack([(P * T[:, None]).sum(2), (P * B[:, None]).sum(2)], 2)
    # Windows: number of the column and storey plus the place inside the window.
    g = np.nonzero(names == "Glass")[0]
    if len(g):
        R = b.glass
        side = np.array([{"-y": 0, "+y": 1, "-x": 2, "+x": 3}[r[0]] for r in R])
        R = np.array([r[1:] for r in R])
        c = P[g].mean(1)
        d = n[g]
        fs = np.where(a[g, 1] > 0.99, np.where(d[:, 1] < 0, 0, 1), np.where(a[g, 0] > 0.99, np.where(d[:, 0] < 0, 2, 3), 9))
        lost = 0
        for sd in range(4):
            q, r = np.nonzero(fs == sd)[0], R[side == sd]
            if not len(q) or not len(r):
                continue
            sg, k, l = ((1, 0, 1), (-1, 0, 1), (-1, 1, 0), (1, 1, 0))[sd]
            u = sg * P[g[q]][:, :, k]
            z = P[g[q]][:, :, 2]
            out = (1, -1, 1, -1)[sd] * (r[:, 0] - c[q][:, [l]])         # distance in front of the wall plane
            uc, zc = u.mean(1)[:, None], z.mean(1)[:, None]
            miss = (np.maximum(r[:, 2] - uc, 0) + np.maximum(uc - r[:, 3], 0) + np.maximum(r[:, 4] - zc, 0)
                    + np.maximum(zc - r[:, 5], 0) + np.abs(out - r[:, 1]))
            w = miss.argmin(1)
            lost += int((miss.min(1) > 0.05).sum())
            if "--debug" in ARGS:
                print("lost", sd, c[q][miss.min(1) > 0.05][:12].round(2).tolist())
            r = r[w]
            uv[g[q], :, 0] = r[:, [6]] + r[:, [8]] * np.clip((u - r[:, [2]]) / (r[:, [3]] - r[:, [2]]), 0.002, 0.998)
            uv[g[q], :, 1] = r[:, [7]] + r[:, [9]] * np.clip((z - r[:, [4]]) / (r[:, [5]] - r[:, [4]]), 0.002, 0.998)
        if lost:
            log("  WARNING:", lost, "glass faces without a window")
    return uv


def write(b, suffix, V, F, M):
    """Export one mesh. 'Cut' faces become Inside; unused slots are left out."""
    cut = len(b.mats) + 1
    M = np.where(M == cut, 1, M)
    used = np.unique(M)
    mats = [b.mats[u - 1] for u in used]
    if len(mats) > 10:
        log(b.name, "WARNING: more than 10 slots:", mats)
    uv = face_uv(b, V, F, M, b.mats)
    name = "SM_" + b.name + suffix
    me = to_mesh(name, V, F, np.searchsorted(used, M) + 1, mats)
    lay = me.uv_layers.new(name="UV0")
    lay.uv.foreach_set("vector", uv.astype(np.float32).ravel())
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    path = os.path.join(OUT, name + ".fbx")
    bpy.ops.export_scene.fbx(filepath=path, use_selection=True, object_types={"MESH"}, mesh_smooth_type="FACE", axis_forward="-Z",
                             axis_up="Y", apply_unit_scale=True, use_tspace=False, bake_anim=False, use_metadata=False)
    log("%s: %d triangles, %d slots, open edges %d, %.1f MB, z %.2f..%.2f" % (
        name, len(F), len(mats), open_edges(F), os.path.getsize(path) / 1e6, V[:, 2].min(), V[:, 2].max()))
    bpy.data.objects.remove(o)
    bpy.data.meshes.remove(me)


# ------------------------------------------------------------------------------------------------ damage
def band_z(b, z, edge=0.16):
    """Which floor slab a height lies in (or None), and that height with the slab squeezed to its middle."""
    s = np.full(z.shape, -1)
    q = z.copy()
    for k, (z0, z1) in enumerate(b.slabs):
        w = (z > z0 - edge) & (z < z1 + edge)
        s[w] = k
        q[w] = (z0 + z1) / 2
    return s, q


def bite_mesh(b, c, r, seed, h=0.41):
    """One torn-out hole as a rough closed volume. Floors reach further out than walls, columns are left standing in it."""
    c, r = np.asarray(c, float), np.asarray(r, float)
    rng = np.random.default_rng(seed)
    lo, hi = c - r * 1.45 - 2.5, c + r * 1.45 + 2.5
    n = np.ceil((hi - lo) / h).astype(int)
    ax = [lo[k] + (np.arange(n[k]) + 0.31) * h for k in range(3)]
    g = np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3)
    band, z = band_z(b, g[:, 2])
    p = np.stack([g[:, 0], g[:, 1], z], 1)
    f = np.full(len(p), -99.0)
    rm = float(np.cbrt(r.prod()))
    for k in range(4):                                  # several overlapping blows, not one ball
        o = rng.uniform(-0.48, 0.48, 3) * r if k else np.zeros(3)
        s = rng.uniform(0.5, 0.75) if k else 0.88
        f = np.maximum(f, s * rm * (1 - np.linalg.norm((p - c - o) / (r * s), axis=1)))
    # Masonry comes away in blocks: sample the finer noise in steps, so that edges run in broken courses.
    course = np.floor(p[:, 2] / 0.62)
    q = np.stack([np.floor(p[:, 0] / 0.95 + 0.37 * (course % 3)), np.floor(p[:, 1] / 0.95 + 0.37 * (course % 3)), course], 1)
    w = np.nonzero(np.abs(f) < 6.0)[0]                  # further off the noise cannot change anything
    f[w] += 1.6 * noise(p[w], 0.17, seed) + 1.15 * noise(q[w], 0.61, seed + 1) + 0.35 * noise(g[w], 1.3, seed + 2)
    w = w[band[w] >= 0]
    f[w] -= 0.3 + 2.3 * np.clip(0.45 + 1.2 * noise2(g[w, 0], g[w, 1], 0.27, seed + 3) + 0.5 * noise(g[w], 0.9, seed + 4), 0, 1.4)
    for k, (x, y, w) in enumerate(b.columns):           # columns: most stand, some have lost a length
        d = np.maximum(np.abs(g[:, 0] - x), np.abs(g[:, 1] - y)) - w / 2
        near = d < 0.2
        if not near.any():
            continue
        for z0, z1 in zip([0] + [s[1] for s in b.slabs], [s[0] for s in b.slabs]):
            if z1 < lo[2] or z0 > hi[2]:
                continue
            if rng.random() < 0.55:
                a, e = z0 - 0.5, z1 + 0.5               # whole
            else:                                       # broken: a stub below, sometimes one above
                a, e = z0 - 0.5, z0 + rng.uniform(0.3, 1.8)
            t = near & (g[:, 2] > a) & (g[:, 2] < e + 0.3 * np.sin(g[:, 0] * 5 + k) * np.cos(g[:, 1] * 6))
            f[t] = np.minimum(f[t], -0.5)
    for x0, x1, y0, y1 in b.cores:
        t = (g[:, 0] > x0 - 0.3) & (g[:, 0] < x1 + 0.3) & (g[:, 1] > y0 - 0.3) & (g[:, 1] < y1 + 0.3)
        f[t] = np.minimum(f[t], 2.0 * noise(g[t], 0.4, seed + 5) - 1.6)
    F = f.reshape(n).astype(np.float32)
    for k in range(3):
        for e in (0, 1, -1, -2):
            np.moveaxis(F, k, 0)[e] = -1
    return level_set(F, lo + 0.31 * h, h)


def level_set(F, origin, h):
    """Closed mesh round F > 0, without crumbs."""
    F = np.clip(F, -3 * h, 3 * h)
    F[np.abs(F) < 0.004] = 0.004
    grid = openvdb.FloatGrid(3 * h)
    grid.gridClass = openvdb.GridClass.LEVEL_SET
    grid.copyFromArray(-F)
    v, q = grid.convertToQuads(isovalue=0.0)
    if not len(q):
        return np.zeros((0, 3)), np.zeros((0, 3), int)
    f = np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]]).astype(int)
    v = v.astype(float) * h + origin
    isl = islands(f, len(v))
    vol = island_volumes(v, f, isl)
    if vol.sum() < 0:
        f, vol = f[:, ::-1], -vol
    v, f, _ = compact(v, f[(np.abs(vol) > 0.05)[isl]], np.zeros(1))
    return v, f


def punch(rng, c, axis, w, h, deep):
    """A rough hole which takes out a whole window: a ragged box along the wall's normal. w, h: half its size."""
    k = 4
    t = np.linspace(-1, 1, k + 1)[:-1]
    rim = np.concatenate([np.stack([t, -np.ones(k)], 1), np.stack([np.ones(k), t], 1), np.stack([-t, np.ones(k)], 1), np.stack([-np.ones(k), -t], 1)])
    base = rng.uniform(0.86, 1.3, len(rim))
    rings = []
    for d in (-1, -0.35, 0.15, 0.6, 1):
        q = rim * (base * rng.uniform(0.9, 1.1, len(rim)))[:, None] * (w, h)
        s = np.stack([q[:, 0], d * deep + rng.uniform(-0.1, 0.1, len(rim)), q[:, 1]], 1)
        rings.append((s if axis else s[:, [1, 0, 2]]) + c)
    V, F = loft(rings)
    if volume(V - V.mean(0), F) < 0:
        F = F[:, ::-1]
    return V, F


def split_sheet(b, seed, spread=60):
    """Rough height field near the cut height, closed far below the ground: everything under it is the stump."""
    h = 0.5
    x = np.arange(-spread / 2 - 7, spread / 2 + 7.01, h)
    y = np.arange(-25.0, 25.01, h)
    X, Y = (q.ravel() for q in np.meshgrid(x, y, indexing="ij"))
    rng = np.random.default_rng(seed)
    X, Y = X + rng.uniform(-0.17, 0.17, len(X)), Y + rng.uniform(-0.17, 0.17, len(X))
    course = np.floor(noise2(X, Y, 0.9, seed + 7) * 3) / 3
    z = 1.9 * noise2(X, Y, 1 / 13, seed) + 0.7 * noise2(X, Y, 1 / 4.0, seed + 1) + 0.25 * noise2(X, Y, 1 / 1.4, seed + 2)
    outer = np.maximum(np.abs(X) - spread / 2, np.abs(Y) - 17) > -1.3          # walls break in tall teeth
    z += outer * (3.0 * noise2(X, Y, 1 / 6.5, seed + 3) + 1.6 * noise2(X, Y, 1 / 2.2, seed + 4) + 0.9 * course)
    for cx, cy, w in b.columns:
        z += rng.uniform(-1.0, 2.0) * (np.maximum(np.abs(X - cx), np.abs(Y - cy)) < w / 2 + 0.35)
    for x0, x1, y0, y1 in b.cores:
        z += (0.8 + 1.4 * noise2(X, Y, 1 / 2.6, seed + 6)) * ((X > x0) & (X < x1) & (Y > y0) & (Y < y1))
    z = b.cut + np.clip(z, -3.1, 3.3)
    for z0, z1 in b.slabs:                              # tear through floors steeply, not at a feather edge
        w = (z > z0 - 0.25) & (z < z1 + 0.25)
        z = np.where(w, np.where(z > (z0 + z1) / 2, z1 + 0.3, z0 - 0.3), z)
    nx, ny = len(x), len(y)
    top = np.stack([X, Y, z], 1)
    bot = np.stack([X, Y, np.full(len(X), -9.0)], 1)
    i = np.arange(nx * ny).reshape(nx, ny)
    q = np.stack([i[:-1, :-1], i[1:, :-1], i[1:, 1:], i[:-1, 1:]], -1).reshape(-1, 4)
    f = np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]])
    rim = np.concatenate([i[:-1, 0], i[-1, :-1], i[:0:-1, -1], i[0, :0:-1]])
    nxt = np.roll(rim, -1)
    k = nx * ny
    side = np.concatenate([np.stack([rim + k, nxt + k, nxt], 1), np.stack([rim + k, nxt, rim], 1)])
    return np.concatenate([top, bot]), np.concatenate([f, f[:, ::-1] + k, side])


def grow_wreckage(b, main, seed, rebar=220, plates=10, lumps=90, fallen=0):
    """Bent rebar, hanging slab pieces and debris, started from the broken faces (material Cut) of the solid."""
    V, F, M = main
    rng = np.random.default_rng(seed)
    cut = np.nonzero(M == len(b.mats) + 1)[0]
    out = []
    if not len(cut):
        return out
    P = V[F[cut]]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    area = np.linalg.norm(n, axis=1) / 2
    n /= np.maximum(2 * area[:, None], 1e-12)
    pick = rng.choice(len(cut), 6000, p=area / area.sum())
    w = rng.dirichlet((1, 1, 1), len(pick))
    pos, nrm = (P[pick] * w[:, :, None]).sum(1), n[pick]
    tree = BVHTree.FromPolygons(V.tolist(), F.tolist(), all_triangles=True)
    in_slab = np.zeros(len(pos), bool)
    for z0, z1 in b.slabs:
        in_slab |= (pos[:, 2] > z0 + 0.08) & (pos[:, 2] < z1 - 0.06)
    col = np.zeros(len(pos), bool)
    for x, y, cw in b.columns:
        col |= np.maximum(np.abs(pos[:, 0] - x), np.abs(pos[:, 1] - y)) < cw / 2 + 0.05
    tmp = Building("tmp", "", 0)
    tmp.mats = b.mats
    taken = []

    def free(p, d):
        if any(abs(p[0] - q[0]) + abs(p[1] - q[1]) + abs(p[2] - q[2]) < d for q in taken):
            return False
        taken.append(p)
        return True
    made = 0
    for p, q, s, c in zip(pos, nrm, in_slab, col):      # rebar
        if made >= rebar:
            break
        if s and abs(q[2]) < 0.75:
            d = unit((q[0], q[1], 0))
            length, droop = rng.uniform(0.7, 2.6), rng.uniform(0.1, 1.3)
        elif c and abs(q[2]) > 0.3:
            d = np.array([0, 0, np.sign(q[2])]) + rng.normal(0, 0.05, 3)
            length, droop = rng.uniform(0.8, 2.2), rng.uniform(-0.2, 0.2)
        else:
            continue
        if not free(p, 0.42):
            continue
        side = np.cross(d, (0, 0, 1)) if abs(d[2]) < 0.9 else unit(rng.normal(size=3) * (1, 1, 0))
        bend = rng.normal(0, 0.35) * side - np.array([0, 0, droop]) * (abs(d[2]) < 0.9) + rng.normal(0, 0.12, 3)
        t = np.array([-0.35, 0, 0.35, 0.7, 1.0])
        t = np.where(t > 0, t * length, t)
        pts = p + t[:, None] * d + (np.maximum(t, 0) ** 2)[:, None] * bend * 0.4
        tmp.pipe(pts, rng.uniform(0.022, 0.034), "Rust", 4)
        made += 1
    made = 0
    taken = []
    for p, q, s in zip(pos, nrm, in_slab):              # slab pieces hanging by their bars
        if made >= plates:
            break
        if not s or abs(q[2]) > 0.5 or not free(p, 5.0):
            continue
        d = unit((q[0], q[1], 0))
        side = np.cross(d, (0, 0, 1))
        a = math.radians(rng.uniform(28, 78))
        along = d * math.cos(a) - np.array([0, 0, 1]) * math.sin(a)
        nn = np.cross(side, along)
        wide, deep, th = rng.uniform(1.4, 3.0), rng.uniform(1.3, 2.8), rng.uniform(0.15, 0.19)
        m = 7
        ys = np.linspace(-1, 1, m)
        edge = [(y * wide * rng.uniform(0.9, 1.08), deep * (1 - 0.35 * abs(y)) * rng.uniform(0.72, 1.15)) for y in ys]
        back = [(y * wide * rng.uniform(0.8, 1.0), -0.22) for y in ys[::-1]]
        poly = np.array(edge + back)
        rings = [p + (poly[:, [0]] * side + poly[:, [1]] * along) + nn * o + rng.normal(0, 0.03, (len(poly), 3)) for o in (-th, th)]
        tmp.shell(*loft(rings), "Inside")
        for _ in range(3):
            k = edge[rng.integers(1, m - 1)]
            e = p + k[0] * side + k[1] * along
            tmp.pipe([e - along * 0.4, e + along * 0.3, e + along * 0.7 + rng.normal(0, 0.09, 3), e + along * 1.1 + rng.normal(0, 0.2, 3)],
                     0.026, "Rust", 4)
        made += 1
    made = 0
    for p, q, s in zip(pos[::-1], nrm[::-1], in_slab[::-1]):    # debris on the broken floors
        if made >= lumps:
            break
        if abs(q[2]) > 0.75:
            continue
        at = p - unit((q[0], q[1], 0)) * rng.uniform(0.4, 4.5) + rng.normal(0, 0.5, 3) * (1, 1, 0)
        hit, nn, _, _ = tree.ray_cast(Vector((at[0], at[1], p[2] + (0.9 if s else 0.0))), Vector((0, 0, -1)), 4.0)
        if hit is None or nn.z < 0.9:
            continue
        r = rng.uniform(0.18, 0.62) * np.array([1, rng.uniform(0.6, 1), rng.uniform(0.35, 0.7)])
        v, f = rock(rng, r)
        tmp.shell(v + np.array(hit) + (0, 0, r[2] * 0.45), f, "Inside")
        made += 1
    def ragged(c, side, along, wide, deep, th):         # a broken plate
        k = np.linspace(0, 2 * math.pi, 12)[:-1] + rng.uniform(-0.15, 0.15, 11)
        q = np.stack([np.cos(k), np.sin(k)], 1)
        q = q / np.abs(q).max(1, keepdims=True) ** 0.75 * rng.uniform(0.72, 1.08, (11, 1)) * (wide, deep)
        nn = np.cross(side, along)
        tmp.shell(*loft([c + q[:, [0]] * side + q[:, [1]] * along + nn * o + rng.normal(0, 0.025, (11, 3)) for o in (-th, th)]), "Inside")
        for _ in range(4):
            e = q[rng.integers(11)]
            d = unit(e[0] * side + e[1] * along)
            t = c + e[0] * side + e[1] * along
            tmp.pipe([t - d * 0.5, t + d * 0.25, t + d * 0.7 + rng.normal(0, 0.09, 3), t + d * 1.1 + rng.normal(0, 0.2, 3)], 0.028, "Rust", 4)
    for _ in range(fallen):                             # floors that came down from above: tilted slabs with heaps of lumps
        x, y = rng.uniform(-28.5, 28.5), rng.uniform(-15.5, 15.5)
        hit, nn, _, _ = tree.ray_cast(Vector((x, y, b.cut + 8)), Vector((0, 0, -1)), 14.0)
        if hit is None or nn.z < 0.9:
            continue
        hit = np.array(hit)
        a, tilt = rng.uniform(0, 2 * math.pi), math.radians(rng.uniform(6, 34))
        side = np.array([math.cos(a), math.sin(a), 0])
        along = np.array([-math.sin(a) * math.cos(tilt), math.cos(a) * math.cos(tilt), math.sin(tilt)])
        wide, deep = rng.uniform(0.8, 2.6), rng.uniform(0.7, 2.1)
        if rng.random() < 0.6:
            ragged(hit + (0, 0, deep * math.sin(tilt) * 0.8 + 0.05), side, along, wide, deep, rng.uniform(0.1, 0.2))
        for _ in range(rng.integers(5, 12)):
            r = rng.uniform(0.2, 0.75) * np.array([1, rng.uniform(0.6, 1), rng.uniform(0.4, 0.8)])
            v, f = rock(rng, r, 8)
            q = rng.normal(0, 0.9, 2)
            h2, n2, _, _ = tree.ray_cast(Vector((hit[0] + q[0], hit[1] + q[1], hit[2] + 0.5)), Vector((0, 0, -1)), 1.0)
            if h2 is not None and n2.z > 0.9:
                tmp.shell(v + np.array(h2) + (0, 0, r[2] * 0.4), f, "Inside")
    return tmp.shells


def cutters(b):
    """Meshes of all holes; the big bites first, then single blown-out windows near them."""
    big = [bite_mesh(b, c, r, s) for c, r, s in b.bites]
    rng = np.random.default_rng(77)
    small, at = [], []
    lose = [(np.array(c), max(r)) for c, r, _ in b.bites]
    order = rng.permutation(len(b.glass))
    for k in order:
        side, plane, d, u0, u1, z0, z1 = b.glass[k][:7]
        if len(at) >= 22:
            break
        if u1 - u0 > 2.6:                               # long panes: hit one spot of them
            u = rng.uniform(u0 + 0.8, u1 - 0.8)
        else:
            u = (u0 + u1) / 2
        f = Face.__new__(Face)
        f.side, f.plane = side, plane
        p = np.array(f.p(u, -0.4, (z0 + z1) / 2))
        near = min(np.linalg.norm(p - c) - r for c, r in lose)
        if z0 < b.cut + 4 or near < 0.8 or near > 8 or rng.random() > 1.0 / (1 + near * 0.5):
            continue
        if any(np.linalg.norm(p - q) < 3.6 for q in at):
            continue
        at.append(p)
        small.append(punch(rng, p, 0 if "x" in side else 1, min(u1 - u0, 1.6) / 2, min(z1 - z0, 2.6) / 2, 1.15))
    return big, small


def layers(V, F, M):
    """Sort closed shells into sets whose members do not touch, so that a boolean never sees overlapping solids."""
    isl = islands(F, len(V))
    n = isl.max() + 1
    lo, hi = np.full((n, 3), 1e9), np.full((n, 3), -1e9)
    for k in range(3):
        np.minimum.at(lo, isl, V[F[:, k]])
        np.maximum.at(hi, isl, V[F[:, k]])
    level = np.zeros(n, int)
    for i in range(1, n):
        hit = ((lo[:i] <= hi[i] + 0.002) & (hi[:i] >= lo[i] - 0.002)).all(1)
        used = set(level[:i][hit].tolist())
        level[i] = next(k for k in range(n) if k not in used)
    lev = level[isl]
    return [compact(V, F[lev == k], M[lev == k]) for k in range(level.max() + 1)]


def cut_shells(parts, B, op, mats):
    return [boolean(q, B, op, mats) for q in parts]


def damage(b, solid, ornament):
    cut = len(b.mats) + 1
    big, small = cutters(b)
    for k, (v, f) in enumerate(big):
        bad = open_edges(f)
        log("  bite %d: %d triangles, open edges %d" % (k, len(f), bad))
        B = (v, f, np.full(len(f), cut))
        solid, ornament = boolean(solid, B, "DIFFERENCE", b.mats), cut_shells(ornament, B, "DIFFERENCE", b.mats)
    if small:
        B = join([(v, f, cut) for v, f in small])
        solid, ornament = boolean(solid, B, "DIFFERENCE", b.mats), cut_shells(ornament, B, "DIFFERENCE", b.mats)
    for c, r, s in b.lost:                              # ornament that has simply come down
        v, f = bite_mesh(Building("none", "", 0), c, r, s, 0.5)
        ornament = cut_shells(ornament, (v, f, np.full(len(f), cut)), "DIFFERENCE", b.mats)
    return solid, ornament


def build(b):
    """Everything from the painted boxes to the four files."""
    solid = mesh_grid(b)
    ornament = join(b.shells)
    log("%s: solid %d triangles (open edges %d), ornament %d (open edges %d)" % (
        b.name, len(solid[1]), open_edges(solid[1]), len(ornament[1]), open_edges(ornament[1])))
    write(b, "", *drop_loose(*join([solid, ornament]), b.name))
    if "--intact" in ARGS:
        return
    solid, ornament = damage(b, solid, layers(*ornament))
    solid = drop_loose(*solid, b.name + " damaged solid")
    wreck = join(grow_wreckage(b, solid, 31, rebar=200, plates=9, lumps=80))
    ornament += layers(*wreck)
    whole = drop_loose(*join([solid, *ornament]), b.name + "_Damaged")
    write(b, "_Damaged", *whole)
    cut = len(b.mats) + 1
    old = np.where(solid[2] == cut, 1, solid[2])        # wreckage below is grown from the new break only
    for k in range(6):                                  # now and then two torn faces fall on each other: tear again
        sv, sf = split_sheet(b, 40 + len(b.name) + 7 * k)
        sheet = (sv, sf, np.full(len(sf), cut))
        halves = [boolean((solid[0], solid[1], old), sheet, op, b.mats) for op in ("INTERSECT", "DIFFERENCE")]
        if not any(open_edges(h[1]) for h in halves):
            break
    else:
        log(b.name, "WARNING: the cut is not clean")
    for suffix, op, half, seed in (("_Stump", "INTERSECT", halves[0], 51), ("_Top", "DIFFERENCE", halves[1], 52)):
        s = drop_loose(*half, b.name + suffix + " solid")
        o = join(cut_shells(ornament, sheet, op, b.mats))
        w = join(grow_wreckage(b, s, seed, rebar=240, plates=6 if suffix == "_Stump" else 9, lumps=60 if suffix == "_Stump" else 0,
                                   fallen=75 if suffix == "_Stump" else 0))
        write(b, suffix, *drop_loose(*join([s, o, w]), b.name + suffix))


# ------------------------------------------------------------------------------------------------ common parts of buildings
def outline(rect, notches):
    """Path round a rectangle with light courts cut into its long sides, building on the left. notches: (sign, x0, x1, depth)."""
    x0, x1, y0, y1 = rect
    p = [(x0, y0)]
    for s, a, c, d in sorted(n for n in notches if n[0] < 0):
        p += [(a, y0), (a, y0 + d), (c, y0 + d), (c, y0)]
    p += [(x1, y0), (x1, y1)]
    for s, a, c, d in sorted((n for n in notches if n[0] > 0), key=lambda n: -n[1]):
        p += [(c, y1), (c, y1 - d), (a, y1 - d), (a, y1)]
    return p + [(x0, y1)]


def faces_of(b, path, rect):
    """One Face for every side of an outline."""
    out = []
    for i, (p, q) in enumerate(zip(path, path[1:] + path[:1])):
        dx, dy = q[0] - p[0], q[1] - p[1]
        if dy == 0:
            side, plane = ("-y", p[1]) if dx > 0 else ("+y", p[1])
            u0, u1 = (p[0], q[0]) if dx > 0 else (-p[0], -q[0])
            kind = "street" if p[1] in (rect[2], rect[3]) else "court"
        else:
            side, plane = ("+x", p[0]) if dy > 0 else ("-x", p[0])
            u0, u1 = (p[1], q[1]) if dy > 0 else (-p[1], -q[1])
            kind = "side" if p[0] in (rect[0], rect[1]) else "court"
        out.append(Face(b, side, plane, u0, u1, kind))
    return out


def mass(b, rects, levels, wall, notches=(), parapet=1.1, par_w=0.4):
    """Walls, floors and rooms of one block of storeys, with a flat tar roof and a parapet."""
    z0, z1 = levels[0], levels[-1]
    for x0, x1, y0, y1 in rects:
        b.paint(x0, x1, y0, y1, z0, z1 + parapet, wall)
    for x0, x1, y0, y1 in rects:
        b.paint(x0 + par_w, x1 - par_w, y0 + par_w, y1 - par_w, z1, z1 + parapet, AIR)
        b.paint(x0 + par_w, x1 - par_w, y0 + par_w, y1 - par_w, z1 - 0.06, z1, "RoofTar")
        for a, c in zip(levels[:-1], levels[1:]):
            b.paint(x0 + WALL, x1 - WALL, y0 + WALL, y1 - WALL, a + (0.3 if a == 0 else 0), c - SLAB, VOID)
    y0, y1 = min(r[2] for r in rects), max(r[3] for r in rects)
    for s, a, c, d in notches:                          # light court: walls round it, then open air
        q0, q1 = (y0, y0 + d) if s < 0 else (y1 - d, y1)
        e0, e1 = (q0, q1 + WALL) if s < 0 else (q0 - WALL, q1)
        b.paint(a - WALL, c + WALL, e0, e1, z0, z1, wall, "void")
        b.paint(a - par_w, c + par_w, *((q0, q1 + par_w) if s < 0 else (q0 - par_w, q1)), z1, z1 + parapet, wall)
        b.paint(a, c, q0, q1, z0, z1 + parapet, AIR)
    for a, c in zip(levels[:-1], levels[1:]):
        if (c - SLAB, c) not in b.slabs:
            b.slabs.append((c - SLAB, c))


def structure(b, core, xs, ys, levels, width=0.7, rooms=None, crosses=None):
    """Columns, the lift and stair core, and some partition walls, only where there are rooms."""
    x0, x1, y0, y1 = core
    b.cores.append(core)
    b.columns += [(x, y, width) for x in xs for y in ys if not (x0 - 0.8 < x < x1 + 0.8 and y0 - 0.8 < y < y1 + 0.8)]
    for f, c in zip(levels[:-1], levels[1:]):
        f, c = f + (0.3 if f == 0 else 0), c - SLAB
        if rooms:
            y_c = rooms                                 # corridor walls at +-y_c, cross walls at the columns
            for s in (-1, 1):
                b.paint(-40, 40, s * y_c - 0.1, s * y_c + 0.1, f, c, PART, "void")
                for x in crosses or xs:
                    y = sorted((s * y_c, s * 40))
                    b.paint(x - 0.1, x + 0.1, *y, f, c, PART, "void")
                for x in crosses or xs:                 # doors, so that a storey stays one room
                    for q in (x + 1.2, x - 2.2):
                        b.paint(q, q + 1.0, s * y_c - 0.2, s * y_c + 0.2, f, f + 2.15, VOID, "part")
                    if x0 < x < x1:
                        b.paint(x - 0.2, x + 0.2, *sorted((s * (y1 + 1.4), s * (y1 + 2.4))), f, f + 2.15, VOID, "part")
        for x, y, w in b.columns:
            b.paint(x - w / 2, x + w / 2, y - w / 2, y + w / 2, f, c, 1, "void")
            if rooms:
                b.paint(x - w / 2, x + w / 2, y - w / 2, y + w / 2, f, c, 1, "part")
        b.paint(x0, x1, y0, y1, f, c, 1, "void")
        b.paint(x0, x1, y0, y1, f, c, 1, "part")
        m = (x0 + x1) / 2
        for a, e in ((x0 + 0.5, x0 + 2.7), (x0 + 3.1, x0 + 5.3), (x1 - 4.4, x1 - 0.5)):     # two lifts and the stairs
            if e < x1 - 0.3 and c - f > 2.6:
                b.paint(a, e, y0 + 0.5, y0 + 3.2, f, c, VOID)
                q = (a + e) / 2
                b.paint(q - 0.5, q + 0.5, y0, y0 + 0.5, f, f + 2.2, VOID)


def pattern(n, s):
    """Mirror a rhythm of bays about the middle, counted outwards from there: pattern(5, 'TSP') -> P S T S P."""
    half = [s[k % len(s)] for k in range((n + 1) // 2)]
    return half[::-1] + half[n % 2:]


def hung_window(f, u, w, z, h, col, row, frame, deep=0.28, sill=None, head=None, open_=0.5, muntin=False, plain=False):
    """A sash window: frame, an upper sash in front of the lower one, stone sill and lintel. plain: only the meeting rail."""
    a, e = u - w / 2, u + w / 2
    t = 0.07
    if plain:
        f.cut(a, e, -deep, 0, z, z + h)
        f.pane(a, e, -deep, z, z + h, col, row)
        f.add(a, e, -deep, -deep + 0.07, z + h * 0.5 - 0.05, z + h * 0.5 + 0.05, frame)
        sill and f.add(a - 0.1, e + 0.1, -0.1, 0.09 if head else 0, z - 0.15, z, sill)
        head and f.add(a - 0.1, e + 0.1, -0.1, 0, z + h, z + h + 0.27, head)
        return
    f.cut(a, e, -deep, 0, z, z + h)
    f.add(a, e, -deep - 0.02, -deep + 0.13, z, z + h, frame)
    m = z + h * open_
    rec = (a, e, z, z + h)
    f.cut(a + t, e - t, -deep, -deep + 0.13, z + t, m - 0.03)
    f.pane(a + t, e - t, -deep, z + t, m - 0.03, col, row, rec)
    f.cut(a + t, e - t, -deep + 0.07, -deep + 0.13, m + 0.03, z + h - t)
    f.pane(a + t, e - t, -deep + 0.07, m + 0.03, z + h - t, col, row, rec)
    if muntin:
        f.add(u - 0.02, u + 0.02, -deep + 0.07, -deep + 0.1, m + 0.03, z + h - t, frame)
    if sill:
        f.add(a - 0.1, e + 0.1, -0.1, 0.09, z - 0.15, z, sill)
    if head:
        f.add(a - 0.1, e + 0.1, -0.1, 0, z + h, z + h + 0.27, head)


def air_conditioner(f, u, z, mat="Steel", bracket="Rust"):
    r = f.b.rng
    out = r.uniform(0.18, 0.34)
    f.shell_box(u - 0.33, u + 0.33, -0.33, out, z + 0.07, z + 0.5, mat)
    f.shell_box(u - 0.27, u + 0.27, out - 0.01, out + 0.02, z + 0.12, z + 0.45, mat)
    for s in (-0.22, 0.22):
        f.bar((u + s, -0.02, z - 0.32), (u + s, out - 0.05, z + 0.08), 0.04, 0.04, bracket)


def fire_escape(f, u, zs, mat, wide=4.6):
    """Iron balconies with stairs that change direction from floor to floor."""
    out = 1.15
    b = f.b
    for k, z in enumerate(zs):
        a, e = u - wide / 2, u + wide / 2
        s = 1 if k % 2 else -1
        f.shell_box(a, e, 0.9, out, z - 0.07, z, mat)
        f.shell_box(a, e, 0.03, 0.5, z - 0.05, z, mat)
        f.shell_box(*(sorted((u + s * wide / 2, u - s * 0.6))), 0.45, 0.95, z - 0.05, z - 0.005, mat)
        for q in (a + 0.08, u, e - 0.08):
            f.shell_box(q - 0.04, q + 0.04, -0.1, out, z - 0.14, z - 0.05, mat)
            f.bar((q, -0.05, z - 0.95), (q, out - 0.12, z - 0.1), 0.05, 0.05, mat)
        for h in (0.98,) if k % 2 else (0.5, 0.98):
            f.shell_box(a, e, out - 0.05, out - 0.01, z + h - 0.02, z + h + 0.025, mat)
            for q in (a, e - 0.04):
                f.shell_box(q, q + 0.04, -0.1, out - 0.01, z + h - 0.02, z + h + 0.025, mat)
        for q in np.linspace(a + 0.02, e - 0.02, 9):
            f.shell_box(q - 0.013, q + 0.013, out - 0.045, out - 0.015, z - 0.03, z + 1.0, mat)
        for q in (0.55,):
            for c in (a + 0.02, e - 0.02):
                f.shell_box(c - 0.013, c + 0.013, q - 0.013, q + 0.013, z - 0.03, z + 1.0, mat)
        if k + 1 < len(zs):
            zt = zs[k + 1]
            p, q = u + s * (wide / 2 - 0.5), u - s * (wide / 2 - 1.3)
            for d in (0.45, 0.93):
                f.bar((p, d, z - 0.02), (q, d, zt - 0.03), 0.035, 0.2, mat)
            for t in np.linspace(0.11, 0.89, 6):
                c = p + (q - p) * t
                h = z + (zt - z) * t
                f.shell_box(c - 0.13, c + 0.13, 0.44, 0.94, h - 0.02, h + 0.015, mat)
            f.bar((p, 0.93, z + 0.85), (q, 0.93, zt + 0.8), 0.03, 0.03, mat)
        else:
            q = u + s * 1.7                             # ladder over the parapet
    q = u + wide / 2 - 0.4                              # drop ladder under the lowest balcony
    for d in (-0.22, 0.22):
        f.shell_box(q + d - 0.02, q + d + 0.02, 0.98, 1.03, zs[0] - 2.6, zs[0] + 0.9, mat)
    for h in np.arange(zs[0] - 2.4, zs[0] + 0.8, 0.36):
        f.shell_box(q - 0.21, q + 0.21, 0.99, 1.02, h, h + 0.03, mat)


def water_tank(b, x, y, z, r=2.1, h=4.2, leg=3.4, metal="Rust", turn=0.0):
    """Wooden rooftop tank on steel legs: staves, iron hoops, conical roof, ladder and pipe."""
    c, s = math.cos(turn), math.sin(turn)
    L = r * 0.78

    def at(u, v, zz):
        return x + c * u - s * v, y + s * u + c * v, zz
    legs = [(-L, -L), (L, -L), (L, L), (-L, L)]
    for u, v in legs:
        b.bar(at(u, v, z - 0.15), at(u * 0.96, v * 0.96, z + leg), 0.2, 0.2, metal, (c, s, 0))
        b.bar(at(u, v, z - 0.05), at(u, v, z + 0.12), 0.55, 0.55, metal, (c, s, 0))
    for (u, v), (p, q) in zip(legs, legs[1:] + legs[:1]):
        b.bar(at(u, v, z + 0.25), at(p * 0.96, q * 0.96, z + leg - 0.25), 0.07, 0.07, metal)
        b.bar(at(p, q, z + 0.25), at(u * 0.96, v * 0.96, z + leg - 0.25), 0.07, 0.07, metal)
        b.bar(at(u, v, z + leg * 0.52), at(p, q, z + leg * 0.52), 0.1, 0.1, metal)
    for v in (-L, L):
        b.bar(at(-r * 1.02, v, z + leg), at(r * 1.02, v, z + leg), 0.18, 0.32, metal)
    for u in np.linspace(-r * 0.9, r * 0.9, 6):
        e = math.sqrt(r * r - u * u) * 0.98 + 0.12
        b.bar(at(u, -e, z + leg + 0.26), at(u, e, z + leg + 0.26), 0.16, 0.24, "Wood")
    z0 = z + leg + 0.36
    n = 26
    b.lathe(x, y, [(r * 0.99, z0), (r, z0 + 0.03), (r * 0.955, z0 + h)], "Wood", n)
    for t in (0.04, 0.12, 0.21, 0.32, 0.45, 0.6, 0.77, 0.94):
        q = r * (1 - 0.045 * t) + 0.035
        zz = z0 + h * t
        b.lathe(x, y, [(q, zz - 0.035), (q, zz + 0.035)], metal, n)
    q = r * 1.09
    b.lathe(x, y, [(q * 0.95, z0 + h - 0.12), (q, z0 + h - 0.1), (q, z0 + h - 0.02), (0.32, z0 + h + r * 0.52), (0.3, z0 + h + r * 0.6),
                   (0.05, z0 + h + r * 0.68)], "Wood", 20)
    b.pipe([at(0.2, 0.1, z - 0.2), at(0.2, 0.1, z0 + 0.2)], 0.16, metal, 8)
    b.pipe([at(-L - 0.15, 0.4, z - 0.1), at(-L - 0.15, 0.4, z + leg + 0.2)], 0.05, metal, 6)
    for v in (-0.22, 0.22):                             # ladder
        b.bar(at(r + 0.12, v, z - 0.1), at(r * 0.97 + 0.12, v, z0 + h + 0.2), 0.05, 0.05, metal)
    for zz in np.arange(z + 0.3, z0 + h, 0.42):
        u = r + 0.12 - 0.03 * r * (zz - z + 0.1) / (z0 + h + 0.3 - z)
        b.bar(at(u, -0.22, zz), at(u, 0.22, zz), 0.03, 0.03, metal)
    for zz in (z0 + 0.4, z0 + h * 0.8):
        b.bar(at(r * 0.9, 0.22, zz), at(r + 0.13, 0.22, zz), 0.05, 0.05, metal)
        b.bar(at(r * 0.9, -0.22, zz), at(r + 0.13, -0.22, zz), 0.05, 0.05, metal)


def fan_box(b, x, y, z, w, d, h, mat="Steel", fans=1):
    """Roof machine: louvred box on feet with fans on top."""
    b.box(x - w / 2, x + w / 2, y - d / 2, y + d / 2, z + 0.25, z + h, mat)
    for u in (-w / 2 + 0.15, w / 2 - 0.15):
        b.box(x + u - 0.1, x + u + 0.1, y - d / 2 + 0.08, y + d / 2 - 0.08, z - 0.05, z + 0.3, mat)
    n = max(3, int((h - 0.6) / 0.28))
    for k in range(n):
        zz = z + 0.45 + k * (h - 0.7) / n
        for s in (-1, 1):
            q = y + s * d / 2
            b.box(x - w / 2 + 0.12, x + w / 2 - 0.12, min(q - s * 0.02, q + s * 0.07), max(q - s * 0.02, q + s * 0.07), zz, zz + 0.12, mat)
    for k in range(fans):
        c = x - w / 2 + w * (k + 0.5) / fans
        r = min(w / fans, d) * 0.4
        b.lathe(c, y, [(r, z + h - 0.03), (r * 1.02, z + h + 0.32), (r * 0.9, z + h + 0.32), (r * 0.88, z + h + 0.12), (0.12, z + h + 0.12),
                       (0.1, z + h + 0.25)], mat, 16)


def vent(b, x, y, z, h, r=0.12, mat="Steel", hat=True):
    b.pipe([(x, y, z - 0.1), (x, y, z + h)], r, mat, 8)
    if hat:
        b.lathe(x, y, [(r * 1.9, z + h - 0.02), (r * 2, z + h + 0.03), (r * 0.4, z + h + r * 1.6)], mat, 10)


def duct(b, pts, w, h, mat="Steel"):
    """Square sheet-metal duct on little feet, with flanges."""
    for p, q in zip(pts[:-1], pts[1:]):
        p, q = np.array(p, float), np.array(q, float)
        t = unit(q - p)
        b.bar(p - t * w * 0.5, q + t * w * 0.5, w, h, mat, (0, 0, 1) if abs(t[2]) < 0.5 else (1, 0, 0))
        n = int(np.linalg.norm(q - p) / 1.6)
        for k in range(1, n):
            c = p + (q - p) * k / n
            b.bar(c - t * 0.03, c + t * 0.03, w + 0.1, h + 0.1, mat, (0, 0, 1) if abs(t[2]) < 0.5 else (1, 0, 0))


def skylight(b, x, y, z, w, d, mat):
    b.box(x - w / 2, x + w / 2, y - d / 2, y + d / 2, z - 0.05, z + 0.4, mat)
    b.shell(*loft([[(x + s, y - d / 2 + 0.05, z + 0.38), (x + s, y + d / 2 - 0.05, z + 0.38), (x + s, y, z + 0.38 + d * 0.4)]
                   for s in (-w / 2 + 0.05, w / 2 - 0.05)]), "Steel")
    for k in range(int(w / 0.6) + 1):
        u = x - w / 2 + 0.06 + k * (w - 0.12) / int(w / 0.6)
        for s in (-1, 1):
            b.bar((u, y + s * (d / 2 - 0.03), z + 0.39), (u, y + s * 0.02, z + 0.4 + d * 0.4), 0.05, 0.05, mat)


def aerial(b, x, y, z, h, mat="Rust"):
    b.pipe([(x, y, z - 0.1), (x, y, z + h)], 0.035, mat, 5)
    a = b.rng.uniform(0, 3.1)
    c, s = math.cos(a), math.sin(a)
    b.bar((x - c * 0.7, y - s * 0.7, z + h - 0.15), (x + c * 0.7, y + s * 0.7, z + h - 0.15), 0.03, 0.03, mat)
    for t in (-0.6, -0.3, 0.0, 0.3, 0.6):
        e = 0.55 - 0.25 * (t + 0.6) / 1.2
        b.bar((x + c * t - s * e, y + s * t + c * e, z + h - 0.15), (x + c * t + s * e, y + s * t - c * e, z + h - 0.15), 0.02, 0.02, mat)


def railing(b, pts, z, mat, h=1.05, step=1.5):
    for p, q in zip(pts[:-1], pts[1:]):
        p, q = np.array(p, float), np.array(q, float)
        L = np.linalg.norm(q - p)
        for zz in (h * 0.5, h):
            b.bar((*p, z + zz), (*q, z + zz), 0.045, 0.045, mat)
        for k in range(int(L / step) + 1):
            c = p + (q - p) * min(1, k * step / L)
            b.bar((*c, z - 0.08), (*c, z + h), 0.045, 0.045, mat)


def door(f, u, w, z, h, mat, glass=False, col=0, deep=0.35, row=0):
    """Double door in a reveal."""
    f.cut(u - w / 2, u + w / 2, -deep, 0, z, z + h)
    f.add(u - w / 2, u + w / 2, -deep - 0.02, -deep + 0.08, z, z + h, mat)
    n = 2 if w > 1.4 else 1
    for k in range(n):
        a = u - w / 2 + k * w / n + 0.1
        e = a + w / n - 0.2
        for z0, z1 in ((z + 0.15, z + 0.75), (z + 0.9, z + h - 0.15)):
            f.cut(a, e, -deep + 0.03, -deep + 0.08, z0, z1)
        if glass:
            f.pane(a, e, -deep + 0.03, z + 0.9, z + h - 0.15, col + k, row)


def shopfront(f, u, w, h, col, frame, sign, awning, light, z0=0.0):
    """Shop: low panel, show windows, recessed door, transom, sign board with letters, sloping awning."""
    rng = f.b.rng
    a, e = u - w / 2, u + w / 2
    f.cut(a, e, -0.4, 0, z0 + 0.12, h)
    f.add(a, e, -0.42, -0.2, z0 + 0.12, h, frame)
    top, tr = h - 0.75, h - 1.35
    s = 1 if rng.random() < 0.5 else -1
    dc = u + s * w * 0.27
    parts = [(a + 0.12, dc - 0.62), (dc + 0.62, e - 0.12)]
    k = col
    for p, q in parts:
        n = max(1, round((q - p) / 1.7))
        for i in range(n):
            g0, g1 = p + (q - p) * i / n + 0.05, p + (q - p) * (i + 1) / n - 0.05
            f.cut(g0, g1, -0.32, -0.2, z0 + 0.62, tr)
            f.pane(g0, g1, -0.32, z0 + 0.62, tr, k, 0)
            f.cut(g0, g1, -0.27, -0.2, tr + 0.08, top)
            f.pane(g0, g1, -0.27, tr + 0.08, top, k, 1)
            f.cut(g0 + 0.05, g1 - 0.05, -0.25, -0.2, z0 + 0.2, z0 + 0.52)
            k += 1
    f.cut(dc - 0.55, dc + 0.55, -0.4, -0.2, z0 + 0.12, tr)
    f.add(dc - 0.55, dc + 0.55, -0.44, -0.4, z0 + 0.12, tr, frame)
    f.pane(dc - 0.4, dc + 0.4, -0.4, z0 + 0.85, tr - 0.15, k, 0)
    f.add(a - 0.1, e + 0.1, -0.2, 0.12, h - 0.72, h + 0.02, frame)
    f.add(a - 0.16, e + 0.16, -0.2, 0.2, h + 0.02, h + 0.12, frame)
    if sign:
        f.b.text(f, sign, u, 0.16, h - 0.6, 0.62, light, 0.1)
    if awning:
        zt, zo, o = h - 0.75, h - 1.45, rng.uniform(1.3, 1.7)
        f.prof(a, e, [(-0.05, zt), (o, zo), (o, zo - 0.28), (o - 0.03, zo - 0.28), (o - 0.03, zo - 0.04), (-0.05, zt - 0.05)], awning)
        for q in (a + 0.02, e - 0.02):
            f.bar((q, 0.0, zo - 0.05), (q, o - 0.02, zo - 0.05), 0.03, 0.03, frame)


CORNICE = [(-0.3, -1.35), (0.1, -1.35), (0.1, -1.18), (0.2, -1.1), (0.2, -0.86), (0.34, -0.74), (0.9, -0.66), (0.9, -0.46), (0.98, -0.42),
           (1.06, -0.24), (1.18, -0.1), (1.18, 0.0), (-0.3, 0.12)]
BAND = [(-0.2, -0.32), (0.08, -0.32), (0.13, -0.2), (0.2, -0.14), (0.2, -0.02), (0.02, 0.06), (-0.2, 0.06)]
COPING = [(0.09, -0.07), (0.09, 0.1), (0.02, 0.16), (-0.42, 0.16), (-0.49, 0.1), (-0.49, -0.07)]


def lift(prof, z, k=1.0):
    return [(d * k, z + h * k) for d, h in prof]


def modillions(b, path, z, step, w, prof, mat):
    """Brackets all round under a cornice."""
    path = np.asarray(path, float)
    for p, q in zip(path, np.roll(path, -1, 0)):
        L = np.linalg.norm(q - p)
        t = (q - p) / L
        o = np.array([t[1], -t[0]])
        n = max(1, int(round(L / step)))
        for k in range(n):
            c = p + t * L * (k + 0.5) / n
            rings = [[(*(c + t * s + o * d), z + h) for d, h in prof] for s in (-w / 2, w / 2)]
            b.shell(*loft(rings), mat)


# ------------------------------------------------------------------------------------------------ prewar apartment house
def groups(kind, u):
    """Windows of one bay: (centre, width)."""
    return {"P": [(u - 0.86, 1.3), (u + 0.86, 1.3)], "S": [(u, 1.3)], "T": [(u - 1.42, 0.85), (u, 1.55), (u + 1.42, 0.85)],
            "B": [(u - 0.95, 1.2), (u + 1.0, 0.75)], "W": [(u - 1.2, 1.2), (u + 1.2, 1.2)], ".": []}[kind]


def prewar_front(b, f, levels, s, base, top, brick, trim, frame):
    """One facade, storey by storey. base: storeys in stone at the foot; top: richer storeys under the cornice."""
    rng = b.rng
    L = f.u1 - f.u0
    n = max(1, round(L / 5.0))
    w = L / n
    kinds = pattern(n, s[f.kind])
    street = f.kind == "street"
    last = len(levels) - 1
    for k in range(last):
        z, z1 = levels[k], levels[k + 1]
        if k < base[1]:
            continue
        stone = k < base[0]
        rich = street and (k == base[0] or k >= last - top)
        for i, kd in enumerate(kinds):
            c = f.u0 + (i + 0.5) * w
            gr = groups(kd, c)
            h = 2.25 if stone else 2.0
            sill = z + 0.8
            for j, (u, ww) in enumerate(gr):
                hh = h if ww > 0.8 else h - 0.45
                zz = sill + h - hh
                if not stone and rng.random() < 0.018:          # bricked up long ago
                    f.cut(u - ww / 2, u + ww / 2, -0.12, 0, zz, zz + hh)
                    f.add(u - ww / 2 - 0.1, u + ww / 2 + 0.1, -0.1, 0.09, zz - 0.15, zz, trim)
                    continue
                hung_window(f, u, ww, zz, hh, i * 3 + j, k, frame, sill=trim, head=trim if street and not rich and not stone else None,
                            open_=rng.choice([0.5, 0.5, 0.5, 0.42]), muntin=ww > 1.0 and (rich or stone),
                            plain=not street or z > 27)
                if not stone and ww > 1 and rng.random() < 0.17:
                    air_conditioner(f, u, zz)
            if rich and gr:                                     # stone surround joined round the whole group
                a, e = gr[0][0] - gr[0][1] / 2, gr[-1][0] + gr[-1][1] / 2
                y0, y1 = sill - 0.15, sill + h
                for q0, q1 in ((a - 0.28, a), (e, e + 0.28)):
                    f.add(q0, q1, -0.1, 0.07, y0, y1 + 0.35, trim, "air")
                    f.add(q0, q1, -0.1, 0, y0, y1 + 0.35, trim, "solid")
                f.add(a, e, -0.1, 0.07, y1, y1 + 0.35, trim)
                f.add(a - 0.4, e + 0.4, -0.1, 0.2, y1 + 0.35, y1 + 0.47, trim)
                f.add(a - 0.28, e + 0.28, -0.1, 0.05, z + 0.02, y0, trim)
                for u, ww in gr:                                # sunk panels under the windows
                    f.cut(u - ww / 2 + 0.05, u + ww / 2 - 0.05, 0.0, 0.05, z + 0.14, y0 - 0.12)
    if street:                                                  # brick pilasters between the bays, corner stones
        z0, z1 = levels[base[0]] + 0.1, levels[last - top] - 0.35
        if z1 - z0 > 6:
            for i in range(1, n):
                c = f.u0 + i * w
                f.add(c - 0.36, c + 0.36, -0.05, 0.11, z0, z1, brick, "air")
                f.add(c - 0.46, c + 0.46, -0.05, 0.17, z1, z1 + 0.35, trim)
                f.add(c - 0.43, c + 0.43, -0.05, 0.16, z0, z0 + 0.5, trim)
    return n, w, kinds


def quoins(b, rect, z0, z1, mat):
    x0, x1, y0, y1 = rect
    n = int((z1 - z0) / 0.8)
    h = (z1 - z0) / n
    for k in range(n):
        a, c = (1.15, 0.7) if k % 2 else (0.7, 1.15)
        for sx, x in ((-1, x0), (1, x1)):
            for sy, y in ((-1, y0), (1, y1)):
                b.paint(*sorted((x + sx * 0.05, x - sx * a)), *sorted((y + sy * 0.05, y - sy * c)), z0 + k * h + 0.03, z0 + (k + 1) * h, mat, "air")
                b.paint(*sorted((x, x - sx * a)), *sorted((y, y - sy * 0.1)), z0 + k * h + 0.03, z0 + (k + 1) * h, mat, "solid")
                b.paint(*sorted((x, x - sx * 0.1)), *sorted((y, y - sy * c)), z0 + k * h + 0.03, z0 + (k + 1) * h, mat, "solid")


def portal(b, f, z1, trim, frame, light, awn, name=None):
    """Stone doorway with columns, lanterns and a canopy that reaches over the pavement."""
    f.add(-3.4, 3.4, -0.1, 0.22, 0, z1 - 0.55, trim)
    f.add(-3.7, 3.7, -0.1, 0.4, z1 - 0.95, z1 - 0.7, trim)
    f.add(-3.55, 3.55, -0.1, 0.32, z1 - 0.7, z1 - 0.55, trim)
    for s in (-1, 1):
        f.add(*sorted((s * 2.35, s * 3.1)), 0.2, 0.42, 0, z1 - 0.95, trim)
        f.add(*sorted((s * 2.25, s * 3.2)), 0.2, 0.52, 0, 0.55, trim)
        f.add(*sorted((s * 2.25, s * 3.2)), 0.2, 0.5, z1 - 1.3, z1 - 0.95, trim)
        f.shell_box(*sorted((s * 1.72, s * 2.02)), 0.2, 0.5, 2.35, 3.0, light)
        f.shell_box(*sorted((s * 1.67, s * 2.07)), 0.15, 0.55, 3.0, 3.09, frame)
        f.shell_box(*sorted((s * 1.67, s * 2.07)), 0.15, 0.55, 2.27, 2.35, frame)
    f.cut(-1.55, 1.55, -0.5, 0.3, 0.14, z1 - 1.25)
    f.add(-1.55, 1.55, -0.55, -0.36, 0.14, z1 - 1.25, frame)
    top = 2.75
    for k, (a, e) in enumerate(((-1.43, -0.95), (-0.85, -0.05), (0.05, 0.85), (0.95, 1.43))):
        f.cut(a, e, -0.45, -0.36, 0.5, top)
        f.pane(a, e, -0.45, 0.5, top, k, 0)
    f.cut(-1.43, 1.43, -0.45, -0.36, top + 0.12, z1 - 1.37)
    f.pane(-1.43, 1.43, -0.45, top + 0.12, z1 - 1.37, 1, 1)
    for u in (-0.9, 0, 0.9):
        f.add(u - 0.03, u + 0.03, -0.45, -0.4, top + 0.12, z1 - 1.37, frame)
    # canopy: a thin barrel of cloth on two poles
    a = np.linspace(0, math.pi, 9)
    out = [(1.75 * math.cos(t), 3.05 + 0.6 * math.sin(t)) for t in a]
    inn = [(1.69 * math.cos(t), 3.05 + 0.54 * math.sin(t)) for t in a[::-1]]
    f.plate([(1.75, 2.75)] + out + [(-1.75, 2.75), (-1.69, 2.75)] + inn + [(1.69, 2.75)], 0.1, 5.2, awn)
    for u in (-1.66, 1.66):
        f.pipe([(u, 5.05, 0.0), (u, 5.05, 2.95)], 0.045, "Steel", 8)
        f.bar((u, 0.2, 2.9), (u, 5.1, 2.9), 0.05, 0.05, "Steel")
    for d in (1.6, 3.4, 5.05):
        f.bar((-1.68, d, 2.93), (1.68, d, 2.93), 0.05, 0.05, "Steel", (0, 0, 1))
    if name:
        f.shell_box(-1.72, 1.72, 5.1, 5.2, 2.9, 3.36, frame)
        f.b.text(f, name, 0, 5.24, 2.98, 0.42, light, 0.1)


def arch_heads(f, n, w, kinds, z, trim):
    """Blind arches over the windows of the top storey."""
    for i, kd in enumerate(kinds):
        gr = groups(kd, f.u0 + (i + 0.5) * w)
        if len(gr) != 2:
            continue
        a, e = gr[0][0] - gr[0][1] / 2, gr[-1][0] + gr[-1][1] / 2
        c, r = (a + e) / 2, (e - a) / 2
        t = np.linspace(0, math.pi, 13)
        k = 0.32
        f.plate([(c + r * math.cos(q), z + k * r * math.sin(q)) for q in t], -0.1, 0.05, trim)
        f.plate([(c + (r + 0.28) * math.cos(q), z + (k * r + 0.24) * math.sin(q)) for q in t]
                + [(c + r * math.cos(q), z + k * r * math.sin(q)) for q in t[::-1]], -0.1, 0.16, trim)
        f.plate([(c - 0.14, z + k * r - 0.08), (c + 0.14, z + k * r - 0.08), (c + 0.22, z + k * r + 0.42), (c - 0.22, z + k * r + 0.42)], -0.1, 0.24, trim)


def roof_house(b, rect, z, z1, brick, frame, light=None):
    """Stair or lift house on the roof with a door, a louvre and a coping."""
    x0, x1, y0, y1 = rect
    b.paint(x0, x1, y0, y1, z, z1, brick)
    b.paint(x0 + 0.2, x1 - 0.2, y0 + 0.2, y1 - 0.2, z1 - 0.06, z1, "RoofTar")
    b.paint(x0 + 0.4, x1 - 0.4, y0 + 0.4, y1 - 0.4, z, z1 - 0.4, VOID)
    f = Face(b, "-y", y0, x0, x1)
    door(f, x0 + 1.2, 1.0, z + 0.1, 2.15, frame, deep=0.15)
    if light:
        f.shell_box(x0 + 1.05, x0 + 1.35, -0.05, 0.2, z + 2.45, z + 2.62, light)
    b.sweep([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], [(0.08, z1 - 0.05), (0.08, z1 + 0.08), (-0.3, z1 + 0.14), (-0.3, z1 - 0.05)], "Limestone")
    return f


def prewar(name, seed, brick, frame, awn, levels, tall, rects, notches, rhythm, shops, height, hotel=False):
    """levels: storey heights of the main block; tall: list of storey heights of the blocks above; rects: footprint of each block."""
    b = Building(name, "Prewar", seed)
    b.height = height
    light, trim = "Light__FFC27A", "Limestone"
    for q in ("Inside", brick, trim, "Glass", frame, "Steel", "RoofTar", "Wood", "Rust", light):
        b.m(q)
    r0 = rects[0]
    main, z_base = levels[-1], levels[2]
    # --- the solid
    mass(b, [r0], levels[:3], trim, parapet=0)
    mass(b, [r0], levels[2:], brick, notches)
    blocks, z = [(r0, levels[2:])], main
    for r, hs in zip(rects[1:], tall):
        lv = [z]
        for h in hs:
            lv.append(round(lv[-1] + h, 3))
        cut = [(s, a, c, d - (r0[3] - r[3] if s > 0 else r[2] - r0[2])) for s, a, c, d in notches]
        cut = [q for q in cut if q[3] > 1.5 and r[0] + 3 < q[1] and q[2] < r[1] - 3]
        mass(b, [r], lv, brick, cut)
        blocks.append((r, lv, cut))
        z = lv[-1]
    core = (-6.5, 6.5, -4.6, 4.6)
    xs, ys = [-25, -20, -15, -10, 0, 10, 15, 20, 25], [-11.2, -4.6, 4.6, 11.2]
    structure(b, core, xs, ys, levels, 0.6, rooms=1.7, crosses=[-20, -10, 0, 10, 20])
    for q in blocks[1:]:
        b.cores.pop()
        cols = len(b.columns)
        structure(b, core, xs, ys, q[1], 0.6, rooms=1.7, crosses=[-20, -10, 0, 10, 20])
        b.columns = b.columns[:cols]
    # --- stone foot: joints, tall windows, shops, doors
    foot = faces_of(b, outline(r0, []), r0)
    for f in foot:
        for z in np.arange(0.95, z_base - 0.7, 1.24):
            f.cut(f.u0, f.u1, -0.045, 0, z, z + 0.05)
        f.add(f.u0 - 0.12, f.u1 + 0.12, -0.05, 0.12, 0, 0.62, trim)
        n = round((f.u1 - f.u0) / 5)
        w = (f.u1 - f.u0) / n
        z1, z2 = levels[1], levels[2]
        for i in range(n):
            c = f.u0 + (i + 0.5) * w
            mid = f.kind == "street" and abs(c) < 5.2
            for j, (u, ww) in enumerate(groups("P" if f.kind == "street" else "W", c)):
                if not (mid and hotel and f.side == "-y"):
                    hung_window(f, u, ww, z1 + 0.85, 2.3, i * 3 + j, 1, frame, sill=trim, muntin=True)
            if mid:
                continue
            sh = shops.get((f.side, i))
            if sh is not None:
                shopfront(f, c, w - 0.9, z1 - 0.55, 40 + i * 5, frame, sh, awn if (i + len(name)) % 3 else frame, light)
            elif f.kind == "street":
                hung_window(f, c, 2.1, 1.35, 2.5, i * 3, 0, frame, sill=trim, muntin=True)
            else:
                if i % 3 == 1:
                    door(f, c, 1.5, 0.14, 2.5, frame)
                else:
                    hung_window(f, c, 1.3, 1.6, 1.9, i * 3, 0, frame, sill=trim)
                    for q in np.linspace(-0.55, 0.55, 6):       # window bars
                        f.shell_box(c + q - 0.015, c + q + 0.015, -0.06, -0.03, 1.55, 3.55, "Rust")
        if f.kind == "street":
            if f.side == "-y":
                portal(b, f, z1, trim, frame, light, awn, "HOTEL" if hotel else None)
            else:
                door(f, 0, 2.6, 0.14, 3.0, frame, True, 90)
                f.add(-1.9, 1.9, -0.1, 0.25, 3.35, 3.7, trim)
                f.shell_box(-0.3, 0.3, 0.0, 0.3, 3.15, 3.34, light)
                for u in (-4.6, 4.6):
                    f.cut(u - 1.4, u + 1.4, -0.3, 0, 0.14, 3.2)   # goods doors
                    f.add(u - 1.4, u + 1.4, -0.34, -0.24, 0.14, 3.2, frame)
                    for z in np.arange(0.3, 3.1, 0.3):
                        f.add(u - 1.4, u + 1.4, -0.24, -0.2, z, z + 0.2, frame)
    if hotel:                                                   # two-storey lobby window over the door
        f = foot[0]
        for i, u in enumerate((-3.4, 0, 3.4)):
            f.cut(u - 1.25, u + 1.25, -0.4, 0, levels[1] + 0.5, levels[2] - 0.9)
            f.add(u - 1.25, u + 1.25, -0.44, -0.3, levels[1] + 0.5, levels[2] - 0.9, frame)
            for q in (-1, 1):
                f.cut(u + q * 0.6 - 0.52, u + q * 0.6 + 0.52, -0.38, -0.3, levels[1] + 0.6, levels[2] - 1.0)
                f.pane(u + q * 0.6 - 0.52, u + q * 0.6 + 0.52, -0.38, levels[1] + 0.6, levels[2] - 1.0, 60 + 2 * i + (q > 0), 1)
    # --- storeys above
    path0 = outline(r0, notches)
    for bi, q in enumerate(blocks):
        r, lv = q[0], q[1]
        path = path0 if bi == 0 else outline(r, q[2])
        fs = faces_of(b, path, r)
        tops = 2 if bi == 0 else 1
        for f in fs:
            if bi == 0:
                n, w, kinds = prewar_front(b, f, lv, rhythm, (0, 0), tops, brick, trim, frame)
                if f.kind == "street":
                    arch_heads(f, n, w, kinds, lv[-2] + 2.8 + 0.35, trim)
            else:
                prewar_front(b, f, lv, rhythm, (-1, 0), tops, brick, trim, frame)
        if bi == 0:
            quoins(b, r, z_base + 0.1, lv[-3] - 0.35, trim)
            b.sweep(path, lift(BAND, lv[-3], 1.15), trim)
            b.sweep(path, lift(BAND, lv[1], 0.8), trim)
            b.sweep(path, lift(CORNICE, lv[-1] + 0.5, 1.12), trim)
            modillions(b, path, lv[-1] + 0.5, 1.25, 0.42, [(-0.05, -0.76), (0.92, -0.76), (0.86, -0.98), (0.3, -1.3), (-0.05, -1.34)], trim)
            z_c = lv[-1] + 1.1
        else:
            z_c = lv[-1] + 1.1
            if bi < len(blocks) - 1 or len(lv) > 2:
                b.sweep(path, lift(CORNICE, lv[-1] + 0.35, 0.62), trim)
                modillions(b, path, lv[-1] + 0.35, 1.0, 0.26, [(-0.05, -0.47), (0.5, -0.47), (0.46, -0.6), (-0.05, -0.8)], trim)
        b.sweep(path, lift(COPING, z_c), trim)
    b.sweep(outline(r0, []), lift(BAND, z_base, 1.5), trim)
    b.sweep(outline(r0, []), lift(BAND, levels[1] + 0.1, 0.9), trim)
    b.path, b.blocks = path0, blocks
    # --- fire escapes on the lot sides
    for f in foot:
        if f.kind == "side":
            fire_escape(f, 0.0, [round(v + 0.02, 3) for v in levels[2:-1]], "Rust", 3.6)
    # --- roofs
    zr = main
    rr = rects[1]
    for x, y in ((-28.2, 15.4), (27.6, -15.6), (-24, 15.6), (7.6, 15.7), (28.3, 6), (-28.4, -5), (21, -15.6)):
        vent(b, x, y, zr, b.rng.uniform(0.9, 2.0), b.rng.uniform(0.07, 0.16), "Rust")
    for x, y in ((28.0, 11.5), (-28.0, 9.0)):                   # chimneys
        b.paint(x - 0.7, x + 0.7, y - 1.1, y + 1.1, zr - 0.02, zr + 4.2, brick)
        b.paint(x - 0.8, x + 0.8, y - 1.2, y + 1.2, zr + 4.2, zr + 4.45, trim)
        for q in (-0.55, 0.55):
            b.lathe(x, y + q, [(0.26, zr + 4.4), (0.2, zr + 5.1), (0.24, zr + 5.15), (0.24, zr + 5.25)], "Rust", 10)
    for x, y in ((-28.3, -13.5), (28.4, -9), (26, 15)):
        aerial(b, x, y, zr, b.rng.uniform(3, 4.5))
    return b, core, light, trim


def prewar_a():
    lv = [0, 5.2, 9.2] + [round(9.2 + 3.25 * k, 3) for k in range(1, 12)]        # 44.95
    b, core, light, trim = prewar(
        "Prewar_A", 11, "BrickRed", "PaintedMetal__2F4438", "PaintedMetal__2F4438", lv, [[3.25] * 3, [3.6]],
        [(-30, 30, -17, 17), (-25, 25, -12.143, 12.143), (-15, 15, -7.286, 7.286)], [(1, -6, 6, 8.0)],
        {"street": "PBTPSP", "side": ".SWP", "court": "SB"},
        {("-y", 0): "DELI", ("-y", 1): "LAUNDRY", ("-y", 2): "", ("-y", 9): "BOOKS", ("-y", 10): "", ("-y", 11): "PIZZA",
         ("+y", 0): "SHOES", ("+y", 1): "", ("+y", 10): "BAKERY", ("+y", 11): "CAFE"}, 62.0)
    z2, z3 = 54.7, 58.3
    roof_house(b, (-6.5, 6.5, -4.6, 4.6), z3, 62.0, "BrickRed", "PaintedMetal__2F4438", light)
    water_tank(b, -10.9, 0.8, z3, 2.2, 4.4, 3.2, "Rust", 0.1)
    water_tank(b, 11.2, -0.6, z3, 1.9, 3.8, 2.4, "Rust", 0.3)
    water_tank(b, 20.8, 2.0, z2, 1.8, 3.8, 3.4, "Rust", 0.0)
    fan_box(b, -21.5, 6, z2, 3.0, 2.2, 1.9, fans=2)
    fan_box(b, -22, -7, z2, 2.2, 2.2, 1.7)
    duct(b, [(-21.5, 7, z2 + 0.75), (-21.5, 10.2, z2 + 0.75), (-17, 10.2, z2 + 0.75)], 0.6, 0.6)
    skylight(b, 20.5, -8.5, z2, 4.0, 2.6, "Rust")
    for x, y in ((-24, 1), (24, -3), (18.5, 9.5), (-18.5, -10)):
        vent(b, x, y, z2, b.rng.uniform(0.8, 1.7), 0.12)
    for x, y in ((3, 3), (-4, -3)):
        vent(b, x, y, 62.0, 1.1, 0.16)
    aerial(b, 5.4, 3.8, 62.0, 5.0)
    aerial(b, -5.4, -3.6, 62.0, 3.6)
    b.cut = 10.9
    b.bites = [((-28.5, -14.5, 27.0), (11.0, 10.0, 9.5), 3), ((13.0, -16.0, 38.5), (8.5, 8.5, 7.0), 8), ((28.5, 12.0, 33.0), (8.0, 10.0, 8.5), 21),
               ((-15.0, 17.0, 23.0), (7.5, 7.0, 5.5), 14)]
    b.lost = [((24.0, -17.5, 45.3), (4.5, 2.2, 2.5), 5), ((30.5, -2.0, 20.0), (2.2, 4.0, 5.5), 6)]
    b.tiers = [[60, 34, 0, 45.9], [50, 24.3, 45.9, 55.6], [30, 14.6, 55.6, 59.2], [13, 9.2, 59.2, 62.0]]
    return b


def prewar_b():
    lv = [0, 5.6, 9.8] + [round(9.8 + 3.3 * k, 3) for k in range(1, 16)]         # 59.3
    b, core, light, trim = prewar(
        "Prewar_B", 23, "BrickBrown", "PaintedMetal__8A8670", "PaintedMetal__8A8670", lv, [[3.3] * 5, [3.6]],
        [(-30, 30, -17, 17), (-25, 25, -12.143, 12.143), (-15, 15, -7.286, 7.286)],
        [(-1, -5, 5, 8.0), (1, 10, 20, 7.0), (1, -20, -10, 7.0)],
        {"street": "PSTPSP", "side": "S.PW", "court": "SP"},
        {("-y", 0): "BAR", ("-y", 1): "CAFE", ("-y", 2): "", ("-y", 9): "FLOWERS", ("-y", 10): "", ("-y", 11): "HATS",
         ("+y", 0): "BARBER", ("+y", 1): "", ("+y", 2): "TAILOR", ("+y", 9): "", ("+y", 10): "", ("+y", 11): "LIQUOR"}, 84.0, True)
    paint = "PaintedMetal__8A8670"
    zr, z2, z3 = 59.3, 75.8, 79.4
    roof_house(b, (-6.5, 6.5, -4.6, 4.6), z3, 84.0, "BrickBrown", paint, light)
    water_tank(b, -10.9, 0.4, z3, 2.2, 4.6, 3.4, "Rust", 0.2)
    water_tank(b, 11.0, 0.2, z3, 2.0, 4.2, 3.0, "Rust", 0.0)
    water_tank(b, 20.6, 5.5, z2, 2.0, 4.2, 4.2, "Rust", 0.5)
    fan_box(b, -20.5, 5, z2, 3.6, 2.4, 2.2, fans=2)
    fan_box(b, 20, -4, z2, 2.4, 2.4, 1.8)
    duct(b, [(-20.5, 4, z2 + 0.8), (-20.5, -3, z2 + 0.8), (-15.2, -3, z2 + 0.8)], 0.7, 0.6)
    for x, y in ((-23, -8), (22.5, 0.5), (17.5, 10.5), (-17, 10)):
        vent(b, x, y, z2, b.rng.uniform(0.8, 1.9), 0.13)
    aerial(b, 5, 3.6, 84.0, 5.0)
    # Letters on an iron frame over the front, read from the street.
    f = Face(b, "-y", -8.45, -30, 30)
    x0, x1, base, top = -13.4, 13.4, z2 + 3.8, z2 + 9.5
    for z in (base - 0.12, base + 2.7, top):
        f.shell_box(x0, x1, -0.1, 0.0, z, z + 0.14, "Rust")
    for u in np.linspace(x0 + 0.1, x1 - 0.1, 11):
        f.shell_box(u - 0.07, u + 0.07, -0.16, -0.02, z2 - 0.1, top + 0.14, "Rust")
        f.bar((u, -0.1, top - 0.6), (u, -1.35, z2 + 4.4), 0.1, 0.1, "Rust")
    for u in np.linspace(x0 + 0.1, x1 - 0.1, 11)[:-1:3]:
        f.bar((u, -0.08, z2 + 0.2), (u + 2.6, -0.08, base + 2.8), 0.07, 0.07, "Rust")
    f.b.text(f, "H O T E L", 0, 0.08, base + 0.12, 7.2, light, 0.3)
    # Blade sign on the corner of the front.
    f = Face(b, "-y", -17.0, -30, 30)
    u, z0, z1 = -26.9, 14.4, 32.0
    f.shell_box(u - 0.22, u + 0.22, 0.55, 2.75, z0, z1, paint)
    f.shell_box(u - 0.3, u + 0.3, 0.45, 2.85, z1, z1 + 0.25, "Steel")
    f.shell_box(u - 0.3, u + 0.3, 0.45, 2.85, z0 - 0.25, z0, "Steel")
    for z in (z0 + 1, (z0 + z1) / 2, z1 - 1):
        f.shell_box(u - 0.06, u + 0.06, -0.2, 0.7, z - 0.1, z + 0.1, "Rust")
    for s in (-1, 1):
        e = Face.__new__(Face)
        e.b, e.side, e.plane = b, ("-x" if s < 0 else "+x"), u + s * 0.22
        for k, c in enumerate("HOTEL"):
            b.text(e, c, (18.65 if s < 0 else -18.65), 0.05, z1 - 3.35 - k * 3.4, 3.4, light, 0.12)
        for d in (0.63, 2.63):
            f.shell_box(u + s * 0.2 - 0.04, u + s * 0.2 + 0.04, d, d + 0.05, z0 + 0.2, z1 - 0.2, light)
    b.cut = 11.5
    b.bites = [((27.0, -15.5, 35.0), (11.0, 9.5, 10.5), 4), ((-13.0, -15.5, 51.0), (9.0, 9.0, 9.0), 9), ((-28.5, 12.5, 41.0), (9.0, 10.5, 10.0), 22),
               ((24.0, 16.0, 26.0), (8.0, 8.0, 6.5), 17)]
    b.lost = [((8.0, -17.5, 59.7), (4.0, 2.2, 2.6), 5), ((-30.5, 1.0, 26.0), (2.2, 4.5, 7.0), 6), ((29.0, 16.0, 59.7), (3.5, 5.0, 2.5), 7)]
    b.tiers = [[60, 34, 0, 60.3], [50, 24.3, 60.3, 76.8], [30, 14.6, 76.8, 80.4], [13, 9.2, 80.4, 84.0]]
    return b


# ------------------------------------------------------------------------------------------------ art-deco office block
def deco_front(b, f, levels, first, wall, stone, metal, tile, bay=3.0):
    """Piers that run through from bottom to top, dark bays with metal panels between them, tiles and finials at the top."""
    L = f.u1 - f.u0
    n = max(1, round(L / bay))
    w = L / n
    z0, z1 = levels[first], levels[-1]
    top = z1 + 1.1
    for i in range(n):
        a, e = f.u0 + i * w + 0.42, f.u0 + (i + 1) * w - 0.42
        a, e = a + 0.55 * (i == 0), e - 0.55 * (i == n - 1)
        m = (a + e) / 2
        f.cut(a, e, -0.14, 0, z0, z1 - 0.7)             # the bay lies back behind the piers
        for k in range(first, len(levels) - 1):
            z, zn = levels[k], levels[k + 1]
            s, h = z + 0.95, zn - 0.62
            last = k == len(levels) - 2
            f.cut(a, e, -0.42, 0, s, h)
            f.add(m - 0.09, m + 0.09, -0.42, -0.1, s, h, metal)
            f.pane(a, m - 0.09, -0.42, s, h, 2 * i, k)
            f.pane(m + 0.09, e, -0.42, s, h, 2 * i + 1, k)
            fine = z < 28                               # finer parts only where a giant's eye comes close
            if fine:
                f.add(a, e, -0.42, -0.34, s + (h - s) * 0.45, s + (h - s) * 0.45 + 0.07, metal, "air")
            if k > first or z0 > 12:
                f.add(a, e, -0.2, -0.14, z - 0.62, s, metal)
                if fine:
                    f.add(a, e, -0.2, -0.04, s - 0.1, s, metal)
                    f.add(a, e, -0.2, -0.06, z - 0.62, z - 0.52, metal)
                for q, r in (((a + m) / 2, 0.1), (m, 0.1), ((m + e) / 2, 0.1)) if fine else ((m, 0.42),):
                    f.add(q - r, q + r, -0.2, -0.05, z - (0.52 if fine else 0.4), s - (0.1 if fine else 0.2), metal)
            if last:                                    # tiles over the last windows, with a stepped zigzag
                f.cut(a, e, -0.14, 0, h, z1 + 0.78)
                f.add(a, e, -0.2, -0.14, h, z1 + 0.78, tile)
                r, y = (e - a) / 2 - 0.04, h + 0.05
                for q, d in ((1.0, -0.05), (0.56, 0.04)):   # two chevrons and a stepped sun between them
                    f.plate([(m - r * q, y), (m - r * q + 0.24, y), (m, y + 1.28 * q - 0.3), (m + r * q - 0.24, y), (m + r * q, y),
                             (m, y + 1.28 * q)], -0.2, d, stone)
                f.shell_box(m - 0.16, m + 0.16, -0.2, 0.1, y - 0.03, y + 0.3, stone)
    for i in range(n + 1):                              # piers
        c = f.u0 + i * w
        big = i % 3 == 0 or i == n
        d = 0.42 if big else 0.2
        a, e = c - (0.42 if big else 0.3), c + (0.42 if big else 0.3)
        a, e = max(a, f.u0), min(e, f.u1)
        if i in (0, n):
            a, e = (f.u0, f.u0 + 0.75) if i == 0 else (f.u1 - 0.75, f.u1)
        f.add(a, e, -0.2, d, z0, top + (0.9 if big else 0.25), wall)
        if big:
            f.cut((a + e) / 2 - 0.07, (a + e) / 2 + 0.07, d - 0.1, d, z0 + 0.6, top - 2.6)       # flute
            f.add(a + 0.13, e - 0.13, -0.15, d + 0.12, top - 2.6, top + 1.5, tile)
            f.add(a + 0.27, e - 0.27, -0.1, d + 0.24, top - 1.8, top + 2.2, tile)
    return n, w


def deco_portal(b, f, z1, wide, stone, metal, tile, light, name=None):
    """Stepped portal two storeys high with a fan over the doors."""
    for k, (g, d) in enumerate(((1.9, 0.62), (1.25, 0.46), (0.6, 0.3))):
        f.add(-wide - g, wide + g, -0.5, d, 0, z1 + g * 0.9 - 0.4, stone)
    f.cut(-wide, wide, -0.7, 0.7, 0.12, z1 - 0.6)
    f.add(-wide, wide, -0.76, -0.55, 0.12, z1 - 0.6, metal)
    n = max(3, int(wide * 2 / 1.25)) | 1
    w = 2 * wide / n
    for i in range(n):
        a, e = -wide + i * w + 0.07, -wide + (i + 1) * w - 0.07
        f.cut(a, e, -0.66, -0.55, 0.35, 2.75)
        f.pane(a, e, -0.66, 0.35, 2.75, i, 0)
        f.cut(a, e, -0.66, -0.55, 3.3, z1 - 0.75)
        f.pane(a, e, -0.66, 3.3, z1 - 0.75, i, 1)
        for z in (3.3 + (z1 - 4.05) * q for q in (0.33, 0.66)):
            f.add(a, e, -0.66, -0.6, z - 0.03, z + 0.03, metal)
    f.add(-wide - 0.3, wide + 0.3, -0.6, 1.6, 2.85, 3.2, metal)      # marquee
    f.shell_box(-wide - 0.1, wide + 0.1, -0.4, 1.45, 2.82, 2.86, light)
    f.shell_box(-wide - 0.22, wide + 0.22, 1.55, 1.63, 2.98, 3.06, light)
    c = z1 - 0.1
    for k in range(9):                                  # fan of rays
        t = math.pi * (k + 0.5) / 9
        r = (2.5 if k % 2 == 0 else 1.9) * min(1.0, wide / 3.2)
        u = np.array([math.cos(t), math.sin(t)])
        v = np.array([-u[1], u[0]])
        q = [u * 0.35 - v * 0.05, u * r * 0.86 - v * 0.26, u * r, u * r * 0.86 + v * 0.26, u * 0.35 + v * 0.05]
        f.plate([(p[0], c + p[1]) for p in q], 0.2, 0.74 + 0.05 * (k % 2), tile)
    f.plate([(0.62 * math.cos(t), c + 0.62 * math.sin(t)) for t in np.linspace(0, math.pi, 9)], 0.2, 0.9, tile)
    for s in (-1, 1):                                   # tall sconces
        q = s * (wide + 0.95)
        f.shell_box(q - 0.13, q + 0.13, 0.4, 0.66, 2.6, 4.4, light)
        f.shell_box(q - 0.2, q + 0.2, 0.4, 0.74, 2.35, 2.6, metal)
        f.shell_box(q - 0.2, q + 0.2, 0.4, 0.74, 4.4, 4.55, metal)
    if name:
        b.text(f, name, 0, 1.62, 3.24, 0.8, light, 0.12)


def deco_foot(b, f, z1, dark, metal, light, shops, portals):
    """Dark glazed ground floor with show windows between the piers."""
    f.add(f.u0, f.u1, -0.1, 0.06, 0, z1 - 0.35, dark, "solid")
    f.add(f.u0 - 0.1, f.u1 + 0.1, -0.1, 0.1, 0, 0.7, dark)
    f.add(f.u0 - 0.16, f.u1 + 0.16, -0.1, 0.16, z1 - 0.35, z1 - 0.05, metal)
    n = round((f.u1 - f.u0) / 6)
    w = (f.u1 - f.u0) / n
    for i in range(n):
        c = f.u0 + (i + 0.5) * w
        if abs(c) < portals.get(f.side, 0) + 1.5:
            continue
        name = shops.get((f.side, i))
        if name is not None:
            shopfront(f, c, w - 1.5, z1 - 0.7, 200 + 6 * i, metal, name, metal if i % 2 else None, light)
        elif f.kind == "side" and i % 3 == 1:
            f.cut(c - 1.9, c + 1.9, -0.35, 0, 0.12, 4.2)        # goods gate
            f.add(c - 1.9, c + 1.9, -0.4, -0.3, 0.12, 4.2, "Steel")
            for z in np.arange(0.3, 4.1, 0.34):
                f.add(c - 1.9, c + 1.9, -0.3, -0.26, z, z + 0.2, "Steel")
        else:
            for q in (-1.1, 1.1):
                f.cut(c + q - 0.85, c + q + 0.85, -0.35, 0, 1.3, z1 - 1.3)
                f.pane(c + q - 0.85, c + q + 0.85, -0.35, 1.3, z1 - 1.3, 200 + 6 * i + (q > 0), 0)
                f.add(c + q - 0.85, c + q + 0.85, -0.35, -0.27, z1 - 2.4, z1 - 2.3, metal)
                f.add(c + q - 0.95, c + q + 0.95, -0.1, 0.12, 1.15, 1.3, metal)


def deco(name, seed, wall, stone, metal, tile, dark, light, masses, shops, core, columns, height):
    """masses: list of (rects, path, levels). The first one stands on the street."""
    b = Building(name, "Deco", seed)
    b.height = height
    for q in ("Inside", wall, stone, "Glass", metal, tile, dark, "Steel", "RoofTar", "Rust", light):
        b.m(q)
    lv0 = masses[0][2]
    for rects, path, lv in masses:
        mass(b, rects, lv, wall)
    for k, (rects, path, lv) in enumerate(masses):
        cols = len(b.columns)
        structure(b, core, *columns, lv, 0.8, rooms=core[3] + 0.6, crosses=columns[0][1::3])
        if k:
            b.columns = b.columns[:cols]
            b.cores.pop()
    portals = {"-y": 6.0, "+y": 4.0}
    for k, (rects, path, lv) in enumerate(masses):
        box = (min(r[0] for r in rects), max(r[1] for r in rects), min(r[2] for r in rects), max(r[3] for r in rects))
        for f in faces_of(b, path, box):
            if k == 0:
                deco_front(b, f, lv, 1, wall, stone, metal, tile)
                deco_foot(b, f, lv[1], dark, metal, light, shops, portals)
                if f.side in portals:
                    deco_portal(b, f, lv[1] + 2.4, 3.2 if f.side == "-y" else 2.1, stone, metal, tile, light)
            else:
                deco_front(b, f, lv, 0, wall, stone, metal, tile)
        b.sweep(path, lift(COPING, lv[-1] + 1.1), stone)
    b.sweep(masses[0][1], [(-0.2, lv0[1] - 0.05), (0.55, lv0[1] - 0.05), (0.55, lv0[1] + 0.12), (0.45, lv0[1] + 0.25), (-0.2, lv0[1] + 0.3)], stone)
    return b


def crown_box(b, rect, z0, z1, wall, tile, light, step=1.5):
    """Lantern storey: fins with lit niches between them. Hollow."""
    x0, x1, y0, y1 = rect
    b.paint(x0, x1, y0, y1, z0, z1, wall)
    b.paint(x0 + WALL, x1 - WALL, y0 + WALL, y1 - WALL, z0, z1 - SLAB, VOID)
    b.slabs.append((z1 - SLAB, z1))
    for f in faces_of(b, outline(rect, []), rect):
        L = f.u1 - f.u0
        n = max(3, round(L / step))
        w = L / n
        for i in range(n):
            a, e = f.u0 + i * w + 0.24, f.u0 + (i + 1) * w - 0.24
            if 0 < i < n - 1:
                f.cut(a, e, -0.35, 0, z0 + 1.0, z1 - 0.9)
                f.shell_box(a + 0.08, e - 0.08, -0.4, -0.3, z0 + 1.05, z1 - 1.0, light)
        for i in range(n + 1):
            c = min(max(f.u0 + i * w, f.u0 + 0.2), f.u1 - 0.2)
            f.add(c - 0.2, c + 0.2, -0.1, 0.32, z0, z1 + 0.55, tile if i % 2 else wall)
    b.sweep(outline(rect, []), lift(COPING, z1), wall)


def deco_a():
    v = 17 / 6
    H = [6.0] + [round(6.0 + 3.6 * k, 3) for k in range(1, 23)]
    core, cols = (-6, 6, -4.4, 4.4), ([-24, -18, -12, 0, 12, 18, 24], [-11.33, -4.4, 4.4, 11.33])
    r = [(-30, 30, -17, 17), (-24, 24, -5 * v, 5 * v), (-18, 18, -4 * v, 4 * v), (-12, 12, -3 * v, 3 * v)]
    lv = [[0] + H[:7], H[6:14], H[13:20], H[19:23]]                 # 27.6, 52.8, 74.4, 85.2
    wall, stone, metal, tile = "Limestone", "Limestone", "PaintedMetal__6B5637", "Terracotta__4F8F7E"
    dark, light = "Terracotta__2A3133", "Light__FFC27A"
    b = deco("Deco_A", 41, wall, stone, metal, tile, dark, light, [([q], outline(q, []), l) for q, l in zip(r, lv)],
             {("-y", 0): "BANK", ("-y", 1): "", ("-y", 8): "TOBACCO", ("-y", 9): "SHOES", ("+y", 0): "PRINTING", ("+y", 2): "", ("+y", 7): "LUNCH",
              ("+y", 9): "TAILOR"}, core, cols, 92.0)
    crown_box(b, (-9, 9, -6, 6), 85.2, 89.2, wall, tile, light)
    crown_box(b, (-6, 6, -3.9, 3.9), 89.2, 92.0, wall, tile, light, 1.2)
    for k, (q, h) in enumerate(((4.6, 0.7), (3.4, 1.3), (2.2, 1.9))):
        b.box(-q, q, -q * 0.68, q * 0.68, 91.9, 92.0 + h, metal)
    b.pipe([(0, 0, 93.7), (0, 0, 97.0)], 0.12, "Steel", 8)
    b.pipe([(0, 0, 96.9), (0, 0, 102.0)], 0.06, "Steel", 6)
    b.lathe(0, 0, [(0.05, 101.9), (0.2, 102.1), (0.2, 102.3), (0.05, 102.5)], light, 8)
    z = 27.6
    fan_box(b, -27, 10, z, 2.4, 4.0, 2.0)
    fan_box(b, 27, -3, z, 2.4, 3.0, 1.8)
    for x, y in ((-27, -5), (27, 6), (10, 15.6), (-14, 15.6), (26.6, 13)):
        vent(b, x, y, z, b.rng.uniform(0.9, 2.2), 0.14, "Rust")
    duct(b, [(-27, 7.6, z + 0.8), (-27, 0, z + 0.8), (-24.2, 0, z + 0.8)], 0.7, 0.7)
    z = 52.8
    skylight(b, -21, -6, z, 3.0, 3.6, "Rust")
    fan_box(b, 21, 4, z, 2.6, 4.4, 2.2)
    fan_box(b, -21, 6, z, 2.4, 2.4, 1.7)
    for x, y in ((21, -4), (-21, 0), (4, 12.6), (-7, 12.6)):
        vent(b, x, y, z, b.rng.uniform(0.9, 2.0), 0.13)
    z = 74.4
    fan_box(b, 15, -3, z, 2.4, 3.4, 2.0)
    fan_box(b, -15, 3, z, 2.4, 3.4, 2.0)
    aerial(b, 15.4, 8, z, 4.5)
    b.pipe([(-10.3, 6.8, 85.0), (-10.3, 6.8, 90.4)], 0.32, "Steel", 12)
    b.pipe([(10.3, 6.8, 85.0), (10.3, 6.8, 89.2)], 0.24, "Steel", 12)
    b.cut = 11.4
    b.bites = [((28.0, -14.5, 26.0), (11.0, 10.0, 9.0), 5), ((-15.0, -13.0, 45.0), (10.5, 9.0, 10.0), 12), ((16.5, 10.5, 62.0), (8.5, 9.5, 9.0), 19),
               ((-28.0, 12.0, 27.0), (9.5, 11.0, 8.5), 27)]
    b.lost = []
    b.tiers = [[61, 35, 0, 28.7], [49, 29.3, 28.7, 53.9], [37, 23.7, 53.9, 75.5], [25, 18, 75.5, 86.3], [18.6, 12.6, 86.3, 89.8], [12.6, 8.4, 89.8, 92.0]]
    return b


def notched(x, y, a, c):
    """Outline of a rectangle +-x, +-y with a step a x c taken out of each corner, and two rectangles that cover it."""
    p = [(-x, -y + c), (-x + a, -y + c), (-x + a, -y), (x - a, -y), (x - a, -y + c), (x, -y + c),
         (x, y - c), (x - a, y - c), (x - a, y), (-x + a, y), (-x + a, y - c), (-x, y - c)]
    return p, [(-x, x, -y + c, y - c), (-x + a, x - a, -y, y)]


def deco_b():
    v = 17 / 6
    H = [6.5] + [round(6.5 + 3.7 * k, 3) for k in range(1, 28)]
    core, cols = (-6, 6, -4.4, 4.4), ([-24, -18, -12, 0, 12, 18, 24], [-11.33, -4.4, 4.4, 11.33])
    wall, stone, metal, tile = "BrickPale__EACFAA", "Limestone", "Steel", "Terracotta__C7A66B"
    dark, light = "Terracotta__3A2C27", "Light__FFC27A"
    r0 = (-30, 30, -17, 17)
    p1, r1 = notched(27, 5 * v, 3, v)
    p2, r2 = notched(18, 4 * v, 3, v)
    lv = [[0] + H[:6], H[5:14], H[13:28]]                           # 25.0, 54.6, 106.4
    b = deco("Deco_B", 47, wall, stone, metal, tile, dark, light, [([r0], outline(r0, []), lv[0]), (r1, p1, lv[1]), (r2, p2, lv[2])],
             {("-y", 0): "CIGARS", ("-y", 1): "", ("-y", 7): "", ("-y", 8): "RECORDS", ("-y", 9): "CAFE", ("+y", 0): "HARDWARE", ("+y", 1): "",
              ("+y", 8): "RADIO", ("+y", 9): "DRUGS"}, core, cols, 118.0)
    z = lv[2][-1]
    crown_box(b, (-12, 12, -7.5, 7.5), z, 112.2, wall, tile, light)
    crown_box(b, (-7.5, 7.5, -5.1, 5.1), 112.2, 118.0, wall, tile, light)
    for q, h in ((5.8, 0.8), (4.2, 1.7), (2.6, 2.8), (1.2, 4.2)):
        b.box(-q, q, -q * 0.62, q * 0.62, 117.9, 118.0 + h, "Steel")
    b.pipe([(0, 0, 122.0), (0, 0, 127.0)], 0.14, "Steel", 8)
    b.pipe([(0, 0, 126.9), (0, 0, 131.0)], 0.06, "Steel", 6)
    for s in (-1, 1):                                               # stepped shoulders on the narrow sides
        for k in range(4):
            x = 18 + 0.0
            b.box(*sorted((s * (x - 0.6), s * (x + 0.55 - 0.1 * k))), -2.6 + 0.6 * k, 2.6 - 0.6 * k, z - 9 + 2.6 * k, z - 1.0 + 1.6 * k, tile)
    z = 25.0
    fan_box(b, -28.4, 8, z, 1.7, 4.0, 1.9)
    for x, y in ((28.4, -7), (28.3, 4), (12, 15.7), (-9, 15.7), (-28.4, -6), (28, 14)):
        vent(b, x, y, z, b.rng.uniform(0.9, 2.2), 0.14, "Rust")
    z = 54.6
    fan_box(b, 22.4, 3, z, 3.2, 5.0, 2.4)
    fan_box(b, -22.4, -3, z, 3.2, 5.0, 2.4)
    duct(b, [(22.4, 5.6, z + 0.9), (22.4, 9.4, z + 0.9), (15.2, 9.4, z + 0.9)], 0.8, 0.7)
    skylight(b, -21.6, 6.5, z, 3.6, 3.2, "Rust")
    for x, y in ((21, -7), (-21, 2), (3, 12.8), (-9, 12.8)):
        vent(b, x, y, z, b.rng.uniform(0.9, 2.0), 0.13)
    aerial(b, -14, 0, 106.4, 5.0)
    aerial(b, 14.4, 3, 106.4, 4.0)
    b.cut = 11.9
    b.bites = [((-27.0, -14.0, 32.0), (11.0, 10.5, 10.0), 6), ((14.0, -11.0, 66.0), (9.5, 9.0, 10.5), 13), ((23.0, 12.0, 47.0), (10.0, 9.5, 10.0), 18),
               ((-15.5, 9.0, 86.0), (8.0, 8.5, 9.0), 29)]
    b.lost = []
    b.tiers = [[61, 35, 0, 26.1], [55, 29.3, 26.1, 55.7], [37, 23.7, 55.7, 107.5], [24.6, 15.6, 107.5, 112.2], [15.6, 10.8, 112.2, 118.0]]
    return b


# ------------------------------------------------------------------------------------------------ 1960s office slab
def glass_hall(b, rect, z0, z1, stone, frame, step=3.0, doors=("-y", "+y")):
    """Lobby behind tall glass, hollow, on the ground."""
    x0, x1, y0, y1 = rect
    b.paint(x0, x1, y0, y1, z0, z1, frame)
    b.paint(x0 + 0.6, x1 - 0.6, y0 + 0.6, y1 - 0.6, z0, z1, VOID)
    for f in faces_of(b, outline(rect, []), rect):
        n = round((f.u1 - f.u0) / step)
        w = (f.u1 - f.u0) / n
        for i in range(n):
            a, e = f.u0 + i * w + (0.06 if i else 0.3), f.u0 + (i + 1) * w - (0.06 if i < n - 1 else 0.3)
            if f.kind == "side" and i % 4 == 1:
                f.add(a, e, -0.1, 0.03, z0, z1, stone)
                continue
            mid = f.side in doors and abs((a + e) / 2) < 5
            q = [(z0 + 0.12, z0 + 2.5), (z0 + 2.6, z1)] if mid else [(z0 + 0.25, z1)]
            for k, (p0, p1) in enumerate(q):
                f.cut(a, e, -0.12, 0, p0, p1)
                f.pane(a, e, -0.12, p0, p1, i, k)
                if mid and k == 0:
                    m = (a + e) / 2
                    f.add(m - 0.05, m + 0.05, -0.12, -0.04, p0, p1, frame)
                    for s in (-0.18, 0.18):
                        f.shell_box(m + s - 0.02, m + s + 0.02, -0.14, 0.02, z0 + 0.8, z0 + 1.9, "Steel")


def cooling_tower(b, x, y, z, w, d, h, mat, frame, fans=2):
    """Big louvred box on a steel frame with fan stacks."""
    for u in (-w / 2 + 0.2, w / 2 - 0.2):
        for v in (-d / 2 + 0.2, d / 2 - 0.2):
            b.box(x + u - 0.1, x + u + 0.1, y + v - 0.1, y + v + 0.1, z - 0.05, z + 0.95, frame)
    b.box(x - w / 2, x + w / 2, y - d / 2, y + d / 2, z + 0.9, z + h, mat)
    n = 7
    for k in range(n):
        zz = z + 1.15 + k * (h - 1.6) / n
        for s in (-1, 1):
            q = y + s * d / 2
            b.shell(*loft([[(u, q - s * 0.05, zz), (u, q + s * 0.16, zz + 0.02), (u, q + s * 0.16, zz + 0.07), (u, q - s * 0.05, zz + 0.3)]
                           for u in (x - w / 2 + 0.1, x + w / 2 - 0.1)]), mat)
    for k in range(fans):
        c = x - w / 2 + w * (k + 0.5) / fans
        r = min(w / fans, d) * 0.4
        b.lathe(c, y, [(r * 1.08, z + h - 0.05), (r, z + h + 0.5), (r * 1.06, z + h + 1.0), (r * 0.98, z + h + 1.0), (r * 0.93, z + h + 0.3),
                       (0.2, z + h + 0.3), (0.16, z + h + 0.6)], mat, 18)
        for a in np.linspace(0, 2 * math.pi, 7)[:-1]:
            p = np.array([math.cos(a), math.sin(a)])
            b.bar((c, y, z + h + 0.45), (c + p[0] * r * 0.9, y + p[1] * r * 0.9, z + h + 0.45), 0.4, 0.04, frame)
    b.pipe([(x - w / 2 - 0.25, y, z - 0.1), (x - w / 2 - 0.25, y, z + h * 0.7), (x - w / 2 + 0.2, y, z + h * 0.8)], 0.17, frame, 8)
    for v in (-0.22, 0.22):
        b.bar((x + w / 2 + 0.12, y + v, z - 0.1), (x + w / 2 + 0.12, y + v, z + h + 0.9), 0.05, 0.05, frame)
        for zz in (z + 1.5, z + h - 0.3):
            b.box(x + w / 2 - 0.05, x + w / 2 + 0.13, y + v - 0.02, y + v + 0.02, zz, zz + 0.05, frame)
    for zz in np.arange(z + 0.3, z + h + 0.8, 0.4):
        b.box(x + w / 2 - 0.02 if zz > z + 1 and int(zz * 10) % 4 == 0 else x + w / 2 + 0.1, x + w / 2 + 0.14, y - 0.22, y + 0.22, zz, zz + 0.03, frame)


def louvres(f, u0, u1, z0, z1, mat, step=0.3):
    f.cut(u0, u1, -0.3, 0, z0, z1)
    f.add(u0, u1, -0.36, -0.3, z0, z1, mat)
    for z in np.arange(z0 + 0.1, z1 - 0.12, step):
        f.add(u0, u1, -0.3, -0.08, z, z + 0.1, mat)


def mast(b, x, y, z, h, mat, w=0.9):
    """Lattice mast."""
    legs = [(-w / 2, -w / 2), (w / 2, -w / 2), (w / 2, w / 2), (-w / 2, w / 2)]
    n = int(h / 1.4)
    k = lambda t: 1 - 0.7 * t
    for u, v in legs:
        b.bar((x + u, y + v, z - 0.1), (x + u * k(1), y + v * k(1), z + h), 0.09, 0.09, mat)
    for i in range(n):
        t0, t1 = i / n, (i + 1) / n
        for q, (p, r) in enumerate(zip(legs, legs[1:] + legs[:1])):
            if (i + q) % 2:
                p, r = r, p
            b.bar((x + p[0] * k(t0), y + p[1] * k(t0), z + h * t0), (x + r[0] * k(t1), y + r[1] * k(t1), z + h * t1), 0.05, 0.05, mat)
    b.pipe([(x, y, z + h - 1.2), (x, y, z + h + 3.5)], 0.05, mat, 5)
    b.box(x - w * 0.2, x + w * 0.2, y - w * 0.2, y + w * 0.2, z + h - 0.1, z + h, mat)
    b.lathe(x + w * 0.45, y, [(0.55, z + h * 0.55 - 0.5), (0.6, z + h * 0.55), (0.55, z + h * 0.55 + 0.5)], mat, 12)


def slab_a():
    b = Building("Slab_A", "Slab", 61)
    wall, dark, light = "Concrete", "PaintedMetal__3D4346", "Light__FFD9A6"
    for q in ("Inside", wall, "Glass", dark, "Steel", "RoofTar", "Panel", "Rust", light):
        b.m(q)
    b.height, b.cut = 75.0, 11.4
    lv = [6.2] + [round(6.2 + 3.6 * k, 3) for k in range(1, 19)]                 # 71.0
    r = (-30, 30, -17, 17)
    core, xs, ys = (-7, 7, -4.2, 4.2), [-24, -18, -12, 0, 12, 18, 24], [-12, -4.2, 4.2, 12]
    b.paint(*r, 0, 0.3, "Panel")                                    # paved plinth
    glass_hall(b, (-25.5, 25.5, -12.6, 12.6), 0.3, 5.3, "Panel", dark)
    b.paint(*r, 5.3, 6.2, wall)
    b.slabs.append((5.3, 6.2))
    mass(b, [r], lv, wall)
    structure(b, core, xs, ys, [0, 5.3 + SLAB], 0.8)
    cols = b.columns[:]
    b.cores.pop()
    structure(b, core, xs, ys, lv, 0.8, rooms=5.2, crosses=[-24, -12, 12, 24])
    b.columns = cols
    for x in np.arange(-27, 28, 6.0):                               # free columns under the building
        for y in (-15.6, 15.6):
            b.paint(x - 0.5, x + 0.5, y - 0.7, y + 0.7, 0.3, 5.3, wall)
            b.columns.append((x, y, 1.0))
    for y in (-7.8, 0, 7.8):
        for x in (-28.4, 28.4):
            b.paint(x - 0.7, x + 0.7, y - 0.5, y + 0.5, 0.3, 5.3, wall)
            b.columns.append((x, y, 1.0))
    for x in np.arange(-24, 25, 6.0):                               # lamps in the ceiling of the arcade
        for y in (-14.8, 14.8):
            b.box(x - 0.28, x + 0.28, y - 0.28, y + 0.28, 5.24, 5.35, light)
    top = lv[-1]
    for f in faces_of(b, outline(r, []), r):
        n = 20 if f.kind == "street" else 12
        w = (f.u1 - f.u0) / n
        if f.kind == "side":                                        # blank end walls with panel joints and one strip of windows
            for z in lv[1:]:
                for a, e in ((f.u0, -w), (w, f.u1)):
                    f.cut(a, e, -0.05, 0, z - 0.03, z + 0.03)
            for u in (-11.333, -5.667, 5.667, 11.333):
                f.cut(u - 0.03, u + 0.03, -0.05, 0, 5.3, top + 1.1)
        rng = range(n) if f.kind == "street" else (5, 6)
        for i in rng:
            a, e = f.u0 + i * w + 0.17, f.u0 + (i + 1) * w - 0.17
            for k in range(len(lv) - 1):
                z, zn = lv[k], lv[k + 1]
                f.cut(a, e, -0.34, 0, z + 0.32, zn - 0.5)
                f.add(a, e, -0.4, -0.26, z + 0.32, z + 0.95, dark)
                f.add(a, e, -0.4, -0.2, z + 0.95, z + 1.02, "Steel")
                f.pane(a, e, -0.34, z + 1.02, zn - 0.5, 2 * i, k, cols=2)
                m = (a + e) / 2
                f.add(m - 0.04, m + 0.04, -0.4, -0.24, z + 0.32, zn - 0.5, "Steel")
        lo, hi = (f.u0, f.u1) if f.kind == "street" else (-w - 0.17, w + 0.17)
        for i in range(n + 1):
            c = f.u0 + i * w
            if lo - 0.2 <= c <= hi + 0.2:
                a, e = max(c - 0.17, f.u0), min(c + 0.17, f.u1)
                f.add(a, e, -0.1, 0.55, 5.3, top + 0.5, wall)
        for z in lv:
            f.add(lo, hi, -0.1, 0.32, z - 0.5, z + 0.32, wall, "air")
    b.sweep(outline(r, []), lift([(0.62, -0.06), (0.62, 0.5), (0.55, 0.56), (-0.42, 0.56), (-0.49, 0.5), (-0.49, -0.06)], top + 0.62), wall)
    # roof
    q = (-16, 16, -7.5, 7.5)
    b.paint(*q, top, 75.0, wall)
    b.paint(-15.4, 15.4, -6.9, 6.9, top, 74.6, VOID)
    b.paint(-15.7, 15.7, -7.2, 7.2, 74.94, 75.0, "RoofTar")
    for f in faces_of(b, outline(q, []), q):
        n = 5 if f.kind == "street" else 2
        w = (f.u1 - f.u0) / n
        for i in range(n):
            if f.side == "-y" and i == 2:
                door(f, 0, 1.8, top + 0.1, 2.2, dark, deep=0.2)
                f.shell_box(-0.2, 0.2, -0.05, 0.18, top + 2.6, top + 2.75, light)
            else:
                louvres(f, f.u0 + i * w + 0.5, f.u0 + (i + 1) * w - 0.5, top + 0.8, top + 3.3, dark)
    cooling_tower(b, -22, 3.5, top, 7.0, 4.4, 4.6, "Steel", "Rust")
    cooling_tower(b, -22, -5.5, top, 7.0, 4.4, 4.6, "Steel", "Rust")
    cooling_tower(b, 22.5, 0, top, 4.4, 4.4, 4.0, "Steel", "Rust", 1)
    duct(b, [(16.0, 5, top + 1.2), (25.5, 5, top + 1.2), (25.5, 11.5, top + 1.2)], 1.0, 0.9)
    duct(b, [(15.8, -5, top + 1.0), (21, -5, top + 1.0), (21, -10, top + 1.0)], 0.8, 0.8)
    fan_box(b, 25.5, 12.5, top, 3.0, 2.4, 2.0, fans=2)
    fan_box(b, 21, -11, top, 3.2, 2.4, 2.0, fans=2)
    fan_box(b, 4, 12, top, 4.0, 2.4, 2.1, fans=2)
    skylight(b, -6, 12, top, 5.0, 2.6, "Rust")
    for x, y in ((-10, -12), (6, -11.5), (12, 13), (-27, 13), (27, -14), (-13, 11)):
        vent(b, x, y, top, b.rng.uniform(0.8, 2.0), 0.15)
    mast(b, 11, 0, 75.0, 9.0, "Rust")
    railing(b, [(-15.5, -7), (15.5, -7), (15.5, 7), (-15.5, 7), (-15.5, -7)], 75.0, "Rust")
    fan_box(b, -8, 0, 75.0, 3.4, 2.6, 1.8, fans=2)
    b.bites = [((-28.0, -14.5, 28.0), (11.5, 10.5, 9.0), 7), ((13.0, -15.0, 47.0), (11.0, 9.0, 9.5), 11), ((28.0, 14.0, 40.0), (10.0, 10.5, 11.0), 23),
               ((-8.0, 15.5, 25.0), (9.0, 8.0, 6.5), 33)]
    b.lost = []
    b.tiers = [[60, 34, 0, 72.1], [32, 15, 72.1, 75.0]]
    return b


def slab_b():
    b = Building("Slab_B", "Slab", 67)
    skin, blue, light, brick = "Panel", "PaintedMetal__3C6A72", "Light__FFD9A6", "BrickPale__E4E2D8"
    for q in ("Inside", skin, "Glass", blue, "Steel", brick, "RoofTar", "Rust", light):
        b.m(q)
    b.height, b.cut = 104.0, 11.2
    base = (-30, 30, -17, 17)
    r = (-27, 27, -12.5, 12.5)
    neck = (-24, 24, -9.8, 9.8)
    core, xs, ys = (-7, 7, -4.2, 4.2), [-25.2, -18, -9.6, 0, 9.6, 18, 25.2], [-11.0, -4.2, 4.2, 11.0]
    lv = [12.9] + [round(12.9 + 3.7 * k, 3) for k in range(1, 23)]               # 94.3
    # podium: recessed hall and shops below, a closed stone box with one long window above
    b.paint(*base, 0, 0.25, skin)
    hall = (-26, 26, -13.4, 13.4)
    glass_hall(b, hall, 0.25, 4.6, skin, "Steel")
    b.paint(*base, 4.6, 5.4, skin)
    b.slabs.append((4.6, 5.4))
    mass(b, [base], [5.4, 9.5], skin)
    for x in np.arange(-28, 29, 8.0):
        for y in (-16.0, 16.0):
            b.paint(x - 0.4, x + 0.4, y - 0.6, y + 0.6, 0.25, 4.6, skin)
            b.columns.append((x, y, 0.8))
    for y in (-8, 0, 8):
        for x in (-28.6, 28.6):
            b.paint(x - 0.6, x + 0.6, y - 0.4, y + 0.4, 0.25, 4.6, skin)
            b.columns.append((x, y, 0.8))
    for x in np.arange(-24, 25, 4.0):
        for y in (-15.0, 15.0):
            b.box(x - 0.25, x + 0.25, y - 0.25, y + 0.25, 4.55, 4.65, light)
    for f in faces_of(b, outline(base, []), base):
        L = f.u1 - f.u0
        n = round(L / 2.0)
        w = L / n
        a, e = f.u0 + 2 * w, f.u1 - 2 * w
        f.cut(a, e, -0.4, 0, 6.2, 8.6)
        f.pane(a, e, -0.4, 6.2, 8.6, 0, 1, cols=n - 4)
        f.add(a, e, -0.4, -0.3, 6.2, 6.3, "Steel")
        f.add(a, e, -0.4, -0.3, 8.5, 8.6, "Steel")
        for i in range(2, n - 1):
            c = f.u0 + i * w
            f.add(c - 0.05, c + 0.05, -0.4, -0.15, 6.2, 8.6, "Steel")
        for i in range(1, n, 2):                                    # joints in the stone
            c = f.u0 + i * w
            f.cut(c - 0.02, c + 0.02, -0.04, 0, 4.6, 6.0)
            f.cut(c - 0.02, c + 0.02, -0.04, 0, 8.8, 10.6)
        if f.kind == "street":
            b.text(f, "OFFICES" if f.side == "-y" else "ARCADE", 0, 0.02, 4.72, 0.75, light, 0.16)
    b.sweep(outline(base, []), lift(COPING, 10.6), "Steel")
    # neck: a storey drawn in behind columns, so that the tower floats over the podium
    glass_hall(b, neck, 9.5, 12.0, skin, "Steel", doors=())
    b.paint(*r, 12.0, 12.9, skin)
    b.slabs.append((12.0, 12.9))
    for x in xs:
        for y in (-11.4, 11.4):
            b.paint(x - 0.4, x + 0.4, y - 0.5, y + 0.5, 9.5, 12.0, skin)
    mass(b, [r], lv, brick)
    mass(b, [r], [94.3, 98.8], brick)
    structure(b, core, xs, ys, [0, 4.6 + SLAB, ], 0.8)
    b.cores.pop()
    keep = len(b.columns)
    for q in ([5.4, 9.5], [9.5, 12.0 + SLAB], lv, [94.3, 98.8]):
        structure(b, core, xs, ys, q, 0.8, rooms=5.4 if q is lv else None, crosses=[-18, 0, 18])
        b.cores.pop()
        b.columns = b.columns[:keep]
    b.cores.append(core)
    top = lv[-1]
    for f in faces_of(b, outline(r, []), r):
        n = round((f.u1 - f.u0) / 1.5)
        w = (f.u1 - f.u0) / n
        a, e, i0, i1 = f.u0, f.u1, 0, n
        if f.kind == "side":                                        # white brick ends with a slot of windows
            i0, i1 = n // 2 - 2, n // 2 + 2 + n % 2
            a, e = f.u0 + i0 * w, f.u0 + i1 * w
            for z in lv[1:]:
                f.cut(f.u0, a - 0.2, -0.03, 0, z - 0.02, z + 0.02)
                f.cut(e + 0.2, f.u1, -0.03, 0, z - 0.02, z + 0.02)
        else:
            a, e, i0, i1 = f.u0 + w * 0.5, f.u1 - w * 0.5, 0, n
        f.cut(a, e, -0.2, 0, 12.9, top)
        for k in range(len(lv) - 1):
            z, zn = lv[k], lv[k + 1]
            f.add(a, e, -0.3, -0.12, z, z + 0.95, blue)
            f.pane(a, e, -0.2, z + 0.95, zn - 0.45, i0, k, cols=i1 - i0)
            f.add(a, e, -0.3, -0.12, zn - 0.45, zn, blue)
            f.add(a, e, -0.3, -0.08, z + 0.9, z + 0.97, "Steel")
            f.add(a, e, -0.3, -0.08, zn - 0.48, zn - 0.41, "Steel")
        for i in range(i0, i1 + 1):
            c = min(max(f.u0 + i * w, a + 0.05), e - 0.05) if f.kind == "street" else f.u0 + i * w
            f.add(c - 0.045, c + 0.045, -0.3, 0.12, 12.0, 95.0, "Steel")
        f.add(f.u0 - 0.06, f.u1 + 0.06, -0.1, 0.06, 94.3, 94.9, "Steel")
        m = 9 if f.kind == "street" else 3                          # machine storey
        w = (f.u1 - f.u0) / m
        for i in range(m):
            louvres(f, f.u0 + i * w + 0.45, f.u0 + (i + 1) * w - 0.45, 95.3, 98.4, blue, 0.4)
    b.sweep(outline(r, []), lift(COPING, 99.9, 1.2), "Steel")
    # roof
    z = 98.8
    q = (-13, 10, -6, 6)
    b.paint(*q, z, 104.0, brick)
    b.paint(-12.4, 9.4, -5.4, 5.4, z, 103.6, VOID)
    b.paint(-12.7, 9.7, -5.7, 5.7, 103.94, 104.0, "RoofTar")
    b.sweep(outline(q, []), lift(COPING, 104.0, 0.8), "Steel")
    f = Face(b, "-y", -6, -13, 10)
    door(f, -3, 1.8, z + 0.1, 2.3, blue, deep=0.2)
    f.shell_box(-3.2, -2.8, -0.05, 0.18, z + 2.7, z + 2.85, light)
    louvres(f, 1, 8, z + 1.2, z + 4.2, blue, 0.4)
    louvres(f, -11.5, -5, z + 1.2, z + 4.2, blue, 0.4)
    f = Face(b, "+y", 6, -10, 13)
    louvres(f, -8, 0, z + 1.2, z + 4.2, blue, 0.4)
    cooling_tower(b, 17.5, 2.8, z, 8.4, 4.6, 5.0, "Steel", "Rust")
    cooling_tower(b, 17.5, -6.4, z, 8.4, 4.6, 5.0, "Steel", "Rust")
    cooling_tower(b, -19.5, 4.5, z, 7.0, 4.4, 4.4, "Steel", "Rust")
    duct(b, [(-13.2, -3, z + 1.2), (-20, -3, z + 1.2), (-20, -8, z + 1.2)], 1.1, 1.0)
    fan_box(b, -20, -9.2, z, 4.4, 2.6, 2.2, fans=2)
    fan_box(b, -2, 9, z, 4.4, 2.4, 2.0, fans=2)
    for x, y in ((-24, 0), (-8, -9.5), (5, -9.8), (8, 9.8), (24.5, 9.5), (-13, 9.5)):
        vent(b, x, y, z, b.rng.uniform(0.8, 2.2), 0.15)
    mast(b, -8, 0, 104.0, 13.0, "Rust", 1.2)
    fan_box(b, 4, 0, 104.0, 4.0, 3.0, 2.0, fans=2)
    railing(b, [(-12.6, -5.6), (9.6, -5.6), (9.6, 5.6), (-12.6, 5.6), (-12.6, -5.6)], 104.1, "Rust")
    z = 9.5                                                         # things on the podium roof
    for x, y in ((-15, -14.8), (9, 14.8), (21, -14.8)):
        fan_box(b, x, y, z, 2.8, 1.8, 1.4)
    skylight(b, -4, -14.8, z, 5.0, 2.4, "Steel")
    b.bites = [((-25.0, -10.5, 37.0), (10.5, 9.5, 11.0), 10), ((12.0, -11.0, 62.0), (12.0, 8.5, 10.0), 15), ((25.0, 9.5, 52.0), (9.5, 10.0, 12.0), 24),
               ((-13.0, 11.0, 78.0), (10.0, 8.5, 8.5), 35)]
    b.lost = []
    b.tiers = [[60, 34, 0, 10.7], [54, 25, 10.7, 99.9], [23, 12, 99.9, 104.0, -1.5, 0]]
    return b


# ------------------------------------------------------------------------------------------------ main
PLANS = {"Prewar_A": prewar_a, "Prewar_B": prewar_b, "Deco_A": deco_a, "Deco_B": deco_b, "Slab_A": slab_a, "Slab_B": slab_b}


def main():
    os.makedirs(OUT, exist_ok=True)
    names = ARGS[ARGS.index("--only") + 1].split(",") if "--only" in ARGS else list(PLANS)
    jobs = int(ARGS[ARGS.index("--jobs") + 1]) if "--jobs" in ARGS else 4
    if len(names) > 1:                                  # one Blender per building
        todo, running, failed = list(names), [], []
        while todo or running:
            while todo and len(running) < jobs:
                n = todo.pop(0)
                extra = ["--out", OUT] + [q for q in ("--intact", "--debug") if q in ARGS]
                running.append((n, subprocess.Popen([bpy.app.binary_path, "-b", "--factory-startup", "-P", os.path.abspath(__file__), "--",
                                                     "--only", n, *extra])))
            for n, p in list(running):
                if p.poll() is not None:
                    running.remove((n, p))
                    if p.returncode:
                        failed.append(n)
            time.sleep(0.2)
        assert not failed, failed
    else:
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        bpy.context.scene.unit_settings.scale_length = 0.01
        build(PLANS[names[0]]())
    if len(names) == len(PLANS):
        rows = []
        for n in PLANS:
            b = PLANS[n]()
            rows.append({"name": n, "type": b.type, "class": "Medium", "height": b.height, "size": [60, 34], "cut": b.cut, "tiers": b.tiers,
                         "holes": [[*c, *r] for c, r, _ in b.bites]})
        with open(os.path.join(OUT, "Buildings_mid.json"), "w", newline="\n") as fh:
            fh.write("[\n" + ",\n".join("  " + json.dumps(r) for r in rows) + "\n]\n")
        log("manifest written")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)                                     # Blender itself would report success
