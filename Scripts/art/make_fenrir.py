"""Builds Fenrir, the giant wolf: SK_Fenrir.fbx and its three 4096 px textures. Everything is procedural.

Run:  blender -b --factory-startup -P Scripts/art/make_fenrir.py
Out:  Art/Generated/SK_Fenrir.fbx, T_Fenrir_Color.png, T_Fenrir_Normal.png, T_Fenrir_ORM.png

How it works
  1. The body is a signed distance field of anatomical masses, modelled in METRES with the jaw OPEN, then turned into a mesh.
  2. Skin weights come from the masses each vertex belongs to, softened across the surface; the jaw is then closed with them.
  3. Eyes, teeth, tongue and claws are separate small solids in the same mesh.
  4. Fur is tens of thousands of tapered, bent, opaque blades that follow a direction field and take their root's weights.
     Built for a ONE-SIDED material: blades face outwards and carry the shading normal of the skin below them. Where a blade
     can be seen from below (tail, back line, ruff, rump) a separate, reversed blade lies under it, shaded like the outside.
  5. The skin is baked with Cycles; the fur's part of the atlas (one own cell per blade) is painted directly.
"""
import math
import os
import struct
import sys
import time
import zlib

import bpy
import numpy as np
import openvdb
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "Art", "Generated")
NAME = "Fenrir"
TEX = 4096
VOXEL = 0.08            # metres
BODY_TRIS = 46000
FUR_LONG, FUR_SHORT, FUR_UNDER = 36000, 30000, 17500   # blades of five and three triangles, and reversed ones (three)
BODY_UV = 0.62          # the skin's square of the atlas; fur fills the rest
JAW_OPEN = math.radians(24)          # the pose the mouth is modelled in
JAW_PIVOT = np.array([22.0, 0.0, 32.0])
RNG = np.random.default_rng(1307)
T0 = time.time()


def log(*a):
    print("[%6.1fs]" % (time.time() - T0), *a, flush=True)


# ------------------------------------------------------------------------------------------------ skeleton (metres)

def build_bones():
    b = [("root", None, (0, 0, 0), (0, 0, 3)),
         ("pelvis", "root", (-12, 0, 25), (-5, 0, 26)),
         ("spine", "pelvis", (-5, 0, 26), (4, 0, 26)),
         ("chest", "spine", (4, 0, 26), (12, 0, 28)),
         ("neck", "chest", (12, 0, 28), (20, 0, 34)),
         ("head", "neck", (20, 0, 34), (32.5, 0, 33.2)),
         ("jaw", "head", (22, 0, 32), (31.5, 0, 31)),
         ("tail_1", "pelvis", (-16, 0, 25), (-20, 0, 22)),
         ("tail_2", "tail_1", (-20, 0, 22), (-23, 0, 18)),
         ("tail_3", "tail_2", (-23, 0, 18), (-25, 0, 14)),
         ("tail_4", "tail_3", (-25, 0, 14), (-26.5, 0, 9))]
    for s, y in (("_l", 1), ("_r", -1)):
        b += [("upperarm" + s, "chest", (12, 3.4 * y, 19.5), (8.5, 3.6 * y, 13)),
              ("forearm" + s, "upperarm" + s, (8.5, 3.6 * y, 13), (9.5, 3.6 * y, 3.2)),
              ("paw" + s, "forearm" + s, (9.5, 3.6 * y, 3.2), (13, 3.6 * y, 0.8)),
              ("thigh" + s, "pelvis", (-12, 3.2 * y, 22), (-8.5, 3.8 * y, 13.5)),
              ("shin" + s, "thigh" + s, (-8.5, 3.8 * y, 13.5), (-15, 3.6 * y, 7.2)),
              ("hock" + s, "shin" + s, (-15, 3.6 * y, 7.2), (-13, 3.6 * y, 1.2)),
              ("toes" + s, "hock" + s, (-13, 3.6 * y, 1.2), (-9.5, 3.6 * y, 0.6))]
    return b


BONES = build_bones()
BONE_INDEX = {b[0]: i for i, b in enumerate(BONES)}
HEAD_AT = {b[0]: np.array(b[2], float) for b in BONES}


# ------------------------------------------------------------------------------------------------ small maths

def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def dot(a, b):
    return np.sum(a * b, axis=-1)


def pchip(xs, ys, n=400):
    """Monotone cubic through the stations, returned as a fine table for np.interp."""
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    h, d = np.diff(xs), np.diff(ys) / np.diff(xs)
    m = np.zeros_like(ys)
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(xs) - 1):
        if d[i - 1] * d[i] > 0:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    x = np.linspace(xs[0], xs[-1], n)
    i = np.clip(np.searchsorted(xs, x, "right") - 1, 0, len(h) - 1)
    t = (x - xs[i]) / h[i]
    y = ((1 + 2 * t) * (1 - t) ** 2 * ys[i] + t * (1 - t) ** 2 * h[i] * m[i]
         + t * t * (3 - 2 * t) * ys[i + 1] + t * t * (t - 1) * h[i] * m[i + 1])
    return x, y


def value_noise(p, scale, seed=0):
    """Smooth 3D value noise in 0..1 for an (n, 3) array."""
    q = np.asarray(p, float) * scale + 1000.5
    i = np.floor(q).astype(np.int64)
    f = q - i
    f = f * f * (3 - 2 * f)
    out = 0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                h = ((i[:, 0] + dx) * 73856093 ^ (i[:, 1] + dy) * 19349663 ^ (i[:, 2] + dz) * 83492791 ^ seed * 2654435761) & 0xFFFFFFFF
                h = (h ^ (h >> 13)) * 1274126177 & 0xFFFFFFFF
                h = ((h ^ (h >> 16)) & 0xFFFF) / 65535.0
                out = out + h * np.where(dx, f[:, 0], 1 - f[:, 0]) * np.where(dy, f[:, 1], 1 - f[:, 1]) * np.where(dz, f[:, 2], 1 - f[:, 2])
    return out


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


# ------------------------------------------------------------------------------------------------ distance-field masses
# Each mass knows its signed distance (approximate), its bounds and the limb it belongs to.

class Cone:
    """A tapered capsule, optionally flattened sideways."""

    def __init__(self, a, b, ra, rb, k=0.6, limb="axial", flat=1.0):
        self.a, self.b, self.ra, self.rb = np.array(a, float), np.array(b, float), ra, rb
        self.k, self.limb, self.flat = k, limb, flat
        r = max(ra, rb)
        self.lo, self.hi = np.minimum(self.a, self.b) - r, np.maximum(self.a, self.b) + r

    def d(self, x, y, z):
        a, ab = self.a, self.b - self.a
        px, py, pz = x - a[0], y - a[1], z - a[2]
        t = np.clip((px * ab[0] + py * ab[1] + pz * ab[2]) / (ab @ ab), 0, 1)
        qy = (py - t * ab[1]) / self.flat
        q = np.sqrt((px - t * ab[0]) ** 2 + qy ** 2 + (pz - t * ab[2]) ** 2)
        return (q - (self.ra + (self.rb - self.ra) * t)) * min(1.0, self.flat)


class Ball:
    """An ellipsoid; `x` and `z` are its long and upright axes."""

    def __init__(self, c, r, x=(1, 0, 0), z=(0, 0, 1), k=0.6, limb="axial"):
        self.c, self.r, self.k, self.limb = np.array(c, float), np.array(r, float), k, limb
        ax = np.array(x, float) / np.linalg.norm(x)
        ay = np.cross(np.array(z, float), ax)
        ay /= np.linalg.norm(ay)
        self.R = np.array([ax, ay, np.cross(ax, ay)])
        e = np.sqrt(((self.R * self.r[:, None]) ** 2).sum(0))
        self.lo, self.hi = self.c - e, self.c + e

    def d(self, x, y, z):
        p = [x - self.c[0], y - self.c[1], z - self.c[2]]
        q = [r[0] * p[0] + r[1] * p[1] + r[2] * p[2] for r in self.R]
        k0 = np.sqrt(sum((q[i] / self.r[i]) ** 2 for i in range(3)))
        k1 = np.sqrt(sum((q[i] / self.r[i] ** 2) ** 2 for i in range(3)))
        return k0 * (k0 - 1) / np.maximum(k1, 1e-6)


class Loft:
    """Egg-shaped cross-sections along a straight axis. Stations: (t, top, bottom, half width), heights along `up`."""

    def __init__(self, o, axis, stations, n=2.2, wide=0.55, k=0.6, limb="axial"):
        self.o, self.k, self.limb, self.n, self.wide = np.array(o, float), k, limb, n, wide
        self.X = np.array(axis, float) / np.linalg.norm(axis)
        self.Y = np.array([0, 1.0, 0])
        self.Z = np.cross(self.X, self.Y)
        s = np.array(stations, float)
        self.t, self.top = pchip(s[:, 0], s[:, 1])
        self.bot, self.w = pchip(s[:, 0], s[:, 2])[1], pchip(s[:, 0], s[:, 3])[1]
        c = np.array([self.o + self.X * t + self.Z * v + self.Y * w * g for t, u, b, w in s for v in (u, b) for g in (-1, 1)])
        self.lo, self.hi = c.min(0), c.max(0)

    def parts(self, x, y, z):
        px, pz = x - self.o[0], z - self.o[2]
        return px * self.X[0] + pz * self.X[2], np.abs(y - self.o[1]), px * self.Z[0] + pz * self.Z[2]

    def d(self, x, y, z):
        t, v, h = self.parts(x, y, z)
        t, v, h = np.broadcast_arrays(t, v, h)
        top, bot, w = np.interp(t, self.t, self.top), np.interp(t, self.t, self.bot), np.interp(t, self.t, self.w)
        mid = bot + (top - bot) * self.wide
        half = np.where(h > mid, top - mid, mid - bot)
        q = ((v / w) ** self.n + (np.abs(h - mid) / half) ** self.n) ** (1 / self.n)
        d = (q - 1) * np.minimum(w, half)
        over = np.maximum(np.maximum(self.t[0] - t, t - self.t[-1]), 0)
        return np.where(over > 0, np.sqrt(np.maximum(d, 0) ** 2 + over ** 2), d)


class InJaw:
    """A mass given in the closed pose that swings with the open jaw."""
    INV = rot_y(-JAW_OPEN)

    def __init__(self, m):
        self.m, self.k, self.limb = m, m.k, "jaw"
        c = np.array([[a, b, c] for a in (m.lo[0], m.hi[0]) for b in (m.lo[1], m.hi[1]) for c in (m.lo[2], m.hi[2])])
        c = (c - JAW_PIVOT) @ rot_y(JAW_OPEN).T + JAW_PIVOT
        self.lo, self.hi = c.min(0), c.max(0)

    @classmethod
    def to_closed(cls, x, z):
        i, p = cls.INV, JAW_PIVOT
        return (i[0, 0] * (x - p[0]) + i[0, 2] * (z - p[2]) + p[0], i[2, 0] * (x - p[0]) + i[2, 2] * (z - p[2]) + p[2])

    def d(self, x, y, z):
        xc, zc = self.to_closed(x, z)
        return self.m.d(xc, y, zc)


EYE = np.array([25.30, 1.62, 34.85])
EYE_R = 0.56
GAZE = np.array([0.80, 0.58, 0.02]) / np.linalg.norm([0.80, 0.58, 0.02])
LIP = 31.75             # height of the closed mouth line
LIP_LINE = [(24.2, 2.00), (25.2, 1.86), (26.2, 1.72), (27.4, 1.58), (28.8, 1.46), (30.2, 1.28), (31.2, 1.06)]   # (x, y) along the middle of the upper lip
PAW_TOES = [(-1.35, -0.55), (-0.5, 0.0), (0.5, 0.0), (1.35, -0.55)]      # (sideways, back) of the four toes


