"""Builds the Golem: a 50 m giant of rock and packed clay, entirely from code.

Run:  blender -b --factory-startup -P make_golem.py [-- --draft]

Writes Art/Generated/SK_Golem.fbx and T_Golem_{Color,Normal,ORM}.png.

How it works
  1. The body is described as a few simple convex volumes (chest, thigh, ...), in metres.
  2. Each volume is split into fitted boulders (power diagram). A boulder is an intersection of planes: joints with its
     neighbours, rough faces that follow the body, and small cuts that chip its edges. Head, fists and feet are laid by hand.
  3. A boulder's surface is found by shooting rays from its centre, so the same function gives a very dense mesh (strata,
     cracks, flakes) for baking and a light one for the game.
  4. A clay core fills everything behind the boulders. It is the only part with blended skin weights.
  5. Textures are baked with the boulders moved apart, so that neighbours never leak into each other.
"""
import math
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import bmesh
import bpy
import numpy as np
import openvdb

T0 = time.time()
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "..", "Art", "Generated"))
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
DRAFT = "--draft" in ARGS
if "--out" in ARGS:
    OUT = ARGS[ARGS.index("--out") + 1]
os.makedirs(OUT, exist_ok=True)

TEX = 2048 if DRAFT else 4096
HI_DENSITY = 60 if DRAFT else 150      # dense mesh, vertices per square metre
ROCK_TRIS = 124000
RUBBLE_TRIS = 44000
CLAY_TRIS = 34000
POOL = ThreadPoolExecutor(max_workers=12)


def log(*a):
    print("[golem %6.1fs]" % (time.time() - T0), *a, flush=True)


# ------------------------------------------------------------------------------------------------ skeleton (metres)
def both(name, head, parent, tail, parent_sided=True):
    out = []
    for s, y in (("l", 1), ("r", -1)):
        p = parent + "_" + s if parent_sided else parent
        out.append((name + "_" + s, (head[0], head[1] * y, head[2]), p, (tail[0], tail[1] * y, tail[2])))
    return out


BONES = [
    ("root", (0, 0, 0), None, (0, 0, 6)),
    ("pelvis", (0, 0, 19), "root", (0, 0, 25)),
    ("spine", (0, 0, 25), "pelvis", (0, 0, 32)),
    ("chest", (0, 0, 32), "spine", (3, 0, 42)),
    ("head", (3, 0, 42), "chest", (3, 0, 50)),
]
BONES += both("thigh", (0, 5.5, 18), "pelvis", (1.2, 6.2, 10.5), False)
BONES += both("shin", (1.2, 6.2, 10.5), "thigh", (0, 6.5, 3))
BONES += both("foot", (0, 6.5, 3), "shin", (6, 6.5, 1))
BONES += both("upperarm", (0, 13, 37), "chest", (-1, 17, 25.5), False)
BONES += both("forearm", (-1, 17, 25.5), "upperarm", (2, 17.5, 14))
BONES += both("hand", (2, 17.5, 14), "forearm", (2, 17.5, 10))
PARENT = {b[0]: b[2] for b in BONES}
BONE_NAMES = [b[0] for b in BONES]
JOINT = {b[0]: np.array(b[1], float) for b in BONES}


# ------------------------------------------------------------------------------------------------ noise
_rng = np.random.default_rng(11)
_PERM = np.tile(_rng.permutation(256), 3).astype(np.int32)
_RAND = _rng.random(768).astype(np.float32)
_G = _rng.normal(size=(256, 3))
_G = (_G / np.linalg.norm(_G, axis=1, keepdims=True)).astype(np.float32)


def noise(p, freq=1.0, seed=0.0):
    """Gradient noise, about -1..1."""
    p = np.asarray(p, np.float32) * freq + np.float32(seed * 17.31 + 100.5)
    i = np.floor(p)
    f = p - i
    i = i.astype(np.int32)
    i &= 255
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


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def hash01(i, seed):
    """A random number per integer."""
    return _RAND[_PERM[np.asarray(i).astype(np.int32) & 255] + int(seed * 7) % 256]


def hash3(i, j, k, seed):
    return _RAND[_PERM[_PERM[_PERM[i & 255] + (j & 255)] + (k & 255)] + int(seed * 7) % 256]


def broken(a, cell, seed, width=0.05):
    """Random step height of a jittered block pattern (0..1), and how close we are to a joint (1 on it)."""
    a = a / cell
    a = a + np.stack([0.9 * hash01(np.floor(a[:, 2]), seed + 1), 0.9 * hash01(np.floor(a[:, 2]), seed + 2),
                      np.zeros(len(a), np.float32)], 1)
    i = np.floor(a)
    f = a - i
    i = i.astype(np.int32)
    t = smooth(0.90, 0.99, f)
    out = 0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                w = (t[:, 0] if dx else 1 - t[:, 0]) * (t[:, 1] if dy else 1 - t[:, 1]) * (t[:, 2] if dz else 1 - t[:, 2])
                out = out + w * hash3(i[:, 0] + dx, i[:, 1] + dy, i[:, 2] + dz, seed)
    d = (np.abs(f - 0.955) * cell).min(1)
    return out.astype(np.float32), np.exp(-(d / width) ** 2).astype(np.float32)


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def rot(ax=0, ay=0, az=0):
    """Rotation matrix from degrees about x, then y, then z."""
    ax, ay, az = np.radians([ax, ay, az])
    cx, sx, cy, sy, cz, sz = np.cos(ax), np.sin(ax), np.cos(ay), np.sin(ay), np.cos(az), np.sin(az)
    X = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Y = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Z = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Z @ Y @ X


def fib_dirs(n):
    k = np.arange(n) + 0.5
    z = 1 - 2 * k / n
    a = k * math.pi * (3 - math.sqrt(5))
    r = np.sqrt(1 - z * z)
    return np.stack([r * np.cos(a), r * np.sin(a), z], 1)


# ------------------------------------------------------------------------------------------------ boulders
_CUBES = {}


def cube_sphere(n):
    """Unit directions and outward quads of a cube with n x n cells on every side."""
    if n in _CUBES:
        return _CUBES[n]
    keys, quads, base = [], [], 0
    g = np.arange(n + 1)
    a, b = np.meshgrid(g, g, indexing="ij")
    idx = np.arange((n + 1) ** 2).reshape(n + 1, n + 1)
    q = np.stack([idx[:-1, :-1], idx[1:, :-1], idx[1:, 1:], idx[:-1, 1:]], -1).reshape(-1, 4)
    for axis in range(3):
        for side in (0, n):
            k = np.zeros((n + 1, n + 1, 3), np.int64)
            k[..., axis] = side
            k[..., (axis + 1) % 3] = a
            k[..., (axis + 2) % 3] = b
            keys.append(k.reshape(-1, 3))
            quads.append((q if side else q[:, ::-1]) + base)
            base += (n + 1) ** 2
    keys = np.concatenate(keys)
    code = (keys[:, 0] * (n + 1) + keys[:, 1]) * (n + 1) + keys[:, 2]
    _, first, inv = np.unique(code, return_index=True, return_inverse=True)
    d = np.tan((keys[first] / n * 2 - 1) * math.pi / 4)
    _CUBES[n] = (unit(d).astype(np.float32), inv.reshape(-1)[np.concatenate(quads)].astype(np.int32))
    return _CUBES[n]


