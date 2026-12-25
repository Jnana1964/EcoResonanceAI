"""Live monitoring: latest data, the next day's ERI for every cell, and a plain language reason."""
import threading
import time

import numpy as np
import torch

from . import config as C
from . import demo, sources
from . import eri as E
from .train import load

KEEP_HOURS = 3


class Monitor:
    def __init__(self, mode):
        self.mode = mode
        self.net, self.stats, self.metrics = load(mode)
        self.w = np.array(self.metrics["weights"], np.float32)
        self.view, self.busy, self.progress, self.error, self.failed = None, False, 0.0, None, 0
        self.lock = threading.Lock()

    def refresh(self, force=False):
        """Starts an update in the background unless one is running or the data is fresh."""
        with self.lock:
            fresh = self.view and time.time() - self.view["time"] < KEEP_HOURS * 3600
            waiting = time.time() - self.failed < 600       # after a failure, show it and wait 10 minutes
            if self.busy or ((fresh or waiting) and not force):
                return
            self.busy, self.progress, self.error = True, 0.0, None
        threading.Thread(target=self._update, args=(force,), daemon=True).start()

    def _update(self, force):
        try:
            self.view = self.compute(*self._data(force))
        except Exception as e:
            self.error, self.failed = str(e), time.time()
            print(f"Live update failed: {e}")
        finally:
            self.busy = False

    def _data(self, force):
        f = C.data_dir(self.mode) / "live.npz"
        if f.exists() and not force and time.time() - f.stat().st_mtime < KEEP_HOURS * 3600:
            z = np.load(f)
            return z["cube"], z["days"], z["quakes"], f.stat().st_mtime
        source = demo if self.mode == "demo" else sources
        cube, days, quakes = source.fetch_live(lambda x: setattr(self, "progress", x))
        np.savez_compressed(f, cube=cube, days=days, quakes=quakes)
        return cube, days, quakes, time.time()

    def compute(self, cube, days, quakes, stamp):
        cube = cube.copy()
        missing = ~np.isfinite(cube).any(0).all(0)          # cells with a variable that never arrived
        if missing.mean() > .2:
            raise RuntimeError("Too many locations returned no data. Try again later.")
        for v in range(cube.shape[1]):                      # fill them from the map average
            cube[:, v, missing] = np.nanmean(cube[:, v][:, ~missing], 1, keepdims=True)
        b = E.base_signals(cube, quakes, days)
        F, S = E.transform(b, days, self.stats)
        P = np.pad(F[-C.WINDOW:], ((0, 0), (1, 1), (1, 1), (0, 0)), mode="edge")
        H, W = S.shape[1:3]
        X = np.stack([P[:, i:i + 3, j:j + 3] for i in range(H) for j in range(W)])
        with torch.no_grad():
            s, e, h = self.net(torch.from_numpy(X))
        p = torch.softmax(h, 1).numpy().reshape(H, W, -1)
        return {"time": stamp, "days": days, "b": b, "S": S, "eri": E.eri(S, self.w), "missing": missing,
                "s_next": s.numpy().reshape(H, W, -1), "eri_next": e.numpy().reshape(H, W),
                "hazard": p}

    def snapshot(self):
        """Everything the dashboard shows, at each grid point. The page blends between points."""
        v, n = self.view, 30
        last = lambda a, d=3: np.round(np.moveaxis(a, 0, -1).astype(float), d).tolist()    # time goes last
        doy = E.day_of_year(v["days"][-n:])
        now = {k: v["b"]["rain_mm" if k == "rain" else k][-n:] for k in E.NORMALS}
        normal = {k: self.stats[f"mean_{k}"][doy] for k in E.NORMALS}
        normal["rain"] = np.expm1(normal["rain"])
        r = lambda a: np.round(a.astype(float), 4).tolist()
        return {"lats": C.LATS.tolist(), "lons": C.LONS.tolist(), "updated": v["time"],
                "last_day": day(v["days"][-1]), "forecast_day": day(v["days"][-1] + 1),
                "days": [day(a) for a in v["days"][-n:]], "components": C.COMPONENTS, "hazards": C.HAZARDS,
                "weights": self.w.astype(float).tolist(), "alert_limits": self.metrics["alert_limits"],
                "missing": v["missing"].tolist(), "eri": r(v["eri_next"]), "next": r(v["s_next"]),
                "today": r(v["S"][-1]), "hazard": r(v["hazard"]), "week": last(v["eri"][-7:]),
                "now": {k: last(a, 2) for k, a in now.items()}, "normal": {k: last(a, 2) for k, a in normal.items()}}


def day(n):
    return np.datetime64(int(n), "D").astype(object).strftime("%d %b %Y")
