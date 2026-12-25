"""Synthesises every sound of the city (buildings, glass, cars, roars, weather, music) from nothing but numpy, and checks it.

    python make_city_sounds.py                   write Art/Generated/City/S_*.wav, then print the check table
    python make_city_sounds.py --preview DIR     also draw spectrograms (one PNG per family) into DIR
    python make_city_sounds.py --only Collapse   only the families whose name contains this text
    python make_city_sounds.py --check           do not synthesise, only check the files on disk

48 kHz, 16-bit; mono, and stereo for the three loops. Same seeds, same files. No samples are used.
The physical layers of the fight's sounds (thump, body, stones, breaks, friction, street ...) come from make_sounds.py.
New here:

    creak     a loaded joint: irregular slips of steel or timber that ring in a big, dull, inharmonic frame whose pitch bends
    snaps     rebar and bolts that tear: a hard crack and a short, impure ring
    slab      one storey landing on the next
    shards    glass: thousands of small bright splinters, first the panes, then the rain on the street
    bubbles   water: every bubble that closes rings once, the smaller the higher and the shorter, and its pitch rises
    voice     a throat: one pulse of air per cycle, every cycle a little too early, too late, too weak or too strong
    ring_...  everything for the loops works on a circle, so that the end runs into the beginning by construction
"""
import argparse
import os
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from make_sounds import (CEILING, SR, Mix, air, band, biquad_response, body, breaks, centroid, chatter, convolve, crunch, db,
                         falling, filt, friction, grain, hit_env, k_weighted, lead, limiter, lone, loop, loudest, loudness,
                         master, modes, painted_noise, picture, poisson_times, profile, read_wav, rumble, seconds, spectrum,
                         stones, street, swell, thump, tone, true_peak, wander, write_wav)

OUT = Path(__file__).resolve().parents[2] / "Art" / "Generated" / "City"


# ---------------------------------------------------------------- building blocks

def late(n, at, x):
    """x moved to the moment `at` in a silence of n samples."""
    out, a = np.zeros(n), int(at * SR)
    if a < n:
        out[a:a + len(x)] = x[:n - a]
    return out


def shaped(x, gain, win=1024):
    """Runs x through a filter that changes over time: gain(t, f) gives the magnitude."""
    hop = win // 4
    window = np.sin(np.pi * (np.arange(win) + 0.5) / win)
    pad = np.concatenate([np.zeros(win), x, np.zeros(2 * win)])
    out, f = np.zeros(len(pad)), np.fft.rfftfreq(win, 1 / SR)
    for a in range(0, len(x) + win, hop):
        t = max((a - win / 2) / SR, 0.0)
        out[a:a + win] += np.fft.irfft(np.fft.rfft(pad[a:a + win] * window) * gain(t, f), win) * window / 2
    return out[win:win + len(x)]


def frame(rng, lo, hi, count, q, length=0.5, tilt=0.5):
    """Impulse response of a big beaten-up structure: many damped modes without any order."""
    t = seconds(int(length * SR))
    f = lo * (hi / lo) ** np.sort(rng.uniform(0, 1, count))
    size = rng.exponential(1, count).clip(0.2, 2) * (f / lo) ** -tilt * rng.choice([-1, 1], count)
    sharp = q * rng.uniform(0.5, 1.6, count)
    x = sum(a * np.sin(2 * np.pi * g * t + p) * np.exp(-np.pi * g / s * t) for a, g, s, p in zip(size, f, sharp, rng.uniform(0, 6, count)))
    return x * np.linspace(1, 0, len(t)) ** 0.5


def creak(rng, n, start, length, slow, fast, lo, hi, q=9, jitter=0.2, bend=0.1, count=24):
    """Stick-slip of a joint under load. `slow` to `fast` slips a second: below 20 they are ticks, above 40 a groan.

    The slips are far from regular and the frame bends while it sounds, so that no note is left standing."""
    m = int(length * SR)
    u = np.arange(m) / m
    top = rng.uniform(0.45, 0.75)
    rise = np.where(u < top, u / top, 1 - 0.6 * (u - top) / (1 - top))
    rate = slow * (fast / slow) ** rise * wander(rng, m, 5, 0.22)
    slips, a = np.zeros(m), 0.0
    while a < m:
        k = int(a)
        slips[k] += np.exp(0.55 * rng.standard_normal()) * rng.choice([1, 1, 1, -0.6])
        if rng.uniform() < 0.3 and k + 400 < m:       # it often gives way in two steps
            slips[k + rng.integers(60, 400)] += 0.5 * np.exp(0.4 * rng.standard_normal())
        a += SR / rate[k] * np.exp(jitter * rng.standard_normal())
    scrape = rng.standard_normal(260) * np.hanning(260) ** 0.5 * np.exp(-np.arange(260) / 70)
    x = convolve(convolve(slips, scrape), frame(rng, lo, hi, count, q))
    rasp = painted_noise(rng, m, lambda t, f: band(f, lo * 2, hi * 1.5, 1.5), 1024) * np.sqrt(convolve(slips ** 2, np.exp(-np.arange(1200) / 220)).clip(0))
    x = x / loudest(x) + 0.3 * rasp / loudest(rasp)
    pace = wander(rng, m, 4, bend)
    at = np.cumsum(pace)
    x = np.interp(at * (m - 1) / at[-1], np.arange(m), x)
    return late(n, start, x * np.sin(np.pi * u ** 0.8) ** 0.7)


def snaps(rng, n, times, amps, lo=240, hi=900):
    """Steel bars and bolts that tear: each one a crack and an impure ring of a tenth of a second."""
    out = np.zeros(n)
    bar = np.array([1, 1.07, 2.32, 2.76, 3.9, 5.4, 6.1, 8.9])
    for at, amp in zip(times, amps):
        f = lo * (hi / lo) ** rng.uniform()
        m = int(0.5 * SR)
        x = modes(rng, m, [0], [1], f * bar * rng.uniform(0.94, 1.06, 8), rng.uniform(12, 40, 8), 0.4, 0.02)
        x = 0.8 * x / loudest(x) + 1.3 * (lambda c: c / loudest(c))(body(rng, m, 350, 5000, 0.016, 0.005, attack=0.0002))
        out += late(n, at, amp * x)
    return out


def slab(rng, size=1.0):
    """One storey landing on the one below, 1.4 s. size 1 is a floor of a tall building, 0.5 a piece of wall."""
    n = int(1.4 * SR)
    m = Mix(n)
    low = rng.uniform(27, 35) / size ** 0.5
    m.add(thump(rng, n, low * rng.uniform(2.0, 2.6), low, 0.07, 0.17 * size ** 0.5, attack=0.005, drive=1.1, start=0.004), 0)
    m.add(body(rng, n, 60, rng.uniform(500, 900), 0.17, 0.05, attack=0.003), -2)
    m.add(body(rng, n, 120, rng.uniform(1500, 2800), 0.03, 0.014, attack=0.0008), 0)
    m.add(breaks(rng, n, 0.0005, 0.16, 60, 5, 170, 2400), 0)
    m.add(crunch(rng, n, 4500 * np.exp(-seconds(n) / 0.11) * wander(rng, n, 40, 0.6), 110, 3800, weight=0.75), -5)
    return m.x


_shards = {}


def shard(step, shape):
    """One splinter hitting something hard: a few very high, thin partials and the click of the contact. Cached."""
    if (step, shape) not in _shards:
        rng = np.random.default_rng([1213, step, shape])
        f0 = 1100 * 2 ** (step / 12)
        t = seconds(int(min(0.16, 260 / f0) * SR))
        x = np.zeros(len(t))
        for r in np.concatenate([[1], rng.uniform(1.15, 4.2, 6)]):
            if f0 * r < 17000:
                x += rng.uniform(0.3, 1) * r ** -0.5 * np.sin(2 * np.pi * f0 * r * t + rng.uniform(0, 6)) * np.exp(-t * np.pi * f0 * r / rng.uniform(35, 130))
        click = np.diff(rng.standard_normal(len(t) + 1)) * np.exp(-t / 0.0006)
        x = (x + 0.5 * click) * (1 - np.exp(-t / 0.00006)) * np.linspace(1, 0, len(t))
        _shards[step, shape] = x / np.abs(x).max()
    return _shards[step, shape]


def shards(rng, n, times, amps, freqs):
    out = np.zeros(n)
    steps = np.clip(np.round(np.log2(np.asarray(freqs) / 1100) * 12), 0, 40).astype(int)
    for at, amp, step, shape, sign in zip((np.asarray(times) * SR).astype(int), amps, steps, rng.integers(0, 9, len(steps)), rng.choice([-1, 1], len(steps))):
        if 0 <= at < n:
            s = shard(int(step), int(shape))[:n - at]
            out[at:at + len(s)] += amp * sign * s
    return out