def body_masses():
    """The wolf's skin (no fur), y >= 0 half; everything is mirrored later."""
    m = []
    # trunk: deep narrow chest, tucked belly, sloping croup
    m.append(Loft((0, 0, 0), (1, 0, 0), [
        (-17.4, 25.4, 22.8, 1.0), (-15.5, 26.5, 20.6, 2.3), (-12, 27.7, 19.2, 3.0), (-8, 28.0, 19.0, 2.9), (-4, 27.8, 17.9, 3.15),
        (0, 27.9, 16.1, 3.6), (4, 28.8, 14.8, 3.85), (7.0, 29.35, 14.3, 3.8), (11, 28.5, 14.6, 3.4), (14, 28.0, 16.6, 2.8),
        (16.6, 26.0, 19.8, 1.7)], n=2.25, wide=0.58, k=0.5))
    # neck, rising towards the skull
    ax = np.array([20.5 - 9.0, 0, 34.2 - 25.6])
    m.append(Loft((9.0, 0, 25.6), ax, [(0, 3.1, -5.0, 3.5), (3, 3.3, -5.2, 3.65), (8, 3.8, -5.4, 3.7), (12, 3.4, -4.8, 3.4), (14.4, 2.6, -3.5, 2.7)],
                  n=2.1, wide=0.5, k=1.6))
    # skull and upper muzzle; the upper lip hangs over the jaw like a curtain
    lip = LIP - 0.40
    m.append(Loft((0, 0, 0), (1, 0, 0), [
        (18.0, 35.9, 31.4, 1.8), (19.6, 37.0, 30.5, 2.8), (21.5, 37.45, 30.3, 3.15), (23.2, 37.25, 30.9, 3.0), (24.3, 36.85, lip, 2.55),
        (25.2, 36.05, lip - .10, 2.08), (26.0, 35.2, lip - .05, 1.90), (26.8, 34.82, lip, 1.78), (28.0, 34.62, lip, 1.64), (29.5, 34.48, lip, 1.50),
        (31.0, 34.22, lip + .05, 1.28), (32.1, 33.86, lip + .35, 0.92), (32.7, 33.4, LIP + .45, 0.52)], n=2.8, wide=0.42, k=0.6, limb="head"))
    m.append(Ball((22.7, 2.0, 33.2), (2.4, 1.40, 1.6), x=(1, -0.12, 0.1), k=0.9, limb="head"))         # cheek muscle
    m.append(Ball((20.2, 2.35, 32.7), (2.1, 1.65, 2.5), x=(1, -0.25, 0.15), k=1.2, limb="head"))        # the flesh under the cheek ruff
    m.append(Cone((21.8, 2.80, 33.9), (25.7, 1.85, 33.7), 0.5, 0.36, k=0.6, limb="head"))               # cheekbone
    m.append(Cone((23.5, 1.95, 36.05), (25.75, 1.32, 35.50), 0.55, 0.36, k=0.6, limb="head"))           # brow, hooding the eye
    m.append(Ball((32.45, 0, 33.3), (0.56, 0.60, 0.54), k=0.30, limb="head"))                           # nose
    # side walls of the upper lip: a closed curtain that overlaps the lower lip on its outside
    for (xa, ya), (xb, yb) in zip(LIP_LINE[:-1], LIP_LINE[1:]):
        za, zb = 0.10 * max(0, xa - 28.5), 0.10 * max(0, xb - 28.5)
        for dz, r in ((-0.20, 0.20), (0.10, 0.25), (0.50, 0.27)):
            m.append(Cone((xa, ya, LIP + dz + za), (xb, yb, LIP + dz + zb), r, r, k=0.25, limb="head"))
    # lower jaw
    m.append(InJaw(Loft((0, 0, 0), (1, 0, 0), [
        (20.8, 32.4, 30.3, 1.5), (22.5, 32.0, 29.45, 2.10), (24.5, LIP + .35, 29.30, 1.86), (26, LIP + .30, 29.5, 1.58), (27.5, LIP + .20, 29.78, 1.38),
        (29.5, LIP + .15, 30.12, 1.14), (31.0, LIP + .08, 30.32, 0.96), (31.85, LIP - .12, 30.62, 0.55)], n=3.0, wide=0.6, k=0.45)))
    # shoulder blade, forelimb
    s = "arm"
    m.append(Ball((9.6, 2.55, 24.4), (4.9, 1.05, 2.2), x=(0.42, 0.12, -0.9), z=(1, 0, 0.45), k=1.1, limb=s))
    m.append(Cone((12.2, 3.2, 20.0), (8.7, 3.7, 13.6), 1.75, 1.25, k=1.0, limb=s, flat=0.85))
    m.append(Ball((8.6, 3.4, 17.4), (3.3, 1.15, 1.9), x=(0.3, 0, 1), z=(1, 0, 0), k=0.9, limb=s))
    m.append(Cone((8.6, 3.6, 13.0), (9.35, 3.6, 8.0), 1.36, 0.88, k=0.6, limb=s, flat=0.85))
    m.append(Cone((9.35, 3.6, 8.0), (9.5, 3.6, 3.4), 0.88, 0.76, k=0.5, limb=s, flat=0.9))
    m.append(Cone((7.35, 3.6, 13.7), (8.6, 3.6, 12.2), 0.55, 0.7, k=0.6, limb=s))                       # point of the elbow
    m.append(Ball((9.55, 3.6, 3.5), (0.84, 0.90, 1.1), k=0.6, limb=s))                                   # wrist
    m.append(Cone((9.6, 3.6, 3.0), (10.7, 3.6, 1.5), 0.80, 0.98, k=0.6, limb=s))
    m.append(Ball((8.85, 3.6, 2.8), (0.26, 0.34, 0.42), k=0.3, limb=s))                                   # carpal pad
    paw(m, 10.4, 12.42, s)
    # hind limb
    s = "leg"
    m.append(Cone((-12.6, 2.2, 23.6), (-8.7, 3.6, 14.4), 2.55, 1.45, k=1.3, limb=s, flat=0.72))
    m.append(Cone((-15.2, 2.3, 22.2), (-11.0, 3.7, 13.2), 1.75, 1.0, k=1.2, limb=s, flat=0.75))
    m.append(Cone((-9.6, 2.6, 21.4), (-8.4, 3.7, 14.0), 1.4, 1.1, k=1.2, limb=s, flat=0.7))
    m.append(Ball((-8.3, 3.8, 13.6), (1.15, 1.05, 1.25), k=0.6, limb=s))                                # knee
    m.append(Cone((-8.8, 3.8, 13.3), (-14.7, 3.6, 7.5), 1.25, 0.72, k=0.6, limb=s, flat=0.85))
    m.append(Ball((-10.6, 3.72, 12.0), (2.5, 0.95, 1.25), x=(-0.72, 0, -0.69), z=(-0.69, 0, 0.72), k=0.7, limb=s))
    m.append(Cone((-11.8, 3.7, 12.4), (-15.7, 3.6, 8.3), 0.5, 0.42, k=0.5, limb=s))                     # Achilles tendon
    m.append(Ball((-15.35, 3.6, 7.75), (0.62, 0.62, 0.95), x=(1, 0, 0.3), k=0.5, limb=s))               # heel bone
    m.append(Cone((-14.95, 3.6, 7.0), (-13.4, 3.6, 2.0), 0.74, 0.70, k=0.5, limb=s, flat=0.88))
    m.append(Cone((-13.4, 3.6, 2.0), (-12.3, 3.6, 1.35), 0.8, 0.95, k=0.5, limb=s))
    paw(m, -12.1, -10.08, s)
    # tail
    for a, b, ra, rb in (((-15.6, 0, 25.0), (-20, 0, 22), 1.25, 1.45), ((-20, 0, 22), (-23, 0, 18), 1.45, 1.65),
                         ((-23, 0, 18), (-25, 0, 14), 1.65, 1.35), ((-25, 0, 14), (-26.3, 0, 10.1), 1.35, 0.22)):
        m.append(Cone(a, b, ra, rb, k=0.6, limb="tail"))
    # ear: a thick rounded plate on a broad base, hollowed later. Stations: (height, half thickness, -, half width)
    m.append(Loft((20.75, 2.05, 36.15), (-0.10, 0, 1), [(-0.6, 0.95, -0.95, 1.62), (0.5, 0.72, -0.72, 1.60), (1.4, 0.54, -0.54, 1.42), (2.2, 0.42, -0.42, 1.12),
                                                       (3.0, 0.32, -0.32, 0.78), (3.55, 0.25, -0.25, 0.46), (3.80, 0.18, -0.18, 0.26), (3.93, 0.08, -0.08, 0.07)], n=2.0, wide=0.5, k=0.8, limb="ear"))
    return m


def paw(m, back, front, limb):
    """Big spreading foot: four arched toes, pads flat on the ground."""
    for side, setback in PAW_TOES:
        y, f, b = 3.6 + side, front + setback * 0.9, back + setback * 0.4
        m.append(Cone((b + .1, 3.6 + side * 0.50, 1.5), ((b + f) / 2 + .25, y, 1.35), 0.62, 0.58, k=0.20, limb=limb))
        m.append(Cone(((b + f) / 2 + .25, y, 1.35), (f, y, 0.62), 0.57, 0.47, k=0.09, limb=limb))
        m.append(Ball((f - .1, y, 0.28), (0.62, 0.42, 0.40), k=0.12, limb=limb))                         # toe pad
    m.append(Ball((back + .35, 3.6, 0.42), (0.95, 1.05, 0.6), k=0.15, limb=limb))                        # main pad


class Ear:
    """Wraps the ear loft: turned 38 degrees outward and leaned a little sideways."""

    def __init__(self, loft):
        self.m, self.k, self.limb = loft, loft.k, "head"
        c = loft.o
        self.c = c
        a = math.radians(38)
        # local: width runs along `side`, thickness along `face`
        self.up = unit(np.array([-0.10, 0.17, 1.0]))
        face = np.array([math.cos(a), math.sin(a), 0.0])
        self.face = unit(face - self.up * (face @ self.up))
        self.side = np.cross(self.up, self.face)
        self.lo, self.hi = c - np.array([2.0, 2.0, .9]), c + np.array([2.0, 2.5, 4.4])

    def local(self, x, y, z):
        p = [x - self.c[0], y - self.c[1], z - self.c[2]]
        return [v[0] * p[0] + v[1] * p[1] + v[2] * p[2] for v in (self.up, self.side, self.face)]

    def half_width(self, u):
        return np.interp(u, self.m.t, self.m.w)

    def d(self, x, y, z):
        u, s, f = self.local(x, y, z)
        f = f + 0.22 * s * s                      # curl the edges forward
        l = self.m
        w = np.interp(u, l.t, l.w)
        th = np.interp(u, l.t, l.top)
        q = np.sqrt((s / w) ** 2 + (f / th) ** 2)
        d = (q - 1) * th
        over = np.maximum(np.maximum(l.t[0] - u, u - l.t[-1]), 0)
        return np.where(over > 0, np.sqrt(np.maximum(d, 0) ** 2 + over ** 2), d) * 0.9


def mouth_cavity(x, y, z):
    """Negative inside the open mouth (a wedge between palate and jaw floor with lips left around it)."""
    xj, zj = InJaw.to_closed(x, z)
    y = np.abs(y)
    w_up = np.interp(x, [22.5] + [p[0] for p in LIP_LINE] + [31.8], [1.0] + [p[1] - 0.10 for p in LIP_LINE] + [0.55])
    w_lo = np.interp(xj, [22.5, 24.5, 27, 29.5, 31, 31.4], [0.9, 1.36, 0.98, 0.76, 0.58, 0.35])
    roof = np.interp(x, [22.5, 25, 28, 31, 31.7], [32.7, 33.0, 32.75, 32.5, 32.2]) - 0.30 * (y / w_up) ** 2
    floor = np.interp(xj, [22.5, 25, 28, 31, 31.5], [31.3, 30.75, 30.9, 31.1, 31.4]) + 0.3 * (y / w_lo) ** 2
    up = np.maximum.reduce([np.broadcast_to(v, np.broadcast(x, y, z).shape) for v in (y - w_up, z - roof, 31.0 - z, x - 31.8)])
    lo = np.maximum.reduce([np.broadcast_to(v, np.broadcast(x, y, z).shape) for v in (y - w_lo, floor - zj, zj - LIP - 0.15, xj - 31.45)])
    mid = np.maximum.reduce([np.broadcast_to(v, np.broadcast(x, y, z).shape) for v in (y - w_up, z - LIP, LIP - zj)])
    return np.maximum(np.minimum(np.minimum(up, lo), mid), 25.0 - x)


def smin(a, b, k):
    h = np.maximum(k - np.abs(a - b), 0) / k
    return np.minimum(a, b) - h * h * k * 0.25


def smax(a, b, k):
    return -smin(-a, -b, k)


def ear_notch(u, sd):
    """Negative inside the torn V: its point lies well inside the ear, its mouth at the rim."""
    deep = sd - 0.70
    return np.maximum(np.abs(u - 2.25 - 0.30 * deep) - 0.62 * deep, -deep) * 0.9


def build_field(masses):
    lo, hi = np.array([-28.0, 0.0, -0.6]), np.array([34.2, 7.2, 41.2])
    n = np.ceil((hi - lo) / VOXEL).astype(int) + 1
    ax = [(lo[i] + VOXEL * np.arange(n[i])).astype(np.float32) for i in range(3)]
    D = np.full(n, 2.0, np.float32)

    def block(a, b, pad):
        s = []
        for i in range(3):
            j0 = max(0, int((a[i] - pad - lo[i]) / VOXEL))
            j1 = min(n[i], int((b[i] + pad - lo[i]) / VOXEL) + 2)
            s.append(slice(j0, max(j1, j0 + 1)))
        return tuple(s), ax[0][s[0]][:, None, None], ax[1][s[1]][None, :, None], ax[2][s[2]][None, None, :]

    for m in masses:
        s, x, y, z = block(m.lo, m.hi, m.k + 0.4)
        d = np.minimum(np.broadcast_to(m.d(x, y, z), D[s].shape), 2.0)
        D[s] = smin(D[s], d.astype(np.float32), m.k)

    # hollow of the ear
    ear = next(m for m in masses if isinstance(m, Ear))
    s, x, y, z = block(ear.lo, ear.hi, 0.3)
    u, sd, f = ear.local(x, y, z)
    q = np.sqrt(((u - 1.75) / 1.55) ** 2 + (sd / np.maximum(ear.half_width(u) - 0.24, 0.12)) ** 2 + ((f + 0.16 * sd * sd - 0.62) / 0.86) ** 2)
    D[s] = smax(D[s], (-(q - 1) * 0.5).astype(np.float32), 0.15)
    # eye: lids around an almond opening
    s, x, y, z = block(EYE - 1.6, EYE + 1.6, 0.2)
    p = [x - EYE[0], y - EYE[1], z - EYE[2]]
    r = np.sqrt(p[0] ** 2 + p[1] ** 2 + p[2] ** 2)
    D[s] = smin(D[s], (r - EYE_R - 0.17).astype(np.float32), 0.35)
    slit = unit(np.cross(np.array([0, 0, 1.0]), GAZE) + np.array([0, 0, 0.34]))       # outer corner higher
    lift = np.cross(GAZE, slit)
    a, b, c = [v[0] * p[0] + v[1] * p[1] + v[2] * p[2] for v in (slit, lift, GAZE)]
    almond = np.sqrt((a / 0.56) ** 2 + ((b + 0.02) / np.where(b > -0.02, 0.20, 0.24)) ** 2) - 1       # flat upper lid, rounder lower
    almond = np.maximum(almond * 0.24, -c + 0.05)
    D[s] = smax(D[s], (-almond).astype(np.float32), 0.10)
    D[s] = smax(D[s], (EYE_R - 0.03 - r).astype(np.float32), 0.02)                      # room for the ball
    # nostrils, comma shaped
    s, x, y, z = block(np.array([32, 0, 32.6]), np.array([33.3, 1, 33.8]), 0.2)
    q = np.sqrt(((x - 33.0) / 0.36) ** 2 + ((y - 0.25) / 0.14) ** 2 + ((z - 33.26 - 0.25 * (y - .25)) / 0.16) ** 2)
    q2 = np.sqrt(((x - 32.82) / 0.42) ** 2 + ((y - 0.45) / 0.22) ** 2 + ((z - 33.16 + 0.5 * (y - .3)) / 0.075) ** 2)
    q3 = np.sqrt(((x - 33.05) / 0.22) ** 2 + (y / 0.045) ** 2 + ((z - 32.75) / 0.5) ** 2)
    D[s] = smax(D[s], (-(np.minimum(np.minimum(q, q2), q3) - 1) * 0.13).astype(np.float32), 0.08)
    # mouth
    s, x, y, z = block(np.array([22, 0, 25.0]), np.array([33, 2.2, 33.4]), 0.1)
    D[s] = smax(D[s], (-mouth_cavity(x, y, z)).astype(np.float32), 0.10)
    # flat soles
    s, x, y, z = block(np.array([-28, 0, -0.6]), np.array([34, 7.2, 0.8]), 0)
    D[s] = smax(D[s], np.broadcast_to(0.02 - z, D[s].shape).astype(np.float32), 0.12)

    full = np.concatenate([D[:, :0:-1], D], axis=1)
    org = np.array([lo[0], -ax[1][-1], lo[2]])
    # one old wound changes the outline: a V torn out of the outer rim of the left ear
    i0 = ((np.array([18.0, 1.0, 36.5]) - org) / VOXEL).astype(int)
    i1 = ((np.array([22.8, 5.2, 40.6]) - org) / VOXEL).astype(int)
    sl = tuple(slice(a, b) for a, b in zip(i0, i1))
    x, y, z = np.meshgrid(*[org[i] + VOXEL * np.arange(i0[i], i1[i]) for i in range(3)], indexing="ij", sparse=True)
    full[sl] = smax(full[sl], (-ear_notch(*ear.local(x, y, z)[:2])).astype(np.float32), 0.16)
    return full, org


