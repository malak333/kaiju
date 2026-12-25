"""Synthesises what the match itself says: the bell of the final fall, the count, the storm, the falls and the menus.

    python make_match_sounds.py [--only Bell]      writes Art/Generated/Match_*.wav

Built from the same layers as the combat sounds in make_sounds.py. Nothing here is close to the ears of a monster, so
everything is a little farther away and darker than a blow. Scripts/make_match.py brings them into Unreal.
"""
import argparse
import zlib

import numpy as np

from make_sounds import OUT, SR, Mix, band, body, breaks, falling, filt, hit_env, master, modes, painted_noise, rumble, seconds, street, thump, wander, write_wav


def toll(rng, n, pitch, partials, decay, start=0.0):
    """A cast bell. Its partials aren't harmonic: hum, prime, a minor third, fifth, octave and what rings above them.
    Each is a pair slightly apart, which makes the slow beating of a big bell."""
    t = np.maximum(seconds(n) - start, 0)
    out = np.zeros(n)
    for ratio, amp, long in partials:
        f = pitch * ratio
        split = rng.uniform(0.15, 0.45)
        for part in (-0.5, 0.5):
            out += amp * np.sin(2 * np.pi * (f + part * split) * t + rng.uniform(0, 6)) * np.exp(-t / (decay * long)) * (1 - np.exp(-t / 0.0015))
    return out * (seconds(n) >= start)


CAST = [(0.5, 0.55, 1.6), (1, 0.8, 1.0), (1.19, 0.75, 0.8), (1.5, 0.35, 0.55), (2, 0.7, 0.6), (2.52, 0.25, 0.4), (2.67, 0.25, 0.35),
        (3.01, 0.3, 0.3), (4.1, 0.22, 0.2), (5.4, 0.14, 0.13), (6.8, 0.1, 0.09), (8.3, 0.06, 0.06)]


def bell(rng, n):
    """A church bell over an empty city, struck twice."""
    m = Mix(n)
    m.add(toll(rng, n, 146, CAST, 2.1) + 0.8 * toll(rng, n, 146, CAST, 2.1, 1.55), 0)
    for at in (0.0, 1.55):
        m.add(body(rng, n, 300, 2600, 0.03, 0.012, attack=0.0008, start=at), -9)
    m.add(rumble(rng, n, 30, 90, 1.6, 0.05), -10)
    return street(rng, m.x, 0.3, near=0.08, far=0.9, taps=14, tail=1.4)


def count(rng, n):
    """One beat of the countdown: something very heavy set down far away, with a dark metal edge."""
    m = Mix(n)
    m.add(thump(rng, n, 78, 38, 0.06, 0.16, attack=0.004, drive=1.0), 0)
    m.add(body(rng, n, 90, 900, 0.05, 0.02, attack=0.001), -6)
    m.add(toll(rng, n, 98, CAST[:7], 0.25), -8)
    return street(rng, m.x, 0.3, far=0.5, tail=0.5)


def fight(rng, n):
    """The last beat, which opens up instead of stopping."""
    t, m = seconds(n), Mix(n)
    m.add(thump(rng, n, 92, 30, 0.1, 0.42, attack=0.004, drive=1.1), 1)
    m.add(body(rng, n, 80, 1400, 0.12, 0.03, attack=0.001), -4)
    m.add(toll(rng, n, 73, CAST[:9], 0.9), -5)
    m.add(breaks(rng, n, 0.002, 0.2, 40, 5, 160, 1900), -7)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 60, 300 + 1400 * np.exp(-s / 0.3), 1.5)) * np.exp(-t / 0.5), -12)
    return street(rng, m.x, 0.35, near=0.06, far=0.8, taps=12, tail=1.0)


def thunder(rng, n):
    """Three kilometres away: a tear, then the same stroke arriving from ever farther parts of its channel."""
    t, m = seconds(n), Mix(n)
    claps = np.sort(np.concatenate([[0.12, 0.3], 0.3 + rng.exponential(0.75, 11)]))
    roll = np.zeros(n)
    for at in claps[claps < n / SR - 0.4]:
        size = rng.uniform(0.35, 1.0) * np.exp(-at / 2.4)
        top = 700 * np.exp(-at / 1.3) + 110
        roll += size * painted_noise(rng, n, lambda s, f: band(f, 32, top, 1.6)) * hit_env(t, rng.uniform(0.02, 0.09), rng.uniform(0.2, 0.55), at)
    m.add(roll, 0)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 300, 2600 * np.exp(-s / 0.25) + 200, 1.4)) * hit_env(t, 0.03, 0.18, 0.1) * wander(rng, n, 40, 0.8), -10)
    m.add(rumble(rng, n, 26, 80, 2.4, 0.3), -5)
    return street(rng, m.x, 0.25, near=0.1, far=1.2, taps=10, tail=1.6)


