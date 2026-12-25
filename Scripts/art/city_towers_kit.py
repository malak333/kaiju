"""Small modelling kit for make_city_towers.py: closed shells in numpy, solid booleans, cleaning, checks, FBX export.

Everything is modelled in METRES and turned into centimetres when it becomes a Blender mesh.
  Soup     a bag of closed shells (boxes, lofts, tubes ...) with a material name and a UV in metres on every face.
  Frame    one straight side of a floor plan: u runs along the wall, d points out of it, z up.
  union / subtract   Blender's MANIFOLD solver; materials and UVs survive it, hidden faces vanish.
"""
import math

import bmesh
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

UP = np.array([0.0, 0.0, 1.0])


# ------------------------------------------------------------------------------------------------ plans
def rect(w, d, cx=0.0, cy=0.0):
    w, d = w / 2, d / 2
    return np.array([(cx - w, cy - d), (cx + w, cy - d), (cx + w, cy + d), (cx - w, cy + d)])


def cross(w, d, front, side, cx=0.0, cy=0.0):
    """A rectangle w x d with square notches in its corners; front and side are the lengths left of the outer faces."""
    a, b, f, s = w / 2, d / 2, front / 2, side / 2
    p = [(-f, -b), (f, -b), (f, -s), (a, -s), (a, s), (f, s), (f, b), (-f, b), (-f, s), (-a, s), (-a, -s), (-f, -s)]
    return np.array(p) + (cx, cy)


def cham(w, d, c, cx=0.0, cy=0.0):
    """A rectangle with cut corners."""
    a, b = w / 2, d / 2
    p = [(-a + c, -b), (a - c, -b), (a, -b + c), (a, b - c), (a - c, b), (-a + c, b), (-a, b - c), (-a, -b + c)]
    return np.array(p) + (cx, cy)


def ngon(n, r, cx=0.0, cy=0.0, turn=0.0):
    a = np.arange(n) * 2 * math.pi / n + turn
    return np.stack([cx + r * np.cos(a), cy + r * np.sin(a)], 1)


def area2(p):
    p = np.asarray(p, float)
    q = np.roll(p, -1, 0)
    return float((p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]).sum())


def ccw(p):
    p = np.asarray(p, float)
    return p if area2(p) > 0 else p[::-1]


def offset(poly, o):
    """Moves every side of a plan outward by o, with mitred corners."""
    if o == 0:
        return np.asarray(poly, float)
    p = np.asarray(poly, float)
    a = p - np.roll(p, 1, 0)
    b = np.roll(p, -1, 0) - p
    a /= np.linalg.norm(a, axis=1, keepdims=True)
    b /= np.linalg.norm(b, axis=1, keepdims=True)
    na, nb = np.stack([a[:, 1], -a[:, 0]], 1), np.stack([b[:, 1], -b[:, 0]], 1)
    return p + (na + nb) * (o / (1 + (na * nb).sum(1)))[:, None]


def inside(poly, x, y):
    p = np.asarray(poly, float)
    q = np.roll(p, -1, 0)
    hit = (p[:, 1] > y) != (q[:, 1] > y)
    if not hit.any():
        return False
    p, q = p[hit], q[hit]
    return bool((x < (q[:, 0] - p[:, 0]) * (y - p[:, 1]) / (q[:, 1] - p[:, 1]) + p[:, 0]).sum() % 2)


def ease(pts, r):
    """Cuts every outward corner of a small profile by r, so that it catches the light."""
    p = ccw(pts)
    out = []
    n = len(p)
    for i in range(n):
        a, b, c = p[i - 1], p[i], p[(i + 1) % n]
        u, v = a - b, c - b
        lu, lv = np.linalg.norm(u), np.linalg.norm(v)
        turn = (b - a)[0] * (c - b)[1] - (b - a)[1] * (c - b)[0]
        if turn > 1e-6 and min(lu, lv) > 2.5 * r:
            out += [b + u / lu * r, b + v / lv * r]
        else:
            out.append(b)
    return np.array(out)


