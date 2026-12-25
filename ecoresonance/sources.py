"""Data collection (Section III.A): NASA POWER and USGS, plus Open Meteo
for the newest days, which NASA has not published yet.

None of these services needs an API key.
"""
import csv
import io
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError, as_completed
from datetime import date, datetime, timedelta, timezone

import numpy as np
import requests
import urllib3.util.connection as net

from . import config as C

POWER_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"
USGS_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
METEO_URL = "https://api.open-meteo.com/v1/forecast"
net.HAS_IPV6 = False      # some home networks accept IPv6 and then hang, which stalls every request
LOCAL = threading.local()
IST = timezone(timedelta(hours=5, minutes=30))


def get(url, params, tries=6):
    """GET with patient retries, because all three services throttle bursts."""
    if not hasattr(LOCAL, "session"):
        LOCAL.session = requests.Session()          # reuses one connection per thread
    error = None
    for attempt in range(tries):
        try:
            r = LOCAL.session.get(url, params=params, timeout=(8, 90))
            if r.status_code == 200:
                return r
            error = f"HTTP {r.status_code}: {r.text[:200]}"
            if r.status_code not in (408, 429) and r.status_code < 500:
                break
        except requests.RequestException as e:
            error = str(e)
        if attempt < tries - 1:
            time.sleep(min(60, 4 * 2 ** attempt))
    raise RuntimeError(f"{url} failed. {error}")


def date_range(start, end):
    a = np.datetime64(start, "D")
    return np.arange(a, np.datetime64(end, "D") + np.timedelta64(1, "D"))


# ---------- NASA POWER ----------
def parse_power(payload, dates):
    """One location's JSON to an array [days, variables]. Missing values become NaN."""
    params = payload["properties"]["parameter"]
    fill = payload.get("header", {}).get("fill_value", -999)
    keys = [str(d).replace("-", "") for d in dates]
    out = np.full((len(dates), len(C.VARS)), np.nan, np.float32)
    for v, name in enumerate(C.POWER_VARS):
        series = params[name]
        for i, k in enumerate(keys):
            x = series.get(k)
            if x is not None and x != fill and x > -900:
                out[i, v] = x
    out[:, C.VARS.index("pressure")] *= 10.0   # kPa to hPa
    return out


def fetch_power(lat, lon, start, end, folder):
    """One location. With a folder the result is kept there, so a stopped download can continue."""
    f = folder and folder / f"{lat:.0f}_{lon:.0f}_{start}_{end}.npy"
    if f and f.exists():
        return np.load(f)
    r = get(POWER_URL, {"parameters": ",".join(C.POWER_VARS), "community": "RE",
                        "latitude": lat, "longitude": lon, "start": start.replace("-", ""),
                        "end": end.replace("-", ""), "format": "JSON"}, tries=6 if folder else 2)
    a = parse_power(r.json(), date_range(start, end))
    if f:
        np.save(f, a)
    return a


# ---------- USGS ----------
def parse_quakes(text):
    """USGS CSV to rows of [day, lat, lon, magnitude]; day counts from 1970 in Indian time."""
    rows = []
    for q in csv.DictReader(io.StringIO(text)):
        if not q.get("mag"):
            continue
        t = datetime.fromisoformat(q["time"].replace("Z", "+00:00")).astimezone(IST)
        rows.append([(t.date() - date(1970, 1, 1)).days, float(q["latitude"]),
                     float(q["longitude"]), float(q["mag"])])
    return np.array(rows, dtype=float).reshape(-1, 4)


def fetch_quakes(start, end):
    """One request per year keeps every reply far under the 20,000 event limit."""
    a, last = date.fromisoformat(str(start)), date.fromisoformat(str(end)) + timedelta(days=1)
    parts = []
    while a < last:
        b = min(date(a.year + 1, 1, 1), last)
        r = get(USGS_URL, {"format": "csv", "starttime": a.isoformat(), "endtime": b.isoformat(),
                           "minmagnitude": C.QUAKE_MIN_MAG,
                           "minlatitude": C.LATS[0] - 3, "maxlatitude": C.LATS[-1] + 3,
                           "minlongitude": C.LONS[0] - 3, "maxlongitude": C.LONS[-1] + 3})
        parts.append(parse_quakes(r.text))
        a = b
    return np.concatenate(parts) if parts else np.zeros((0, 4))


def collect():
    """Download the training set. Safe to stop and run again: finished cells are kept."""
    d = C.data_dir("real")
    if (d / "raw.npz").exists():
        print("Training data is already downloaded.")
        return
    folder = d / "power"
    folder.mkdir(exist_ok=True)
    dates = date_range(C.START, C.END)
    cube = np.full((len(dates), len(C.VARS), len(C.LATS), len(C.LONS)), np.nan, np.float32)
    cells = [(i, j) for i in range(len(C.LATS)) for j in range(len(C.LONS))]
    print(f"NASA POWER: {len(cells)} locations, {C.START} to {C.END}")
    failed, t0 = [], time.time()
    with ThreadPoolExecutor(3) as pool:
        jobs = {pool.submit(fetch_power, C.LATS[i], C.LONS[j], C.START, C.END, folder): (i, j)
                for i, j in cells}
        for n, job in enumerate(as_completed(jobs), 1):
            i, j = jobs[job]
            try:
                cube[:, :, i, j] = job.result()
            except Exception as e:
                failed.append((C.LATS[i], C.LONS[j], str(e)))
            if n % 10 == 0 or n == len(cells):
                print(f"  {n}/{len(cells)} done, {time.time() - t0:.0f} s", flush=True)
    if failed:
        raise SystemExit(f"{len(failed)} locations failed. First error: {failed[0][2]}\n"
                         "Run the same command again; it continues from where it stopped.")
    print("USGS: earthquakes")
    quakes = fetch_quakes(C.START, C.END)
    print(f"  {len(quakes)} events")
    np.savez_compressed(d / "raw.npz", cube=cube, dates=dates.astype("datetime64[D]").astype(int),
                        quakes=quakes)


