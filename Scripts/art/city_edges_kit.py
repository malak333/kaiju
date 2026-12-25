"""Small kit for make_city_edges.py: walls of dressed stone, parts of finished models, and wreckage.

Shells and Models come from city_props_kit.py: closed surfaces in metres, texture coordinates in metres.
  Side        one straight side of a stone building: u runs to the right seen from outside, d points out of it, z up.
  lay         cuts a wall into stones whose joints fall on those painted in the limestone texture.
  dressed, rugged, stone, block, moulding   the stones themselves.
  finished    a model that already exists, as arrays to cut, bend and lay down.
  floor, heap, strewn   broken floors, mounds and what lies on them.
"""
import math
import re

import bpy
import numpy as np

import city_towers_kit as K
from city_props_kit import Shell, loft, noise3, signed_volume, tube, unit  # noqa: E402


# ------------------------------------------------------------------------------------------------ shells
def outward(s):
    """The same shell with its faces turned to the outside."""
    if signed_volume(s.v, s.f) >= 0:
        return s
    return Shell(s.v, [q[::-1] for q in s.f], None if s.uv is None else [u[::-1] for u in s.uv])


def joined(shells):
    """One shell from many. Each keeps its own texture."""
    v, f, uv, n = [], [], [], 0
    for s in shells:
        s = outward(s).bake()
        v.append(s.v)
        f += [tuple(i + n for i in q) for q in s.f]
        uv += list(s.uv)
        n += len(s.v)
    return Shell(np.vstack(v), f, uv)


def each(slots):
    """A material per face, in order, for Model.add."""
    it = iter(slots)
    return lambda centre, normal: next(it)


def _mesh(s):
    s = outward(s)
    me = bpy.data.meshes.new("shell")
    me.from_pydata([tuple(p) for p in s.v], [], s.f)
    return me


def carved(body, *cutters):
    """Boolean difference, in triangles: big faces with holes in them would come back folded."""
    me = K.triangulate(K.boolean(_mesh(body), [_mesh(c) for c in cutters], "DIFFERENCE"))
    v, f, _ = K.arrays(me)
    bpy.data.meshes.remove(me)
    return Shell(v, f)


# ------------------------------------------------------------------------------------------------ stone walls
class Side:
    """One straight side of a plan that runs counter-clockwise, from corner a to corner b."""

    def __init__(self, a, b):
        self.a, way = np.array(a, float), np.subtract(b, a)
        self.long = float(np.hypot(*way))
        self.t = way / self.long
        self.n = np.array([self.t[1], -self.t[0]])
        self.R = np.array([[self.t[0], -self.n[0], 0], [self.t[1], -self.n[1], 0], [0, 0, 1.0]])

    def put(self, s, u=0.0, d=0.0, z=0.0):
        """Brings a shell made in (u, -d, z) to this side."""
        return s.move(u, -d, z).put(self.R, (*self.a, 0.0))

    def at(self, u, d, z):
        return np.array([*(self.a + self.t * u + self.n * d), z])


def sides(plan):
    return [Side(plan[i], plan[(i + 1) % len(plan)]) for i in range(len(plan))]


class Arch:
    """A round-headed opening: its middle u, half its width, the sill, and the height where the curve begins."""

    def __init__(self, u, half, sill, spring, ring):
        self.u, self.half, self.sill, self.spring, self.ring = u, half, sill, spring, ring

    @property
    def top(self):
        return self.spring + self.half

    def outline(self, n=14, grow=0.0, sill=None):
        a = np.linspace(0, math.pi, n + 1)
        r = self.half + grow
        z = self.sill if sill is None else sill
        return np.array([(self.u - r, z), (self.u + r, z)] + [(self.u + r * math.cos(t), self.spring + r * math.sin(t)) for t in a])

    def gap(self, za, zb):
        """What a course leaves open. Its ends lie hidden behind the ring stones."""
        if zb <= self.sill + 0.05:
            return None
        r, R, h0, h1 = self.half, self.half + self.ring, za - self.spring, zb - self.spring
        if h0 >= r:
            return None
        inner = math.sqrt(r * r - max(h0, 0.0) ** 2)
        outer = math.sqrt(max(0.0, R * R - max(h1, 0.0) ** 2))
        w = max(inner, (inner + outer) / 2)
        return self.u - w, self.u + w


