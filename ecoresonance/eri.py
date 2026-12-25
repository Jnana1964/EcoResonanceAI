"""Preprocessing (Section III.B), stress components and the EcoResonance Index (Section III.D).

Rule kept everywhere: a value for day t only uses days up to t, and every minimum, maximum and
seasonal normal comes from the training years alone. That is what stops future leaks.
"""
import numpy as np

from . import config as C

V = {n: i for i, n in enumerate(C.VARS)}
FEATURES = ["temp", "humidity", "wind", "pressure", "rain", "seismic"]
NORMALS = ["temp", "humidity", "wind", "pressure", "rain"]


# ---------- cleaning ----------
def clean(cube):
    """Fill gaps by linear interpolation, then replace impossible single day spikes."""
    x = cube.astype(np.float32).copy()
    D = len(x)
    flat = x.reshape(D, -1)
    t = np.arange(D)
    for k in np.flatnonzero(np.isnan(flat).any(0)):
        ok = np.isfinite(flat[:, k])
        if ok.any():
            flat[~ok, k] = np.interp(t[~ok], t[ok], flat[ok, k])
    # Rain and wind are never filtered: their spikes are the signal.
    for name, limit in (("temp", 15), ("tmax", 15), ("humidity", 70), ("pressure", 50)):
        a = x[:, V[name]]
        lag = np.stack([a[np.maximum(t - k, 0)] for k in range(1, 6)])
        med = np.median(lag, 0)
        x[:, V[name]] = np.where(np.abs(a - med) > limit, med, a)
    return x


def trailing_mean(a, n):
    c = np.cumsum(np.concatenate([np.zeros_like(a[:1], dtype=np.float64), a]), 0)
    t = np.arange(1, len(a) + 1)
    lo = np.maximum(t - n, 0)
    return ((c[t] - c[lo]) / (t - lo).reshape(-1, *[1] * (a.ndim - 1))).astype(np.float32)


def seismic(quakes, days):
    """Earthquake energy near each cell, fading over 10 days, plus the day's largest magnitude."""
    H, W = len(C.LATS), len(C.LONS)
    lat, lon = np.meshgrid(np.radians(C.LATS), np.radians(C.LONS), indexing="ij")
    energy, biggest = np.zeros((len(days), H, W)), np.zeros((len(days), H, W), np.float32)
    for d, la, lo, m in quakes:
        t = int(d - days[0])
        if not 0 <= t < len(days):
            continue
        a, b = np.radians(la), np.radians(lo)
        h = np.sin((lat - a) / 2) ** 2 + np.cos(a) * np.cos(lat) * np.sin((lon - b) / 2) ** 2
        km = 12742 * np.arcsin(np.sqrt(h))
        energy[t] += 10 ** (1.5 * (m - 4)) * np.exp(-km / 100)
        biggest[t] = np.maximum(biggest[t], np.where(km <= C.QUAKE_RADIUS_KM, m, 0))
    fade = np.exp(-1 / C.QUAKE_DECAY_DAYS)
    for t in range(1, len(days)):
        energy[t] += fade * energy[t - 1]
    return np.log10(1 + energy).astype(np.float32), biggest


def base_signals(cube, quakes, days):
    x = clean(cube)
    seis, biggest = seismic(quakes, days)
    p = x[:, V["pressure"]]
    prev = trailing_mean(p, C.PRESSURE_DAYS)
    rain = np.maximum(x[:, V["rain"]], 0)
    return {"temp": x[:, V["temp"]], "tmax": x[:, V["tmax"]], "humidity": x[:, V["humidity"]],
            "wind": x[:, V["wind"]], "pressure": p - prev, "rain": np.log1p(rain),
            "rain_mm": rain, "rain7": trailing_mean(rain, 7) * 7, "seismic": seis,
            "biggest": biggest, "surface": p}


# ---------- statistics learned on the training years ----------
def day_of_year(days):
    d = np.asarray(days).astype("datetime64[D]")
    return np.minimum((d - d.astype("datetime64[Y]")).astype(int), 364)


def seasonal_normals(a, doy):
    """Mean and spread for each calendar day, pooled over 15 days either side."""
    s0, s1, s2 = (np.zeros((365, *a.shape[1:])) for _ in range(3))
    np.add.at(s0, doy, 1.0)
    np.add.at(s1, doy, a)
    np.add.at(s2, doy, a.astype(np.float64) ** 2)
    pool = lambda s: sum(np.roll(s, k, 0) for k in range(-15, 16))
    s0, s1, s2 = pool(s0), pool(s1), pool(s2)
    mean = s1 / s0
    return mean.astype(np.float32), np.sqrt(np.maximum(s2 / s0 - mean ** 2, 1e-6)).astype(np.float32)


