"""Small kit for make_city_edges.py: walls of dressed stone, parts of finished models, and wreckage.

Shells and Models come from city_props_kit.py: closed surfaces in metres, texture coordinates in metres.
  Side        one straight side of a stone building: u runs to the right seen from outside, d points out of it, z up.
  lay         cuts a wall into stones whose joints fall on those painted in the limestone texture.
  dressed, rugged, stone, block, moulding   the stones themselves; painted and single fit the texture to them.
  Piece, finished    a model that already exists, as arrays to cut, bend and lay down.
  broken_slab, bars, girder   floors and steel after a fall.
  Mound, rock .. bar, strewn   a heap of rubble and what lies on it.
"""
import math
import re

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

import city_towers_kit as K
from city_props_kit import Shell, box, loft, newell, noise3, signed_volume, tube, unit  # noqa: E402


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
    """Texture for stones from `lay`: the joints in the picture, 0.75 m apart, land on the real ones. The metre on top is Unreal's:
    its importer turns v into 1 - v and the material divides that by the size of the picture, so all lies one metre off from where Blender shows it."""
    k = 0.75 / high
    return s.shift_uv(-shift, -start).scale_uv(k, k).shift_uv(0, 1)


def single(s):
    """Texture for one stone: each of its sides lies within one block of the picture, 1.5 x 0.75 m, so that no painted joint runs across it.
    The block is the one that `painted` would show about there. A very long side keeps the upright joints."""
    way, uv = [], []
    for f in s.f:
        p = s.v[list(f)]
        n = newell(p[None])[0]
        a = int(np.argmax(np.abs(n) * (1, 1, 1.001)))
        k = 1 if n[a] > 0 else -1
        way.append((a, k))
        uv.append(np.stack([(k * p[:, 1], -k * p[:, 0], k * p[:, 0])[a], p[:, 1] if a == 2 else p[:, 2]], 1))
    side, edges = list(range(len(s.f))), {}

    def root(i):
        while side[i] != i:
            i = side[i]
        return i
    for i, f in enumerate(s.f):                                 # faces that touch and look the same way are one side
        for e in zip(f, f[1:] + f[:1]):
            j = edges.pop(e[::-1], None)
            if j is None:
                edges[e] = i
            elif way[i] == way[j]:
                side[root(i)] = root(j)
    side = np.array([root(i) for i in range(len(side))])
    for k in np.unique(side):
        ids = np.nonzero(side == k)[0]
        p = np.concatenate([uv[i] for i in ids])
        mid, (w, h) = (p.min(0) + p.max(0)) / 2, np.ptp(p, axis=0)
        fv = min(1.0, 0.67 / h)
        fu = min(1.6 * fv, 1.42 / w) if w < 3 else fv
        row = math.floor(mid[1])
        half = 0.75 * (row % 2 == 0)
        middle = (1.5 * math.floor((0.75 * mid[0] - half) / 1.5) + half + 0.75, 0.75 * row + 1.375)
        for i in ids:
            uv[i] = (uv[i] - mid) * (fu, fv) + middle
    return Shell(s.v, s.f, uv)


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
    return single(outward(loft([ring(p, d0), ring(p, d1 - edge), ring(q, d1)])))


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
    return single(block(p, z0, z1, edge))


def moulding(plan, profile, long=2.4, joint=0.01, without=()):
    """A moulded course round a plan, in stones of about `long` metres with mitred corners.
    profile: closed outline of (outward, z). without: numbers of the sides that have none."""
    prof = K.ccw(profile)
    mitred = [np.column_stack([K.offset(plan, o), np.full(len(plan), z)]) for o, z in prof]
    way = []                                                    # rings once round the plan, None where a stone ends
    a, b = plan - np.roll(plan, 1, 0), np.roll(plan, -1, 0) - plan
    inner, reach = a[:, 0] * b[:, 1] < a[:, 1] * b[:, 0], max(o for o, _ in prof)            # where the course of the next side is in the way
    for i, s in enumerate(sides(plan)):
        way.append(np.array([q[i] for q in mitred]))
        if i in without:
            way.append(None)
        elif s.long > long:
            c, d = (max(min(0.5 * long, 0.3 * s.long), reach + 0.3 if inner[k] else 0) for k in (i, (i + 1) % len(plan)))
            for u in np.linspace(c, s.long - d, max(1, int(round((s.long - c - d) / long))) + 1):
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
        out = np.array([(b - a)[1], -(b - a)[0]]) / L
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
            if j == end and much:                               # never so far that it runs into the next ring
                ring = ring + way[j] * sign * rng.uniform(0, min(much, 0.7 * np.linalg.norm(p[j + sign] - p[j])), (len(sec), 1))
        rings.append(ring)
    return outward(loft(rings, uv=True))


