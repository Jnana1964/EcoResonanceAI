"""Simulated weather and earthquakes in exactly the same format as the real download.

It exists so the code can be tested and the dashboard seen without waiting for a download.
Numbers from this mode say nothing about the real world and must never be reported as results.
"""
import numpy as np

from . import config as C
from .sources import date_range


def smooth(a):
    for ax in (-1, -2):
        p = np.concatenate([a.take([0], ax), a, a.take([-1], ax)], ax)
        n = a.shape[ax]
        a = (p.take(range(n), ax) + 2 * p.take(range(1, n + 1), ax) + p.take(range(2, n + 2), ax)) / 4
    return a


def ar(rng, D, H, W, phi):
    e = smooth(smooth(rng.normal(size=(D, H, W)))) * 2.2
    for t in range(1, D):
        west = np.concatenate([e[t - 1][:, :1], e[t - 1][:, :-1]], 1)   # weather drifts east
        e[t] = phi * west + np.sqrt(1 - phi ** 2) * e[t]
    return e


def generate(start="2021-01-01", end="2025-12-31", seed=C.SEED):
    rng = np.random.default_rng(seed)
    dates = date_range(start, end)
    D, H, W = len(dates), len(C.LATS), len(C.LONS)
    doy = (dates - dates.astype("datetime64[Y]")).astype(int)[:, None, None]
    lat, lon = np.meshgrid(C.LATS, C.LONS, indexing="ij")
    hill = np.where((lat >= 30) | ((lat >= 26) & (lon >= 92)), 1.0, 0.0)
    monsoon = np.exp(-((doy - 205) / 45.0) ** 2) * np.clip((lon - 68) / 14, .15, 1)
    wet = ar(rng, D, H, W, .75)
    temp = (29 - .55 * (lat - 8) - 14 * hill + (2 + .4 * (lat - 8)) * np.cos((doy - 150) / 365 * 2 * np.pi)
            + 1.8 * ar(rng, D, H, W, .8) - 3 * monsoon)
    rain = np.maximum(0, wet + 2.1 * monsoon - 1.35) ** 2 * 9
    wind = 5 + 2 * monsoon + 1.6 * np.abs(ar(rng, D, H, W, .6))
    pres = 1008 - 230 * hill - 7 * monsoon + 2.2 * ar(rng, D, H, W, .8)
    for y in np.unique(dates.astype("datetime64[Y]")):            # a few storms a year
        first = int((y.astype("datetime64[D]") - dates[0]).astype(int))
        for _ in range(rng.integers(4, 7)):
            t0 = first + int(rng.choice([rng.integers(115, 160), rng.integers(275, 345)]))
            la, lo = rng.uniform(9, 13), rng.uniform(86, 94)
            power = rng.uniform(.7, 1.3)
            for k in range(8):
                if t0 + k >= D:
                    break
                g = np.exp(-(((lat - la) / 2) ** 2 + ((lon - lo) / 2) ** 2)) * power * min(1, k / 3, (9 - k) / 3)
                wind[t0 + k] += 22 * g
                pres[t0 + k] -= 24 * g
                rain[t0 + k] += 95 * g
                la, lo = la + rng.uniform(.6, 1.6), lo - rng.uniform(.4, 1.6)
    hum = np.clip(52 + 24 * monsoon + 9 * wet + 14 * (rain > 2) - 1.1 * (temp - 25), 6, 100)
    tmax = temp + 5 + 5 * (1 - hum / 100)
    cube = np.stack([temp, tmax, hum, wind, pres, rain], 1).astype(np.float32)
    cube[rng.random(cube.shape) < .002] = np.nan                  # gaps, as in real feeds
    zones = np.array([[34, 74], [30, 80], [28, 94], [24, 94], [10, 93], [36, 71]])
    n = rng.poisson(.35 * D)
    z = zones[rng.integers(0, len(zones), n)] + rng.normal(0, 1.2, (n, 2))
    mag = np.minimum(4 + rng.exponential(.43, n), 7.9)
    quakes = np.column_stack([dates.astype(int)[rng.integers(0, D, n)], z, mag])
    return cube, dates.astype(int), quakes


def collect():
    cube, dates, quakes = generate()
    np.savez_compressed(C.data_dir("demo") / "raw.npz", cube=cube, dates=dates, quakes=quakes)
    print(f"Simulated {len(dates)} days, {len(quakes)} earthquakes")


def fetch_live(progress=lambda x: None):
    """The closing weeks of a different simulated year, ending on a stormy day."""
    cube, dates, quakes = generate("2026-01-01", "2026-12-31", seed=C.SEED + 4)
    end = 207
    s = slice(end - C.HISTORY, end)
    q = quakes[(quakes[:, 0] >= dates[s][0]) & (quakes[:, 0] <= dates[s][-1])]
    progress(1.0)
    return cube[s], dates[s], q
