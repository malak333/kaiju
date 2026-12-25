"""Grows the trees and shrubs of make_city_props.py, leaf by leaf.

A tree is grown, not drawn. Points in the crown each pull the branch nearest to them, a point that has been reached is gone, and what
is left is wood that fills the crown the way real limbs do. Shoots with leaves stand on the thin ends. Every leaf is a small folded shape.

Corner colours tell the material what a texture can't: red is a number of its own for each leaf or twig, green how much sky it sees,
blue how yellow or dead it is, alpha how thick the wood is (leaves: 0).
Metres. The foot of the trunk is the origin.
"""
import math
import os

import bpy
import numpy as np

from city_props_kit import catmull, noise3, unit

UP = np.array([0.0, 0.0, 1.0])


def turned(v, axis, angle):
    """v turned about axis (both rows of vectors) by angles in radians."""
    c, s = np.cos(angle)[:, None], np.sin(angle)[:, None]
    return v * c + np.cross(axis, v) * s + axis * (axis * v).sum(1, keepdims=True) * (1 - c)


def across(d, near=UP):
    """The unit vectors square to d that come closest to `near`."""
    n = near - d * (d * near).sum(-1, keepdims=True)
    bad = np.linalg.norm(n, axis=-1) < 0.05
    if np.any(bad):
        n = np.where(np.atleast_1d(bad)[:, None], np.array([1.0, 0, 0]) - d * d[..., :1], n)
    return unit(n)


def spread_out(rng, make, count, gap):
    """Points from make(n) that keep their distance from each other. The gap shrinks when there is no more room."""
    kept = np.empty((0, 3))
    tries = 0
    while len(kept) < count:
        for p in make(400):
            if len(kept) == 0 or ((kept - p) ** 2).sum(1).min() > gap * gap:
                kept = np.vstack([kept, p])
                if len(kept) == count:
                    break
        tries += 1
        if tries % 6 == 0:
            gap *= 0.9
    return kept


class Crown:
    """The room that the leaves fill: a few overlapping lobes with a rough edge, `rough` metres deep, finer with more `grain`."""

    def __init__(self, lobes, seed, rough=0.45, grain=1.0):
        lobes = np.asarray(lobes, float)
        self.c, self.r = lobes[:, :3], lobes[:, 3:]
        self.seed, self.rough, self.grain, self.holes = seed, rough, grain, np.empty((0, 4))

    def bite(self, rng, count, low, high):
        """Takes round pieces out of the rim, where limbs have broken off or never got any light."""
        self.holes = np.column_stack([spread_out(rng, self.points(rng, -0.1, 0.35), count, 2 * high), rng.uniform(low, high, count)])
        return self

    def depth(self, p):
        """How deep inside a point lies, in metres; less than 0 is outside."""
        d = np.full(len(p), -1e9)
        for c, r in zip(self.c, self.r):
            d = np.maximum(d, (1 - np.linalg.norm((p - c) / r, axis=1)) * r.min())
        d = d + noise3(p, 0.55 * self.grain, self.seed)[:, 0] * self.rough + noise3(p, 1.4 * self.grain, self.seed + 1)[:, 1] * self.rough * 0.45
        for h in self.holes:
            d = np.minimum(d, np.linalg.norm(p - h[:3], axis=1) - h[3])
        return d

    def points(self, rng, low, high):
        """A maker of random points between two depths, for spread_out."""
        a, b = (self.c - self.r).min(0) - 0.4, (self.c + self.r).max(0) + 0.4

        def make(n):
            p = rng.uniform(a, b, (n * 6, 3))
            d = self.depth(p)
            return p[(d > low) & (d < high)][:n]
        return make

    def fill(self, rng, gap, low, high):
        """Points about `gap` apart everywhere between two depths."""
        a, b = (self.c - self.r).min(0) - 0.4, (self.c + self.r).max(0) + 0.4
        g = np.stack(np.meshgrid(*[np.arange(p, q, gap) for p, q in zip(a, b)], indexing="ij"), -1).reshape(-1, 3)
        g = g + rng.uniform(-0.5, 0.5, g.shape) * gap
        d = self.depth(g)
        return rng.permutation(g[(d > low) & (d < high)])