def mesh_from_field(field, org):
    g = openvdb.FloatGrid(2.0)
    g.copyFromArray(field)
    pts, tris, quads = g.convertToPolygons(isovalue=0.0, adaptivity=0.0)
    pts = pts * VOXEL + org
    # keep the largest shell only
    par = np.arange(len(pts))
    e = np.concatenate([quads[:, [0, 1]], quads[:, [1, 2]], quads[:, [2, 3]]])
    while True:
        lo = np.minimum(par[e[:, 0]], par[e[:, 1]])
        new = par.copy()
        np.minimum.at(new, e[:, 0], lo)
        np.minimum.at(new, e[:, 1], lo)
        new = new[new]
        new = new[new]
        if (new == par).all():
            break
        par = new
    ids, cnt = np.unique(par, return_counts=True)
    keep = par == ids[cnt.argmax()]
    remap = np.cumsum(keep) - 1
    return pts[keep], remap[quads[keep[quads].all(1)]]


def new_mesh_object(name, verts, faces):
    me = bpy.data.meshes.new(name)
    me.from_pydata([], [], [])
    faces = np.asarray(faces)
    k = faces.shape[1]
    me.vertices.add(len(verts))
    me.vertices.foreach_set("co", np.asarray(verts, np.float32).ravel())
    me.loops.add(faces.size)
    me.loops.foreach_set("vertex_index", faces.astype(np.int32).ravel())
    me.polygons.add(len(faces))
    me.polygons.foreach_set("loop_start", np.arange(0, faces.size, k, dtype=np.int32))
    me.update(calc_edges=True)
    me.validate()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def activate(ob):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob


def mesh_arrays(me):
    v = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", v)
    n = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("normal", n)
    f = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", f)
    return v.reshape(-1, 3).astype(float), n.reshape(-1, 3).astype(float), f.reshape(-1, 3)


def decimate(verts, quads):
    ob = new_mesh_object("Body", verts, quads)
    # detail importance: the head, ears and paws keep more triangles than fur-covered trunk
    p = verts
    w = np.full(len(p), 1.0)
    w[(p[:, 0] > 19) & (p[:, 2] > 25)] = 0.30
    w[(p[:, 0] > 24.0) & (p[:, 2] > 25)] = 0.12
    w[(p[:, 0] > 18) & (p[:, 2] > 37.6)] = 0.05                          # ears
    w[p[:, 2] < 3.0] = 0.20
    near = np.linalg.norm(np.c_[p[:, 0], np.abs(p[:, 1]), p[:, 2]] - EYE, axis=1) < 1.3
    w[near] = 0.02
    vg = ob.vertex_groups.new(name="d")
    for val in np.unique(w):
        vg.add(np.nonzero(w == val)[0].tolist(), float(val), "REPLACE")
    activate(ob)
    md = ob.modifiers.new("t", "TRIANGULATE")
    bpy.ops.object.modifier_apply(modifier=md.name)
    md = ob.modifiers.new("d", "DECIMATE")
    md.ratio = BODY_TRIS / len(ob.data.polygons)
    md.vertex_group, md.vertex_group_factor = "d", 4.0
    md.use_collapse_triangulate = True
    bpy.ops.object.modifier_apply(modifier=md.name)
    ob.vertex_groups.clear()
    v, _, f = mesh_arrays(ob.data)
    bpy.data.objects.remove(ob)
    return v, f


# ------------------------------------------------------------------------------------------------ skin weights

def chain(p, names, joints, widths):
    """Weights along a chain of bones: each hand-over lies across the joint, on the plane that halves the bend."""
    out = np.zeros((len(p), len(BONES)))
    rest = np.ones(len(p))
    for i in range(1, len(names)):
        a, b, c = joints[i - 1], joints[i], joints[i + 1]
        n = unit(unit(b - a) + unit(c - b))
        f = smoothstep(-widths[i - 1], widths[i - 1], (p - b) @ n)
        out[:, BONE_INDEX[names[i - 1]]] += rest * (1 - f)
        rest = rest * f
    out[:, BONE_INDEX[names[-1]]] += rest
    return out


def skin_weights(v, f, masses):
    limbs = ["axial", "head", "jaw", "tail", "arm", "leg"]
    ay = np.abs(v[:, 1])
    d = np.full((len(v), len(limbs)), 9.0)
    for m in masses:
        i = limbs.index(m.limb)
        d[:, i] = np.minimum(d[:, i], m.d(v[:, 0], ay, v[:, 2]))
    # the trunk owns the tops of the limbs so that shoulder and hip slide under one hide
    d[:, 4] += smoothstep(18.5, 23.5, v[:, 2]) * 2.2
    d[:, 5] += smoothstep(20.5, 24.5, v[:, 2]) * 2.2
    d[:, 3] += smoothstep(-17.5, -15.5, v[:, 0]) * 2.0
    limb = np.eye(len(limbs))[d.argmin(1)]
    ax = limb[:, 0] + limb[:, 1]
    member = np.stack([ax, limb[:, 2], limb[:, 3], limb[:, 4], limb[:, 5]], 1)

    e = np.unique(np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1), axis=0)
    el = 1 / np.maximum(np.linalg.norm(v[e[:, 0]] - v[e[:, 1]], axis=1), 0.05)
    a, b = np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]]
    ww = np.r_[el, el]
    tot = np.bincount(a, ww, len(v))
    # a wide hand-over at hip and shoulder, a tight one at the corner of the mouth so that the lips really meet
    soft = np.where((v[:, 0] > 20.5) & (v[:, 2] > 24), 0.16, 0.7)[:, None]
    for _ in range(90):
        avg = np.stack([np.bincount(a, ww * member[b, i], len(v)) for i in range(member.shape[1])], 1) / tot[:, None]
        member += soft * (avg - member)
    # the midline of chest, belly and groin belongs to the trunk alone, or left and right legs would shear it apart
    # and the flank between elbow and knee is only lightly pulled along, or a deep crouch would swallow its hair
    mid = smoothstep(0.15, 1.7, ay)
    keep = np.stack([mid * (1 - 0.8 * smoothstep(6.0, 2.5, v[:, 0]) * smoothstep(13.8, 16.0, v[:, 2])),
                     mid * (1 - 0.8 * smoothstep(-8.6, -4.6, v[:, 0]) * smoothstep(14.6, 17.0, v[:, 2]))], 1)
    member[:, 0] += (member[:, 3:] * (1 - keep)).sum(1)
    member[:, 3:] *= keep
    H = HEAD_AT
    trunk = chain(v, ["pelvis", "spine", "chest", "neck", "head"],
                  [H["pelvis"], H["spine"], H["chest"], H["neck"], H["head"], np.array([28.0, 0, 34])], [4.0, 4.2, 3.6, 2.6])
    tail = chain(v, ["pelvis", "tail_1", "tail_2", "tail_3", "tail_4"],
                 [H["pelvis"], H["tail_1"], H["tail_2"], H["tail_3"], H["tail_4"], np.array([-26.5, 0, 9])], [1.6, 1.7, 1.6, 1.4])
    W = member[:, [0]] * trunk + member[:, [2]] * tail
    W[:, BONE_INDEX["jaw"]] += member[:, 1]
    left = v[:, 1] > 0
    for s, side in (("_l", left), ("_r", ~left)):
        sg = np.array([1, 1 if s == "_l" else -1, 1])
        arm = chain(v, ["upperarm" + s, "forearm" + s, "paw" + s],
                    [H["upperarm" + s], H["forearm" + s], H["paw" + s], np.array([13, 3.6, 0.8]) * sg], [1.7, 0.9])
        leg = chain(v, ["thigh" + s, "shin" + s, "hock" + s, "toes" + s],
                    [H["thigh" + s], H["shin" + s], H["hock" + s], H["toes" + s], np.array([-9.5, 3.6, 0.6]) * sg], [1.7, 0.95, 0.7])
        W += (member[:, [3]] * arm + member[:, [4]] * leg) * side[:, None]
    return limit4(W)


def limit4(W):
    W = np.maximum(W, 0)
    cut = np.sort(W, 1)[:, -4][:, None]
    W = np.where(W >= np.maximum(cut, 0.01), W, 0)
    order = np.argsort(-W, 1)[:, 4:]
    np.put_along_axis(W, order, 0, 1)
    return W / W.sum(1, keepdims=True)


def close_jaw(v, wj):
    """Undo the open pose with the same skinning the game will use, so opening the jaw gives the modelled mouth back."""
    R = rot_y(JAW_OPEN)
    M = wj[:, None, None] * R + (1 - wj)[:, None, None] * np.eye(3)
    return np.linalg.solve(M, (v - JAW_PIVOT)[..., None])[..., 0] + JAW_PIVOT


# ------------------------------------------------------------------------------------------------ small solids

class Parts:
    """Collects the skin mesh plus eyes, teeth, tongue and claws with their weights and material kinds."""
    KINDS = ["leather", "flesh", "tooth", "claw", "eye"]

    def __init__(self):
        self.v, self.f, self.w, self.kind, self.loc, self.n = [], [], [], [], [], 0

    def add(self, v, f, w, kind, loc=None):
        if isinstance(w, str):
            t = np.zeros((len(v), len(BONES)))
            t[:, BONE_INDEX[w]] = 1
            w = t
        if isinstance(kind, str):
            k = np.zeros((len(v), len(self.KINDS)))
            k[:, self.KINDS.index(kind)] = 1
            kind = k
        self.v.append(v)
        self.f.append(np.asarray(f) + self.n)
        self.w.append(w)
        self.kind.append(kind)
        self.loc.append(np.zeros((len(v), 3)) if loc is None else loc)
        self.n += len(v)

    def done(self):
        return [np.concatenate(x) for x in (self.v, self.f, self.w, self.kind, self.loc)]


def tube(path, radii, sides=8, flat=1.0, up=(0, 1, 0), cap=True):
    """Triangulated tube along a path; radius 0 at the end gives a point. Returns verts, faces, t along the length."""
    path, radii = np.asarray(path, float), np.asarray(radii, float)
    tan = unit(np.gradient(path, axis=0))
    s = unit(np.asarray(up, float) - tan * (tan @ np.asarray(up, float))[:, None])
    o = np.cross(tan, s)
    a = np.arange(sides) / sides * 2 * math.pi
    ring = path[:, None] + radii[:, None, None] * (np.cos(a)[None, :, None] * s[:, None] + np.sin(a)[None, :, None] * o[:, None] * flat)
    n = len(path)
    v = ring.reshape(-1, 3)
    i, j = np.meshgrid(np.arange(n - 1), np.arange(sides), indexing="ij")
    q = np.stack([i * sides + j, i * sides + (j + 1) % sides, (i + 1) * sides + (j + 1) % sides, (i + 1) * sides + j], -1).reshape(-1, 4)
    f = np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]])
    t = np.repeat(np.arange(n) / (n - 1), sides)
    if cap:
        v = np.concatenate([v, path[[0, -1]]])
        k = np.arange(sides)
        f = np.concatenate([f, np.stack([np.full(sides, n * sides), (k + 1) % sides, k], 1),
                            np.stack([np.full(sides, n * sides + 1), (n - 1) * sides + k, (n - 1) * sides + (k + 1) % sides], 1)])
        t = np.r_[t, 0, 1]
    c = v[f]
    if np.sum(np.einsum("ij,ij->i", np.cross(c[:, 0], c[:, 1]), c[:, 2])) and \
            np.einsum("ij,ij->i", np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]), c.mean(1) - path.mean(0)).sum() < 0:
        f = f[:, ::-1]
    return v, f, t


def curved(a, b, bend, r, n=7, tip=0.04, sharp=0.5):
    t = np.linspace(0, 1, n)[:, None]
    p = np.array(a) * (1 - t) + np.array(b) * t + np.array(bend) * (4 * t * (1 - t))
    rad = r * np.sqrt(np.clip(1 - t[:, 0] ** 1.8, 0, 1)) ** (2 * sharp) + tip * t[:, 0]
    return p, rad