class Rock:
    def __init__(self, bone, normals, offsets, centre, seed, kind="boulder", flat_sole=False, detail=1.0, chips=None,
                 hidden=False):
        """Planes: a point p is inside when normals . p < offsets. hidden: covered at rest, slides out when a joint bends."""
        self.hidden = hidden
        self.bone, self.kind, self.seed, self.flat_sole, self.detail = bone, kind, seed, flat_sole, detail
        rng = np.random.default_rng(seed)
        self.rng = rng
        self.chips = {"boulder": 26, "wedge": 12}.get(kind, 5) if chips is None else chips
        N, O = unit(normals), np.asarray(offsets, float)
        c = np.asarray(centre, float).copy()
        # Walk the centre to where it is furthest from every plane.
        step = 0.5
        for _ in range(260):
            d = O - N @ c
            c -= N[np.argmin(d)] * step
            step *= 0.98
        self.c = c
        self.N, self.D = N, O - N @ c
        self.ok = self.D.min() > (0.42 if kind == "boulder" else 0.05)
        if not self.ok:
            return
        if chips is None:                                   # stones with a planned shape keep it
            self.blunt()
        self.chip()
        self.dull()
        self.D = np.maximum(self.D, 0.05)
        dirs = fib_dirs(1500)
        s = dirs @ self.N.T / self.D
        used = np.unique(np.argmax(s, 1))
        self.N, self.D = self.N[used], self.D[used]
        pts = dirs / (dirs @ self.N.T / self.D).max(1)[:, None]
        # Turn the sampling grid to the long and short sides of the stone, and move its centre to the middle.
        _, F = np.linalg.eigh(pts.T @ pts - np.outer(pts.mean(0), pts.mean(0)) * len(pts))
        self.F = F if np.linalg.det(F) > 0 else -F
        local = pts @ self.F
        shift = self.F @ ((local.max(0) + local.min(0)) / 2)
        for part in (1.0, 0.75, 0.5, 0.25):
            D = self.D - self.N @ (shift * part)
            if D.min() > 0.7 * self.D.min():
                self.c, self.D = self.c + shift * part, D
                break
        pts = dirs / (dirs @ self.N.T / self.D).max(1)[:, None]
        local = pts @ self.F
        ahead = 1 / np.maximum((np.vstack([self.F.T, -self.F.T]) @ self.N.T / self.D).max(1), 1e-3)
        self.reach = np.sqrt(np.maximum(np.concatenate([local.max(0), -local.min(0)]), 0.05) * np.maximum(ahead, 0.05)).reshape(2, 3)
        self.ext = np.maximum(np.abs(pts).max(0), 0.12)
        self.size = float(np.exp(np.log(self.ext).mean()))
        self.area = float(4 * math.pi * (np.mean([(self.ext[i] * self.ext[j]) ** 1.6 for i, j in ((0, 1), (0, 2), (1, 2))])) ** (1 / 1.6))
        # Character of the stone.
        large = float(np.clip((self.size - 1.6) / 2.0, 0, 1))
        self.bed = unit(np.array([rng.normal(0, 0.28), rng.normal(0, 0.28), 1.0]))
        self.layer = rng.uniform(0.55, 1.5)
        self.strat = float(rng.choice([0.05, 0.14, 0.28, 0.42], p=[0.3, 0.3, 0.25, 0.15]))
        # Broken along its joints into blocks: a rotated grid, flat along the bedding.
        x = unit(np.cross(self.bed, rng.normal(size=3)))
        self.frame = np.stack([x, np.cross(self.bed, x), self.bed], 1).astype(np.float32)
        grow = 1 + 0.5 * large
        self.cell = np.array([rng.uniform(1.6, 3.4) * grow, rng.uniform(1.6, 3.4) * grow, rng.uniform(0.8, 1.7) * grow], np.float32)
        self.blocky = rng.uniform(0.14, 0.36) + 0.25 * large
        self.round = rng.uniform(0.05, 0.12)
        self.tone = rng.random()
        self.cracks = []
        for _ in range(rng.integers(1, 4) + int(3 * large) if kind == "boulder" else 0):
            n = unit(rng.normal(size=3) * (1, 1, 0.45))
            self.cracks.append((n, rng.uniform(-0.55, 0.55) * float(np.abs(n) @ self.ext), rng.uniform(0.045, 0.10 + 0.10 * large),
                                rng.uniform(0.25, 0.7 + 0.5 * large), rng.uniform(-0.12, 0.12) * (1 + 2 * large), rng.uniform(0, 99)))

    def blunt(self):
        """Break off thin spikes."""
        dirs = fib_dirs(900)
        for _ in range(8):
            r = 1 / (dirs @ self.N.T / self.D).max(1)
            far = int(np.argmax(r))
            if r[far] < 1.65 * np.median(r):
                break
            self.N = np.vstack([self.N, unit(dirs[far] + self.rng.normal(0, 0.18, 3))])
            self.D = np.append(self.D, r[far] * 0.88)

    def dull(self):
        """Weathering takes sharp corners first: cut edges under 60 degrees and needle corners. Square ones stay."""
        flat = 0.27 * min(1.0, float(self.D.min()) / 1.2)       # half width of the new face, metres
        dirs = fib_dirs(2500)
        for _ in range(2):
            N, D = self.N, self.D
            s = dirs @ N.T / D
            order = np.argsort(-s, 1)[:, :3]
            top = np.take_along_axis(s, order, 1)
            p = dirs / top[:, :1]
            new = []
            for k in (2, 3):                                    # edges, then corners
                near = np.nonzero((1 - top[:, k - 1] / top[:, 0]) < (0.05, 0.12)[k - 2])[0]
                for key in np.unique(np.sort(order[near][:, :k], 1), axis=0):
                    M = N[key]
                    a = M.sum(0)
                    if np.linalg.norm(a) < 0.25:
                        continue
                    a = unit(a)
                    c = float((M @ a).min())
                    if c > (0.55, 0.42)[k - 2] or c < 0.05:
                        continue
                    try:                                        # the edge or corner itself
                        x = np.linalg.lstsq(M, D[key], rcond=None)[0]
                    except np.linalg.LinAlgError:
                        continue
                    if k == 2:                                  # any point of the edge line gives the same offset
                        reach = float(a @ x)
                    elif (N @ x - D).max() > 0.02:
                        continue
                    else:
                        reach = float(a @ x)
                    depth = min(flat * math.sqrt(1 - c * c) / c, 0.4 * reach)
                    if reach - depth > 0.3 * D.min():
                        new.append((a, reach - depth))
            if not new:
                break
            self.N = np.vstack([N, [n for n, _ in new]])
            self.D = np.append(D, [d for _, d in new])
            used = np.unique(np.argmax(dirs @ self.N.T / self.D, 1))
            self.N, self.D = self.N[used], self.D[used]

    def chip(self):
        """Cut small extra planes across edges and corners, the way they break in the open."""
        rng = self.rng
        N, D = self.N, self.D
        dirs = unit(rng.normal(size=(1400, 3)))
        s = dirs @ N.T / D
        o = np.sort(s, 1)
        edge = np.argsort(o[:, -1] / o[:, -2])[:260]        # rays which pass closest to an edge
        for e in rng.choice(edge, self.chips, replace=False):
            top = np.argsort(s[e])[-3:]
            w = rng.uniform(0.25, 1.0, 3) * (rng.random() < 0.5, 1, 1)
            n = unit(w @ N[top] + rng.normal(0, 0.12, 3))
            p = dirs[e] / s[e].max()
            depth = min(rng.exponential(0.22) + 0.04, 0.9) * min(1.0, D.min() * 0.6)
            d = float(n @ p) - depth
            if d > 0.45 * D.min():
                self.N = np.vstack([self.N, n])
                self.D = np.append(self.D, d)

    def seen(self, n):
        """Which of the n x n x 6 quads are not buried deep in the clay (tested on a coarse version)."""
        c = 14
        v, q, *_ = self.surface(c, False)
        if self.hidden:
            return np.ones(n * n * 6, bool)
        out = clay_fields(v)[:, BONE_NAMES.index(self.bone)][q].max(1) > -3.3
        k = np.arange(n) * c // n
        cell = (k[:, None] * c + k[None]).ravel()
        return np.concatenate([out[side * c * c + cell] for side in range(6)])

    def surface(self, n, fine, part=False):
        """Vertices, quads and masks (cavity, edge wear, layer hash) at n cells per cube side."""
        u, quads = cube_sphere(n)
        if part:
            quads = quads[self.seen(n)]
            used, inv = np.unique(quads, return_inverse=True)
            u, quads = u[used], inv.reshape(-1, 4).astype(np.int32)
        local = u * np.where(u > 0, self.reach[0], self.reach[1]).astype(np.float32)
        d = local @ self.F.T.astype(np.float32)
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        N, D = self.N.astype(np.float32), self.D.astype(np.float32)
        sd = self.seed % 977
        t = 1 / (d @ (N / D[:, None]).T).max(1)
        p = d * t[:, None]
        w = min(1.0, self.size / 2.5) * self.detail
        # Bend the flat planes a little, so no edge is a ruler line.
        q = p + (0.24 * noise_vec(p, 0.33, sd) + 0.07 * noise_vec(p, 1.5, sd + 5)) * w
        s = q @ (N / D[:, None]).T
        order = np.argpartition(s, -2, axis=1)[:, -2:] if s.shape[1] > 2 else np.tile([0, 1], (len(s), 1))
        two = np.take_along_axis(s, order, 1)
        swap = two[:, 0] > two[:, 1]
        m1, m2 = np.where(swap, two[:, 0], two[:, 1]), np.where(swap, two[:, 1], two[:, 0])
        top = np.where(swap, order[:, 0], order[:, 1])
        rad = self.round * (1 + 1.3 * np.clip(noise(p, 0.6, sd + 9), -0.6, 1)) * min(1.0, self.size)
        k = np.clip(t / rad, 4, 400)[:, None]
        sm = m1 + np.log(np.exp(np.maximum((s - m1[:, None]) * k, -40)).sum(1)) / k[:, 0]
        r = t / sm
        p = d * r[:, None]
        nrm = N[top]
        cosang = np.maximum((nrm * d).sum(1), 0.7)
        edge = np.exp(-((m1 - m2) * t / 0.35) ** 2)          # 1 on an edge
        rim = 1 - 0.55 * np.exp(-((m1 - m2) * t / 0.30) ** 2)    # steps fade out on edges, or rims turn into saws
        world = p + self.c.astype(np.float32)

        # --- shape shared by the game mesh and the dense mesh
        h = (0.16 + 0.5 * self.strat + 0.45 * self.blocky + 0.16 * noise(p, 0.30, sd + 1) + 0.06 * noise(p, 0.95, sd + 2)) * w
        a = p @ self.bed.astype(np.float32) + 0.45 * noise(p, 0.22, sd + 3) + 0.10 * noise(p, 0.9, sd + 4)
        a = a / self.layer
        li = np.floor(a)
        fr = a - li
        h0, h1 = hash01(li, sd), hash01(li + 1, sd)
        lay = h0 + (h1 - h0) * smooth(0.86, 0.98, fr)
        h -= self.strat * (0.5 + (lay - 0.5) * rim) * w
        bent = p + 0.35 * noise_vec(p, 0.35, sd + 11) + 0.08 * noise_vec(p, 1.6, sd + 14)
        b1, g1 = broken(bent @ self.frame, self.cell, sd + 41)
        h -= self.blocky * (0.5 + (b1 - 0.5) * rim) * w
        flake = noise(p, 0.42, sd + 21) + 0.35 * noise(p, 1.3, sd + 22)
        h -= (0.16 * smooth(0.16, 0.20, flake) + 0.12 * smooth(0.42, 0.45, flake)) * w * rim
        cav = np.zeros(len(p), np.float32)
        for cn, off, wd, dep, fault, cs in self.cracks:
            x = p @ cn.astype(np.float32) - off + 0.55 * noise(p, 0.38, cs) + 0.16 * noise(p, 1.7, cs + 1)
            live = smooth(-0.35, 0.15, noise(p, 0.16, cs + 2))
            h += fault * smooth(-0.08, 0.08, x) * live
            if fine:
                wd = wd * (0.5 + 0.9 * live)
                g = np.exp(-(x / wd) ** 2) * live
                h -= dep * g
                cav = np.maximum(cav, g)

        # --- only in the bake
        if fine:
            br = noise(p, 1.05, sd + 31) + 0.4 * noise(p, 2.6, sd + 32)
            chip = smooth(0.18, 0.34, br) * smooth(0.12, 0.8, edge)
            h -= 0.14 * chip * w
            groove = np.exp(-((np.minimum(fr, 1 - fr) * self.layer) / 0.055) ** 2) * smooth(-0.2, 0.4, noise(p, 0.5, sd + 33))
            groove *= min(1.0, self.strat / 0.2)
            h -= 0.13 * groove * w
            b2, g2 = broken((bent + 0.05 * noise_vec(p, 3.3, sd + 17)) @ self.frame, self.cell * 0.31, sd + 43)
            some = smooth(-0.25, 0.25, noise(p, 0.33, sd + 44))
            h -= (0.42 * self.blocky * b2 * some + 0.05 * g2 * some) * w
            open_joint = g1 * smooth(-0.15, 0.25, noise(p, 0.4, sd + 45))
            h -= 0.20 * open_joint * w
            pits = smooth(0.50, 0.70, noise(p, 3.1, sd + 34)) * smooth(0.1, 0.45, noise(p, 0.3, sd + 35))
            h -= 0.07 * pits * w
            rid = 1 - np.abs(noise(p, 1.9, sd + 36))
            h += (0.04 * (rid - 0.6) + 0.035 * noise(p, 4.1, sd + 37) + 0.022 * noise(p, 8.7, sd + 38)) * min(1, self.size * 1.4)
            cav = np.clip(np.maximum(cav, np.maximum(0.8 * groove, 0.6 * pits)), 0, 1)
            cav = np.maximum(cav, np.maximum(0.85 * open_joint, 0.5 * g2 * some))
        r = np.maximum(r + h / cosang, 0.04)
        v = d * r[:, None] + self.c.astype(np.float32)
        if self.flat_sole:
            v[:, 2] = np.maximum(v[:, 2], 0)
        return v, quads, cav, edge, lay.astype(np.float32)


class Shape:
    """A convex body volume: a tapered super-ellipsoid."""

    def __init__(self, centre, radii, e=2.6, R=None, taper=0.0):
        self.c, self.r, self.e = np.array(centre, float), np.array(radii, float), e
        self.R = np.eye(3) if R is None else R
        self.taper = taper

    def value(self, p, grow=0.0):
        """Below 1 inside. Roughly the distance to the centre over the radius."""
        q = (np.asarray(p) - self.c) @ self.R
        r = self.r + grow
        k = 1 + self.taper * np.clip(q[:, 2] / r[2], -1.2, 1.2)
        q = np.abs(np.stack([q[:, 0] / (r[0] * k), q[:, 1] / (r[1] * k), q[:, 2] / r[2]], 1))
        return (q ** self.e).sum(1) ** (1 / self.e)

    def distance(self, p, grow=0.0):
        return (self.value(p, grow) - 1) * float(np.min(self.r + grow))

    def samples(self, n):
        u = fib_dirs(n) * self.r
        u = u @ self.R.T
        t = np.ones(n)
        for _ in range(12):
            t /= self.value(self.c + u * t[:, None])
        p = self.c + u * t[:, None]
        g = np.stack([self.value(p + e) - self.value(p - e) for e in np.eye(3) * 1e-3], 1)
        return p, unit(g)


ROCKS = []
_seed = [1000]
_placed = {}                                # hand-placed stones so far, per bone


def next_seed():
    _seed[0] += 1
    return _seed[0]


def add(rock):
    if rock.ok:
        ROCKS.append(rock)
    return rock