def lay(u0, u1, z0, z1, high=1.0, gaps=(), start=0.2, shift=0.0, least=0.42):
    """Stones (u0, u1, z0, z1) of a wall in running bond, twice as long as high. gaps: functions (z0, z1) -> what stays open."""
    out = []
    for j in range(math.floor((z0 - start) / high + 1e-6), math.ceil((z1 - start) / high - 1e-6)):
        za, zb = max(z0, start + j * high), min(z1, start + (j + 1) * high)
        if zb - za < 0.15:
            continue
        spans = [(u0, u1)]
        for g in gaps:
            c = g(za, zb)
            if c:
                spans = [q for a, b in spans for q in ((a, min(b, c[0])), (max(a, c[1]), b)) if q[1] - q[0] > 0.1]
        for a, b in spans:
            first = shift + (0 if j % 2 else high)
            k = np.arange(math.ceil((a - first) / (2 * high)), math.floor((b - first) / (2 * high)) + 1)
            cuts = first + 2 * high * k
            cuts = [a] + [float(c) for c in cuts if a + least < c < b - least] + [b]
            out += [(p, q, za, zb) for p, q in zip(cuts, cuts[1:])]
    return np.array(out, float).reshape(-1, 4)


def painted(s, high=1.0, start=0.2, shift=0.0):
    """Texture for stones from `lay`: the joints in the picture, 0.75 m apart, land on the real ones."""
    k = 0.75 / high
    return s.shift_uv(-shift, -start).scale_uv(k, k)


def _corners(st, joint):
    u0, u1, z0, z1 = st[:, 0] + joint, st[:, 1] - joint, st[:, 2] + joint, st[:, 3] - joint
    return np.stack([u0, u1, u1, u0], 1), np.stack([z0, z0, z1, z1], 1)


INWARD = np.array([(1, 1), (-1, 1), (-1, -1), (1, -1)], float)


def dressed(st, rng, edge=0.04, joint=0.012, deep=0.25, uneven=0.012, worn=0.10):
    """Smooth stones with cut edges, their faces near d = 0. worn: share of corners that are knocked off."""
    n = len(st)
    u, z = _corners(st, joint)
    out = np.clip(rng.normal(0, uneven, n), -2 * uneven, 2 * uneven)[:, None] * np.ones(4)
    hit = np.where(rng.random((n, 4)) < worn, rng.uniform(0.05, 0.20, (n, 4)), 0.0)
    hit = np.minimum(hit, 0.3 * np.minimum(st[:, 1] - st[:, 0], st[:, 3] - st[:, 2])[:, None])
    e = edge + hit
    back = np.stack([u, np.full_like(u, deep), z], -1)
    rim = np.stack([u + INWARD[:, 0] * hit * 0.5, edge - out + hit * 0.45, z + INWARD[:, 1] * hit * 0.5], -1)
    face = np.stack([u + INWARD[:, 0] * e, -out, z + INWARD[:, 1] * e], -1)
    v = np.stack([back, rim, face], 1).reshape(-1, 3)
    one = [(3, 2, 1, 0), (8, 9, 10, 11)]
    for i in range(4):
        k = (i + 1) % 4
        one += [(i, k, 4 + k, 4 + i), (4 + i, 4 + k, 8 + k, 8 + i)]
    return Shell(v, [tuple(q) for q in (np.array(one)[None] + 12 * np.arange(n)[:, None, None]).reshape(-1, 4)])