def add_solids(parts):
    for sg in (1, -1):
        S = np.array([1, sg, 1])
        # eyeball
        g, up = GAZE * S, np.array([0, 0, 1.0])
        s = unit(np.cross(up, g))
        u = np.cross(g, s)
        th = np.linspace(0, math.pi * 0.62, 13)
        ring = np.array([[math.sin(t) * math.cos(q), math.sin(t) * math.sin(q), math.cos(t)] for t in th[1:]
                         for q in np.arange(24) / 24 * 2 * math.pi])
        loc = np.concatenate([[[0, 0, 1.0]], ring])
        r = EYE_R * (1 + 0.05 * smoothstep(0.80, 0.95, loc[:, 2]))[:, None]          # slight cornea bulge
        v = EYE * S + r * (loc[:, [0]] * s + loc[:, [1]] * u + loc[:, [2]] * g)
        f = [[0, 1 + q, 1 + (q + 1) % 24] for q in range(24)]
        for i in range(11):
            for q in range(24):
                a, b = 1 + i * 24 + q, 1 + i * 24 + (q + 1) % 24
                f += [[a, a + 24, b + 24], [a, b + 24, b]]
        parts.add(v, f, "head", "eye", loc)
        # teeth, given in the closed pose: upper fangs sit just outside and behind the lower ones
        def tooth(a, b, bend, r, bone, sides=8, flat=1.0, sharp=0.7):
            p, rad = curved(np.array(a) * S, np.array(b) * S, np.array(bend) * S, r, 7, 0.025, sharp)
            v, f, t = tube(p, rad, sides, flat)
            parts.add(v, f, bone, "tooth", np.stack([t, t, t], 1))
        tooth((30.35, 0.76, 32.6), (30.08, 0.72, 30.52), (0.20, 0.03, 0), 0.27, "head", 10, 1.2)   # its tip rests in a pocket of the lower lip
        tooth((30.72, 0.52, 31.05), (31.02, 0.62, 32.35), (0.12, 0.04, 0), 0.21, "jaw", 10, 1.15)
        for i, (x, y) in enumerate(((31.62, 0.13), (31.55, 0.34), (31.34, 0.54))):
            tooth((x, y, 32.35), (x - 0.02, y, 31.70 - 0.05 * i), (0.05, 0, 0), 0.11 + 0.02 * i, "head", 6)
        for i, (x, y) in enumerate(((31.28, 0.10), (31.25, 0.27), (31.14, 0.43))):
            tooth((x, y, 31.2), (x + 0.03, y, 31.85), (0.03, 0, 0), 0.09, "jaw", 6)
        for x, y, h, r in ((29.35, .94, .50, .17), (28.55, .97, .62, .22), (27.75, 1.02, .70, .26), (26.85, 1.06, .92, .32), (26.0, 1.14, .50, .26)):
            tooth((x, y + .06, 32.65), (x - .10, y + .04, 31.82 - h * .85), (0.04, 0, 0), r * 0.8, "head", 8, 1.75, 0.95)
        for x, y, h, r in ((29.7, .54, .40, .15), (28.95, .57, .52, .20), (28.15, .63, .62, .24), (27.25, .72, .80, .30), (26.25, .90, .85, .34), (25.55, 1.02, .62, .32)):
            tooth((x, y, 31.05), (x - .05, y + .02, 31.45 + h * .75), (0.04, 0, 0), r * 0.78, "jaw", 8, 1.75, 0.95)
        # claws
        for bone, front in (("paw", 12.42), ("toes", -10.08)):
            for side, back in PAW_TOES:
                x, y = front + back * 0.9, 3.6 + side
                p, rad = curved(np.array([x + .15, y, 0.78]) * S, np.array([x + .80, y, 0.10]) * S, np.array([0.10, 0, 0.15]) * S, 0.185, 7, 0.03)
                v, f, t = tube(p, rad, 7, 1.25)
                parts.add(v, f, bone + ("_l" if sg > 0 else "_r"), "claw", np.stack([t, t, t], 1))
    # tongue: a flat trough with a groove, lying on the jaw floor
    n, k = 16, 12
    t = np.linspace(0, 1, n)
    x = 23.6 + 7.0 * t
    half = np.interp(t, [0, .3, .7, .92, 1], [0.80, 0.74, 0.58, 0.40, 0.08])
    top = np.interp(t, [0, .2, .6, 1], [31.55, 31.62, 31.52, 31.55])
    vs = []
    for i in range(n):
        for j in range(k):
            a = j / k * 2 * math.pi
            c, s = math.cos(a), math.sin(a)
            groove = 0.09 * math.exp(-(c / 0.22) ** 2) if s > 0 else 0
            vs.append([x[i], half[i] * c, top[i] - 0.18 + 0.18 * s * (1 if s > 0 else 1.3) - groove + 0.05 * c * c])
    vs = np.array(vs)
    fs = []
    for i in range(n - 1):
        for j in range(k):
            a, b = i * k + j, i * k + (j + 1) % k
            fs += [[a, a + k, b + k], [a, b + k, b]]
    vs = np.concatenate([vs, [vs[:k].mean(0), vs[-k:].mean(0) + [0.05, 0, 0]]])
    for j in range(k):
        fs += [[n * k, j, (j + 1) % k], [n * k + 1, (n - 1) * k + (j + 1) % k, (n - 1) * k + j]]
    fs = np.array(fs)
    c = vs[fs]
    if np.einsum("ij,ij->i", np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]), c.mean(1) - np.c_[c.mean(1)[:, 0], 0 * c[:, 0, 0], np.full(len(c), 31.4)]).sum() < 0:
        fs = fs[:, ::-1]
    parts.add(vs, fs, "jaw", "flesh", np.stack([np.ones(len(vs))] * 3, 1))


# ------------------------------------------------------------------------------------------------ the coat
# Guides: where, which way the hair lies, blade length (m), how much it stands off (degrees), paleness 0..1

GUIDES = np.array([
    # x, y, z,        dx, dy, dz,        len, lift, pale
    # face
    (31.8, 0, 34.1,   -1, 0, .15,        .60, 3, .16), (29.0, 0, 34.7,   -1, 0, .1,       .60, 3, .13), (27.0, 0, 35.0, -1, 0, .3, .62, 4, .10),
    (30.0, 1.3, 33.0, -1, .1, -.12,      .60, 3, .78), (27.6, 1.7, 32.8, -1, .15, -.18,   .65, 4, .82), (31.3, 0, 30.4, -1, 0, -.1, .60, 5, .95),
    (27.5, 1.1, 29.9, -1, .1, -.1,       .75, 7, .95), (25.0, 0, 29.4,  -1, 0, -.15,     1.0, 11, .85), (24.5, 1.7, 30.4, -.9, .25, -.3, 1.1, 14, .75),
    (31.9, 0.9, 33.0, -1, .1, 0, .60, 2, .50), (32.3, 0, 31.9, -.6, 0, -.8, .60, 2, .55), (31.6, 1.0, 32.2, -1, .1, -.2, .60, 3, .85), (30.2, 0.8, 34.3, -1, 0, .1, .60, 3, .22),
    (25.7, 1.5, 35.8, -.55, .85, .05,    .60, 2, .30), (25.2, 0.3, 36.0, -1, 0, .35,     .62, 4, .10), (26.3, 1.8, 34.2, -1, .3, -.1,     .62, 5, .40), (24.0, 0, 37.0, -1, 0, .1, .75, 7, .10),
    (22.0, 1.2, 37.3, -1, .1, .05,       .90, 9, .08), (23.5, 2.9, 33.6, -.85, .3, -.35,  1.1, 12, .50),
    # cheek ruff: flares out and back behind the jaw
    (21.8, 3.2, 34.3, -.8, .45, -.35,    1.9, 20, .24), (21.4, 3.5, 32.6, -.7, .60, -.50, 2.4, 27, .34), (21.6, 2.6, 30.9, -.6, .55, -.65, 2.4, 27, .52),
    (19.6, 3.9, 33.2, -.8, .50, -.45,    2.5, 25, .18), (19.4, 3.8, 31.4, -.65, .50, -.65, 2.7, 26, .32), (20.0, 0, 37.0,  -1, 0, -.15,     1.4, 10, .06),
    # ears are handled apart; these only set tone
    (20.4, 2.6, 39.0, -.1, .1, 1,        .62, 1, .06), (20.0, 2.6, 37.6, -.15, .1, 1,     .65, 2, .10), (21.4, 2.3, 37.8, 0, .1, 1, .62, 1, .40),
    # neck and ruff
    (17.0, 0, 35.2,   -.8, 0, -.55,      2.4, 17, .05), (18.0, 3.4, 32.0, -.7, .3, -.7,  2.8, 21, .24), (15.0, 3.7, 28.5, -.65, .12, -.75, 2.7, 18, .18),
    (19.0, 0, 28.6,   -.35, 0, -.95,     2.7, 24, .85), (17.0, 0, 24.4,  -.2, 0, -1,      2.8, 22, .74), (16.4, 0, 21.0, -.35, 0, -.95, 2.4, 19, .72),
    (13.6, 0, 33.3,   -.82, 0, -.5,      2.6, 18, .03), (11.2, 0, 31.2,  -.88, 0, -.42,   2.3, 13, .03), (9.4, 0, 30.0,   -.97, 0, -.2, 1.9, 7, .02),
    (10.0, 4.4, 23.0, -.6, 0, -.8,       1.8, 10, .24), (6.0, 3.2, 26.0,  -.8, 0, -.6,    1.9, 10, .10),
    # back, flanks, belly
    (7.0, 0, 29.6,    -1, 0, -.05,       1.7, 6, .02), (3.0, 0, 28.8,   -1, 0, 0,         1.9, 9, .02),
    (-3.0, 0, 28.2,   -1, 0, 0,          1.9, 10, .02), (-9.0, 0, 28.2,  -1, 0, -.05,     1.9, 10, .02), (-14.0, 0, 27.2, -.92, 0, -.4, 1.9, 11, .03),
    (0.0, 3.8, 23.0,  -.88, 0, -.48,     1.8, 10, .18), (4.0, 3.8, 18.5, -.85, 0, -.5,    1.7, 11, .32), (-6.0, 3.2, 21.5, -.85, 0, -.5, 1.7, 10, .24),
    (8.0, 0, 14.3,    -.95, 0, -.3,      1.7, 17, .95), (0.0, 0, 16.2,   -.95, 0, -.25,   1.8, 17, 1.0), (-7.0, 0, 19.0, -.95, 0, -.2, 1.6, 15, 1.0),
    (-11.0, 4.4, 20.0, -.5, 0, -.87,     1.9, 11, .13), (-16.0, 2.8, 18.5, -.5, 0, -.87, 2.2, 15, .24), (-16.5, 1.4, 21.5, -.5, 0, -.85, 2.0, 13, .42),
    (-7.6, 4.0, 15.5, -.4, 0, -.9,       1.5, 10, .16),
    # lower legs; the feet themselves are bare
    (-11.0, 4.5, 11.5, -.6, 0, -.8,      1.05, 7, .18), (-13.0, 3.6, 11.3, -.65, 0, -.75, 1.3, 12, .24), (-15.6, 3.6, 7.8, -.1, 0, -1, .85, 9, .19),
    (-14.0, 4.3, 4.5, .2, 0, -1,         .62, 4, .26), (-13.0, 3.6, 2.4, .3, 0, -.95,    .60, 3, .26), (-10.2, 3.6, 1.2, 1, 0, -.5, .60, 3, .30),
    (10.5, 4.8, 17.0, -.45, 0, -.9,      1.5, 10, .14), (7.0, 3.9, 14.0, -.5, 0, -.85,    1.7, 16, .18),
    (9.0, 4.7, 9.5,   -.05, 0, -1,       .80, 5, .19), (7.9, 3.6, 9.0,  -.25, 0, -.97,    1.05, 10, .24),
    (9.6, 4.5, 4.5,   .05, 0, -1,        .62, 4, .25), (10.4, 3.6, 2.6,  .3, 0, -.95,     .60, 3, .26), (12.4, 3.6, 1.3, 1, 0, -.5, .60, 3, .30),
    # tail
    (-17.5, 0, 26.0,  -.8, 0, -.6,       2.0, 13, .05), (-21.0, 0, 23.4, -.72, 0, -.7,    2.2, 14, .05), (-24.0, 0, 19.0, -.56, 0, -.83, 2.3, 15, .07),
    (-20.2, 0, 19.8,  -.72, 0, -.72,     2.2, 16, .30), (-23.4, 0, 14.6, -.40, 0, -.92,   2.3, 18, .24), (-26.0, 0, 14.0, -.38, 0, -.92, 2.3, 15, .04), (-26.2, 0, 10.8, -.26, 0, -.96, 2.1, 9, .03),
], float)


def guide_field(p):
    """Blends the guides at the points (mirrored for the right side) with inverse-distance weights."""
    side = np.where(p[:, 1] >= 0, 1.0, -1.0)
    q = np.c_[p[:, 0], np.abs(p[:, 1]), p[:, 2]]
    G = np.concatenate([GUIDES, GUIDES * np.array([1, -1, 1, 1, -1, 1, 1, 1, 1])])
    out = np.zeros((len(p), 6))
    for i in range(0, len(p), 20000):
        d2 = ((q[i:i + 20000, None] - G[None, :, :3]) ** 2).sum(-1) + 0.15
        w = d2 ** -2.2
        out[i:i + 20000] = (w @ G[:, 3:]) / w.sum(1, keepdims=True)
    out[:, 1] *= side
    return unit(out[:, :3]), out[:, 3], out[:, 4], out[:, 5]


SCARS = [  # polylines near the skin (m) and half width; they are pulled onto the surface
    ([(29.6, 0.5, 34.8), (28.4, 1.3, 33.9), (27.2, 1.8, 32.9)], 0.10), ([(28.6, -0.2, 34.8), (27.5, -1.3, 34.2), (26.7, -1.8, 33.2)], 0.085),
    ([(24.9, 1.5, 36.8), (25.6, 2.0, 35.7)], 0.09), ([(25.6, 2.2, 34.0), (25.4, 2.7, 33.1), (24.9, 2.8, 32.3)], 0.10),
    ([(13.4, 5, 25.4), (12.0, 5, 21.8), (11.2, 5, 18.6)], 0.16), ([(11.6, 5, 26.6), (9.9, 5, 22.3), (9.0, 5, 18.8)], 0.20),
    ([(9.2, 5, 25.6), (7.6, 5, 22.2), (6.8, 5, 20.4)], 0.15),
    ([(1.8, -5, 25.6), (-1.5, -5, 22.4), (-3.8, -5, 20.2)], 0.23), ([(3.8, -5, 23.6), (1.2, -5, 20.6), (-0.8, -5, 18.9)], 0.18),
    ([(-10.2, -5.5, 22.5), (-11.6, -5.5, 19.4), (-12.4, -5.5, 17.0)], 0.21), ([(-12.8, 5.5, 20.6), (-10.6, 5.5, 18.8)], 0.15),
    ([(9.9, 6, 10.4), (8.9, 6, 8.6)], 0.09), ([(10.2, -6, 9.0), (9.1, -6, 7.4)], 0.08), ([(-13.2, 6, 5.6), (-14.4, 6, 4.5)], 0.08),
]