def glass(rng, n, panes, rain, rain_at, rain_long, bright=1.0):
    """Panes burst one after another; then what flew out reaches the street in handfuls, thousands of splinters."""
    m = Mix(n)
    t = seconds(n)
    for k, at in enumerate(panes):
        size = 1.0 if k == 0 else rng.uniform(0.35, 1)
        p = Mix(int(0.6 * SR))
        s = len(p.x)
        p.add(body(rng, s, 900, 7500, 0.022, 0.008, attack=0.0002), 0)
        p.add(body(rng, s, 170, 900, 0.03, 0.015, attack=0.0008), -3)       # the pane bends before it goes
        count = rng.integers(70, 130)
        when = np.concatenate([rng.exponential(0.012, count // 2), rng.exponential(0.09, count - count // 2)])
        p.add(shards(rng, s, when, np.exp(0.7 * rng.standard_normal(count)) * np.exp(-when / 0.12), 1300 * 5 ** rng.uniform(0, 1, count)), -1)
        m.x += late(n, at, size * p.x)
    if rain:
        env = swell(t, rain_at - 0.25, rain_at + 0.25 * rain_long, rain_at + rain_long, 0.8)
        handfuls = np.zeros(n)          # it comes down in sheets and bunches, not as an even hiss
        for at in poisson_times(rng, n, 16 * env):
            a = int(at * SR)
            w = int(rng.uniform(0.05, 0.16) * SR)
            handfuls[a:a + w] += (rng.pareto(2.2) + 0.3) * np.exp(-np.arange(w) / w * 3)[:n - a]
        rate = rain * env * (0.25 + np.minimum(handfuls, 4))
        times = poisson_times(rng, n, rate)
        force = env[np.minimum((times * SR).astype(int), n - 1)] ** 0.7
        m.add(shards(rng, n, times, force * np.exp(0.8 * np.minimum(rng.standard_normal(len(times)), 2)), 1100 * 6.5 ** rng.uniform(0, 1, len(times)) ** 0.9), -0.5)
        m.add(crunch(rng, n, 0.8 * rate, 500, 4000, weight=0.5, ring=1.4), -10)
    return filt(m.x, ("low", 9500 * bright, 0.6), ("shelf", 4500, 0.7, -3))


def bubbles(rng, n, times, amps, freqs, rise=0.12):
    """Air caught under water. Radius, pitch and damping belong together: 1 mm rings at 3 kHz for 3 ms, 3 cm at 100 Hz for 0.2 s."""
    out = np.zeros(n + SR)
    for at, a, f in zip(times, amps, freqs):
        k, r = int(at * SR), 3.0 / f
        damp = 0.13 / r + 0.0072 * r ** -1.5
        s = seconds(min(int(6 / damp * SR) + 1, SR))
        if 0 <= k < n:
            out[k:k + len(s)] += a * np.sin(2 * np.pi * f * (s + rise * damp * s * s / 2)) * np.exp(-damp * s) * np.minimum(s * f, 1)
    return out[:n]


def voice(rng, n, pitch, jitter, shimmer, split):
    """A throat, cycle by cycle. All arguments are curves of n samples; `split` weakens every second pulse, which
    is how an overblown throat breaks into a growl. Returns the pulses, and how open the throat is at each moment."""
    out, breath, a, odd = np.zeros(n), np.zeros(n), 0, 1
    rise, close = 0.42, 0.56
    while a < n:
        length = max(8, int(SR / pitch[a] * np.exp(jitter[a] * rng.standard_normal())))
        u = np.arange(min(length, n - a)) / length
        amp = np.exp(shimmer[a] * rng.standard_normal()) * (1 - split[a] if odd else 1)
        flow = np.where(u < close, np.exp(3 * u) * np.sin(np.pi * u / rise) / 4.4, -np.exp(-(u - close) / 0.025))
        out[a:a + len(u)] += amp * flow
        breath[a:a + len(u)] = amp * np.exp(-((u - close) % 1) / 0.3)
        a, odd = a + length, 1 - odd
    return out, breath


def mouth(formants, floor=0.05, top=4500):
    """A gain(t, f) for shaped(): resonances (moments, frequencies, strength, width in octaves) that move while it opens."""
    def gain(t, f):
        octave = np.log2(np.maximum(f, 5))
        g = floor + sum(a * np.exp(-0.5 * ((octave - np.log2(np.interp(t, when, where))) / width) ** 2) for when, where, a, width in formants)
        return g / np.sqrt(1 + (f / top) ** 4)
    return gain


def curve(t, *points):
    """Smooth curve through (moment, value) points."""
    when, what = np.array(points, float).T
    k = np.clip(np.searchsorted(when, t, "right") - 1, 0, len(when) - 2)
    u = np.clip((t - when[k]) / (when[k + 1] - when[k]), 0, 1)
    return what[k] + (what[k + 1] - what[k]) * u * u * (3 - 2 * u)


# ---------------------------------------------------------------- buildings

def groan(rng, n, v):
    """It still stands, but not for long: steel yields, concrete cracks, faster and faster."""
    p = [dict(beams=((0.00, 1.1, 9, 48, 75, 900), (0.45, 1.2, 12, 62, 110, 1500), (0.9, 0.95, 16, 85, 190, 2300)), cracks=34, steel=-5, dust=-19),
         dict(beams=((0.00, 0.75, 14, 38, 95, 1300), (0.55, 0.7, 10, 70, 70, 1000), (1.0, 0.65, 20, 95, 160, 2600)), cracks=52, steel=-8, dust=-16),
         dict(beams=((0.02, 1.7, 7, 40, 65, 800), (0.35, 0.6, 18, 60, 210, 2700), (0.95, 1.1, 12, 75, 120, 1700), (1.5, 0.6, 25, 110, 260, 3000)), cracks=40, steel=-3.5, dust=-18)][v]
    t, m = seconds(n), Mix(n)
    long = n / SR
    grow = np.clip(t / (0.8 * long), 0, 1) ** 1.5 * np.clip((long - t) / 0.35, 0, 1) ** 0.5
    # beams under load
    for k, (at, length, slow, fast, lo, hi) in enumerate(p["beams"]):
        m.add(creak(rng, n, at, length, slow, fast, lo, hi, q=13, jitter=0.2, bend=0.2, count=18), p["steel"] + 2 + 1.2 * k)
    # concrete: a first dry crack, then more and more of them, in bursts
    first = np.concatenate([[0.012], np.sort(1 - rng.uniform(0, 1, p["cracks"]) ** 1.9) * (long - 0.35)])
    for k, at in enumerate(np.sort(first)):
        near = 0.2 + 0.8 * at / long
        m.x += late(n, at, breaks(rng, int(0.35 * SR), 0.0003, rng.uniform(0.006, 0.05), rng.integers(4, 16), 2, 160, 2600)
                    * 10 ** ((-19 + 10 * near + 3.5 * rng.standard_normal()) / 20) * (1.6 if k == 0 else 1))
    deep = np.sort(rng.uniform(0.15, 0.85, 4)) * long
    for at in deep:         # deep knocks, as a joint of the frame jumps
        m.add(late(n, at, slab(rng, 0.55)), -9 + 5 * at / long)
    m.add(snaps(rng, n, rng.uniform(0.45, 0.88, 4) * long, rng.uniform(0.4, 1, 4)), -8)
    m.add(crunch(rng, n, 1900 * grow * wander(rng, n, 14, 0.9), 120, 3200, weight=0.75), -13)
    m.add(rumble(rng, n, 27, 85, 9, 0.4) * (0.25 + 0.75 * grow), -5)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 60, 420, 1.5) * (100 / np.maximum(f, 60)) ** 0.7) * (0.15 + 0.85 * grow) * wander(rng, n, 9, 0.5), -12)
    m.add(falling(rng, n, 34, 0.35 * long, 0.5, 500, 4500), p["dust"])
    return street(rng, m.x, 0.3, far=0.5, taps=10, tail=0.9)


def fall(rng, n, v):
    """The whole building tips over: air rushes, storeys shear, and all of it grows until the street stops it."""
    p = [dict(rush=-4, creaks=9, cracks=150, power=2.0), dict(rush=-6, creaks=13, cracks=210, power=1.6)][v]
    t, m = seconds(n), Mix(n)
    long = n / SR - 0.12
    u = np.clip(t / long, 0, 1)
    grow = 10 ** (-(23 * (1 - u) ** 1.25) / 20)             # 23 dB louder at the end
    m.add(air(rng, n, 0.06 + 0.94 * u ** p["power"], 50, 420, 1.1, 0.35, 12) * grow, p["rush"])
    m.add(air(rng, n, 0.06 + 0.94 * u ** p["power"], 160, 1700, 0.9, 0.5, 24) * grow, p["rush"] - 8)
    m.add(rumble(rng, n, 27, 85, 99, 0.3) * grow, -3)
    # the hinge at the bottom is ground to powder
    grind = grow * wander(rng, n, 11, 0.6)
    m.add(crunch(rng, n, 5200 * grind, 100, 3600, weight=0.75) * grow ** 0.3, -4)
    m.add(crunch(rng, n, 420 * grind, 55, 520, weight=0.5) * grow ** 0.3, -4)
    # beams, one after another, higher and closer together
    starts = (1 - (1 - (np.arange(p["creaks"]) + rng.uniform(0, 0.7, p["creaks"])) / p["creaks"]) ** 1.5) * (long - 0.5)
    for at in starts:
        near = at / long
        length = min(rng.uniform(0.7, 1.3) * (1.25 - 0.5 * near), n / SR - at)
        lo = rng.uniform(65, 200)
        m.add(creak(rng, n, at, length, rng.uniform(8, 20), rng.uniform(45, 110), lo, lo * rng.uniform(9, 14), q=8, jitter=0.22, bend=0.15), -20 + 15 * near)
    # storeys that shear, walls that snap
    for at in np.sort(1 - rng.uniform(0, 1, p["cracks"]) ** 1.7) * (long - 0.05):
        near = at / long
        m.x += late(n, at, breaks(rng, int(0.3 * SR), 0.0003, rng.uniform(0.01, 0.06), rng.integers(3, 14), 2, 150, 2600)
                    * 10 ** ((-34 + 22 * near + 4 * rng.standard_normal()) / 20))
    for at in np.array([0.3, 0.5, 0.63, 0.74, 0.83, 0.9]) * long * rng.uniform(0.95, 1.05, 6):
        m.add(late(n, at, slab(rng, 0.8)), -21 + 17 * at / long)
    m.add(snaps(rng, n, rng.uniform(0.35, 0.97, 9) * long, rng.uniform(0.3, 1, 9)) * grow, -8)
    m.add(glass(rng, n, np.sort(rng.uniform(0.45, 0.95, 7)) * long, 0, 0, 0) * grow, -12)
    m.add(falling(rng, n, 120, 0.5 * long, 0.9, 200, 3500), -15)
    return street(rng, m.x, 0.25, far=0.6, taps=10, tail=0.9)


def collapse(rng, n, v, size):
    """The building meets the street: the blow, storey after storey giving way, the long roar of the rubble, settling, dust."""
    p = dict(Small=dict(f0=88, f1=32, decay=0.2, floors=5, gap=0.27, hold=0.9, tail=1.0),
             Medium=dict(f0=78, f1=29, decay=0.27, floors=8, gap=0.31, hold=1.7, tail=1.4),
             Large=dict(f0=68, f1=26, decay=0.34, floors=12, gap=0.33, hold=2.9, tail=1.9))[size]
    steel, panes, masonry = (-13, 5, 0) if v == 0 else (-9, 11, -2)      # brick and stone first, steel and glass second
    big = dict(Small=0, Medium=1, Large=2)[size]
    t, m = seconds(n), Mix(n)
    long = n / SR
    # the blow
    m.add(thump(rng, n, p["f0"] * 1.25, p["f1"], 0.09, p["decay"], attack=0.005, drive=1.2, start=0.007), 1.5)
    m.add(thump(rng, n, p["f0"] * 0.9, p["f1"] * 0.95, 0.14, p["decay"] * 1.3, attack=0.012, drive=1.2, start=0.12 + 0.05 * big), -2)
    m.add(body(rng, n, 62, 700, 0.2 + 0.05 * big, 0.05, attack=0.0008), -5)
    m.add(body(rng, n, 90, 2000, 0.024, 0.013, attack=0.0005), 4)
    m.add(stones(rng, n, [0.0005, 0.007, 0.018, 0.035, 0.062, 0.09], [1, 0.9, 0.8, 0.7, 0.6, 0.4], rng.uniform(130, 620, 6), 0.8), -1)
    m.add(breaks(rng, n, 0.0005, 0.22, 90, 6, 180, 2700), 0)
    # storey after storey: at first nearly regular, then ever more broken up, and one late heavy one
    at, breaking = 0.0, np.exp(-t / 0.1)
    for k in range(p["floors"]):
        at += p["gap"] * np.exp(0.3 * rng.standard_normal()) * (1 + 0.5 * (k / p["floors"]) ** 2)
        level = -0.5 - 7 * (k / p["floors"]) ** 1.3 - rng.exponential(1.4) + (3.0 if k == p["floors"] - 2 else 0)
        m.add(late(n, at, slab(rng, rng.uniform(0.7, 1.1))), level + 1)
        breaking = breaking + 10 ** (level / 20) * 1.3 * hit_env(t, 0.012, rng.uniform(0.09, 0.2), at)
    span = at
    # the roar: tonnes of broken floors sliding and rolling over each other; it swells, holds and runs out
    slide = np.where(t < p["hold"], np.clip(t / 0.25, 0, 1) ** 0.7, np.exp(-(t - p["hold"]) / (0.42 * p["hold"] + 0.2)))
    roar = np.maximum(slide * 0.4 * wander(rng, n, 7, 0.5), 0.6 * np.minimum(breaking, 1.6) * wander(rng, n, 30, 0.6)).clip(0, 1.6)
    m.add(crunch(rng, n, 6500 * roar, 105, 4400, weight=0.78), -6.5 + masonry)
    m.add(crunch(rng, n, 520 * roar, 55, 620, weight=0.45, spread=0.9), -6.5)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 42, 350 + 1300 * np.exp(-s / p["hold"]), 1.3) * (90 / np.maximum(f, 45)) ** 0.65)
          * slide * wander(rng, n, 13, 0.5), -12)
    m.add(rumble(rng, n, 26, 82, p["hold"] * 1.1, 0.06), -9)
    # steel frame tearing, glass bursting out of the front
    for _ in range(3 + 2 * big):
        a, lo = rng.uniform(0.1, span), rng.uniform(80, 230)
        m.add(creak(rng, n, a, rng.uniform(0.5, 1.2), rng.uniform(12, 25), rng.uniform(50, 120), lo, lo * 11, q=9, bend=0.15), steel - rng.exponential(3))
    m.add(snaps(rng, n, rng.uniform(0.05, 1, 4 + 3 * big) * span, rng.uniform(0.3, 1, 4 + 3 * big)), steel + 1)
    m.add(glass(rng, n, np.sort(rng.exponential(0.3 + 0.2 * big, panes)), 260, 0.5, 1.4 + big), -13 if v == 0 else -9)
    # what still comes down, rolls, and lies still
    m.add(falling(rng, n, 16 + 12 * big, 0.55 * span, 0.32 * long * 0.6, 55, 300, weight=0.45, ring=0.8, bounce=0.35), -6.5)
    m.add(falling(rng, n, 160 + 130 * big, 0.5 * span, 0.28 * long * 0.7, 180, 3200), -9 + masonry)
    m.add(falling(rng, n, 70 + 45 * big, 0.45 * long, 0.18 * long, 300, 3800), -14.5)
    m.add(crunch(rng, n, 2300 * hit_env(t, 0.3, 0.36 * long, 0.2) * wander(rng, n, 6, 0.6), 420, 5200, weight=0.55), -13.5)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 450, 4200 * np.exp(-s / long) + 300, 1.3)) * hit_env(t, 0.5, 0.4 * long, 0.1) * wander(rng, n, 3, 0.2), -21)
    return street(rng, m.x, 0.28, near=0.06, far=0.75, taps=13, tail=p["tail"])