def split(shape, bone, count, seed, cuts=(), inset=0.55, gap=(0.06, 0.28), push=(-0.05, 0.55), faces=(3, 6), size_var=0.45,
          first=()):
    """Cover a body volume with fitted boulders. first: chosen big ones, as (x, y, z, size)."""
    rng = np.random.default_rng(seed)
    pts, nrm = shape.samples(4000)
    cuts = [(unit(n), float(unit(n) @ np.asarray(p, float))) for n, p in cuts]
    good = np.ones(len(pts), bool)
    for n, o in cuts:
        good &= pts @ n < o + 0.4
    pts, nrm = pts[good], nrm[good]
    # Spread seeds, with uneven spacing: a few big boulders, small ones between.
    size = np.exp(rng.normal(0, size_var, count))
    size = np.sort(size)[::-1]
    base = math.sqrt(4 * math.pi * np.prod(shape.r) ** (2 / 3) * good.mean() / count)
    seeds = [pts[np.argmin(((pts - q[:3]) ** 2).sum(1))] for q in first]
    sizes = [q[3] for q in first]
    scale = 0.95
    while len(seeds) < count and scale > 0.2:
        for k in rng.permutation(len(pts))[:500]:
            if len(seeds) >= count:
                break
            sz = size[len(seeds)] * base
            if all(np.linalg.norm(pts[k] - q) > scale * 0.5 * (sz + s2) for q, s2 in zip(seeds, sizes)):
                seeds.append(pts[k])
                sizes.append(sz)
        scale *= 0.9
    S = np.array(seeds)
    axis = shape.R[:, 2]
    along = np.clip((S - shape.c) @ axis, -0.72 * shape.r[2], 0.72 * shape.r[2])
    core = shape.c + along[:, None] * axis
    S = core + (S - core) * inset
    W = (np.array(sizes) * 0.34) ** 2
    W = W - W.mean()
    owner = np.argmin(((pts[:, None] - S[None]) ** 2).sum(-1) - W, 1)
    out = []
    for i in range(len(S)):
        mine = np.nonzero(owner == i)[0]
        if len(mine) < 6:
            continue
        N, O = [], []
        g = rng.uniform(*gap)
        for j in range(len(S)):
            if j != i:
                v = S[j] - S[i]
                L = np.linalg.norm(v)
                n = unit(v / L + rng.normal(0, 0.05, 3))
                foot = S[i] + v / L * ((L * L + W[i] - W[j]) / (2 * L))
                N.append(n)
                O.append(n @ foot - g)
        lift = rng.uniform(*push)
        pick = [rng.choice(mine)]
        for _ in range(rng.integers(*faces) - 1):
            dd = np.min([np.linalg.norm(pts[mine] - pts[a], axis=1) for a in pick], 0)
            pick.append(mine[np.argmax(dd * rng.uniform(0.7, 1, len(mine)))])
        for a in pick:                                       # large rough faces which follow the body
            n = unit(nrm[a] + rng.normal(0, min(0.10, 0.4 / sizes[i]), 3))
            N.append(n)
            O.append(n @ pts[a] + lift + rng.uniform(-0.25, 0.2))
        for a in rng.choice(mine, 14):                       # and a loose limit, so nothing sticks out far
            N.append(nrm[a])
            O.append(nrm[a] @ pts[a] + max(lift, 0) + 0.45)
        out_n = unit(nrm[mine].mean(0))                      # back of the slab, buried in the clay
        thick = 0.62 * float(np.min(shape.r))
        N.append(-out_n)
        O.append(-out_n @ pts[mine].mean(0) + thick)
        for n, o in cuts:
            N.append(n + rng.normal(0, 0.03, 3))
            O.append(o - rng.uniform(0.0, 0.35))
        out.append(add(Rock(bone, np.array(N), np.array(O), S[i], seed * 100 + i)))
    return out


def block(bone, centre, ext, R=None, rough=0.10, cham=12, seed=None, cuts=(), **kw):
    """One hand-placed, roughly box-shaped stone. ext = half sizes. A fixed seed keeps its look when others change.
    cuts: extra planes as (normal, distance from the centre), in the axes of the stone."""
    _placed[bone] = _placed.get(bone, 0) + 1
    seed = seed or 3000 + 40 * BONE_NAMES.index(bone) + _placed[bone]
    rng = np.random.default_rng(seed + 5)
    R = np.eye(3) if R is None else R
    ext = np.array(ext, float)
    N, O = [], []
    for a in range(3):
        for s in (1, -1):
            n = np.zeros(3)
            n[a] = s
            nn = unit(n + rng.normal(0, rough, 3))
            N.append(nn)
            O.append(nn @ (n * ext) * rng.uniform(0.94, 1.03))
    for _ in range(cham):                                    # worn corners
        n = unit(rng.choice([-1, 0, 1], 3) + rng.normal(0, 0.25, 3))
        N.append(n)
        O.append((np.abs(n) @ ext) * rng.uniform(0.74, 0.92))
    for n, d in cuts:
        N.append(unit(n))
        O.append(d)
    N = np.array(N) @ R.T
    c = np.array(centre, float)
    return add(Rock(bone, N, np.array(O) + N @ c, c, seed, **kw))


# ------------------------------------------------------------------------------------------------ the body
CLAY = []          # (bone, Shape) with the clay surface already set back behind the stones


def clay(bone, centre, radii, **kw):
    CLAY.append((bone, Shape(centre, radii, **kw)))