class Frame:
    def __init__(self, a, b, index=0):
        self.a = np.asarray(a, float)
        d = np.asarray(b, float) - self.a
        self.L = float(np.linalg.norm(d))
        self.t = d / self.L
        self.n = np.array([self.t[1], -self.t[0]])
        self.index = index

    def xy(self, u, d):
        return self.a + self.t * u + self.n * d

    def at(self, u, d, z):
        x, y = self.xy(u, d)
        return np.array([x, y, z])


def sides(poly):
    return [Frame(poly[i], poly[(i + 1) % len(poly)], i) for i in range(len(poly))]


# ------------------------------------------------------------------------------------------------ shells
class Soup:
    def __init__(self):
        self.v, self.f, self.m, self.uv, self.s = [], [], [], [], []

    def add(self, V, F, mat, uv=None, smooth=False):
        b = len(self.v)
        self.v += [tuple(map(float, p)) for p in V]
        self.f += [[b + int(i) for i in f] for f in F]
        self.m += [mat] * len(F) if isinstance(mat, str) else list(mat)
        self.uv += [None] * len(F) if uv is None else list(uv)
        self.s += [smooth] * len(F)

    def join(self, o):
        b = len(self.v)
        self.v += o.v
        self.f += [[b + i for i in f] for f in o.f]
        self.m += o.m
        self.uv += o.uv
        self.s += o.s
        return self

    def rings(self, polys, mat, top=None, bot=None, smooth=False, uv=None):
        """Joins equal-length closed loops of 3D points, counter-clockwise from above, into a closed skin."""
        n, k = len(polys[0]), len(polys)
        F, M = [], []
        mats = [mat] * (k - 1) if isinstance(mat, str) else mat
        for j in range(k - 1):
            for i in range(n):
                i2 = (i + 1) % n
                F.append((j * n + i, j * n + i2, (j + 1) * n + i2, (j + 1) * n + i))
                M.append(mats[j])
        F.append(tuple(range(n))[::-1])
        M.append(bot or mats[0])
        F.append(tuple((k - 1) * n + i for i in range(n)))
        M.append(top or mats[-1])
        self.add(np.concatenate(polys), F, M, uv, smooth)
        if smooth:
            self.s[-1] = self.s[-2] = False

    def loft(self, poly, rings, mat, top=None, bot=None):
        """A solid stack of the plan `poly` moved outward by o at height z, for (o, z) in rings."""
        out = []
        for o, z in rings:
            p = offset(poly, o)
            out.append(np.column_stack([p, np.full(len(p), z)]))
        self.rings(out, mat, top, bot)

    def prism(self, pts, z0, z1, mat, top=None, bot=None):
        self.loft(ccw(pts), [(0, z0), (0, z1)], mat, top, bot)

    def box(self, x0, x1, y0, y1, z0, z1, mat, top=None):
        self.prism([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1, mat, top)

    def sweep(self, poly, prof, mat):
        """A band around a plan: closed profile [(outward, z)] run along every side."""
        prof = ccw(prof)
        n, k = len(poly), len(prof)
        loops = [offset(poly, o) for o, z in prof]
        V = [(*loops[j][i], prof[j][1]) for j in range(k) for i in range(n)]
        F = [(j * n + i, j * n + (i + 1) % n, ((j + 1) % k) * n + (i + 1) % n, ((j + 1) % k) * n + i) for j in range(k) for i in range(n)]
        self.add(V, F, mat)

    def fprism(self, fr, prof, z0, z1, mat, top=None, round_=0.0):
        """A vertical bar on a wall; prof = [(u, d)]."""
        pts = [fr.xy(u, d) for u, d in prof]
        self.prism(ease(pts, round_) if round_ else pts, z0, z1, mat, top)

    def fbox(self, fr, u0, u1, d0, d1, z0, z1, mat, front=None, top=None):
        """A box on a wall. front: another material for the face that looks outward."""
        V = [fr.at(u, d, z) for z in (z0, z1) for u, d in ((u0, d1), (u1, d1), (u1, d0), (u0, d0))]
        F = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        self.add(V, F, [mat, top or mat, front or mat, mat, mat, mat])

    def pane(self, fr, u0, u1, d, z0, z1, frame, number, back=0.3):
        """One window as a closed box with a glass front; number tells it apart from all other windows."""
        self.fbox(fr, u0, u1, d - back, d, z0, z1, frame, "Glass")
        a, b = number + 0.002, number + 0.998
        self.uv[-4] = [(a, 0.002), (b, 0.002), (b, 0.998), (a, 0.998)]

    def fplate(self, fr, pts, d0, d1, mat, front=None):
        """A flat shape on a wall, [(u, z)], from depth d0 out to d1."""
        p = ccw(pts)
        n = len(p)
        V = [fr.at(u, d1, z) for u, z in p] + [fr.at(u, d0, z) for u, z in p]
        F = [tuple(range(n)), tuple(range(n, 2 * n))[::-1]] + [(i, n + i, n + (i + 1) % n, (i + 1) % n) for i in range(n)]
        self.add(V, F, [front or mat] + [mat] * (n + 1))

    def stud(self, fr, u0, u1, z0, z1, d0, d1, mat):
        """A low pyramid on a wall: the cheapest cast ornament."""
        V = [fr.at(u0, d0, z0), fr.at(u1, d0, z0), fr.at(u1, d0, z1), fr.at(u0, d0, z1), fr.at((u0 + u1) / 2, d1, (z0 + z1) / 2)]
        self.add(V, [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4), (3, 2, 1, 0)], mat)

    def obox(self, c, X, Y, Z, mat, front=None):
        """A box from its centre and three half-axis vectors (right-handed)."""
        c, X, Y, Z = (np.asarray(a, float) for a in (c, X, Y, Z))
        if np.dot(np.cross(X, Y), Z) < 0:
            X = -X
        V = [c + i * X + j * Y + k * Z for k in (-1, 1) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        self.add(V, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], mat)

    def bar(self, a, b, w, h, mat, up=UP):
        """A straight box beam from a to b, w wide and h high."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        d = b - a
        L = np.linalg.norm(d)
        x = np.cross(d / L, up)
        if np.linalg.norm(x) < 1e-3:
            x = np.cross(d / L, (1.0, 0, 0))
        x /= np.linalg.norm(x)
        z = np.cross(x, d / L)
        self.obox((a + b) / 2, x * w / 2, d / 2, z * h / 2, mat)

    def path(self, pts, prof, mat, up=UP, smooth=False, scale=None):
        """Sweeps a closed 2D profile [(side, up)] along a line of points; ends are capped."""
        P = np.asarray(pts, float)
        T = np.gradient(P, axis=0) if len(P) > 2 else np.tile(P[1] - P[0], (2, 1))
        T /= np.linalg.norm(T, axis=1, keepdims=True)
        prof = ccw(prof)
        loops = []
        side = None
        for i, (p, t) in enumerate(zip(P, T)):
            x = np.cross(t, up) if side is None else side - t * np.dot(side, t)
            if np.linalg.norm(x) < 0.05:
                x = np.cross(t, (0.31, 0.95, 0.1))
            x /= np.linalg.norm(x)
            side = x
            y = np.cross(x, t)
            k = 1 if scale is None else scale[i]
            loops.append(p + (np.outer(prof[:, 0], x) + np.outer(prof[:, 1], y)) * k)
        n, k = len(prof), len(P)
        along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        around = np.concatenate([[0], np.cumsum(np.linalg.norm(np.roll(prof, -1, 0) - prof, axis=1))])
        F, uv = [], []
        for j in range(k - 1):
            for i in range(n):
                i2 = (i + 1) % n
                F.append((j * n + i2, j * n + i, (j + 1) * n + i, (j + 1) * n + i2))
                uv.append([(around[i + 1], along[j]), (around[i], along[j]), (around[i], along[j + 1]), (around[i + 1], along[j + 1])])
        F += [tuple(range(n)), tuple((k - 1) * n + i for i in range(n))[::-1]]
        uv += [None, None]
        # prof is counter-clockwise in (x, y) with x = t x up, so faces above are wound for a normal pointing out
        self.add(np.concatenate(loops), F, mat, uv, smooth)
        if smooth:
            self.s[-1] = self.s[-2] = False

    def tube(self, pts, r, mat, n=6, smooth=True):
        self.path(pts, ngon(n, r), mat, smooth=smooth)

    def cyl(self, x, y, z0, z1, r0, r1, mat, n=16, top=None, smooth=True):
        self.lathe(x, y, [(r0, z0), (r1, z1)], mat, n, top, smooth)

    def lathe(self, x, y, prof, mat, n=16, top=None, smooth=True, turn=0.0):
        """Turned shape from [(radius, z)], bottom to top."""
        loops = []
        for r, z in prof:
            p = ngon(n, max(r, 0.01), x, y, turn)
            loops.append(np.column_stack([p, np.full(n, z)]))
        R = max(r for r, z in prof)
        uv, run = [], 0.0
        for j in range(len(prof) - 1):
            step = math.hypot(prof[j + 1][0] - prof[j][0], prof[j + 1][1] - prof[j][1])
            for i in range(n):
                a, b = 2 * math.pi * R * i / n, 2 * math.pi * R * (i + 1) / n
                uv.append([(a, run), (b, run), (b, run + step), (a, run + step)])
            run += step
        self.rings(loops, mat, top, None, smooth, uv + [None, None])

    # -------------------------------------------------------------------------------------------- to Blender
    def mesh(self, name="soup"):
        V = np.array(self.v, np.float64)
        me = bpy.data.meshes.new(name)
        counts = np.array([len(f) for f in self.f], np.int32)
        loops = np.fromiter((i for f in self.f for i in f), np.int32, int(counts.sum()))
        start = np.concatenate([[0], np.cumsum(counts)[:-1]]).astype(np.int32)
        me.vertices.add(len(V))
        me.vertices.foreach_set("co", (V * 100).astype(np.float32).ravel())
        me.loops.add(len(loops))
        me.loops.foreach_set("vertex_index", loops)
        me.polygons.add(len(counts))
        me.polygons.foreach_set("loop_start", start)
        # face normals (Newell) and box-projected UVs
        P = V[loops]
        nxt = np.arange(len(loops)) + 1
        nxt[start + counts - 1] = start
        face = np.repeat(np.arange(len(counts)), counts)
        Q = P[nxt]
        c = np.cross(P, Q)
        N = np.stack([np.bincount(face, c[:, k], len(counts)) for k in range(3)], 1)
        # numerically safer for far away faces: relative to the first corner
        P0 = P[start][face]
        c = np.cross(P - P0, Q - P0)
        N = np.stack([np.bincount(face, c[:, k], len(counts)) for k in range(3)], 1)
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
        names = list(dict.fromkeys(self.m))
        index = {m: i for i, m in enumerate(names)}
        mi = np.array([index[m] for m in self.m], np.int32)
        rough = np.array([m in ("Inside", "Rubble") for m in names])[mi]
        UV = project(P, N[face], rough[face])
        for i, uv in enumerate(self.uv):
            if uv is not None:
                UV[start[i]:start[i] + counts[i]] = uv
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", UV.astype(np.float32).ravel())
        for m in names:
            me.materials.append(material(m))
        me.polygons.foreach_set("material_index", mi)
        me.polygons.foreach_set("use_smooth", np.array(self.s, bool))
        me.update(calc_edges=True)
        return me


def project(P, N, rough):
    """UV in metres along the face: u level, v up the slope. Broken faces use their main axis, so noise does not split them."""
    flat = np.abs(N[:, 2]) > 0.92
    t = np.stack([-N[:, 1], N[:, 0], np.zeros(len(N))], 1)
    ln = np.linalg.norm(t, axis=1, keepdims=True)
    t = np.where(ln > 1e-6, t / np.maximum(ln, 1e-6), [1.0, 0, 0])
    b = np.cross(N, t)
    uv = np.stack([(P * t).sum(1), (P * b).sum(1)], 1)
    uv = np.where(flat[:, None], np.stack([P[:, 0], P[:, 1]], 1), uv)
    a = np.abs(N)
    ax = np.where((a[:, 2] >= a[:, 0]) & (a[:, 2] >= a[:, 1]), 2, np.where(a[:, 0] > a[:, 1], 0, 1))
    r = np.select([(ax == 2)[:, None], (ax == 0)[:, None]], [P[:, :2], P[:, [1, 2]]], P[:, [0, 2]])
    return np.where(rough[:, None], r, uv)


def material(name):
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
        m.use_fake_user = True
    return m


# ------------------------------------------------------------------------------------------------ solids
def _object(me, name="tmp"):
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def _drop(ob):
    me = ob.data
    bpy.data.objects.remove(ob)
    if me.users == 0:
        bpy.data.meshes.remove(me)


def boolean(a, b, op, may_be_empty=False):
    """a, b: meshes; returns a new mesh, frees both. b may be a list (applied in order)."""
    for x in b if isinstance(b, (list, tuple)) else [b]:
        if isinstance(x, Soup):
            if not x.f:
                continue
            x = x.mesh()
        oa, ob = _object(a), _object(x)
        mod = oa.modifiers.new("b", "BOOLEAN")
        mod.solver, mod.operation, mod.object, mod.material_mode = "MANIFOLD", op, ob, "TRANSFER"
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(oa.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
        if len(me.polygons) == 0:
            if may_be_empty:
                return None
            raise RuntimeError("boolean gave nothing")
        _drop(oa)
        _drop(ob)
        a = me
    return a


def triangulate(me):
    """Triangles only. Large outlines with holes can come out folded; those are cut again the other way."""
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    bad = _folded(bm, "BEAUTY")
    if bad:
        worse = _folded(bm, "EAR_CLIP", bad)
        bm.faces.ensure_lookup_table()
        ears = [bm.faces[i] for i in sorted(bad - worse)]
        if ears:
            bmesh.ops.triangulate(bm, faces=ears, quad_method="BEAUTY", ngon_method="EAR_CLIP")
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3], quad_method="BEAUTY", ngon_method="BEAUTY")
    # two triangles on the same three corners, back to back, are a fold without thickness
    seen, twin = {}, []
    for f in bm.faces:
        k = tuple(sorted(v.index for v in f.verts))
        if k in seen:
            twin += [f, seen.pop(k)]
        else:
            seen[k] = f
    if twin:
        bmesh.ops.delete(bm, geom=twin, context="FACES")
    bm.to_mesh(me)
    bm.free()
    return me


def _folded(bm, method, only=None):
    """Indices of polygons whose triangles would face both ways."""
    bm.faces.ensure_lookup_table()
    bm.faces.index_update()
    t = bm.copy()
    t.faces.ensure_lookup_table()
    pick = [f for f in t.faces if len(f.verts) > 4 and (only is None or f.index in only)]
    normal = {f.index: f.normal.copy() for f in pick}
    t.faces.layers.int.new("from")
    lay = t.faces.layers.int["from"]
    for f in t.faces:
        f[lay] = f.index
    pick = [f for f in t.faces if len(f.verts) > 4 and (only is None or f.index in only)]
    bmesh.ops.triangulate(t, faces=pick, quad_method="BEAUTY", ngon_method=method)
    t.normal_update()
    bad = {f[lay] for f in t.faces if f[lay] in normal and f.calc_area() > 0.5 and f.normal.dot(normal[f[lay]]) < -0.1}
    t.free()
    return bad


def join(meshes):
    """One mesh from several; slots are merged by name."""
    bm = bmesh.new()
    names = []
    for me in meshes:
        bm.faces.ensure_lookup_table()
        n = len(bm.faces)
        bm.from_mesh(me)
        bm.faces.ensure_lookup_table()
        slot = []
        for m in me.materials:
            if m.name not in names:
                names.append(m.name)
            slot.append(names.index(m.name))
        for f in bm.faces[n:]:
            f.material_index = slot[f.material_index]
    out = bpy.data.meshes.new("joined")
    bm.to_mesh(out)
    bm.free()
    for n in names:
        out.materials.append(material(n))
    return out


def arrays(me):
    V = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", V)
    T = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", T)
    M = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", M)
    return V.reshape(-1, 3).astype(np.float64), T.reshape(-1, 3), M


def components(nv, T):
    """A label per vertex: which shell it belongs to."""
    lab = np.arange(nv)
    a = np.concatenate([T[:, 0], T[:, 1]])
    b = np.concatenate([T[:, 1], T[:, 2]])
    while True:
        lo = np.minimum(lab[a], lab[b])
        new = lab.copy()
        np.minimum.at(new, lab[a], lo)
        np.minimum.at(new, lab[b], lo)
        new = new[new]
        while not np.array_equal(new, new[new]):
            new = new[new]
        if np.array_equal(new, lab):
            break
        lab = new
    return np.unique(lab, return_inverse=True)[1]


def tri_volume(V, T):
    a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    return (np.cross(a, b) * c).sum(1) / 6


def loose(me):
    """Shells that hang in the air: not joined, through any chain of touching shells, to the heaviest one.
    Closed voids (negative volume) belong to the solid. Returns (faces to remove, number of shells removed, volume m3)."""
    V, T, _ = arrays(me)
    lab = components(len(V), T)[T[:, 0]]
    n = lab.max() + 1
    vol = np.bincount(lab, tri_volume(V, T), n) / 1e6
    tree = BVHTree.FromPolygons(V.tolist(), T.tolist(), all_triangles=True, epsilon=0.0)
    pairs = np.array(tree.overlap(tree), np.int64)
    a, b = lab[pairs[:, 0]], lab[pairs[:, 1]]
    e = np.unique(np.stack([a, b], 1)[a != b], axis=0)
    seen = np.zeros(n, bool)
    seen[np.argmax(vol)] = True
    while len(e):
        new = seen.copy()
        new[e[seen[e[:, 0]], 1]] = True
        new[e[seen[e[:, 1]], 0]] = True
        if np.array_equal(new, seen):
            break
        seen = new
    seen |= vol < 0
    return np.nonzero(~seen[lab])[0], int((~seen).sum()), float(vol[~seen].sum())


def remove_faces(me, faces):
    if len(faces) == 0:
        return me
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.faces[i] for i in faces], context="FACES")
    bm.to_mesh(me)
    bm.free()
    return me


def report(me):
    """Numbers that prove a mesh is what the contract asks for."""
    V, T, M = arrays(me)
    e = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1).astype(np.int64)
    d = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    key = e[:, 0] * len(V) + e[:, 1]
    _, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
    flip = np.bincount(inv, np.where(d[:, 0] < d[:, 1], 1, -1))
    ar = np.linalg.norm(np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]), axis=1) / 2
    lab = components(len(V), T)[T[:, 0]]
    vol = np.bincount(lab, tri_volume(V, T)) / 1e6
    lo, hi = V.min(0) / 100, V.max(0) / 100
    return dict(tris=len(T), size=[round(float(x), 2) for x in hi - lo], min=[round(float(x), 2) for x in lo],
                max=[round(float(x), 2) for x in hi], open_edges=int((cnt % 2 != 0).sum()), pinched_edges=int((cnt > 2).sum()), turned_edges=int((flip != 0).sum()),
                thin_tris=int((ar < 0.01).sum()), shells=int(lab.max() + 1), voids=int((vol < 0).sum()), solid_m3=round(float(vol.sum())),
                slots=[m.name.split(".")[0] for m in me.materials])


def finish(me, name):
    """Drops unused slots, sets flat shading except on round things, and returns an object."""
    used = np.zeros(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", used)
    keep, new = np.unique(used, return_inverse=True)
    names = [me.materials[i].name for i in keep]
    me.materials.clear()
    for n in names:
        me.materials.append(material(n))
    me.polygons.foreach_set("material_index", new.astype(np.int32))
    if "UVMap" not in me.uv_layers or len(me.uv_layers) != 1:
        raise RuntimeError("uv layers: %s" % [u.name for u in me.uv_layers])
    me.set_sharp_from_angle(angle=math.radians(38))
    me.name = name
    ob = _object(me, name)
    ob.name = name
    return ob


def export(ob, path):
    for o in bpy.context.scene.objects:
        o.select_set(o is ob)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.export_scene.fbx(filepath=path, use_selection=True, object_types={"MESH"}, mesh_smooth_type="FACE", axis_forward="-Z",
                             axis_up="Y", apply_unit_scale=True, use_tspace=False, bake_anim=False)