# ------------------------------------------------------------------------------------------------ parts of finished models
class Piece:
    """Triangles of a finished model: v, t, uv per corner, a slot per triangle, and which closed shell each belongs to."""

    def __init__(self, v, t, uv, slot, shell=None):
        self.v, self.t, self.uv, self.slot = v, t, uv, slot
        self.shell = _shells(len(v), t) if shell is None else shell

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

    def volumes(self):
        """Of every shell. A room in a house is a shell turned inside out: less than nothing."""
        p = self.v[self.t] - self.v.mean(0)
        return np.bincount(self.shell, np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])) / 6)

    def only(self, shells):
        """The shells for which the mask is set."""
        m = np.asarray(shells)[self.shell]
        used, t = np.unique(self.t[m], return_inverse=True)
        _, s = np.unique(self.shell[m], return_inverse=True)
        return Piece(self.v[used], t.reshape(-1, 3), self.uv[m], self.slot[m], s)

    def recolour(self, slots):
        self.slot = np.array([slots.get(s, s) for s in self.slot], object)
        return self

    def mesh(self):
        me = bpy.data.meshes.new("piece")
        me.from_pydata(self.v.tolist(), [], self.t.tolist())
        names = sorted(set(self.slot))
        for n in names:
            me.materials.append(K.material(n))
        me.polygons.foreach_set("material_index", np.array([names.index(q) for q in self.slot], np.int32))
        me.uv_layers.new(name="UVMap").uv.foreach_set("vector", self.uv.astype(np.float32).ravel())
        return me

    def within(self, cutter, slot="Inside", inside=True, whole=2.2):
        """What lies inside a closed shell, or outside of it. Large parts are cut and show `slot` where they broke;
        of the small ones, up to `whole` metres, each stays or goes as it is."""
        c = outward(cutter)
        tree = BVHTree.FromPolygons(c.v.tolist(), c.f)

        def there(p):
            at, n, _, _ = tree.find_nearest(p)
            return (Vector(p) - at).dot(n) < 0
        lo, hi = self.boxes()
        far = (hi < c.v.min(0)).any(1) | (lo > c.v.max(0)).any(1)
        keep = far.copy() if not inside else np.zeros(len(lo), bool)
        small = ~far & ((hi - lo).max(1) < whole)
        keep[small] = [there(p) == inside for p in ((lo + hi) / 2)[small]]
        out = [self.only(keep)] if keep.any() else []
        knife = solid(c, slot)
        size, each = self.volumes(), np.arange(len(lo))
        home = each.copy()                                      # a room is cut together with the house round it, or the break would not show it
        for i in np.nonzero(~far & ~small & (size < 0))[0]:
            house = np.nonzero((size > -size[i]) & (lo <= lo[i]).all(1) & (hi >= hi[i]).all(1))[0]
            if len(house):
                home[i] = house[size[house].argmin()]
        for i in np.nonzero(~far & ~small & (home == each))[0]:
            me = K.boolean(self.only(home == i).mesh(), knife.mesh(), "INTERSECT" if inside else "DIFFERENCE", may_be_empty=True)
            if me is not None:
                me = K.triangulate(me)
                out.append(piece_of(me))
                bpy.data.meshes.remove(me)
        return together(out)

    def held(self, by=None, reach=0.05):
        """Shells that touch, directly or through others, one of those given by the mask; without it, the largest one."""
        n = int(self.shell.max()) + 1
        link = np.arange(n)

        def root(i):
            while link[i] != i:
                link[i] = link[link[i]]
                i = link[i]
            return i
        tree = BVHTree.FromPolygons(self.v.tolist(), self.t.tolist())
        for a, b in {(min(i, j), max(i, j)) for i, j in ((self.shell[i], self.shell[j]) for i, j in tree.overlap(tree)) if i != j}:
            link[root(a)] = root(b)
        owner = np.zeros(len(self.v), int)
        owner[self.t.ravel()] = np.repeat(self.shell, 3)
        p = self.v[self.t]
        big = np.bincount(self.shell, np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1)).argmax()
        alone = {i for i in range(n) if root(i) != root(big)}
        for k in np.nonzero(np.isin(owner, list(alone)))[0]:     # resting on something without cutting into it
            for _, _, i, _ in tree.find_nearest_range(self.v[k].tolist(), reach):
                link[root(owner[k])] = root(self.shell[i])
        roots = np.array([root(i) for i in range(n)])
        return np.isin(roots, roots[by] if by is not None else roots[[big]])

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