def scar_segments(bvh):
    segs = []
    for line, r in SCARS:
        pts = []
        for a, b in zip(line[:-1], line[1:]):
            for t in (0, 0.33, 0.67):
                q = np.array(a) * (1 - t) + np.array(b) * t
                pts.append(q + (value_noise(np.array([q, q + 50, q + 90]), 0.9, 41) - 0.5) * r * 2)
        pts.append(np.array(line[-1]))
        pts = [np.array(bvh.find_nearest(Vector(q))[0]) for q in pts]
        n = len(pts) - 1
        wob = value_noise(np.array(pts), 1.7, 40)
        for i in range(n):
            taper = (0.45 + 0.55 * math.sin(math.pi * (i + 0.5) / n)) * (0.75 + 0.5 * wob[i])
            segs.append((pts[i], pts[i + 1], r * taper))
    return segs


def scar_distance(p, segs, away=False):
    """Distance to the nearest scar in scar widths; with `away` also in metres, and the direction that leads off it."""
    out, metres, vec = np.full(len(p), 99.0), np.full(len(p), 99.0), np.zeros((len(p), 3))
    for a, b, r in segs:
        ab = b - a
        t = np.clip((p - a) @ ab / (ab @ ab), 0, 1)[:, None]
        q = p - a - t * ab
        d = np.linalg.norm(q, axis=1)
        out = np.minimum(out, d / r)
        near = d < metres
        metres[near], vec[near] = d[near], q[near]
    return (out, metres, unit(vec)) if away else out


# Even where she is pale she is dark: a low sun makes straw of a light grey.
DARK = np.array([0.0235, 0.0235, 0.0252])
MID = np.array([0.0400, 0.0398, 0.0415])
PALE = np.array([0.1520, 0.1490, 0.1460])


def paleness(p, n, pale):
    side = np.where(p[:, 1] >= 0, 1.0, -1.0)
    inner = smoothstep(0.15, 0.8, -n[:, 1] * side) * smoothstep(23, 18, p[:, 2]) * (np.abs(p[:, 1]) > 0.8)
    under = smoothstep(0.25, 0.9, -n[:, 2]) * smoothstep(5.0, 9.0, p[:, 2]) * (p[:, 0] > -17)
    m = np.maximum(pale, np.maximum(inner * 0.58, under * 0.92))
    ring = np.linalg.norm(np.c_[p[:, 0], np.abs(p[:, 1]), p[:, 2]] - EYE, axis=1)
    m = m * smoothstep(EYE_R + 0.05, EYE_R + 0.5, ring)                                              # dark rims round the eyes
    # broad patches: a black saddle, lighter shoulder, flank and side of the neck
    q = np.c_[p[:, 0], np.abs(p[:, 1]), p[:, 2]]

    def patch(c, r):
        return np.exp(-(((q - c) / r) ** 2).sum(1) * 1.4)
    m = m + 0.19 * patch((4.5, 3.8, 20.5), (3.2, 3, 4.0)) + 0.20 * patch((-5.0, 3.4, 21.5), (4.0, 3, 2.6)) + 0.16 * patch((14.0, 3.6, 28.5), (3.0, 3, 3.0))
    m = m + 0.14 * patch((11.5, 4.5, 22.5), (1.8, 3, 4.0)) + 0.12 * patch((-13.0, 4.0, 18.0), (2.6, 3, 3.0))
    saddle = smoothstep(24.0, 27.5, p[:, 2]) * smoothstep(-19, -15, p[:, 0]) * smoothstep(12, 8, p[:, 0])
    m = m * (1 - 0.65 * saddle)
    m = m + (value_noise(p, 0.35, 3) - 0.5) * 0.22 + (value_noise(p, 1.1, 4) - 0.5) * 0.16
    return np.clip(m, 0, 1)


def coat_colour(m):
    m = np.asarray(m)[:, None]
    lo = DARK + (MID - DARK) * np.clip(m / 0.42, 0, 1)
    return lo + (PALE - lo) * smoothstep(0.32, 1.0, m)


# ------------------------------------------------------------------------------------------------ baking the skin

class Nodes:
    """Tiny helper to write shader graphs as expressions."""

    def __init__(self, mat):
        self.t = mat.node_tree
        self.t.nodes.clear()

    def new(self, kind, inputs=(), out=0, **props):
        n = self.t.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        for k, v in (inputs.items() if isinstance(inputs, dict) else enumerate(inputs)):
            if v is None:
                continue
            if isinstance(v, bpy.types.NodeSocket):
                self.t.links.new(v, n.inputs[k])
            else:
                n.inputs[k].default_value = v
        return n.outputs[out]

    def math(self, op, a, b=None, c=None, clamp=False):
        return self.new("ShaderNodeMath", [a, b, c], operation=op, use_clamp=clamp)

    def vec(self, op, a, b=None, out=0):
        return self.new("ShaderNodeVectorMath", [a, b], out, operation=op)

    def scale(self, a, s):
        return self.new("ShaderNodeVectorMath", {0: a, "Scale": s}, operation="SCALE")

    def ramp(self, x, a, b, c=0.0, d=1.0):
        return self.new("ShaderNodeMapRange", {0: x, 1: a, 2: b, 3: c, 4: d}, interpolation_type="SMOOTHSTEP")

    def mix(self, f, a, b):
        n = self.t.nodes.new("ShaderNodeMix")
        n.data_type = "RGBA"
        for i, v in ((0, f), (6, a), (7, b)):
            if isinstance(v, bpy.types.NodeSocket):
                self.t.links.new(v, n.inputs[i])
            else:
                n.inputs[i].default_value = v if i == 0 else tuple(v) + (1,)
        return n.outputs[2]

    def noise(self, p, scale, detail=2.0):
        return self.new("ShaderNodeTexNoise", {"Vector": p, "Scale": scale, "Detail": detail, "Roughness": 0.55}, 0)

    def attr(self, name, out="Color"):
        n = self.t.nodes.new("ShaderNodeAttribute")
        n.attribute_name = name
        return n.outputs[out]

    def split(self, v):
        n = self.t.nodes.new("ShaderNodeSeparateXYZ")
        self.t.links.new(v, n.inputs[0])
        return n.outputs


def skin_material(segs):
    mat = bpy.data.materials.new("M_Body")
    mat.use_nodes = True
    N = Nodes(mat)
    m = N.math
    P = N.new("ShaderNodeNewGeometry", out="Position")
    base = N.attr("col")
    D = N.attr("dir", "Vector")
    k1, k2, loc = N.split(N.attr("kind1", "Vector")), N.split(N.attr("kind2", "Vector")), N.attr("loc", "Vector")
    leather, flesh, tooth, claw, eye, bare = k1[0], k1[1], k1[2], k2[0], k2[1], k2[2]

    # short hair painted on the skin: noise averaged along the hair direction
    def strands(scale, step):
        s = None
        for i in range(-3, 4):
            v = N.noise(N.vec("ADD", P, N.scale(D, i * step)), scale, 0.0)
            s = v if s is None else m("ADD", s, v)
        return N.ramp(m("MULTIPLY", s, 1 / 7), 0.40, 0.60)
    fine, coarse = strands(9.0, 0.07), strands(3.6, 0.16)
    hair = m("ADD", m("MULTIPLY", fine, 0.6), m("MULTIPLY", coarse, 0.4))
    big = N.noise(P, 0.8, 3.0)
    col = N.scale(base, m("ADD", 0.62, m("MULTIPLY", hair, m("ADD", 0.50, m("MULTIPLY", big, 0.4)))))
    height = m("MULTIPLY", hair, 0.055)
    rough = m("ADD", 0.80, m("MULTIPLY", hair, 0.10))

    # bare feet: folded, wrinkled hide with a little velvet left on it, paler and worn over the knuckles
    foot = m("MULTIPLY", N.ramp(N.split(P)[2], 3.3, 2.0), bare)
    wob = N.noise(P, 1.1, 2.0)
    folds = m("ADD", m("MULTIPLY", N.split(P)[0], 9.0), m("ADD", m("MULTIPLY", N.split(P)[2], 7.0), m("MULTIPLY", wob, 9.0)))
    fold = N.ramp(m("SINE", folds), -1.0, -0.35)
    plates = N.ramp(N.new("ShaderNodeTexVoronoi", {"Vector": N.vec("ADD", P, N.scale(D, m("MULTIPLY", wob, 0.4))), "Scale": 7.0}, 0, feature="DISTANCE_TO_EDGE"), 0.0, 0.16)
    relief = m("ADD", m("MULTIPLY", fold, 0.24), m("ADD", m("MULTIPLY", plates, 0.08), m("MULTIPLY", hair, 0.68)))
    worn = N.mix(N.noise(P, 0.9, 3.0), (0.036, 0.034, 0.034), (0.066, 0.060, 0.056))
    fcol = N.mix(relief, (0.021, 0.020, 0.020), N.mix(0.45, worn, N.scale(base, 1.15)))
    col = N.mix(foot, col, fcol)
    height = m("ADD", m("MULTIPLY", height, m("SUBTRACT", 1.0, foot)), m("MULTIPLY", m("MULTIPLY", relief, 0.070), foot))

    # leather of nose and pads. The game takes whatever is as rough as fur for fur, which a low sun doesn't gild: a nose and scars are halfway there.
    cells = N.new("ShaderNodeTexVoronoi", {"Vector": P, "Scale": 15.0}, 0, feature="DISTANCE_TO_EDGE")
    peb = N.ramp(cells, 0.0, 0.22)
    lc = N.mix(peb, (0.014, 0.013, 0.013), N.mix(N.noise(P, 2.0, 4.0), (0.019, 0.018, 0.018), (0.034, 0.031, 0.031)))
    col, height = N.mix(leather, col, lc), m("ADD", m("MULTIPLY", height, m("SUBTRACT", 1.0, leather)), m("MULTIPLY", m("MULTIPLY", peb, 0.006), leather))
    nose = N.ramp(N.split(P)[2], 20.0, 25.0)
    rough = N.new("ShaderNodeMix", {0: leather, 2: rough, 3: N.new("ShaderNodeMix", {0: nose, 2: 0.80, 3: 0.70})})

    # gums, palate and tongue (loc = 1 on the tongue)
    wx = N.split(P)
    rid = m("MULTIPLY", N.ramp(m("SINE", m("MULTIPLY", wx[0], 14.0)), -0.2, 0.9), m("SUBTRACT", 1.0, N.split(loc)[0]))
    blot = N.noise(P, 1.6, 4.0)
    fc = N.mix(N.ramp(blot, 0.40, 0.62), (0.120, 0.044, 0.042), (0.040, 0.022, 0.022))
    fc = N.mix(N.split(loc)[0], fc, N.mix(N.noise(P, 5.0, 3.0), (0.135, 0.050, 0.048), (0.235, 0.098, 0.090)))
    papil = N.noise(P, 16.0, 1.0)
    col = N.mix(flesh, col, fc)
    height = m("ADD", m("MULTIPLY", height, m("SUBTRACT", 1.0, flesh)), m("MULTIPLY", m("ADD", m("MULTIPLY", rid, 0.05), m("MULTIPLY", papil, 0.02)), flesh))
    rough = N.new("ShaderNodeMix", {0: flesh, 2: rough, 3: 0.40})

    # teeth and claws, loc.x runs from root to tip
    along = N.split(loc)[0]
    stain = N.noise(P, 3.0, 4.0)
    tc = N.mix(N.ramp(along, 0.10, 0.65), (0.20, 0.125, 0.060), (0.50, 0.44, 0.33))
    tc = N.mix(N.ramp(stain, 0.55, 0.75, 0.0, 0.5), tc, (0.19, 0.12, 0.065))
    col, rough = N.mix(tooth, col, tc), N.new("ShaderNodeMix", {0: tooth, 2: rough, 3: 0.38})
    horn = N.noise(N.vec("MULTIPLY", P, (2.0, 14.0, 4.0)), 1.0, 3.0)
    cc = N.mix(N.ramp(horn, 0.35, 0.7), (0.022, 0.020, 0.019), (0.055, 0.047, 0.040))
    cc = N.mix(N.ramp(along, 0.55, 1.0, 0.0, 0.7), cc, (0.080, 0.068, 0.056))
    col, rough = N.mix(claw, col, cc), N.new("ShaderNodeMix", {0: claw, 2: rough, 3: 0.52})
    height = m("MULTIPLY", height, m("SUBTRACT", 1.0, m("ADD", m("ADD", tooth, claw), eye, clamp=True)))
    height = m("ADD", height, m("MULTIPLY", m("MULTIPLY", horn, 0.02), claw))

    # eye: loc is the direction from the ball's centre, z towards the gaze
    e = N.split(loc)
    rad = m("ARCCOSINE", m("MINIMUM", e[2], 0.99999))
    flat = N.new("ShaderNodeCombineXYZ", [e[0], e[1], 0.0])
    spoke = N.noise(N.vec("ADD", N.scale(N.vec("NORMALIZE", flat), 5.0), N.scale(loc, 0.8)), 3.2, 3.0)
    iris = N.mix(N.ramp(spoke, 0.32, 0.68), (0.24, 0.085, 0.020), (0.50, 0.27, 0.045))
    iris = N.mix(N.ramp(rad, 0.24, 0.40, 0.7, 0.0), iris, (0.20, 0.060, 0.010))
    iris = N.mix(N.ramp(rad, 0.78, 0.96), iris, (0.030, 0.020, 0.016))               # dark limbal ring
    white = N.mix(N.ramp(rad, 0.98, 1.3), (0.045, 0.030, 0.025), (0.12, 0.085, 0.07))
    ec = N.mix(N.ramp(rad, 0.94, 1.0), iris, white)
    ec = N.mix(N.ramp(rad, 0.215, 0.245), (0.020, 0.020, 0.020), ec)
    col, rough = N.mix(eye, col, ec), N.new("ShaderNodeMix", {0: eye, 2: rough, 3: 0.08})

    # scars: bare, pale, puckered skin
    warp = N.vec("ADD", P, N.scale(N.vec("SUBTRACT", N.new("ShaderNodeTexNoise", {"Vector": P, "Scale": 2.2, "Detail": 4.0}, 1), (0.5, 0.5, 0.5)), 0.55))
    dist = None
    for a, b, r in segs:
        ab = b - a
        pa = N.vec("SUBTRACT", warp, tuple(a))
        t = m("DIVIDE", N.vec("DOT_PRODUCT", pa, tuple(ab), out=1), float(ab @ ab), clamp=True)
        d = m("DIVIDE", N.vec("LENGTH", N.vec("SUBTRACT", pa, N.new("ShaderNodeVectorMath", {0: tuple(ab), "Scale": t}, operation="SCALE")), out=1), r)
        dist = d if dist is None else m("MINIMUM", dist, d)
    # a narrow pale ridge of scar tissue in a dark sunken bed; the bed's edge is broken up
    pucker = N.noise(P, 5.0, 3.0)
    frayed = m("ADD", dist, m("MULTIPLY", m("SUBTRACT", N.noise(P, 3.0, 3.0), 0.5), 1.7))
    bed = m("MULTIPLY", N.ramp(frayed, 1.45, 0.95), bare)
    core = m("MULTIPLY", m("MULTIPLY", N.ramp(m("ADD", dist, m("MULTIPLY", m("SUBTRACT", pucker, 0.5), 0.5)), 0.62, 0.34), bare), N.ramp(N.noise(P, 0.9, 2.0), 0.30, 0.42))
    sc = N.mix(N.ramp(pucker, 0.35, 0.65), (0.024, 0.020, 0.020), (0.043, 0.035, 0.035))
    col = N.mix(core, N.mix(bed, col, sc), N.mix(pucker, (0.050, 0.043, 0.043), (0.090, 0.078, 0.078)))
    rough = N.new("ShaderNodeMix", {0: bed, 2: rough, 3: 0.70})
    ridge = m("ADD", m("MULTIPLY", N.ramp(dist, 1.5, 0.8), -0.07), m("MULTIPLY", core, 0.10))
    height = m("ADD", m("MULTIPLY", height, m("SUBTRACT", 1.0, bed)), m("MULTIPLY", m("ADD", ridge, m("MULTIPLY", m("MULTIPLY", pucker, bed), 0.03)), bare))

    col = N.vec("MINIMUM", N.vec("MAXIMUM", col, (0.012, 0.012, 0.012)), (0.6, 0.6, 0.6))
    bump = N.new("ShaderNodeBump", {"Strength": 1.0, "Distance": 1.0, "Height": height})
    orm = N.new("ShaderNodeCombineXYZ", [1.0, rough, 0.0])
    em_c, em_o = N.new("ShaderNodeEmission", [col]), N.new("ShaderNodeEmission", [orm])
    bsdf = N.new("ShaderNodeBsdfDiffuse", {"Normal": bump})
    out = N.t.nodes.new("ShaderNodeOutputMaterial")
    tex = N.t.nodes.new("ShaderNodeTexImage")
    N.t.nodes.active = tex
    return mat, tex, out, {"color": em_c, "orm": em_o, "surface": bsdf}