def wall_light(rng, n, v):
    """A fist through a facade: the slap, bricks breaking, a few of them and a window coming down."""
    p = [dict(f0=108, hi=1700, brick=0, panes=(0.03, 0.09), glass=-11, late=0.3), dict(f0=94, hi=1200, brick=1.5, panes=(0.05,), glass=-17, late=0.36),
         dict(f0=122, hi=2300, brick=-1, panes=(0.015, 0.05, 0.12), glass=-7, late=0.26)][v]
    t, m = seconds(n), Mix(n)
    m.add(thump(rng, n, p["f0"], 38, 0.045, 0.11, attack=0.003, drive=1.1, start=0.005), 0)
    m.add(body(rng, n, 70, 480, 0.1, 0.035, attack=0.001), -6)
    m.add(body(rng, n, 110, p["hi"], 0.022, 0.012, attack=0.0005), 2)
    m.add(stones(rng, n, [0.0005, 0.006, 0.015, 0.031, 0.05], [1, 0.8, 0.8, 0.6, 0.45], rng.uniform(170, 700, 5), 0.8), -1)
    m.add(breaks(rng, n, 0.0005, 0.17, 90, 6, 230, p["hi"] * 1.6), p["brick"])
    m.add(crunch(rng, n, 5500 * (np.exp(-t / 0.08) + 0.3 * hit_env(t, 0.03, 0.14, 0.12)) * wander(rng, n, 38, 0.7), 150, 4200), -8)
    m.add(glass(rng, n, p["panes"], 170, 0.35, 0.6), p["glass"])
    m.add(falling(rng, n, 46, p["late"] * 0.6, p["late"], 240, 2600, ring=1.1), -9 + p["brick"])       # whole bricks
    m.add(falling(rng, n, 7, p["late"] * 0.7, p["late"], 85, 260, weight=0.4, ring=0.8), -10)
    m.add(crunch(rng, n, 1500 * hit_env(t, 0.06, 0.27, 0.03), 600, 5000, weight=0.5), -19)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 450, 2600 * np.exp(-s) + 300, 1.4)) * hit_env(t, 0.06, 0.3, 0.02), -27)
    m.add(rumble(rng, n, 28, 85, 0.28, 0.02), -11)
    return street(rng, m.x, 0.25, tail=0.4)


def wall_heavy(rng, n, v):
    """A shoulder through a facade: the wall caves in, a floor behind it lets go, and the front pours into the street."""
    p = [dict(f0=84, floors=((0.2, -4), (0.52, -7)), glass=-10, steel=-10, pour=0.55), dict(f0=74, floors=((0.31, -3), (0.5, -9), (0.9, -8)), glass=-14, steel=-7, pour=0.7),
         dict(f0=94, floors=((0.14, -5), (0.38, -5), (0.71, -10)), glass=-7, steel=-12, pour=0.45)][v]
    t, m = seconds(n), Mix(n)
    m.add(thump(rng, n, p["f0"] * 1.25, 31, 0.07, 0.18, attack=0.004, drive=1.1, start=0.006), 1)
    m.add(body(rng, n, 65, 600, 0.17, 0.045, attack=0.0008), -5)
    m.add(body(rng, n, 95, 2000, 0.024, 0.013, attack=0.0005), 4)
    m.add(stones(rng, n, [0.0005, 0.008, 0.02, 0.04, 0.066], [1, 0.9, 0.8, 0.6, 0.5], rng.uniform(140, 620, 5), 0.8), -1)
    m.add(breaks(rng, n, 0.0005, 0.26, 110, 8, 190, 2900), 1)
    breaking = np.exp(-t / 0.11)
    for at, level in p["floors"]:
        m.add(late(n, at, slab(rng, rng.uniform(0.5, 0.85))), level)
        breaking = breaking + 10 ** (level / 20) * hit_env(t, 0.01, 0.13, at)
    pour = hit_env(t, 0.12, p["pour"], 0.1)
    m.add(crunch(rng, n, 6000 * np.maximum(breaking, 0.5 * pour) * wander(rng, n, 26, 0.7), 120, 4300, weight=0.78), -7)
    m.add(crunch(rng, n, 420 * np.maximum(breaking, 0.6 * pour), 60, 620, weight=0.45), -7)
    m.add(falling(rng, n, 105, 0.25, p["pour"] * 0.8, 200, 2800, ring=1.1), -7)
    m.add(falling(rng, n, 17, 0.3, p["pour"] * 0.8, 60, 280, weight=0.45, ring=0.8, bounce=0.35), -6)
    m.add(glass(rng, n, np.sort(rng.exponential(0.12, 6)), 260, 0.55, 1.3), p["glass"])
    for a in (0.12, 0.6):
        lo = rng.uniform(100, 220)
        m.add(creak(rng, n, a, rng.uniform(0.5, 0.9), 16, rng.uniform(55, 95), lo, lo * 11, q=9), p["steel"])
    m.add(snaps(rng, n, rng.uniform(0.04, 0.7, 4), rng.uniform(0.4, 1, 4)), p["steel"] + 1)
    m.add(crunch(rng, n, 1800 * hit_env(t, 0.15, 0.6, 0.05) * wander(rng, n, 8, 0.5), 480, 5000, weight=0.55), -17)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 400, 2500 * np.exp(-s / 2), 1.4)) * hit_env(t, 0.15, 0.6, 0.05), -25)
    m.add(rumble(rng, n, 27, 82, 0.6, 0.03), -8)
    return street(rng, m.x, 0.26, far=0.5, taps=10, tail=0.75)


def windows(rng, n, v):
    """A row of windows bursts, and a second later the street is raining glass."""
    p = [dict(panes=9, over=0.16, rain=520, at=0.55, frame=-9), dict(panes=14, over=0.28, rain=700, at=0.75, frame=-7), dict(panes=7, over=0.15, rain=420, at=0.45, frame=-11)][v]
    long = n / SR
    m = Mix(n)
    times = np.sort(np.append(0.0005, rng.exponential(p["over"], p["panes"] - 1).clip(0, 0.6 * long)))
    m.add(glass(rng, n, times, p["rain"], p["at"], long - p["at"] - 0.2), 0)
    for at in times[::2]:               # the frames are hit as well
        m.add(late(n, at, body(rng, int(0.4 * SR), 85, 800, 0.05, 0.02, attack=0.001)), p["frame"] - rng.uniform(0, 5))
    m.add(thump(rng, n, 105, 48, 0.04, 0.07, attack=0.003, drive=1, start=0.004), -7)
    m.add(breaks(rng, n, 0.0005, 0.12, 40, 4, 500, 4200), -5)
    m.add(falling(rng, n, 24, p["at"], 0.35, 700, 3800, ring=1.5), -13)      # pieces of frame
    return street(rng, m.x, 0.22, near=0.04, far=0.3, tail=0.5, dull=4200)


def debris(rng, n, v):
    """A handful of blocks and a bucket of gravel reach the street."""
    p = [dict(big=(0.002, 0.21, 0.55, 0.8), low=-3, bricks=36, gravel=-13, metal=-24), dict(big=(0.002, 0.34, 0.47), low=-1, bricks=22, gravel=-15, metal=-14),
         dict(big=(0.002, 0.09, 0.17, 0.38, 0.62, 0.98), low=-6, bricks=60, gravel=-9, metal=-26)][v]
    t, m = seconds(n), Mix(n)
    for k, at in enumerate(p["big"]):
        m.add(late(n, at, slab(rng, rng.uniform(0.3, 0.6))), p["low"] - 1.2 * k - rng.uniform(0, 3) * (k > 0))
    m.add(falling(rng, n, len(p["big"]) * 3, 0.0, 0.4, 90, 420, weight=0.4, ring=0.9), -4)
    m.add(falling(rng, n, p["bricks"], 0.0, 0.42, 260, 2600, ring=1.15), -4)
    m.add(crunch(rng, n, 1500 * hit_env(t, 0.03, 0.4) * wander(rng, n, 13, 0.9), 480, 5000, weight=0.55), p["gravel"])
    m.add(snaps(rng, n, np.array([0.3, 0.41, 0.62]), [1, 0.4, 0.5], 330, 800), p["metal"])            # a length of pipe
    m.add(painted_noise(rng, n, lambda s, f: band(f, 500, 2600, 1.4)) * hit_env(t, 0.1, 0.4), -29)
    m.add(rumble(rng, n, 30, 90, 0.35, 0.01), -14)
    return street(rng, m.x, 0.25, tail=0.45)