def _shells(n, t):
    """A number for each triangle: which connected part it belongs to."""
    root = np.arange(n)                                         # every vertex takes the lowest number it is joined to
    while True:
        low = root.copy()
        for a, b in ((0, 1), (1, 2), (2, 0)):
            np.minimum.at(low, t[:, a], root[t[:, b]])
            np.minimum.at(low, t[:, b], root[t[:, a]])
        low = low[low]
        if (low == root).all():
            return np.unique(root[t[:, 0]], return_inverse=True)[1]
        root = low


def _corners_of(s):
    """Triangles of a shell and the texture of their corners."""
    s = s.copy().bake()
    t, uv = [], []
    for f, u in zip(s.f, s.uv):
        for k in range(1, len(f) - 1):
            t.append((f[0], f[k], f[k + 1]))
            uv.append((u[0], u[k], u[k + 1]))
    return np.array(t), np.array(uv)


def solid(s, slot):
    """A shell as a piece of one material."""
    t, uv = _corners_of(s)
    return Piece(s.v, t, uv, np.array([slot] * len(t), object))


def gathered(m):
    """All that was added to a Model, as a piece."""
    fan = [(i, k) for i, f in enumerate(m.F) for k in range(1, len(f) - 1)]
    pick = lambda rows: np.array([(rows[i][0], rows[i][k], rows[i][k + 1]) for i, k in fan])
    return Piece(np.vstack(m.V), pick(m.F), pick(m.UV), np.array([m.slots[m.M[i]] for i, _ in fan], object))


def together(pieces):
    v, t, shell, n, k = [], [], [], 0, 0
    for p in pieces:
        v.append(p.v)
        t.append(p.t + n)
        shell.append(p.shell + k)
        n, k = n + len(p.v), k + int(p.shell.max()) + 1
    return Piece(np.vstack(v), np.vstack(t), np.concatenate([p.uv for p in pieces]), np.concatenate([p.slot for p in pieces]), np.concatenate(shell))


def piece_of(me, M=np.eye(4)):
    """A mesh of triangles as arrays."""
    v = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", v)
    t = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", t)
    uv = np.empty(len(me.loops) * 2, np.float32)
    me.uv_layers[0].uv.foreach_get("vector", uv)
    i = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", i)
    names = np.array([re.sub(r"\.\d+$", "", s.name) for s in me.materials], object)
    return Piece((v.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]).astype(float), t.reshape(-1, 3).astype(np.int64), uv.reshape(-1, 3, 2), names[i])


def finished(path, done={}):
    """A model as it was exported, in metres."""
    if path not in done:
        before, units = set(bpy.data.objects), bpy.context.scene.unit_settings
        keep, units.scale_length = units.scale_length, 1.0      # whatever the scene is set to for the export
        bpy.ops.import_scene.fbx(filepath=path)
        units.scale_length = keep
        ob = (set(bpy.data.objects) - before).pop()
        done[path] = piece_of(ob.data, np.array(ob.matrix_world))
        bpy.data.objects.remove(ob)
    return done[path].copy()


