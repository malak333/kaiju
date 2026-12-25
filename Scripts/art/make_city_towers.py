"""Builds the towers of the first level and its skyline and bridge, entirely from code.

Run:  blender -b --factory-startup -P make_city_towers.py [-- --only Spire_A,Skyline_1] [--jobs 4]

Writes Art/Generated/City/SM_{Spire,Glass}_{A,B}{,_Damaged,_Stump,_Top}.fbx, SM_Skyline_{1..3}.fbx, SM_Bridge.fbx and
Buildings_towers.json.

How a tower is made (all sizes in metres here, centimetres in the files)
  1. A tower is a stack of blocks. A block is a floor plan that runs between two storeys. Its glass plane, floor plates and piers
     are closed boxes which a solid boolean welds into one skin; then one void per storey is taken out, and columns and the lift
     core are welded back in.
  2. Frames, ornaments, signs and roof machines are small closed shells sunk into that solid.
  3. Damage is more booleans: ragged bites that eat walls deeper than floors, spalled patches and punched-out windows, dressed
     with reinforcement, beams, hanging slabs and rubble. The same uneven surface then splits the wreck into Stump and Top.
  4. Every shell that no longer touches the building is removed, and the result is measured.
"""
import json
import math
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True

import bpy
import numpy as np

import city_towers_kit as K
from city_towers_kit import Soup, area2, cham, cross, inside, ngon, offset, rect, sides

T0 = time.time()
OUT = os.path.normpath(os.path.join(HERE, "..", "..", "Art", "Generated", "City"))
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def arg(name, default=None):
    return ARGS[ARGS.index(name) + 1] if name in ARGS else default


OUT = arg("--out", OUT)
INFO = os.path.join(OUT, "Buildings_towers.json")
NAME = arg("--only", "")


def log(*a):
    print("[%s %6.1fs]" % (NAME or "towers", time.time() - T0), *a, flush=True)


def wave(x, seed, n=5):
    """Smooth noise on a line, about -1..1; x may be an array."""
    r = np.random.default_rng(seed)
    x = np.asarray(x, float)
    return sum(np.sin(x * r.uniform(0.6, 1.4) * 1.7 ** k + r.uniform(0, 6.3)) / 1.45 ** k for k in range(n)) / 2.2


def cells(x, y, size, seed):
    """Uneven blocks: a random value -1..1 per cell of a jittered grid. x, y in metres (arrays)."""
    x, y = np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float))
    j = np.floor(y / size + 0.35 * np.sin(x / size * 0.9 + seed)).astype(np.int64)
    i = np.floor(x / size + 0.5 * np.sin(j * 2.3 + seed) + 0.25 * np.sin(y / size * 1.7)).astype(np.int64)
    h = (i * 73856093 ^ j * 19349663 ^ (seed * 83492791)) & 0xFFFFFFF
    h = (h * 1103515245 + 12345) & 0x7FFFFFFF
    return ((h >> 8) % 4096) / 2047.5 - 1


# ------------------------------------------------------------------------------------------------ building
class Style:
    """How a facade is divided and what it is made of. Depths are measured inward from the face of the piers."""
    wall = "Limestone"            # piers and parapets
    pier = None
    spandrel = "Limestone"        # floor bands between windows
    frame = "PaintedMetal__4A4F4A"
    ornament = None
    bay = 4.2                     # one bay: half pier, window, thin pier, window, half pier
    pier_w = 1.1
    thin_w = 0.42
    windows = 2                   # per bay
    nib = 0.5                     # width of the raised rib on every pier, 0 for none
    nib_d = 0.26
    thin_d = 0.14                 # how far the thin pier stands back
    band_d = 0.3                  # how far floor bands stand back
    glass_d = 0.62
    head = 0.55                   # the floor band reaches this far below ...
    sill = 0.85                   # ... and above the floor
    parapet = 1.1
    rise = 1.0                    # piers rise this far over the parapet
    cap = "Limestone"
    top_arch = False
    wall_t = 0.5                  # solid wall behind the glass
    rails = (0.52,)               # horizontal frame bars, part of window height
    bars = True

    def __init__(self, **kw):
        for k, v in kw.items():
            if not hasattr(Style, k):
                raise KeyError(k)
            setattr(self, k, v)

    def layout(self, L):
        """Windows [(u0, u1)], piers [(u0, u1, thin)] and the margin that belongs to the corners."""
        n = max(0, int((L - 1.5) / self.bay + 1e-6))
        m = (L - n * self.bay) / 2
        win, piers = [], []
        w = (self.bay - self.pier_w - (self.windows - 1) * self.thin_w) / self.windows
        for i in range(n):
            u = m + i * self.bay + self.pier_w / 2
            for k in range(self.windows):
                win.append((u, u + w))
                u += w
                if k < self.windows - 1:
                    piers.append((u, u + self.thin_w, True))
                    u += self.thin_w
            if i < n - 1:
                piers.append((u, u + self.pier_w, False))
        return win, piers, (m + self.pier_w / 2 if n else L / 2 - 0.01)