def rugged(st, rng, bulge=0.16, edge=0.10, joint=0.025, deep=0.35, nx=4, nz=3):
    """Rock-faced stones: a cut margin, and inside it the face as the hammer left it."""
    n = len(st)
    u, z = _corners(st, joint)
    a, b = np.arange(nx + 1) / nx, np.arange(nz + 1) / nz
    ring = [(i, 0) for i in range(nx)] + [(nx, j) for j in range(nz)] + [(i, nz) for i in range(nx, 0, -1)] + [(0, j) for j in range(nz, 0, -1)]
    m = len(ring)
    wide, tall = u[:, 1] - u[:, 0], z[:, 2] - z[:, 0]
    back = np.stack([u, np.full_like(u, deep), z], -1)
    ra, rb = np.array([(a[i], b[j]) for i, j in ring]).T
    rim = np.stack([u[:, :1] + wide[:, None] * ra, np.full((n, m), edge), z[:, :1] + tall[:, None] * rb], -1)
    ga, gb = (q.ravel() for q in np.meshgrid(a, b, indexing="ij"))
    gu, gz = u[:, :1] + edge + (wide - 2 * edge)[:, None] * ga, z[:, :1] + edge + (tall - 2 * edge)[:, None] * gb
    lump = (1 - (2 * ga - 1) ** 4) * (1 - (2 * gb - 1) ** 4)
    p = np.stack([gu, gz, np.broadcast_to(np.arange(n)[:, None] * 3.7, gu.shape)], -1).reshape(-1, 3)
    rough = (noise3(p, 0.9, 3)[:, 0] * 0.6 + noise3(p, 2.3, 5)[:, 0] * 0.5).reshape(n, -1)
    face = np.stack([gu, -lump * bulge * (rng.uniform(0.55, 1.25, (n, 1)) + rough), gz], -1)
    v = np.concatenate([back, rim, face], 1)
    G = lambda i, j: 4 + m + i * (nz + 1) + j
    one = [(3, 2, 1, 0)] + [(G(i, j), G(i + 1, j), G(i + 1, j + 1), G(i, j + 1)) for i in range(nx) for j in range(nz)]
    one += [(4 + k, 4 + (k + 1) % m, G(*ring[(k + 1) % m]), G(*ring[k])) for k in range(m)]
    stops = [0, nx, nx + nz, 2 * nx + nz, m]
    one += [(i, (i + 1) % 4) + tuple(4 + k % m for k in range(stops[i + 1], stops[i] - 1, -1)) for i in range(4)]
    size = v.shape[1]
    return Shell(v.reshape(-1, 3), [tuple(q + size * k for q in f) for k in range(n) for f in one])


def stone(front, d0, d1, edge=0.04):
    """One stone from the outline of its front in (u, z), from depth d0 out to d1, with cut edges."""
    p = K.ccw(front)
    q = K.offset(p, -edge)
    ring = lambda o, d: np.column_stack([o[:, 0], np.full(len(o), -d), o[:, 1]])
    return outward(loft([ring(p, d0), ring(p, d1 - edge), ring(q, d1)]))


def block(plan, z0, z1, edge=0.04, ease=True):
    """One stone from its plan in (x, y), with cut edges all round."""
    p = K.ease(plan, edge) if ease else K.ccw(plan)
    q = K.offset(p, -edge)
    ring = lambda o, z: np.column_stack([o, np.full(len(o), z)])
    return outward(loft([ring(q, z0), ring(p, z0 + edge), ring(p, z1 - edge), ring(q, z1)]))


def quoin(a, b, la, lb, z0, z1, out=0.06, deep=0.8, edge=0.05):
    """A corner stone where side a ends and side b begins; la and lb are its lengths along the two."""
    end = a.a + a.t * a.long
    mitre = (a.n + b.n) / (1 + a.n @ b.n)
    deep = min(deep, 0.7 * la, 0.7 * lb)
    p = [end - a.t * la + a.n * out, end + mitre * out, end + b.t * lb + b.n * out,
         end + b.t * lb - b.n * deep, end - mitre * deep, end - a.t * la - a.n * deep]
    return block(p, z0, z1, edge)


def moulding(plan, profile, long=2.4, joint=0.01, without=()):
    """A moulded course round a plan, in stones of about `long` metres with mitred corners.
    profile: closed outline of (outward, z). without: numbers of the sides that have none."""
    prof = K.ccw(profile)
    mitred = [np.column_stack([K.offset(plan, o), np.full(len(plan), z)]) for o, z in prof]
    way = []                                                    # rings once round the plan, None where a stone ends
    for i, s in enumerate(sides(plan)):
        way.append(np.array([q[i] for q in mitred]))
        if i in without:
            way.append(None)
        elif s.long > long:
            c = min(0.5 * long, 0.3 * s.long)
            for u in np.linspace(c, s.long - c, max(1, int(round((s.long - 2 * c) / long))) + 1):
                here = lambda u: np.array([s.at(u, o, z) for o, z in prof])
                way += [here(u - joint), None, here(u + joint)]
    k = next(i for i, r in enumerate(way) if r is None) + 1
    out, run = [], []
    for r in way[k:] + way[:k]:
        if r is not None:
            run.append(r)
            continue
        if len(run) > 1:
            out.append(outward(loft(run)))
        run = []
    return out