class Wood:
    """Branches as a list of joints. Each knows its parent, and parents always come first."""

    def __init__(self, trunk):
        self.p = np.asarray(trunk, float)
        self.parent = np.arange(-1, len(self.p) - 1)
        self.way = unit(np.gradient(self.p, axis=0))
        self.age = np.zeros(len(self.p), int)                    # in which round of growing it came
        self.rounds = 0

    def grow(self, aims, step, reached, lowest=0, keep=0.5, lift=0.0, below=0.0, turn=1.0, far=99.0, most=400):
        """Every aim pulls the joint nearest to it, and pulled joints grow by one step, until all aims are reached.
        keep: how much a branch holds on to its direction. lift: pull towards the sky. Joints before `lowest` don't sprout.
        below: how far under its aim a branch starts, for each metre that the aim is away from the trunk.
        turn: how much a branch prefers to send out a new one to turning round itself. far: aims further off than this stay out of
        reach; a twig that went there would hang in the air like a thread."""
        self.rounds += 1
        aims = np.asarray(aims, float)

        def pulls(aims, first):
            """The cheapest joint from `first` on for each aim, and what it costs."""
            p, w = self.p[first:], self.way[first:]
            near, cost = [], []
            for s in np.array_split(aims - UP * (below * np.linalg.norm(aims[:, :2], axis=1))[:, None], len(aims) // 1500 + 1):
                d = np.sqrt(np.maximum((s * s).sum(1)[:, None] + (p * p).sum(1) - 2 * s @ p.T, 1e-9))
                ahead = (s @ w.T - (p * w).sum(1)) / d
                d *= 1 + turn * np.clip(0.4 - ahead, 0, 1.4)
                best = d.argmin(1)
                near.append(best + first)
                cost.append(d[np.arange(len(s)), best])
            return np.concatenate(near), np.concatenate(cost)
        near, cost = pulls(aims, lowest)
        close = np.linalg.norm(aims - self.p[near], axis=1) < far
        aims, near, cost = aims[close], near[close], cost[close]
        sprouts = np.zeros(len(self.p) + most * len(aims) // 4 + 64, int)
        for _ in range(most):
            if len(aims) == 0:
                break
            at, back = np.unique(near, return_inverse=True)
            pull = np.zeros((len(at), 3))
            np.add.at(pull, back, unit(aims - self.p[near]))
            fresh = (sprouts[at] < 3) & (np.linalg.norm(pull, axis=1) > 0.05)
            # A bud at the end goes on, one on the side starts afresh.
            hold = np.where(sprouts[at] == 0, keep, keep * 0.3)[:, None]
            way = unit(unit(pull) + hold * self.way[at] + lift * UP)
            new = self.p[at] + way * step
            # Aims whose joint can't grow any more are given up.
            alive = fresh[back]
            sprouts[at] += 1
            first = len(self.p)
            self.p = np.vstack([self.p, new[fresh]])
            self.parent = np.concatenate([self.parent, at[fresh]])
            self.way = np.vstack([self.way, way[fresh]])
            self.age = np.concatenate([self.age, np.full(fresh.sum(), self.rounds)])
            aims, near, cost = aims[alive], near[alive], cost[alive]
            if len(aims) == 0 or len(self.p) == first:
                break
            new = self.p[first:]
            open_ = np.concatenate([((a * a).sum(1)[:, None] + (new * new).sum(1) - 2 * a @ new.T).min(1) for a in np.array_split(aims, len(aims) // 3000 + 1)]) > reached ** 2
            aims, near, cost = aims[open_], near[open_], cost[open_]
            if len(aims):
                other, price = pulls(aims, first)
                better = price < cost
                near, cost = np.where(better, other, near), np.where(better, price, cost)

    def thicken(self, tip, trunk, at):
        """A limb is as thick as all of its twigs together. The exponent is chosen so that joint `at` gets the radius `trunk`."""
        ends = np.ones(len(self.p))
        ends[self.parent[1:]] = 0

        def radii(e):
            s = ends * tip ** e
            for i in range(len(self.p) - 1, 0, -1):
                s[self.parent[i]] += s[i]
            return s ** (1 / e)
        lo, hi = 1.6, 4.5
        for _ in range(18):
            e = (lo + hi) / 2
            if radii(e)[at] > trunk:
                lo = e
            else:
                hi = e
        self.r = radii(e)
        self.ends = ends > 0
        self.dead = np.zeros(len(self.p), bool)
        # Where many limbs leave at once, the one that goes on doesn't shrink all of a sudden.
        main = self.main()
        for i in range(1, len(self.p)):
            q = self.parent[i]
            if main[q] == i:
                self.r[i] = max(self.r[i], self.r[q] - 0.09 * np.linalg.norm(self.p[i] - self.p[q]))
        return self

    def main(self):
        """For each joint the thickest one that grows out of it, or -1."""
        main = np.full(len(self.p), -1)
        for i in range(len(self.p) - 1, 0, -1):
            q = self.parent[i]
            if main[q] < 0 or self.r[i] >= self.r[main[q]]:
                main[q] = i
        return main

    def ease(self, times=3, share=0.5):
        """Takes the zigzag out of the branches."""
        kids = np.bincount(self.parent[1:], minlength=len(self.p))
        for _ in range(times):
            total = np.zeros_like(self.p)
            np.add.at(total, self.parent[1:], self.p[1:])
            mean = np.where(kids[:, None] > 0, (total / np.maximum(kids, 1)[:, None] + self.p[self.parent]) / 2, self.p)
            move = (mean - self.p) * share
            move[self.age == 0] = 0
            self.p = self.p + move
        return self

    def sag(self, amount, thick):
        """Thin wood far from upright bends down under its leaves; nothing thicker than `thick` does."""
        edge = self.p[1:] - self.p[self.parent[1:]]
        long = np.linalg.norm(edge, axis=1)
        soft = np.clip(1 - self.r[1:] / thick, 0, 1) ** 1.5
        d = unit(edge)
        d = unit(d - UP * (amount * soft * np.sqrt(1 - np.clip(d[:, 2], -1, 1) ** 2))[:, None]) * long[:, None]
        for i in range(1, len(self.p)):
            self.p[i] = self.p[self.parent[i]] + d[i - 1]
        return self

    def kill(self, rng, count, thin, thick, below):
        """A few branches in the lower crown have died and carry no leaves any more."""
        can = np.flatnonzero((self.r > thin) & (self.r < thick) & (self.p[:, 2] < below))
        self.dead[rng.choice(can, min(count, len(can)), replace=False)] = True
        for i in range(1, len(self.p)):
            self.dead[i] |= self.dead[self.parent[i]]
        return self

    def chains(self):
        """The joints sorted into branches, thickest way first: lists of joint numbers. The first of a side branch lies on its limb."""
        main, out = self.main(), []
        for i in range(len(self.p)):
            if i == 0 or main[self.parent[i]] != i:
                c = [i] if i == 0 else [self.parent[i], i]
                while main[c[-1]] >= 0:
                    c.append(main[c[-1]])
                out.append(np.array(c))
        return out


class Shade:
    """How the leaves shade each other, counted in small cells of air."""

    def __init__(self, p, area, cell=0.25):
        self.cell, self.low = cell, p.min(0) - 5 * cell
        self.n = np.ceil((p.max(0) - self.low) / cell).astype(int) + 6
        i = ((p - self.low) / cell).astype(int)
        g = np.zeros(self.n)
        np.add.at(g, tuple(i.T), area)
        self.g = self.blur(g, 1) / cell ** 3
        self.slope = np.stack(np.gradient(self.blur(g, 3)), -1)

    @staticmethod
    def blur(g, times):
        for _ in range(times):
            for ax in range(3):
                g = (np.roll(g, 1, ax) + 2 * g + np.roll(g, -1, ax)) / 4
        return g

    def at(self, p):
        return tuple(np.clip(((p - self.low) / self.cell).astype(int), 0, self.n - 1).T)

    def out(self, p, middle):
        """Which way leads out of the leaves. Deep inside, away from the middle of the crown."""
        s = -self.slope[self.at(p)]
        return unit(unit(s) + 0.6 * unit(p - middle))

    def sky(self, p, looks=22, reach=4.5):
        """The share of the sky that a leaf sees: 1 on top of the crown."""
        i = np.arange(looks) + 0.5
        z = 1 - 1.25 * i / looks                                 # a little from below the horizon too
        a = i * 2.39996
        d = np.stack([np.sqrt(1 - z * z) * np.cos(a), np.sqrt(1 - z * z) * np.sin(a), z], 1)
        weight = np.clip(0.35 + z, 0.05, 1)
        seen = np.zeros(len(p))
        steps = np.arange(0.18, reach, 0.3)
        for k in range(looks):
            thick = sum(self.g[self.at(p + d[k] * t)] for t in steps) * 0.3
            seen += np.exp(-0.5 * thick) * weight[k]
        return seen / weight.sum()


# Outlines of leaves from the stalk (0, 0) to the tip (0, 1), then triangles. Every leaf lies in a square of its own in the texture.
def _fan(rim, middle):
    """An outline that starts at the stalk and goes round to the left, folded along points on the midrib."""
    rim, middle = np.array(rim, float), np.array(middle, float).reshape(-1, 2)
    right = rim[1:-1][::-1] * (-1, 1)
    v = np.vstack([rim, right, middle])
    n, k, m = len(rim), len(right), len(middle)
    left = list(range(n))
    other = [n - 1] + list(range(n, n + k)) + [0]
    spine = [0] + [n + k + i for i in range(m)] + [n - 1]
    f = []
    for side, bones in ((left, spine), (other, spine[::-1])):
        i, j = 0, 0
        while i < len(side) - 1 or j < len(bones) - 1:
            # Walk up both lines and always close the shorter gap.
            go = j == len(bones) - 1 or (i < len(side) - 1 and np.linalg.norm(v[side[i + 1]] - v[bones[j]]) <= np.linalg.norm(v[side[i]] - v[bones[j + 1]]))
            t = (side[i], bones[j], side[i + 1]) if go else (side[i], bones[j], bones[j + 1])
            i, j = (i + 1, j) if go else (i, j + 1)
            if len(set(t)) == 3:
                f.append(t)
    f = np.array(f)
    p = v[f]
    a, b = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    turn = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    f[turn < 0] = f[turn < 0][:, ::-1]
    return v, f[np.abs(turn) > 1e-9]


def _pinnate(pairs, wide, leaflet):
    """A feathery leaf: pairs of oval leaflets along a thin rib, the longest ones in the middle."""
    v, f = [(-0.007, 0), (0.007, 0), (0, 0.97)], [(0, 1, 2)]
    for i in range(pairs):
        y = 0.10 + 0.86 * i / (pairs - 1)
        k = math.sin(math.pi * (0.20 + 0.66 * i / (pairs - 1))) ** 0.7
        for s in (1, -1):
            n = len(v)
            x, lift = s * wide * k, leaflet * k
            v += [(0, y), (x * 0.55, y - lift * 0.40), (x, y + lift * 0.45), (x * 0.45, y + lift * 0.70)]
            f += [(n, n + 1, n + 2), (n, n + 2, n + 3)] if s > 0 else [(n, n + 2, n + 1), (n, n + 3, n + 2)]
    return np.array(v, float), np.array(f)


# Broad, with shallow bays: with deep ones the whole crown looks like a heap of stars.
PLANE = _fan([(0, 0), (-0.27, -0.05), (-0.50, 0.15), (-0.45, 0.31), (-0.59, 0.55), (-0.38, 0.63), (-0.24, 0.82), (0, 1)], [(0, 0.45)])
ELM = _fan([(0, 0), (-0.27, 0.30), (-0.21, 0.66), (0, 1)], [])
PEAR = _fan([(0, 0), (-0.33, 0.24), (-0.31, 0.62), (0, 1)], [(0, 0.5)])
LOCUST = _pinnate(10, 0.18, 0.068)
BLADE = np.array([(-0.032, 0), (0.032, 0), (-0.024, 0.55), (0.024, 0.55), (0, 1)]), np.array([(0, 1, 3), (0, 3, 2), (2, 3, 4)])
SHAPES = dict(plane=(PLANE, 0), elm=(ELM, 1), pear=(PEAR, 2), locust=(LOCUST, 3), blade=(BLADE, 1))


def leaves(mesh, slot, kind, root, foot, axis, face, size, curl, fold, soft, colour, rng, own=0.45):
    """A small folded mesh for each leaf. root: where the stalk leaves the twig, foot: where the blade begins, axis: towards the tip,
    face: the upper side, size: metres. curl: how far the tip hangs, fold: how much the halves rise.
    soft: the normal of the crown there, own: how much of its own normal a leaf keeps. A crown of nothing but own normals glitters."""
    (flat, tris), row = SHAPES[kind]
    k, n = len(foot), len(flat)
    side = np.cross(axis, face)
    x, y = flat[:, 0][None], flat[:, 1][None]
    curl, fold = curl[:, None], fold[:, None]
    z = fold * np.abs(x) - curl * y ** 2
    v = foot[:, None] + size[:, None, None] * (x[..., None] * side[:, None] + y[..., None] * axis[:, None] + z[..., None] * face[:, None])
    turned_up = unit(face[:, None] - side[:, None] * (fold * np.sign(x) * 0.8)[..., None] + axis[:, None] * (2 * curl * y)[..., None])
    turned_up = turned_up * np.sign((face * soft).sum(1) + 1e-6)[:, None, None]
    normal = unit(turned_up * own + soft[:, None] * (1 - own))
    # The stalk is one long triangle that ends in the foot of the blade.
    wide = side * (0.012 * size)[:, None]
    v = np.concatenate([v, (root - wide)[:, None], (root + wide)[:, None]], 1)
    normal = np.concatenate([normal, soft[:, None], soft[:, None]], 1)
    f = np.vstack([tris, [(n, n + 1, 0)]])
    # Four leaves of each kind lie side by side in the texture.
    u = (rng.integers(0, 4, k)[:, None] + np.concatenate([0.5 + x[0] / 1.28, [0.5, 0.5]])) / 4
    w = np.broadcast_to((row + np.concatenate([0.06 + y[0] * 0.9, [0.02, 0.02]])) / 4, u.shape)
    f = (f[None] + (np.arange(k) * (n + 2))[:, None, None]).reshape(-1, 3)
    mesh.add(v.reshape(-1, 3), f, np.stack([u, w], -1).reshape(-1, 2), normal.reshape(-1, 3), np.repeat(colour, n + 2, 0), slot, k)


def foliage(mesh, slot, wood_slot, kind, wood, rng, middle, size, gap, thin, stalk, hang, shoots, flat, yellow, most=1.0):
    """Leaves along all wood thinner than `thin` and on short shoots that stand on it. Returns how they shade each other.
    gap: metres between two leaves, stalk: its length, hang: how much the blades droop, shoots: how many on each joint,
    flat: 1 for leaves in two rows left and right of the twig, 0 for leaves all round it, yellow: share of leaves that have turned,
    most: share of leaves that have not fallen yet."""
    i = np.arange(1, len(wood.p))
    i = i[(wood.r[i] < thin) & ~wood.dead[i]]
    a, b = wood.p[wood.parent[i]], wood.p[i]
    # Short shoots, left and right in turn, longest where there is light.
    n = rng.poisson(shoots, len(i))
    at = np.repeat(np.arange(len(i)), n)
    d = unit(b - a)[at]
    foot = a[at] + (b - a)[at] * rng.random((len(at), 1))
    out = across(d, UP + rng.normal(0, 0.25, (len(at), 3)))
    aside = np.cross(d, out) * rng.choice((-1.0, 1.0), len(at))[:, None]
    way = unit(d * rng.uniform(0.3, 0.9, (len(at), 1)) + aside + out * rng.uniform(-0.15, 0.5, (len(at), 1)) + 0.25 * unit(foot - middle))
    long = rng.uniform(1.2, 4.5, len(at)) * gap
    turn = unit(way + rng.normal(0, 0.25, (len(at), 3)) + UP * 0.1)
    paths = np.stack([foot, foot + way * long[:, None] * 0.5, foot + (way + turn) * long[:, None] * 0.5], 1)
    A = np.concatenate([a, paths[:, 0], paths[:, 1]])
    B = np.concatenate([b, paths[:, 1], paths[:, 2]])
    group = np.concatenate([i, i[at], i[at]])
    end = np.concatenate([wood.ends[i], np.zeros(len(at), bool), np.ones(len(at), bool)])
    # Leaves at even distances, and one more at the very end.
    reach = np.linalg.norm(B - A, axis=1)
    n = np.floor(reach / gap + rng.random(len(A))).astype(int) + end
    at = np.repeat(np.arange(len(A)), n)
    nth = np.concatenate([np.arange(k) for k in n]) if len(n) else np.empty(0, int)
    keep = rng.random(len(at)) < most
    at, nth = at[keep], nth[keep]
    k = len(at)
    t = np.where(end[at], (nth + 1) / np.maximum(n[at], 1), (nth + rng.uniform(0.2, 0.8, k)) / np.maximum(n[at], 1))
    root = A[at] + (B - A)[at] * t[:, None]
    d = unit((B - A)[at])
    up = across(d, UP + rng.normal(0, 0.2, (k, 3)))
    left = np.cross(d, up) * np.where((nth + at) % 2, 1.0, -1.0)[:, None]
    round_ = turned(left, d, rng.uniform(-math.pi, math.pi, k))
    left = unit(np.where(rng.random((k, 1)) < flat, left, round_ + UP * 0.2))
    last = (end[at] & (nth == n[at] - 1))[:, None]
    lead = unit(np.where(last, d + 0.2 * left, d * 0.45 + left) + rng.normal(0, 0.18, (k, 3)))
    foot = root + lead * (stalk * rng.uniform(0.6, 1.2, k))[:, None]
    axis = unit(lead - UP * (hang * rng.uniform(0.4, 1.6, k))[:, None] + rng.normal(0, 0.15, (k, 3)))
    face = across(axis, UP + 0.45 * unit(foot - middle) + rng.normal(0, 0.38, (k, 3)))
    big = size * rng.uniform(0.62, 1.15, k) * np.where(last[:, 0], 0.85, 1.0)
    flat_, tris = SHAPES[kind][0]
    p = flat_[tris]
    u, w = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    area = np.abs(u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]).sum() / 2
    centre = foot + axis * big[:, None] * 0.45
    shade = Shade(centre, big ** 2 * area)
    sky = shade.sky(centre)
    # Whole twigs turn yellow together, first the ones in deep shade and those at the very tips.
    twig = np.random.default_rng(int(rng.integers(1 << 30))).random(len(wood.p))[group[at]]
    patch = 0.5 + 0.5 * noise3(centre, 0.8, 7.7)[:, 0]
    old = np.clip((yellow * 2.2 - 0.55 * twig - 0.45 * patch) * 2.2 + rng.normal(0, 0.16, k), 0, 1) * 0.85
    old = np.where(rng.random(k) < 0.02 + yellow * 0.06, rng.uniform(0.6, 1.0, k), old)
    colour = np.stack([rng.random(k), sky, old, np.zeros(k)], 1)
    leaves(mesh, slot, kind, root, foot, axis, face, big, rng.uniform(0.0, 0.34, k), rng.uniform(0.08, 0.5, k), shade.out(centre, middle), colour, rng)
    if len(paths):
        c = np.stack([rng.random(len(paths)), shade.sky(paths[:, 1]), rng.random(len(paths)) * 0.3, np.full(len(paths), 0.02)], 1)
        stems(mesh, wood_slot, paths, np.full(len(paths), 0.0028), np.full(len(paths), 0.0014), c)
    shade.count, shade.area = k, float((big ** 2 * area).sum())
    return shade


def tufts(mesh, slot, at, high, rng, each=9, spread=0.045):
    """Tufts of grass: a few bent blades from each point of `at`, `high` metres long, some of them dry."""
    k = len(at) * each
    root = np.repeat(at, each, 0) + rng.normal(0, spread, (k, 3)) * (1, 1, 0) - UP * 0.01
    long = np.repeat(np.broadcast_to(high, len(at)), each) * rng.uniform(0.55, 1.15, k)
    out = unit(rng.normal(0, 1, (k, 3)) * (1, 1, 0) + 1e-6)
    axis = unit(UP + out * rng.uniform(0.05, 0.75, k)[:, None])
    face = across(axis, -out)
    dry = np.repeat(rng.random(len(at)) ** 2, each) * 0.55 + rng.uniform(0, 0.28, k)
    colour = np.stack([rng.random(k), np.full(k, 0.9), dry, np.zeros(k)], 1)
    soft = unit(UP + rng.normal(0, 0.18, (k, 3)))
    leaves(mesh, slot, "blade", root, root, axis, face, long, rng.uniform(0.1, 0.6, k), np.zeros(k), soft, colour, rng, 0.15)


def fallen(mesh, slot, kind, at, size, rng, yellow=0.4):
    """Dry leaves that lie on the ground, curled up at the rim."""
    k = len(at)
    face = unit(UP + rng.normal(0, 0.22, (k, 3)))
    axis = across(face, unit(rng.normal(0, 1, (k, 3))))
    colour = np.stack([rng.random(k), np.full(k, 0.85), np.where(rng.random(k) < yellow, rng.uniform(0, 0.4, k), rng.uniform(0.5, 1, k)), np.zeros(k)], 1)
    foot = at - axis * (size * 0.45) + UP * rng.uniform(0.008, 0.03, k)[:, None]
    leaves(mesh, slot, kind, foot, foot, axis, face, size * rng.uniform(0.7, 1.15, k), rng.uniform(-0.35, 0.25, k), rng.uniform(0.15, 0.6, k), np.broadcast_to(UP, (k, 3)), colour, rng, 0.35)


def stems(mesh, slot, paths, r0, r1, colour, sides=3):
    """Many thin rods at once. paths: (n, k, 3)."""
    n, k = paths.shape[:2]
    way = unit(np.gradient(paths, axis=1))
    a = across(way.reshape(-1, 3), np.array([0.3, 0.2, 1.0])).reshape(n, k, 3)
    b = np.cross(way, a)
    t = 2 * math.pi * np.arange(sides) / sides
    r = (r0[:, None] + (r1 - r0)[:, None] * np.linspace(0, 1, k))[:, :, None, None]
    out = a[:, :, None] * np.cos(t)[:, None] + b[:, :, None] * np.sin(t)[:, None]
    v = paths[:, :, None] + r * out
    i, j = np.meshgrid(np.arange(k - 1), np.arange(sides), indexing="ij")
    q = np.stack([i * sides + j, i * sides + (j + 1) % sides, (i + 1) * sides + (j + 1) % sides, (i + 1) * sides + j], -1).reshape(-1, 4)
    f = np.vstack([q[:, :3], q[:, [0, 2, 3]]])
    f = (f[None] + (np.arange(n) * k * sides)[:, None, None]).reshape(-1, 3)
    long = np.concatenate([np.zeros((n, 1)), np.cumsum(np.linalg.norm(np.diff(paths, axis=1), axis=2), 1)], 1)
    uv = np.stack(np.broadcast_arrays((np.arange(sides) / sides)[None, None], long[:, :, None] * 3), -1)
    mesh.add(v.reshape(-1, 3), f, uv.reshape(-1, 2), out.reshape(-1, 3), np.repeat(colour, k * sides, 0), slot, n)


def bark(mesh, slot, wood, rng, shade, relief=None, pieces=0.55):
    """A tube round every branch. The trunk gets roots, bumps and whatever relief(angle, height) adds, in shares of its radius.
    pieces: metres of trunk that one repeat of the texture goes round."""
    for number, c in enumerate(wood.chains()):
        p, r = wood.p[c].copy(), wood.r[c].copy()
        if number:
            r[0] = min(r[1] * 1.35, wood.r[c[0]] * 0.92)
        if len(p) > 2 and r[0] > 0.03:
            path = catmull(p, max(0.07, r[0] * 0.55))
            at = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
            on = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
            r = np.interp(on / on[-1], at / at[-1], r)
            p = path
        r[-1] = min(r[-1], 0.0012)
        sides = 26 if number == 0 else int(np.clip(round(3 + r[0] * 90), 3, 14))
        k = len(p)
        way = unit(np.gradient(p, axis=0))
        a = np.empty_like(p)
        a[0] = across(way[0], np.array([1.0, 0.1, 0]) if abs(way[0][2]) > 0.7 else UP)
        for i in range(1, k):
            a[i] = unit(a[i - 1] - way[i] * (a[i - 1] @ way[i]))
        b = np.cross(way, a)
        t = 2 * math.pi * np.arange(sides + 1) / sides           # the seam has two rows, for the texture
        out = a[:, None] * np.cos(t)[None, :, None] + b[:, None] * np.sin(t)[None, :, None]
        long = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
        shape = np.ones((k, sides + 1))
        if r[0] > 0.03:
            q = p[:, None] + out * r[:, None, None]
            shape += 0.16 * noise3(q.reshape(-1, 3), 1.6, number * 1.7)[:, 0].reshape(k, -1) + 0.08 * noise3(q.reshape(-1, 3), 4.5, number * 1.3)[:, 1].reshape(k, -1)
        if number == 0:
            h = np.maximum(p[:, 2], 0)
            root = np.exp(-h / (1.1 * wood.r[0]))[:, None]
            shape += root * (0.75 + 0.42 * np.sin(5 * t + wood.r[0] * 40)[None] + 0.25 * np.sin(3 * t + 1)[None])
            if relief is not None:
                shape += relief(t[None], h[:, None])
            shape[:, -1] = shape[:, 0]
        v = p[:, None] + out * (r[:, None] * shape)[..., None]
        turns = max(1, round(2 * math.pi * r[0] / pieces))
        size = 2 * math.pi * np.maximum(r, r[0] * 0.35) / turns
        along = np.concatenate([[0], np.cumsum(np.diff(long) / ((size[1:] + size[:-1]) / 2))])
        uv = np.stack(np.broadcast_arrays(turns * t[None] / (2 * math.pi), along[:, None] + number * 0.37 % 1), -1)
        i, j = np.meshgrid(np.arange(k - 1), np.arange(sides), indexing="ij")
        w = sides + 1
        q = np.stack([i * w + j, i * w + j + 1, (i + 1) * w + j + 1, (i + 1) * w + j], -1).reshape(-1, 4)
        f = np.vstack([q[:, :3], q[:, [0, 2, 3]]])
        # Normals of the bent surface, the same on both sides of the seam.
        g = np.zeros_like(v).reshape(-1, 3)
        x = v.reshape(-1, 3)
        square = np.cross(x[f[:, 1]] - x[f[:, 0]], x[f[:, 2]] - x[f[:, 0]])
        for e in range(3):
            np.add.at(g, f[:, e], square)
        g = g.reshape(k, w, 3)
        g[:, 0] = g[:, -1] = g[:, 0] + g[:, -1]
        normal = unit(g + out * 1e-9)
        colour = np.empty((k, w, 4))
        colour[..., 0] = rng.random()
        colour[..., 1] = shade.sky(p)[:, None]
        colour[..., 2] = 1.0 if wood.dead[c[-1]] else rng.random() * 0.3
        colour[..., 3] = np.clip(r / 0.12, 0.02, 1)[:, None]
        mesh.add(v.reshape(-1, 3), f, uv.reshape(-1, 2), normal.reshape(-1, 3), colour.reshape(-1, 4), slot)


class Mesh:
    """Triangles with corner colours, collected from many pieces and written as one model."""

    def __init__(self, name):
        self.name = name
        self.parts, self.slots = [], []
        self.shells = self.open = 0

    def add(self, v, f, uv, normal, colour, slot, shells=1):
        """v (n, 3) metres, f (m, 3), uv (n, 2), normal (n, 3), colour (n, 4) from 0 to 1."""
        if slot not in self.slots:
            self.slots.append(slot)
        self.parts.append((v, f, uv, normal, colour, self.slots.index(slot)))
        self.shells += shells

    def hard(self, shell, slot):
        """A part of city_props_kit with flat faces, textured in metres from the side that each face looks to."""
        for face in shell.f:
            p = shell.v[list(face)]
            n = unit(np.cross(p[1] - p[0], p[2] - p[0]))
            self.add(p, np.array([(0, i, i + 1) for i in range(1, len(p) - 1)]), np.delete(p, np.argmax(np.abs(n)), 1), np.tile(n, (len(p), 1)), np.ones(4), slot, 0)

    def arrays(self):
        base, V, Fa, U, N, C, M = 0, [], [], [], [], [], []
        for v, f, uv, n, c, s in self.parts:
            V.append(v), Fa.append(f + base), U.append(uv), N.append(n), C.append(np.broadcast_to(c, (len(v), 4))), M.append(np.full(len(f), s))
            base += len(v)
        # Rounded numbers squeeze to half the size in the asset, and nobody sees half a millimetre.
        v = np.round(np.vstack(V) * 1600) / 16
        return (v, np.vstack(Fa), np.round(np.vstack(U) * 1024) / 1024, unit(np.round(np.vstack(N) * 64)), np.round(np.clip(np.vstack(C), 0, 1) * 255) / 255,
                np.concatenate(M))

    def build(self):
        v, f, uv, n, c, m = self.arrays()
        p = v[f]
        flat = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1) < 1e-3
        f, m = f[~flat], m[~flat]
        me = bpy.data.meshes.new(self.name)
        me.vertices.add(len(v))
        me.vertices.foreach_set("co", v.astype(np.float32).ravel())
        me.loops.add(len(f) * 3)
        me.loops.foreach_set("vertex_index", f.astype(np.int32).ravel())
        me.polygons.add(len(f))
        me.polygons.foreach_set("loop_start", np.arange(0, len(f) * 3, 3, dtype=np.int32))
        for s in self.slots:
            me.materials.append(bpy.data.materials.get(s) or bpy.data.materials.new(s))
        me.polygons.foreach_set("material_index", m.astype(np.int32))
        me.polygons.foreach_set("use_smooth", np.ones(len(f), bool))
        me.update(calc_edges=True)
        i = f.ravel()
        me.uv_layers.new(name="UVMap").uv.foreach_set("vector", uv[i].astype(np.float32).ravel())
        colour = me.color_attributes.new("Colour", "FLOAT_COLOR", "CORNER")
        colour.data.foreach_set("color", c[i].astype(np.float32).ravel())
        me.normals_split_custom_set(n[i].astype(np.float32).tolist())
        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)
        return ob

    def export(self, folder):
        ob = self.build()
        for o in bpy.context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        path = os.path.join(folder, self.name + ".fbx")
        bpy.ops.export_scene.fbx(
            filepath=path, use_selection=True, object_types={"MESH"}, mesh_smooth_type="FACE", axis_forward="-Z", axis_up="Y",
            apply_unit_scale=True, use_tspace=False, bake_anim=False, use_metadata=False, colors_type="LINEAR")
        me, tris = ob.data, len(ob.data.polygons)
        bpy.data.objects.remove(ob)
        bpy.data.meshes.remove(me)
        return path, tris