def splash(rng, n, v):
    """A leg like a tower goes into the harbour: the surface claps, a crown of water climbs, and then all of it comes down again."""
    p = [dict(f0=62, crown=0.34, back=0.62, long=0.42, low=0), dict(f0=54, crown=0.42, back=0.78, long=0.5, low=2), dict(f0=72, crown=0.28, back=0.5, long=0.36, low=-3)][v]
    t, m = seconds(n), Mix(n)
    # the clap and the hollow behind it
    m.add(thump(rng, n, p["f0"], 30, 0.06, 0.16, attack=0.006, drive=1.05, start=0.004), p["low"])
    m.add(painted_noise(rng, n, lambda s, f: band(f, 160, 2600 * np.exp(-s / 0.25) + 500, 1.2)) * hit_env(t, 0.005, 0.1), 2)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 70, 420, 1.3)) * hit_env(t, 0.03, 0.26), 1)
    # the crown: spray, brighter on its way up
    climbs = hit_env(t, p["crown"] * 0.6, p["crown"], 0.02)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 500 + 900 * min(s / p["crown"], 1), 5200, 1.3)) * climbs * wander(rng, n, 24, 0.35), -7)
    # what comes down: sheets of water, and drops by the thousand
    falls = hit_env(t, 0.16, p["long"], p["back"] - 0.16)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 260, 3000 * np.exp(-max(s - p["back"], 0) / 1.2), 1.2)) * falls * wander(rng, n, 17, 0.6), 0)
    drops = np.sort(p["back"] - 0.12 + rng.gamma(1.6, p["long"] * 0.5, 1500))
    m.add(bubbles(rng, n, drops, np.exp(0.7 * rng.standard_normal(1500)), 700 * 5 ** rng.uniform(0, 1, 1500)), -9)
    big = np.sort(np.append(rng.uniform(0.05, 0.4, 14), p["back"] + rng.exponential(p["long"] * 0.8, 40)))
    m.add(bubbles(rng, n, big, np.exp(0.5 * rng.standard_normal(54)), 110 * 5 ** rng.uniform(0, 1, 54)), -5)
    m.add(rumble(rng, n, 30, 90, 0.4, 0.02), -9)
    return street(rng, m.x, 0.2, tail=0.5)


def car(rng, n, v):
    """Two tonnes of sheet metal go flat under a foot: buckling, glass, a tyre, the springs."""
    p = [dict(f0=100, panel=(130, 1300), folds=70, over=0.13, glass=-9, tyre=0.09), dict(f0=86, panel=(100, 950), folds=100, over=0.2, glass=-12, tyre=0.16),
         dict(f0=118, panel=(170, 1700), folds=50, over=0.09, glass=-7, tyre=0.05)][v]
    t, m = seconds(n), Mix(n)
    m.add(thump(rng, n, p["f0"], 40, 0.035, 0.08, attack=0.003, drive=1.1, start=0.005), 0)
    m.add(body(rng, n, 80, 1400, 0.03, 0.012, attack=0.0005), 1)
    # sheet metal does not bend, it jumps from fold to fold: few big bangs, many small ones, each panel with its own modes
    metal = np.zeros(n)
    for k in range(5):
        lo, hi = p["panel"][0] * rng.uniform(0.8, 1.6), p["panel"][1] * rng.uniform(0.8, 1.8)
        sheet = lo * (hi / lo) ** np.sort(rng.uniform(0, 1, 26))
        times = np.append(0.0005 + 0.012 * k, 0.012 * k + rng.exponential(p["over"], p["folds"] // 5))
        size = np.append(2.2, np.minimum(0.25 + rng.pareto(1.6, len(times) - 1), 3)) * np.exp(-times / (1.6 * p["over"]))
        metal += modes(rng, n, times, size, sheet, rng.uniform(6, 26, 26), 0.22, 0.05)
    m.add(np.tanh(1.2 * metal / loudest(metal)), 0)
    times = np.append(0.0008, rng.exponential(p["over"], 260))
    m.add(shards(rng, n, times, np.exp(0.8 * rng.standard_normal(261)) * np.exp(-times / 0.2), 1100 * 3 ** rng.uniform(0, 1, 261)), -13)   # paint, trim
    m.add(crunch(rng, n, 5000 * np.exp(-t / p["over"]) * wander(rng, n, 60, 0.8), 260, 4500, weight=0.6, ring=1.6), -8)
    m.add(glass(rng, n, [0.018, 0.018 + p["over"] * 0.6], 260, 0.2, n / SR - 0.35), p["glass"])
    m.add(late(n, p["tyre"], body(rng, int(0.3 * SR), 130, 2200, 0.035, 0.012, attack=0.0004)), -5)
    m.add(creak(rng, n, 0.08, n / SR - 0.2, 25, 90, 260, 2600, q=14), -10)
    m.add(rumble(rng, n, 32, 95, 0.12, 0.01), -12)
    return street(rng, m.x, 0.18, near=0.035, far=0.18, taps=6, tail=0.22)


def rebuild(rng, n, v):
    """Rubble crawls together from all sides, faster and faster, and locks into one stone."""
    t, m = seconds(n), Mix(n)
    lock = 1.08
    pull = np.clip(t / lock, 0, 1) ** 1.6 * np.where(t < lock, 1, np.exp(-(t - lock) / 0.03))
    gate = chatter(rng, n, np.clip(pull, 0, 1), 9, 34)
    m.add(friction(rng, n, 0.12 * (t < lock) + 0.88 * pull, 2200, 95, 2800, ring=0.9, spread=0.8) * (0.4 + 0.6 * gate), -1)
    m.add(friction(rng, n, 0.1 * (t < lock) + 0.9 * pull, 260, 50, 420, ring=0.9, weight=0.4), -3)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 55, 220 + 900 * min(s / lock, 1) ** 2, 1.5) * (110 / np.maximum(f, 55)) ** 0.5) * (0.06 + pull) * gate, -10)
    m.add(rumble(rng, n, 27, 80, 9, 0.1) * (0.12 + 0.88 * pull), -4)
    # pieces click home, ever faster: gravel first, blocks last
    times = lock * (1 - rng.uniform(0, 1, 240) ** 2.2)
    u = rng.uniform(0, 1, 240)
    m.add(stones(rng, n, times, (0.15 + (times / lock) ** 2) * 6 ** (-0.5 * u), 170 * 14 ** u, 0.9), -1)
    # and it is stone: a hard close, then a low hum inside the block
    m.add(thump(rng, n, 96, 33, 0.06, 0.16, attack=0.004, drive=1.1, start=lock + 0.004), 0)
    m.add(late(n, lock, body(rng, int(0.5 * SR), 80, 1500, 0.045, 0.014, attack=0.0006)), 1)
    m.add(stones(rng, n, lock + np.array([0, 0.006, 0.014, 0.027]), [1, 0.8, 0.6, 0.4], rng.uniform(140, 480, 4), 1.0), 0)
    m.add(late(n, lock, frame(rng, 70, 520, 14, 10, 0.5)), -7)
    m.add(falling(rng, n, 14, lock + 0.05, 0.1, 700, 4000), -22)
    return street(rng, m.x, 0.22, tail=0.35)


# ---------------------------------------------------------------- the two monsters

def golem_roar(rng, n, v):
    """Air forced through a mountain. There is no throat in it: rocks chatter in the draught at forty blows a second."""
    p = [dict(pitch=((0, 27), (0.35, 40), (0.95, 45), (1.6, 36), (2.5, 24)), open=(0.55, 1.35), wide=1.0, grit=-3),
         dict(pitch=((0, 36), (0.2, 50), (0.6, 42), (1.1, 53), (1.7, 34), (2.5, 22)), open=(0.3, 1.25), wide=1.2, grit=-1)][v]
    t, m = seconds(n), Mix(n)
    a, b = p["open"]
    env = curve(t, (0, 0), (0.12, 0.35), (a, 1), (b, 0.95), (1.85, 0.3), (2.3, 0)) * wander(rng, n, 8, 0.16)
    pitch = curve(t, *p["pitch"]) * wander(rng, n, 7, 0.07)
    rough = curve(t, (0, 0.3), (a, 0.07), (b, 0.09), (2.4, 0.4))
    pulses, breath = voice(rng, n, pitch, rough, np.full(n, 0.35), curve(t, (0, 0.2), (0.5 * (a + b), 0.55), (2.4, 0.3)))
    other, breath2 = voice(rng, n, pitch * 1.47, rough * 1.3, np.full(n, 0.4), np.full(n, 0.4))       # a second cavity, out of step
    w = p["wide"]
    shape = mouth([((0, a, b, 2.4), (70, 105 * w, 98 * w, 62), 1.0, 0.45), ((0, a, b, 2.4), (170, 350 * w, 300 * w, 160), 1.25, 0.33),
                   ((0, a, b, 2.4), (400, 820 * w, 700 * w, 380), 1.2, 0.3), ((0, a, b, 2.4), (900, 1700 * w, 1400, 900), 0.95, 0.35)], 0.06, 3800)
    lungs = shaped(np.tanh(1.6 * pulses) + 0.6 * np.tanh(1.5 * other), shape)
    m.add(np.tanh(2.2 * lungs / loudest(lungs) * 0.35) * env, 0.5)
    # every pulse throws stones: this is what makes it rock and not a machine
    throw = env * (0.12 + np.minimum(breath + 0.5 * breath2, 2) ** 1.5)
    rocks = crunch(rng, n, 5200 * throw / throw.max(), 90, 4200, weight=0.6, ring=0.9, spread=0.85)
    m.add(shaped(rocks, mouth([((0, a, b, 2.4), (200, 420 * w, 360 * w, 180), 1, 0.7), ((0, a, b, 2.4), (700, 1500 * w, 1200, 700), 0.7, 0.6)], 0.25)) * env ** 0.4, p["grit"] + 0.5)
    gust = painted_noise(rng, n, lambda s, f: band(f, 90, 2400, 1.3) * (200 / np.maximum(f, 90)) ** 0.6, 1024) * np.minimum(breath, 2)
    m.add(shaped(gust, shape) * env, -6)
    m.add(friction(rng, n, env.clip(0, 1) * 0.9, 1100, 80, 1500, ring=1.0, spread=0.6), -7)
    # under the street
    m.add(painted_noise(rng, n, lambda s, f: band(f, 27, 62, 3), 8192) * env * (0.5 + 0.5 * np.minimum(breath, 1.5)), -5)
    m.add(late(n, a * 0.8, frame(rng, 45, 300, 12, 6, 0.6)) * env, -9)
    m.add(falling(rng, n, 40, b, 0.4, 300, 3500), -19)
    m.add(crunch(rng, n, 1300 * hit_env(t, 0.5, 0.5, 0.3), 500, 4500, weight=0.5), -20)
    x = filt(m.x, ("peak", 850, 0.45, 7))          # the rattle has to carry, also over small speakers
    return street(rng, x, 0.32, near=0.07, far=0.7, taps=12, tail=1.1)