def ragged_box(lo, hi, seed, amp=0.8, step=0.7):
    """A closed block with rough sides, to break pieces out of buildings."""
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    n = np.maximum(2, np.ceil((hi - lo) / step).astype(int))
    ids, v, f = {}, [], []

    def at(i, j, k):
        if (i, j, k) not in ids:
            ids[i, j, k] = len(v)
            v.append(lo + (hi - lo) * np.array([i, j, k]) / n)
        return ids[i, j, k]
    for a in range(3):
        b, c = (a + 1) % 3, (a + 2) % 3
        for end in (0, n[a]):
            for p in range(n[b]):
                for q in range(n[c]):
                    ring = []
                    for dp, dq in ((0, 0), (1, 0), (1, 1), (0, 1)):
                        w = [0, 0, 0]
                        w[a], w[b], w[c] = end, p + dp, q + dq
                        ring.append(at(*w))
                    ring = ring if end else ring[::-1]
                    f += [(ring[0], ring[1], ring[2]), (ring[0], ring[2], ring[3])]
    v = np.array(v)
    return Shell(v + amp * (0.75 * noise3(v, 0.22, seed) + 0.30 * noise3(v, 0.8, seed + 9)), f)


def ragged_ball(c, r, seed, amp=0.9, step=0.8):
    """A round hole with rough sides, to bite out of a piece. r: one radius or three."""
    c, r = np.array(c, float), np.broadcast_to(np.asarray(r, float), 3)
    s = ragged_box(c - r, c + r, seed, 0.0, step)
    d = (s.v - c) / r
    v = c + d * (np.abs(d).max(1) / np.maximum(np.linalg.norm(d, axis=1), 1e-6))[:, None] * r
    return Shell(v + amp * (0.7 * noise3(v, 0.3, seed) + 0.35 * noise3(v, 0.95, seed + 4)), s.f)


def scored(p, **at):
    """The same piece with new edges where planes across the axes run through it, as in x=(-1, 0, 1). Only then a large plate can be dented."""
    bm, me = bmesh.new(), p.mesh()
    bm.from_mesh(me)
    for axis, places in at.items():
        n = np.eye(3)["xyz".index(axis)]
        for q in places:
            bmesh.ops.bisect_plane(bm, geom=[*bm.verts, *bm.edges, *bm.faces], plane_co=n * q, plane_no=n)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    bm.to_mesh(me)
    bm.free()
    out = piece_of(me)
    bpy.data.meshes.remove(me)
    return out


def crushed(p, rng, flat=0.6, belt=0.75, dents=0.10):
    """A car that something fell on: the roof is pressed down to the belt line, and nothing on it is straight any more."""
    lo, hi = p.boxes()
    stiff = ((hi - lo).max(1) > 1.8) & (np.bincount(p.shell) < 200)                          # long parts of few triangles could not bend
    if stiff.any():
        p = together([p.only(~stiff), scored(p.only(stiff), x=np.arange(lo[:, 0].min() + 0.5, hi[:, 0].max(), 1.1), y=(0,), z=np.arange(0.6, hi[:, 2].max(), 0.9))])
    v = p.v.copy()
    lo, hi = v.min(0), v.max(0)
    over = np.clip(v[:, 2] - belt, 0, None)
    x = (v[:, 0] - rng.uniform(-0.3, 0.3) * hi[0]) / (0.45 * (hi[0] - lo[0]))
    press = flat * np.exp(-x ** 2)
    v[:, 2] -= over * press + 0.22 * press * np.clip(v[:, 2] - 0.45, 0, None)
    v[:, 1] *= 1 + 0.10 * press * (v[:, 2] > 0.5)
    v += dents * noise3(v, 1.1, rng.uniform(0, 90)) + 0.4 * dents * noise3(v, 2.7, rng.uniform(0, 90))
    return Piece(v, p.t, p.uv, p.slot, p.shell)