def limb(a, b, r, e=2.5, over=0.0, taper=0.0):
    """A volume from joint a to joint b."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    z = unit(b - a)
    x = unit(np.cross([0, 1, 0], z))
    R = np.stack([x, np.cross(z, x), z], 1)
    L = np.linalg.norm(b - a) / 2 + over
    return Shape((a + b) / 2, (r[0], r[1], L), e, R, taper)


def set_back(shape, d):
    d += 0.45
    return dict(centre=shape.c, radii=np.maximum(shape.r - d, 0.5), e=shape.e, R=shape.R, taper=shape.taper)


def build_body():
    # Torso: three volumes which can twist on each other.
    chest = Shape((-0.9, 0, 35.8), (9.6, 13.2, 8.7), 2.7, rot(ay=10), taper=0.10)
    split(chest, "chest", 25, 53, size_var=0.35,
          first=[(9, 5.4, 36.9, 10.5), (9, -5.2, 36.5, 11), (9, 0.2, 32.9, 8.5), (8, 8.2, 32.8, 8), (8, -7.4, 32.4, 8),
                 (-10, 4.2, 38.0, 10), (-10, -4.8, 36.8, 10.5), (-10, 3.6, 32.6, 8), (-10, -4.4, 32.0, 7.5)],
          gap=(0.06, 0.26), push=(0.0, 0.75),
          cuts=[((0, 0, -1), (0, 0, 30.6)), ((0, 1, 0.10), (0, 11.6, 37)), ((0, -1, 0.10), (0, -11.6, 37)),
                ((1, 0, 0.55), (6.6, 0, 41.5))])
    clay("chest", **set_back(chest, 1.15))
    belly = Shape((0.3, 0, 26.6), (7.0, 9.6, 6.6), 2.7)
    split(belly, "spine", 15, 4, size_var=0.45, push=(-0.05, 0.35),
          cuts=[((0, 0, 1), (0, 0, 31.0)), ((0, 0, -1), (0, 0, 24.0))])
    clay("spine", **set_back(belly, 1.0))
    hips = Shape((-0.3, 0, 19.6), (6.9, 9.7, 6.0), 2.8)
    split(hips, "pelvis", 15, 21, size_var=0.45, push=(-0.05, 0.45),
          cuts=[((0, 0, 1), (0, 0, 24.4)), ((0, 0.55, -1), (0, 5.5, 15.6)), ((0, -0.55, -1), (0, -5.5, 15.6))])
    clay("pelvis", **set_back(hips, 1.0))
    # Heavy slabs hanging over the groin and the seat.
    block("pelvis", (6.3, 0.5, 16.6), (1.2, 3.1, 3.0), rot(ay=-9, ax=4))
    block("pelvis", (-6.5, -0.6, 16.9), (1.2, 3.6, 2.8), rot(ay=8, ax=-5))

    # Neck and the hump of the shoulders, which the head sits in front of.
    clay("chest", (1.0, 0, 41.2), (4.6, 5.4, 4.0), e=2.3)
    clay("chest", (0.0, 7.2, 39.6), (4.6, 3.6, 2.6), e=2.4)
    clay("chest", (0.0, -7.2, 39.4), (4.6, 3.6, 2.6), e=2.4)
    block("chest", (-5.2, 3.6, 43.0), (3.4, 3.6, 2.2), rot(ay=-20, ax=-12, az=10))
    block("chest", (-4.9, -4.0, 42.7), (3.2, 3.5, 2.3), rot(ay=-16, ax=14, az=-14))
    block("chest", (0.8, 6.7, 41.9), (2.9, 2.2, 2.1), rot(ax=-18, ay=6, az=8))
    block("chest", (1.0, -6.8, 41.7), (2.8, 2.3, 2.2), rot(ax=20, ay=8, az=-12))

    # Collar.
    block("chest", (6.3, 4.9, 39.3), (1.9, 3.1, 1.7), rot(ay=28, ax=-7, az=12))
    block("chest", (6.3, -5.0, 39.1), (1.9, 3.3, 1.8), rot(ay=26, ax=5, az=-10))
    block("chest", (6.9, 0.4, 37.6), (1.3, 1.9, 1.6), rot(ay=15, ax=6))

    # Head. The eyes are not holes in one stone but deep gaps between the brow, the nose, the cheeks and the temples.
    face = dict(rough=0.05, cham=8, chips=9, detail=0.75)
    block("head", (1.6, 0.1, 45.6), (2.7, 3.6, 3.4), rot(az=4), cham=20, seed=1064)
    block("head", (1.7, 0.95, 48.4), (3.3, 3.0, 1.6), rot(ax=-5, ay=7, az=-7), cham=14, chips=12, seed=1065)
    block("head", (1.7, -2.65, 47.8), (3.1, 1.6, 1.6), rot(ax=17, ay=8, az=5), cham=14, chips=12, seed=1066)
    block("head", (-1.0, 0.5, 45.7), (1.5, 3.3, 2.5), rot(ay=-9, ax=4, az=3), cham=14, chips=14, seed=1080)
    block("head", (5.7, 0.05, 47.6), (2.5, 4.6, 1.95), rot(ay=13, ax=-1.5, az=2), **face, seed=1067,        # brow
          cuts=[((0.1, 0.28, -1), 1.50), ((0.1, -0.30, -1), 1.48), ((0.45, 0.12, 1), 1.75), ((0.5, -0.12, 1), 1.75),
                ((1, 0.25, 0.2), 2.75), ((1, -0.22, 0.2), 2.75)])
    block("head", (6.2, 0.0, 44.75), (1.45, 1.6, 2.6), rot(ay=-8, az=3), **face, seed=1068,                # nose
          cuts=[((0.1, 1, 0.22), 1.12), ((0.1, -1, 0.21), 1.10), ((1, 0.45, 0.1), 1.5), ((1, -0.5, 0.1), 1.5)])
    block("head", (5.5, 3.05, 43.3), (2.1, 1.8, 1.45), rot(az=14, ax=11), **face, seed=1069)               # cheeks
    block("head", (5.5, -3.05, 43.2), (2.1, 1.8, 1.5), rot(az=-13, ax=-12), **face, seed=1070)
    block("head", (4.7, 4.35, 45.6), (1.9, 0.85, 2.0), rot(ax=9, az=8), **face, seed=1072)                 # temples
    block("head", (4.7, -4.35, 45.4), (1.9, 0.85, 2.1), rot(ax=-8, az=-9), **face, seed=1073)
    block("head", (6.3, 0.1, 40.7), (2.2, 3.3, 1.45), rot(ay=6, ax=2), **face, seed=1071,                  # jaw
          cuts=[((0.75, 0.75, -0.1), 3.0), ((0.75, -0.75, -0.1), 3.0)])
    block("head", (2.4, 4.05, 43.4), (2.2, 0.95, 2.6), rot(az=5, ax=5), seed=1074)
    block("head", (2.4, -4.05, 43.3), (2.2, 0.95, 2.6), rot(az=-6, ax=-4), seed=1075)
    # Small stones in the corners of the eye hollows, so the rims are round and broken instead of square.
    for x, y, z, r, turn, sd in ((6.25, 3.65, 46.55, 0.78, -42, 1), (6.2, 3.65, 44.5, 0.60, 45, 3), (6.5, 1.15, 46.3, 0.50, 48, 4),
                                 (6.25, -3.7, 46.4, 0.74, 45, 5), (6.4, -3.6, 44.4, 0.66, -40, 7), (6.5, -1.15, 46.25, 0.52, -46, 8)):
        block("head", (x, y, z), (r * 1.2, r * 1.35, r * 0.75), rot(ax=turn, az=6 * sd - 26), seed=1090 + sd, detail=0.6, chips=6, cham=6,
              kind="wedge")
    clay("head", (2.2, 0, 45.0), (2.2, 3.2, 3.8), e=2.6)

    for side, sfx in ((1, "_l"), (-1, "_r")):
        k = 0 if side > 0 else 500
        m = np.array([1.0, side, 1.0])

        def P(x, y, z):
            return np.array([x, y * side, z], float)

        # Arm.
        sh = Shape(P(0, 14.6, 38.2), (6.5, 6.2, 6.7), 2.5, rot(ax=-14 * side))
        split(sh, "upperarm" + sfx, 9, 61 + k, size_var=0.6, push=(-0.1, 0.7), cuts=[(P(0, -1, 0), P(0, 9.4, 38))])
        clay("upperarm" + sfx, **set_back(sh, 1.1))
        ua = limb(P(0, 13.6, 35), P(-1, 17, 26.5), (4.5, 4.3), over=0.8)
        split(ua, "upperarm" + sfx, 7, 71 + k, push=(-0.1, 0.35), cuts=[(P(0, 0.2, 1), P(0, 14, 33.4)), (P(0.1, 0.3, -1), P(-1, 17, 27.0))])
        clay("upperarm" + sfx, **set_back(ua, 0.85))
        el = Shape(P(-1.2, 17.0, 25.6), (4.3, 4.3, 3.9), 2.5)
        split(el, "forearm" + sfx, 5, 82 + k, push=(-0.05, 0.3), cuts=[(P(0.75, 0, 1), P(1.5, 17, 25.8)), (P(0, 0, 1), P(0, 0, 28.6))])
        clay("forearm" + sfx, **set_back(el, 0.95))
        clay("upperarm" + sfx, P(-1, 16.8, 26.6), (3.2, 3.2, 3.2), e=2.2)
        fa = limb(P(-0.9, 17.1, 25.5), P(1.7, 17.6, 14.2), (5.5, 4.9), e=2.8, over=0.4, taper=0.10)
        split(fa, "forearm" + sfx, 11, 93 + k, size_var=0.5, push=(-0.05, 0.7), gap=(0.06, 0.26),
              cuts=[(P(0.3, 0, 1), P(-1, 17, 23.6)), (P(0.25, 0, -1), P(2, 17.5, 14.4))])
        clay("forearm" + sfx, **set_back(fa, 1.05))

        # Fist: palm turned to the body, the row of fingers runs front to back.
        h = "hand" + sfx

        def knuckle(centre, ext, R):
            """A stone of the fist, pulled in a little: the weathered surface adds some thickness."""
            mid = P(2.1, 17.4, 9.9)
            block(h, mid + (centre - mid) * (0.78, 0.85, 0.95), np.array(ext) * (0.88, 0.94, 0.95), R)

        clay(h, P(2, 17.4, 13.6), (2.8, 2.7, 2.5), e=2.3)
        clay(h, P(2, 17.4, 10.2), (2.2, 2.2, 3.0), e=3)
        knuckle(P(2.0, 19.75, 12.1), (3.6, 1.5, 2.1), rot(ax=-5 * side, az=4 * side))
        knuckle(P(1.6, 15.2, 11.7), (3.1, 1.5, 2.0), rot(ax=6 * side))
        knuckle(P(4.9, 17.4, 12.0), (1.1, 2.4, 1.9), rot(ay=6))
        knuckle(P(-1.0, 17.4, 12.1), (1.0, 2.4, 1.8), rot(ay=-6))
        for f in range(4):
            fx = 4.85 - 1.86 * f
            big = (0.98, 1.06, 1.0, 0.88)[f]
            tilt = (6, 1, -3, -9)[f]
            knuckle(P(fx, 19.75, 8.9), (0.94 * big, 1.4, 1.85 * big), rot(ax=-6 * side, ay=tilt * 0.6))
            knuckle(P(fx - 0.05, 17.6, 6.9 + 0.12 * f), (0.93 * big, 2.3, 1.15), rot(ax=(4 - f) * side, ay=tilt))
            knuckle(P(fx - 0.05, 15.3, 8.05 + 0.1 * f), (0.90 * big, 1.15, 1.5), rot(ax=9 * side, ay=tilt * 0.5))
        knuckle(P(5.6, 14.9, 11.0), (1.2, 1.25, 1.9), rot(ax=16 * side, ay=14))
        knuckle(P(5.3, 14.0, 8.6), (1.1, 1.05, 1.5), rot(ax=-12 * side, ay=-20))

        # Leg.
        th = limb(P(0, 5.6, 18.5), P(1.0, 6.2, 10.5), (5.3, 4.7), e=2.8, over=1.0, taper=-0.03)
        split(th, "thigh" + sfx, 9, 111 + k, push=(-0.05, 0.45),
              cuts=[(P(0, -0.35, 1), P(0, 5.5, 17.2)), (P(-0.25, 0, -1), P(1.2, 6.2, 11.6)), (P(0, -1, 0), P(0, 0.9, 0))])
        clay("thigh" + sfx, **set_back(th, 1.0))
        clay("pelvis", P(0, 5.5, 17.6), (4.3, 4.0, 4.0), e=2.2)
        # Big wedged slabs on the back of the thigh, which the game camera looks at.
        th_b, sh_b = "thigh" + sfx, "shin" + sfx
        if side > 0:
            block(th_b, P(-3.05, 7.2, 12.5), (1.10, 1.70, 1.55), rot(ay=6, ax=-14))
            block(th_b, P(-3.10, 4.1, 13.0), (1.05, 1.20, 1.60), rot(ay=4, ax=17))
            block(th_b, P(-2.0, 9.6, 12.2), (1.40, 0.90, 1.25), rot(az=-28, ax=9))
            block(sh_b, P(-2.95, 5.0, 9.5), (1.00, 1.55, 0.95), rot(ay=-7, ax=9))
            block(sh_b, P(-2.70, 8.2, 9.2), (0.95, 0.95, 0.85), rot(ay=-5, ax=-16, az=-12))
        else:
            block(th_b, P(-3.05, 5.0, 12.4), (1.10, 1.85, 1.45), rot(ay=7, ax=-11))
            block(th_b, P(-2.95, 8.1, 12.9), (1.05, 1.15, 1.75), rot(ay=5, ax=14, az=12))
            block(sh_b, P(-3.00, 7.0, 9.4), (1.00, 1.70, 0.90), rot(ay=-6, ax=-8))
            block(sh_b, P(-2.70, 3.9, 9.3), (0.95, 0.90, 1.00), rot(ay=-5, ax=15, az=10))
        # Stones packed round the end of the thigh. The shin hides them at rest; they are what shows when the knee bends.
        for ang, y, ry, rz in ((12, 4.6, 1.5, 1.0), (10, 7.7, 1.55, 1.1), (43, 6.4, 1.9, 0.95), (42, 9.0, 0.95, 0.9), (44, 3.7, 0.95, 0.9),
                               (74, 4.9, 1.6, 0.95), (76, 7.8, 1.4, 0.95)):
            a = math.radians(ang)
            tilt = rot(ay=ang)
            block(th_b, P(1.1 + 3.35 * math.cos(a), y, 10.75 - 3.35 * math.sin(a)), (0.85, ry, rz), tilt, hidden=True)
        # Heel tendon and ankle stones.
        block(sh_b, P(-3.5, 6.2 + 0.5 * side, 4.9), (0.95, 1.7, 1.25), rot(ay=-6, ax=7))
        block("foot" + sfx, P(0.6, 9.5, 4.3), (1.5, 0.75, 1.0), rot(ax=-10 * side, ay=9))
        kn = Shape(P(1.6, 6.2, 10.4), (4.7, 4.6, 3.3), 2.5)
        split(kn, "shin" + sfx, 5, 126 + k, push=(-0.05, 0.3), cuts=[(P(-0.6, 0, 1), P(1.2, 6.2, 10.9)), (P(0, 0, -1), P(0, 0, 8.2)), (P(0, -1, 0), P(0, 1.0, 0))])
        clay("shin" + sfx, **set_back(kn, 0.95))
        clay("thigh" + sfx, P(1.0, 6.2, 11.0), (3.7, 3.5, 3.2), e=2.2)
        sn = limb(P(1.1, 6.3, 10.0), P(0, 6.5, 2.6), (5.0, 4.6), e=2.9, over=0.3, taper=0.05)
        split(sn, "shin" + sfx, 8, 131 + k, push=(-0.05, 0.4),
              cuts=[(P(0, 0, 1), P(0, 0, 8.6)), (P(0, 0, -1), P(0, 0, 4.1)), (P(0, -1, 0), P(0, 1.3, 0))])
        clay("shin" + sfx, **set_back(sn, 0.95))

        f = "foot" + sfx
        fk = dict(flat_sole=True)
        block(f, P(-2.2, 6.5, 1.9), (1.95, 3.35, 2.3), rot(ay=-4), **fk)
        block(f, P(0.8, 8.7, 1.8), (2.1, 1.6, 2.2), rot(ax=-6 * side), **fk)
        block(f, P(0.8, 4.3, 1.8), (2.1, 1.55, 2.25), rot(ax=5 * side), **fk)
        block(f, P(2.6, 6.5, 2.6), (1.9, 2.0, 1.6), rot(ay=17), **fk)
        block(f, P(4.35, 4.75, 1.05), (1.75, 1.75, 1.5), rot(ay=8, az=-6 * side), **fk)
        block(f, P(4.35, 7.65, 0.95), (1.65, 1.15, 1.35), rot(ay=7, az=4 * side), **fk)
        block(f, P(3.6, 9.3, 0.85), (1.45, 0.8, 1.2), rot(ay=6, az=13 * side), **fk)
        clay(f, P(0.3, 6.5, 2.2), (3.7, 2.9, 1.85), e=2.6)
        clay(f, P(0, 6.5, 3.4), (3.4, 3.2, 2.0), e=2.2)


# ------------------------------------------------------------------------------------------------ clay core


def clay_fields(p):
    """Distance to the clay of every bone: (points, bones)."""
    out = np.full((len(p), len(BONE_NAMES)), 50.0, np.float32)
    for bone, s in CLAY:
        i = BONE_NAMES.index(bone)
        out[:, i] = np.minimum(out[:, i], s.distance(p))
    return out


def clay_distance(p):
    f = clay_fields(p)
    k = 0.8
    m = f.min(1)
    return m - k * np.log(np.exp(-(f - m[:, None]) / k).sum(1))


def clay_weights(p):
    f = clay_fields(p)
    top = f.argmin(1)
    w = np.exp(-(f - f.min(1, keepdims=True)) / 0.75)
    near = np.zeros((len(BONE_NAMES),) * 2, bool)
    for i, b in enumerate(BONE_NAMES):
        near[i, i] = True
        if PARENT[b]:
            j = BONE_NAMES.index(PARENT[b])
            near[i, j] = near[j, i] = True
    w *= near[top]
    w[w < 0.02] = 0
    kth = np.sort(w, 1)[:, -4]
    w[w < kth[:, None]] = 0
    return w / w.sum(1, keepdims=True)


def clay_mesh(voxel):
    lo, hi = np.array([-11, -23.5, -0.5]), np.array([11, 23.5, 51.0])
    n = np.ceil((hi - lo) / voxel).astype(int)
    gy, gz = np.meshgrid(lo[1] + np.arange(n[1]) * voxel, lo[2] + np.arange(n[2]) * voxel, indexing="ij")

    def slab(i):
        return clay_distance(np.stack([np.full(gy.size, lo[0] + i * voxel), gy.ravel(), gz.ravel()], 1).astype(np.float32))

    vol = np.stack(list(POOL.map(slab, range(n[0])))).reshape(n).astype(np.float32)
    grid = openvdb.FloatGrid(3 * voxel)
    grid.copyFromArray(np.clip(vol, -3 * voxel, 3 * voxel), tolerance=0)
    pts, quads = grid.convertToQuads(0.0)
    v = pts.astype(np.float32) * voxel + lo.astype(np.float32)
    return v, quads.astype(np.int32)                        # OpenVDB's quads already face outwards


def clay_shape(v, fine):
    """Lumpy packed earth. Returns moved vertices and a cavity mask."""
    e = 0.05
    n = np.stack([clay_distance(v + d) - clay_distance(v - d) for d in (np.eye(3) * e).astype(np.float32)], 1)
    n = unit(n).astype(np.float32)
    h = 0.26 * noise(v, 0.45, 3) + 0.20 * noise(v, 1.1, 4)
    bent = v + 0.35 * noise_vec(v, 0.6, 12) + 0.12 * noise_vec(v, 1.9, 13)
    clod, joint = broken(bent @ rot(17, 23, 31).astype(np.float32), np.array([1.5, 1.3, 1.0], np.float32), 14, 0.11)
    some = smooth(-0.25, 0.2, noise(v, 0.35, 15))
    h = h + 0.42 * (clod - 0.5) * some                      # dried and broken into clods
    cav = np.zeros(len(v), np.float32)
    if fine:
        h = h + 0.07 * np.abs(noise(v, 2.4, 5)) + 0.04 * noise(v, 5, 6)
        x = np.abs(noise(v, 0.7, 7) + 0.3 * noise(v, 2, 8))
        cav = np.exp(-(x / 0.05) ** 2) * smooth(-0.1, 0.3, noise(v, 0.3, 9))
        cav = np.maximum(cav, joint * some)
        h = h - 0.20 * cav
    out = v + n * h[:, None]
    out[:, 2] = np.maximum(out[:, 2], 0.12)
    return out, cav


def seat_boulders():
    """Push boulders which hover over the clay down into it."""
    n = 0
    for r in ROCKS:
        if r.bone == "head":                                # the face is laid by hand, over open hollows
            continue
        p = r.surface(8, False)[0]
        for _ in range(3):
            d = clay_distance(p)
            k = int(d.argmin())
            if d[k] < -0.55:
                break
            q = r.c[None].astype(np.float32)
            g = unit(np.stack([clay_distance(q + e) - clay_distance(q - e) for e in (np.eye(3) * 0.2).astype(np.float32)], 1))[0]
            step = -g * (d[k] + 0.75)
            r.c = r.c + step
            p = p + step.astype(np.float32)
            n += 1
    log("boulders seated deeper: %d moves" % n)


def inside_rocks(p):
    hit = np.zeros(len(p), bool)
    for r in ROCKS:
        d = p - r.c
        near = (np.abs(d) < r.ext * 1.05).all(1)
        if near.any():
            hit[near] |= (d[near] @ r.N.T - r.D).max(1) < 0
    return hit


def small_stone(bone, p, n, size, rng, sink):
    """A loose fragment, sunk partly into what is behind it."""
    k = 6
    N = unit(rng.normal(size=(k, 3)))
    N = np.vstack([N, np.eye(3), -np.eye(3)])
    flat = unit(n * 1.3 + rng.normal(0, 0.5, 3))
    long = unit(np.cross(flat, rng.normal(size=3)))
    squash = 1 - rng.uniform(0.2, 0.6) * np.abs(N @ flat) - rng.uniform(0.0, 0.35) * np.abs(N @ long)
    N = np.vstack([N[:k], N[k:] @ np.stack([long, np.cross(flat, long), flat]) ])      # a rough box, turned to the slab
    O = size * squash * rng.uniform(0.80, 1.05, len(N))
    c = p + n * size * sink
    return Rock(bone, N, O + N @ c, c, next_seed(), kind="rubble" if size < 0.6 else "wedge",
                detail=0.6 if size < 0.7 else 0.9, flat_sole=bone.startswith("foot"))


def gap_to_rocks(p, bone=None):
    """Distance from every point to the nearest boulder (capped at 3 m), of one bone or of all."""
    out = np.full(len(p), 3.0)
    for r in ROCKS:
        if bone and r.bone != bone:
            continue
        d = p - r.c
        near = np.nonzero((np.abs(d) < r.ext + 3).all(1))[0]
        if len(near):
            out[near] = np.minimum(out[near], (d[near] @ r.N.T - r.D).max(1))
    return out


def scatter_rubble(cv, cq):
    """Stones wedged into the clay between the boulders, the largest first, and debris lying on the ledges."""
    rng = np.random.default_rng(77)
    out = []
    a, b, c = cv[cq[:, 0]], cv[cq[:, 1]], cv[cq[:, 2]]
    n = np.cross(b - a, c - a)
    area = np.linalg.norm(n, axis=1) + 1e-9
    n = n / area[:, None]
    pick = rng.choice(len(cq), 26000, p=area / area.sum())
    p = (a[pick] + c[pick]) / 2
    nn = n[pick]
    room = gap_to_rocks(p + nn * 0.45)
    eyes = (p[:, 0] > 3.0) & (np.abs(p[:, 1]) < 3.6) & (np.abs(p[:, 2] - 45.4) < 1.8)
    ok = (room > 0.10) & (p[:, 2] > 0.6) & ~eyes
    p, nn, room = p[ok], nn[ok], room[ok]
    w = clay_weights(p)
    bone, sure = w.argmax(1), w.max(1)
    heap = noise(p, 0.42, 51) + 0.35 * noise(p, 1.0, 52)    # small stones lie in heaps, with bare earth between
    used = np.zeros((0, 4))
    order = np.argsort(-room * rng.uniform(0.6, 1.0, len(p)))
    for q, m, bi, s, g, hp in zip(p[order], nn[order], bone[order], sure[order], room[order], heap[order]):
        size = min(g * rng.uniform(0.8, 1.15) + 0.10, 3.0)
        if s < 0.62:                                        # right in a joint: leave bare clay, which can stretch
            continue
        size = min(size, 0.35 + rng.exponential(0.25) + 2.4 * float(smooth(0.62, 0.92, s)))
        if BONE_NAMES[bi].startswith("hand"):               # keep the fist a fist
            size = min(size, 0.7)
        close = 0.85
        if len(used):
            d = np.linalg.norm(used[:, :3] - q, axis=1)
            by_big = float((d / used[:, 3])[used[:, 3] > 0.8].min(initial=9.0))
            in_heap = hp > 0.24 or (by_big < 1.4 and hp > -0.15)
            close = 0.62 if in_heap else 0.85
            size = min(size, float((d - used[:, 3] * close).min()) / close)
            if size < 1.0 and not in_heap:
                continue
        if size < 0.8:
            size *= rng.uniform(0.45, 1.0)
        if size < 0.16 or (size < 0.3 and rng.random() < 0.5):
            continue
        used = np.vstack([used, [*q, size]])
        out.append(small_stone(BONE_NAMES[bi], q, m, size, rng, 0.22))
        if len(out) >= 700:
            break
    n_clay = len(out)
    # Debris on upward ledges of the boulders.
    for r in ROCKS:
        if r.c[2] < 13 or r.bone.startswith("hand"):
            continue
        v, q, *_ = r.surface(26, False)
        fn = np.cross(v[q[:, 1]] - v[q[:, 0]], v[q[:, 2]] - v[q[:, 0]])
        fa = np.linalg.norm(fn, axis=1) + 1e-9
        fn /= fa[:, None]
        cen = v[q].mean(1)
        ok = (fn[:, 2] > 0.80) & (cen[:, 2] < 49.2) & ~inside_rocks(cen + fn * 0.3)
        if not ok.any():
            continue
        cand = np.nonzero(ok)[0]
        for i in rng.choice(cand, min(len(cand), rng.poisson(len(cand) * 0.007)), replace=False):
            size = min(0.15 + rng.exponential(0.14), 0.6)
            out.append(small_stone(r.bone, cen[i], fn[i], size, rng, 0.15))
    out = [r for r in out if r.ok]
    log("rubble: %d in the clay, %d on ledges" % (n_clay, len(out) - n_clay))
    return out


# ------------------------------------------------------------------------------------------------ meshes
def new_mesh(name, v, quads, attrs=None):
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(v))
    me.vertices.foreach_set("co", np.asarray(v, np.float32).ravel())
    k = quads.shape[1]
    me.loops.add(quads.size)
    me.loops.foreach_set("vertex_index", np.asarray(quads, np.int32).ravel())
    me.polygons.add(len(quads))
    me.polygons.foreach_set("loop_start", np.arange(0, quads.size, k, dtype=np.int32))
    for key, val in (attrs or {}).items():
        val = np.asarray(val, np.float32)
        kind = "FLOAT" if val.ndim == 1 else "FLOAT_VECTOR"
        at = me.attributes.new(key, kind, "POINT")
        at.data.foreach_set("value" if val.ndim == 1 else "vector", val.ravel())
    me.update(calc_edges=True)
    me.shade_smooth()
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    return ob


def rocks_mesh(name, rocks, first_id, cells, fine):
    res = list(POOL.map(lambda r: r.surface(cells(r), fine, fine and r.kind == "boulder"), rocks))
    vs, qs, a1, a2, ids, base = [], [], [], [], [], 0
    for i, (r, (v, q, cav, edge, lay)) in enumerate(zip(rocks, res)):
        vs.append(v)
        qs.append(q + base)
        base += len(v)
        ids.append(np.full(len(v), first_id + i, np.float32))
        if fine:
            a1.append(np.stack([np.full(len(v), r.tone), cav, edge], 1))
            a2.append(np.stack([lay, np.full(len(v), min(r.strat / 0.3, 1.0)), np.full(len(v), 0.45 if r.kind == "rubble" else 0.0)], 1))
    at = {"piece": np.concatenate(ids)}
    if fine:
        at.update(a1=np.concatenate(a1), a2=np.concatenate(a2))
    return np.concatenate(vs), np.concatenate(qs), at


def verts_of(ob):
    v = np.empty(len(ob.data.vertices) * 3, np.float32)
    ob.data.vertices.foreach_get("co", v)
    return v.reshape(-1, 3)


def tris_of(ob):
    t = np.empty(len(ob.data.polygons) * 3, np.int32)
    ob.data.polygons.foreach_get("vertices", t)
    return t.reshape(-1, 3)


def attr_of(ob, name):
    a = np.empty(len(ob.data.vertices), np.float32)
    ob.data.attributes[name].data.foreach_get("value", a)
    return a


def decimate(ob, target):
    me = ob.data
    now = sum(len(p.vertices) - 2 for p in me.polygons) if len(me.polygons) < 1000 else len(me.polygons) * 2
    m = ob.modifiers.new("d", "DECIMATE")
    m.ratio = min(1.0, target / now)
    m.use_collapse_triangulate = True
    dg = bpy.context.evaluated_depsgraph_get()
    new = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), depsgraph=dg)
    ob.modifiers.clear()
    ob.data = new
    return ob


def compact(v, q, at):
    """Drop the vertices no face uses."""
    used, inv = np.unique(q, return_inverse=True)
    return v[used], inv.reshape(q.shape).astype(np.int32), {k: a[used] for k, a in at.items()}


def buried(cen, piece, pieces):
    """Rock faces so deep in the clay of their own bone that no pose can show them."""
    bone = np.array([BONE_NAMES.index(r.bone) for r in pieces])[piece]
    d = clay_fields(cen)[np.arange(len(cen)), bone]
    out = np.zeros(len(cen), bool)
    k = np.nonzero(d < -1.3)[0]
    rigid = clay_weights(cen[k])[np.arange(len(k)), bone[k]] > 0.985       # clay and stone move as one here
    out[k] = d[k] < np.where(rigid, -1.3, -3.0)
    return out & ~np.array([r.hidden for r in pieces])[piece]


def soften_spikes(ob, clay_id):
    """Pull in vertices whose neighbours all lie on one side: needles which the lighter mesh made of a rough rim. And
    smooth out triangles which are folded over their neighbours."""
    v, tri = verts_of(ob), tris_of(ob)
    piece = np.rint(attr_of(ob, "piece"))
    e = np.sort(np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), 1)
    e, count = np.unique(e, axis=0, return_counts=True)
    fixed = piece == clay_id
    fixed[e[count == 1].ravel()] = True
    pulled = 0
    t1, t2 = neighbours(tri)
    for _ in range(8):
        d = v[e[:, 1]] - v[e[:, 0]]
        d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-6)
        lean, mid, num = np.zeros_like(v), np.zeros_like(v), np.bincount(e.ravel(), minlength=len(v))
        for a, b, sg in ((0, 1, 1), (1, 0, -1)):
            np.add.at(lean, e[:, a], d * sg)
            np.add.at(mid, e[:, a], v[e[:, b]])
        n = np.maximum(num, 1)[:, None]
        sharp = (np.linalg.norm(lean / n, axis=1) > 0.72) & (num > 2)
        fn = np.cross(v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]])
        fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-9)
        against = (fn[t1] * fn[t2]).sum(1) < -0.5
        folded = np.bincount(np.concatenate([t1[against], t2[against]]), minlength=len(tri)) >= 2
        sharp[tri[folded]] = True
        sharp &= ~fixed
        v[sharp] += 0.5 * ((mid / n)[sharp] - v[sharp])
        pulled += int(sharp.sum())
    ob.data.vertices.foreach_set("co", v.ravel())
    ob.data.update()
    log("needles pulled in: %d" % pulled)


def signed_volume(v, tri):
    a, b, c = (v[tri[:, k]].astype(float) for k in range(3))
    return float((a * np.cross(b, c)).sum() / 6)


def uv_area(uv):
    e, f = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    return np.abs(e[:, 0] * f[:, 1] - e[:, 1] * f[:, 0]) / 2


def neighbours(tri):
    """Pairs of triangles which share an edge."""
    e = np.sort(np.stack([tri, np.roll(tri, -1, 1)], 2).reshape(-1, 2), 1).astype(np.int64)
    code = e[:, 0] * (int(tri.max()) + 1) + e[:, 1]
    order = np.argsort(code, kind="stable")
    same = np.nonzero(code[order][1:] == code[order][:-1])[0]
    return order[same] // 3, order[same + 1] // 3


def patches(t1, t2, key):
    """A label for every connected patch of triangles with one key."""
    lab = np.arange(len(key))
    joined = key[t1] == key[t2]
    a, b = t1[joined], t2[joined]
    while True:
        old = lab.copy()
        low = np.minimum(lab[a], lab[b])
        np.minimum.at(lab, a, low)
        np.minimum.at(lab, b, low)
        lab = lab[lab]
        if (lab == old).all():
            return lab


def merge_crumbs(tri, area, key, least):
    """Give patches under `least` square metres (per triangle) the key of the neighbour with the longest border, so no
    triangle is left alone on a chart of a few texels."""
    n = len(tri)
    t1, t2 = neighbours(tri)
    key = key.copy()
    for _ in range(6):
        lab = patches(t1, t2, key)
        size = np.bincount(lab, area, n)
        out = key[t1] != key[t2]
        frm, to = np.concatenate([lab[t1[out]], lab[t2[out]]]), np.concatenate([lab[t2[out]], lab[t1[out]]])
        k = (size[frm] < least[frm]) & ((size[to] > size[frm]) | ((size[to] == size[frm]) & (to < frm)))
        if not k.any():
            break
        pair, cnt = np.unique(frm[k].astype(np.int64) * n + to[k], return_counts=True)
        best = np.lexsort((-cnt, pair // n))
        src, first = np.unique((pair // n)[best], return_index=True)
        new = np.arange(n)
        new[src] = (pair % n)[best][first]
        key = key[new[lab]]
    return key


def charts(v, tri, piece, pieces, clay_id):
    """UVs without overlaps, in metres: every stone is opened like a box (small ones like two bowls), the clay is split
    by the side it faces. Parts which are normally hidden get less texture. Returns uv per corner and an island key."""
    nt = len(tri)
    uv = np.zeros((nt, 3, 2), np.float64)
    tp = piece[tri[:, 0]]
    c = np.array([r.c for r in pieces] + [(0, 0, 0)])[tp]
    F = np.array([r.F for r in pieces] + [np.eye(3)])[tp]
    reach = np.array([r.reach for r in pieces] + [np.ones((2, 3))])[tp]
    ext = reach.mean(1)
    small = np.array([r.kind == "rubble" for r in pieces] + [False])[tp]
    cen = v[tri].mean(1)
    a3 = np.linalg.norm(np.cross(v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]]), axis=1)
    row = np.arange(nt)
    q = np.einsum("tki,tij->tkj", v[tri] - c[:, None], F)
    q = q / np.where(q > 0, reach[:, :1], reach[:, 1:])
    m = q.mean(1)
    # Clay: the direction of its smooth surface.
    is_clay = tp == clay_id
    cc = cen[is_clay].astype(np.float32)
    g = np.stack([clay_distance(cc + d) - clay_distance(cc - d) for d in (np.eye(3) * 0.3).astype(np.float32)], 1)
    m[is_clay] = unit(g)
    axis = np.argmax(np.abs(m), 1)
    axis = np.where(small, np.argmin(ext, 1), axis)
    side = (m[row, axis] > 0).astype(int)
    least = np.minimum(2.5, 0.035 * np.bincount(tp, a3 * 0.5)[tp]) * ~small
    code = merge_crumbs(tri, a3 * 0.5, tp * 6 + axis * 2 + side, least)
    axis, side = code % 6 // 2, code % 2
    b1, b2 = (axis + 1) % 3, (axis + 2) % 3
    e1, e2 = ext[row, b1], ext[row, b2]
    for k in range(3):
        p = q[:, k]
        a = np.maximum(p[row, axis] * (side * 2 - 1), 0.05)
        t1, t2 = p[row, b1] / a, p[row, b2] / a
        t1, t2 = (0.5 * (t + np.arctan(t) * 4 / math.pi) for t in (t1, t2))
        box = np.stack([t1 * e1, t2 * e2], 1)
        d = unit(p)
        z = d[row, axis] * (side * 2 - 1)
        rr = np.sqrt(np.maximum(2 - 2 * z, 0)) / np.maximum(np.sqrt(np.maximum(1 - z * z, 0)), 1e-6)
        bowl = np.stack([d[row, b1] * rr * e1, d[row, b2] * rr * e2], 1)
        flat = np.stack([v[tri[:, k]][row, b1], v[tri[:, k]][row, b2]], 1)
        uv[:, k] = np.where(small[:, None], bowl, np.where(is_clay[:, None], flat, box))
    key = tp * 6 + axis * 2 + side
    # Same texture size per square metre in every chart; less where a chart is buried or behind other stones.
    e, f = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    a2 = np.abs(e[:, 0] * f[:, 1] - e[:, 1] * f[:, 0])
    size = int(key.max()) + 1
    scale = np.sqrt(np.bincount(key, a3, size) / np.maximum(np.bincount(key, a2, size), 1e-9))
    fn = np.cross(v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]]) / np.maximum(a3, 1e-9)[:, None]
    out = cen + fn * 0.55
    hidden = np.array([r.hidden for r in pieces] + [False])[tp]
    shown = hidden | np.where(is_clay, gap_to_rocks(cen) > -0.1, (clay_distance(cen) > -0.15) & (gap_to_rocks(out) > 0.0))
    part = np.bincount(key, a3 * shown, size) / np.maximum(np.bincount(key, a3, size), 1e-9)
    vis = 0.4 + 0.6 * smooth(0.03, 0.35, part)
    log("surface m2: boulders %.0f shown %.0f buried, fragments %.0f, clay %.0f" % tuple(0.5 * a3[k].sum() for k in (
        shown & ~is_clay & ~small, ~shown & ~is_clay & ~small, small, is_clay)))
    vis = np.where(np.arange(size) >= clay_id * 6, vis * 0.85, vis)
    uv *= scale[key][:, None, None]
    return uv.astype(np.float32), key, vis[key].astype(np.float32)


def only(ob, *more):
    bpy.ops.object.select_all(action="DESELECT")
    for o in (ob,) + more:
        o.select_set(True)
    bpy.context.view_layer.objects.active = ob


# ------------------------------------------------------------------------------------------------ stone and clay material
class Nodes:
    """Tiny helper to write a shader as expressions."""

    def __init__(self, tree):
        self.t = tree

    def add(self, kind, out=0, props=None, **inputs):
        n = self.t.nodes.new(kind)
        for k, v in (props or {}).items():
            setattr(n, k, v)
        for k, v in inputs.items():
            k = int(k[1:]) if k[0] == "i" and k[1:].isdigit() else k.replace("_", " ")
            self.put(n.inputs[k], v)
        return n.outputs[out]

    def put(self, sock, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.t.links.new(v, sock)
        elif isinstance(v, (tuple, list)) and len(v) == 3 and sock.type == "RGBA":
            sock.default_value = (*v, 1)
        else:
            sock.default_value = v

    def math(self, op, a, b=0.0, c=0.0, clamp=False):
        return self.add("ShaderNodeMath", props=dict(operation=op, use_clamp=clamp), i0=a, i1=b, i2=c)

    def mul(self, *a):
        r = a[0]
        for x in a[1:]:
            r = self.math("MULTIPLY", r, x)
        return r

    def plus(self, a, b):
        return self.math("ADD", a, b)

    def ramp(self, x, lo, hi, a=0.0, b=1.0):
        return self.add("ShaderNodeMapRange", props=dict(interpolation_type="SMOOTHSTEP"), i0=x, i1=lo, i2=hi, i3=a, i4=b)

    def vec(self, op, a, b):
        return self.add("ShaderNodeVectorMath", props=dict(operation=op), i0=a, i1=b)

    def noise(self, p, scale, detail=3.0, rough=0.55, warp=0.0):
        return self.add("ShaderNodeTexNoise", Vector=p, Scale=scale, Detail=detail, Roughness=rough, Distortion=warp)

    def mix(self, f, a, b, mode="MIX"):
        n = self.t.nodes.new("ShaderNodeMix")
        n.data_type, n.blend_type = "RGBA", mode
        self.put(n.inputs[0], f)
        self.put(n.inputs[6], a)
        self.put(n.inputs[7], b)
        return n.outputs[2]

    def grade(self, x, stops):
        n = self.t.nodes.new("ShaderNodeValToRGB")
        r = n.color_ramp
        while len(r.elements) < len(stops):
            r.elements.new(0.5)
        for e, (pos, col) in zip(r.elements, stops):
            e.position, e.color = pos, (*col, 1)
        self.put(n.inputs[0], x)
        return n.outputs[0]


def make_material():
    mat = bpy.data.materials.new("Bake")
    mat.use_nodes = True
    t = mat.node_tree
    t.nodes.clear()
    N = Nodes(t)

    def attr(name, what):
        return N.add("ShaderNodeAttribute", what, dict(attribute_name=name))

    p = attr("rest", 1)
    a1 = N.t.nodes.new("ShaderNodeSeparateXYZ")
    N.put(a1.inputs[0], attr("a1", 1))
    a2 = N.t.nodes.new("ShaderNodeSeparateXYZ")
    N.put(a2.inputs[0], attr("a2", 1))
    tone, cav, edge = a1.outputs
    lay, strat, is_clay = a2.outputs
    ao = N.add("ShaderNodeSeparateColor", 0, Color=attr("ao", 0))
    nz = N.t.nodes.new("ShaderNodeSeparateXYZ")
    N.put(nz.inputs[0], N.add("ShaderNodeNewGeometry", 1))
    nz = nz.outputs[2]
    height = N.t.nodes.new("ShaderNodeSeparateXYZ")
    N.put(height.inputs[0], p)
    height = height.outputs[2]
    # Every stone gets its own piece of noise, clay shares one.
    shift = N.add("ShaderNodeCombineXYZ", X=N.mul(tone, 91.0), Y=N.mul(tone, 57.0), Z=N.mul(tone, 33.0))
    q = N.vec("ADD", p, shift)

    big = N.noise(q, 0.22, 4, 0.6, 0.6)
    mid = N.noise(q, 1.1, 5, 0.62, 0.3)
    fine = N.noise(q, 5.5, 4, 0.65)
    grit = N.noise(q, 14.0, 2, 0.6)

    # Fine crack net: the borders of stretched cells, only here and there.
    warpn = N.add("ShaderNodeVectorMath", props=dict(operation="SCALE"), i0=N.add("ShaderNodeTexNoise", 1, Vector=q, Scale=1.1, Detail=4.0))
    warpn.node.inputs["Scale"].default_value = 1.1
    qw = N.vec("ADD", q, warpn)

    def net(scale, lo, hi):
        d = N.add("ShaderNodeTexVoronoi", 0, dict(feature="DISTANCE_TO_EDGE"), Vector=qw, Scale=scale)
        return N.ramp(d, lo, hi, 1.0, 0.0)

    where = N.ramp(N.noise(q, 0.35, 2), 0.46, 0.62)
    crack1 = N.mul(net(0.42, 0.0, 0.030), where)
    crack2 = N.mul(net(1.5, 0.0, 0.05), N.ramp(N.noise(q, 0.5, 2), 0.52, 0.66), 0.7)
    crack = N.math("MAXIMUM", crack1, crack2)
    # Thin laminations along the bedding, and a hard ridged surface.
    thin_p = N.add("ShaderNodeVectorMath", props=dict(operation="MULTIPLY"), i0=qw, i1=(0.16, 0.16, 2.3))
    thin = N.noise(thin_p, 1.0, 4, 0.65)
    ridge = N.add("ShaderNodeTexNoise", props=dict(noise_type="RIDGED_MULTIFRACTAL", normalize=True), Vector=qw, Scale=0.75, Detail=7.0, Roughness=0.62)
    lam = N.plus(N.mul(strat, 0.7), 0.3)

    # --- stone
    stone = N.grade(tone, [(0.0, (0.066, 0.065, 0.064)), (0.35, (0.115, 0.106, 0.093)), (0.68, (0.182, 0.162, 0.132)), (1.0, (0.128, 0.094, 0.068))])
    stone = N.mix(N.ramp(big, 0.35, 0.68), stone, N.mix(0.5, stone, (0.195, 0.168, 0.130)))
    stone = N.mix(N.mul(strat, 0.55), stone, N.mix(lay, (0.070, 0.063, 0.055), (0.205, 0.178, 0.140)))
    v = N.plus(N.plus(N.mul(mid, 0.55), N.mul(fine, 0.45)), N.mul(N.plus(thin, -0.5), lam, 1.5))
    v = N.plus(v, N.ramp(ridge, 0.2, 0.75, 0.30, 0.72))
    stone = N.mix(1.0, stone, N.add("ShaderNodeCombineColor", Red=v, Green=v, Blue=v), "MULTIPLY")
    stone = N.mix(N.ramp(grit, 0.60, 0.74, 0, 0.35), stone, (0.26, 0.245, 0.215))
    stone = N.mix(N.ramp(grit, 0.40, 0.28, 0, 0.45), stone, (0.045, 0.042, 0.038))
    # Fresh, paler stone where edges broke.
    wear = N.mul(edge, N.ramp(mid, 0.44, 0.62), 0.5)
    stone = N.mix(wear, stone, (0.25, 0.23, 0.195))
    # Iron stain.
    stone = N.mix(N.mul(N.ramp(N.noise(q, 0.45, 5, 0.65, 1.0), 0.56, 0.72), 0.5), stone, (0.165, 0.082, 0.036))
    # Lichen: pale crusts in patches.
    lic = N.mul(N.ramp(N.noise(q, 2.6, 5, 0.7), 0.56, 0.62), N.ramp(N.noise(q, 0.28, 2), 0.50, 0.62), N.ramp(nz, -0.35, 0.35), 0.62)
    stone = N.mix(lic, stone, N.mix(N.noise(q, 0.5), (0.30, 0.305, 0.235), (0.35, 0.29, 0.13)))

    # --- clay
    peb = N.add("ShaderNodeTexVoronoi", 0, Vector=p, Scale=3.3)
    pebm = N.mul(N.ramp(peb, 0.30, 0.20), N.ramp(N.noise(p, 0.8, 2), 0.42, 0.56))
    earth = N.mix(N.noise(p, 0.9, 6, 0.65), (0.030, 0.022, 0.016), (0.098, 0.070, 0.047))
    earth = N.mix(N.mul(pebm, 0.75), earth, N.mix(N.add("ShaderNodeTexVoronoi", 1, Vector=p, Scale=3.3), (0.07, 0.062, 0.052), (0.20, 0.175, 0.14)))
    col = N.mix(is_clay, stone, earth)

    # --- weather, over both
    steep = N.ramp(N.math("ABSOLUTE", nz), 0.75, 0.35)
    streak_p = N.add("ShaderNodeVectorMath", props=dict(operation="MULTIPLY"), i0=p, i1=(1.0, 1.0, 0.055))
    st = N.noise(streak_p, 1.25, 4, 0.6, 0.15)
    zone = N.ramp(N.noise(p, 0.16, 2), 0.36, 0.54)
    wet = N.mul(N.ramp(st, 0.52, 0.64), steep, zone, 0.85)
    col = N.mix(wet, col, N.mix(1.0, col, (0.36, 0.35, 0.36), "MULTIPLY"))
    lime = N.mul(N.ramp(N.noise(streak_p, 2.1, 3, 0.6), 0.64, 0.74), steep, N.ramp(N.noise(p, 0.21, 2), 0.56, 0.68), 0.42)
    col = N.mix(lime, col, (0.36, 0.345, 0.30))
    # Dirt in cracks and hollows.
    hollow = N.math("MAXIMUM", N.math("MAXIMUM", cav, N.mul(crack, 0.8)), N.ramp(ao, 0.58, 0.28))
    col = N.mix(N.mul(hollow, 0.82), col, (0.038, 0.029, 0.021))
    # Dust and soil on upward faces, then moss where it stays damp.
    up = N.plus(nz, N.mul(N.plus(mid, -0.5), 0.7))
    soil = N.mul(N.ramp(up, 0.55, 0.90), N.ramp(N.noise(p, 0.6, 4), 0.38, 0.58), 0.75)
    col = N.mix(soil, col, N.mix(fine, (0.060, 0.046, 0.031), (0.135, 0.108, 0.074)))
    damp = N.plus(N.mul(N.noise(p, 0.27, 5, 0.62, 0.4), 1.0), N.mul(N.plus(fine, -0.5), 0.45))
    moss = N.mul(N.ramp(N.plus(up, N.mul(N.plus(damp, -0.5), 2.6)), 0.50, 0.80), N.ramp(ao, 0.28, 0.50), N.ramp(height, 0.5, 6.0, 0.55, 1.0))
    # Algae film: thin green on damp shaded stone.
    film = N.mul(N.ramp(N.noise(p, 0.34, 4, 0.6), 0.54, 0.70), N.ramp(nz, -0.5, 0.4), 0.34)
    col = N.mix(film, col, (0.062, 0.070, 0.034))
    tuft = N.noise(p, 9.0, 3, 0.7)
    col = N.mix(N.mul(moss, 0.93), col, N.mix(N.noise(p, 1.7, 3), N.mix(tuft, (0.020, 0.026, 0.009), (0.052, 0.062, 0.021)), N.mix(tuft, (0.036, 0.034, 0.013), (0.088, 0.084, 0.034))))
    # Mud splashed on the feet.
    mud = N.mul(N.ramp(N.plus(height, N.mul(N.plus(mid, -0.5), 7.0)), 4.5, 0.5), 0.6)
    col = N.mix(mud, col, (0.070, 0.052, 0.036))
    # The eye hollows hold no light.
    axis = N.t.nodes.new("ShaderNodeSeparateXYZ")
    N.put(axis.inputs[0], p)
    ay = N.math("ABSOLUTE", axis.outputs[1])
    eye = N.mul(N.ramp(axis.outputs[0], 5.2, 4.3), N.ramp(axis.outputs[0], 2.0, 2.8), N.ramp(ay, 3.8, 3.1), N.ramp(height, 43.9, 44.6), N.ramp(height, 47.0, 46.5))
    col = N.mix(N.mul(eye, 0.85), col, (0.0205, 0.0202, 0.0202))
    clampc = N.t.nodes.new("ShaderNodeSeparateColor")
    N.put(clampc.inputs[0], col)
    lim = [N.math("MINIMUM", N.math("MAXIMUM", N.mul(o, 1.3), 0.0202), 0.59) for o in clampc.outputs[:3]]
    col = N.add("ShaderNodeCombineColor", Red=lim[0], Green=lim[1], Blue=lim[2])

    # --- roughness, occlusion
    ro = N.plus(N.mul(N.plus(mid, -0.5), 0.22), 0.83)
    ro = N.plus(ro, N.mul(is_clay, 0.06))
    ro = N.plus(ro, N.mul(wet, -0.24))
    ro = N.math("MAXIMUM", ro, N.mul(moss, 0.95))
    ro = N.math("MINIMUM", N.math("MAXIMUM", ro, 0.45), 0.98)
    small = N.math("SUBTRACT", 1.0, N.mul(N.math("MAXIMUM", cav, crack), 0.55))
    orm = N.add("ShaderNodeCombineColor", Red=N.mul(ao, small), Green=ro, Blue=0.0)

    # --- bump, in centimetres
    h = N.plus(N.plus(N.mul(mid, 7.0), N.mul(fine, 3.5)), N.plus(N.mul(ridge, 22.0), N.mul(thin, lam, 11.0)))
    h = N.plus(h, N.mul(grit, 1.6))
    h = N.plus(h, N.mul(crack, -13.0))
    h = N.plus(h, N.mul(lic, 1.6))
    hc = N.plus(N.plus(N.mul(mid, 12.0), N.mul(fine, 9.0)), N.plus(N.mul(pebm, 8.0), N.mul(crack, -12.0)))
    h = N.add("ShaderNodeMix", 0, i0=is_clay, i2=h, i3=hc)
    h = N.plus(h, N.mul(moss, N.plus(N.mul(tuft, 9.0), 5.0)))
    bump = N.t.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 1.0
    bump.inputs["Distance"].default_value = 1.0
    N.put(bump.inputs["Height"], h)
    bsdf = N.t.nodes.new("ShaderNodeBsdfDiffuse")
    N.put(bsdf.inputs["Normal"], bump.outputs[0])
    emit = N.t.nodes.new("ShaderNodeEmission")
    out = N.t.nodes.new("ShaderNodeOutputMaterial")

    def use(what):
        if what == "normal":
            t.links.new(bsdf.outputs[0], out.inputs[0])
        else:
            t.links.new({"color": col, "orm": orm}[what], emit.inputs[0])
            t.links.new(emit.outputs[0], out.inputs[0])
    return mat, use


# ------------------------------------------------------------------------------------------------ main
def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.01

    build_body()
    log("%d boulders" % len(ROCKS))
    seat_boulders()
    # Put the crown exactly at 50 m.
    crown = max(r.surface(48, False)[0][:, 2].max() for r in ROCKS if r.bone == "head")
    for r in ROCKS:
        if r.bone == "head":
            r.c = r.c + (0, 0, 50.02 - crown)
    cv, cq = clay_mesh(0.40)
    cv, _ = clay_shape(cv, False)
    rubble = scatter_rubble(cv, cq)
    n_big = len(ROCKS)
    pieces = ROCKS + rubble
    CLAY_ID = len(pieces)

    # --- game mesh. Faces which are buried for good are dropped first, so the triangles go where they can be seen.
    v, q, at = rocks_mesh("lo", ROCKS, 0, lambda r: int(np.clip(math.sqrt(r.area * 42 / 6), 16, 72)), False)
    total = len(q)
    q = q[~buried(v[q].mean(1), at["piece"][q[:, 0]].astype(int), pieces)]
    v, q, at = compact(v, q, at)
    log("game mesh source %d quads, %d of them never seen" % (total, total - len(q)))
    lo = decimate(new_mesh("lo", v, q, at), ROCK_TRIS)
    v, q, at = rocks_mesh("lo_r", rubble, n_big, lambda r: 6 if r.size < 0.6 else 14, False)
    q = q[~buried(v[q].mean(1), at["piece"][q[:, 0]].astype(int), pieces)]
    v, q, at = compact(v, q, at)
    lo_r = decimate(new_mesh("lo_r", v, q, at), RUBBLE_TRIS)
    # Clay may only go where a stone of the same bone lies over it: other stones move away.
    cen = cv[cq].mean(1)
    w = clay_weights(cen)
    own = w.argmax(1)
    under = np.zeros(len(cen), bool)
    for bi in np.unique(own):
        k = np.nonzero((own == bi) & (w.max(1) > 0.99))[0]
        under[k] = gap_to_rocks(cen[k], BONE_NAMES[bi]) < -1.7       # deeper than the weather ever cuts into a stone
    v, q, at = compact(cv, cq[~under], {"piece": np.full(len(cv), CLAY_ID, np.float32)})
    lo_c = decimate(new_mesh("lo_c", v, q, at), CLAY_TRIS)
    only(lo, lo_r, lo_c)
    bpy.ops.object.join()
    bone_of = np.array([BONE_NAMES.index(r.bone) for r in pieces] + [0])
    bm = bmesh.new()
    bm.from_mesh(lo.data)
    bmesh.ops.dissolve_degenerate(bm, dist=0.002, edges=bm.edges)
    # The reduction tears a few small slits into the stones. Large openings are the buried backs, which stay open.
    small = [x for x in bm.edges if x.is_boundary]
    torn = len(bmesh.ops.holes_fill(bm, edges=small, sides=12)["faces"])
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bmesh.ops.delete(bm, geom=[x for x in bm.verts if not x.link_faces], context="VERTS")
    log("slits closed: %d" % torn)
    bm.to_mesh(lo.data)
    bm.free()
    soften_spikes(lo, CLAY_ID)
    lo.name = lo.data.name = "SK_Golem"
    v, piece = verts_of(lo), np.rint(attr_of(lo, "piece")).astype(int)
    log("game mesh: %d triangles, %d vertices" % (len(lo.data.polygons), len(v)))

    # --- UVs
    tri = tris_of(lo)
    # Engines cull back faces, so everything must face outwards. The clay is open where stones cover it for good, hence
    # the second test: its faces must look the way its distance field grows.
    earth = tri[piece[tri[:, 0]] == CLAY_ID]
    assert signed_volume(v, earth) > 0, "the clay is inside out"
    cen, fn = v[earth].mean(1), np.cross(v[earth[:, 1]] - v[earth[:, 0]], v[earth[:, 2]] - v[earth[:, 0]])
    grow = np.stack([clay_distance(cen + d) - clay_distance(cen - d) for d in (np.eye(3) * 0.2).astype(np.float32)], 1)
    outward = float(((fn * grow).sum(1) > 0).mean())
    assert outward > 0.97, "clay faces look inwards"
    log("clay: volume %+.0f m3, %.1f%% of its faces look outwards" % (signed_volume(v, earth), 100 * outward))
    uv, key, vis = charts(v, tri, piece, pieces, CLAY_ID)
    # Seams between the charts, then let every chart relax, so nothing is stretched.
    e = np.sort(np.stack([tri, np.roll(tri, -1, 1)], 2).reshape(-1, 2), 1).astype(np.int64)
    code = e[:, 0] * len(v) + e[:, 1]
    order = np.argsort(code, kind="stable")
    same = code[order][1:] == code[order][:-1]
    k3 = np.repeat(key, 3)[order]
    cut = np.unique(code[order][1:][same & (k3[1:] != k3[:-1])])
    ed = np.empty(len(lo.data.edges) * 2, np.int32)
    lo.data.edges.foreach_get("vertices", ed)
    ed = np.sort(ed.reshape(-1, 2), 1).astype(np.int64)
    lo.data.edges.foreach_set("use_seam", np.isin(ed[:, 0] * len(v) + ed[:, 1], cut))
    layer = lo.data.uv_layers.new(name="UVMap")
    _, chart = np.unique(patches(*neighbours(tri), key), return_inverse=True)
    hop = np.stack([chart % 97, chart // 97], 1).astype(np.float32) * 60
    # Relaxing fails now and then on an awkward chart, and one runaway vertex squeezes all the other charts. So: relax,
    # look for charts with absurdly long edges, and repeat without them. They keep their plain projection.
    size3 = np.maximum(np.linalg.norm(v[tri] - np.roll(v[tri], -1, 1), axis=2).max(1), 1e-3)
    area3 = np.linalg.norm(np.cross(v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]]), axis=1) / 2
    bad = np.zeros(int(chart.max()) + 1, bool)
    flat = np.empty(len(tri) * 6, np.float32)
    bpy.context.tool_settings.mesh_select_mode = (False, False, True)
    for _ in range(6):
        layer = lo.data.uv_layers["UVMap"]
        layer.uv.foreach_set("vector", ((uv + hop[:, None]) * 0.01).ravel())
        only(lo)
        lo.data.vertices.foreach_set("select", np.zeros(len(v), bool))
        lo.data.edges.foreach_set("select", np.zeros(len(lo.data.edges), bool))
        lo.data.polygons.foreach_set("select", ~bad[chart])
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.uv.select_all(action="SELECT")
        bpy.ops.uv.unwrap(method="MINIMUM_STRETCH", iterations=12, no_flip=True, fill_holes=True, correct_aspect=False, margin=0.0)
        bpy.ops.object.mode_set(mode="OBJECT")
        lo.data.uv_layers["UVMap"].uv.foreach_get("vector", flat)
        f3 = flat.reshape(-1, 3, 2)
        stretch = np.linalg.norm(f3 - np.roll(f3, -1, 1), axis=2).max(1) / size3
        stretch[~np.isfinite(stretch)] = 1e9
        usual = float(np.median(stretch[~bad[chart]]))
        # A sliver may stretch without harm. A whole chart is lost when an edge is longer than the chart itself.
        worst = np.zeros(len(bad))
        np.maximum.at(worst, chart, stretch * size3 / np.sqrt(np.bincount(chart, area3))[chart])
        new = (worst > 6 * usual) & ~bad
        if not new.any():
            break
        bad |= new
    log("relaxed, %d of %d charts kept their projection" % (bad.sum(), len(bad)))
    # Back to metres, every chart at its own origin: the operator returns tiny numbers, which 32 bits cannot hold next to
    # the large steps that keep the charts apart.
    flat = flat.reshape(-1, 3, 2).astype(float)
    good = ~bad[chart]
    flat *= math.sqrt(area3[good].sum() / uv_area(flat[good]).sum())
    flat[~good] = uv[~good]
    low = np.full((len(bad), 2), np.inf)
    np.minimum.at(low, chart, flat.min(1))
    flat -= low[chart][:, None]
    wide = float(flat.max()) + 5
    flat = flat * vis[:, None, None] + np.stack([chart % 80, chart // 80], 1)[:, None] * wide
    lo.data.uv_layers["UVMap"].uv.foreach_set("vector", (flat / (80 * wide)).astype(np.float32).ravel())
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.pack_islands(rotate=True, rotate_method="CARDINAL", scale=True, margin_method="FRACTION",
                            margin=0.0007, shape_method="CONCAVE")
    bpy.ops.object.mode_set(mode="OBJECT")
    flat = np.empty(len(tri) * 6, np.float32)
    lo.data.uv_layers["UVMap"].uv.foreach_get("vector", flat)
    used = float(uv_area(flat.reshape(-1, 3, 2)).sum())
    log("unwrapped and packed, %d charts fill %.0f%% of the texture" % (len(bad), 100 * used))
    assert used > 0.35 and flat.min() > -1e-4 and flat.max() < 1 + 1e-4, "bad texture layout: %.6f to %.6f" % (flat.min(), flat.max())
    lo.data.uv_layers["UVMap"].uv.foreach_set("vector", np.clip(flat, 0, 1))

    # --- dense mesh
    def cells(r):
        return int(np.clip(math.sqrt(r.area * HI_DENSITY / 6), 10, 190))

    hv, hq, hat = rocks_mesh("hi", pieces, 0, cells, True)
    log("dense boulders")
    ccv, ccq = clay_mesh(0.30 if DRAFT else 0.17)
    ccv, ccav = clay_shape(ccv, True)
    n = len(ccv)
    hq = np.concatenate([hq, ccq + len(hv)])
    hat["piece"] = np.concatenate([hat["piece"], np.full(n, CLAY_ID, np.float32)])
    hat["a1"] = np.concatenate([hat["a1"], np.stack([np.zeros(n), ccav, np.zeros(n)], 1)])
    hat["a2"] = np.concatenate([hat["a2"], np.stack([np.zeros(n), np.zeros(n), np.ones(n)], 1)])
    hv = np.concatenate([hv, ccv])
    hat["rest"] = hv
    hi = new_mesh("hi", hv * 100, hq, hat)
    log("dense mesh: %d vertices" % len(hv))

    # --- bake
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = kind
            prefs.get_devices()
            if any(d.type == kind for d in prefs.devices):
                for d in prefs.devices:
                    d.use = d.type == kind
                scene.cycles.device = "GPU"
                break
        except TypeError:
            continue
    log("device", scene.cycles.device)
    bk = scene.render.bake
    mat, use = make_material()
    hi.data.materials.append(mat)
    use("normal")
    world = bpy.data.worlds.new("w")
    scene.world = world
    world.light_settings.distance = 250.0                     # short: the engine shades the large shapes itself
    hi.data.color_attributes.new("ao", "FLOAT_COLOR", "POINT")
    hi.data.color_attributes.active_color = hi.data.color_attributes["ao"]
    only(hi)
    scene.cycles.samples = 28
    bk.target = "VERTEX_COLORS"
    bpy.ops.object.bake(type="AO")
    # What touches at rest comes apart in motion, so nothing may be baked black. Stones hidden at rest get an even value.
    ao = np.empty(len(hv) * 4, np.float32)
    layer = hi.data.color_attributes["ao"].data
    layer.foreach_get("color", ao)
    ao = ao.reshape(-1, 4)
    which = hat["piece"].astype(int)
    hidden = np.array([r.hidden for r in pieces] + [False])[which]
    floor = np.where(hidden, 0.75, np.where(which == CLAY_ID, 0.34, 0.22))
    ao[:, :3] = (floor + (1 - floor) * ao[:, 0])[:, None]
    layer.foreach_set("color", ao.ravel())
    log("occlusion")

    # Move every piece away from its neighbours, on both meshes alike.
    side = math.ceil(math.sqrt(len(pieces) + 1))
    idx = np.arange(len(pieces) + 1)
    spot = np.stack([idx % side, idx // side, np.zeros(len(idx))], 1) * 26.0
    spot[:-1] -= np.array([r.c for r in pieces])
    spot[-1] = (-60, 0, 0)
    spot = spot.astype(np.float32)
    hi.data.vertices.foreach_set("co", ((hv + spot[hat["piece"].astype(int)]) * 100).ravel())
    hi.data.update()
    lo.data.vertices.foreach_set("co", ((v + spot[piece]) * 100).ravel())
    lo.data.update()
    body = bpy.data.materials.new("M_Body")
    body.use_nodes = True
    lo.data.materials.clear()
    lo.data.materials.append(body)
    tn = body.node_tree.nodes.new("ShaderNodeTexImage")
    body.node_tree.nodes.active = tn
    only(lo, hi)
    bk.target = "IMAGE_TEXTURES"
    bk.use_selected_to_active = True
    bk.cage_extrusion = 70
    bk.max_ray_distance = 320
    bk.margin = 16
    bk.margin_type = "EXTEND"
    bk.normal_space = "TANGENT"
    bk.normal_g = "NEG_Y"                                     # DirectX green
    scene.render.image_settings.file_format = "PNG"
    for name, mode, samples in (("Color", "color", 6), ("Normal", "normal", 6), ("ORM", "orm", 6)):
        img = bpy.data.images.new("T_Golem_" + name, TEX, TEX, alpha=False)
        img.colorspace_settings.name = "sRGB" if name == "Color" else "Non-Color"
        img.generated_color = {"Color": (0.27, 0.25, 0.21, 1), "Normal": (0.5, 0.5, 1, 1), "ORM": (1, 0.85, 0, 1)}[name]
        tn.image = img
        use(mode)
        scene.cycles.samples = samples
        bpy.ops.object.bake(type="NORMAL" if mode == "normal" else "EMIT", use_clear=False)
        img.filepath_raw = os.path.join(OUT, "T_Golem_%s.png" % name)
        img.file_format = "PNG"
        img.save()
        log("baked", name)
    lo.data.vertices.foreach_set("co", (v * 100).ravel())
    lo.data.edges.foreach_set("use_seam", np.zeros(len(lo.data.edges), bool))
    lo.data.update()
    body.node_tree.nodes.remove(tn)
    bpy.data.objects.remove(hi)

    # --- skeleton and weights
    arm = bpy.data.objects.new("Armature", bpy.data.armatures.new("Armature"))
    scene.collection.objects.link(arm)
    only(arm)
    bpy.ops.object.mode_set(mode="EDIT")
    for name, head, parent, tail in BONES:
        b = arm.data.edit_bones.new(name)
        b.head, b.tail = [x * 100 for x in head], [x * 100 for x in tail]
        b.use_connect = False
        b.use_deform = True
        if parent:
            b.parent = arm.data.edit_bones[parent]
    bpy.ops.object.mode_set(mode="OBJECT")
    for name in BONE_NAMES:
        lo.vertex_groups.new(name=name)
    for bi in range(len(BONE_NAMES)):
        ids = np.nonzero((piece < CLAY_ID) & (bone_of[np.minimum(piece, CLAY_ID)] == bi))[0]
        if len(ids):
            lo.vertex_groups[bi].add(ids.tolist(), 1.0, "REPLACE")
    ids = np.nonzero(piece == CLAY_ID)[0]
    w = clay_weights(v[ids])
    for i, row in zip(ids.tolist(), w):
        for bi in np.nonzero(row)[0]:
            lo.vertex_groups[int(bi)].add([i], float(row[bi]), "REPLACE")
    lo.data.attributes.remove(lo.data.attributes["piece"])
    lo.parent = arm
    m = lo.modifiers.new("Armature", "ARMATURE")
    m.object = arm

    only(arm, lo)
    bpy.ops.export_scene.fbx(
        filepath=os.path.join(OUT, "SK_Golem.fbx"), use_selection=True, object_types={"ARMATURE", "MESH"},
        add_leaf_bones=False, bake_anim=False, mesh_smooth_type="FACE", axis_forward="-Z", axis_up="Y",
        apply_unit_scale=True, use_tspace=True, use_triangles=True, use_mesh_modifiers=False, use_metadata=False)
    log("done: %d triangles, height %.2f m, lowest %.3f m, half width %.2f m" % (
        len(lo.data.polygons), v[:, 2].max(), v[:, 2].min(), np.abs(v[:, 1]).max()))


if __name__ == "__main__":
    main()