def fenrir_roar(rng, n, v):
    """Lips back, a snarl deep in the chest, and then the head goes up and the snarl tears open into a howl."""
    p = [dict(turn=0.72, top=1.12, end=1.72, high=292, snarl=58, rasp=0.22), dict(turn=0.55, top=0.9, end=1.65, high=246, snarl=49, rasp=0.32)][v]
    t, m = seconds(n), Mix(n)
    turn, top, end, high = p["turn"], p["top"], p["end"], p["high"]
    snarl = curve(t, (0, 0), (0.09, 0.55), (0.3, 0.5), (turn - 0.08, 1), (turn + 0.16, 0.55), (top + 0.15, 0.22), (end, 0.18), (end + 0.3, 0)) * wander(rng, n, 14, 0.2)
    howl = curve(t, (turn - 0.14, 0), (turn + 0.12, 0.8), (top, 1), (end - 0.25, 0.8), (end + 0.28, 0)) * wander(rng, n, 9, 0.12)
    # the growl: slow, wildly uneven pulses, sawn into bursts
    slow = curve(t, (0, p["snarl"] * 0.8), (turn, p["snarl"] * 1.45), (end, p["snarl"])) * wander(rng, n, 10, 0.08)
    low, gate = voice(rng, n, slow, np.full(n, 0.17), np.full(n, 0.45), np.full(n, 0.4))
    teeth = mouth([((0, turn, end), (240, 420, 300), 1, 0.35), ((0, turn, end), (720, 1050, 700), 0.8, 0.28), ((0, turn, end), (1500, 2100, 1500), 0.6, 0.25),
                   ((0, turn, end), (2700, 3300, 2600), 0.4, 0.22), ((0, 9), (78, 78), 0.8, 0.5)], 0.05, 5200)
    spit = painted_noise(rng, n, lambda s, f: band(f, 250, 4500, 1.4) * (500 / np.maximum(f, 250)) ** 0.4, 1024) * np.minimum(gate, 2.2)
    growl = shaped(np.tanh(1.8 * low) + 0.5 * spit / loudest(spit), teeth)
    m.add(np.tanh(0.9 * growl / loudest(growl)) * snarl, 0)
    # the howl: the same throat under full pressure. The pitch never rests, breaks at both ends and drags a lower half with it
    pitch = curve(t, (0, high * 0.38), (turn - 0.1, high * 0.36), (turn + 0.13, high * 0.72), (top, high), (top + 0.25, high * 0.95), (end - 0.1, high * 0.74), (end + 0.3, high * 0.4))
    pitch = pitch * wander(rng, n, 11, 0.022) * wander(rng, n, 4, 0.03)
    rough = curve(t, (turn - 0.15, 0.17), (turn + 0.1, 0.05), (top, 0.011), (end - 0.3, 0.014), (end + 0.2, 0.13))
    split = curve(t, (turn, 0.65), (top, p["rasp"] * 0.7), (end - 0.2, p["rasp"]), (end + 0.2, 0.7))
    main, open_ = voice(rng, n, pitch, rough, rough * 2.5 + 0.08, split)
    twin, open2 = voice(rng, n, pitch * curve(t, (0, 0.74), (top, 0.755), (end, 0.7)) * wander(rng, n, 8, 0.03), rough * 1.6, np.full(n, 0.25), np.full(n, 0.35))
    throat = mouth([((turn, top, end + 0.2), (560, 430, 290), 1, 0.38), ((turn, top, end + 0.2), (1250, 860, 620), 0.65, 0.26), ((turn, top, end), (2300, 1900, 1500), 0.5, 0.25),
                    ((0, 9), (3100, 2900), 0.3, 0.25), ((0, 9), (110, 110), 0.55, 0.4)], 0.03, 4200)
    wind = painted_noise(rng, n, lambda s, f: band(f, 300, 3800, 1.3), 1024) * (0.25 + np.minimum(open_ + 0.5 * open2, 2))
    call = shaped(main + 0.3 * twin + 0.4 * wind / loudest(wind) * loudest(main), throat)
    shake = 1 + 0.35 * curve(t, (turn, 1), (top, 0.3), (end - 0.2, 0.4), (end + 0.2, 1)) * (np.minimum(gate, 2) - 0.7)       # the growl goes on underneath
    m.add(np.tanh(1.1 * call / loudest(call)) * howl * shake, 0.5)
    m.add(shaped(spit * howl, throat), -12)
    # a chest as big as a house
    chest = painted_noise(rng, n, lambda s, f: band(f, 34, 95, 2.5), 4096) * (0.35 + np.minimum(gate, 1.6))
    m.add(chest * np.maximum(snarl, 0.55 * howl), -3)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 300, 2600, 1.6), 1024) * curve(t, (end - 0.1, 0), (end + 0.12, 1), (end + 0.42, 0)), -17)       # the breath after it
    return street(rng, m.x, 0.38, near=0.08, far=0.8, taps=13, tail=1.3, dull=2200)


# ---------------------------------------------------------------- the clock and the menu

def bell(rng, n, v):
    """One toll of a great bronze bell, heard in the street below: the clapper, the hum note, and the slow beating of the rim."""
    t, m = seconds(n), Mix(n)
    strike = 104.0
    x = np.zeros(n)
    for ratio, size, long in ((0.5, 0.9, 6), (1, 1, 4), (1.19, 0.9, 3.2), (1.5, 0.4, 2), (2.0, 0.95, 2.2), (2.51, 0.3, 1.2), (2.66, 0.35, 1.1), (3.01, 0.4, 0.9),
                              (4.1, 0.35, 0.6), (5.3, 0.25, 0.4), (6.6, 0.2, 0.3), (8.1, 0.14, 0.2), (9.9, 0.1, 0.15)):
        f = strike * ratio * rng.uniform(0.996, 1.004)
        for side, part in ((1 - rng.uniform(0.0008, 0.003), 0.6), (1 + rng.uniform(0.0008, 0.003), 0.4)):       # no cast bell is round
            x += size * part * np.sin(2 * np.pi * f * side * t + rng.uniform(0, 6)) * np.exp(-t / long) * (1 - np.exp(-t * f * 1.2))
    m.add(x, 0)
    m.add(body(rng, n, 160, 2600, 0.03, 0.01, attack=0.0005), -4)
    m.add(modes(rng, n, [0.0005], [1], strike * np.sort(rng.uniform(4, 34, 40)), rng.uniform(30, 90, 40), 0.35), -8)
    m.add(thump(rng, n, 80, 50, 0.05, 0.1, attack=0.004, drive=1, start=0.003), -5)
    return street(rng, m.x, 0.3, near=0.09, far=0.8, taps=9, tail=1.6, dull=1800)


def tick(rng, n, v):
    """A small stone set down on a slab."""
    m = Mix(n)
    m.add(stones(rng, n, [0.0005, 0.0062], [1, 0.35], [900, 1500], 0.8), 0)
    m.add(body(rng, n, 260, 2600, 0.008, 0.004, attack=0.0003), -3)
    m.add(thump(rng, n, 190, 120, 0.01, 0.014, attack=0.001, drive=0.8), -9)
    return m.x


def confirm(rng, n, v):
    """A heavy stone latch falls shut: a scrape, the knock, the weight behind it."""
    t, m = seconds(n), Mix(n)
    m.add(friction(rng, n, swell(t, 0, 0.05, 0.09), 1800, 500, 3200, ring=0.7), -9)
    m.add(late(n, 0.075, body(rng, int(0.3 * SR), 130, 1500, 0.03, 0.012, attack=0.0005)), 0)
    m.add(stones(rng, n, [0.075, 0.083, 0.112], [1, 0.5, 0.35], [330, 720, 480], 1.0), 0)
    m.add(thump(rng, n, 120, 58, 0.03, 0.055, attack=0.003, drive=1, start=0.077), -1)
    m.add(late(n, 0.075, frame(rng, 420, 2600, 22, 24, 0.3)), -11)
    return street(rng, m.x, 0.22, near=0.03, far=0.1, taps=5, tail=0.12)


# ---------------------------------------------------------------- loops: everything on a circle of n samples

FRAME = 3840        # 80 ms; a quarter of it, 20 ms, goes evenly into every whole number of seconds