# ------------------------------------------------------------------------------------------------ mounds
class Mound:
    """A heap of rubble as a field of heights over x0..x1, y0..y1. height: function (x, y) -> z."""

    def __init__(self, height, x0, x1, y0, y1, step=0.55, floor=-0.6):
        self.x, self.y = np.linspace(x0, x1, int((x1 - x0) / step) + 1), np.linspace(y0, y1, int((y1 - y0) / step) + 1)
        X, Y = np.meshgrid(self.x, self.y, indexing="ij")
        self.z = np.maximum(height(X, Y), floor + 0.05)
        self.floor = floor

    def at(self, x, y):
        i = np.clip((np.asarray(x) - self.x[0]) / (self.x[1] - self.x[0]), 0, len(self.x) - 1.001)
        j = np.clip((np.asarray(y) - self.y[0]) / (self.y[1] - self.y[0]), 0, len(self.y) - 1.001)
        a, b = i.astype(int), j.astype(int)
        s, t = i - a, j - b
        return (self.z[a, b] * (1 - s) + self.z[a + 1, b] * s) * (1 - t) + (self.z[a, b + 1] * (1 - s) + self.z[a + 1, b + 1] * s) * t

    def normal(self, x, y, d=0.8):
        return unit(np.stack([self.at(np.asarray(x) - d, y) - self.at(np.asarray(x) + d, y), self.at(x, np.asarray(y) - d) - self.at(x, np.asarray(y) + d), np.full(np.shape(x), 2 * d)], -1))

    def piece(self, slot="Rubble"):
        n, m = self.z.shape
        X, Y = np.meshgrid(self.x, self.y, indexing="ij")
        top = np.stack([X, Y, self.z], -1).reshape(-1, 3)
        low = top * (1, 1, 0) + (0, 0, self.floor)
        i, j = (q.ravel() for q in np.meshgrid(np.arange(n - 1), np.arange(m - 1), indexing="ij"))
        a, b, c, d = i * m + j, (i + 1) * m + j, (i + 1) * m + j + 1, i * m + j + 1
        flip = np.abs(self.z.ravel()[a] - self.z.ravel()[c]) > np.abs(self.z.ravel()[b] - self.z.ravel()[d])
        t = np.concatenate([np.where(flip[:, None], np.stack([a, b, d], 1), np.stack([a, b, c], 1)), np.where(flip[:, None], np.stack([b, c, d], 1), np.stack([a, c, d], 1))])
        rim = np.concatenate([np.arange(n - 1) * m, (n - 1) * m + np.arange(m - 1), (np.arange(n - 1, 0, -1)) * m + m - 1, np.arange(m - 1, 0, -1)])
        k = n * m
        nxt = np.roll(rim, -1)
        ring = np.arange(k, k + len(rim))
        ring2 = np.roll(ring, -1)
        mid = k + len(rim)
        v = np.vstack([top, low[rim], [[self.x.mean(), self.y.mean(), self.floor]]])
        t = np.concatenate([t, np.stack([rim, ring, ring2], 1), np.stack([rim, ring2, nxt], 1), np.stack([ring, np.full(len(rim), mid), ring2], 1)])
        p = v[t]
        nrm = np.abs(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]))
        flat = nrm[:, 2] > 0.5 * np.maximum(nrm[:, 0], nrm[:, 1])
        side = np.where((nrm[:, 0] > nrm[:, 1])[:, None, None], p[..., [1, 2]], p[..., [0, 2]])
        return Piece(v, t, np.where(flat[:, None, None], p[..., :2], side), np.array([slot] * len(t), object), np.zeros(len(t), int))


# ------------------------------------------------------------------------------------------------ rubble
# What lies on a mound, each made once in a few forms and then strewn. The longest side of a form is about 1.
CORE = {"Concrete": "Inside", "Concrete__8E8F8D": "Inside"}     # what a material shows where it broke, if not itself