def bake_skin(ob, mat, tex, out, sockets):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    try:
        pr = bpy.context.preferences.addons["cycles"].preferences
        for t in ("OPTIX", "CUDA"):
            pr.compute_device_type = t
            pr.get_devices()
            if any(d.type == t for d in pr.devices):
                for d in pr.devices:
                    d.use = d.type == t
                sc.cycles.device = "GPU"
                break
    except Exception as ex:                       # no GPU: the bake still works, only slower
        log("baking on the CPU:", ex)
    sc.cycles.seed = 7
    sc.world = bpy.data.worlds.new("W")
    sc.world.light_settings.distance = 4.0
    b = sc.render.bake
    b.margin, b.margin_type = 6, "EXTEND"
    b.normal_space, b.normal_g = "TANGENT", "NEG_Y"            # DirectX green
    activate(ob)
    res = {}
    for name, kind, sock, spp in (("color", "EMIT", "color", 4), ("orm", "EMIT", "orm", 1), ("normal", "NORMAL", "surface", 4), ("ao", "AO", "surface", 32)):
        img = bpy.data.images.new(name, TEX, TEX, alpha=True, float_buffer=True, is_data=True)
        img.generated_color = (0, 0, 0, 0)
        tex.image = img
        mat.node_tree.links.new(sockets[sock], out.inputs[0])
        sc.cycles.samples = spp
        sc.cycles.use_denoising = False
        bpy.ops.object.bake(type=kind)
        px = np.empty(TEX * TEX * 4, np.float32)
        img.pixels.foreach_get(px)
        res[name] = px.reshape(TEX, TEX, 4)
        bpy.data.images.remove(img)
        log("  baked", name)
    return res


# ------------------------------------------------------------------------------------------------ UVs

def unwrap_skin(ob, v, kind):
    """Islands by face angle, scaled by how close they are looked at, packed into the lower-left square."""
    activate(ob)
    me = ob.data
    me.uv_layers.new(name="UVMap")
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(70), island_margin=0.0, area_weight=0.3, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    n = len(me.loops)
    uv = np.empty(n * 2, np.float32)
    me.uv_layers[0].data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 3, 2).astype(float)
    f = np.empty(n, np.int32)
    me.loops.foreach_get("vertex_index", f)
    f = f.reshape(-1, 3)
    # a face folded over its own island gets an island of its own
    bad = overlapping_faces(uv)
    uv[bad] += np.arange(len(bad))[:, None, None] * 2.0 + 2.0
    # islands = faces joined through shared (vertex, uv) corners
    key = np.concatenate([f.reshape(-1, 1), np.round(uv.reshape(-1, 2) * 1e6)], 1).astype(np.int64)
    _, corner = np.unique(key, axis=0, return_inverse=True)
    corner = corner.reshape(-1, 3)
    lab = np.arange(corner.max() + 1)
    while True:
        lo = lab[corner].min(1)
        new = lab.copy()
        for i in range(3):
            np.minimum.at(new, corner[:, i], lo)
        new = new[new]
        if (new == lab).all():
            break
        lab = new
    isl = np.unique(lab[corner[:, 0]], return_inverse=True)[1]
    c = v[f].mean(1)
    a3 = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) / 2
    e1, e2 = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    a2 = np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) / 2
    want = np.full(len(f), 0.55)
    want[(c[:, 2] < 12)] = 0.9
    want[(c[:, 2] < 3.6)] = 1.7
    want[(c[:, 0] > 19.5) & (c[:, 2] > 29)] = 1.7
    want[(c[:, 0] > 24.4) & (c[:, 2] > 29)] = 2.6
    want[kind[f[:, 0], 1] > 0.5] = 1.3
    want[kind[f[:, 0], 4] > 0.5] = 5.0
    k = isl.max() + 1
    A3, A2 = np.bincount(isl, a3, k), np.bincount(isl, a2, k)
    s = np.bincount(isl, want * a3, k) / np.maximum(A3, 1e-9) * np.sqrt(A3 / np.maximum(A2, 1e-12))
    uv = uv * s[isl][:, None, None] * 0.01
    me.uv_layers[0].data.foreach_set("uv", uv.astype(np.float32).ravel())
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.pack_islands(rotate=True, scale=True, margin_method="FRACTION", margin=0.0014, shape_method="CONCAVE")
    bpy.ops.object.mode_set(mode="OBJECT")
    uv = np.empty(n * 2, np.float32)
    me.uv_layers[0].data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2).astype(float)
    uv = (uv - uv.min(0)) / (uv - uv.min(0)).max()
    uv = 3 / TEX + uv * (BODY_UV - 10 / TEX)
    uv = uv.reshape(-1, 3, 2)
    late = overlapping_faces(uv)                   # packing can press a sliver onto its neighbour: such a face draws back into itself
    for _ in range(3):
        mid = uv[late].mean(1, keepdims=True)
        uv[late] = mid + (uv[late] - mid) * 0.45
        if not len(late) or not len(np.intersect1d(overlapping_faces(uv), late)):
            break
    me.uv_layers[0].data.foreach_set("uv", uv.astype(np.float32).ravel())
    log("  skin UV islands:", k, "faces cut loose:", len(bad), "drawn back:", len(late))
    return uv


def overlapping_faces(uv, res=4096):
    """Faces that land on texels another face already owns."""
    owner = np.zeros((res, res), bool)
    t = uv * res
    lo, hi = np.maximum(np.floor(t.min(1)).astype(int), 0), np.minimum(np.ceil(t.max(1)).astype(int) + 1, res)
    e1, e2 = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    flip = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0] < 0
    t[flip] = t[flip][:, ::-1]
    bad = []
    for i in range(len(t)):
        a, b, c = t[i]
        x, y = np.arange(lo[i, 0], hi[i, 0]) + 0.5, (np.arange(lo[i, 1], hi[i, 1]) + 0.5)[:, None]
        inside = np.ones((len(y), len(x)), bool)
        for p, q in ((a, b), (b, c), (c, a)):
            inside &= (q[0] - p[0]) * (y - p[1]) - (q[1] - p[1]) * (x - p[0]) > 2e-4
        own = owner[lo[i, 1]:hi[i, 1], lo[i, 0]:hi[i, 0]]
        if (own & inside).any():
            bad.append(i)
        else:
            own |= inside
    return np.array(bad, int)