def ring_drift(rng, n, slowest, fastest, depth):
    """A random positive curve around 1 without beginning or end, made of waves that fit `slowest` to `fastest` times into the loop."""
    waves = np.zeros(n // 2 + 1, complex)
    k = np.arange(slowest, fastest + 1)
    waves[k] = (rng.standard_normal(len(k)) + 1j * rng.standard_normal(len(k))) / np.sqrt(k)
    x = np.fft.irfft(waves, n)
    return np.exp(depth * x / x.std())


def ring_filt(x, *sections):
    X = np.fft.rfft(x)
    for kind, freq, *rest in sections:
        X = X * biquad_response(kind, freq, rest[0] if rest else 0.7071, rest[1] if len(rest) > 1 else 0.0, x.shape[-1])
    return np.fft.irfft(X, x.shape[-1])


def ring_noise(rng, n, gain):
    """painted_noise() on a circle; gain(i, f) gets the sample number."""
    hop = FRAME // 4
    assert n % hop == 0
    window = np.sin(np.pi * (np.arange(FRAME) + 0.5) / FRAME)
    noise = rng.standard_normal(n)
    noise = np.concatenate([noise, noise[:FRAME]])
    out, f = np.zeros(n + FRAME), np.fft.rfftfreq(FRAME, 1 / SR)
    for a in range(0, n, hop):
        out[a:a + FRAME] += np.fft.irfft(np.fft.rfft(noise[a:a + FRAME] * window) * gain((a + FRAME // 2) % n, f), FRAME) * window / 2
    out[:FRAME] += out[n:]
    return out[:n]


def ring_stereo(rng, n, gain, common=0.5):
    """The same weather in both ears, but not the same air."""
    both = ring_noise(rng, n, gain) * common ** 0.5
    return np.stack([both + (1 - common) ** 0.5 * ring_noise(rng, n, gain) for _ in range(2)])


def ring_add(out, x, at, pan=0.0, gain=1.0):
    """Adds a mono sound to a stereo circle. pan is -1 (left) to 1 (right); the far ear gets it a little later."""
    n = out.shape[1]
    for side, k in ((-1, 0), (1, 1)):
        a = int(at * SR + max(0, -side * pan) * 24) % n
        level = gain * np.cos(np.pi / 4 * (1 - side * pan))
        for b in range(0, len(x), n):
            part = x[b:b + n]
            first = min(len(part), n - a)
            out[k, a:a + first] += level * part[:first]
            out[k, :len(part) - first] += level * part[first:]


def ring_hall(rng, x, long, lo=90, hi=4000, short=0.35, near=0.02):
    """A huge space around a stereo loop; `long` is the decay time (1/e) of the lows, `short` times that at the top."""
    n = x.shape[1]
    out = np.zeros_like(x)
    for k in range(2):
        ir = body(rng, min(n, int(long * 6 * SR)), lo, hi, long, long * short, attack=near, order=1.2)
        ir /= np.sqrt((ir ** 2).sum())
        out[k] = np.fft.irfft(np.fft.rfft(x[k]) * np.fft.rfft(ir, n), n)
    return out


class Ring:
    def __init__(self, n):
        self.x = np.zeros((2, n))

    def add(self, layer, level):
        power = np.sqrt((np.atleast_2d(layer) ** 2).mean(axis=0))
        self.x += layer / loudest(power, 0.4) * 10 ** (level / 20)


def ring_loudness(x):
    """Integrated loudness of a stereo loop in LUFS (ungated)."""
    return -0.691 + 10 * np.log10(sum((k_weighted(np.concatenate([c, c[:SR]])) ** 2)[SR:].mean() for c in x) + 1e-15)


def ring_master(x, target, high=25):
    """No DC, the wanted loudness, peaks under the ceiling, and still a circle."""
    x = ring_filt(x, ("high", high), ("high", 18))
    pad = SR // 10
    want = target
    for _ in range(3):          # the limiter takes a little loudness away; give it back
        y = x * 10 ** ((want - ring_loudness(x)) / 20)
        wrapped = np.concatenate([y[:, -pad:], y, y[:, :pad]], axis=1)
        gain = np.minimum(*[limiter(c, CEILING) / np.where(c == 0, 1, c) for c in wrapped])       # one gain, or the picture would sway
        gain[(wrapped == 0).any(axis=0)] = 1
        done = (wrapped * gain)[:, pad:-pad]
        want += target - ring_loudness(done)
    done = done - done.mean(axis=1, keepdims=True)
    return done * min(1, 10 ** (-1.1 / 20) / max(true_peak(c) for c in done)), -db(gain.min())


def city_loop(rng, n):
    """The city holds its breath: traffic far away, wind between the towers, sirens somewhere, the harbour at its ropes."""
    r = Ring(n)
    f_pink = lambda f, p: (100 / np.maximum(f, 30)) ** p
    swayed = [ring_drift(rng, n, 1, 14, 0.18) for _ in range(5)]
    r.add(ring_stereo(rng, n, lambda i, f: band(f, 38, 420, 1.4) * f_pink(f, 0.9) * swayed[0][i], 0.35), 0)
    # cars that pass many streets away: their hiss swells and dies, always several at a time
    for _ in range(3):
        near = [ring_drift(rng, n, 3, 22, 0.45) for _ in range(2)]
        c = rng.uniform(420, 900)
        r.add(np.stack([ring_noise(rng, n, lambda i, f: band(f, c * 0.6, c * 1.8, 1.4) * f_pink(f, 0.5) * g[i]) for g in near]), -13)
    # wind: streets are pipes that never quite find their note
    for c, level in ((190, -8), (330, -11), (560, -16), (980, -22)):
        gust, tune = ring_drift(rng, n, 1, 9, 0.5), ring_drift(rng, n, 1, 12, 0.09)
        r.add(ring_stereo(rng, n, lambda i, f: np.exp(-0.5 * (np.log2(np.maximum(f, 5) / (c * tune[i])) / 0.24) ** 2) * gust[i], 0.45), level)
    r.add(ring_stereo(rng, n, lambda i, f: band(f, 700, 5200, 1.2) * f_pink(f, 0.4) * swayed[1][i], 0.15), -21)
    # sirens, kilometres away: only what is left after a hundred corners
    sirens = np.zeros((2, n))
    t = seconds(n)
    long = n / SR
    for pan, turns, lo, hi, peak in ((-0.6, 9, 460, 900, 0.18), (0.7, 13, 560, 1050, 0.55), (0.1, 7, 430, 800, 0.83)):
        wail = 0.5 + np.arcsin(0.97 * np.sin(2 * np.pi * (turns * t / long + rng.uniform()))) / np.pi       # it never rests on a note
        pitch = lo * (hi / lo) ** wail
        pitch *= np.round(pitch.mean() * long) / (pitch.mean() * long)          # a whole number of waves in the loop
        phase = 2 * np.pi * np.cumsum(pitch) / SR
        x = np.sin(phase) + 0.3 * np.sin(2 * phase) + 0.15 * np.sin(3 * phase)
        here = np.exp(1.1 * (np.cos(2 * np.pi * (t / long - peak)) - 1)) * ring_drift(rng, n, 4, 30, 0.35)
        ring_add(sirens, x * here, 0, pan)
    sirens = ring_filt(ring_hall(rng, sirens, 1.1, 200, 2200, 0.5, near=0.25), ("low", 1100), ("high", 350))
    r.add(sirens, -14)
    # hulls and ropes in the harbour: all through the loop, none of them stands out
    creaks = np.zeros((2, n))
    for k in range(19):
        lo = rng.uniform(75, 240)
        long_ = rng.uniform(0.8, 2.6)
        x = creak(rng, int((long_ + 0.1) * SR), 0, long_, rng.uniform(5, 11), rng.uniform(16, 45), lo, lo * 8, q=11)
        ring_add(creaks, x / loudest(x), (k + rng.uniform(0, 0.9)) * long / 19, rng.uniform(-0.9, 0.9), rng.uniform(0.45, 0.8))
    creaks = ring_filt(creaks, ("low", 900, 0.5), ("low", 1500))
    r.add(creaks + 0.9 * ring_hall(rng, creaks, 0.8, 90, 1600, near=0.08), -15)
    return r.x


def storm_loop(rng, n):
    """Wind that leans on the towers, and thunder that has been rolling behind the horizon for hours."""
    r = Ring(n)
    long = n / SR
    gust = ring_drift(rng, n, 1, 11, 0.42)
    sides = [gust * ring_drift(rng, n, 2, 26, 0.2) for _ in range(2)]
    pink = lambda f, p: (120 / np.maximum(f, 40)) ** p
    r.add(np.stack([ring_noise(rng, n, lambda i, f: band(f, 85, 170 + 480 * g[i], 1.5) * pink(f, 0.75) * g[i]) for g in sides]), 0)
    for c, level in ((240, -6), (410, -8), (730, -13), (1350, -19), (2300, -26)):         # corners, cables and railings, each answers a gust in its own way
        for k in range(2):
            tune = ring_drift(rng, n, 1, 16, 0.07) * (sides[k] / gust.mean()) ** 0.22
            own = sides[k] ** rng.uniform(1.4, 2.2) * ring_drift(rng, n, 4, 40, 0.25)
            x = np.zeros((2, n))
            x[k] = ring_noise(rng, n, lambda i, f: np.exp(-0.5 * (np.log2(np.maximum(f, 5) / (c * tune[i])) / 0.17) ** 2) * own[i])
            r.add(x, level - 1)
    r.add(np.stack([ring_noise(rng, n, lambda i, f: band(f, 900, 6500, 1.2) * pink(f, 0.35) * g[i] ** 1.8) for g in sides]), -19)
    # thunder: a chain of many far strokes along kilometres of cloud, dull and lumpy
    for at, size, pan, span in ((3.2, 4, -0.5, 6.5), (13.7, 0, 0.6, 8.0), (22.9, 2, 0.1, 6.0)):
        m = int((span + 5) * SR)
        x = np.zeros(m)
        t = seconds(m)
        lumps = np.zeros(m)
        for hit in np.sort(rng.beta(1.4, 2.2, 26)) * span:
            lumps += rng.pareto(2.5) * hit_env(t, rng.uniform(0.05, 0.2), rng.uniform(0.2, 0.7), hit) + 0.12 * hit_env(t, 0.3, 0.9, hit)
        x = painted_noise(rng, m, lambda s, f: band(f, 28, 75 + 190 * np.interp(s, t[::4800], np.minimum(lumps, 1.5)[::4800]), 1.7), 8192)
        x *= np.minimum(lumps, 3) ** 0.8 * np.clip((m / SR - t) / 2, 0, 1) ** 2
        roll = np.zeros((2, n))
        ring_add(roll, x, at, pan)
        r.add(roll + 0.8 * ring_hall(rng, roll, 1.4, 40, 700, near=0.15), size)
    return r.x


# ---- music

BAR, STEPS = 6.0, 12        # sixteen bars of twelve half-seconds, felt as 5 + 4 + 3
GIANT = ["9.......6...", "9...........", "8....7..5...", "9.........3.", "9....6..7...", "8.......6.5.", "9....7..7...", "9...5..6.78.",
         "9....7..8...", "9..5.7..8.6.", "9....8..8...", "9..6.7.68.78", "9....6......", "7.......5...", "8...........", "6.........4."]
WAR = ["............", ".....3......", "............", "........2.34", "..3..4..3...", "..3..4..3.4.", "..3.45..4.3.", ".34.54.35.67",
       "3.4.54..5.43", "3.4454.35.43", "3.4.54.45.44", "34.545.45678", "5.3..4..3...", ".....3......", "........3...", ".....2...234"]
STONE = ["............", "...2......1.", "............", "...2..2...1.", ".1.2..2.1.2.", ".1.2..2.1.2.", ".2.21.2.2.21", ".2.21.2.2.22",
         "12.212.212.2", "12.212.212.2", "12.212.213.2", "12.213.2.233", ".1.2..2.1...", "...2......1.", "............", "......1....."]


def drum(rng, f0, long, skin, slap, wood):
    """A drum as big as a room: the air in it, the skin with its crooked overtones, the beater."""
    n = int((long * 7 + 0.2) * SR)
    m = Mix(n)
    m.add(thump(rng, n, f0 * 1.7, f0, 0.05, long, attack=0.004, drive=0.9, start=0.002), 0)
    ratios = np.array([1, 1.59, 2.14, 2.3, 2.65, 2.92, 3.16, 3.5, 3.6, 4.06, 4.15, 5.13])
    m.add(modes(rng, n, [0.001], [1], f0 * 1.5 * ratios, rng.uniform(5, 13, 12), min(1.4, long * 6), 0.02), skin)
    m.add(body(rng, n, 130, 1500, 0.035, 0.012, attack=0.0008), slap)
    m.add(stones(rng, n, [0.0008, 0.006], [1, 0.4], [rng.uniform(320, 480), rng.uniform(700, 1100)], 0.7), wood)
    return m.x / loudest(m.x)


def scraped(rng, long, lo, hi, q, heavy):
    """A bow of stone over a steel plate as big as a door: swells, catches, shrieks a little, dies."""
    n = int((long + 2) * SR)
    t = seconds(n)
    press = swell(t, 0, long * rng.uniform(0.55, 0.8), long, 1.1)
    drag = painted_noise(rng, n, lambda s, f: band(f, lo * 0.7, hi * 1.3, 1.5), 1024) * chatter(rng, n, press, 5, heavy, 0.25)
    grains = friction(rng, n, press, 900, lo, hi, ring=0.6)
    source = (drag / loudest(drag) + 0.7 * grains / loudest(grains)) * press
    x = 0
    for k in range(3):          # it is moved over the plate, so the partials take turns
        turn = np.clip(wander(rng, n, 0.9, 0.7), 0, 3)
        x = x + convolve(source * turn, frame(rng, lo, hi, 26, q, 1.8, tilt=0.25))
    at = np.cumsum(wander(rng, n, 1.2, 0.025))
    x = np.interp(at * (n - 1) / at[-1], np.arange(n), x)
    return x / loudest(x, 0.2) * np.clip((n / SR - t) / 1.0, 0, 1)


def bowed(rng, freq, long, players=6, bright=0.4):
    """A section of low strings holding one note, none of them quite on it. Stereo, with soft ends."""
    n = int(long * SR)
    t = seconds(n)
    k = np.arange(1, 40)
    tables = []
    for power, cut in ((1.5, 420), (0.95, 1500)):
        bodytone = 1 / k ** power / np.sqrt(1 + (k * freq / cut) ** 4) * rng.uniform(0.6, 1.2, len(k))
        phase = rng.uniform(0, 2 * np.pi, len(k))
        cycle = np.arange(4097) / 4096
        table = (bodytone[:, None] * np.sin(2 * np.pi * k[:, None] * cycle + phase[:, None])).sum(axis=0)
        tables.append(table / table.std())
    out = np.zeros((2, n))
    slow = np.arange(0, n + 480, 480)
    for player in range(players):
        away = rng.normal(0, 0.0045) + 0.0035 * np.log(wander(rng, len(slow) * 480, 2.2, 1.0)[::480][:len(slow)]).clip(-2, 2)
        pitch = np.interp(np.arange(n), slow[:len(away)], freq * (1 + away))
        where = (np.cumsum(pitch) / SR + rng.uniform()) % 1 * 4096
        press = wander(rng, n, 0.8, 0.35)
        light = np.clip(bright * wander(rng, n, 0.5, 0.6), 0, 1)
        x = (np.interp(where, np.arange(4097), tables[0]) * (1 - light) + np.interp(where, np.arange(4097), tables[1]) * light) * press
        pan = rng.uniform(-0.9, 0.9)
        out[0] += x * np.cos(np.pi / 4 * (1 + pan))
        out[1] += x * np.cos(np.pi / 4 * (1 - pan))
    return out * np.sin(np.pi * np.clip(t / long, 0, 1)) ** 0.8


def music_loop(rng, n):
    """Under a giant fight: drums as big as houses, a low cluster that never resolves, and steel being dragged somewhere below."""
    r = Ring(n)
    long = n / SR
    step = BAR / STEPS
    # low strings: a fifth with a semitone rubbing against it. Every note starts and ends inside another, all around the circle.
    note = lambda half: 110 * 2 ** (half / 12)
    chords = [(0, (-0.02, 5, 6)), (4, (-1, 3.4, 7)), (8, (-0.02, 1.03, 6, 12.05)), (12, (-2, 4.5, 5.4))]     # half tones above A2, by bar
    strings = np.zeros((2, n))
    for bar, halves in chords:
        for k, half in enumerate(halves):
            span = BAR * rng.uniform(5.2, 6.4)
            x = bowed(rng, note(half), span, 6, 0.3 + 0.25 * (bar == 8))
            at = bar * BAR - 0.8 * BAR + rng.uniform(-1.5, 1.5)
            for side in (0, 1):
                ring_add(strings, x[side], at, 2 * side - 1, rng.uniform(0.7, 1) * (0.55 if half > 9 else 1))
    strings = ring_filt(strings, ("high", 96), ("high", 96), ("low", 1700))
    r.add(strings + 0.5 * ring_hall(rng, strings, 1.3, 100, 1800), -11)
    # breath of the hall itself: dark air between 95 and 400 Hz, never still
    moving = ring_drift(rng, n, 2, 24, 0.35)
    r.add(ring_filt(ring_stereo(rng, n, lambda i, f: band(f, 105, 330, 2) * moving[i], 0.2), ("high", 95)), -23)
    # scraped steel: long swells that lead into the bars
    steel = np.zeros((2, n))
    plan = [(1, 5.5, 170, 1500, 0.8), (3, 7.0, 260, 2600, 1.0), (5, 5.0, 140, 1200, 0.8), (6, 4.5, 420, 3200, 0.6), (7.98, 8.0, 210, 2800, 1.2), (9.5, 4.0, 330, 2400, 0.8),
            (10.98, 6.5, 150, 1700, 1.0), (12.0, 7.5, 240, 3000, 1.2), (14, 6.0, 130, 1100, 0.9), (15.6, 7.0, 300, 2200, 0.8)]
    for k, (end, length, lo, hi, size) in enumerate(plan):          # `end` in bars: where the swell arrives
        x = scraped(rng, length, lo, hi, rng.uniform(45, 110), rng.uniform(14, 30))
        ring_add(steel, x, end * BAR - 0.72 * length, (-1) ** k * rng.uniform(0.2, 0.8), size)
    steel = ring_filt(steel, ("high", 130), ("high", 110), ("low", 4200))
    r.add(steel + 0.8 * ring_hall(rng, steel, 1.8, 120, 3000), -7)
    # drums
    beats = np.zeros((2, n))
    kits = {"giant": [drum(rng, f, 0.30, -5, -2, -7) for f in (45, 47, 43.5, 46)], "war": [drum(rng, f, 0.17, -4, -3, -7) for f in (84, 79, 91, 87, 76)],
            "stone": [drum(rng, f, 0.05, -5, -1, 1) for f in (190, 240, 168, 215)]}
    for rows, kit, level, spread, dry in ((GIANT, "giant", 1.0, 0.12, 1), (WAR, "war", 0.62, 0.6, 1), (STONE, "stone", 0.3, 0.9, 1)):
        for bar, row in enumerate(rows):
            for k, mark in enumerate(row):
                if mark != ".":
                    x = kits[kit][rng.integers(len(kits[kit]))]
                    x = filt(x, ("low", 500 + 450 * int(mark)))            # a softer blow is a duller one
                    late_by = rng.normal(0, 0.011)
                    ring_add(beats, x, bar * BAR + k * step + late_by, rng.uniform(-spread, spread), level * (int(mark) / 9) ** 1.5 * rng.uniform(0.9, 1.1))
                    if kit == "giant" and int(mark) > 6:       # two players never land together
                        ring_add(beats, filt(kits["war"][rng.integers(5)], ("low", 900)), bar * BAR + k * step + late_by + rng.uniform(0.012, 0.035), rng.uniform(-0.7, 0.7), 0.35)
    hall = ring_filt(ring_hall(rng, ring_filt(beats, ("high", 110), ("high", 110)), 1.5, 100, 3000), ("high", 95), ("high", 95))
    r.add(beats + 0.8 * hall, 2)
    return r.x


# ---------------------------------------------------------------- the list

# name: (recipe, length of each variant in seconds, loudness, final fade, sharpness of the peaks, soft start in seconds)
# The loudness is what master() in make_sounds.py takes; the blows of the fight are at -22.5 to -24.
SOUNDS = {
    "Groan": (groan, (1.9, 1.7, 2.2), -24, 0.35, 10, 0.002),
    "Fall": (fall, (3.9, 4.4), -24, 0.12, 9, 0.05),
    "Collapse_Small": (lambda r, n, v: collapse(r, n, v, "Small"), (4.0, 4.0), -22.5, 0.9, 9, 0.0005),
    "Collapse_Medium": (lambda r, n, v: collapse(r, n, v, "Medium"), (6.0, 6.0), -21.5, 1.3, 9, 0.0005),
    "Collapse_Large": (lambda r, n, v: collapse(r, n, v, "Large"), (8.4, 8.9), -20.5, 1.8, 9, 0.0005),
    "Wall_Light": (wall_light, (1.2, 1.2, 1.2), -24, 0.4, 9, 0.0005),
    "Wall_Heavy": (wall_heavy, (2.5, 2.5, 2.5), -22.5, 0.9, 9, 0.0005),
    "Glass": (windows, (2.0, 2.5, 1.6), -26, 0.6, 11, 0.0005),
    "Debris": (debris, (2.0, 2.0, 2.0), -26, 0.7, 10, 0.0005),
    "Car": (car, (0.8, 1.0, 0.65), -25, 0.25, 10, 0.0005),
    "Splash": (splash, (2.2, 2.6, 1.9), -25, 0.6, 10, 0.002),
    "Rebuild": (rebuild, (1.6,), -25, 0.25, 10, 0.02),
    "Golem_Roar": (golem_roar, (2.5, 2.5), -22.5, 0.5, 9, 0.02),
    "Fenrir_Roar": (fenrir_roar, (2.2, 2.2), -22.5, 0.4, 9, 0.01),
    "Bell": (bell, (3.0,), -24, 1.6, 12, 0.0005),
    "Tick": (tick, (0.1,), -34, 0.04, 14, 0.0003),
    "Confirm": (confirm, (0.4,), -29, 0.15, 12, 0.002),
}
# name: (recipe, length in whole seconds, loudness in LUFS)
LOOPS = {"City_Loop": (city_loop, 40, -36), "Storm_Loop": (storm_loop, 30, -30), "Music_Loop": (music_loop, 96, -25)}

LENGTHS = {"Groan": (1.6, 2.2), "Fall": (3.5, 4.5), "Collapse_Small": (4, 4), "Collapse_Medium": (6, 6), "Collapse_Large": (8, 9), "Wall_Light": (1.2, 1.2),
           "Wall_Heavy": (2.5, 2.5), "Glass": (1.5, 2.5), "Debris": (2, 2), "Car": (0.6, 1), "Splash": (1.8, 2.7), "Rebuild": (1.6, 1.6), "Golem_Roar": (2.5, 2.5), "Fenrir_Roar": (2.2, 2.2),
           "Bell": (3, 3), "Tick": (0.1, 0.1), "Confirm": (0.4, 0.4), "City_Loop": (40, 40), "Storm_Loop": (30, 30), "Music_Loop": (80, 100)}
BLOWS = ("Collapse", "Wall", "Glass", "Car")          # must begin with their loudest moment
FREE = ("Bell", "Tick", "Confirm")                              # a bell is a tone, and the menu does not have to work outdoors


def file_names(family):
    count = 1 if family in LOOPS else len(SOUNDS[family][1])
    return [f"S_{family}.wav"] if count == 1 else [f"S_{family}_{v + 1}.wav" for v in range(count)]


def write_stereo(path, x):
    import wave
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(np.round(x.T * 32767).astype("<i2").tobytes())


def make(job):
    family, v = job
    began = time.time()
    rng = np.random.default_rng([zlib.crc32(family.encode()), v])
    path = OUT / file_names(family)[v]
    if family in LOOPS:
        recipe, length, target = LOOPS[family]
        x, over = ring_master(recipe(rng, length * SR), target)
        write_stereo(path, x)
        return f"{path.name:26} the limiter takes {over:.1f} dB off the highest peak  ({time.time() - began:.0f} s)"
    recipe, lengths, target, fade, sharp, start = SOUNDS[family]
    x, over, needle = master(recipe(rng, round(lengths[v] * SR), v), target, fade, sharp, start)
    write_wav(path, x)
    return f"{path.name:26} the limiter takes {max(over, 0):.1f} dB off the blow, and {max(needle, 0):.1f} dB off single peaks before it  ({time.time() - began:.0f} s)"


# ---------------------------------------------------------------- the check

def load(path):
    """(channels x samples, format)."""
    x, form = read_wav(path)
    return x.reshape(-1, form[2]).T, form


def shares(x):
    f, p = spectrum(x)
    return [100 * p[(f >= a) & (f < b)].sum() / p.sum() for a, b in ((0, 90), (90, 300), (300, 3000), (3000, SR))]


def seam(x):
    """How unusual the place where the end meets the beginning is, against all other places in the loop.

    Returns the step between the last and the first sample over the largest step elsewhere, and, for the levels in five
    bands 0.1 s and 1 s before and after, how many percent of all places in the loop change more than the seam does."""
    jump = max(abs(c[0] - c[-1]) / np.abs(np.diff(c)).max() for c in x)
    ranks = []
    for span in (0.1, 1.0):
        w = int(span * SR)
        for lo, hi in ((30, 90), (90, 300), (300, 1000), (1000, 4000), (4000, 12000)):
            y = np.stack([ring_filt(c, ("high", lo), ("low", hi)) for c in x])
            c = np.concatenate([[0], np.cumsum(np.concatenate([(y ** 2).mean(axis=0)] * 2))])
            n = x.shape[1]
            at = np.arange(w, n + w, SR // 100)
            change = np.abs(10 * np.log10((c[at + w] - c[at]) / (c[at] - c[at - w])))
            here = abs(10 * np.log10((c[n + w] - c[n]) / (c[n] - c[n - w])))
            ranks.append(100 * (change >= here).mean())
    return jump, ranks


def steps(x, parts=8):
    """Level of each eighth of the sound, in dB under the loudest one."""
    p = np.array([np.sqrt((s ** 2).mean()) for s in np.array_split(x, parts)])
    return 20 * np.log10(p / p.max() + 1e-9)


def onsets(x):
    """Moments of separate heavy blows: where 60 ms are at least 4 dB louder than the 120 ms before them, 35-600 Hz.

    Rumble alone, noise with the same slow envelope, gives none or one of them."""
    y = filt(x, ("high", 35), ("low", 600), ("low", 600)) ** 2
    c, at = np.concatenate([[0], np.cumsum(y)]), np.arange(int(0.12 * SR), len(x) - int(0.06 * SR), 240)
    after, before = (c[at + int(0.06 * SR)] - c[at]) / 0.06, (c[at] - c[at - int(0.12 * SR)]) / 0.12
    rise = np.where(after > after.max() * 10 ** -2.5, 10 * np.log10(after / before), 0)
    found = [0.0]
    while rise.max() > 4:
        k = np.argmax(rise)
        found.append(at[k] / SR)
        rise[np.abs(at - at[k]) < 0.15 * SR] = 0
    return np.sort(found)


def check(families):
    """Prints the measurements of every file and returns the list of broken rules."""
    bad = []
    print(f"\n{'file':26}{'sec':>5} {'peak':>5} {'true':>5} {'LUFS':>6} {'max':>6} {'small':>6} | {'<90':>4}{'-300':>5}{'-3k':>5}{'>3k':>5} |"
          f" {'centroid Hz at 0-50 / -150 / -400 / -1000 / rest ms':52}| {'DC':>8} {'ms':>4} {'tone':>4} {'loop':>4}")
    for family in families:
        loud, pictures = [], []
        for name in file_names(family):
            path = OUT / name
            if not path.exists():
                bad.append(f"{name}: missing")
                continue
            x, form = load(path)
            length, stereo = x.shape[1] / SR, family in LOOPS
            peak, tp, dc = np.abs(x).max(), max(true_peak(c) for c in x), np.abs(x.mean(axis=1)).max()
            lo, hi = LENGTHS[family]
            rules = [(form == (SR, 2, 2 if stereo else 1), f"format {form}"), (lo - 1e-3 <= length <= hi + 1e-3, f"length {length:.2f}"),
                     (db(tp) <= -1, f"peak {db(tp):.2f}"), (dc < 1e-4, "DC")]
            if stereo:
                mid = x.mean(axis=0)
                share, lufs = shares(mid), ring_loudness(x)
                jump, ranks = seam(x)
                alike = np.corrcoef(x)[0, 1]
                print(f"{name:26}{length:5.1f} {db(peak):5.1f} {db(tp):5.1f} {lufs:6.1f} {'':6} {'':6} |{share[0]:4.0f}{share[1]:5.0f}{share[2]:5.0f}{share[3]:5.1f} |"
                      f" left and right correlate {alike:.2f}; {'':22}| {dc:8.1e} {'':4} {tone(mid):4.0f}")
                print(f"{'':32}level of each eighth: " + " ".join(f"{v:.0f}" for v in steps(mid)))
                print(f"{'':32}seam: step {jump:.2f} of the largest one elsewhere; share of places that change more than the seam, five bands, 0.1 s: "
                      + " ".join(f"{r:.0f}%" for r in ranks[:5]) + "; 1 s: " + " ".join(f"{r:.0f}%" for r in ranks[5:]))
                rules += [(jump < 0.8, "a click at the seam"), (min(ranks) > (0.2 if family == "Music_Loop" else 1), "the level jumps at the seam"), (alike < 0.95, "it is mono")]
                if family == "Music_Loop":      # room for the effects: between the drums the 40-90 Hz band must be nearly empty
                    y = ring_filt(mid, ("high", 40), ("high", 40), ("low", 90), ("low", 90))
                    level = np.sqrt((y[:len(y) // 4800 * 4800].reshape(-1, 4800) ** 2).mean(axis=1))
                    room = db(np.percentile(level, 20) / level.max())
                    print(f"{'':32}40-90 Hz: the quietest fifth is {-room:.0f} dB under the drums")
                    rules.append((room < -26, "no room at 40-90 Hz"))
            else:
                x = x[0]
                share = shares(x)
                edges = [int(s * SR) for s in (0, 0.05, 0.15, 0.4, 1.0, 99)]
                bright = [f"{centroid(x[a:b]):.0f}" if len(x[a:b]) > 960 else "-" for a, b in zip(edges, edges[1:])]
                lufs, top = loudness(x)
                small = loudness(filt(x, ("high", 220), ("high", 220)))[1]
                delay, line, again = np.argmax(np.abs(x) > 0.001) / SR * 1000, tone(x), loop(x)
                print(f"{name:26}{length:5.2f} {db(peak):5.1f} {db(tp):5.1f} {lufs:6.1f} {top:6.1f} {small:6.1f} |{share[0]:4.0f}{share[1]:5.0f}{share[2]:5.0f}{share[3]:5.1f} |"
                      f" {' / '.join(bright):52}| {x.mean():8.1e} {delay:4.1f} {line:4.0f} {again:4.2f}")
                rules += [(abs(x[0]) < 0.003 and not x[-48:].any(), "ends are not zero")]
                if length > 0.5:
                    print(f"{'':32}level of each eighth: " + " ".join(f"{v:.0f}" for v in steps(x)) + "; at 0, 50, 100, 200, 400, 800, 1600, 2400 ms: " + " ".join(f"{v:.0f}" for v in profile(x)))
                    leap, at = lone(x)
                    text = f"strongest lone burst late: {leap:.0f} dB at {at:.2f} s; grain {grain(x, 0, length * 0.7):.1f}"
                    if family.startswith(BLOWS):
                        text += f"; the attack leads by {lead(x):.1f} dB"
                        rules += [(lead(x) > 2, f"the attack leads by only {lead(x):.1f} dB"), (delay < 2, f"starts after {delay:.1f} ms")]
                    if family.startswith("Collapse"):
                        text += f"; {len(onsets(x))} separate heavy blows"
                        rules.append((len(onsets(x)) >= {"Small": 4, "Medium": 5, "Large": 7}[family.split("_")[1]], "the storeys do not stand out"))
                        rules.append((steps(x)[6] > -30, "it goes quiet too early"))
                    print(f"{'':32}{text}")
                    if family not in FREE:
                        rules += [(leap < 17, f"a lone burst of {leap:.0f} dB at {at:.2f} s"), (line < 17, f"a tone stands out by {line:.0f} dB"), (again < 0.6, "it repeats itself"),
                                  (share[2] > 4, "too little for small speakers"), (small > lufs - 14, "too quiet on small speakers"), (delay < (100 if family == "Fall" else 40), f"starts after {delay:.0f} ms")]
                        if not family.endswith("Roar") and family != "Splash":
                            rules.append((grain(x, 0, length * 0.7) > 3.3, "it hisses like surf"))
                    if family == "Fall":
                        s = steps(x)
                        rules.append((np.all(np.diff(s) > -1) and s[0] < -13, "it does not grow all the way"))
                loud.append((lufs, top))
                pictures.append(picture(x))
            bad += [f"{name}: {what}" for ok, what in rules if not ok]
        if len(loud) > 1:
            a, b = np.ptp(np.array(loud), axis=0)
            away = [np.sqrt(((p - q) ** 2).mean()) for i, p in enumerate(pictures) for q in pictures[:i]]
            print(f"{'':26}variants: loudness within {a:.2f} LU, loudest moment within {b:.2f} LU, spectrograms {min(away):.1f}-{max(away):.1f} dB apart")
            if a > 1.2 or b > 1.2:
                bad.append(f"{family}: the variants differ in loudness")
            if min(away) < 3:
                bad.append(f"{family}: two variants are too alike")
    return bad


def spectrogram(x, width, height, bottom=30, top=20000, depth=75):
    """RGB array, logarithmic in pitch: long windows below 200 Hz, short ones above."""
    ramp = np.array([[8, 8, 16], [40, 22, 74], [120, 34, 96], [204, 70, 62], [246, 150, 50], [252, 240, 170]], float)
    rows = np.geomspace(top, bottom, height)
    levels = np.full((height, width), -200.0)
    for size, use in ((4096, rows < 200), (1024, rows >= 200)):
        pad = np.concatenate([np.zeros(size // 2), x, np.zeros(size)])
        window = np.hanning(size)
        hops = max(1, int(len(x) / width / (size / 2)))         # long sounds: the mean of several windows per column
        for c in range(width):
            power = 0
            for h in range(hops):
                a = int((c + h / hops) / width * len(x))
                power = power + (np.abs(np.fft.rfft(pad[a:a + size] * window)) / size) ** 2 / hops
            levels[use, c] = 10 * np.log10(np.interp(rows[use] / SR * size, np.arange(len(power)), power) * size / 2048 + 1e-18)
    v = np.clip((levels - levels.max()) / depth + 1, 0, 1) * (len(ramp) - 1)
    return np.stack([np.interp(v, np.arange(len(ramp)), ramp[:, k]) for k in range(3)], axis=-1).astype(np.uint8)


def draw(family, folder):
    """One PNG per family: waveform and spectrogram of each variant. For a loop: left, right, and 8 s around the seam."""
    from PIL import Image, ImageDraw
    height, wave_height = 300, 80
    names = [f for f in file_names(family) if (OUT / f).exists()]
    if not names:
        return
    if family in LOOPS:
        x = load(OUT / names[0])[0]
        near = 4 * SR
        panels = [("left", x[0], 700, 5), ("right", x[1], 700, 5), ("the seam, in the middle of 8 s", np.concatenate([x[0, -near:], x[0, :near]]), 500, 1)]
    else:
        sounds = [load(OUT / f)[0][0] for f in names]
        longest = max(map(len, sounds))
        full = 1700 // len(sounds) if len(sounds) > 1 else 900
        panels = [(f, x, int(full * len(x) / longest), 0.1 if longest < 1.3 * SR else 0.5 if longest < 5 * SR else 1) for f, x in zip(names, sounds)]
    sheet = Image.new("RGB", (sum(p[2] + 8 for p in panels) + 44, height + wave_height + 40), (20, 20, 24))
    pen, left = ImageDraw.Draw(sheet), 44
    for name, x, w, grid in panels:
        sheet.paste(Image.fromarray(spectrogram(x, w, height)), (left, wave_height + 20))
        pen.text((left, 4), f"{name}  {len(x) / SR:.2f} s", fill=(230, 230, 230))
        mid, scale = 20 + wave_height // 2, wave_height / 2 / max(0.05, np.abs(x).max())
        for c in range(w):
            part = x[int(c / w * len(x)):int((c + 1) / w * len(x)) + 1]
            pen.line((left + c, mid - part.max() * scale, left + c, mid - part.min() * scale), fill=(150, 170, 190))
        for s in np.arange(0, len(x) / SR, grid):
            pen.text((left + s * SR / len(x) * w, height + wave_height + 24), f"{s:g}", fill=(150, 150, 150))
        left += w + 8
    for f in (40, 90, 300, 1000, 3000, 10000):
        y = wave_height + 20 + height * np.log(20000 / f) / np.log(20000 / 30)
        pen.text((6, y - 6), f"{f}", fill=(150, 150, 150))
        pen.line((36, y, 43, y), fill=(150, 150, 150))
    sheet.save(folder / f"spectrogram_{family}.png")


def main():
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--only", default="")
    args.add_argument("--check", action="store_true")
    args.add_argument("--preview", type=Path)
    args = args.parse_args()
    families = [f for f in (*SOUNDS, *LOOPS) if args.only in f]
    began = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as pool:
        if not args.check:
            jobs = [(f, v) for f in families for v in range(len(file_names(f)))]
            jobs.sort(key=lambda j: -100 if j[0] in LOOPS else -max(SOUNDS[j[0]][1]))        # the long ones first
            for line in pool.map(make, jobs):
                print(line, flush=True)
            print(f"made in {time.time() - began:.0f} s")
        if args.preview:
            args.preview.mkdir(parents=True, exist_ok=True)
            list(pool.map(draw, families, [args.preview] * len(families)))
    bad = check(families)
    print("\n".join(["", *bad]) if bad else "\nall checks passed")
    return 1 if bad else 0


if __name__ == "__main__":
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    sys.exit(main())