def chipped(size, rng, slot, breaks=5, rough=True):
    """A lump of a wall or a floor: two flat faces, and all round and over the corners it is broken."""
    half = np.array(size, float) / 2
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2.0)
    bmesh.ops.scale(bm, vec=half, verts=bm.verts)
    bm.normal_update()
    broken = {f for f in bm.faces if abs(f.normal.z) < 0.5}
    for f in broken:
        f.material_index = 1
    for k in range(breaks):
        a = 2 * math.pi * (k + rng.uniform(-0.35, 0.35)) / breaks
        n = unit(np.array([math.cos(a), math.sin(a), rng.normal(0, 0.55)]))
        cut = bmesh.ops.bisect_plane(bm, geom=[*bm.verts, *bm.edges, *bm.faces], plane_co=n * (np.abs(n) @ half) * rng.uniform(0.5, 0.82), plane_no=n, clear_outer=True)
        for f in bmesh.ops.contextual_create(bm, geom=[e for e in cut["geom_cut"] if isinstance(e, bmesh.types.BMEdge)])["faces"]:
            f.material_index = 1
    for f in [f for f in bm.faces if rough and f.material_index and f.calc_area() > 0.03]:
        bmesh.ops.poke(bm, faces=[f], offset=rng.uniform(-0.05, 0.035), center_mode="MEAN")
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.verts.index_update()
    s = outward(Shell(np.array([v.co[:] for v in bm.verts]), [[v.index for v in f.verts] for f in bm.faces]))
    p = solid(s, slot)
    p.slot = np.repeat(np.array([CORE.get(slot, slot) if f.material_index else slot for f in bm.faces], object), [len(f) - 2 for f in s.f])
    bm.free()
    return p


def rock(rng, slot):
    return chipped((1, rng.uniform(0.65, 0.95), rng.uniform(0.38, 0.65)), rng, slot)


def lump(rng, slot):
    """As a rock, with half the triangles."""
    return chipped((1, rng.uniform(0.65, 0.95), rng.uniform(0.38, 0.65)), rng, slot, 4, False)


def plate(rng, slot):
    return chipped((1, rng.uniform(0.6, 0.95), rng.uniform(0.10, 0.2)), rng, slot, 5, False)


def shard(rng, slot):
    """A splinter of a pane."""
    return chipped((1, rng.uniform(0.5, 0.9), 0.02), rng, slot, 3, False)


def pebble(rng, slot):
    """A small stone in twelve triangles."""
    s = box((1, rng.uniform(0.6, 0.95), rng.uniform(0.45, 0.8)))
    v = s.v * rng.uniform(0.55, 1.0, (8, 3))
    return solid(Shell(v, s.f), slot)


def brick(rng, slot):
    """One brick. Each side shows one of those in the picture, whose courses are 1/15 m high and hold 19 bricks in 4 m."""
    s = box((1, 0.47, 0.33)).bake()
    uv = [(u / np.ptp(u, axis=0) - (u / np.ptp(u, axis=0)).mean(0)) * (0.19, 0.055) + (2 / 19, 1 - 1 / 30) for u in s.uv]
    return solid(Shell(s.v * rng.uniform(0.9, 1.0, (8, 3)), s.f, uv), slot)


def board(rng, slot):
    """A plank or a joist, splintered at both ends. The grain runs along it."""
    w, h = rng.uniform(0.05, 0.09), rng.uniform(0.02, 0.05)
    y = np.array([-0.5, -0.15, 0.2, 0.5]) * w
    ring = np.concatenate([np.stack([0 * y, y, 0 * y - h / 2], 1), np.stack([0 * y, y, 0 * y + h / 2], 1)[::-1]])
    bend = rng.uniform(-0.02, 0.02)
    ends = [np.tile(rng.uniform(0, 0.12, 4), 2) for _ in range(2)]
    ends = [np.concatenate([e[:4], e[3::-1]]) for e in ends]
    rings = [ring + np.stack([-0.5 + ends[0], 0 * ends[0], 0 * ends[0]], 1), ring + (0, bend, bend), ring + np.stack([0.5 - ends[1], 0 * ends[1], 0 * ends[1]], 1)]
    return solid(outward(loft(rings)).bake(along=True), slot)