# ------------------------------------------------------------------------------------------------ broken things
def ragged(corners, torn, rng, step=0.7, rough=0.35):
    """The outline of a slab. torn: for every side (corner i to i+1) whether it is broken. Returns points and which of them are."""
    pts, broken = [], []
    n = len(corners)
    for i in range(n):
        a, b = np.array(corners[i], float), np.array(corners[(i + 1) % n], float)
        pts.append(a)
        broken.append(torn[i] and torn[i - 1])
        if not torn[i]:
            continue
        L = np.hypot(*(b - a))
        k = max(2, int(L / step))
        t, out = (b - a) / L, np.array([(b - a)[1], -(b - a)[0]]) / L
        # Concrete breaks along straight lines from one weak spot to the next, and crumbles a little on them.
        knots = np.cumsum(np.r_[0, rng.uniform(1.6, 4.5, k + 2)])
        big = np.interp(np.arange(k + 1), knots, rng.uniform(-1, 1, len(knots)))
        for j in range(1, k):
            p = a + (b - a) * (j + rng.uniform(-0.3, 0.3)) / k
            pts.append(p + out * (big[j] + rng.uniform(-0.18, 0.18)) * rough)
            broken.append(True)
    return np.array(pts), np.array(broken)


def broken_slab(corners, torn, t, rng, step=0.7, rough=0.35):
    """A slab whose top is z = 0, broken off on the sides that `torn` names. Returns the shell and the outline of its top."""
    p, broken = ragged(corners, torn, rng, step, rough)
    rings = []
    for z in (0.0, -0.45 * t, -t):
        slip = rng.normal(0, 0.28 * min(t, 0.5), p.shape) * broken[:, None] if z else 0.0
        rings.append(np.column_stack([p + slip, np.full(len(p), z)]))
    return outward(loft(rings)), p


def bars(corners, torn, t, rng, every=0.45, long=(0.4, 1.7), r=0.035, inside=1.2):
    """The steel in a broken slab: it sticks out of the torn sides and is bent every way."""
    out = []
    n = len(corners)
    for i in range(n):
        if not torn[i]:
            continue
        a, b = np.array(corners[i], float), np.array(corners[(i + 1) % n], float)
        L = np.hypot(*(b - a))
        way = np.array([(b - a)[1], -(b - a)[0], 0]) / L
        side = np.array([*(b - a) / L, 0])
        for u in np.arange(0.3, L - 0.2, every):
            if rng.random() < 0.25:
                continue
            p = np.array([*(a + (b - a) * (u + rng.uniform(-0.1, 0.1)) / L), -t * rng.choice([0.3, 0.7])]) - way * inside
            s = rng.uniform(*long) + inside
            up, over = rng.normal(-0.15, 0.55), rng.normal(0, 0.35)
            q = [p, p + way * inside * 0.9] + [p + way * (inside + (s - inside) * f) + (np.array([0, 0, up]) + side * over) * (s - inside) * f * f for f in (0.5, 1.0)]
            out.append(tube(q, r, 4))
    return joined(out) if out else None


def girder(path, w, h, roll=0.0, t=None, torn=(0.0, 0.0), rng=None, box_=False):
    """A steel beam bent along a path. roll: radians about the path, one for all points or one each. torn: how ragged the two ends are."""
    p = np.asarray(path, float)
    k = len(p)
    t = t or max(0.03, 0.06 * h)
    w2, h2, i = w / 2, h / 2, max(0.02, 0.04 * h)
    sec = np.array([(-w2, -h2), (w2, -h2), (w2, h2), (-w2, h2)] if box_ else
                   [(-w2, -h2), (w2, -h2), (w2, -h2 + t), (i, -h2 + t), (i, h2 - t), (w2, h2 - t), (w2, h2), (-w2, h2), (-w2, h2 - t), (-i, h2 - t), (-i, -h2 + t), (-w2, -h2 + t)])
    way = unit(np.gradient(p, axis=0)) if k > 2 else np.repeat(unit(p[1:] - p[:1]), 2, 0)
    roll = np.broadcast_to(np.asarray(roll, float), (k,))
    up = np.array([0, 0, 1.0]) if abs(way[0][2]) < 0.9 else np.array([1.0, 0, 0])
    x = unit(np.cross(way[0], up))
    rings = []
    for j in range(k):
        x = unit(x - way[j] * (x @ way[j]))
        y = np.cross(x, way[j])
        c, s = math.cos(roll[j]), math.sin(roll[j])
        ring = p[j] + sec[:, :1] * (c * x + s * y) + sec[:, 1:] * (c * y - s * x)
        for end, sign, much in ((0, 1, torn[0]), (k - 1, -1, torn[1])):
            if j == end and much:
                ring = ring + way[j] * sign * rng.uniform(0, much, (len(sec), 1))
        rings.append(ring)
    return outward(loft(rings, uv=True))