def parts(b, st, doy):
    """The raw ingredients of the five stress components."""
    z = [np.clip((b[n] - st[f"mean_{n}"][doy]) / np.maximum(st[f"std_{n}"][doy], .05), -5, 5)
         for n in NORMALS]
    return {"p_wind": b["wind"], "p_drop": np.maximum(-b["pressure"], 0),
            "p_rain1": b["rain"], "p_rain7": np.log1p(b["rain7"]),      # log scale: rain is very skewed
            "p_heat": np.maximum(b["tmax"] - 30, 0),
            "p_tdev": np.abs(b["temp"] - st["mean_temp"][doy]),
            "p_seis": b["seismic"], "p_anom": np.sqrt(np.mean(np.square(z), 0))}


def fit_stats(b, days, n_train):
    doy = day_of_year(days[:n_train])
    tr = {k: v[:n_train] for k, v in b.items()}
    st = {}
    for n in NORMALS:
        st[f"mean_{n}"], st[f"std_{n}"] = seasonal_normals(tr[n], doy)
    for n in FEATURES:
        st[f"lo_{n}"], st[f"hi_{n}"] = np.percentile(tr[n], [.1, 99.9]).astype(np.float32)
    for k, v in parts(tr, st, doy).items():
        st[f"lo_{k}"], st[f"hi_{k}"] = np.percentile(v, [1, 99.5]).astype(np.float32)
    return st


def minmax(x, st, key):
    """Equation 1, clipped so an unseen extreme still lies between 0 and 1."""
    lo, hi = st[f"lo_{key}"], st[f"hi_{key}"]
    return np.clip((x - lo) / max(float(hi - lo), 1e-6), 0, 1).astype(np.float32)


def transform(b, days, st):
    """Returns model channels F [days, lat, lon, 13] and stress components S [days, lat, lon, 5]."""
    doy = day_of_year(days)
    p = {k: minmax(v, st, k) for k, v in parts(b, st, doy).items()}
    S = np.stack([(p["p_wind"] + p["p_drop"]) / 2, (p["p_rain1"] + p["p_rain7"]) / 2,
                  (p["p_heat"] + p["p_tdev"]) / 2, p["p_seis"], p["p_anom"]], -1)
    F = np.stack([minmax(b[n], st, n) for n in FEATURES], -1)
    a = 2 * np.pi * doy / 365
    season = np.broadcast_to(np.stack([np.sin(a), np.cos(a)], -1)[:, None, None],
                             (*F.shape[:3], 2)).astype(np.float32)
    return np.concatenate([F, season, S], -1), S


# ---------- index ----------
def eri(S, w):
    """Equation 4: weighted sum of the normalised components."""
    return S @ np.asarray(w, dtype=np.float32)


def state(e):
    """Equation 5: 0 Calm, 1 Disturbed, 2 Stressed, 3 Anxious."""
    return np.digitize(e, C.STATE_EDGES)


# ---------- hazard labels ----------
def hazard_today(b):
    """Rule based hazard for each day and cell. Later rules overwrite earlier ones."""
    rain3 = trailing_mean(b["rain_mm"], 3) * 3
    dry7 = b["rain7"] < 1
    hilly = b["surface"].mean(0) < 920
    south = (C.LATS <= 26)[:, None]
    h = np.zeros(b["temp"].shape, np.int64)
    h[(b["tmax"] >= 38) & (b["humidity"] <= 25) & dry7] = 4                # fire weather
    h[(b["rain_mm"] >= 64.5) | (rain3 >= 120)] = 1                          # IMD heavy rain
    h[(rain3 >= 60) & hilly] = 5                                            # wet slopes
    h[b["biggest"] >= 4.5] = 3
    h[(b["wind"] >= 17) & (b["pressure"] <= -6) & south] = 2                # gale and pressure fall
    return h


def choose_hazard(p, limits):
    """Pick the hazard whose probability most exceeds its own alert limit, else Normal."""
    r = p[..., 1:] / np.asarray(limits, np.float32)[1:]
    return np.where(r.max(-1) >= 1, r.argmax(-1) + 1, 0)


def hazard_ahead(h):
    """Label for day t: the hazard seen in days t+1 to t+3, by priority. Unknown days are -1."""
    rank = np.array([0, 2, 5, 4, 1, 3])          # Normal < Fire < Flood < Landslide < Quake < Cyclone
    back = np.argsort(rank)
    r = rank[h]
    out = np.full(h.shape, -1, np.int64)
    n = C.HAZARD_DAYS
    if len(h) > n:
        out[:-n] = back[np.max([r[k:len(r) - n + k] for k in range(1, n + 1)], 0)]
    return out