# ---------- Open Meteo, live ----------
HOURLY = {"temperature_2m": "temp", "relative_humidity_2m": "humidity",
          "surface_pressure": "pressure", "wind_speed_10m": "wind", "precipitation": "rain"}


def parse_meteo(payload, days):
    """Hourly reply for many locations to daily values [locations, days, variables]."""
    if isinstance(payload, dict):
        payload = [payload]
    index = {str(d): i for i, d in enumerate(days)}
    out = np.full((len(payload), len(days), len(C.VARS)), np.nan, np.float32)
    how = {"temp": np.nanmean, "humidity": np.nanmean, "pressure": np.nanmean,
           "wind": np.nanmax, "rain": np.nansum}
    for p, loc in enumerate(payload):
        h = loc["hourly"]
        day = np.array([index.get(t[:10], -1) for t in h["time"]])
        for key, name in HOURLY.items():
            x = np.array([np.nan if v is None else v for v in h[key]], float)
            for i in range(len(days)):
                v = x[day == i]
                if np.isfinite(v).sum() >= 12:
                    out[p, i, C.VARS.index(name)] = how[name](v)
                    if name == "temp":
                        out[p, i, C.VARS.index("tmax")] = np.nanmax(v)
    return out


def join(power, meteo):
    """NASA POWER where it exists; the newest days from Open Meteo, shifted to match POWER.

    Both are [days, variables, lat, lon] on the same days. The shift is each cell's average
    difference on days that both sources cover. Rain is not shifted, because it is mostly zero.
    """
    gap = np.where(np.isfinite(power) & np.isfinite(meteo), meteo - power, np.nan)
    count = np.isfinite(gap).sum(0)
    shift = np.where(count >= 3, np.nansum(gap, 0) / np.maximum(count, 1), 0)
    shift[C.VARS.index("rain")] = 0
    m = meteo - shift
    for name, top in (("humidity", 100), ("wind", None), ("rain", None)):
        v = C.VARS.index(name)
        m[:, v] = np.clip(m[:, v], 0, top)
    return np.where(np.isfinite(power), power, m).astype(np.float32)


def fetch_live(progress=lambda x: None):
    """Last complete days for every cell. NASA POWER runs a few days late, Open Meteo fills in."""
    today = datetime.now(IST).date()
    days = date_range(today - timedelta(days=C.HISTORY), today - timedelta(days=1))
    cells = [(la, lo) for la in C.LATS for lo in C.LONS]
    shape = (len(days), len(C.VARS), len(C.LATS), len(C.LONS))
    grid = lambda a: a.transpose(1, 2, 0).reshape(shape)            # from [cells, days, vars]
    # NASA gets a few minutes. Cells that do not arrive in time come from Open Meteo alone.
    power, done = np.full((len(cells), len(days), len(C.VARS)), np.nan, np.float32), 0
    pool = ThreadPoolExecutor(4)
    jobs = {pool.submit(fetch_power, *c, str(days[0]), str(days[-1]), None): n for n, c in enumerate(cells)}
    try:
        for job in as_completed(jobs, timeout=C.NASA_SECONDS):
            if not job.exception():
                power[jobs[job]] = job.result()
            done += 1
            progress(.8 * done / len(cells))
    except TimeoutError:
        pass
    pool.shutdown(wait=False, cancel_futures=True)
    late = int(np.isnan(power).all((1, 2)).sum())
    if late:
        print(f"NASA POWER did not answer in time for {late} of {len(cells)} cells. Using Open Meteo for them.")
    past = C.HISTORY if late else C.LIVE_DAYS
    recent, size = [], 48
    for s in range(0, len(cells), size):
        if s and late:
            time.sleep(20)                                          # long requests: respect the free limit
        block = cells[s:s + size]
        r = get(METEO_URL, {"latitude": ",".join(str(c[0]) for c in block),
                            "longitude": ",".join(str(c[1]) for c in block),
                            "elevation": ",".join(["nan"] * len(block)),
                            "hourly": ",".join(HOURLY), "past_days": past, "forecast_days": 1,
                            "timezone": "Asia/Kolkata", "wind_speed_unit": "ms"})
        recent.append(parse_meteo(r.json(), days))
        progress(.8 + .2 * min(s + size, len(cells)) / len(cells))
    power = grid(power)
    cube = join(power, grid(np.concatenate(recent)))
    if np.isnan(cube).mean((1, 2, 3)).max() > .5:
        raise RuntimeError("NASA POWER is running too late to join with the newest days. Try again tomorrow.")
    progress(1.0)
    return cube, days.astype(int), fetch_quakes(days[0], days[-1])