class Building:
    def __init__(self, name, levels, seed):
        self.name, self.z, self.rng = name, levels, np.random.default_rng(seed)
        self.seed = seed
        self.steps = []             # ("UNION" or "DIFFERENCE", soup) in order
        self.detail = Soup()
        self.extra = Soup()         # shells that the late cuts leave alone (portals, crowns)
        self.mast = Soup()          # lost in the damaged version
        self.late = []              # niches cut into the finished solid
        self.trim = None            # cutter that keeps voids away from a slanted roof
        self.skin = None            # mullion material of a glass tower
        self.windows = []           # (frame, u0, u1, z0, z1, depth, storey)
        self.blocks = []            # (plan, k0, k1, inset of the voids)
        self.facade = 0
        self.columns = []
        self.voids = Soup()

    def add(self, soup):
        self.steps.append(("UNION", soup))

    def cut(self, soup):
        self.steps.append(("DIFFERENCE", soup))

    def solid_at(self, k):
        """The plan of storey k."""
        for poly, a, b, _ in self.blocks:
            if a <= k < b:
                return poly
        return None

    def plan_at_z(self, z):
        k = int(np.searchsorted(self.z, z, side="right") - 1)
        return self.solid_at(max(0, k))

    # ---- one block of storeys
    def block(self, poly, k0, k1, st, over=None, parapet=True):
        """over: plan of the block above, so that nothing is put where that one stands."""
        zz = self.z
        z0 = zz[k0] - (0.35 if k0 else 0.0)
        z1 = zz[k1]
        par = st.parapet if parapet else 0.0
        core, plates, piers = Soup(), Soup(), Soup()
        fr = sides(poly)
        lay = [st.layout(f.L) for f in fr]
        # --- the glass plane, one quad per window
        inner = offset(poly, -st.glass_d)
        rows = [z0] + [zz[k] + (st.sill - st.head) / 2 for k in range(k0 + 1, k1)] + [z1 - 0.15]
        us, own = [], []
        for f, (win, _, _) in zip(fr, lay):
            c = [(win[i][1] + win[i + 1][0]) / 2 for i in range(len(win) - 1)]
            us.append(c)
            own.append(win)
        ring = []
        for i, f in enumerate(fr):
            ring.append(inner[i])
            ring += [f.xy(u, -st.glass_d) for u in us[i]]
        V = [(x, y, h) for h in rows for x, y in ring]
        n = len(ring)
        F, M, UV = [], [], []
        for r in range(len(rows) - 1):
            k = k0 + r
            zs, zh = zz[k] + st.sill, zz[k + 1] - st.head
            c = 0
            for i, f in enumerate(fr):
                win = own[i]
                base = 100 * ((self.facade + i) % 16)
                for j in range(len(us[i]) + 1):
                    a, b = c, (c + 1) % n
                    q = (r * n + a, r * n + b, (r + 1) * n + b, (r + 1) * n + a)
                    F.append(q)
                    c += 1
                    if not win:
                        M.append(st.wall)
                        UV.append(None)
                        continue
                    u0, u1 = win[j]
                    uv = []
                    for v in q:
                        p = V[v]
                        u = (p[0] - f.a[0]) * f.t[0] + (p[1] - f.a[1]) * f.t[1]
                        uv.append((base + j + 0.002 + 0.996 * (u - u0) / (u1 - u0), k + 0.002 + 0.996 * (p[2] - zs) / (zh - zs)))
                    M.append("Glass")
                    UV.append(uv)
                    if j < len(win):
                        self.windows.append((f, u0, u1, zs, zh, st.glass_d, k))
        self.facade += len(fr)
        F += [tuple(range(n))[::-1], tuple((len(rows) - 1) * n + i for i in range(n))]
        M += [st.wall] * 2
        UV += [None] * 2
        core.add(V, F, M, UV)
        # --- floor bands, with a projecting sill
        s = st.band_d
        plates.loft(poly, [(-s, z0), (-s, zz[k0] + st.sill - 0.1), (-s + 0.1, zz[k0] + st.sill - 0.1), (-s + 0.1, zz[k0] + st.sill)], st.spandrel)
        for k in range(k0 + 1, k1):
            a = zz[k] - st.head
            plates.loft(poly, [(-s, a), (-s, zz[k] + st.sill - 0.1), (-s + 0.1, zz[k] + st.sill - 0.1), (-s + 0.1, zz[k] + st.sill)], st.spandrel)
        top = z1 + par
        plates.loft(poly, [(-s + 0.05, z1 - st.head), (-0.12, z1 - st.head + 0.25), (-0.12, top - 0.22), (0.02, top - 0.18), (0.02, top - 0.03), (-0.02, top)], st.wall)
        # --- piers and corners
        gd = st.glass_d + 0.12
        pm = st.pier or st.wall
        up = top + st.rise if parapet else z1 + 0.05
        for i, (f, (win, ps, m)) in enumerate(zip(fr, lay)):
            for u0, u1, thin in ps:
                if thin:
                    piers.fprism(f, [(u0, -gd), (u1, -gd), (u1, -st.thin_d), (u0, -st.thin_d)], z0, top - 0.3, pm, round_=0.05)
                else:
                    c, h = (u0 + u1) / 2, st.nib / 2
                    prof = [(u0, -gd), (u1, -gd), (u1, 0)]
                    if h:
                        prof += [(c + h, 0), (c + h, st.nib_d), (c - h, st.nib_d), (c - h, 0)]
                    prof += [(u0, 0)]
                    free = over is None or not self._under(over, f, c)
                    piers.fprism(f, prof, z0, up if free else top - 0.1, pm, round_=0.06)
                    if free and parapet and st.cap:
                        self.cap(f, c, st, up)
            # the corner between side i-1 and side i
            g, mg = fr[i - 1], lay[i - 1][2]
            P = [g.xy(g.L - mg, -gd), g.xy(g.L - mg, 0), f.a, f.xy(m, 0), f.xy(m, -gd), offset(poly, -gd)[i]]
            if g.L - mg > g.L - 0.02 or m < 0.02:
                continue
            piers.prism(K.ease(P, 0.08), z0, up - st.rise * 0.45 if parapet else up, pm)
        self.add(core)
        self.add(plates)
        self.add(piers)
        if parapet:
            pocket = Soup()
            pocket.loft(offset(poly, -0.62), [(0, z1), (0, top + 6)], st.wall, None, "RoofTar")
            self.cut(pocket)
        self.blocks.append((poly, k0, k1, st.glass_d + st.wall_t))
        for k in range(k0, k1):
            self.voids.loft(poly, [(-(st.glass_d + st.wall_t), zz[k]), (-(st.glass_d + st.wall_t), zz[k + 1] - 0.5)], "Inside")
        self.dress(fr, lay, k0, k1, z0, st, top)

    @staticmethod
    def _under(over, f, u):
        x, y = f.xy(u, -0.3)
        return inside(offset(over, 0.05), x, y)

    def cap(self, f, c, st, z):
        """The stepped stone that ends a pier in the sky."""
        w = st.pier_w / 2 + 0.09
        for h, a, b in ((0.0, 1.0, 0.34), (0.28, 0.72, 0.3)):
            q = w * a
            ring = np.array([f.xy(c - q, -0.72 * a - 0.1), f.xy(c - q, 0.12 * a), f.xy(c + q, 0.12 * a), f.xy(c + q, -0.72 * a - 0.1)])
            self.detail.loft(K.ccw(ring), [(-0.07, z - 0.12 + h), (0, z - 0.02 + h), (0, z + b * 0.7 + h), (-0.12, z + b + h)], st.cap)

    def dress(self, fr, lay, k0, k1, z0, st, top):
        """Window bars that run the whole height (hidden inside the floor bands), ornaments, arches."""
        D, zz = self.detail, self.z
        g = st.glass_d
        for f, (win, ps, m) in zip(fr, lay):
            if not win:
                continue
            for u0, u1 in win:
                if st.bars:
                    c = (u0 + u1) / 2
                    D.fbox(f, c - 0.035, c + 0.035, -g - 0.04, -g + 0.07, z0, zz[k1] - 0.2, st.frame)
                for a, b in ((u0 - 0.06, u0 + 0.07), (u1 - 0.07, u1 + 0.06)):
                    D.fbox(f, a, b, -g - 0.04, -g + 0.09, z0, zz[k1] - 0.2, st.frame)
            for k in range(k0, k1):
                zs, zh = zz[k] + st.sill, zz[k + 1] - st.head
                for r in st.rails + (0.985, 0.02):
                    h = zs + (zh - zs) * r
                    D.fbox(f, win[0][0] - 0.05, win[-1][1] + 0.05, -g - 0.04, -g + 0.1, h - 0.04, h + 0.04, st.frame)
                if st.ornament and k > k0:
                    a, b = zz[k] - st.head + 0.12, zz[k] + st.sill - 0.22
                    for u0, u1 in win:
                        st.ornament(D, f, u0, u1, a, b, -st.band_d, k)
                if st.top_arch and k == k1 - 1:
                    for u0, u1 in win:
                        w, c = (u1 - u0) / 2, (u0 + u1) / 2
                        arc = [(c + (w + 0.02) * math.cos(a), zh - w * 1.1 + w * 1.05 * math.sin(a)) for a in np.linspace(0, math.pi, 9)]
                        D.fplate(f, [(u0 - 0.05, zh + 0.1)] + [(u0 - 0.05, zh - w * 1.1)] + arc[::-1] + [(u1 + 0.05, zh - w * 1.1), (u1 + 0.05, zh + 0.1)],
                                 -g - 0.05, -st.band_d + 0.05, st.wall)

    # ---- columns and core
    def structure(self, step, size, core, kmax=None):
        kmax = kmax or max(b for _, _, b, _ in self.blocks)
        S = Soup()
        cx, cy = core
        for x in np.arange(-3, 4) * step[0]:
            for y in np.arange(-3, 4) * step[1]:
                if abs(x) < cx / 2 + 0.8 and abs(y) < cy / 2 + 0.8:
                    continue
                top = 0
                for poly, a, b, ins in sorted(self.blocks, key=lambda q: q[1]):
                    if a == top and inside(offset(poly, -ins - 0.3 - size / 2), x, y):
                        top = b
                if top:
                    S.box(x - size / 2, x + size / 2, y - size / 2, y + size / 2, 0.1, self.z[top] - 0.2, "Inside")
                    self.columns.append((x, y, size, top))
        S.box(-cx / 2, cx / 2, -cy / 2, cy / 2, 0.1, self.z[kmax] - 0.2, "Inside")
        self.core = core
        self.steps.append(("DIFFERENCE", K.boolean(self.voids.mesh(), self.trim, "DIFFERENCE") if self.trim else self.voids))
        self.add(S)

    # ---- a glass skin
    def curtain(self, poly, k0, k1, module=1.5, zs=0.3, zh=-0.8, spandrel="Steel__4A5258", frame="Steel__C9CDD0", deep=3, fin=0.34, wall_t=0.55, z1=None, top="RoofTar", band=None):
        """Storeys k0..k1 in curtain wall: every pane is its own slightly tilted plane, with real mullions in front of the joints.
        band: material of the panes above 5 m, for a glowing lobby."""
        zz, rng, D = self.z, self.rng, self.detail
        z0 = zz[k0] - (0.4 if k0 else 0.0)
        z1 = z1 or zz[k1]
        fr = sides(poly)
        cols = []
        for f in fr:
            n = max(1, int(round(f.L / module)))
            cols.append(np.linspace(0, f.L, n + 1))
        rows = [(z0, None, 0)]
        for k in range(k0, k1):
            rows += [(zz[k] + zs, k, 0), (zz[k + 1] + zh, k, 1)]
        rows.append((z1, None, 1))
        gap = 0.035
        P, tilt = [], {}
        for z, k, up in rows:
            ring = []
            for i, f in enumerate(fr):
                for j in range(len(cols[i]) - 1):
                    a, b = cols[i][j], cols[i][j + 1]
                    if k is not None:
                        t = tilt.setdefault((i, j, k), rng.normal(0, 0.0055, 2))
                    for q, u in enumerate((a + (gap if j else 0), b - (gap if j < len(cols[i]) - 2 else 0))):
                        d = 0.0
                        if k is not None and 0 < u < f.L:
                            d = t[0] * (u - (a + b) / 2) + t[1] * (zz[k + 1] - zz[k]) * (up - 0.5)
                        if j == len(cols[i]) - 2 and q == 1:
                            continue            # the corner belongs to the next side
                        ring.append(f.at(u, d, z))
            P.append(np.array(ring))
        n = len(P[0])
        S, V = Soup(), np.concatenate(P)
        F, M, UV = [], [], []
        for m in range(len(rows) - 1):
            k = rows[m][1]
            pane = k is not None and rows[m][2] == 0
            c = 0
            for i, f in enumerate(fr):
                last = len(cols[i]) - 2
                for j in range(last + 1):
                    for g in range(2 if j < last else 1):       # the pane, then the joint after it
                        a, b = c, (c + 1) % n
                        q = (m * n + a, m * n + b, (m + 1) * n + b, (m + 1) * n + a)
                        c += 1
                        if pane and g == 0:
                            base = 100 * ((self.facade + i) % 16) + j
                            glow = band and rows[m + 1][0] > 5.0
                            F.append(q)
                            M.append(band if glow else "Glass")
                            UV.append([(base + 0.002, k + 0.002), (base + 0.998, k + 0.002), (base + 0.998, k + 0.998), (base + 0.002, k + 0.998)])
                        else:
                            F += [q[:3], (q[0], q[2], q[3])]
                            M += [spandrel] * 2
                            UV += [None] * 2
        F += [tuple(range(n))[::-1], tuple((len(rows) - 1) * n + i for i in range(n))]
        M += [spandrel, top]
        UV += [None] * 2
        S.add(V, F, M, UV)
        self.add(S)
        for i, f in enumerate(fr):
            for j in range(1, len(cols[i]) - 1):
                u = cols[i][j]
                d = fin if deep and j % deep == 0 else 0.13
                D.fprism(f, [(u - 0.045, -0.12), (u + 0.045, -0.12), (u + 0.045, d - 0.03), (u + 0.025, d), (u - 0.025, d), (u - 0.045, d - 0.03)], z0, z1 - 0.03, frame)
            for k in range(k0, k1):
                for j in range(len(cols[i]) - 1):
                    self.windows.append((f, cols[i][j] + 0.05, cols[i][j + 1] - 0.05, zz[k] + zs, zz[k + 1] + zh, 0.0, k))
        for p, q in zip(poly, offset(poly, 0.14)):              # corner posts
            D.box(min(p[0], q[0]) - 0.1, max(p[0], q[0]) + 0.02, min(p[1], q[1]) - 0.1, max(p[1], q[1]) + 0.02, z0, z1 - 0.02, frame)
        for k in range(k0, k1):
            for z in (zz[k] + zs, zz[k + 1] + zh):
                D.sweep(poly, [(-0.1, z - 0.045), (0.09, z - 0.045), (0.09, z + 0.045), (-0.1, z + 0.045)], frame)
        self.facade += len(fr)
        self.blocks.append((poly, k0, k1, wall_t))
        for k in range(k0, k1):
            self.voids.loft(poly, [(-wall_t, zz[k]), (-wall_t, zz[k + 1] - 0.5)], "Inside")
        self.skin = frame

    def louvres(self, poly, k0, k1, mat, dark, inset=0.45, step=0.42, wall_t=0.6):
        """Mechanical storeys behind slanted blades."""
        zz, S = self.z, Soup()
        z0, z1 = zz[k0] - 0.4, zz[k1]
        S.loft(poly, [(-inset, z0), (-inset, z1)], dark)
        self.add(S)
        z = zz[k0] + 0.35
        while z < z1 - 0.5:
            self.detail.sweep(poly, [(-inset - 0.05, z + 0.2), (-0.05, z), (0.0, z + 0.05), (-inset - 0.05, z + 0.27)], mat)
            z += step
        for f in sides(poly):
            n = max(1, int(round(f.L / 4.5)))
            for u in np.linspace(0, f.L, n + 1)[1:-1]:
                self.detail.fbox(f, u - 0.12, u + 0.12, -inset - 0.05, 0.08, z0, z1 + 0.05, mat)
        for a, b in ((z0 + 0.1, zz[k0] + 0.35), (z1 - 0.45, z1 + 0.1)):
            self.detail.sweep(poly, [(-inset - 0.05, a), (0.1, a), (0.1, b), (-inset - 0.05, b)], mat)
        self.blocks.append((poly, k0, k1, inset + wall_t))
        for k in range(k0, k1):
            self.voids.loft(poly, [(-inset - wall_t, zz[k]), (-inset - wall_t, zz[k + 1] - 0.5)], "Inside")

    def carcass(self):
        me = self.steps[0][1].mesh()
        for op, s in self.steps[1:]:
            me = K.boolean(me, s, op)
        if self.late:
            me = K.boolean(me, self.late, "DIFFERENCE")
            det = K.boolean(self.detail.mesh(), self.late, "DIFFERENCE")
        else:
            det = self.detail.mesh()
        if self.extra.f:
            det = K.join([det, self.extra.mesh()])
        return me, det

    # ---- damage
    def bite(self, c, R, Rz, seed, soup):
        """A ragged hole round a vertical axis at c. Floors reach further into it than walls do. Returns what the dressing needs."""
        rng = np.random.default_rng(seed)
        n = int(2 * math.pi * R / 0.92)
        th = np.arange(n) * 2 * math.pi / n
        zz = self.z
        rows = []
        lo, hi = c[2] - Rz, c[2] + Rz
        slab = {}
        ks = [k for k in range(len(zz)) if lo + 0.6 < zz[k] - 0.5 and zz[k] < hi - 0.6]

        def env(z):
            return max(0.22, math.sqrt(max(0.0, 1 - ((z - c[2]) / Rz) ** 2)))

        def wall(z, s):
            arc = th * R
            r = R * env(z) * (0.90 + 0.16 * wave(th, seed + s, 5) * np.sin(th / 2) ** 0.3)
            r += 0.13 * R ** 0.75 * cells(arc, z, 1.5, seed + 1) + 0.35 * cells(arc, z, 0.7, seed + 2) + rng.uniform(-0.1, 0.1, n)
            return np.maximum(r, 0.8)

        def put(z, r, jz):
            rows.append((np.full(n, z) + rng.uniform(-jz, jz, n), r))

        put(lo, wall(lo, 1) * 0.5, 0.0)
        edges = [lo] + [e for k in ks for e in (zz[k] - 0.5, zz[k])] + [hi]
        for i in range(0, len(edges), 2):
            a, b = edges[i], edges[i + 1]
            if i:
                a += 0.12
            if i + 2 < len(edges):
                b -= 0.12
            m = max(1, int(round((b - a) / 1.15)))
            for j in range(m):                      # courses of masonry: each keeps its line, then jumps
                h0, h1 = a + (b - a) * j / m + 0.03, a + (b - a) * (j + 1) / m - 0.03
                r = wall((h0 + h1) / 2, 50)
                put(h0, r, 0.02)
                put(h1, r + rng.uniform(-0.1, 0.1, n), 0.02)
            if i + 2 < len(edges):
                k = ks[i // 2]
                r = wall(zz[k], 300 + k) * np.clip(rng.uniform(0.55, 0.92) + 0.2 * wave(th * 1.3, seed + 900 + k), 0.4, 1.0)
                slab[k] = r
                put(zz[k] - 0.62, r * 1.03, 0.03)
                put(zz[k] - 0.3, r * 0.97 + rng.uniform(-0.12, 0.12, n), 0.05)
                put(zz[k] + 0.09, r + rng.uniform(-0.1, 0.1, n), 0.03)
        put(hi, wall(hi, 2) * 0.5, 0.0)
        hs = [r[0].mean() for r in rows]
        order = np.argsort(hs)
        P = []
        last = -1e9
        for i in order:
            z, r = rows[i]
            z = np.maximum(z, last + 0.03)
            last = z.max()
            P.append(np.column_stack([c[0] + r * np.cos(th), c[1] + r * np.sin(th), z]))
        s = Soup()
        s.rings(P, "Inside")
        self._tri(s)
        soup.join(s)
        return dict(c=c, R=R, Rz=Rz, slab=slab, th=th, env=env, seed=seed)

    @staticmethod
    def _tri(s):
        """Splits uneven quads into triangles, so that the solver and the UVs see flat faces."""
        F, M = [], []
        for f, m in zip(s.f, s.m):
            if len(f) == 4:
                F += [[f[0], f[1], f[2]], [f[0], f[2], f[3]]]
                M += [m, m]
            else:
                F.append(f)
                M.append(m)
        s.f, s.m, s.uv, s.s = F, M, [None] * len(F), [False] * len(F)

    def lump(self, c, r, seed, soup, squash=(1, 1, 1)):
        rng = np.random.default_rng(seed)
        n, k = 18, 9
        th = np.arange(n) * 2 * math.pi / n
        P = []
        for j in range(k):
            a = math.pi * (j + 0.35) / (k - 0.3)
            q = r * math.sin(a) * (1 + 0.28 * wave(th * 2, seed + j // 2) * np.sin(th / 2) ** 0.4) * rng.uniform(0.82, 1.15, n)
            P.append(np.column_stack([c[0] + q * np.cos(th) * squash[0], c[1] + q * np.sin(th) * squash[1], np.full(n, c[2] - r * squash[2] * math.cos(a))]))
        s = Soup()
        s.rings(P, "Inside")
        self._tri(s)
        soup.join(s)

    def rods(self, S, p, d, length, rng, mat="Rust", r=0.035, sag=0.5):
        """One bent reinforcing bar: starts at p inside the concrete, leaves along d."""
        d = np.asarray(d, float) / np.linalg.norm(d)
        q = np.array(p, float)
        pts = [q - d * 0.45]
        k = 3
        for i in range(k):
            pts.append(q.copy())
            d = d + rng.normal(0, 0.16, 3) + np.array([0, 0, -sag * rng.uniform(0.1, 0.7)])
            d /= np.linalg.norm(d)
            q = q + d * length / k
        S.path(pts, ngon(3, r * 1.15), mat)

    def beam(self, S, p, d, length, rng, h=0.42, w=0.24, mat="Rust", sag=0.35):
        """A torn steel I-beam."""
        d = np.asarray(d, float) / np.linalg.norm(d)
        q = np.array(p, float)
        pts = [q - d * 1.0, q]
        for i in range(3):
            d = d + np.array([rng.normal(0, 0.07), rng.normal(0, 0.07), -sag * rng.uniform(0.0, 0.7)])
            d /= np.linalg.norm(d)
            q = q + d * length / 3
            pts.append(q)
        a, b, t = w / 2, h / 2, 0.035
        prof = [(-a, -b), (a, -b), (a, -b + t), (t / 2, -b + t), (t / 2, b - t), (a, b - t), (a, b), (-a, b), (-a, b - t), (-t / 2, b - t), (-t / 2, -b + t), (-a, -b + t)]
        S.path(pts, prof, mat)

    def dress_bite(self, b, S):
        """Everything that sticks out of the wound."""
        rng = np.random.default_rng(b["seed"] + 5)
        c, th = np.array(b["c"]), b["th"]
        zz = self.z
        for k, r in b["slab"].items():
            plan = self.solid_at(min(k, max(q[2] for q in self.blocks) - 1))
            if plan is None:
                continue
            under = self.solid_at(k - 1)
            deep = offset(plan if under is None else under, -1.0)
            flap = 0
            for i in range(0, len(th)):
                out = np.array([math.cos(th[i]), math.sin(th[i]), 0.0])
                p = c * (1, 1, 0) + out * (r[i] + 0.1) + (0, 0, zz[k] - 0.25)
                if not inside(deep, p[0], p[1]) or not inside(deep, *(p + out)[:2]):
                    continue
                if abs(p[0]) < self.core[0] / 2 + 0.3 and abs(p[1]) < self.core[1] / 2 + 0.3:
                    continue
                if rng.random() < 0.62:
                    self.rods(S, p + (0, 0, rng.uniform(-0.15, 0.15)), -out + rng.normal(0, 0.25, 3) * (1, 1, 0.5), rng.uniform(0.7, 2.4), rng)
                if rng.random() < 0.10:
                    self.beam(S, p + (0, 0, -0.42), -out + rng.normal(0, 0.2, 3) * (1, 1, 0.2), rng.uniform(1.2, 4.0), rng)
                if rng.random() < 0.07 and flap < 2:
                    flap += 1
                    self.flap(S, p, -out, rng)
                if rng.random() < 0.30:
                    q = p + out * rng.uniform(0.2, 3.0)
                    s = rng.uniform(0.18, 0.6)
                    self.crumb(S, (q[0], q[1], zz[k] + s * 0.3), s, rng)
        if self.skin:                       # mullions torn loose, curling out of the upper rim
            for f in sides(self.plan_at_z(c[2])):
                d = np.dot(c[:2] - f.a, f.n)
                if abs(d) > b["R"] * 0.8:
                    continue
                half = math.sqrt(b["R"] ** 2 - d * d)
                mid = np.dot(c[:2] - f.a, f.t)
                for u in np.arange(max(0.75, mid - half), min(f.L - 0.5, mid + half), 1.5):
                    if rng.random() < 0.3:
                        continue
                    for s in (1, -1):
                        z = c[2] + s * b["Rz"] * math.sqrt(max(0, 1 - ((u - mid) / half) ** 2)) * 0.92
                        L = rng.uniform(1.5, 5.5) * (1 if s > 0 else 0.5)
                        x = f.at(u + rng.uniform(-0.1, 0.1), 0.02, z + 1.8 * s)
                        bend, side = rng.uniform(0.05, 0.5), rng.uniform(-0.3, 0.3)
                        pts = [x + np.array([*(f.n * bend * L * q ** 2 + f.t * side * L * q ** 2), -s * (1.8 + L) * q]) for q in np.linspace(0, 1, 6)]
                        S.path(pts, [(-0.05, -0.12), (0.05, -0.12), (0.05, 0.12), (-0.05, 0.12)], self.skin, up=np.array([*f.n, 0.0]))
        # columns that stood in the hole: some whole, most snapped
        for x, y, size, top in self.columns:
            d = math.hypot(x - c[0], y - c[1])
            a = math.atan2(y - c[1], x - c[0]) % (2 * math.pi)
            i = int(a / (2 * math.pi) * len(th)) % len(th)
            for k in range(max(1, int(np.searchsorted(zz, c[2] - b["Rz"])) - 1), min(top, len(zz) - 1)):
                if d > b["R"] * 1.15 or zz[k + 1] > c[2] + b["Rz"] + 4:
                    continue
                floor = d > b["slab"][k][i] + 0.4 if k in b["slab"] else True
                ceil = d > b["slab"][k + 1][i] + 0.4 if k + 1 in b["slab"] else True
                H = zz[k + 1] - 0.5 - zz[k]
                if floor and ceil and rng.random() < 0.65:
                    S.box(x - size / 2 + 0.02, x + size / 2 - 0.02, y - size / 2 + 0.02, y + size / 2 - 0.02, zz[k] - 0.15, zz[k + 1] - 0.35, "Inside")
                    continue
                h = rng.uniform(0.25, 0.6) * H
                if floor:
                    self.broken_column(S, x, y, size * 0.96, zz[k] - 0.15, zz[k] + h, rng)
                if ceil:
                    self.broken_column(S, x, y, size * 0.96, zz[k + 1] - 0.35, zz[k] + h + rng.uniform(0.3, 1.0), rng)

    def crumb(self, S, p, s, rng):
        A = np.linalg.qr(rng.normal(size=(3, 3)))[0]
        a = A * (s * rng.uniform(0.35, 1.0, 3))[None]
        S.obox(p, a[:, 0], a[:, 1], a[:, 2], "Inside")

    def broken_column(self, S, x, y, size, z0, z1, rng):
        """From a slab at z0 towards z1 (up or down), with a rough end and its bars showing."""
        n = 8
        h = size / 2
        p = np.array([(-h, -h), (0, -h), (h, -h), (h, 0), (h, h), (0, h), (-h, h), (-h, 0)]) + (x, y)
        s = 1 if z1 > z0 else -1
        A = np.column_stack([p, np.full(n, z0)])
        B = np.column_stack([p, z1 + rng.uniform(-0.45, 0.45, n)])
        C = np.column_stack([(p - (x, y)) * 0.45 + (x, y), z1 + rng.uniform(-0.2, 0.5, n) * s])
        T = Soup()
        T.rings([A, B, C] if s > 0 else [C, B, A], "Inside")
        self._tri(T)
        S.join(T)
        for i in (0, 2, 4, 6):
            q = (p[i] - (x, y)) * 0.72 + (x, y)
            self.rods(S, (q[0], q[1], z1 - 0.2 * s), (0, 0, s), rng.uniform(0.5, 1.5), rng, r=0.035, sag=0.25)

    def flap(self, S, p, d, rng):
        """A piece of floor that broke and hangs by its bars."""
        w, L = rng.uniform(1.6, 3.4), rng.uniform(1.6, 3.2)
        a = math.radians(rng.uniform(45, 82))
        d = np.array([d[0], d[1], 0.0])
        d /= np.linalg.norm(d)
        t = np.array([-d[1], d[0], 0.0])
        go = d * math.cos(a) - np.array([0, 0, math.sin(a)])
        nn = np.cross(t, go)
        m = 7
        top = []
        us = np.linspace(-w / 2, w / 2, m)
        edge0 = [(u, rng.uniform(-0.15, 0.1)) for u in us]
        edge1 = [(u * rng.uniform(0.8, 1.0), L * rng.uniform(0.7, 1.1)) for u in us]
        pts = np.array(edge0 + edge1[::-1])
        if area2(pts) < 0:
            pts = pts[::-1]
        o = np.array(p) + (0, 0, -0.05)
        A = np.array([o + t * u + go * v + nn * 0.13 for u, v in pts])
        B = np.array([o + t * u + go * v - nn * 0.13 for u, v in pts])
        T = Soup()
        T.rings([B, A] if np.dot(np.cross(t, go), nn) > 0 else [A, B], "Inside")
        S.join(T)
        for u in np.arange(-w / 2 + 0.2, w / 2, 0.55):
            self.rods(S, o + t * u + go * (L * 0.66), go, rng.uniform(0.6, 1.6), rng, sag=0.3)

    def spall(self, rng, zlo, zhi, count, size=(0.9, 2.2)):
        """Shallow broken patches on the outer walls, one cutter each."""
        out = []
        for i in range(count):
            z = rng.uniform(zlo, zhi)
            f = sides(self.plan_at_z(z))
            f = f[rng.choice(len(f), p=np.array([q.L for q in f]) / sum(q.L for q in f))]
            r = rng.uniform(*size)
            x, y = f.xy(rng.uniform(0, f.L), r * 0.42)
            out.append(Soup())
            self.lump((x, y, z), r, int(rng.integers(1 << 30)), out[-1], (1, 1, rng.uniform(0.8, 1.5)))
        return out

    def smash(self, soups, rng, bites, far=1.9, extra=0.02):
        """Windows blown in near the wounds, and here and there elsewhere. Neighbouring sides go to different cutters."""
        n = 0
        for f, u0, u1, z0, z1, g, k in self.windows:
            c = f.at((u0 + u1) / 2, -g, (z0 + z1) / 2)
            p = extra
            for b in bites:
                e = np.linalg.norm((c - b["c"]) / (b["R"], b["R"], b["Rz"]))
                if e < 0.8:
                    p = 0
                    break
                p = max(p, 0.85 * (1 - (e - 0.8) / (far - 0.8)))
            if rng.random() < p:
                w = u1 - u0
                a, h = u0 + 0.05, z1 - z0
                pts = [(a, z0 + 0.04), (u1 - 0.05, z0 + 0.04), (u1 - 0.05, z0 + h * rng.uniform(0.5, 1.0)), (a + w * rng.uniform(0.5, 0.8), z1 - h * rng.uniform(0, 0.25)),
                       (a + w * rng.uniform(0.2, 0.45), z1 - 0.04), (a, z0 + h * rng.uniform(0.6, 0.95))]
                soups[f.index % 2].fplate(f, pts, -g - 0.75, -g + 0.3, "Inside")
                n += 1
        return n


# ------------------------------------------------------------------------------------------------ the four meshes of a tower
def uneven(b, cut, seed):
    """The surface between Stump and Top as a solid that fills everything below it; also returns its height as a function."""
    rng = np.random.default_rng(seed)
    n, half = 116, 29.0
    g = np.linspace(-half, half, n)
    X, Y = np.meshgrid(g, g, indexing="ij")
    H = 1.3 * np.sin(X * 0.13 + 1.1 + seed) * np.cos(Y * 0.17 + 0.4) + 0.8 * wave(X * 0.42 + Y * 0.25, seed) + 0.7 * wave(Y * 0.51 - X * 0.2, seed + 1)
    H += 1.15 * cells(X, Y, 2.3, seed) + 0.5 * cells(X, Y, 1.0, seed + 5) + rng.uniform(-0.12, 0.12, (n, n))
    H = cut + np.clip(H, -3.4, 3.4)
    X = X + rng.uniform(-0.14, 0.14, (n, n))
    Y = Y + rng.uniform(-0.14, 0.14, (n, n))
    idx = np.arange(n * n).reshape(n, n)
    V = np.column_stack([X.ravel(), Y.ravel(), H.ravel()])
    F = []
    for i in range(n - 1):
        for j in range(n - 1):
            a, b_, c, d = idx[i, j], idx[i + 1, j], idx[i + 1, j + 1], idx[i, j + 1]
            F += [(a, b_, c), (a, c, d)] if (i + j) % 2 else [(a, b_, d), (b_, c, d)]
    rim = list(idx[:-1, 0]) + list(idx[-1, :-1]) + list(idx[:0:-1, -1]) + list(idx[0, :0:-1])
    base = len(V)
    low = V[rim].copy()
    low[:, 2] = -5
    V = np.vstack([V, low])
    m = len(rim)
    F += [(base + i, base + (i + 1) % m, rim[(i + 1) % m], rim[i]) for i in range(m)]
    F.append(tuple(base + i for i in range(m))[::-1])
    s = Soup()
    s.add(V, F, "Inside")

    def height(x, y):
        i, j = int(np.clip((x + half) / (2 * half) * (n - 1), 0, n - 1)), int(np.clip((y + half) / (2 * half) * (n - 1), 0, n - 1))
        return float(H[i, j])
    return s, height


def torn(b, height, s, seed):
    """Bars and beams along the torn edge; s = +1 on the Stump, -1 on the Top."""
    rng = np.random.default_rng(seed)
    S = Soup()
    plan = b.plan_at_z(height(0, 0))
    ins = b.solid_inset(height(0, 0))
    for f in sides(offset(plan, -ins + 0.22)):
        u = 0.5
        while u < f.L - 0.4:
            x, y = f.xy(u, 0)
            z = height(x, y)
            b.rods(S, (x, y, z - 0.15 * s), np.array([*(f.n * rng.uniform(-0.3, 0.6)), s]), rng.uniform(0.6, 2.3), rng, r=0.04, sag=0.35 if s > 0 else -0.1)
            u += rng.choice([0.35, 0.5, 1.3])
    for x, y, size, top in b.columns:
        z = height(x, y)
        for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            b.rods(S, (x + i * size * 0.33, y + j * size * 0.33, z - 0.3 * s), (0, 0, s), rng.uniform(1.0, 2.6), rng, r=0.045, sag=0.2 * s)
    for i in range(26):
        x, y = rng.uniform(-0.5, 0.5, 2) * b.core
        side = rng.integers(4)
        x, y = [(x, -b.core[1] / 2 + 0.3), (x, b.core[1] / 2 - 0.3), (-b.core[0] / 2 + 0.3, y), (b.core[0] / 2 - 0.3, y)][side]
        b.rods(S, (x, y, height(x, y) - 0.3 * s), (0, 0, s), rng.uniform(1.0, 2.8), rng, r=0.045, sag=0.2 * s)
    return S


def make_tower(b, cut, bites, tiers, height, spalls=9, chops=()):
    """bites: [(centre, radius, half height)]; chops: extra cutters for lost parapets [(centre, radius, squash)]."""
    b.solid_inset = lambda z: next(ins for p, k0, k1, ins in b.blocks if b.z[k0] <= z < b.z[k1])
    solid, detail = b.carcass()
    log("solid", len(solid.polygons), "faces")
    parts = {"": K.join([K.triangulate(solid.copy()), K.triangulate(detail.copy()), K.triangulate(b.mast.mesh())])}

    rng = np.random.default_rng(b.seed + 77)
    cuts, wounds = [], []
    for i, (c, R, Rz) in enumerate(bites):
        cuts.append(Soup())
        wounds.append(b.bite(np.array(c, float), R, Rz, b.seed * 13 + i * 101, cuts[-1]))
    for i, (c, r, sq) in enumerate(chops):
        cuts.append(Soup())
        b.lump(c, r, b.seed + 500 + i, cuts[-1], sq)
    cuts += b.spall(rng, cut + 8, height * 0.8, spalls)
    holes = [Soup(), Soup()]
    n = b.smash(holes, rng, wounds)
    cuts += holes
    hurt = K.boolean(solid, cuts, "DIFFERENCE")
    log("bites", len(hurt.polygons), "faces,", n, "windows broken")
    det = K.boolean(detail, cuts, "DIFFERENCE")
    D = Soup()
    for w in wounds:
        b.dress_bite(w, D)
    b.broken_mast(D)
    whole_pieces = [hurt, det, D.mesh()]                    # kept as the solver made them: it wants its own clean output back
    pieces = [K.triangulate(p.copy()) for p in whole_pieces]
    log("triangles: solid %d, details %d, torn ends %d" % tuple(len(p.polygons) for p in pieces))
    wreck = K.join(pieces)
    faces, k, vol = K.loose(wreck)
    wreck = K.remove_faces(wreck, faces)
    log("removed", k, "floating shells, %.1f m3" % vol)
    parts["_Damaged"] = wreck

    below, hfun = uneven(b, cut, b.seed + 3)
    for key, op, s in (("_Stump", "INTERSECT", 1), ("_Top", "DIFFERENCE", -1)):
        me = [K.triangulate(K.boolean(p.copy(), below, op)) for p in whole_pieces[:2]]
        ends = K.boolean(whole_pieces[2].copy(), below, op, may_be_empty=True)      # wounds may all lie above the cut
        me += [K.triangulate(ends)] if ends else []
        me = K.join(me + [K.triangulate(torn(b, hfun, s, b.seed + 9 + s).mesh())])
        faces, k, vol = K.loose(me)
        me = K.remove_faces(me, faces)
        log(key[1:], "removed", k, "floating shells, %.1f m3" % vol)
        parts[key] = me
    for key, me in parts.items():
        save(me, b.name + key)
    tiers = [[round(float(v), 2) for v in t] for t in tiers]
    entry = {"name": b.name, "type": b.name.split("_")[0], "class": "Strong", "height": height, "size": [42.0, 46.0], "cut": cut, "tiers": tiers,
             "holes": [[*c, r, r, rz] for c, r, rz in bites]}
    with open(os.path.join(OUT, "_%s.part.json" % b.name), "w") as f:
        json.dump(entry, f)


def save(me, name):
    ob = K.finish(me, name)
    r = K.report(ob.data)
    path = os.path.join(OUT, "SM_%s.fbx" % name)
    ob.name = "SM_" + name
    K.export(ob, path)
    log(name, "%.1f MB" % (os.path.getsize(path) / 1e6), r)
    bpy.data.objects.remove(ob)


# ------------------------------------------------------------------------------------------------ ornaments
def fins(mat):
    def f(D, fr, u0, u1, a, b, d, k):
        w = u1 - u0
        for i in range(3):
            c = u0 + w * (i + 0.5) / 3
            h = w * 0.11
            D.prism([fr.xy(c - h, d - 0.05), fr.xy(c + h, d - 0.05), fr.xy(c, d + 0.13)], a, b - (0.18 if i != 1 else 0.0), mat)
    return f


def studs(mat):
    def f(D, fr, u0, u1, a, b, d, k):
        D.stud(fr, u0 + 0.12, u1 - 0.12, a + 0.05, b - 0.05, d - 0.03, d + 0.16, mat)
    return f


def chevrons(mat):
    def f(D, fr, u0, u1, a, b, d, k):
        c, w = (u0 + u1) / 2, (u1 - u0) / 2 - 0.08
        h = (b - a) / 3.2
        for i in range(2):
            z = a + i * h * 1.35
            D.fplate(fr, [(c - w, z), (c, z + h * 0.95), (c + w, z), (c + w, z + h * 0.6), (c, z + h * 1.55), (c - w, z + h * 0.6)], d - 0.05, d + 0.09, mat)
    return f


# ------------------------------------------------------------------------------------------------ shared pieces
def machine(S, x, y, z, w, d, h, body="Steel", dark="PaintedMetal__3C3F3D", fans=2):
    """An air-handling unit or cooling tower on skids."""
    S.box(x - w / 2 + 0.2, x + w / 2 - 0.2, y - d / 2 + 0.2, y + d / 2 - 0.2, z - 0.1, z + 0.35, dark)
    S.loft(rect(w, d, x, y), [(-0.04, z + 0.3), (0, z + 0.34), (0, z + h - 0.04), (-0.04, z + h)], body)
    for i in range(6):
        q = z + 0.55 + (h - 1.0) * i / 6
        S.box(x - w / 2 - 0.05, x + w / 2 + 0.05, y - d / 2 + 0.3, y + d / 2 - 0.3, q, q + 0.07, dark)
        S.box(x - w / 2 + 0.3, x + w / 2 - 0.3, y - d / 2 - 0.05, y + d / 2 + 0.05, q, q + 0.07, dark)
    for i in range(fans):
        c = x + (i - (fans - 1) / 2) * w / fans
        r = min(w / fans, d) * 0.38
        S.lathe(c, y, [(r, z + h - 0.05), (r * 1.05, z + h + 0.45), (r * 0.9, z + h + 0.45), (r * 0.88, z + h + 0.1)], dark, 14)


def bulkhead(S, x, y, z, w, d, h, wall, dark="PaintedMetal__3C3F3D"):
    S.loft(rect(w, d, x, y), [(0, z - 0.2), (0, z + h), (0.15, z + h + 0.02), (0.15, z + h + 0.22), (0, z + h + 0.26)], wall, "RoofTar")
    f = sides(rect(w, d, x, y))[0]
    S.fbox(f, w / 2 - 0.55, w / 2 + 0.55, -0.1, 0.06, z - 0.05, z + 2.1, dark)


def lamp(S, f, u, z, mat, light, r=0.28):
    """A wall lantern."""
    c = f.xy(u, 0.42)
    S.fbox(f, u - 0.07, u + 0.07, -0.1, 0.45, z - 0.5, z - 0.38, mat)
    S.lathe(c[0], c[1], [(0.06, z - 0.75), (r * 0.8, z - 0.42), (r * 0.8, z - 0.36)], mat, 8, None, False)
    S.lathe(c[0], c[1], [(r * 0.7, z - 0.38), (r, z + 0.4)], light, 8, None, False)
    S.lathe(c[0], c[1], [(r * 1.15, z + 0.38), (r * 0.8, z + 0.55), (0.04, z + 0.95)], mat, 8, None, False)


# ------------------------------------------------------------------------------------------------ Spire_A
def shop_floor(b, poly, top, st, frames, sign, portal=(0, 2), granite="Limestone__7E7872", light="Light__F0B060", portal_w=9.4, stone="Limestone"):
    """Street level of a stone tower: granite plinth, tall shop windows, bronze frames, portals on two sides, service doors."""
    D = b.detail
    for f in sides(poly):
        win, ps, m = st.layout(f.L)
        g = st.glass_d
        doorway = [w for w in win if abs((w[0] + w[1]) / 2 - f.L / 2) < portal_w / 2 + 0.5] if f.index in portal else []
        for i, (u0, u1) in enumerate(win):
            if (u0, u1) in doorway:
                continue
            z0, z1 = st.sill, top - st.head
            # bronze shop frame with a transom and a sign band
            for a, c in ((u0 - 0.05, u0 + 0.16), (u1 - 0.16, u1 + 0.05)):
                D.fbox(f, a, c, -g - 0.05, -g + 0.2, z0 - 0.1, z1 + 0.05, frames)
            D.fbox(f, u0, u1, -g - 0.05, -g + 0.24, z0 - 0.12, z0 + 0.1, frames)
            D.fbox(f, u0, u1, -g - 0.05, -g + 0.2, z0 + 2.55, z0 + 2.7, frames)
            for q in np.linspace(u0, u1, 6 if i % 2 else 5)[1:-1]:
                D.fbox(f, q - 0.03, q + 0.03, -g - 0.05, -g + 0.1, z0, z1, frames)
            kind = b.rng.integers(5)
            if f.index in portal and kind < 4 or kind < 2:
                D.fbox(f, u0 + 0.05, u1 - 0.05, -g - 0.05, -g + 0.32, z1 - 0.95, z1 - 0.1, sign if kind % 2 else frames)
                D.fbox(f, u0 + 0.25, u1 - 0.25, -g + 0.28, -g + 0.36, z1 - 0.42, z1 - 0.34, light)
            if kind in (1, 3) and f.index in portal:
                # a door between the panes
                c = (u0 + u1) / 2
                D.fbox(f, c - 0.75, c + 0.75, -g - 0.05, -g + 0.16, 0.0, z0 + 0.1, frames)
                D.fbox(f, c - 0.78, c - 0.66, -g - 0.05, -g + 0.2, 0.0, z0 + 2.6, frames)
                D.fbox(f, c + 0.66, c + 0.78, -g - 0.05, -g + 0.2, 0.0, z0 + 2.6, frames)
            if f.index not in portal and kind == 4:
                D.fbox(f, u0 - 0.02, u1 + 0.02, -g - 0.05, -g + 0.12, 0.0, z0 + 3.0, frames)
            if kind in (0, 3) and f.index in portal:
                # a folded canvas blind over the shop window
                p = [(-g + 0.05, z0 + 3.35), (0.75, z0 + 2.62), (0.75, z0 + 2.4), (0.68, z0 + 2.4), (-g + 0.05, z0 + 3.2)]
                V = [(*f.xy(u, d), z) for u in (u0 + 0.05, u1 - 0.05) for d, z in p]
                D.add(V, [(4, 3, 2, 1, 0), (5, 6, 7, 8, 9)] + [((i + 1) % 5, 5 + (i + 1) % 5, 5 + i, i) for i in range(5)], frames)
        if f.index in portal:
            portal_at(b, f, f.L / 2, portal_w, top, stone, granite, frames, light)
        for u0, u1, thin in ps:
            c = (u0 + u1) / 2
            if abs(c - f.L / 2) > portal_w / 2 + 0.6:
                D.fbox(f, u0 - 0.1, u1 + 0.1, -0.4, st.nib_d + 0.1, 0, 1.25, granite)
                if f.index in portal and int(round(c / st.bay)) % 2:
                    lamp(D, f, c, 4.0, frames, light)


def steps_up(c, a, h):
    """A stepped arch outline from the right foot over the top to the left foot."""
    half = [(a, -0.05), (a, h - 1.6), (a - 0.8, h - 1.6), (a - 0.8, h - 0.8), (a - 1.6, h - 0.8), (a - 1.6, h)]
    return [(c + u, z) for u, z in half] + [(c - u, z) for u, z in half[::-1]]


def portal_at(b, f, c, w, top, stone, granite, frames, light, h=10.0):
    """A tall stepped doorway cut into the base: niche, set-in jambs, bronze screen with glowing glass, doors, canopy."""
    N = Soup()
    N.fplate(f, [(u, z if z > 0 else -0.3) for u, z in steps_up(c, w / 2, h)], -1.05, 1.5, stone)
    b.late.append(N)
    D = b.extra
    for o, d, m in ((1.1, 0.26, stone), (0.5, 0.44, granite)):
        D.fplate(f, steps_up(c, w / 2 + o, h + o) + steps_up(c, w / 2 - 0.02, h - 0.02)[::-1], -0.6, d, m)
    for i, d in enumerate((-0.35, -0.7)):
        o = 0.4 * (i + 1)
        D.fplate(f, steps_up(c, w / 2 + 0.05, h + 0.05) + steps_up(c, w / 2 - o, h - o)[::-1], -1.2, d, stone)
    a = w / 2 - 0.85
    D.fplate(f, steps_up(c, a, h - 0.85), -1.3, -0.98, frames, light)
    for q in np.linspace(-a, a, 9):
        D.fbox(f, c + q - 0.06, c + q + 0.06, -1.2, -0.80, 0, h - 0.9 - max(0, abs(q) - a + 1.7), frames)
    for z in (2.95, 4.7, 6.3, 7.4):
        D.fbox(f, c - a, c + a, -1.2, -0.84, z, z + (0.45 if z < 3 else 0.12), frames)
    for i in range(8):
        for z in (4.95, 6.52):
            u = c - a + (i + 0.5) * a / 4
            D.stud(f, u - 0.28, u + 0.28, z, z + 0.7, -0.99, -0.85, frames)
    for j in range(5):
        u = c + (j - 2) * a * 0.42
        D.fbox(f, u - 0.66, u + 0.66, -1.15, -0.93, 0.02, 2.95, frames)
        D.fbox(f, u - 0.42, u + 0.42, -1.0, -0.90, 0.95, 2.6, frames, light)
        D.fbox(f, u - 0.04, u + 0.04, -0.95, -0.84, 0.2, 2.8, frames)
    D.fbox(f, c - w / 2 + 0.5, c + w / 2 - 0.5, -0.9, 2.2, 3.35, 3.7, frames)
    D.fbox(f, c - w / 2 + 0.9, c + w / 2 - 0.9, -0.6, 1.8, 3.27, 3.37, light)
    for q in np.linspace(-w / 2 + 0.7, w / 2 - 0.7, 13):
        D.fbox(f, c + q - 0.06, c + q + 0.06, 2.1, 2.3, 3.2, 4.0, frames)
    for q in (-1, 1):
        D.bar(f.at(c + q * (w / 2 - 1.2), 1.9, 3.6), f.at(c + q * (w / 2 - 0.6), -0.8, 6.4), 0.08, 0.08, frames)


# ------------------------------------------------------------------------------------------------ crowns
def arch(u0, u1, z0, z1, n=8, point=0.0):
    """An opening with a round (point 0) or pointed head."""
    c, w = (u0 + u1) / 2, (u1 - u0) / 2
    r = w * (1 + point)
    head = [(c + w * math.cos(a), z1 - r + r * math.sin(a) ** (1.0 if not point else 0.8)) for a in np.linspace(0, math.pi, n + 1)]
    return [(u0, z0), (u1, z0)] + head


def crown_step(b, poly, z0, z1, mat, light, period, margin, fin=0.32, rise=1.6, sill=1.2, head=1.5, dark=None):
    """One tier of a metal crown: a hollow drum with tall lit niches, pleated fins between them and a sawtooth rim."""
    S, C, D = Soup(), Soup(), b.extra
    S.loft(poly, [(0, z0 - 0.5), (0, z0 + 0.45), (0.18, z0 + 0.5), (0.18, z0 + 0.9), (0, z0 + 0.95), (0, z1 - 0.8), (0.15, z1 - 0.72), (0.15, z1 - 0.3), (0.3, z1 - 0.22),
                  (0.3, z1 - 0.05), (0.2, z1)], mat)
    b.add(S)
    b.voids.loft(poly, [(-1.35, z0 + 0.6), (-1.35, z1 - 0.7)], "Inside")
    for f in sides(poly):
        n = max(0, int((f.L - 2 * margin) / period + 1e-6))
        p = (f.L - 2 * margin) / n if n else 0
        for i in range(n):
            u0, u1 = margin + i * p + fin * 0.9, margin + (i + 1) * p - fin * 0.9
            q = arch(u0, u1, z0 + sill, z1 - head)
            T = Soup()
            T.fplate(f, q, -0.75, 1.0, mat)
            T.m[1] = light
            C.join(T)
            D.fplate(f, frame_of(u0, u1, z0 + sill, z1 - head), -0.2, 0.12, mat)
            c, w = (u0 + u1) / 2, u1 - u0
            for k in range(1, 3):
                x = u0 + w * k / 3
                D.fbox(f, x - 0.045, x + 0.045, -0.8, -0.35, z0 + sill - 0.05, z1 - head - w * 0.16 + 0.12, dark or mat)
            for h in np.arange(z0 + sill + 1.3, z1 - head - w * 0.5, 1.3):
                D.fbox(f, u0 - 0.05, u1 + 0.05, -0.8, -0.42, h - 0.04, h + 0.04, dark or mat)
        for i in range(n + 1):
            u = margin + i * p if n else f.L / 2
            for k, (h, o) in enumerate(((fin, rise), (fin * 0.55, rise + 0.8))):
                a = [f.xy(u - h, -0.25), f.xy(u + h, -0.25), f.xy(u + h * 0.25, 0.42 + 0.14 * k), f.xy(u - h * 0.25, 0.42 + 0.14 * k)]
                pts = np.array(K.ccw(a))
                c = pts.mean(0)
                D.rings([np.column_stack([pts, np.full(4, z0 + 0.2)]), np.column_stack([pts, np.full(4, z1 + o * 0.35)]), np.column_stack([(pts - c) * 0.08 + c, np.full(4, z1 + o)])], mat)
        # sawtooth rim between the fins
        for i in range(n):
            u0, u1 = margin + i * p, margin + (i + 1) * p
            D.fplate(f, [(u0, z1 - 0.3), (u1, z1 - 0.3), (u1, z1 + 0.05), ((u0 + u1) / 2, z1 + 0.95), (u0, z1 + 0.05)], -0.16, 0.12, mat)
    b.late.append(C)


def frame_of(u0, u1, z0, z1, t=0.16):
    """A raised border round an arched opening, as one outline cut open at the foot."""
    outer, inner = arch(u0 - t, u1 + t, z0, z1 + t), arch(u0, u1, z0, z1)
    return outer[1:] + outer[:1] + inner[:1] + inner[:1:-1] + inner[1:2]


# ------------------------------------------------------------------------------------------------ the four towers
def spire_a():
    z = [0.0, 7.0, 11.2] + [11.2 + 3.8 * i for i in range(1, 39)]      # 155.6 at storey 40
    b = Building("Spire_A", z, 41)
    stone, granite, bronze, light = "Limestone", "Limestone__7E7872", "PaintedMetal__5A5648", "Light__F0B060"
    metal = "Steel__EFE6D0"
    shop = Style(windows=1, bars=False, rails=(), sill=0.7, head=1.5, nib=0, parapet=0, wall_t=0.9, glass_d=0.62, band_d=0.12, spandrel=stone, frame=bronze)
    base = Style(ornament=chevrons(bronze), frame=bronze, spandrel=stone, wall_t=0.9)
    shaft = Style(ornament=studs(bronze), frame=bronze, spandrel="Terracotta__8A8474")
    top = Style(ornament=chevrons(bronze), frame=bronze, spandrel="Terracotta__8A8474", top_arch=True, rise=1.7)
    P = [rect(42, 46), cross(41, 45, 32.6, 32.6), cross(37, 45, 24.2, 24.2), cross(33.4, 39, 24.2, 24.2), cross(27, 31, 19.4, 19.4), cross(21, 24, 15.8, 15.8)]
    b.block(P[0], 0, 1, shop, parapet=False)
    b.block(P[0], 1, 7, base, over=P[1])
    b.block(P[1], 7, 11, shaft, over=P[2])
    b.block(P[2], 11, 16, shaft, over=P[3])
    b.block(P[3], 16, 22, shaft, over=P[4])
    b.block(P[4], 22, 36, top, over=P[5])
    b.block(P[5], 36, 40, top)
    shop_floor(b, P[0], z[1], shop, bronze, bronze, granite=granite, light=light)
    D = b.detail
    D.sweep(P[0], [(-0.4, 6.0), (0.12, 6.0), (0.3, 6.25), (0.3, 6.45), (0.18, 6.55), (0.18, 6.75), (-0.4, 6.85)], stone)
    D.sweep(P[0], [(-0.4, z[7] - 0.9), (0.24, z[7] - 0.8), (0.42, z[7] - 0.5), (0.42, z[7] - 0.3), (0.2, z[7] - 0.15), (-0.4, z[7] - 0.1)], stone)
    b.structure((6.6, 7.0), 0.85, (9.0, 10.0))
    h = z[40]
    for w, d, a, q, m in ((18.0, 20.4, h, h + 10.4, 1.1), (13.8, 15.8, h + 10.4, h + 19.4, 0.9), (9.8, 11.0, h + 19.4, h + 27.0, 0.75)):
        crown_step(b, cross(w, d, w - 2.6, d - 2.6), a, q, metal, light, 2.5, m - 0.2, dark=bronze)
    t = h + 27.0
    C, M = b.extra, b.mast
    lathe = [(3.3, t - 0.3), (3.3, t + 0.6), (2.9, t + 0.7), (2.9, t + 4.3), (3.35, t + 4.5), (3.35, t + 4.9), (2.3, t + 5.6), (1.9, t + 6.6), (1.0, t + 7.0), (0.75, t + 7.4)]
    C.lathe(0, 0, lathe, metal, 8, None, False, math.pi / 8)
    for i in range(8):
        a = i * math.pi / 4
        f = K.Frame((2.7 * math.cos(a) - 0.75 * -math.sin(a), 2.7 * math.sin(a) - 0.75 * math.cos(a)), (2.7 * math.cos(a) + 0.75 * -math.sin(a), 2.7 * math.sin(a) + 0.75 * math.cos(a)))
        C.fplate(f, arch(0.2, 1.3, t + 1.0, t + 4.0), -0.2, 0.04, metal, light)
        C.fbox(f, 0.71, 0.79, -0.1, 0.09, t + 1.0, t + 4.0, metal)
    M.lathe(0, 0, [(0.62, t + 7.0), (0.5, t + 11), (0.85, t + 11.2), (0.85, t + 11.5), (0.34, t + 11.8), (0.26, t + 17), (0.5, t + 17.2), (0.5, t + 17.4), (0.16, t + 17.7), (0.05, t + 23.5)], metal, 10, None, False)
    M.lathe(0, 0, [(0.3, t + 23.3), (0.42, t + 23.6), (0.3, t + 23.95)], "Light__FF3020", 8)
    for k in range(4):
        a = k * math.pi / 2 + math.pi / 4
        M.bar((1.9 * math.cos(a), 1.9 * math.sin(a), t + 6.2), (0.3 * math.cos(a), 0.3 * math.sin(a), t + 12), 0.14, 0.14, metal)
    for x, y in ((-18.2, 13), (18.2, -12), (13.5, 19.4)):
        machine(D, x, y, z[7], 2.6, 3.4, 2.4, metal, bronze, 1)
    bulkhead(D, -13.6, -18.2, z[11], 3.4, 4.0, 3.0, stone, bronze)

    def broken_mast(S):
        rng = np.random.default_rng(5)
        b.beam(S, (0, 0, t + 7.1), (0.5, 0.2, 1), 5.0, rng, 0.5, 0.5, metal, 0.5)
    b.broken_mast = broken_mast
    make_tower(b, 20.0, [((-17, -20, 62), 13.5, 15), ((14, 13, 96), 13.0, 17), ((-11, -14, 131), 9.5, 13), ((17, -21, 40.5), 8.5, 8.5)],
               [[42, 46, 0, z[7]], [41, 45, z[7], z[16]], [33.4, 39, z[16], z[22]], [27, 31, z[22], z[36]], [21, 24, z[36], h + 10.4], [13.8, 15.8, h + 10.4, 190.0]],
               190.0, chops=[((19, 20, z[7] + 1), 3.5, (1.3, 1, 0.8)), ((5, -19.5, z[22] + 1), 3.2, (1.4, 1, 0.8)), ((9.6, -9.6, h + 9), 3.6, (1, 1, 1.4))])


def spire_b():
    z = [0.0] + [7.5 + 3.7 * i for i in range(52)]                       # 196.2 at storey 52
    b = Building("Spire_B", z, 58)
    brick, stone, granite, green, light = "BrickBrown", "Limestone", "Limestone__6B6560", "PaintedMetal__3E4A42", "Light__F0B060"
    copper = "PaintedMetal__8FA99C"
    shop = Style(windows=1, bay=4.2, bars=False, rails=(), sill=0.7, head=1.6, nib=0, parapet=0, wall_t=0.9, band_d=0.12, frame=green)
    base = Style(bay=4.2, wall=stone, frame=green, ornament=fins(green), wall_t=0.9, rise=0.7)
    low = Style(bay=3.7, pier_w=1.0, thin_w=0.36, wall=brick, spandrel=brick, frame=green, ornament=studs(stone), nib=0.46, band_d=0.22, parapet=1.3)
    shaft = Style(bay=3.7, pier_w=1.0, thin_w=0.36, wall=brick, spandrel=brick, frame=green, ornament=studs(green), nib=0.5, nib_d=0.32, band_d=0.34, glass_d=0.7, parapet=1.4, rise=1.6, top_arch=True)
    P = [rect(42, 46), cham(40.6, 44.6, 5.5), cross(35, 45 - 5.0, 23.6, 27.3), cham(27.6, 31.3, 5.2), cham(23.4, 26.4, 4.4)]
    b.block(P[0], 0, 1, shop, parapet=False)
    b.block(P[0], 1, 6, base, over=P[1])
    b.block(P[1], 6, 13, low, over=P[2])
    b.block(P[2], 13, 23, low, over=P[3])
    b.block(P[3], 23, 45, shaft, over=P[4])
    b.block(P[4], 45, 52, shaft)
    shop_floor(b, P[0], z[1], shop, green, green, granite=granite, light=light)
    D, C, M = b.detail, b.extra, b.mast
    D.sweep(P[0], [(-0.4, 6.4), (0.12, 6.4), (0.32, 6.7), (0.32, 6.95), (0.18, 7.1), (0.18, 7.3), (-0.4, 7.4)], stone)
    D.sweep(P[0], [(-0.4, z[6] - 0.9), (0.28, z[6] - 0.8), (0.5, z[6] - 0.45), (0.5, z[6] - 0.25), (0.2, z[6] - 0.1), (-0.4, z[6] - 0.05)], stone)
    for k, p in ((13, 1), (23, 2), (45, 3), (52, 4)):       # pale string courses break up the brick
        D.sweep(P[p], [(-0.45, z[k] - 0.45), (0.1, z[k] - 0.45), (0.36, z[k] - 0.2), (0.36, z[k] + 0.35), (0.2, z[k] + 0.55), (-0.45, z[k] + 0.6)], stone)
    b.structure((6.6, 7.0), 0.85, (9.0, 10.0))
    h = z[52]
    drum = cham(18.6, 21.6, 4.0)
    crown_step(b, drum, h, h + 13.0, copper, light, 2.9, 0.35, fin=0.36, rise=2.2, sill=1.8, head=1.9, dark=green)
    t = h + 13.0
    roof = Soup()
    cone = [(-0.7, t - 0.4), (-0.7, t + 0.5), (-1.3, t + 2.6), (-3.0, t + 9.0), (-4.4, t + 15.6), (-5.5, t + 22.4), (-6.0, t + 26.5)]
    roof.loft(drum, cone, copper)
    b.add(roof)
    b.voids.loft(drum, [(o - 1.1, q) for o, q in ((-1.0, t + 0.4), (-3.0, t + 8.5), (-5.0, t + 17.0))], "Inside")
    for i in range(8):                                                    # standing seams, thick on the hips
        for j in range(len(cone) - 1):
            a, c = offset(drum, cone[j][0]), offset(drum, cone[j + 1][0])
            z0, z1 = cone[j][1], cone[j + 1][1]
            i2 = (i + 1) % 8
            C.bar((*a[i], z0 - 0.1), (*c[i], z1 + 0.1), 0.42, 0.42, copper)
            L = np.linalg.norm(a[i2] - a[i])
            n = max(1, int(np.linalg.norm(offset(drum, cone[-1][0])[i2] - offset(drum, cone[-1][0])[i]) / 0.5)) if L > 5 else 1
            n = {True: 8, False: 3}[L > 7.5]
            for q in np.arange(1, n) / n:
                C.bar((*(a[i] + (a[i2] - a[i]) * q), z0 - 0.02), (*(c[i] + (c[i2] - c[i]) * q), z1 + 0.02), 0.11, 0.2, copper)
    for i in (0, 2, 4, 6):                                                # lit dormers on two levels
        f0 = sides(drum)[i]
        for u, q, w, hh, out in ((0.27, 3.2, 1.9, 4.2, -1.3), (0.73, 3.2, 1.9, 4.2, -1.3), (0.5, 11.2, 1.7, 3.6, -3.1)):
            c = f0.L * u
            C.fplate(f0, [(c - w / 2, t + q), (c + w / 2, t + q), (c + w / 2, t + q + hh - w * 0.8), (c, t + q + hh + 0.4), (c - w / 2, t + q + hh - w * 0.8)], out - 2.4, out, copper)
            C.fplate(f0, arch(c - w / 2 + 0.32, c + w / 2 - 0.32, t + q + 0.45, t + q + hh - 0.9), out - 0.3, out + 0.03, copper, light)
            C.fbox(f0, c - 0.04, c + 0.04, out - 0.2, out + 0.09, t + q + 0.4, t + q + hh - 0.95, copper)
            for s in (-1, 1):
                C.bar(f0.at(c + s * (w / 2 + 0.18), out - 0.9, t + q + hh - w * 0.8 - 0.1), f0.at(c, out - 0.9, t + q + hh + 0.5), 2.2, 0.14, copper, up=np.array([*(f0.t * s * 0.6), 0.8]))
    e = t + 26.5
    C.lathe(0, 0, [(3.9, e - 0.5), (3.9, e + 0.3), (2.7, e + 0.5), (2.6, e + 3.4), (3.1, e + 3.6), (3.1, e + 3.9), (1.5, e + 4.8), (0.6, e + 5.0)], copper, 8, None, False, math.pi / 8)
    for i in range(8):
        a = i * math.pi / 4
        o, s = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])
        f = K.Frame(o * 2.46 - s * 0.7, o * 2.46 + s * 0.7)
        C.fplate(f, arch(0.2, 1.2, e + 0.9, e + 3.1), -0.3, 0.05, copper, light)
    M.lathe(0, 0, [(0.7, e + 4.6), (0.5, e + 6.5), (0.95, e + 7.1), (0.5, e + 7.7), (0.3, e + 8.2), (0.22, e + 13.0), (0.42, e + 13.2), (0.14, e + 13.6), (0.04, e + 20.0)], copper, 10, None, False)
    M.lathe(0, 0, [(0.25, e + 19.8), (0.38, e + 20.1), (0.25, e + 20.4)], "Light__FF3020", 8)
    for x, y in ((-16.6, 6), (16.6, -8)):
        machine(D, x, y, z[13], 2.0, 4.4, 2.2, "PaintedMetal__3E4A42", green, 1)

    def broken_mast(S):
        b.beam(S, (0, 0, e + 4.9), (-0.45, 0.25, 1), 4.0, np.random.default_rng(6), 0.5, 0.5, copper, 0.6)
    b.broken_mast = broken_mast
    make_tower(b, 21.0, [((19, -19, 66), 13.5, 16), ((-14, 13, 108), 13.0, 18), ((11, 14, 150), 10.5, 15), ((-10, -15.5, 172), 9.0, 13), ((-19, -22, 45.5), 9.5, 9)],
               [[42, 46, 0, z[6]], [40.6, 44.6, z[6], z[13]], [35, 40, z[13], z[23]], [27.6, 31.3, z[23], z[45]], [23.4, 26.4, z[45], h + 13.0], [15.0, 17.5, h + 13.0, 240.0]],
               240.0, spalls=12, chops=[((18, 18, z[13] + 1), 3.6, (1.2, 1, 0.8)), ((0, -20, z[23] + 1), 3.2, (1.5, 1, 0.8)), ((9.5, -8, t + 2), 3.8, (1, 1, 1.3))])


# ------------------------------------------------------------------------------------------------ Glass_A and Glass_B
def lobby(b, poly, top, inset, frame, stone, light, glow):
    """A tall glass hall set back behind round columns, with lamps in the soffit, doors and canopies."""
    inner = offset(poly, -inset)
    b.curtain(inner, 0, 1, module=3.0, zs=0.15, zh=-0.9, spandrel=stone, frame=frame, deep=1, fin=0.4, wall_t=0.6, z1=top + 0.3)
    D, S = b.detail, Soup()
    fr, fi = sides(poly), sides(inner)
    for z in (3.1, 5.6):
        D.sweep(inner, [(-0.1, z - 0.06), (0.16, z - 0.06), (0.16, z + 0.06), (-0.1, z + 0.06)], frame)
    for f in fr:
        n = max(1, int(round(f.L / 8.4)))
        for u in np.linspace(1.3, f.L - 1.3, n + 1) if f.L > 10 else [f.L / 2]:
            x, y = f.xy(u, -1.3)
            S.lathe(x, y, [(0.72, 0.0), (0.72, 0.5), (0.58, 0.55), (0.58, top - 0.4), (0.8, top - 0.1), (0.8, top + 0.2)], stone, 20, None, False)
        for u in np.arange(1.2, f.L - 1.0, 1.5):
            for d in (-0.7, -2.2):
                D.fbox(f, u - 0.35, u + 0.35, d - 0.08, d + 0.08, top - 0.48, top - 0.35, light)
    D.sweep(poly, [(-0.12, top - 0.44), (-0.12, top - 0.3), (-inset - 0.2, top - 0.3), (-inset - 0.2, top - 0.44)], stone)     # the ceiling
    for i, f in enumerate(fi):
        if f.L < 12 or abs(f.n[0]) > 0.5:
            continue
        for c in (f.L * 0.5,) if f.L < 30 else (f.L * 0.32, f.L * 0.68):
            D.fbox(f, c - 2.6, c + 2.6, -0.3, 2.0, 2.9, 3.3, frame)
            D.fbox(f, c - 2.3, c + 2.3, -0.3, 1.8, 2.82, 2.95, light)
            for u in np.linspace(-2.4, 2.4, 5):
                D.fbox(f, c + u - 0.05, c + u + 0.05, -0.2, 1.7, 0.0, 3.0, frame)
            for u in range(4):
                D.pane(f, c - 2.4 + 1.2 * u + 0.05, c - 1.2 + 1.2 * u - 0.05, 1.55, 0.05, 2.85, frame, 1500 + i * 10 + u, 1.75)
        D.fbox(f, 0.4, f.L - 0.4, -0.3, 0.05, 5.7, 8.0 if top < 9.5 else 8.6, glow, glow)
        for u in np.arange(0.4, f.L - 0.4, 0.75):
            D.fbox(f, u - 0.03, u + 0.03, -0.1, 0.1, 5.65, 8.62, frame)
    return S


def roof_plant(b, z, spots, body, dark):
    for x, y, w, d, h, n in spots:
        machine(b.detail, x, y, z, w, d, h, body, dark, n)


def glass_a():
    z = [0.0] + [9.0 + 4.0 * i for i in range(35)]                       # 145 at storey 35
    b = Building("Glass_A", z, 73)
    alu, dark, stone, light, glow = "Steel__D6DBDE", "Steel__454E55", "Panel__8D9094", "Light__FFF0D8", "Light__C9A97E"
    P = [cross(42, 46, 33, 37), cross(40.6, 44.6, 31.6, 35.6), cross(42, 46, 24, 28)]
    S = lobby(b, P[0], z[1], 3.4, alu, stone, light, glow)
    b.curtain(P[0], 1, 17, spandrel=dark, frame=alu, deep=2, fin=0.36)
    b.add(S)
    b.louvres(P[1], 17, 19, alu, dark)
    b.curtain(P[2], 19, 35, spandrel=dark, frame=alu, deep=2, fin=0.36)
    b.structure((7.4, 7.8), 0.95, (11.0, 13.0))
    D, C, M = b.detail, b.extra, b.mast
    h, t = z[35], 160.0
    # the crown: an open screen of blades and light above the roof
    S = Soup()
    S.sweep(P[2], [(-1.0, h - 0.3), (-0.35, h - 0.3), (-0.35, t - 0.4), (-1.0, t - 0.4)], dark)
    b.add(S)
    D.sweep(P[2], [(-1.1, t - 0.9), (0.12, t - 0.9), (0.12, t), (-1.1, t)], alu)
    q = h + 0.5
    while q < t - 1.2:
        lit = int((q - h) / 0.7) % 5 == 3
        D.sweep(P[2], [(-0.45, q), (0.02, q), (0.02, q + (0.16 if lit else 0.09)), (-0.45, q + (0.3 if not lit else 0.16))], light if lit else alu)
        q += 0.7
    for f in sides(P[2]):
        n = max(1, int(round(f.L / 1.5)))
        for i, u in enumerate(np.linspace(0, f.L, n + 1)[1:-1]):
            D.fbox(f, u - 0.045, u + 0.045, -0.4, 0.36 if i % 2 else 0.13, h - 0.2, t - 0.5, alu)
    D.sweep(P[0], [(-0.3, z[1] - 0.1), (0.2, z[1] - 0.1), (0.2, z[1] + 0.35), (-0.3, z[1] + 0.35)], alu)
    bulkhead(D, 0, 0, h, 13, 15, 8.5, dark, alu)
    roof_plant(b, h, ((-13.5, 6, 6, 8, 5, 2), (13.5, -6, 6, 8, 5, 2), (0, -15.5, 9, 6, 4.5, 2), (0, 15.5, 9, 6, 4.5, 2)), alu, dark)
    C.bar((3, 3, h + 8.4), (3, 3, t + 3.0), 0.9, 0.9, alu)
    C.bar((1.0, 3.2, t + 2.6), (12.5, 14.0, t + 2.6), 0.6, 0.8, alu)
    M.lathe(-3, -3, [(0.4, h + 8.3), (0.3, t + 4), (0.18, t + 9), (0.06, t + 16)], alu, 8)
    M.lathe(-3, -3, [(0.25, t + 15.8), (0.36, t + 16.1), (0.2, t + 16.4)], "Light__FF3020", 8)
    b.broken_mast = lambda S: b.beam(S, (-3, -3, h + 8.6), (-0.5, 0.2, 1), 4.0, np.random.default_rng(7), 0.4, 0.4, alu, 0.5)
    make_tower(b, 21.0, [((-20, -22, 57), 14.5, 16), ((21, 12, 96), 13.5, 17), ((-13, 23, 122), 11.0, 14), ((8, -24, 46), 9.0, 7.5)],
               [[42, 46, 0, 160.0]], 160.0, spalls=0, chops=[((18, -21, t - 3), 6.5, (1, 1, 1.2)), ((-20, 6, t - 1), 4.5, (1, 1.6, 1.0))])


def glass_b():
    z = [0.0] + [10.0 + 4.1 * i for i in range(51)]
    b = Building("Glass_B", z, 91)
    frame, dark, stone, light, glow = "PaintedMetal__4A4038", "Steel__3A3632", "Panel__6E6862", "Light__FFE0B0", "Light__C99A62"
    brace = "Steel__B8AE9E"
    P = cham(42, 46, 8.5)
    S = lobby(b, P, z[1], 3.6, frame, stone, light, glow)
    slope = lambda y, o=0.0: 197.0 + o + y * (18.0 / 23.0)
    big = rect(70, 70)
    cutter = lambda o, m: _wedge(big, lambda y: slope(y, o), m)
    b.curtain(P, 1, 22, spandrel=dark, frame=frame, deep=0)
    b.add(S)
    b.louvres(offset(P, -0.5), 22, 24, frame, dark)
    b.curtain(P, 24, 51, spandrel=dark, frame=frame, deep=0, z1=z[51] + 0.6)
    b.trim = [cutter(-1.0, "Inside")]
    b.structure((7.4, 7.8), 0.95, (11.0, 13.0), 51)
    b.late.append(cutter(0.0, dark))
    D, C, M = b.detail, b.extra, b.mast
    # a giant frame of crossed braces on the outside
    zs = np.linspace(z[1], 179.0, 6)
    for f in sides(P):
        for i in range(5):
            a, c = zs[i], zs[i + 1]
            if f.L > 20:
                m = f.L / 2
                for u0, u1 in ((0, m), (f.L, m)):
                    C.bar(f.at(u0, 0.22, a), f.at(u1, 0.22, c), 0.75, 0.55, brace, up=np.array([*f.n, 0.0]))
                    C.bar(f.at(u1, 0.2, a), f.at(u0, 0.2, c), 0.75, 0.5, brace, up=np.array([*f.n, 0.0]))
            else:
                for u0, u1 in ((0, f.L), (f.L, 0)):
                    C.bar(f.at(u0, 0.2 + 0.02 * (u0 > 0), a), f.at(u1, 0.2 + 0.02 * (u0 > 0), c), 0.6, 0.5, brace, up=np.array([*f.n, 0.0]))
    for i, q in enumerate(zs):
        C.sweep(P, [(-0.15, q - 0.4), (0.5, q - 0.4), (0.5, q + 0.4), (-0.15, q + 0.4)], brace)
    for x, y in P:
        C.prism(ngon(8, 0.62, x, y, math.pi / 8), z[1] - 0.2, slope(y) + 0.4, brace)
    # the slanted roof: rim, ribs, and a lit slot down the middle
    rim = offset(P, 0.1)
    for i in range(8):
        a, c = rim[i], rim[(i + 1) % 8]
        C.bar((*a, slope(a[1], -0.2)), (*c, slope(c[1], -0.2)), 1.0, 1.3, brace)
    for x in np.arange(-19.5, 19.6, 1.5):
        y = 22.6 - max(0, abs(x) - 12.5)
        big_ = abs(round(x / 1.5)) % 3 == 0
        C.bar((x, -y, slope(-y, 0.05)), (x, y, slope(y, 0.05)), 0.22 if big_ else 0.1, 0.7 if big_ else 0.35, frame)
    for y in np.arange(-21, 21.1, 3.0):
        x = 20.6 - max(0, abs(y) - 14.5)
        C.bar((-x, y, slope(y, 0.02)), (x, y, slope(y, 0.02)), 0.14, 0.3, frame)
    for x in (-0.75, 0.75):
        C.bar((x, -20, slope(-20, 0.1)), (x, 20, slope(20, 0.1)), 0.35, 0.5, light)
    M.lathe(0, 21.5, [(0.45, slope(21.5) - 0.6), (0.35, 222), (0.2, 229), (0.06, 236)], brace, 8)
    M.lathe(0, 21.5, [(0.25, 235.8), (0.36, 236.1), (0.2, 236.4)], "Light__FF3020", 8)
    b.broken_mast = lambda S: b.beam(S, (0, 21.5, slope(21.5) - 0.2), (0.4, -0.5, 1), 5.0, np.random.default_rng(8), 0.4, 0.4, brace, 0.5)
    make_tower(b, 22.0, [((19, -21, 62), 14.5, 17), ((-20, 10, 104), 14.0, 18), ((17, 18, 140), 13.0, 16), ((-9, -24, 158), 11.0, 13), ((-17, -23, 50), 9.0, 8)],
               [[42, 46, 0, 179.0], [42, 34.5, 179.0, 188.0, 0, 5.75], [40, 23, 188.0, 197.0, 0, 11.5], [34, 11.5, 197.0, 206.0, 0, 17.25], [28, 3.0, 206.0, 215.0, 0, 21.5]],
               215.0, spalls=0, chops=[((-14, 12, slope(12)), 7.0, (1.3, 1, 0.9))])


def _wedge(poly, h, mat):
    """Everything above a slanted plane."""
    s = Soup()
    s.rings([np.array([(x, y, h(y)) for x, y in poly]), np.array([(x, y, 330.0) for x, y in poly])], mat)
    return s


# ------------------------------------------------------------------------------------------------ skyline
class Far:
    """Buildings for the horizon: windows, piers and floor bands are real relief, but nothing is behind them."""

    def __init__(self, seed):
        self.S, self.rng, self.facade = Soup(), np.random.default_rng(seed), 0
        self.plain = False                                      # rows at the back do without the undersides of their bands

    def block(self, poly, z0, z1, wall, band=None, bay=3.4, pier=1.0, storey=3.7, depth=0.45, hband=1.35, rise=1.2, ledge=True, back=True, deep_bands=False):
        """One tier. bay: spacing of the piers; hband: height of the wall between windows, 0.35 for a glass tower."""
        S = self.S
        band = band or wall
        fr = sides(poly)
        inner = offset(poly, -depth)
        nk = max(1, int(round((z1 - z0) / storey)))
        h = (z1 - z0) / nk
        top = z1 + rise * (0.5 if ledge else 1.0)               # with a ledge the piers end inside it
        s = 0.12 if deep_bands else 0.0                             # the piers stand back when the bands run past them
        for i, f in enumerate(fr):
            blind = f.n[1] > 0.7 and back                       # the side that nobody sees
            n = max(1, int(round(f.L / bay)))
            w = f.L / n
            a, b = inner[i], inner[(i + 1) % len(poly)]
            V = [(*a, z0), (*b, z0), (*b, z1), (*a, z1)]
            if blind:
                V = [f.at(u, d, z) for d, z in ((-s, z0), (-s, z1), (-1.0, z1)) for u in (s, f.L - s)]
                S.add(V, [(0, 1, 3, 2), (2, 3, 5, 4)], wall)
                continue
            base = 100 * (self.facade % 16)
            self.facade += 1
            q0, q1 = depth / w, n - depth / w
            S.add(V, [(0, 1, 2, 3)], "Glass", [[(base + q0, 0), (base + q1, 0), (base + q1, nk), (base + q0, nk)]])
            for j in range(n + 1):
                e = max(pier / 2, depth + 0.03)                     # corner piers hide the ends of the other side
                u0, u1 = (s, e) if j == 0 else (f.L - e, f.L - s) if j == n else (j * w - pier / 2, j * w + pier / 2)
                V = [f.at(u0, -depth, z0), f.at(u0, -s, z0), f.at(u1, -s, z0), f.at(u1, -depth, z0), f.at(u0, -depth, top), f.at(u0, -s, top), f.at(u1, -s, top), f.at(u1, -depth, top)]
                F = [(1, 2, 6, 5), (0, 1, 5, 4), (2, 3, 7, 6), (4, 5, 6, 7), (3, 0, 4, 7)]
                S.add(V, F[:3] if ledge else F, wall)
            d = 0.0 if deep_bands else -depth * 0.45
            for k in range(nk):
                za = z0 + k * h - hband * 0.4
                zb = za + hband
                za = max(za, z0)
                V = [f.at(0, d, za), f.at(f.L, d, za), f.at(f.L, d, zb), f.at(0, d, zb), f.at(0, -depth, za), f.at(f.L, -depth, za)]
                S.add(V, [(0, 1, 2, 3), (4, 5, 1, 0)][:1 if self.plain else 2], band)
        if ledge:
            S.loft(poly, [(-0.25, z1 - hband * 0.6), (0.3, z1 - 0.2), (0.3, z1 + rise * 0.6), (-0.1, z1 + rise * 0.65)], wall, "RoofTar")
        else:
            S.loft(poly, [(-0.1, z1 - 0.8), (-0.1, z1 + rise * 0.6)], band, "RoofTar")

    def tank(self, x, y, z, r=2.2):
        S = self.S
        for i in range(4):
            a = math.pi / 4 + i * math.pi / 2
            S.box(x + r * 0.7 * math.cos(a) - 0.14, x + r * 0.7 * math.cos(a) + 0.14, y + r * 0.7 * math.sin(a) - 0.14, y + r * 0.7 * math.sin(a) + 0.14, z, z + 3.6, "RoofTar")
        S.lathe(x, y, [(r, z + 3.5), (r, z + 7.6), (r * 1.1, z + 7.6), (0.05, z + 9.2)], "BrickBrown", 9)

    def clutter(self, w, d, x, y, z, tanks=1, wall="Concrete"):
        r = self.rng
        for _ in range(int(r.integers(1, 3))):
            a, b = r.uniform(3, 7), r.uniform(3, 6)
            px, py = x + r.uniform(-0.5, 0.5) * max(0.1, w - a - 2), y + r.uniform(-0.5, 0.5) * max(0.1, d - b - 2)
            self.S.box(px - a / 2, px + a / 2, py - b / 2, py + b / 2, z - 0.2, z + r.uniform(2.8, 5), wall, "RoofTar")
        for _ in range(tanks):
            self.tank(x + r.uniform(-0.32, 0.32) * w, y - r.uniform(0.0, 0.3) * d, z)

    def mast(self, x, y, z, h, r=0.6, mat="Steel__6E7A82", lamp=True):
        self.S.lathe(x, y, [(r, z - 0.5), (r * 0.8, z + h * 0.35), (r * 1.4, z + h * 0.36), (r * 0.45, z + h * 0.4), (r * 0.15, z + h)], mat, 6)
        if lamp:
            self.S.lathe(x, y, [(0.1, z + h - 0.3), (0.6, z + h + 0.2), (0.1, z + h + 0.7)], "Light__FF3020", 6)

    def niches(self, poly, z0, z1, count, light="Light__F0B060"):
        for f in sides(poly):
            if f.n[1] > 0.7 or f.L < 4 or z1 - z0 < f.L / count * 0.6:
                continue
            w = f.L / count
            for i in range(count):
                self.S.fplate(f, arch(i * w + w * 0.27, (i + 1) * w - w * 0.27, z0, z1, 4), -0.1, 0.06, "Limestone", light)

    # ---- kinds of building
    def deco(self, x, y, w, d, h, wall, crown, front=None):
        r = self.rng
        n = 2 if h < 90 else 3 if h < 170 else 4
        cuts = [0.0] + sorted(r.uniform(0.28, 0.86, n - 1)) + [1.0]
        band = wall if r.random() < 0.5 else "Limestone"
        a, b = w, d
        crown_h = {"pyramid": 0.17, "steps": 0.13, "needle": 0.10, "flat": 0.0, "dome": 0.08}[crown] * h
        body = h - crown_h
        z = 0.0
        for i in range(n):
            z1 = cuts[i + 1] * body
            if z1 - z < 7:
                continue
            p = rect(a, b, x, y) if i == 0 else cross(a, b, a * 0.62, b * 0.62, x, y) if i % 2 else cham(a, b, min(a, b) * 0.16, x, y)
            self.block(p, max(0, z - 0.5), z1, wall, band, bay=r.uniform(2.9, 4.0), pier=r.uniform(0.9, 1.4), hband=r.uniform(1.1, 1.6), rise=1.6)
            z = z1
            if i == 0 and n > 1 and r.random() < 0.7:
                self.tank(x + a * 0.36, y - b * 0.36, z1 + 0.5, 1.8)
            if i < n - 1:
                a, b = a * r.uniform(0.70, 0.84), b * r.uniform(0.70, 0.84)
        top = body
        S = self.S
        if crown_h < 9 and crown != "flat":                      # too small to read: a plain roof
            crown, top = "flat", body
        copper = "PaintedMetal__8FA99C"
        if crown == "pyramid":
            q = cham(a * 0.92, b * 0.92, min(a, b) * 0.15, x, y)
            t = crown_h
            roof = copper if r.random() < 0.7 else "RoofTar"
            self.niches(q, top + 1.6, top + min(9, t * 0.3), 3)
            m = min(a, b) * 0.46
            S.loft(q, [(0, top - 0.5), (0, top + t * 0.32), (0.5, top + t * 0.33), (0.5, top + t * 0.36), (-0.3, top + t * 0.38)], roof)
            S.loft(rect(a * 0.92, b * 0.92, x, y), [(-0.8, top + t * 0.33), (-0.8, top + t * 0.40), (-m * 0.62, top + t * 0.78), (-m * 0.9, top + t)], roof)
            self.mast(x, y, top + t, h * 0.07, 0.5, copper)
        elif crown == "steps":
            t = crown_h
            for i in range(3):
                q = cross(a * (0.86 - 0.22 * i), b * (0.86 - 0.22 * i), a * (0.60 - 0.18 * i), b * (0.60 - 0.18 * i), x, y)
                S.loft(q, [(0, top + t * i / 3 - 0.6), (0, top + t * (i + 1) / 3 - 0.8), (0.3, top + t * (i + 1) / 3 - 0.6), (0.3, top + t * (i + 1) / 3)], wall if i < 1 else "Steel__6E7A82")
                self.niches(q, top + t * i / 3 + 1.0, top + t * (i + 1) / 3 - 1.6, 3)
            self.mast(x, y, top + t, h * 0.11, 0.7)
        elif crown == "needle":
            t = crown_h
            S.loft(cham(a * 0.6, b * 0.6, a * 0.14, x, y), [(0, top - 0.5), (0, top + t * 0.5), (0.4, top + t * 0.52), (-a * 0.12, top + t * 0.7), (-a * 0.2, top + t)], "Limestone")
            self.niches(cham(a * 0.6, b * 0.6, a * 0.14, x, y), top + 1.5, top + t * 0.44, 2)
            self.mast(x, y, top + t, h * 0.2, 1.1)
        elif crown == "dome":
            t = crown_h
            S.lathe(x, y, [(a * 0.34, top - 0.4), (a * 0.34, top + t * 0.45), (a * 0.38, top + t * 0.47), (a * 0.36, top + t * 0.6), (a * 0.28, top + t * 0.8), (a * 0.13, top + t * 0.95), (a * 0.08, top + t * 1.2), (0.05, top + t * 1.35)], copper, 14)
        else:
            self.clutter(a, b, x, y, top + 1.0, 1 if h < 130 else 0)

    def modern(self, x, y, w, d, h, kind):
        r = self.rng
        if kind == "glass":
            c = r.uniform(0.0, 0.2) * min(w, d)
            p = cham(w, d, c, x, y) if c > 2 else rect(w, d, x, y)
            z = 0.0
            m = h * r.uniform(0.45, 0.65)
            self.block(p, 0, m, "Steel__6E7A82", "RoofTar", bay=r.uniform(1.6, 3.0), pier=0.26, hband=0.8, storey=4.0, depth=0.3, rise=0.3, ledge=False)
            self.S.loft(offset(p, -0.5), [(0, m - 0.5), (0, m + 5)], "RoofTar")
            self.block(p, m + 4.5, h, "Steel__6E7A82", "RoofTar", bay=r.uniform(1.6, 3.0), pier=0.26, hband=0.8, storey=4.0, depth=0.3, rise=5.0, ledge=False)
            if h > 180:
                self.mast(x, y, h, h * 0.13, 0.9)
        elif kind == "slab":
            self.block(rect(w, d, x, y), 0, h, "Concrete", "Concrete", bay=r.uniform(3.0, 5.5), pier=0.6, hband=1.5, storey=3.7, depth=0.6, rise=1.0, deep_bands=r.random() < 0.6)
            self.S.box(x - w * 0.3, x + w * 0.3, y - d * 0.3, y + d * 0.3, h, h + 6, "Concrete", "RoofTar")
        elif kind == "pencil":                                  # a very thin tower of flats
            self.block(rect(w, d, x, y), 0, h * 0.93, "Concrete", "Concrete", bay=w / 4, pier=0.9, hband=1.1, storey=4.4, depth=0.5, rise=0)
            self.S.loft(rect(w, d, x, y), [(-0.8, h * 0.93 - 0.3), (-0.8, h)], "Steel__6E7A82")
        elif kind == "wedge":                                   # a slanted top
            z = h * 0.84
            self.block(rect(w, d, x, y), 0, z, "Steel__6E7A82", "RoofTar", bay=2.4, pier=0.26, hband=0.8, storey=4.0, depth=0.3, rise=0, ledge=False)
            q = rect(w - 0.1, d - 0.1, x, y)
            self.S.rings([np.array([(px, py, z - 0.4) for px, py in q]), np.array([(px, py, z + (h - z) * (0.06 + 0.94 * (px > x))) for px, py in q])], "Steel__6E7A82", "RoofTar")

    def low(self, x, y, w, d, h, wall):
        """Old houses of the waterfront: brick, a heavy cornice, tanks."""
        self.block(rect(w, d, x, y), 0, h, wall, wall, bay=self.rng.uniform(2.6, 3.4), pier=1.4, hband=1.7, storey=3.6, depth=0.35, rise=0.9)
        self.S.sweep(rect(w, d, x, y), [(-0.3, h - 0.9), (0.4, h - 0.5), (0.9, h - 0.1), (0.9, h + 0.3), (-0.3, h + 0.35)], "Limestone")
        self.clutter(w, d, x, y, h + 0.4, int(self.rng.random() < 0.75) + int(w > 30), wall)


def skyline(name, seed, tall, peaks, copper=0.4, flats=0.0):
    """tall: [(x, y, w, d, h, kind)] placed by hand; the rest is filled in under a height curve with the given peaks."""
    F = Far(seed)
    S, r = F.S, F.rng
    half = 300.0
    S.box(-half, half, 0.0, 134.0, -8.0, 0.0, "Concrete", "RoofTar")
    S.box(-half, half, -0.35, 0.4, -1.0, 1.05, "Limestone")
    curve = lambda x: max(h * math.exp(-((x - c) / s) ** 2) for c, s, h in peaks)
    for x, y, w, d, h, kind in tall:
        if kind in ("glass", "slab", "pencil", "wedge"):
            F.modern(x, y, w, d, h, kind)
        else:
            wall, crown = kind.split("/")
            F.deco(x, y, w, d, h, wall, crown)
    taken = [(x, y, w, d) for x, y, w, d, h, k in tall]
    free = lambda x, y, w, d: all(abs(x - a) > (w + c) / 2 + 0.5 or abs(y - b) > (d + e) / 2 + 0.5 for a, b, c, e in taken)
    x = -half + 1
    while x < half - 14:                                        # the waterfront row
        w = min(float(r.uniform(16, 42)), half - x)
        d, h = float(r.uniform(20, 26)), float(r.uniform(16, 34) + 0.10 * curve(x))
        c = x + w / 2
        if free(c, 6 + d / 2, w, d):
            if r.random() < flats:
                F.modern(c, 6 + d / 2, w * 0.86, d * 0.7, h + 26, "slab")
            else:
                F.low(c, 6 + d / 2, w - 0.4, d, h, ["BrickRed", "BrickBrown", "BrickRed", "Limestone"][r.integers(4)])
            taken.append((c, 6 + d / 2, w, d))
        x += w + (float(r.uniform(6, 14)) if r.random() < 0.35 else 0.3)
    for y, lo, hi, share in ((43, 0.25, 0.5, 1.0), (69, 0.4, 0.75, 0.9), (95, 0.5, 0.9, 0.8), (120, 0.6, 1.0, 0.8)):      # rows behind it, rising
        F.plain = y > 50
        x = -half + float(r.uniform(2, 10))
        while x < half - 16:
            w = float(r.uniform(20, 34))
            c, d = x + w / 2, float(r.uniform(19, 24))
            h = max(38.0, curve(c) * float(r.uniform(lo, hi)))
            if c + w / 2 < half and r.random() < share and free(c, y, w, d):
                kind = r.random()
                if kind < 0.68:
                    crown = ["flat", "pyramid", "steps", "dome", "needle"][r.choice(5, p=[0.58 - copper * 0.3, copper * 0.55, 0.2, 0.07, 0.15 - copper * 0.25])]
                    F.deco(c, y, w, d, h, ["Limestone", "BrickBrown", "BrickRed", "Limestone"][r.integers(4)], crown)
                else:
                    F.modern(c, y, w, d, h, "slab" if kind < 0.86 else "glass")
                taken.append((c, y, w, d))
            x += w + float(r.uniform(0.6, 5)) if not free(c, y, w, d) else 6.0
    me = K.triangulate(S.mesh())
    save(me, name)


def skyline_1():
    """The old tip of the island: stone spires crowded together."""
    skyline("Skyline_1", 7, [(-70, 88, 38, 34, 262, "Limestone/pyramid"), (-22, 62, 30, 28, 205, "BrickBrown/needle"), (34, 92, 40, 34, 298 * 0.82, "Limestone/steps"),
                              (92, 66, 30, 30, 188, "glass"), (142, 96, 30, 30, 215, "Limestone/needle"), (-128, 70, 32, 30, 172, "Limestone/dome"),
                              (-178, 98, 34, 30, 190, "slab"), (200, 72, 30, 28, 150, "BrickRed/pyramid")],
            [(-60, 95, 175), (60, 120, 190), (-230, 90, 100), (240, 80, 105)], copper=0.4)


def skyline_2():
    """Uptown: needles, thin new towers and glass."""
    skyline("Skyline_2", 19, [(-190, 84, 34, 32, 232, "Limestone/steps"), (-118, 98, 17, 17, 292, "pencil"), (-62, 66, 36, 30, 176, "slab"), (-8, 96, 40, 36, 262, "Limestone/needle"),
                               (58, 70, 32, 30, 224, "wedge"), (112, 100, 19, 18, 268, "pencil"), (168, 80, 38, 32, 240, "glass"), (232, 94, 32, 30, 178, "BrickBrown/pyramid")],
            [(-130, 130, 150), (20, 110, 165), (190, 120, 150)], copper=0.25)


def skyline_3():
    """Across the river: lower, brick, blocks of flats, chimneys, a few towers."""
    F = [(-210, 62, 30, 26, 118, "BrickBrown/pyramid"), (-96, 92, 34, 30, 146, "glass"), (-40, 70, 30, 28, 132, "Limestone/dome"), (62, 90, 32, 28, 168, "Limestone/steps"),
         (150, 66, 30, 26, 112, "slab"), (222, 90, 34, 28, 126, "BrickRed/flat")]
    skyline("Skyline_3", 31, F, [(-160, 150, 78), (70, 110, 100), (240, 90, 80)], copper=0.5, flats=0.3)


# ------------------------------------------------------------------------------------------------ bridge
def bridge():
    """Two granite towers with one tall round portal each and a steel gallery on top; cables with a string of lamps; a deep truss."""
    stone, dark, steel, rope = "Limestone__A3A29C", "Limestone__6C6B69", "PaintedMetal__70827E", "Steel__7F868A"
    lampc, red = "Light__FFD08A", "Light__FF3020"
    TX, END, AN = 240.0, 550.0, 462.0
    D = Soup()
    deck = lambda x: 42.0 + (2.6 * (1 - (x / TX) ** 2) if abs(x) < TX else -2.4 * ((abs(x) - TX) / (END - TX)))
    top = 90.0
    mid = 50.5

    def cable(x):
        a = abs(x)
        if a <= TX:
            return mid + (top - mid) * (a / TX) ** 2
        q = (a - TX) / (AN - TX)
        return top + (deck(AN) + 1.5 - top) * q - 4 * 11.0 * q * (1 - q)

    parts = []
    for sx in (-1, 1):
        # --- tower: stone solid, cut by a portal, blind arches and panels
        cx = sx * TX
        T = Soup()
        T.loft(cham(23, 49, 5.5, cx, 0), [(0, -14), (0, 3.0), (-0.6, 3.6), (-0.6, 5.0), (-2.2, 6.2)], dark)
        T2 = Soup()
        T2.loft(cross(15.4, 42, 11.4, 32, cx, 0), [(1.2, 5.0), (0.9, 9.0), (0.2, 9.8), (0.0, 34.0), (0.55, 34.6), (0.55, 36.2), (0, 36.8), (-0.8, 72.2), (0.2, 73.2), (0.5, 73.8), (0.5, 75.4), (1.1, 76.2), (1.1, 77.4), (0.3, 78.0)], stone)
        me = K.boolean(T.mesh(), T2, "UNION")
        fw, fs = K.Frame((cx, 30), (cx, -30)), K.Frame((cx - 30, 0), (cx + 30, 0))       # looking along the road and across it
        cut = Soup()
        cut.fplate(fw, arch(30 - 9.4, 30 + 9.4, deck(TX) - 6.0, 68.5, 20), -20, 20, stone)
        cuts = [cut]
        for s in (-1, 1):
            f = K.Frame((cx + s * 7.7, -30 * s), (cx + s * 7.7, 30 * s))
            c = Soup()
            for u in (30 - 14.6, 30 + 14.6):
                c.fplate(f, arch(u - 1.7, u + 1.7, 44.0, 66.0, 10), -2.0, 4, dark)
                c.fplate(f, arch(u - 1.7, u + 1.7, 12.5, 31.0, 10), -1.4, 4, dark)
            for u in (30 - 5.4, 30 + 5.4):
                c.fplate(f, arch(u - 4.2, u + 4.2, 11.5, 31.0, 12), -1.4, 4, dark)
            cuts.append(c)
            g = K.Frame((cx - 9, -21), (cx + 9, -21)) if s < 0 else K.Frame((cx + 9, 21), (cx - 9, 21))
            c = Soup()
            for z0, z1 in ((12.5, 32.0), (43.0, 69.0)):
                c.fplate(g, arch(9 - 2.6, 9 + 2.6, z0, z1, 10), -1.6, 4, dark)
            cuts.append(c)
        me = K.boolean(me, cuts, "DIFFERENCE")
        parts.append(K.triangulate(me))
        # voussoirs of the portal, bands and corner stones
        for s in (-1, 1):
            f = K.Frame((cx + s * 7.3, -30 * s), (cx + s * 7.3, 30 * s))
            for i in range(17):
                a0, a1 = math.pi * i / 17 + 0.015, math.pi * (i + 1) / 17 - 0.015
                z = 68.5 - 9.4
                R = 11.6 if i != 8 else 13.2
                D.fplate(f, [(30 + r * math.cos(a), z + r * math.sin(a)) for r, a in ((9.3, a0), (R, a0), (R, a1), (9.3, a1))], -1.0, 0.45 if i != 8 else 0.9, dark if i % 2 == 0 else stone)
            for q in np.arange(-15.5, 15.6, 3.1):                      # corbels under the cornice
                D.fbox(f, 30 + q - 0.55, 30 + q + 0.55, -1, 1.1, 71.2, 73.6, stone)
        # --- steel gallery on the stone: four posts a side, arches, crossed bracing, saddle houses and finials
        g0, g1 = 77.6, 88.4
        for y in (-13.0, -4.6, 4.6, 13.0):
            for x in (cx - 4.6, cx + 4.6):
                D.box(x - 0.6, x + 0.6, y - 0.7, y + 0.7, g0, g1, steel)
                D.box(x - 0.85, x + 0.85, y - 0.95, y + 0.95, g0, g0 + 1.0, steel)
            D.bar((cx - 4.6, y, g0 + 1.4), (cx + 4.6, y, g1 - 1.2), 0.35, 0.45, steel)
            D.bar((cx + 4.6, y, g0 + 1.4), (cx - 4.6, y, g1 - 1.2), 0.35, 0.45, steel)
        for x in (cx - 4.6, cx + 4.6):
            f = K.Frame((x, -13), (x, 13)) if x > cx else K.Frame((x, 13), (x, -13))
            for c, w in ((4.2, 3.6), (13, 4.0), (21.8, 3.6)):
                a = [(c + w * math.cos(t), g0 + 5.6 + w * math.sin(t)) for t in np.linspace(0, math.pi, 11)]
                D.fplate(f, [(c - w - 0.6, g1 + 0.2), (c - w - 0.6, g0 + 5.6)] + a[::-1] + [(c + w + 0.6, g0 + 5.6), (c + w + 0.6, g1 + 0.2)], -0.35, 0.35, steel)
            for y0, y1 in ((-13, -4.6), (4.6, 13)):
                D.bar((x, y0, g0 + 0.8), (x, y1, g0 + 5.4), 0.25, 0.35, steel)
                D.bar((x, y1, g0 + 0.8), (x, y0, g0 + 5.4), 0.25, 0.35, steel)
        D.loft(rect(12.0, 29.6, cx, 0), [(0, g1 - 0.2), (0, g1 + 0.7), (0.5, g1 + 1.0), (0.5, g1 + 1.5), (0.1, g1 + 1.7)], steel)
        for y in (-12.9, 12.9):
            D.loft(rect(8.5, 4.6, cx, y), [(0, g1 + 1.5), (0, g1 + 3.6), (0.35, g1 + 3.8), (0.35, g1 + 4.1), (-1.4, g1 + 5.4)], steel)
            for x in (cx - 4.9, cx + 4.9):
                D.lathe(x, y * 1.06, [(0.5, g1 + 1.4), (0.35, g1 + 3.4), (0.8, g1 + 3.7), (0.8, g1 + 4.0), (0.3, g1 + 4.2)], steel, 8)
                D.lathe(x, y * 1.06, [(0.3, g1 + 4.1), (0.85, g1 + 4.9), (0.85, g1 + 5.3), (0.2, g1 + 6.1)], lampc, 8)
        D.lathe(cx, 0, [(0.35, g1 + 1.4), (0.2, g1 + 7), (0.08, g1 + 11.5)], steel, 6)
        D.lathe(cx, 0, [(0.15, g1 + 11.3), (0.55, g1 + 11.8), (0.15, g1 + 12.3)], red, 8)
        # --- anchorage and the arches of the approach
        A = Soup()
        ax = sx * (AN + 21)
        A.loft(rect(46, 38, ax, 0), [(1.0, -14), (1.0, 6.0), (0.2, 7.0), (0, 33.0), (0.9, 34.0), (0.9, 35.6), (0.2, 36.2), (0.2, deck(AN) + 1.4), (0.6, deck(AN) + 1.6), (0.6, deck(AN) + 2.4)], stone)
        V = Soup()
        vx0, vx1 = AN + 43.5, END
        V.loft(rect(vx1 - vx0, 29, sx * (vx0 + vx1) / 2, 0), [(0.5, -14), (0.5, 5), (0, 5.6), (0, 35.4), (0.6, 35.9), (0.6, 36.9), (0, 37.2), (0, deck(END) + 1.0)], stone)
        me = K.boolean(A.mesh(), V, "UNION")
        cuts = []
        road = Soup()
        road.box(min(sx * (AN - 4), sx * (END + 5)), max(sx * (AN - 4), sx * (END + 5)), -12.2, 12.2, 38.9, 60, stone)
        cuts.append(road)
        f = K.Frame((0, -14.5), (1000, -14.5)) if sx > 0 else K.Frame((-1000, -14.5), (0, -14.5))
        at = lambda x: x if sx > 0 else 1000 + x
        c = Soup()
        c.fplate(f, arch(at(sx * (vx0 + 23)) - 15, at(sx * (vx0 + 23)) + 15, -3, 31, 16), -40, 9, dark)
        cuts.append(c)
        c = Soup()
        for i in range(3):
            u = at(ax) + (i - 1) * 13.5
            c.fplate(f, arch(u - 4.4, u + 4.4, 9.5, 30.0, 12), 1.6, 9, dark)
        cuts.append(c)
        fb = K.Frame((1000, 14.5), (0, 14.5)) if sx > 0 else K.Frame((0, 14.5), (-1000, 14.5))
        ab = lambda x: 1000 - x if sx > 0 else -x
        c = Soup()
        for i in range(3):
            u = ab(ax) + (i - 1) * 13.5
            c.fplate(fb, arch(u - 4.4, u + 4.4, 9.5, 30.0, 12), 1.6, 9, dark)
        cuts.append(c)
        parts.append(K.triangulate(K.boolean(me, cuts, "DIFFERENCE")))
        for y in (-19.4, 19.4):
            for x in (ax - 22.4, ax + 22.4):
                D.loft(rect(3.4, 3.4, x, y), [(0, 6.0), (0, 40.6), (0.4, 41.2), (0.4, 42.2), (-0.3, 43.4), (-1.3, 45.0)], stone)

    # --- road, truss, cables
    xs = np.arange(-AN, AN + 0.1, 12.0 * AN * 2 / (12 * round(AN * 2 / 12)))
    full = np.concatenate([[-END], np.arange(-END + 11, -AN, 11.0), xs, np.arange(AN + 11, END, 11.0), [END]])
    line = lambda pts, y, dz: [(x, y, deck(x) + dz) for x in pts]
    D.path(line(full, 0, 0), [(-12.1, -0.45), (12.1, -0.45), (12.1, 0.0), (-12.1, 0.0)], "Asphalt")
    for y in (-12.0, 12.0):                                             # footways and parapets
        D.path(line(full, y, 0), [(-1.2, -0.5), (1.2, -0.5), (1.2, 0.32), (-1.2, 0.32)], "Concrete")
    D.path(line(full, 0, 0), [(-0.45, -0.1), (0.45, -0.1), (0.3, 0.85), (-0.3, 0.85)], "Concrete")
    for y in (-13.05, 13.05):
        for dz, w, h in ((2.7, 0.7, 0.75), (-4.6, 0.75, 0.85), (0.15, 0.4, 0.5)):
            D.path(line(xs, y, dz), [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)], steel)
        n = int(round(2 * AN / 5.5))
        for i in range(n + 1):
            x = -AN + 2 * AN * i / n
            D.bar((x, y, deck(x) - 4.4), (x, y, deck(x) + 2.6), 0.32, 0.38, steel, up=np.array([0.0, 1, 0]))
            if i < n:
                x1 = -AN + 2 * AN * (i + 1) / n
                a, b = (-4.4, 2.5) if i % 2 else (2.5, -4.4)
                D.bar((x, y, deck(x) + a), (x1, y, deck(x1) + b), 0.26, 0.4, steel)
                D.bar((x, y, deck(x) + b), (x1, y, deck(x1) + a), 0.14, 0.2, steel)
    n = int(round(2 * AN / 11))
    for i in range(n + 1):                                              # floor beams and wind bracing, seen from below
        x = -AN + 2 * AN * i / n
        D.box(x - 0.25, x + 0.25, -13, 13, deck(x) - 1.7, deck(x) - 0.4, steel)
        D.box(x - 0.2, x + 0.2, -13, 13, deck(x) - 4.8, deck(x) - 4.4, steel)
        if i < n:
            x1 = -AN + 2 * AN * (i + 1) / n
            D.bar((x, -13, deck(x) - 4.6), (x1, 13, deck(x1) - 4.6), 0.3, 0.25, steel)
            D.bar((x, 13, deck(x) - 4.62), (x1, -13, deck(x1) - 4.62), 0.3, 0.25, steel)
    for y in (-8, -4, 4, 8):
        D.path(line(xs, y, -0.9), [(-0.15, -0.5), (0.15, -0.5), (0.15, 0.5), (-0.15, 0.5)], steel)
    cx = np.concatenate([np.linspace(-AN, -TX, 19), np.linspace(-TX, TX, 57)[1:-1], np.linspace(TX, AN, 19)])
    for y in (-13.6, -12.4, 12.4, 13.6):
        D.path([(x, y, cable(x)) for x in cx], ngon(8, 0.42), rope, smooth=True)
    n = int(round(2 * AN / 5.5))
    for i in range(1, n):
        x = -AN + 2 * AN * i / n
        if abs(abs(x) - TX) < 8.5 or cable(x) < deck(x) + 3.6:
            continue
        for y in (-13.6, -12.4, 12.4, 13.6):
            D.tube([(x, y, deck(x) + 2.4), (x, y, cable(x) - 0.1)], 0.085, rope, 3)
        for y in (-13.0, 13.0):
            D.box(x - 0.35, x + 0.35, y - 1.15, y + 1.15, cable(x) - 0.55, cable(x) + 0.5, steel)
    for i in range(1, n * 2 // 3):                                      # the string of lamps on the cables
        x = -AN + 2 * AN * i / (n * 2 // 3)
        for y in (-13.0, 13.0):
            if abs(abs(x) - TX) > 6:
                D.lathe(x, y, [(0.05, cable(x) + 0.35), (0.42, cable(x) + 0.8), (0.05, cable(x) + 1.25)], lampc, 5)
    for i, x in enumerate(np.arange(-END + 12, END - 10, 24.0)):        # street lamps
        for s in (-1, 1):
            if abs(abs(x) - TX) < 10:
                continue
            z = deck(x)
            D.path([(x, s * 11.2, z), (x, s * 11.2, z + 8.2), (x, s * 10.5, z + 9.4), (x, s * 9.0, z + 9.8)], ngon(5, 0.13), steel)
            D.box(x - 0.24, x + 0.24, s * 8.7 - 0.7, s * 8.7 + 0.7, z + 9.62, z + 9.92, steel)
            D.box(x - 0.2, x + 0.2, s * 8.7 - 0.6, s * 8.7 + 0.6, z + 9.5, z + 9.65, lampc)
    r = np.random.default_rng(3)
    for i in range(54):                                                 # traffic that stopped where it was
        x, k = r.uniform(-END + 8, END - 8), int(r.integers(4))
        y = (-8.4, -4.2, 4.2, 8.4)[k] + r.uniform(-0.3, 0.3)
        z, s = deck(x), 1 if k > 1 else -1
        big = r.random() < 0.15
        L, w, h = (8.5, 2.5, 3.3) if big else (4.6, 1.85, 0.85)
        body = ["Concrete", "Steel__7F868A", "RoofTar", "PaintedMetal__70827E"][r.integers(4)]
        D.box(x - L / 2, x + L / 2, y - w / 2, y + w / 2, z + 0.3, z + 0.3 + h, body)
        if not big:
            D.loft(rect(2.5, 1.6, x - s * 0.2, y), [(0, z + 1.1), (-0.25, z + 1.6)], "RoofTar")
        D.box(x + s * L / 2 - 0.06, x + s * L / 2 + 0.06, y - w * 0.42, y - w * 0.22, z + 0.6, z + 0.85, lampc)
        D.box(x + s * L / 2 - 0.06, x + s * L / 2 + 0.06, y + w * 0.22, y + w * 0.42, z + 0.6, z + 0.85, lampc)
        D.box(x - s * L / 2 - 0.06, x - s * L / 2 + 0.06, y - w * 0.42, y - w * 0.2, z + 0.7, z + 0.9, red)
        D.box(x - s * L / 2 - 0.06, x - s * L / 2 + 0.06, y + w * 0.2, y + w * 0.42, z + 0.7, z + 0.9, red)
    save(K.join(parts + [K.triangulate(D.mesh())]), "Bridge")


ALL = {"Spire_A": spire_a, "Spire_B": spire_b, "Glass_A": glass_a, "Glass_B": glass_b,
       "Skyline_1": skyline_1, "Skyline_2": skyline_2, "Skyline_3": skyline_3, "Bridge": bridge}


# ------------------------------------------------------------------------------------------------ run
def main():
    if NAME and "," not in NAME and "--worker" in ARGS:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.scene.unit_settings.scale_length = 0.01
        ALL[NAME]()
        return
    os.makedirs(OUT, exist_ok=True)
    todo = NAME.split(",") if NAME else list(ALL)
    jobs, running, bad = int(arg("--jobs", 4)), [], []
    while todo or running:
        while todo and len(running) < jobs:
            n = todo.pop(0)
            running.append((n, subprocess.Popen([bpy.app.binary_path, "-b", "--factory-startup", "--python-exit-code", "3", "-P", os.path.abspath(__file__), "--", "--worker", "--only", n, "--out", OUT],
                                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)))
        n, p = running.pop(0)
        text = p.communicate()[0]
        for line in text.splitlines():
            if line.startswith("[" + n) or p.returncode:
                print(line, flush=True)
        if p.returncode:
            bad.append(n)
    manifest()
    log("done" if not bad else "FAILED: %s" % bad)
    if bad:
        sys.exit(1)


def manifest():
    """Collects the notes of the workers into Buildings_towers.json."""
    have = {}
    if os.path.exists(INFO):
        have = {e["name"]: e for e in json.load(open(INFO))}
    for f in sorted(os.listdir(OUT)):
        if f.startswith("_") and f.endswith(".part.json") and f[1:-10] in ALL:
            e = json.load(open(os.path.join(OUT, f)))
            have[e["name"]] = e
            os.remove(os.path.join(OUT, f))
    with open(INFO, "w") as f:
        f.write("[\n" + ",\n".join(json.dumps(have[k]) for k in ALL if k in have) + "\n]\n")


main()