# ------------------------------------------------------------------------------------------------ parts of finished models
class Piece:
    """Triangles of a finished model: v, t, uv per corner, a slot per triangle, and which closed shell each belongs to."""

    def __init__(self, v, t, uv, slot, shell):
        self.v, self.t, self.uv, self.slot, self.shell = v, t, uv, slot, shell

    def copy(self):
        return Piece(self.v.copy(), self.t, self.uv, self.slot, self.shell)

    def put(self, R=None, at=(0, 0, 0)):
        v = self.v if R is None else self.v @ np.asarray(R).T
        return Piece(v + np.asarray(at, float), self.t, self.uv, self.slot, self.shell)

    def boxes(self):
        """Low and high corner of every shell."""
        n = self.shell.max() + 1
        lo, hi = np.full((n, 3), 1e9), np.full((n, 3), -1e9)
        for k in range(3):
            np.minimum.at(lo, self.shell, self.v[self.t[:, k]])
            np.maximum.at(hi, self.shell, self.v[self.t[:, k]])
        return lo, hi

    def only(self, shells):
        """The shells for which the mask is set."""
        m = np.asarray(shells)[self.shell]
        t = self.t[m]
        used, t = np.unique(t, return_inverse=True)
        _, s = np.unique(self.shell[m], return_inverse=True)
        return Piece(self.v[used], t.reshape(-1, 3), self.uv[m], self.slot[m], s)

    def recolour(self, slots):
        self.slot = np.array([slots.get(s, s) for s in self.slot], object)
        return self

    def add(self, m, angle=38):
        if not len(self.t):
            return
        names = {s: m.slot(s) for s in sorted(set(self.slot))}
        m.V.append(self.v)
        m.F += (self.t + m.n).tolist()
        m.UV += list(self.uv)
        m.M += [names[s] for s in self.slot]
        m.A += [angle] * len(self.t)
        m.S += (self.shell + m.shells).tolist()
        m.n += len(self.v)
        m.shells += int(self.shell.max()) + 1


def finished(path, done={}):
    """A model as it was exported."""
    if path not in done:
        before, units = set(bpy.data.objects), bpy.context.scene.unit_settings
        keep, units.scale_length = units.scale_length, 1.0      # metres, whatever the scene is set to for the export
        bpy.ops.import_scene.fbx(filepath=path)
        units.scale_length = keep
        ob = (set(bpy.data.objects) - before).pop()
        me = ob.data
        v = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", v)
        M = np.array(ob.matrix_world)
        v = (v.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]).astype(float)
        t = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get("vertex_index", t)
        uv = np.empty(len(me.loops) * 2, np.float32)
        me.uv_layers[0].uv.foreach_get("vector", uv)
        i = np.empty(len(me.polygons), np.int32)
        me.polygons.foreach_get("material_index", i)
        names = np.array([re.sub(r"\.\d+$", "", s.name) for s in me.materials], object)
        t = t.reshape(-1, 3).astype(np.int64)
        root = np.arange(len(v))                                # shells: every vertex takes the lowest number it is joined to
        while True:
            low = root.copy()
            for a, b in ((0, 1), (1, 2), (2, 0)):
                np.minimum.at(low, t[:, a], root[t[:, b]])
                np.minimum.at(low, t[:, b], root[t[:, a]])
            low = low[low]
            if (low == root).all():
                break
            root = low
        _, shell = np.unique(root[t[:, 0]], return_inverse=True)
        done[path] = Piece(v, t, uv.reshape(-1, 3, 2), names[i], shell)
        bpy.data.objects.remove(ob)
    return done[path].copy()