def falls(rng, n):
    """A giant goes down and stays down for a while."""
    m = Mix(n)
    m.add(thump(rng, n, 70, 26, 0.14, 0.5, attack=0.008, drive=1.1), 0)
    m.add(toll(rng, n, 61, CAST[:6], 1.1), -7)
    m.add(rumble(rng, n, 25, 80, 1.3, 0.02), -6)
    m.add(falling(rng, n, 60, 0.3, 0.8, 200, 2400), -17)
    return street(rng, m.x, 0.3, near=0.08, far=0.9, taps=10, tail=1.0)


def knocked_out(rng, n):
    """The end: the same as a fall, but the whole city hears it, and it is slow, because time is."""
    t, m = seconds(n), Mix(n)
    m.add(thump(rng, n, 84, 24, 0.22, 0.8, attack=0.004, drive=1.2), 1)
    m.add(body(rng, n, 60, 900, 0.3, 0.06, attack=0.001), -5)
    m.add(toll(rng, n, 55, CAST[:8], 2.2), -4)
    m.add(toll(rng, n, 82.4, CAST[:6], 1.8, 0.06), -9)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 40, 1500 * np.exp(-s / 0.5) + 90, 1.5)) * hit_env(t, 0.02, 0.9), -9)
    m.add(rumble(rng, n, 25, 75, 2.0, 0.05), -6)
    return street(rng, m.x, 0.4, near=0.1, far=1.2, taps=14, tail=1.6)


def ultimate_ready(rng, n):
    """A breath drawn in, and embers: heard over a fight without being a jingle."""
    t, m = seconds(n), Mix(n)
    rise = np.clip(t / 0.42, 0, 1) ** 2 * np.exp(-np.maximum(t - 0.42, 0) / 0.14)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 120 + 500 * min(s / 0.42, 1), 500 + 2200 * min(s / 0.42, 1), 2)) * rise, -4)
    m.add(toll(rng, n, 164.8, CAST[:9], 0.55, 0.4), -3)
    m.add(thump(rng, n, 70, 40, 0.08, 0.2, start=0.4), -4)
    return street(rng, m.x, 0.25, tail=0.6)


def tick(rng, n, pitch, soft):
    """Two stones touching. Short, dry and quiet: menus are used a hundred times."""
    m = Mix(n)
    m.add(modes(rng, n, [0.0005], [1.0], pitch * np.array([1, 1.63, 2.41, 3.3, 4.7]), 9, 0.12), 0)
    m.add(thump(rng, n, pitch * 0.35, pitch * 0.2, 0.02, 0.03, attack=0.001, drive=0.8), soft)
    return m.x


SOUNDS = {"Bell": (bell, 6.0, -20, 1.5), "Count": (count, 1.1, -23, 0.4), "Fight": (fight, 2.6, -18, 0.9), "Thunder": (thunder, 6.5, -20, 1.6),
          "Falls": (falls, 3.2, -19, 1.0), "KnockedOut": (knocked_out, 5.5, -17, 1.6), "UltimateReady": (ultimate_ready, 1.8, -23, 0.6),
          "MenuMove": (lambda rng, n: tick(rng, n, 520, -9), 0.16, -33, 0.05), "MenuChoose": (lambda rng, n: tick(rng, n, 340, 2), 0.35, -26, 0.12),
          "MenuBack": (lambda rng, n: tick(rng, n, 230, 0), 0.3, -28, 0.12)}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", default="")
    only = parser.parse_args().only
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (make, length, target, fade) in SOUNDS.items():
        if only not in name:
            continue
        x = make(np.random.default_rng(zlib.crc32(name.encode())), int(length * SR))
        y, pushed, _ = master(x, target, fade)
        write_wav(OUT / f"Match_{name}.wav", y)
        print(f"Match_{name}.wav  {length:.1f} s, peak {20 * np.log10(np.abs(y).max()):.1f} dB, limiter {max(0.0, pushed):.1f} dB")