def fur_cells(n_long, n_short):
    """One private rectangle of pixels (x, y, width, height) per blade, in the strips above and beside the skin's square."""
    b = int(math.ceil(BODY_UV * TEX))
    zones = [(0, b, TEX, TEX - b), (b, 0, TEX - b, b)]

    def rows(wl, hl, ws, hs):
        """Fills the strips row by row, long blades first; None if they do not all fit."""
        out = [[], []]
        need = [n_long, n_short]
        for x0, y0, w, h in zones:
            y = 0
            for k, (cw, ch) in enumerate(((wl, hl), (ws, hs))):
                while need[k] > 0 and y + ch <= h:
                    n = min(w // cw, need[k])
                    out[k].append((x0, y0 + y, cw, ch, n))
                    need[k] -= n
                    y += ch
        return None if max(need) > 0 else out

    area = TEX * TEX - b * b
    share = area / (n_long * 1.75 + n_short)                            # a long blade gets 1.75 times the pixels of a short one
    best, sizes = None, None
    for hs in range(8, 30):
        for hl in range(hs, 48):
            ws, wl = int(share / hs), int(share * 1.75 / hl)
            if ws < 6 or wl < 7:
                continue
            fit = rows(wl, hl, ws, hs)
            if fit:
                stretch = abs(math.log(hl / wl / 3.0)) + abs(math.log(hs / ws / 2.2))
                score = (n_long * wl * hl + n_short * ws * hs) / area - 0.12 * stretch
                if best is None or score > best:
                    best, sizes = score, fit
    cells = [np.array([(x + i * w, y, w, h) for x, y, w, h, n in part for i in range(n)], int) for part in sizes]
    log("  fur cells: long %dx%d, short %dx%d px" % (*cells[0][0, 2:], *cells[1][0, 2:]))
    return cells


# ------------------------------------------------------------------------------------------------ fur

def on_skin(bvh, pts):
    """Nearest point of the skin, its normal, and the height above it."""
    hit = [bvh.find_nearest(q) for q in pts]
    q, n = np.array([h[0] for h in hit]), np.array([h[1] for h in hit])
    return q, n, dot(pts - q, n)


def grow_fur(v, f, W, nrm, furry, segs, bvh, ao_vertex, ear, n_long, n_short):
    """Returns the blades' geometry and per-blade look. `furry` is 0..1 per vertex.

    A blade is a chain of points (root, two bends, tip; short ones have a single bend). It leaves the skin at its steepest and
    curls back towards the body, so that the coat closes over itself like roof tiles and shows its upper side from behind too."""
    tri = v[f]
    area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1) / 2
    c = tri.mean(1)
    _, length, _, _ = guide_field(c)
    fur_f = furry[f].mean(1)
    is_long = length > 1.0
    groups = []
    for want, n, power in ((is_long, n_long, 1.0), (~is_long, n_short, 1.3)):
        rho = area * want * fur_f * (fur_f > 0.04) / np.maximum(length, 0.5) ** power
        # the face is looked at closely
        rho = rho * (1 + 1.3 * smoothstep(22, 26, c[:, 0]) * (c[:, 2] > 28)) * (1 + 0.5 * smoothstep(17, 19, c[:, 0]) * (want is is_long))
        cdf = np.cumsum(rho)
        # a surplus is drawn, because blades that would cross a scar are thrown away
        m = int(n * 1.12)
        u = (np.arange(m) + RNG.random(m)) / m * cdf[-1]
        groups.append((np.searchsorted(cdf, u), n))
    res = []
    for k, (face, n) in enumerate(groups):
        r1, r2 = np.sqrt(RNG.random(len(face))), RNG.random(len(face))
        bar = np.stack([1 - r1, r1 * (1 - r2), r1 * r2], 1)
        p = (tri[face] * bar[..., None]).sum(1)
        nn = unit((nrm[f[face]] * bar[..., None]).sum(1))
        w = limit4((W[f[face]] * bar[..., None]).sum(1))
        ao = (ao_vertex[f[face]] * bar).sum(1)
        d, L, lift, pale = guide_field(p)
        m = len(p)
        side = np.where(p[:, 1] >= 0, 1.0, -1.0)
        eu, es, ef = ear.local(p[:, 0], np.abs(p[:, 1]), p[:, 2])
        on_ear = smoothstep(0.5, 1.1, eu) * (np.abs(es) < 2.2) * (np.abs(ef) < 1.4)
        # gentle flow noise, so the coat parts and swirls instead of looking combed
        flow = np.stack([value_noise(p, 0.45, 10 + i) - 0.5 for i in range(3)], 1) + 0.5 * np.stack([value_noise(p, 1.3, 20 + i) - 0.5 for i in range(3)], 1)
        d = d + flow * 0.7 * (1 - 0.8 * on_ear)[:, None] + RNG.normal(0, 0.08, (m, 3)) * (1 - 0.6 * on_ear)[:, None]
        # on the ear the hair runs up the plate and closes towards its tip along the rim
        slope = (ear.half_width(eu + 0.1) - ear.half_width(eu - 0.1)) / 0.2
        run = ear.up + ear.side * (es / np.maximum(ear.half_width(eu), 0.15) * slope)[:, None]
        run = unit(run * np.c_[np.ones(m), side, np.ones(m)])
        d = d * (1 - on_ear)[:, None] + run * on_ear[:, None]
        # an old wound parts the hair to both sides
        near_scar, metres, off = scar_distance(p, segs, True)
        d = d + off * (0.80 * smoothstep(1.1, 0.25, metres) * np.where(p[:, 0] > 24, 0.5, 1.0))[:, None]
        d = unit(d - nn * dot(d, nn)[:, None])
        # whole tufts share a length and a lift
        tuft = value_noise(p, 0.75, 31)
        L = L * np.exp(RNG.normal(0, 0.17, m)) * (0.76 + 0.48 * tuft)
        L = L * (1 - 0.40 * smoothstep(0.9, 0.2, metres))
        L = np.clip(np.where(on_ear > 0.5, 0.62, L), 0.60, 2.95)
        guard = (RNG.random(m) < 0.20) & (on_ear < 0.5)                    # stray guard hairs stand off a little and are thinner
        a = np.radians(lift * (0.45 + 0.55 * RNG.random(m) + 0.75 * value_noise(p, 1.0, 33)) + 4 * guard)
        if k == 0:
            width = 0.114 * L ** 0.45 * (0.65 + 0.6 * RNG.random(m)) * np.where(guard, 0.6, 1.0) * np.where(p[:, 0] > 18.5, 0.82, 1.0)
        else:
            width = 0.082 * L ** 0.62 * (0.70 + 0.6 * RNG.random(m)) * np.where(guard, 0.7, 1.0)
            width *= np.where(p[:, 0] > 24.5, 0.72, 1.0)
        # the arc: (share of the length, angle to the skin in units of the lift)
        arc = ((0.32, 1.45), (0.33, 0.60), (0.35, -0.50)) if k == 0 else ((0.5, 1.25), (0.5, -0.25))
        wave = np.cross(nn, d) * RNG.normal(0, 0.05, m)[:, None]
        pts, tops, at, rise = [], [], p.copy(), np.zeros(m)
        for i, (share, bend) in enumerate(arc):
            at = at + (share * L)[:, None] * (d * np.cos(a * bend)[:, None] + nn * np.sin(a * bend)[:, None] + wave * (1.0 if i % 2 else -1.0))
            rise = rise + share * L * np.sin(a * bend)
            pts.append(at)
            tops.append(rise.copy())
        # neighbouring blades gather into locks
        n_lock = max(40, int(m / (7 if k == 0 else 5)))
        pick = RNG.choice(m, n_lock, replace=False)
        kd = KDTree(n_lock)
        for i, q in enumerate(pick):
            kd.insert(p[q], i)
        kd.balance()
        near = pick[np.array([kd.find(q)[1] for q in p])]
        gather = (0.50 if k == 0 else 0.25) * np.where(guard, 0.3, 1.0) * (1 - on_ear) * np.exp(-(np.linalg.norm(p - p[near], axis=1) / (0.45 * L)) ** 2)
        for i, q in enumerate(pts):
            q += (q[near] - q) * (gather * ((i + 1) / len(pts)) ** 1.5)[:, None]
        # follow the skin: never inside it, never further off than the arc allows
        jitter = 0.7 + 0.6 * RNG.random(m)
        for i, q in enumerate(pts):
            last = i == len(pts) - 1
            _, qn, hgt = on_skin(bvh, q)
            low = (0.045 + (0.035 if last else 0.05) * L) * jitter * (1 - 0.45 * on_ear)
            new = np.clip(hgt, low, np.maximum(tops[i] + 0.02 + 0.03 * L, low))
            q += qn * (new - hgt)[:, None]
        root = p - nn * 0.06
        if k == 0:                                                         # no kinks: both bends lean the same way off the straight line
            line = [root + (pts[2] - root) * t for t in (0.32, 0.65)]
            dev = [pts[0] - line[0], pts[1] - line[1]]
            mean = (dev[0] + dev[1]) / 2
            for i in (0, 1):
                e = mean + 0.35 * (dev[i] - mean)
                size = np.linalg.norm(e, axis=1)
                pts[i] = line[i] + e * (np.minimum(size, 0.15 * L) / np.maximum(size, 1e-6))[:, None]
        size = np.linalg.norm(pts[-1] - root, axis=1)
        fix = (np.clip(size, 0.61, 2.98) / size)[:, None]                  # locks and skin may have stretched or shortened it
        pts = [root + (q - root) * fix for q in pts]
        ok = near_scar > 1.05
        for q in pts:
            ok &= scar_distance(q, segs) > 1.0
        ok |= (RNG.random(m) < 0.07) & (near_scar < 1.6)                    # a few hairs still cross the scar
        # nothing over the eyes, nothing across the torn ear, no tassel on its tip
        for q in pts:
            e = np.c_[q[:, 0], np.abs(q[:, 1]), q[:, 2]] - EYE
            r = np.linalg.norm(e, axis=1)
            ok &= ~((r < 0.88) & (e @ GAZE > 0.35 * r) & (np.abs(e[:, 2]) < 0.34))
            tu, ts, _ = ear.local(q[:, 0], np.abs(q[:, 1]), q[:, 2])
            ok &= ~((on_ear > 0) & (tu > 3.90))
            ok &= ~((on_ear > 0) & (side > 0) & (ear_notch(tu, ts) < 0.05))
        idx = np.nonzero(ok)[0]
        idx = np.sort(RNG.choice(idx, min(n, len(idx)), replace=False))
        m_pale = np.clip(paleness(p, nn, pale) + 0.30 * smoothstep(0.7, 0.2, metres) * RNG.random(m), 0, 1)
        res.append(dict(root=root[idx], pts=np.stack(pts, 1)[idx], n=nn[idx], w=w[idx], L=L[idx], width=width[idx], pale=m_pale[idx],
                        ao=ao[idx], guard=guard[idx], rise=(tops[-1] * smoothstep(0.75, 1.5, L))[idx]))
    return res


def add_tufts(g, bvh, v, f, W, ear):
    """Hand-placed long hair: pale tufts across the hollow of each ear, a few wisps between the toes."""
    P, D, Nn, L, pale, width = [], [], [], [], [], []
    for sg in (1, -1):
        S = np.array([1, sg, 1])
        for i in range(170):
            u, edge = 0.15 + 2.2 * RNG.random() ** 1.3, 1 if i % 2 else -1
            reach = float(ear.half_width(u)) - 0.20
            if sg > 0 and edge > 0 and (ear_notch(u, reach) < 0.35 or 1.0 < u < 2.4):
                continue
            P.append((ear.c + ear.up * u + ear.side * edge * reach * (0.80 + 0.2 * RNG.random()) + ear.face * 0.25) * S)
            D.append(unit(ear.up * 1.0 - ear.side * edge * (0.42 + 0.25 * RNG.random()) + ear.face * 0.16 + RNG.normal(0, 0.07, 3)) * S)
            Nn.append(ear.face * S)
            L.append(min(0.75 + 0.55 * RNG.random(), 3.2 - u))
            pale.append(0.38 + 0.30 * RNG.random())
            width.append(0.048 + 0.030 * RNG.random())
        for front in (12.42, -10.08):
            for gap in (-0.92, 0.0, 0.92):
                for _ in range(12):
                    x = front - 0.95 - 0.25 * abs(gap) - 0.45 * RNG.random()
                    P.append(np.array([x, 3.6 + gap + RNG.normal(0, 0.05), 1.55]) * S)
                    D.append(unit(np.array([0.80, RNG.normal(0, 0.16), -0.36])) * S)
                    Nn.append(unit(np.array([0.45, 0.0, 0.9])))
                    L.append(0.64 + 0.20 * RNG.random())
                    pale.append(0.22 + 0.2 * RNG.random())
                    width.append(0.026 + 0.016 * RNG.random())
    P, D, Nn, L = np.array(P), np.array(D), np.array(Nn), np.maximum(np.array(L), 0.62)
    hit = [bvh.find_nearest(Vector(q)) for q in P]
    root = np.array([h[0] for h in hit]) - 0.03 * np.array([h[1] for h in hit])
    tri = f[[h[2] for h in hit]]
    m = len(P)
    pts = np.stack([root + (D + Nn * b) * (L * t)[:, None] for t, b in ((0.35, 0.16), (0.70, 0.12), (1.0, 0.03))], 1)
    extra = dict(root=root, pts=pts, n=Nn, w=limit4(W[tri].mean(1)), L=L, width=np.array(width), pale=np.array(pale),
                 ao=np.full(m, 0.8), guard=np.zeros(m, bool), rise=np.zeros(m))
    return {k: np.concatenate([g[k], extra[k]]) for k in g}


def undersides(g, n):
    """Reversed blades beneath those most likely to be seen from below: high-standing hair of tail, back line, ruff and rump."""
    x, z = g["root"][:, 0], g["root"][:, 2]
    want = 0.02 + g["rise"]
    want = want * (1 + 2.5 * smoothstep(-15.5, -18, x)) * (1 + 1.6 * smoothstep(0.35, 0.85, g["n"][:, 2]) * (z > 24)) * (1 + 0.8 * smoothstep(-13, -15.5, x))
    want = want * (1 - 0.5 * smoothstep(-0.3, -0.8, g["n"][:, 2]))
    idx = np.sort(np.argsort(-np.log(want) + np.log(-np.log(RNG.random(len(x)))), kind="stable")[:n])
    r = {k: val[idx] for k, val in g.items()}
    sink = r["n"] * 0.02
    r["root"] = r["root"] - sink
    r["pts"] = np.stack([(r["pts"][:, 0] + r["pts"][:, 1]) / 2 - sink, r["pts"][:, 2] - sink], 1)
    return r


def blades_to_mesh(g, cells, under=False):
    """Long blades: two root corners, two bends, a tip (5 triangles). Short: one bend (3 triangles). `under` flips the faces."""
    m, bends = len(g["root"]), g["pts"].shape[1] - 1
    chain = np.concatenate([g["root"][:, None], g["pts"]], 1)
    roll = RNG.normal(0, 0.28, m)
    hw = (g["width"] / 2)[:, None]
    x, y, w, h = cells[:, :4].T.astype(float)
    U = lambda a, b: np.stack([(x + a * w) / TEX, (y + b * h) / TEX], 1)
    e, t = 0.5 / w, 0.5 / h
    share = (0.0, 0.32, 0.65) if bends == 2 else (0.0, 0.5)
    wide = (0.70, 1.0, 0.66) if bends == 2 else (0.80, 0.95)
    verts, uvs, nor, ups = [], [], [], []
    # shading: mostly the skin's own normal, so that the coat reads as one soft mass; a little of the blade's, for relief
    for i in range(bends + 1):
        along = unit(chain[:, i + 1] - chain[:, max(i - 1, 0)])
        side = unit(np.cross(along, g["n"]))
        up = unit(np.cross(side, along))
        side, up = side * np.cos(roll)[:, None] + up * np.sin(roll)[:, None], up * np.cos(roll)[:, None] - side * np.sin(roll)[:, None]
        ups.append(up)
        soft = unit(g["n"] * 0.78 + up * 0.22)
        a = e if wide[i] > 0.9 else (1 - wide[i]) / 2
        for sgn in (-1, 1):
            verts.append(chain[:, i] + side * hw * wide[i] * sgn)
            uvs.append(U(a if (sgn < 0) != under else 1 - a, max(share[i], 0) + (t if i == 0 else 0)))
            nor.append(unit(soft + side * 0.38 * sgn))
    verts.append(chain[:, -1])
    uvs.append(U(.5, 1 - t))
    nor.append(soft)
    tri = []
    for i in range(bends):
        j = 2 * i
        tri += [(j, j + 1, j + 3), (j, j + 3, j + 2)]
    tri.append((2 * bends, 2 * bends + 1, 2 * bends + 2))
    k = len(verts)
    V, T, N = np.stack(verts, 1).reshape(-1, 3), np.stack(uvs, 1).reshape(-1, 2), np.stack(nor, 1).reshape(-1, 3)
    F = (np.array(tri)[None] + (np.arange(m) * k)[:, None, None]).reshape(-1, 3)
    # wind the faces outwards
    c = V[F]
    fn = np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0])
    outward = (dot(fn, np.repeat(ups[0], len(tri), 0)) > 0).mean() > 0.5
    if outward == under:
        F = F[:, ::-1]
    return V, F, T, N, np.repeat(g["w"], k, 0)


