"""Synthesises every combat sound of the game from nothing but numpy, and checks the result.

    python make_sounds.py                     write Art/Generated/S_*.wav, then print the check table
    python make_sounds.py --preview DIR       also draw spectrograms (one PNG per family) into DIR
    python make_sounds.py --only Golem_Step   only the sounds whose name contains this text
    python make_sounds.py --check             do not synthesise, only check the files on disk

48 kHz, 16-bit, mono. Same seeds, same files. No samples are used: each sound is a mix of physical layers.

    thump     the ground giving way under many tonnes: a low sine and low noise, both falling in pitch, overdriven
    body      a struck mass: noise in which high frequencies die sooner than low ones
    stones    thousands of small impacts; each is a few strongly damped, inharmonic modes. A big stone is
              low, long and rare, a small one high, short and common
    breaks    the few dozen large cracks that make a crunch sound like stone and not like surf
    friction  stick-slip: irregular slips whose rate follows the sliding speed, caught and let go by the ground
    modes     sheet metal and window glass: many detuned partials that ring for a moment
    air       turbulence: noise whose band follows the speed of the limb
    street    early reflections from house fronts, and a short diffuse tail

Layers are mixed by their loudest 30 ms, in dB, so the numbers in the recipes read like a mixing desk.
"""
import argparse
import sys
import time
import wave
import zlib
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parents[2] / "Art" / "Generated"
SR = 48000
CEILING = 10 ** (-1.3 / 20)     # the sample peak stays under this, so that the true peak stays under -1 dB


# ---------------------------------------------------------------- filters (causal, evaluated with an FFT)

def fft_size(n):
    return 1 << int(np.ceil(np.log2(n)))