def sheet(rng, slot):
    """A torn piece of sheet metal, folded once and twisted."""
    w, t = rng.uniform(0.4, 0.75), 0.012
    fold, twist, at = rng.uniform(-0.9, 0.9), rng.uniform(-0.5, 0.5), rng.uniform(-0.2, 0.2)
    rings = []
    for x in (-0.5, at - 0.03, at + 0.03, 0.5):
        y = np.array([-0.5, 0.0, 0.5]) * w * rng.uniform(0.8, 1.05)
        q = x + (rng.uniform(-0.12, 0.12, 3) if abs(x) == 0.5 else 0.0)
        top = np.stack([q * np.ones(3), y, fold * (np.clip(q - at, 0, 1) - max(0, -at)) + twist * q * y + rng.normal(0, 0.012, 3)], 1)
        rings.append(np.concatenate([top - (0, 0, t), top[::-1]]))
    return solid(outward(loft(rings)), slot)


def bar(rng, slot):
    """A bent reinforcing bar."""
    t = np.linspace(-0.5, 0.5, 5)
    return solid(outward(tube(np.stack([t, rng.uniform(-0.35, 0.35) * t * t + rng.normal(0, 0.02, 5), rng.uniform(-0.25, 0.25) * t * t + rng.normal(0, 0.015, 5)], 1), 0.009, 4)), slot)


def strewn(p, at, R, size, rng):
    """One form many times. at: one row each; R: a matrix each; size: a number each."""
    n, k = len(at), len(p.v)
    v = np.einsum("nij,kj->nki", R, p.v) * size[:, None, None] + at[:, None]
    t = p.t[None] + k * np.arange(n)[:, None, None]
    if p.slot[0].startswith("Brick") and k == 8:                # from brick to brick, two courses up or down
        uv = p.uv[None] + (rng.integers(0, 19, (n, 2)) * (4 / 19, 2 / 15))[:, None, None]
    else:
        uv = p.uv[None] * size[:, None, None, None] + rng.uniform(0, 8, (n, 1, 1, 2))
    return Piece(v.reshape(-1, 3), t.reshape(-1, 3), uv.reshape(-1, 3, 2), np.tile(p.slot, n), np.repeat(np.arange(n), len(p.t)))


def seen_from_above(m):
    """A function (x, y, z) -> height of the first thing below z that was added to a Model so far; -99 where there is none, or only one seen from inside."""
    tree, down = BVHTree.FromPolygons(np.vstack(m.V).tolist(), m.F), Vector((0, 0, -1))

    def top(x, y, z=99.0):
        hits = [tree.ray_cast(Vector(p), down) for p in zip(x, y, np.broadcast_to(z, np.shape(x)))]
        return np.array([at.z if at is not None and n.z > 0 else -99.0 for at, n, _, _ in hits])
    return top


def turned(n, rng, lean=35.0):
    """n rotation matrices: any heading, tipped by up to about `lean` degrees."""
    a, t, d = rng.uniform(0, 2 * math.pi, n), np.radians(rng.normal(0, lean / 2, n)), rng.uniform(0, 2 * math.pi, n)
    axis = np.stack([np.cos(d), np.sin(d), np.zeros(n)], 1)
    c, s = np.cos(t)[:, None, None], np.sin(t)[:, None, None]
    X = np.zeros((n, 3, 3))
    X[:, 0, 2], X[:, 1, 2], X[:, 2, 0], X[:, 2, 1] = axis[:, 1], -axis[:, 0], -axis[:, 1], axis[:, 0]
    tip = np.eye(3)[None] * c + s * X + (1 - c) * axis[:, :, None] * axis[:, None, :]
    Z = np.zeros((n, 3, 3))
    Z[:, 0, 0], Z[:, 0, 1], Z[:, 1, 0], Z[:, 1, 1], Z[:, 2, 2] = np.cos(a), -np.sin(a), np.sin(a), np.cos(a), 1
    return tip @ Z


def onto(normals):
    """Matrices that lean z over to the given directions."""
    n = np.asarray(normals, float)
    x = unit(np.cross(np.array([0, 1.0, 0]), n))
    return np.stack([x, np.cross(n, x), n], -1)