def paint_blades(g, cells, colour, normal, orm):
    """Fills each blade's cell: darker packed root, lighter shaft, tip that is black on the back and frosted on some hairs."""
    w, h = cells[0, 2], cells[0, 3]
    m = len(cells)
    t = ((np.arange(h) + 0.5) / h)[None, :, None]                              # root to tip
    s = ((np.arange(w) + 0.5) / w)[None, None, :]                              # across
    r = RNG.random((m, 8))
    base = coat_colour(np.clip(g["pale"] + (r[:, 0] - .5) * .22 + (r[:, 1] > .93) * .25, 0, 1))
    base = base * np.exp((r[:, 2] - 0.5) * 0.50)[:, None]
    warm = np.stack([1 + 0.10 * (r[:, 3] - .5), np.ones(m), 1 - 0.14 * (r[:, 3] - .5)], 1)
    base = base * warm
    grey = np.where(g["guard"], 0.35 + 0.65 * r[:, 4], r[:, 4] ** 2.4)         # grizzled: silver banding below the tip, strongest on guard hairs
    frost = (grey * (0.42 + 0.68 * value_noise(g["root"], 0.5, 51)))[:, None, None]
    pale = g["pale"][:, None, None]
    band = np.exp(-((t - 0.62) / 0.17) ** 2)
    tone = 0.74 + 0.46 * smoothstep(0.0, 0.55, t) + frost * band * (1.0 - 0.75 * pale)
    tone = tone * (1 - (0.24 - 0.14 * pale) * smoothstep(0.80, 1.0, t))
    # strands: a few parallel hairs that wander a little
    freq = np.round(2 + 1.6 * r[:, 5])[:, None, None]
    ph = r[:, [6]][:, None, :] * 6.283 + 0.9 * np.sin(t * 3.0 + r[:, [7]][:, None, :] * 6.283)
    ang = s * freq * 2 * math.pi + ph
    strand = 0.5 + 0.5 * np.sin(ang)
    grain = RNG.random((m, 1, w)) * 0.28 + 0.86
    # The dark between the hairs is paint. As a map of hollows it would only keep the light of the sky out, and the sun would gild her down to the skin.
    tone = tone * (0.78 + 0.40 * strand) * grain * (0.94 + 0.12 * RNG.random((m, h, w))) * (0.43 + 0.42 * smoothstep(0.0, 0.7, t)) * (0.86 + 0.14 * strand)
    col = np.clip(base[:, None, None, :] * tone[..., None], 0.006, 0.6)
    nx = np.clip(np.cos(ang) * -0.42 + (s - 0.5) * 0.35, -0.8, 0.8) * np.ones((m, h, w))
    ny = np.zeros_like(nx)
    nz = np.sqrt(1 - nx ** 2)
    nor = np.stack([nx, ny, nz], -1) * 0.5 + 0.5
    ao = np.clip(0.53 + 0.65 * g["ao"], 0, 1)[:, None, None]
    rough = np.clip(0.80 + 0.10 * (1 - strand) + 0.08 * (1 - t) + 0.08 * (r[:, 2][:, None, None] - .5), 0, 1) * np.ones((m, h, w))
    iy = cells[:, 1][:, None, None] + np.arange(h)[None, :, None]
    ix = cells[:, 0][:, None, None] + np.arange(w)[None, None, :]
    colour[iy, ix] = col
    normal[iy, ix] = nor
    orm[iy, ix] = np.stack([ao * np.ones((m, h, w)), rough, np.zeros((m, h, w))], -1)


# ------------------------------------------------------------------------------------------------ files

def write_png(path, rgb):
    """8-bit RGB PNG with no metadata. Row 0 of the array is the bottom row, as in Blender."""
    a = (np.clip(rgb[::-1], 0, 1) * 255 + 0.5).astype(np.uint8)
    h, w, _ = a.shape
    up = a.copy()
    up[1:] -= a[:-1]                                                            # "up" filter packs far better
    raw = np.empty((h, 1 + w * 3), np.uint8)
    raw[:, 0] = 2
    raw[:, 1:] = up.reshape(h, -1)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)))
        fh.write(chunk(b"IDAT", zlib.compress(raw.tobytes(), 5)) + chunk(b"IEND", b""))


def srgb(x):
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.maximum(x, 1e-9) ** (1 / 2.4) - 0.055)


def make_armature():
    arm = bpy.data.objects.new("Armature", bpy.data.armatures.new("Armature"))
    bpy.context.scene.collection.objects.link(arm)
    activate(arm)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.data.edit_bones
    for name, parent, head, tail in BONES:
        b = eb.new(name)
        b.head, b.tail = Vector(head) * 100, Vector(tail) * 100
        b.use_deform, b.use_connect = True, False
        if parent:
            b.parent = eb[parent]
    bpy.ops.object.mode_set(mode="OBJECT")
    return arm


def main():
    os.makedirs(OUT, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"
    sc.unit_settings.scale_length = 0.01

    masses = body_masses()
    masses = [Ear(m) if m.limb == "ear" else m for m in masses]
    field, org = build_field(masses)
    v, q = mesh_from_field(field, org)
    log("field meshed:", len(v), "verts")
    v, f = decimate(v, q)
    W = skin_weights(v, f, masses)
    # what the skin is made of, judged in the open pose
    cav = mouth_cavity(v[:, 0], v[:, 1], v[:, 2])
    v_open = v
    v = close_jaw(v, W[:, BONE_INDEX["jaw"]])
    kind = np.zeros((len(v), 5))
    ay = np.abs(v[:, 1])
    kind[:, 1] = smoothstep(0.22, 0.06, cav)                                                          # mouth lining
    kind[:, 0] = smoothstep(32.05, 32.3, v[:, 0] + 0.25 * (v[:, 2] - 33.2)) * (v[:, 2] > 32.55)        # nose
    kind[:, 0] = np.maximum(kind[:, 0], smoothstep(0.50, 0.22, v[:, 2]))                               # pads
    lid = np.linalg.norm(np.c_[v[:, 0], ay, v[:, 2]] - EYE, axis=1)
    kind[:, 0] = np.maximum(kind[:, 0], smoothstep(EYE_R + .20, EYE_R + .10, lid))                     # eyelid rims
    # black lips: the rims of the mouth are leather, not gum
    zj = InJaw.to_closed(v_open[:, 0], v_open[:, 2])[1]
    low = W[:, BONE_INDEX["jaw"]] > 0.5
    rim = np.where(low, smoothstep(LIP - 0.42, LIP - 0.18, zj), smoothstep(LIP + 0.25, LIP - 0.05, v_open[:, 2]))
    rim = rim * smoothstep(0.30, 0.10, cav) * smoothstep(24.5, 25.3, v_open[:, 0])
    kind[:, 1] *= 1 - rim
    kind[:, 0] = np.maximum(kind[:, 0], rim)
    kind[:, 0] *= 1 - kind[:, 1]
    parts = Parts()
    parts.add(v, f, W, kind)
    n_skin, nf_skin = len(v), len(f)
    add_solids(parts)
    v, f, W, kind, loc = parts.done()
    log("skin:", nf_skin, "tris, with solids", len(f))

    ob = new_mesh_object("Skin", v, f)
    me = ob.data
    me.shade_smooth()
    _, nrm, _ = mesh_arrays(me)
    bvh = BVHTree.FromPolygons([tuple(p) for p in v[:n_skin]], [tuple(int(i) for i in t) for t in f[:nf_skin]])
    segs = scar_segments(bvh)
    d, length, _, pale = guide_field(v)
    d = unit(d - nrm * dot(d, nrm)[:, None])
    m_pale = paleness(v, nrm, pale)
    under = 1 - 0.30 * smoothstep(0.62, 1.4, length)                                                   # darker where fur hides it
    col = coat_colour(m_pale) * under[:, None]
    bare = np.zeros(len(v))
    bare[:n_skin] = 1 - np.clip(kind[:n_skin].sum(1), 0, 1)

    def attr(name, a):
        at = me.attributes.new(name, "FLOAT_VECTOR", "POINT")
        at.data.foreach_set("vector", np.asarray(a, np.float32).ravel())
    attr("col", col)
    attr("dir", d)
    attr("kind1", kind[:, :3])
    attr("kind2", np.c_[kind[:, 3:5], bare])
    attr("loc", loc)
    uv_skin = unwrap_skin(ob, v, kind)
    mat, tex, out, sockets = skin_material(segs)
    me.materials.append(mat)
    baked = bake_skin(ob, mat, tex, out, sockets)

    # occlusion per vertex, read back from the bake, also darkens the fur
    ij = np.clip((uv_skin.reshape(-1, 2) * TEX).astype(int), 0, TEX - 1)
    aov = np.bincount(f.ravel(), baked["ao"][ij[:, 1], ij[:, 0], 0], len(v)) / np.maximum(np.bincount(f.ravel(), minlength=len(v)), 1)

    furry = np.clip(1 - kind[:, 0] * 2 - kind[:, 1] * 3, 0, 1)
    furry[n_skin:] = 0
    furry *= (v[:, 2] > 0.45)
    furry[(lid_all(v) < EYE_R + 0.15)] = 0
    furry *= bare_patches(v, ear_mass(masses))
    fur = grow_fur(v[:n_skin], f[:nf_skin], W[:n_skin], nrm[:n_skin], furry[:n_skin], segs, bvh, aov[:n_skin],
                   ear_mass(masses), FUR_LONG, FUR_SHORT)
    fur[0] = add_tufts(fur[0], bvh, v[:n_skin], f[:nf_skin], W[:n_skin], ear_mass(masses))
    fur.append(undersides(fur[0], FUR_UNDER))
    log("fur grown:", [len(g["root"]) for g in fur])
    n_short = len(fur[1]["root"])
    cells = fur_cells(len(fur[0]["root"]), n_short + len(fur[2]["root"]))
    cells = [cells[0], cells[1][:n_short], cells[1][n_short:]]
    colour, normal, orm = baked["color"][..., :3], baked["normal"][..., :3], baked["orm"][..., :3]
    orm[..., 0] = np.clip(0.35 + 0.65 * baked["ao"][..., 0], 0, 1)
    nv = normal * 2 - 1
    nv[np.linalg.norm(nv, axis=-1) < 0.5] = (0, 0, 1)
    nv[..., 2] = np.maximum(nv[..., 2], 0.05)
    normal[:] = unit(nv) * 0.5 + 0.5
    empty = baked["color"][..., 3] == 0
    colour[empty], normal[empty], orm[empty] = (0.04, 0.04, 0.042), (0.5, 0.5, 1.0), (1.0, 0.8, 0.0)
    orm[..., 2] = 0
    V, F, T, N, WW = [v], [f], [uv_skin.reshape(-1, 2)], [None], [W]
    base = len(v)
    loop_n = [nrm[f.ravel()]]
    for part, (g, cl) in enumerate(zip(fur, cells)):
        # neighbours in the atlas are neighbours on the body with a similar tone, so distant mip levels stay clean
        o = np.lexsort((np.round(g["root"][:, 0] / 1.5), np.round(g["pale"] * 5)))
        for key, val in g.items():
            if isinstance(val, np.ndarray):
                g[key] = val[o]
        a, b, t, n, w = blades_to_mesh(g, cl, under=part == 2)
        paint_blades(g, cl, colour, normal, orm)
        V.append(a)
        F.append(b + base)
        T.append(t[b.ravel()])
        loop_n.append(n[b.ravel()])
        WW.append(w)
        base += len(a)
    V, F, T, loop_n, WW = [np.concatenate(x) for x in (V, F, T, loop_n, WW)]
    V[:, 2] = np.maximum(V[:, 2], 0.0)                                         # soles and hair stay on the ground
    log("total:", len(V), "verts,", len(F), "tris")

    colour = np.clip(colour, 0.006, 0.6)
    write_png(os.path.join(OUT, "T_%s_Color.png" % NAME), srgb(colour))
    write_png(os.path.join(OUT, "T_%s_Normal.png" % NAME), normal)
    write_png(os.path.join(OUT, "T_%s_ORM.png" % NAME), orm)
    log("textures written")

    bpy.data.objects.remove(ob)
    ob = new_mesh_object("SK_" + NAME, V * 100, F)
    me = ob.data
    assert len(me.polygons) == len(F), "degenerate faces were dropped"
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", T.astype(np.float32).ravel())
    me.shade_smooth()
    me.normals_split_custom_set(unit(loop_n).astype(np.float32))
    plain = bpy.data.materials.new("M_Body_")
    bpy.data.materials.remove(mat)
    plain.name = "M_Body"
    me.materials.append(plain)
    arm = make_armature()
    WW = np.round(limit4(WW), 3)
    WW[np.arange(len(WW)), WW.argmax(1)] += 1 - WW.sum(1)
    for i, b in enumerate(BONES):
        vg = ob.vertex_groups.new(name=b[0])
        idx = np.nonzero(WW[:, i] > 0)[0]
        # group equal weights together: the API takes one value per call
        val = np.round(WW[idx, i], 3)
        o = np.argsort(val, kind="stable")
        idx, val = idx[o], val[o]
        cut = np.nonzero(np.diff(val))[0] + 1
        for part in np.split(np.arange(len(idx)), cut):
            if len(part):
                vg.add(idx[part].tolist(), float(val[part[0]]), "REPLACE")
    ob.parent = arm
    ob.modifiers.new("Armature", "ARMATURE").object = arm
    activate(ob)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.export_scene.fbx(filepath=os.path.join(OUT, "SK_%s.fbx" % NAME), use_selection=True, object_types={"ARMATURE", "MESH"},
                             add_leaf_bones=False, bake_anim=False, mesh_smooth_type="FACE", axis_forward="-Z", axis_up="Y",
                             apply_unit_scale=True, use_tspace=True, use_triangles=True, path_mode="STRIP", embed_textures=False)
    log("done")


def ear_mass(masses):
    return next(m for m in masses if isinstance(m, Ear))


def bare_patches(v, ear):
    """0 where only painted short hair is wanted: the hollow of the ear and the feet; hair thins out from wrist and hock down."""
    u, sd, f = ear.local(v[:, 0], np.abs(v[:, 1]), v[:, 2])
    hollow = (u > 0.35) & (u < 3.7) & (np.abs(sd) < ear.half_width(u) - 0.10) & (f > -0.12 - 0.2 * sd * sd) & (f < 1.2)
    return smoothstep(2.3, 4.6, v[:, 2]) ** 1.5 * ~hollow


def lid_all(v):
    return np.linalg.norm(np.c_[v[:, 0], np.abs(v[:, 1]), v[:, 2]] - EYE, axis=1)


if __name__ == "__main__":
    main()
