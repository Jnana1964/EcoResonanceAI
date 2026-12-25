import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ecoresonance import config as C, demo, eri as E, sources
from ecoresonance.live import Monitor
from ecoresonance.model import EcoResonanceNet

W = np.array([.2] * 5, np.float32)


@pytest.fixture(scope="module")
def sim():
    cube, days, quakes = demo.generate("2023-01-01", "2024-12-31")
    b = E.base_signals(cube, quakes, days)
    st = E.fit_stats(b, days, 500)
    return cube, days, quakes, b, st


def test_states_follow_equation_5():
    assert E.state(np.array([0, .2499, .25, .4999, .5, .7499, .75, 1])).tolist() == [0, 0, 1, 1, 2, 2, 3, 3]


def test_minmax_equation_1():
    st = {"lo_x": np.float32(10), "hi_x": np.float32(30)}
    assert E.minmax(np.array([0, 10, 20, 30, 99.]), st, "x").tolist() == [0, 0, .5, 1, 1]


def test_eri_stays_between_0_and_1(sim):
    F, S = E.transform(sim[3], sim[1], sim[4])
    assert np.isfinite(F).all() and S.min() >= 0 and S.max() <= 1
    e = E.eri(S, W)
    assert e.min() >= 0 and e.max() <= 1


def test_no_future_leak(sim):
    """Changing the future must not change any feature up to today."""
    cube, days, quakes, b, st = sim
    full = np.nan_to_num(cube, nan=20.)
    changed = full.copy()
    changed[600:] += 40
    q2 = quakes.copy()
    q2[q2[:, 0] >= days[600], 3] = 7.5
    a, _ = E.transform(E.base_signals(full, quakes, days), days, st)
    c, _ = E.transform(E.base_signals(changed, q2, days), days, st)
    assert np.array_equal(a[:600], c[:600]) and not np.array_equal(a[600:], c[600:])


def test_cleaning_fills_gaps_and_removes_spikes():
    x = np.full((20, 6, 1, 1), 25., np.float32)
    x[5, 0], x[10, 0], x[12, 5] = np.nan, 90, 300
    y = E.clean(x)
    assert y[5, 0, 0, 0] == 25 and y[10, 0, 0, 0] == 25 and y[12, 5, 0, 0] == 300


def test_hazard_label_covers_next_three_days():
    h = np.zeros((10, 1, 1), int)
    h[5] = 3
    assert E.hazard_ahead(h)[:, 0, 0].tolist() == [0, 0, 3, 3, 3, 0, 0, -1, -1, -1]


def test_quake_reaches_near_cells_only():
    e, big = E.seismic(np.array([[100, 28.1, 84.1, 6.5]]), np.arange(98, 106))
    i, j = list(C.LATS).index(28), list(C.LONS).index(84)
    assert big[2, i, j] == 6.5 and big[2, 0, 0] == 0
    assert e[1, i, j] == 0 and e[2, i, j] > e[3, i, j] > 0


@pytest.mark.parametrize("kind", ["cnn_lstm", "cnn", "lstm"])
def test_model_shapes_and_equation_4(kind):
    net = EcoResonanceNet(W, kind=kind).eval()
    s, e, h = net(torch.rand(4, C.WINDOW, 3, 3, 13))
    assert s.shape == (4, 5) and h.shape == (4, 6)
    assert torch.allclose(e, (s * .2).sum(1), atol=1e-6)


def test_power_parser():
    dates = sources.date_range("2024-01-01", "2024-01-02")
    p = {k: {"20240101": 100.0, "20240102": -999.0} for k in C.POWER_VARS}
    a = sources.parse_power({"properties": {"parameter": p}, "header": {"fill_value": -999.0}}, dates)
    assert a[0, C.VARS.index("pressure")] == 1000 and a[0, 0] == 100 and np.isnan(a[1]).all()


def test_usgs_parser_uses_indian_date():
    t = "time,latitude,longitude,depth,mag\n2024-01-11T20:00:00.000Z,36.5,70.6,204,6.4\n2024-01-11T01:00:00.000Z,1,2,3,\n"
    q = sources.parse_quakes(t)
    assert q.tolist() == [[(date(2024, 1, 12) - date(1970, 1, 1)).days, 36.5, 70.6, 6.4]]