def biquad_response(kind, freq, q, gain_db, size):
    """Frequency response of a standard second-order section on the rfft grid of the given size."""
    w0 = 2 * np.pi * min(freq, SR * 0.49) / SR
    c, alpha, A = np.cos(w0), np.sin(w0) / (2 * q), 10 ** (gain_db / 40)
    if kind == "low":
        b, a = [(1 - c) / 2, 1 - c, (1 - c) / 2], [1 + alpha, -2 * c, 1 - alpha]
    elif kind == "high":
        b, a = [(1 + c) / 2, -(1 + c), (1 + c) / 2], [1 + alpha, -2 * c, 1 - alpha]
    elif kind == "peak":
        b, a = [1 + alpha * A, -2 * c, 1 - alpha * A], [1 + alpha / A, -2 * c, 1 - alpha / A]
    elif kind == "shelf":       # high shelf
        s = 2 * np.sqrt(A) * alpha
        b = [A * ((A + 1) + (A - 1) * c + s), -2 * A * ((A - 1) + (A + 1) * c), A * ((A + 1) + (A - 1) * c - s)]
        a = [(A + 1) - (A - 1) * c + s, 2 * ((A - 1) - (A + 1) * c), (A + 1) - (A - 1) * c - s]
    z = np.exp(-2j * np.pi * np.arange(size // 2 + 1) / size)
    return (b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z)


def filt(x, *sections):
    """Runs x through sections of (kind, freq[, q[, gain_db]]). No pre-ringing: the filters are causal."""
    size = fft_size(len(x) + SR // 2)
    X = np.fft.rfft(x, size)
    for kind, freq, *rest in sections:
        X *= biquad_response(kind, freq, rest[0] if rest else 0.7071, rest[1] if len(rest) > 1 else 0.0, size)
    return np.fft.irfft(X, size)[:len(x)]


def convolve(x, ir):
    size = fft_size(len(x) + len(ir))
    return np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[:len(x)]


# ---------------------------------------------------------------- building blocks

def seconds(n):
    return np.arange(n) / SR


def hit_env(t, attack, decay, start=0.0):
    u = np.maximum(t - start, 0.0)
    return (1 - np.exp(-u / attack)) * np.exp(-u / decay)


def swell(t, start, top, end, sharp=1.6):
    """Rises from start to top and falls to end, smooth at both sides."""
    u = np.where(t < top, (t - start) / (top - start), (end - t) / (end - top))
    return np.sin(np.clip(u, 0, 1) * np.pi / 2) ** (2 * sharp)


def wander(rng, n, speed, depth):
    """A random positive curve around 1 that changes about `speed` times a second."""
    knots = max(4, int(n / SR * speed) + 4)
    grid = np.cumsum(rng.uniform(0.5, 1.5, knots))
    grid = (grid - grid[1]) / (grid[-2] - grid[1]) * n
    return np.exp(depth * np.interp(np.arange(n), grid, rng.standard_normal(knots)))


def band(f, lo, hi, order=2.0):
    """Gain 1 between lo and hi, falling 6 * order dB per octave outside."""
    f = np.maximum(f, 1.0)
    return 1 / np.sqrt((1 + (lo / f) ** (2 * order)) * (1 + (f / hi) ** (2 * order)))


def painted_noise(rng, n, gain, win=2048):
    """Noise with a spectrum that changes over time: gain(t, f) gives the magnitude."""
    hop = win // 4
    shape = np.sin(np.pi * (np.arange(win) + 0.5) / win)
    noise = rng.standard_normal(n + 2 * win)
    out = np.zeros(n + 2 * win)
    f = np.fft.rfftfreq(win, 1 / SR)
    for a in range(0, n + win, hop):
        t = max((a - win / 2) / SR, 0.0)
        out[a:a + win] += np.fft.irfft(np.fft.rfft(noise[a:a + win] * shape) * gain(t, f), win) * shape / 2
    return out[win:win + n]


def thump(rng, n, f0, f1, fall, decay, attack=0.004, drive=1.5, start=0.0):
    """The ground giving way: half a falling sine, half low noise that falls with it.

    The sine alone would be the kick of a drum machine. Its pitch is unsteady, the noise makes every blow
    lumpy and different, and the drive gives overtones that small speakers can play."""
    t = seconds(n)
    u = np.maximum(t - start, 0)
    fallen = f1 + (f0 - f1) * np.exp(-u / fall)
    phase = 2 * np.pi * np.cumsum(np.where(t >= start, fallen * wander(rng, n, 18, 0.13), 0)) / SR
    env = hit_env(t, attack, decay, start)
    x = np.sin(phase) + 0.45 * np.sin(phase * 1.52 + 0.4) * np.exp(-u / (decay * 0.4))
    earth = painted_noise(rng, n, lambda s, f: np.exp(-0.5 * (np.log2(np.maximum(f, 5) / np.interp(s * SR, np.arange(n), fallen)) / 0.5) ** 2), 4096)
    x = 0.65 * x + 0.65 * earth / earth.std()
    return np.tanh(drive * x * env) * np.minimum(1, env * 4) ** 0.5


def body(rng, n, lo, hi, long, short, attack=0.002, start=0.0, order=1.5):
    """Noise of a struck mass: `long` is the decay time at lo, `short` the decay time at hi."""
    power = np.log(short / long) / np.log(hi / lo)
    s = painted_noise(rng, n, lambda t, f: band(f, lo, hi, order) * np.minimum(1, (60 / np.maximum(f, 20))) ** 0.35
                      * np.exp(-max(t - start, 0) / (long * (np.clip(f, lo / 2, hi * 2) / lo) ** power)))
    return s * (1 - np.exp(-np.maximum(seconds(n) - start, 0) / attack))


def rumble(rng, n, lo, hi, decay, attack=0.05, start=0.0):
    s = painted_noise(rng, n, lambda t, f: band(f, lo, hi, 3), win=8192)
    return s * hit_env(seconds(n), attack, decay, start) * wander(rng, n, 9, 0.35)


# ---- stones

_bank = {}
STEPS_PER_OCTAVE, SHAPES = 5, 7


def stone(step, shape, ring):
    """One impact, about 1 long: a few damped inharmonic modes and the click of the contact. Cached."""
    key = (step, shape, ring)
    if key not in _bank:
        rng = np.random.default_rng([4711, step + 1000, shape, int(ring * 100)])
        f0 = 20.0 * 2 ** (step / STEPS_PER_OCTAVE)
        ratios = np.array([1, rng.uniform(1.3, 1.8), rng.uniform(1.9, 2.7), rng.uniform(2.8, 3.9), rng.uniform(4, 5.5)])
        length = int(min(ring * 9 / (np.pi * f0) * 5, 0.8) * SR) + 32
        t = seconds(length)
        x = np.zeros(length)
        for r in ratios:
            f = f0 * r * rng.uniform(0.97, 1.03)
            if f < SR * 0.42:
                q = ring * rng.uniform(3.5, 9)
                x += rng.uniform(0.35, 1) * r ** -0.6 * np.sin(2 * np.pi * f * t + rng.uniform(0, 0.6)) * np.exp(-t * np.pi * f / q)
        click = np.convolve(rng.standard_normal(length), np.hanning(max(3, int(SR / f0 / 5)) + 2), "same")
        click *= np.exp(-t * f0 * 2.2) / (np.abs(click).max() + 1e-9)
        x = (x + 0.7 * click) * (1 - np.exp(-t * f0 * 7)) * np.linspace(1, 0, length) ** 0.5
        _bank[key] = x / np.sqrt((x ** 2).max() + 1e-12)
    return _bank[key]


def stones(rng, n, times, amps, freqs, ring=1.0):
    """Adds up one impact per event."""
    out = np.zeros(n)
    steps = np.clip(np.round(np.log2(np.asarray(freqs) / 20.0) * STEPS_PER_OCTAVE), 0, 46).astype(int)
    shapes = rng.integers(0, SHAPES, len(steps))
    signs = rng.choice([-1.0, 1.0], len(steps))
    for at, amp, step, shape, sign in zip((np.asarray(times) * SR).astype(int), amps, steps, shapes, signs):
        if 0 <= at < n:
            s = stone(int(step), int(shape), ring)[:n - at]
            out[at:at + len(s)] += amp * sign * s
    return out


def poisson_times(rng, n, rate):
    """Random event times; rate is events per second for every sample (or one number)."""
    rate = np.broadcast_to(rate, (n,))
    cum = np.concatenate([[0], np.cumsum(rate) / SR])
    count = rng.poisson(cum[-1])
    return np.interp(np.sort(rng.uniform(0, cum[-1], count)), cum, np.arange(n + 1)) / SR


def crunch(rng, n, rate, lo, hi, small=0.75, weight=0.75, ring=1.0, spread=0.7):
    """Breaking stone: many random impacts. small > 1 favours big stones, weight sets how much louder those are.

    As the crunch dies down the grains get weaker as well as rarer, and lose their loudest outliers. With
    the rate alone falling, the last few would be lone full-size clicks in silence."""
    rate = np.broadcast_to(rate, (n,))
    times = poisson_times(rng, n, rate)
    force = (rate[np.minimum((times * SR).astype(int), n - 1)] / rate.max()) ** 0.6
    u = rng.uniform(0, 1, len(times)) ** small
    chance = np.minimum(rng.standard_normal(len(times)), 0.6 + 2.4 * force)
    return stones(rng, n, times, force * np.exp(spread * chance) * (hi / lo) ** (-weight * u), lo * (hi / lo) ** u, ring)


def breaks(rng, n, start, span, count, bursts, lo=200, hi=2500, ring=0.9):
    """Rock and concrete failing: clearly separate cracks in a few bursts, most of them small and some huge."""
    begin = start + span * np.sort(rng.uniform(0, 1, bursts))
    begin[0] = start
    times = np.append(start, begin[rng.integers(0, bursts, count)] + rng.exponential(0.008, count))
    u = np.append(0.3, rng.uniform(0, 1, count))
    amps = np.append(4.5, np.minimum(0.25 + rng.pareto(1.5, count), 5)) * np.exp(-(times - start) / (0.8 * span))
    return stones(rng, n, times, amps * (hi / lo) ** (-0.35 * u), lo * (hi / lo) ** u, ring)


def falling(rng, n, count, start, spread, lo, hi, weight=0.8, ring=1.0, bounce=0.45):
    """Debris: every piece lands once, bounces ever faster and lower, and comes to rest."""
    times, amps, freqs = [], [], []
    for _ in range(count):
        at = start + rng.gamma(1.6, spread / 1.6)
        u = rng.uniform() ** 0.8
        f, amp = lo * (hi / lo) ** u, (hi / lo) ** (-weight * u) * np.exp(0.45 * rng.standard_normal())
        gap = rng.uniform(0.07, 0.3) * (1.4 - u)
        for _ in range(rng.integers(1, 7)):
            times.append(at)
            amps.append(amp * np.exp(-((at - start) / (2.1 * spread)) ** 2))     # no lone knock at the end
            freqs.append(f * rng.uniform(0.85, 1.2))
            keep = bounce * rng.uniform(0.6, 1.4)
            at, gap, amp = at + gap * rng.uniform(0.8, 1.2), gap * min(keep * 1.3, 0.85), amp * keep
    return stones(rng, n, times, amps, freqs, ring)


def friction(rng, n, speed, slips, lo, hi, ring=0.6, weight=0.6, spread=0.55):
    """Hard matter dragged over a rough ground. speed(0..1 per sample) drives the rate, loudness and pitch of the slips."""
    speed = np.clip(speed, 0, 1)
    times = poisson_times(rng, n, slips * speed * wander(rng, n, 22, 0.55))
    v = speed[np.minimum((times * SR).astype(int), n - 1)]
    u = rng.uniform(0, 1, len(times)) * (0.45 + 0.55 * v)
    chance = np.minimum(rng.standard_normal(len(times)), 0.6 + 2 * v)
    return stones(rng, n, times, v ** 0.8 * np.exp(spread * chance) * (hi / lo) ** (-weight * u), lo * (hi / lo) ** u, ring)


def chatter(rng, n, speed, slow, fast, floor=0.12):
    """Stick-slip of a heavy body: it catches, tears loose with a jolt, and catches again, less often as it slows."""
    gate, a = np.zeros(n), 0
    while a < n:
        length = int(SR / (slow + (fast - slow) * speed[a]) * rng.uniform(0.45, 1.7))
        u = np.arange(min(length, n - a)) / length
        gate[a:a + length] = np.exp(0.5 * rng.standard_normal()) * np.exp(-u / rng.uniform(0.15, 0.4)) * np.minimum(1, u * length / 60)
        a += length
    return floor + (1 - floor) * gate


def modes(rng, n, times, amps, freqs, q, length, scatter=0.01):
    """One object struck again and again: every blow wakes its partials in another mixture, slightly out of tune."""
    out, t = np.zeros(n), seconds(int(length * SR))
    end = np.linspace(1, 0, len(t)) ** 0.5
    for at, amp in zip((np.asarray(times) * SR).astype(int), amps):
        if 0 <= at < n:
            f = freqs * rng.uniform(1 - scatter, 1 + scatter, len(freqs))
            size = rng.exponential(1, len(f)).clip(0.15, 1.7) * rng.choice([-1, 1], len(f)) * (f / f.min()) ** -0.4
            x = (size[:, None] * np.sin(2 * np.pi * f[:, None] * t) * np.exp(-np.pi * (f / q)[:, None] * t)).sum(axis=0) * end
            out[at:at + len(t)] += amp * x[:n - at]
    return out


def street(rng, x, amount=0.3, near=0.045, far=0.33, taps=8, tail=0.45, dull=2600):
    """What the houses give back: a handful of blurred, ever duller echoes and a short diffuse tail."""
    n = len(x)
    ir = np.zeros(n)
    t = seconds(n)
    for d in np.sort(near * (far / near) ** rng.uniform(0, 1, taps)):
        a, blur = int(d * SR), rng.uniform(0.003, 0.006) + d * 0.03
        length = min(int(blur * 6 * SR), n - a)
        if length > 8:
            burst = rng.standard_normal(length) * hit_env(t[:length], 0.001, blur)
            burst /= np.sqrt((burst ** 2).sum())        # gain about 1 at every pitch that the filters let through
            ir[a:a + length] += filt(burst, ("low", dull * (near / d) ** 0.55), ("high", 45)) * (near / d) ** 0.55
    diffuse = body(rng, n, 80, 1800, tail, tail * 0.45, attack=0.05, start=near)
    f, power = spectrum(diffuse)
    ir += diffuse / np.sqrt(power[(f > 100) & (f < 400)].mean()) * 0.75
    return x + amount * convolve(x, ir)


# ---------------------------------------------------------------- mixing and mastering

def loudest(x, span=0.03):
    """RMS of the loudest `span` seconds."""
    w = min(int(span * SR), len(x))
    c = np.concatenate([[0], np.cumsum(x ** 2)])
    return np.sqrt((c[w:] - c[:-w]).max() / w) + 1e-12


class Mix:
    def __init__(self, n):
        self.x = np.zeros(n)

    def add(self, layer, db):
        self.x += layer / loudest(layer) * 10 ** (db / 20)


def k_weighted(x):
    """ITU-R BS.1770 weighting: a shelf for the head and a high-pass for the ear's weak bass."""
    return filt(x, ("shelf", 1681.97, 0.7072, 4.0), ("high", 38.135, 0.5003))


def loudness(x):
    """(gated integrated loudness, loudest 400 ms), both in LUFS."""
    w, hop = int(0.4 * SR), int(0.1 * SR)
    y = k_weighted(np.concatenate([x, np.zeros(max(0, w - len(x)) + hop)])) ** 2
    c = np.concatenate([[0], np.cumsum(y)])
    a = np.arange(0, len(y) - w + 1, hop)
    p = (c[a + w] - c[a]) / w + 1e-15
    lufs = lambda v: -0.691 + 10 * np.log10(v)
    loud = p[lufs(p) > -70]
    if not len(loud):
        return -99.0, -99.0
    return lufs(loud[lufs(loud) > lufs(loud.mean()) - 10].mean()), lufs(p.max())


def limiter(x, ceiling, look=0.008):
    """Turns the gain down smoothly around peaks. Unlike clipping, it adds no fizz. The ceiling may change over time."""
    w = int(look * SR)
    need = np.minimum(1, ceiling / np.maximum(np.abs(x), 1e-9))
    pad = np.pad(need, w, constant_values=1.0)
    for step in 1 << np.arange(int(np.log2(w))):    # running minimum over 2w samples, by doubling
        pad = np.minimum(pad, np.concatenate([pad[step:], np.ones(step)]))
    m = 1 << int(np.log2(w))
    held = np.pad(pad, (m, m), constant_values=1.0)
    kernel = np.hanning(m + 2)[1:-1]
    smooth = np.convolve(held, kernel / kernel.sum(), "full")
    return x * np.minimum(smooth[w + m:w + m + len(x)], need)


def bright_level(x, split=800, w=96):
    """RMS above `split` Hz in steps of 2 ms, and the median of that over the 60 ms at both sides of each step."""
    y = filt(x, ("high", split), ("high", split))
    level = np.sqrt((y[:len(y) // w * w].reshape(-1, w) ** 2).mean(axis=1)) + 1e-9
    around = np.lib.stride_tricks.sliding_window_view(np.pad(level, 30, constant_values=np.nan), 61)
    return level, np.nanmedian(around, axis=1)


def settle(x, split, over=15, crest=14, w=96):
    """Holds the peaks above `split` Hz. Late in a sound no single pebble may leap out of the dust around it, and nowhere may
    one needle of a click force the limiter to turn down the whole blow."""
    deep = filt(filt(x, ("low", split))[::-1], ("low", split))[::-1]       # there and back: no phase shift, so the rest is exact
    level, around = bright_level(x, split)
    at = (np.arange(len(around)) + 0.5) * w
    top = np.maximum(np.interp(np.arange(len(x)), at, around), level.max() * 0.0005) * 10 ** (over / 20)
    free = np.interp(np.arange(len(x)) / len(x), [0.25, 0.4], [30, 0])      # the first part may crack as it likes
    top = np.minimum(top * 10 ** (free / 20), loudest(x - deep) * 10 ** (crest / 20))
    return deep + limiter(x - deep, top, look=0.003)


def master(x, target, fade, sharp=9, start=0.0005):
    """Clean ends, no DC, and the wanted loudness under the ceiling.

    Loudness is the mean of the integrated value and the loudest 400 ms (which is about 5 LU higher), so
    that neither the punch nor the length of the tail alone decides how loud a variant is made.
    `sharp` is how far a single peak may stand above the loudest 30 ms, in dB."""
    n = len(x)
    x = filt(x, ("high", 25), ("high", 18))
    for split in (160, 300, 800):
        x = settle(x, split, crest=sharp + 5)
    t = seconds(n)
    ends = np.minimum(1, t / start) * np.cos(np.pi / 2 * np.clip((t - (t[-1] - fade)) / (fade - 0.002), 0, 1)) ** 2
    lo, hi = -60.0, 60.0
    x = x / loudest(x)
    needle = db(np.abs(x).max()) - sharp      # single peaks far above the blow itself go first, within 2 ms,
    x = limiter(x, 10 ** (sharp / 20), look=0.002)  # so that the slow limiter need not turn down the whole blow for them
    for _ in range(18):
        gain = (lo + hi) / 2
        pushed = x * 10 ** (gain / 20)
        y = limiter(pushed, CEILING) * ends
        y -= ends * (y.sum() / ends.sum())
        lo, hi = (gain, hi) if np.mean(loudness(y)) < target + 2.5 else (lo, gain)
    y *= min(1, 10 ** (-1.1 / 20) / true_peak(y))
    return y, db(np.abs(pushed).max() / CEILING), needle


# ---------------------------------------------------------------- the recipes: each returns a raw mix
# In every impact the hard contact leads and the low thump follows some milliseconds later: that is what makes it a
# blow and not a boom.

def golem_step(rng, n, v):
    """A foot of stone, ten metres long: the heel breaks the street, the sole rolls down, grit settles."""
    p = [dict(roll=0.13, f0=74, f1=31, slap=3, crunch=-9, grit=-16, grind=-20, top=2600, decay=0.16),
         dict(roll=0.19, f0=66, f1=29, slap=2, crunch=-11, grit=-15, grind=-15, top=2000, decay=0.19),
         dict(roll=0.09, f0=80, f1=32, slap=3, crunch=-8, grit=-16, grind=-22, top=3200, decay=0.14),
         dict(roll=0.16, f0=70, f1=27, slap=2, crunch=-8.5, grit=-18, grind=-12, top=2300, decay=0.20),
         dict(roll=0.11, f0=78, f1=32, slap=3, crunch=-10, grit=-14, grind=-18, top=2900, decay=0.17)][v]
    t, m = seconds(n), Mix(n)
    roll = p["roll"]
    m.add(thump(rng, n, p["f0"], p["f1"], 0.07, p["decay"], attack=0.006, drive=0.9, start=0.007), -0.5)
    m.add(thump(rng, n, p["f0"] * 0.8, p["f1"] * 0.95, 0.09, p["decay"] * 1.2, attack=0.012, drive=0.9, start=roll), -9)
    m.add(body(rng, n, 55, 420, 0.12, 0.04), -8)
    m.add(body(rng, n, 85, 1000, 0.022, 0.012, attack=0.0008), p["slap"])
    m.add(body(rng, n, 500, 4500, 0.018, 0.007, attack=0.0004), p["slap"] - 9)
    m.add(body(rng, n, 60, 500, 0.12, 0.05, attack=0.008, start=roll), -11)
    # stone and asphalt crushed under the heel, then under the ball of the foot: a bed of grains, and the cracks in it
    press = (np.exp(-t / 0.05) + 0.5 * hit_env(t, 0.015, 0.09, roll)) * wander(rng, n, 45, 0.6)
    m.add(crunch(rng, n, 5000 * press, 130, p["top"] * 1.5, weight=0.8), p["crunch"] - 5)
    m.add(crunch(rng, n, 420 * press, 70, 700, weight=0.5), p["crunch"] - 3)
    m.add(breaks(rng, n, 0.001, 0.11, 60, 4, 220, p["top"]), p["crunch"] + 5)
    m.add(breaks(rng, n, roll, 0.09, 32, 3, 220, p["top"]), p["crunch"] - 0.5)
    # the ankle: rock turning on rock
    m.add(friction(rng, n, swell(t, 0.03, roll + 0.12, roll + 0.55), 900, 90, 900, ring=0.9), p["grind"])
    # settling
    m.add(falling(rng, n, 46, 0.16, 0.38, 260, 3600), p["grit"])
    m.add(crunch(rng, n, 1600 * hit_env(t, 0.08, 0.45, 0.1), 700, 6000, weight=0.5, ring=0.7), p["grit"] - 6)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 500, 2600 * np.exp(-s) + 300, 1.5)) * hit_env(t, 0.09, 0.36, 0.03), -32)
    m.add(rumble(rng, n, 27, 80, 0.5), -12)
    return street(rng, m.x, 0.24)


def fenrir_step(rng, n, v):
    """A paw as big as a lorry, but a hunter's paw: a padded thump, claws biting and scraping."""
    p = [dict(f0=98, f1=44, pad=-3, tick=-9, scrape=-8, long=0.13, at=0.045),
         dict(f0=90, f1=40, pad=-2, tick=-12, scrape=-10, long=0.10, at=0.06),
         dict(f0=106, f1=47, pad=-4, tick=-8, scrape=-7, long=0.18, at=0.035),
         dict(f0=94, f1=42, pad=-2, tick=-10, scrape=-9, long=0.24, at=0.07),
         dict(f0=101, f1=45, pad=-3, tick=-7, scrape=-9, long=0.12, at=0.03)][v]
    t, m = seconds(n), Mix(n)
    m.add(thump(rng, n, p["f0"], p["f1"], 0.035, 0.062, attack=0.004, drive=1.2), 0)
    m.add(body(rng, n, 70, 340, 0.06, 0.03, attack=0.004), p["pad"])
    m.add(body(rng, n, 150, 900, 0.05, 0.022, attack=0.003, start=0.006), p["pad"] - 6)
    # four claws, never at the same moment
    claws = np.sort(rng.uniform(0.001, 0.05, 4))
    claws[0] = 0.001
    m.add(stones(rng, n, claws, rng.uniform(0.5, 1, 4), rng.uniform(420, 1250, 4), 0.8), p["tick"])
    for k in range(3):
        a = p["at"] + k * rng.uniform(0.004, 0.02)
        speed = swell(t, a, a + 0.03, a + p["long"] * rng.uniform(0.8, 1.2))
        m.add(friction(rng, n, speed, 2600, 380, 4200, ring=0.7), p["scrape"] - 4)
        m.add(painted_noise(rng, n, lambda s, f, c=rng.uniform(900, 1500): band(f, c * 0.7, c * 1.6, 2), 1024)
              * speed * wander(rng, n, 90, 0.7), p["scrape"] - 9)
    m.add(crunch(rng, n, 1500 * hit_env(t, 0.01, 0.06), 300, 3500), -15)
    m.add(falling(rng, n, 12, p["at"] + 0.05, 0.12, 700, 4500), -24)
    m.add(rumble(rng, n, 32, 95, 0.13, attack=0.02), -18)
    return street(rng, m.x, 0.2, near=0.04, far=0.2, taps=6, tail=0.22)


def air(rng, n, speed, lo, hi, width=0.9, flutter=0.35, gusts=16):
    """Turbulence behind a moving limb: pitch and strength follow its speed."""
    def gain(t, f):
        v = np.interp(t * SR, np.arange(n), speed)
        c = lo * (hi / lo) ** v
        return np.exp(-0.5 * (np.log2(np.maximum(f, 5) / c) / width) ** 2) * (c / np.maximum(f, 20)) ** 0.4
    s = painted_noise(rng, n, gain, 1024 if n < SR * 0.6 else 2048)
    return s * speed ** 1.6 * wander(rng, n, gusts, flutter)


# Every variant of a swing is loudest at this moment, so that a random pick always fits the animation.
CUE = {"Golem_Swing": 0.50, "Fenrir_Swing": 0.18}
PRE = 0.2       # swings are made with this much extra at the front, and cut to the cue


def loudest_at(x):
    """The middle of the loudest 20 ms, in seconds."""
    w = int(0.02 * SR)
    c = np.concatenate([[0], np.cumsum(x ** 2)])
    return (np.argmax(c[w:] - c[:-w]) + w / 2) / SR


def cut_to_cue(x, n, cue):
    begin = int((loudest_at(filt(x, ("high", 25), ("high", 18))) - cue) * SR)
    assert 0 <= begin <= len(x) - n, "the loudest moment is too far from the cue"
    return x[begin:begin + n]


def golem_swing(rng, size, v):
    """Tonnes of arm pushing air; the rocks of the shoulder and elbow grind."""
    p = [dict(rise=0.62, fall=0.62, sharp=1.2, hi=230, grind=-9), dict(rise=0.75, fall=0.80, sharp=1.0, hi=180, grind=-6),
         dict(rise=0.50, fall=0.50, sharp=1.5, hi=270, grind=-10)][v]
    n = size + int(2 * PRE * SR)
    t, m = seconds(n), Mix(n)
    a = PRE + CUE["Golem_Swing"]
    speed = 0.13 + 0.87 * swell(t, a - p["rise"], a, a + p["fall"], p["sharp"])
    m.add(air(rng, n, speed, 45, p["hi"], 0.95, 0.25), 0)
    m.add(air(rng, n, speed, 28, 70, 0.55, 0.2, 9), 2.5)
    m.add(air(rng, n, speed, 200, p["hi"] * 4.5, 0.9, 0.5, 30), -9)
    m.add(friction(rng, n, 0.12 + 0.88 * swell(t, a - 0.6, a - 0.17, a + 0.15), 700, 110, 1100, ring=0.9, spread=0.35), p["grind"] - 1)
    m.add(friction(rng, n, swell(t, a - 0.12, a + 0.2, a + p["fall"]), 500, 120, 1300, ring=0.9, spread=0.35), p["grind"] - 3)
    m.add(falling(rng, n, 9, a, 0.2, 500, 3000), -21)
    return cut_to_cue(street(rng, m.x, 0.15, tail=0.2), size, CUE["Golem_Swing"])


def fenrir_swing(rng, size, v):
    """A fast forepaw: a sharper whoosh with claws tearing the air."""
    p = [dict(rise=0.21, fall=0.24, sharp=1.2, hi=520, tear=-9, late=0.01), dict(rise=0.25, fall=0.31, sharp=1.0, hi=460, tear=-8, late=0.03),
         dict(rise=0.17, fall=0.19, sharp=1.5, hi=640, tear=-8, late=-0.02)][v]
    n = size + int(2 * PRE * SR)
    t, m = seconds(n), Mix(n)
    a = PRE + CUE["Fenrir_Swing"]
    speed = 0.16 + 0.84 * swell(t, a - p["rise"], a, a + p["fall"], p["sharp"])
    m.add(air(rng, n, speed, 90, p["hi"], 0.85, 0.3, 26), 0)
    m.add(air(rng, n, speed, 42, 92, 0.5, 0.2, 12), 3.5)
    for k in range(3):      # claws: narrower, one after another
        c = a + p["late"] + (k - 1) * 0.035 + rng.uniform(-0.012, 0.012)
        m.add(air(rng, n, 0.04 + 0.96 * swell(t, c - 0.11, c, c + 0.11), 500, rng.uniform(1300, 2300), 0.5, 0.5, 60), p["tear"] - 4)
    return cut_to_cue(street(rng, m.x, 0.12, near=0.03, far=0.12, taps=5, tail=0.12), size, CUE["Fenrir_Swing"])


def hit_light(rng, n, v):
    """One blow: stone on stone, stone on flesh, or claw on stone."""
    p = [dict(f0=125, f1=46, slap=1, crack=-3, crunch=-10, hi=1500),
         dict(f0=105, f1=41, slap=2, crack=-10, crunch=-14, hi=900),
         dict(f0=140, f1=50, slap=1, crack=-2, crunch=-8, hi=2100)][v]
    t, m = seconds(n), Mix(n)
    m.add(thump(rng, n, p["f0"], p["f1"], 0.035, 0.085, attack=0.003, drive=1.1, start=0.005), 0.5)
    m.add(body(rng, n, 70, 420, 0.08, 0.035, attack=0.001), -7)
    m.add(body(rng, n, 100, p["hi"], 0.022, 0.012, attack=0.0006), p["slap"])
    m.add(body(rng, n, 250, p["hi"] * 2, 0.018, 0.008, attack=0.0003), p["slap"] - 6)
    knocks = np.array([0.0005, 0.004, 0.011, 0.024, 0.041]) * rng.uniform(0.8, 1.3, 5)
    m.add(stones(rng, n, knocks, [1, 0.8, 0.7, 0.45, 0.35], rng.uniform(210, 800, 5), 0.9), p["crack"])
    m.add(crunch(rng, n, 4000 * np.exp(-t / 0.05) * wander(rng, n, 50, 0.6), 160, 4200), p["crunch"] - 3)
    m.add(breaks(rng, n, 0.0005, 0.12, 48, 4, 260, p["hi"] * 1.6), p["crunch"] + 5)
    m.add(falling(rng, n, 24, 0.09, 0.17, 380, 4000), -20)
    m.add(rumble(rng, n, 30, 85, 0.2, 0.02), -14)
    return street(rng, m.x, 0.24, tail=0.3)


def hit_heavy(rng, n, v):
    """The blow that ends a fight: a crack, one breath in which the sound is sucked away, and then the boom rolls through the city."""
    p = [dict(gap=0.060, dip=0.034, floor=-20, f0=62, f1=27, crack=-4, rubble=-13),
         dict(gap=0.080, dip=0.044, floor=-23, f0=55, f1=25, crack=-7, rubble=-14),
         dict(gap=0.050, dip=0.027, floor=-18, f0=70, f1=29, crack=-2, rubble=-11)][v]
    t = seconds(n)
    first = Mix(n)
    first.add(thump(rng, n, 150, 52, 0.03, 0.07, attack=0.002, drive=1.4, start=0.003), 0)
    first.add(body(rng, n, 90, 2400, 0.04, 0.016, attack=0.0004), 0)
    knocks = np.array([0.0005, 0.006, 0.013, 0.022, 0.034])
    first.add(stones(rng, n, knocks, [1, 0.8, 0.9, 0.6, 0.5], rng.uniform(170, 700, 5), 0.8), p["crack"])
    first.add(crunch(rng, n, 7000 * np.exp(-t / 0.03), 150, 5000), -9)
    first.add(breaks(rng, n, 0.0005, 0.05, 45, 3, 250, 3000), -2)
    # The pressure wave seems to suck the sound away: the highs go first and the lows last, as if a door closed. A
    # faint low breath and some dust remain, so that it is a held breath and not a hole in the recording.
    gap, b = p["gap"], p["gap"] + p["dip"]
    below, sucked = np.zeros(n), np.zeros(n)
    for edge, early in ((160, 0), (700, 0.008), (2500, 0.016), (20000, 0.024)):
        upto = filt(first.x, ("low", edge, 0.5)) if edge < 20000 else first.x
        sucked += (upto - below) * (0.03 + 0.97 / (1 + np.exp(np.minimum((t - gap + 0.005 + early) / 0.004, 50))))
        below = upto
    held = np.clip((t - gap + 0.03) / 0.03, 0, 1) * np.where(t < b, 1, np.exp(-(t - b) / 0.02))
    breath = Mix(n)
    breath.add(painted_noise(rng, n, lambda s, f: band(f, 45, 115, 3), 4096) * held, p["floor"] + 5)
    breath.add(crunch(rng, n, 2500 * held + 1e-3, 350, 2600), p["floor"] - 1)
    # then the boom, from low to lower
    m = Mix(n)
    m.add(thump(rng, n, p["f0"] * 1.25, p["f1"], 0.13, 0.27, attack=0.010, drive=1.4, start=b + 0.004), 0)
    m.add(thump(rng, n, p["f0"] * 1.9, p["f1"] * 1.7, 0.10, 0.15, attack=0.007, drive=1.2, start=b + 0.004), -5)
    m.add(body(rng, n, 60, 750, 0.26, 0.07, attack=0.003, start=b), -4)
    m.add(body(rng, n, 120, 2600, 0.03, 0.02, attack=0.001, start=b), -1)
    roar = hit_env(t, 0.006, 0.16, b) * wander(rng, n, 35, 0.6)
    m.add(crunch(rng, n, 4500 * roar, 110, 3600, weight=0.8), -11)
    m.add(breaks(rng, n, b, 0.24, 90, 6, 180, 2400), -4)
    m.add(rumble(rng, n, 26, 80, 0.95, 0.05, b), -8)
    m.add(falling(rng, n, 85, b + 0.2, 0.7, 150, 3400), p["rubble"])
    m.add(crunch(rng, n, 1100 * hit_env(t, 0.2, 0.8, b), 600, 5000, weight=0.5), p["rubble"] - 8)
    m.add(painted_noise(rng, n, lambda s, f: band(f, 350, 2000 * np.exp(-s / 2), 1.4)) * hit_env(t, 0.1, 0.65, b), -29)
    open_ = 1 / (1 + np.exp(np.clip(-(t - b + 0.004) / 0.002, -50, 50)))
    return sucked + breath.x + street(rng, m.x, 0.28, far=0.5, taps=11, tail=1.0) * open_


def shockwave(rng, n, v):
    """The front leaves at full force and runs down the street; what it passes rattles, ever farther away."""
    t, m = seconds(n), Mix(n)
    m.add(thump(rng, n, 80, 28, 0.11, 0.24, attack=0.005, drive=1.0, start=0.006), 1)
    m.add(body(rng, n, 70, 700, 0.15, 0.04, attack=0.0008), -8)
    m.add(body(rng, n, 100, 2600, 0.022, 0.010, attack=0.0005), 1)
    m.add(breaks(rng, n, 0.001, 0.25, 70, 6, 200, 2500), -2)
    front = painted_noise(rng, n, lambda s, f: band(f, 38, 160 + 900 * np.exp(-s / 0.4), 1.6) * (90 / np.maximum(f, 45)) ** 0.6)
    m.add(front * np.exp(-t / 0.9) * wander(rng, n, 13, 0.3), -12)
    m.add(rumble(rng, n, 27, 85, 1.0, 0.03), -7)
    # the road surface bursting along the way: bigger pieces heard near, only the dull part from afar
    tear = np.exp(-t / 0.5) * wander(rng, n, 16, 0.8)
    m.add(crunch(rng, n, 1700 * tear, 120, 3000, weight=0.75), -14)

    def passed(count, first, last, jitter):
        """When the front reaches each of the things along the street, and how loud and how bright they still are."""
        at = first + (last - first) * ((np.arange(count) + rng.uniform(0, jitter, count)) / count) ** 1.1
        return zip(at, 1 / (1 + 1.1 * at), 8000 / (1 + 1.5 * at))

    # parked cars: the front jolts each one, then a loose panel rattles, ever slower
    far = np.zeros(n)
    for at, near, bright in passed(8, 0.14, 2.5, 0.7):
        times, gap, a = [at], 1 / rng.uniform(20, 28), at
        while a < at + rng.uniform(0.35, 0.65):
            a += gap * rng.uniform(0.7, 1.35)
            gap *= rng.uniform(1.02, 1.13)
            times.append(a)
        times = np.array(times)
        fade = np.exp(-(times - at) / 0.24) * rng.uniform(0.35, 1, len(times))
        fade[0] = 1.3
        sheet = np.sort(150 * 8 ** rng.uniform(0, 1, 20))       # 150-1200 Hz
        car = modes(rng, n, times, fade, sheet, rng.uniform(22, 50, 20), 0.35, 0.03)
        car += 1.1 * stones(rng, n, times, fade, rng.uniform(700, 2400, len(times)), 1.2)      # the edge that knocks
        far += filt(car, ("low", bright)) * near * rng.uniform(0.6, 1)
    m.add(far, -5)
    # window panes: each shivers in its frame in a few irregular clusters
    glass = np.zeros(n)
    for at, near, bright in passed(17, 0.07, 2.8, 0.95):
        pane = 2000 * 3.2 ** rng.uniform(0, 1, 16)              # 2-6.4 kHz
        shivers = [at + d + np.cumsum(rng.exponential(0.016, rng.integers(3, 9))) for d in np.append(0, rng.uniform(0.06, 0.3, rng.integers(0, 3)))]
        times = np.concatenate(shivers)
        force = np.exp(-(times - at) / 0.16) * rng.uniform(0.25, 1, len(times))
        glass += filt(modes(rng, n, times, force, pane, rng.uniform(60, 200, 16), 0.13, 0.02), ("low", bright)) * near * rng.uniform(0.35, 1)
    m.add(glass, -10)
    m.add(falling(rng, n, 60, 0.35, 0.75, 300, 3500), -20)
    return street(rng, m.x, 0.24, near=0.06, far=0.6, taps=12, tail=0.8)


def crash(rng, n, v):
    """Thrown into a building: the slam, floors giving way one after another, and the rubble coming down."""
    p = [dict(slabs=(0.24, 0.52, 0.93), f0=76, glass=-20, rain=0.75), dict(slabs=(0.33, 0.61, 0.82, 1.35), f0=68, glass=-23, rain=0.9),
         dict(slabs=(0.17, 0.44, 1.12), f0=84, glass=-18, rain=0.65)][v]
    t, m = seconds(n), Mix(n)
    m.add(thump(rng, n, p["f0"] * 1.3, 30, 0.07, 0.19, attack=0.005, drive=0.9, start=0.007), 1.5)
    m.add(body(rng, n, 65, 600, 0.18, 0.04, attack=0.0008), -8)
    m.add(body(rng, n, 90, 1800, 0.022, 0.012, attack=0.0005), 4)
    m.add(stones(rng, n, [0.0005, 0.008, 0.019, 0.037, 0.06], [1, 0.9, 0.7, 0.6, 0.4], rng.uniform(150, 620, 5), 0.8), -2)
    m.add(breaks(rng, n, 0.0005, 0.17, 65, 5, 200, 2600), -1)
    breaking = np.exp(-t / 0.08)
    for k, at in enumerate(p["slabs"]):     # each floor: a lower thud and a new burst of breaking concrete
        soft = 0.8 ** (k + 1)
        breaking = breaking + soft * hit_env(t, 0.012, rng.uniform(0.08, 0.16), at)
        m.add(thump(rng, n, rng.uniform(62, 88), rng.uniform(28, 36), 0.07, 0.15, attack=0.005, drive=1.1, start=at), -5 - 2 * k)
        m.add(body(rng, n, 70, 900, 0.16, 0.05, attack=0.003, start=at), -7 - 2 * k)
        m.add(breaks(rng, n, at, 0.15, 50, 4, 170, 2200), -6 - 1.5 * k)
    breaking = breaking * wander(rng, n, 32, 0.7)
    m.add(crunch(rng, n, 5000 * breaking, 120, 4200, weight=0.8), -13)
    m.add(crunch(rng, n, 380 * breaking, 65, 600, weight=0.5), -10)
    # falling rubble: slabs, blocks, gravel
    m.add(falling(rng, n, 26, 0.45, p["rain"], 60, 300, weight=0.5, ring=0.8, bounce=0.35), -5.5)
    m.add(falling(rng, n, 150, 0.4, p["rain"], 200, 3200), -9)
    m.add(crunch(rng, n, 2000 * hit_env(t, 0.25, 0.9, 0.2) * wander(rng, n, 9, 0.5), 450, 5000, weight=0.55), -17)
    m.add(filt(crunch(rng, n, 1300 * hit_env(t, 0.01, 0.16, 0.02), 1500, 6500, weight=0.4, ring=2), ("low", 6000)), p["glass"])
    m.add(painted_noise(rng, n, lambda s, f: band(f, 350, 2200 * np.exp(-s / 2), 1.4)) * hit_env(t, 0.2, 0.8, 0.1), -26)
    m.add(rumble(rng, n, 27, 85, 0.9), -9)
    return street(rng, m.x, 0.24, far=0.45, taps=10, tail=0.7)


def land(rng, n, v):
    """A whole body hits the street, then skids through it until it lies still."""
    p = [dict(second=0.15, skid=1.5, f0=70, slow=0.8, gouges=6), dict(second=0.23, skid=1.9, f0=62, slow=0.65, gouges=8)][v]
    t, m = seconds(n), Mix(n)
    m.add(thump(rng, n, p["f0"] * 1.25, 28, 0.08, 0.19, attack=0.006, drive=0.9, start=0.007), 0)
    m.add(thump(rng, n, p["f0"], 30, 0.08, 0.16, attack=0.007, drive=1.1, start=p["second"]), -6)
    m.add(body(rng, n, 60, 500, 0.18, 0.04, attack=0.001), -8)
    m.add(body(rng, n, 85, 1500, 0.022, 0.012, attack=0.0006), 4)
    m.add(body(rng, n, 60, 800, 0.18, 0.06, attack=0.006, start=p["second"]), -7)
    m.add(crunch(rng, n, 4500 * (np.exp(-t / 0.08) + 0.7 * hit_env(t, 0.01, 0.1, p["second"])) * wander(rng, n, 40, 0.6), 120, 3800), -14)
    m.add(breaks(rng, n, 0.0005, 0.13, 70, 5, 200, 2300), -3)
    m.add(breaks(rng, n, p["second"], 0.13, 50, 4, 180, 2000), -6)
    # the skid: slabs of hide or stone catching on the asphalt and tearing loose, slower and slower
    a = p["second"] * 0.7
    u = np.clip((t - a) / p["skid"], 0, 1)
    speed = np.clip(np.clip((t - a) / 0.07, 0, 1) * (1 - u) ** p["slow"] * np.clip(wander(rng, n, 9, 0.28), 0, 1.3), 0, 1)
    gate = chatter(rng, n, speed, 7, 24)
    m.add(friction(rng, n, speed, 750, 120, 3000, ring=1.0, spread=0.9) * gate, -5)
    m.add(friction(rng, n, speed, 160, 60, 420, ring=0.9, weight=0.4) * (0.4 + 0.6 * gate), -8)
    drag = painted_noise(rng, n, lambda s, f: band(f, 70, 200 + 1100 * np.interp(s * SR, np.arange(n), speed), 1.6)
                         * (120 / np.maximum(f, 60)) ** 0.4)
    m.add(drag * speed ** 0.7 * gate, -16)
    for k in range(p["gouges"]):            # and now and then something big digs in
        at = a + p["skid"] * (0.12 + 0.78 * (k + rng.uniform(0, 0.8)) / p["gouges"])
        force = 20 * np.log10(0.25 + 0.75 * speed[int(at * SR)])
        m.add(breaks(rng, n, at, 0.05, 14, 2, 140, 1500), force - rng.uniform(7, 11))
        m.add(body(rng, n, 60, 500, 0.07, 0.03, attack=0.002, start=at), force - rng.uniform(9, 13))
    m.add(falling(rng, n, 80, 0.3, 0.6, 220, 3500), -17)
    m.add(rumble(rng, n, 27, 80, 0.7), -11)
    return street(rng, m.x, 0.22, tail=0.5)


def bite(rng, n, v):
    """Jaws longer than a bus: air drawn in, the teeth meet, breath pressed out between them."""
    p = [dict(at=0.050, low=300, hard=1500, breath=-10, f0=130), dict(at=0.060, low=240, hard=1150, breath=-8, f0=112),
         dict(at=0.045, low=370, hard=1700, breath=-11, f0=135)][v]
    t, m = seconds(n), Mix(n)
    at = p["at"]
    m.add(painted_noise(rng, n, lambda s, f: band(f, 180, 500 + 1500 * min(s / at, 1), 1.8), 1024)
          * (0.15 + 0.85 * np.clip(t / at, 0, 1) ** 2) * np.where(t < at, 1, np.exp(-(t - at) / 0.006)), -13)
    m.add(thump(rng, n, p["f0"], 46, 0.03, 0.05, attack=0.002, drive=1.2, start=at + 0.002), 1.5)
    m.add(body(rng, n, 110, 900, 0.05, 0.02, attack=0.0006, start=at), -6)
    jaw = at + np.array([0, 0.004, 0.009])          # bone under the teeth
    m.add(stones(rng, n, jaw, [1, 0.35, 0.3], p["low"] * np.array([1, 1.7, 1.25]) * rng.uniform(0.9, 1.1, 3), 1.1), -3)
    # the teeth themselves: hard and short, the first one by far the strongest
    teeth = at + np.concatenate([[0.0002], np.sort(rng.uniform(0.003, 0.022, 4))])
    m.add(stones(rng, n, teeth, [1, 0.27, 0.24, 0.2, 0.17], p["hard"] * np.array([1, 0.72, 1.4, 1.65, 1.2]) * rng.uniform(0.93, 1.07, 5), 1.9), 1)
    m.add(stones(rng, n, teeth, [1, 0.27, 0.24, 0.2, 0.17], p["hard"] * rng.uniform(1.2, 1.7, 5), 1.5), -5)
    m.add(body(rng, n, 900, 3800, 0.007, 0.004, attack=0.0002, start=at), -5)
    # the breath: throat resonances and a wet flutter
    breath = painted_noise(rng, n, lambda s, f: band(f, 220, 2600, 1.6) * (0.35 + sum(np.exp(-0.5 * (np.log2(np.maximum(f, 5) / c) / 0.22) ** 2)
                           for c in (330, 820, 1750))) * (400 / np.maximum(f, 200)) ** 0.5, 1024)
    m.add(breath * hit_env(t, 0.02, 0.085, at + 0.02) * wander(rng, n, 38, 0.35), p["breath"])
    m.add(rumble(rng, n, 38, 110, 0.09, 0.01, at), -17)
    return street(rng, filt(m.x, ("low", 6000)), 0.18, near=0.03, far=0.14, taps=5, tail=0.13)


# name: (recipe, length of each variant in seconds, loudness, final fade in seconds)
# The loudness is in LUFS; master() puts the mean of the integrated value and the loudest 400 ms 2.5 above it.
SOUNDS = {
    "Golem_Step": (golem_step, (2.0, 2.2, 1.8, 2.1, 2.3), -23.5, 0.7),
    "Fenrir_Step": (fenrir_step, (0.85, 0.8, 0.95, 1.0, 0.9), -26.5, 0.3),
    "Golem_Swing": (golem_swing, (1.1, 1.25, 1.0), -25, 0.25),
    "Fenrir_Swing": (fenrir_swing, (0.42, 0.48, 0.37), -26, 0.1),
    "Hit_Light": (hit_light, (1.0, 0.95, 1.1), -24.5, 0.35),
    "Hit_Heavy": (hit_heavy, (3.0, 3.3, 2.8), -22.5, 1.0),
    "Wave": (shockwave, (3.7,), -23, 1.2),
    "Crash": (crash, (3.6, 3.9, 3.4), -23.5, 1.0),
    "Land": (land, (2.5, 2.8), -23.5, 0.8),
    "Bite": (bite, (0.42, 0.47, 0.38), -27, 0.12),
}
LENGTHS = {"Golem_Step": (1.6, 2.4), "Fenrir_Step": (0.7, 1.1), "Golem_Swing": (0.9, 1.3), "Fenrir_Swing": (0.35, 0.5),
           "Hit_Light": (0.8, 1.2), "Hit_Heavy": (2.5, 3.5), "Wave": (3, 4), "Crash": (3, 4), "Land": (2, 3), "Bite": (0.3, 0.5)}


def file_names(family):
    count = len(SOUNDS[family][1])
    return [f"S_{family}.wav"] if count == 1 else [f"S_{family}_{v + 1}.wav" for v in range(count)]


def write_wav(path, x):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(np.round(x * 32767).astype("<i2").tobytes())


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        form = (w.getframerate(), w.getsampwidth(), w.getnchannels())
        return np.frombuffer(w.readframes(w.getnframes()), "<i2") / 32768, form


# ---------------------------------------------------------------- the check

def db(v):
    return 20 * np.log10(max(v, 1e-9))


def spectrum(x):
    size = fft_size(len(x) * 2)
    return np.fft.rfftfreq(size, 1 / SR), np.abs(np.fft.rfft(x, size)) ** 2


def true_peak(x):
    size = fft_size(len(x) + 4096)
    return np.abs(np.fft.irfft(np.fft.rfft(x, size), size * 4) * 4).max()


def profile(x, moments=(0.0, 0.05, 0.1, 0.2, 0.4, 0.8, 1.6, 2.4)):
    """RMS of 40 ms from each moment on, in dB under the loudest 40 ms: shows punch, dips and the tail."""
    top, w = loudest(x, 0.04), int(0.04 * SR)
    return [db(np.sqrt((x[a:a + w] ** 2).mean()) / top) for a in (int(m * SR) for m in moments) if a + w <= len(x)]


def centroid(x):
    f, p = spectrum(x * np.hanning(len(x) + 2)[1:-1])
    return (f * p).sum() / (p.sum() + 1e-20)


def tone(x):
    """How far the strongest narrow line above 120 Hz stands out from its surroundings, in dB. Beeps are 20 and more."""
    size = min(8192, len(x))
    frames = [x[a:a + size] * np.hanning(size) for a in range(0, len(x) - size + 1, size // 4)]
    p = np.mean([np.abs(np.fft.rfft(s)) ** 2 for s in frames], axis=0)
    f = np.fft.rfftfreq(size, 1 / SR)
    worst = 0
    for k in np.flatnonzero((f > 120) & (f < 6000)):
        near = p[int(k / 1.19):int(k * 1.19) + 2]
        worst = max(worst, 10 * np.log10(p[k] / np.median(near)))
    return worst


def picture(x, bins=48, slots=40):
    """A coarse log spectrogram without its mean level, to compare two variants by."""
    size = 2048
    pad = np.concatenate([x, np.zeros(size)])
    edges = np.geomspace(30, 12000, bins + 1) / SR * size
    rows = []
    for a in np.linspace(0, len(x) - 1, slots).astype(int):
        p = np.concatenate([[0], np.cumsum(np.abs(np.fft.rfft(pad[a:a + size] * np.hanning(size))) ** 2)])
        rows.append(np.interp(edges[1:], np.arange(len(p)), p) - np.interp(edges[:-1], np.arange(len(p)), p))
    d = np.maximum(10 * np.log10(np.array(rows) + 1e-9), -70)
    return d - d.mean()


def loop(x):
    """Strongest repetition in the loudness curve at 0.08-0.7 s, 0 to 1. Something that audibly loops is above 0.6."""
    w = int(0.005 * SR)
    curve = np.log(np.sqrt((x[:len(x) // w * w].reshape(-1, w) ** 2).mean(axis=1)) + 1e-4)
    curve = curve - np.convolve(np.pad(curve, 20, mode="edge"), np.ones(41) / 41, "valid")
    curve = curve[:int(len(curve) * 0.8)]
    lags = range(16, min(140, len(curve) // 2))
    return max((np.corrcoef(curve[:-k], curve[k:])[0, 1] for k in lags), default=0)


def lone(x):
    """How far a single 2 ms burst leaps out of the 120 ms around it, in dB, in the last 60 % of the sound, and where.

    Above 300 and above 800 Hz; what is below -62 dBFS is not heard any more and does not count."""
    worst, where = 0.0, 0.0
    for split in (300, 800):
        level, around = bright_level(x, split)
        ratio = np.where((level > 10 ** (-62 / 20)) & (np.arange(len(level)) > 0.4 * len(level)), level / around, 1)
        if db(ratio.max()) > worst:
            worst, where = db(ratio.max()), np.argmax(ratio) * 0.002
    return worst, where


def lead(x):
    """How much louder the loudest 20 ms of the first 35 ms are than the 100 ms after 40 ms: a blow leads, a boom swells."""
    return db(loudest(x[:int(0.035 * SR)], 0.02) / np.sqrt((x[int(0.04 * SR):int(0.14 * SR)] ** 2).mean()))


def grain(x, begin, end):
    """Kurtosis of 1-4 kHz over 20 ms windows: 2.9 is plain noise (surf, static), separate cracks are 4 and more."""
    y = filt(x, ("high", 1000), ("high", 1000), ("low", 4000), ("low", 4000))[int(begin * SR):int(end * SR)]
    y = y[:len(y) // 960 * 960].reshape(-1, 960)
    return ((y ** 4).mean(axis=1) / ((y ** 2).mean(axis=1) ** 2 + 1e-20)).mean()


def dip(x):
    """Depth in dB of the quietest 15 ms in the first 0.2 s against the quieter of its two sides, its moment in ms, and
    for how many ms the level (in steps of 5 ms) stays more than 15 dB under the loudest one."""
    w = int(0.005 * SR)
    curve = np.array([loudest(x[a:a + 3 * w], 0.015) for a in range(0, int(0.3 * SR), w)])
    k = 4 + np.argmin(curve[4:40])
    fine = np.sqrt((x[:40 * w].reshape(-1, w) ** 2).mean(axis=1))
    return db(min(curve[:k].max(), curve[k:].max()) / curve[k]), k * 5, 5 * int((fine < fine.max() * 10 ** (-15 / 20)).sum())


def check(families):
    """Prints the measurements of every file and returns the list of broken rules."""
    bad = []
    print(f"{'file':22}{'sec':>5} {'peak':>5} {'true':>5} {'LUFS':>6} {'max':>6} {'small':>6} | {'<90':>4}{'-300':>5}{'-3k':>5}{'>3k':>5} |"
          f" {'centroid Hz at 0-50 / -150 / -400 / -1000 / rest ms':52}| {'DC':>8} {'ms':>4} {'tone':>4} {'loop':>4}")
    for family in families:
        loud, pictures = [], []
        for name in file_names(family):
            path = OUT / name
            if not path.exists():
                bad.append(f"{name}: missing")
                continue
            x, form = read_wav(path)
            f, p = spectrum(x)
            share = [100 * p[(f >= a) & (f < b)].sum() / p.sum() for a, b in ((0, 90), (90, 300), (300, 3000), (3000, SR))]
            edges = [int(s * SR) for s in (0, 0.05, 0.15, 0.4, 1.0, 9)]
            curve = [f"{centroid(x[a:b]):.0f}" if len(x[a:b]) > 960 else "-" for a, b in zip(edges, edges[1:])]
            lufs, top = loudness(x)
            small = loudness(filt(x, ("high", 220), ("high", 220)))[1]    # what a phone or laptop speaker keeps
            delay = np.argmax(np.abs(x) > 0.001) / SR * 1000
            peak, tp, length, line = np.abs(x).max(), true_peak(x), len(x) / SR, tone(x)
            again = loop(x)
            print(f"{name:22}{length:5.2f} {db(peak):5.1f} {db(tp):5.1f} {lufs:6.1f} {top:6.1f} {small:6.1f} |"
                  + f"{share[0]:4.0f}{share[1]:5.0f}{share[2]:5.0f}{share[3]:5.1f} | {' / '.join(curve):52}| {x.mean():8.1e} {delay:4.1f} {line:4.0f} {again:4.2f}")
            print(f"{'':22}      level at 0, 50, 100, 200, 400, 800, 1600, 2400 ms: " + " ".join(f"{v:.0f}" for v in profile(x)))
            leap, at = lone(x)
            text = f"strongest lone burst late: {leap:.0f} dB at {at:.2f} s; grain in the first 200 ms {grain(x, 0, 0.2):.1f}"
            if family in CUE:
                text += f"; loudest at {loudest_at(x):.3f} s"
                if abs(loudest_at(x) - CUE[family]) > 0.02:
                    bad.append(f"{name}: loudest at {loudest_at(x):.3f} s, not at {CUE[family]}")
            elif family != "Bite":
                text += f"; the attack leads by {lead(x):.1f} dB"
                if lead(x) < 3:
                    bad.append(f"{name}: the attack leads by only {lead(x):.1f} dB")
            if family == "Land":
                text += f"; grain of the skid {grain(x, 0.25, 1.25):.1f}"
                if grain(x, 0.25, 1.25) < 4:
                    bad.append(f"{name}: the skid hisses")
            print(f"{'':28}{text}")
            loud.append((lufs, top))
            pictures.append(picture(x))
            if family == "Hit_Heavy":
                depth, moment, span = dip(x)
                print(f"{'':22}      the dip before the boom: {depth:.0f} dB deep at {moment} ms, {span} ms long")
                if not (14 <= depth <= 28 and 20 <= span <= 60):
                    bad.append(f"{name}: the dip before the boom is missing, or a hole")
            lo, hi = LENGTHS[family]
            for ok, what in ((form == (SR, 2, 1), f"format {form}"), (lo <= length <= hi, f"length {length:.2f}"),
                             (db(tp) <= -1, f"peak {db(tp):.2f}"), (abs(x.mean()) < 1e-4, "DC"), (delay < 2, f"starts after {delay:.1f} ms"),
                             (abs(x[0]) < 0.003 and not x[-48:].any(), "ends are not zero"), (share[2] > 2, "too little for small speakers"),
                             (small > lufs - 14, "too quiet on small speakers"), (leap < 17, f"a lone burst of {leap:.0f} dB at {at:.2f} s"), (line < 17, f"a tone stands out by {line:.0f} dB"),
                             (again < 0.6, "it repeats itself")):
                if not ok:
                    bad.append(f"{name}: {what}")
        if len(loud) > 1:
            a, b = np.ptp(np.array(loud), axis=0)
            away = [np.sqrt(((p - q) ** 2).mean()) for i, p in enumerate(pictures) for q in pictures[:i]]
            print(f"{'':22}variants: loudness within {a:.2f} LU, loudest moment within {b:.2f} LU, spectrograms {min(away):.1f}-{max(away):.1f} dB apart")
            if a > 1 or b > 1:
                bad.append(f"{family}: the variants differ in loudness")
            if min(away) < 3:
                bad.append(f"{family}: two variants are too alike")
    return bad


def draw(families, folder):
    """One PNG per family: waveform and spectrogram (30 Hz - 20 kHz, 75 dB) of each variant, all on the same time scale."""
    from PIL import Image, ImageDraw
    folder.mkdir(parents=True, exist_ok=True)
    ramp = np.array([[8, 8, 16], [40, 22, 74], [120, 34, 96], [204, 70, 62], [246, 150, 50], [252, 240, 170]], float)
    height, wave_height = 260, 70
    for family in families:
        names = [f for f in file_names(family) if (OUT / f).exists()]
        sounds = [read_wav(OUT / f)[0] for f in names]
        longest = max(map(len, sounds))
        width = max(330, 1500 // len(sounds)) if len(sounds) < 5 else 330
        sheet = Image.new("RGB", (len(sounds) * (width + 8) + 44, height + wave_height + 40), (20, 20, 24))
        pen = ImageDraw.Draw(sheet)
        rows = np.geomspace(20000, 30, height)
        for i, (name, x) in enumerate(zip(names, sounds)):
            left, w = 44 + i * (width + 8), int(width * len(x) / longest)
            db_map = np.full((height, w), -200.0)
            for size, use in ((4096, rows < 200), (1024, rows >= 200)):   # fine in pitch below, in time above
                pad = np.concatenate([np.zeros(size // 2), x, np.zeros(size)])
                for c in range(w):
                    a = int(c / w * len(x))
                    s = np.abs(np.fft.rfft(pad[a:a + size] * np.hanning(size))) / size
                    db_map[use, c] = 20 * np.log10(np.interp(rows[use] / SR * size, np.arange(len(s)), s) * np.sqrt(size / 2048) + 1e-9)
            v = np.clip((db_map - db_map.max()) / 75 + 1, 0, 1) * (len(ramp) - 1)
            rgb = np.stack([np.interp(v, np.arange(len(ramp)), ramp[:, k]) for k in range(3)], axis=-1)
            sheet.paste(Image.fromarray(rgb.astype(np.uint8)), (left, wave_height + 20))
            pen.text((left, 4), f"{name}  {len(x) / SR:.2f} s", fill=(230, 230, 230))
            mid = 20 + wave_height // 2
            for c in range(w):
                part = x[int(c / w * len(x)):int((c + 1) / w * len(x)) + 1]
                pen.line((left + c, mid - part.max() * wave_height / 2, left + c, mid - part.min() * wave_height / 2), fill=(150, 170, 190))
            for s in np.arange(0, len(x) / SR, 0.1 if longest < SR * 1.3 else 0.5):
                pen.text((left + s * SR / longest * width, height + wave_height + 24), f"{s:g}", fill=(150, 150, 150))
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
    families = [f for f in SOUNDS if args.only in f]
    began = time.time()
    if not args.check:
        OUT.mkdir(parents=True, exist_ok=True)
        for family in families:
            recipe, lengths, target, fade = SOUNDS[family]
            for v, (name, length) in enumerate(zip(file_names(family), lengths)):
                rng = np.random.default_rng([zlib.crc32(family.encode()), v])
                sharp = 14 if family == "Bite" else 9       # a tooth is one single sharp peak and has to stay one
                x, over, needle = master(recipe(rng, int(length * SR), v), target, fade, sharp)
                write_wav(OUT / name, x)
                print(f"{name:22} the limiter takes {max(over, 0):.1f} dB off the blow, and {max(needle, 0):.1f} dB off single peaks before it")
        print(f"made in {time.time() - began:.0f} s")
    bad = check(families)
    if args.preview:
        draw(families, args.preview)
    print("\n".join(["", *bad]) if bad else "\nall checks passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