def meteo(n, days):
    t = [f"{d}T{h:02d}:00" for d in days for h in range(24)]
    one = {"hourly": {"time": t, "temperature_2m": [25 + (k % 24) / 10 for k in range(len(t))], "relative_humidity_2m": [60] * len(t),
                      "surface_pressure": [1000] * len(t), "wind_speed_10m": [None] + [3] * (len(t) - 1), "precipitation": [.5] * len(t)}}
    return [one] * n


def test_open_meteo_parser():
    days = sources.date_range("2024-01-01", "2024-01-03")
    a = sources.parse_meteo(meteo(2, days), days)
    r = dict(zip(C.VARS, a[1, 2]))
    assert a.shape == (2, 3, 6) and r["rain"] == 12 and abs(r["tmax"] - 27.3) < 1e-4 and r["wind"] == 3


def test_join_shifts_new_days_to_match_nasa():
    p, m = np.full((6, 6, 1, 1), 10., np.float32), np.full((6, 6, 1, 1), 13., np.float32)
    p[4:] = np.nan
    j = sources.join(p, m)[:, :, 0, 0]
    assert (j[:, 0] == 10).all()                                    # offset of 3 removed
    assert (j[4:, C.VARS.index("rain")] == 13).all()                # rain is left alone


@pytest.mark.parametrize("nasa", ["works", "fails", "hangs"])
def test_live_requests(monkeypatch, nasa):
    """The live path end to end, with the network replaced by replies in the real format."""
    from datetime import datetime, timedelta
    today = datetime.now(sources.IST).date()
    days = sources.date_range(today - timedelta(days=C.HISTORY), today)

    class Reply:
        text = "time,latitude,longitude,depth,mag\n"

        def __init__(self, url, p):
            self.url, self.p = url, p

        def json(self):
            if self.url == sources.POWER_URL:
                if nasa == "fails":
                    raise RuntimeError("no answer")
                if nasa == "hangs":
                    wait(3)
                late = {str(d).replace("-", ""): 50. if d < days[-4] else -999. for d in days}
                return {"properties": {"parameter": {k: late for k in C.POWER_VARS}}, "header": {"fill_value": -999.}}
            return meteo(len(self.p["latitude"].split(",")), days[-self.p["past_days"] - 1:])

    wait = time.sleep
    monkeypatch.setattr(sources, "get", lambda u, p, **k: Reply(u, p))
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    monkeypatch.setattr(C, "NASA_SECONDS", 1 if nasa == "hangs" else 60)
    cube, d, q = sources.fetch_live()
    assert cube.shape == (C.HISTORY, 6, len(C.LATS), len(C.LONS)) and np.isfinite(cube).all()
    assert abs(cube[-1, 0] - (50 if nasa == "works" else 26.15)).max() < .01 and len(d) == C.HISTORY and len(q) == 0


def test_failed_update_does_not_restart(monkeypatch):
    m, runs = Monitor("demo"), []
    monkeypatch.setattr(m, "_data", lambda force: runs.append(1) or 1 / 0)
    for force, expected in ((False, 1), (False, 1), (True, 2)):
        m.refresh(force)
        for _ in range(100):
            if not m.busy:
                break
            time.sleep(.01)
        assert len(runs) == expected and "division" in m.error


def test_dashboard_api():
    if not (C.artifact_dir("demo") / "model.pt").exists():
        pytest.skip("run python run.py demo first")
    from ecoresonance.app import create_app
    m = Monitor("demo")
    m.view = m.compute(*demo.fetch_live(), 9e9)
    web = create_app("demo", m).test_client()
    assert web.get("/").status_code == 200
    d = web.get("/api/data.json").json
    assert np.array(d["next"]).shape == (15, 16, 5) and np.array(d["now"]["rain"]).shape == (15, 16, 30)
    assert np.allclose(np.array(d["next"]) @ d["weights"], d["eri"], atol=.001)
    assert np.allclose(np.sum(d["hazard"], -1), 1, atol=.01)
    assert len(web.get("/api/model.json").json["models"]) == 7
    assert web.get("/api/status.json").json["server"] is True
