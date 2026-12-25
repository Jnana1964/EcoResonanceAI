"""Flask server for the dashboard, and a publisher that writes the same thing as plain files."""
import json
import shutil

from flask import Flask, jsonify, send_from_directory

from . import config as C
from .live import Monitor

STATIC = C.ROOT / "static"


def scores(monitor):
    return monitor.metrics | {"components": C.COMPONENTS, "states": C.STATES, "hazard_names": C.HAZARDS}


def create_app(mode, monitor=None):
    app = Flask(__name__, static_folder=str(STATIC), static_url_path="/static")
    m = monitor or Monitor(mode)
    m.refresh()

    @app.get("/")
    def home():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/api/status.json")
    def status():
        m.refresh()
        return jsonify(mode=mode, server=True, ready=m.view is not None, busy=m.busy, progress=m.progress,
                       error=m.error, updated=m.view["time"] if m.view else 0)

    @app.post("/api/refresh")
    def refresh():
        m.refresh(force=True)
        return jsonify(ok=True)

    @app.get("/api/data.json")
    def data():
        return jsonify(m.snapshot()) if m.view else (jsonify(error="Data is still loading"), 503)

    @app.get("/api/model.json")
    def model():
        return jsonify(scores(m))

    return app


def publish(folder):
    """Write the live page, and the simulated demo page under demo, as a site that needs no server."""
    shutil.rmtree(folder, ignore_errors=True)
    for mode, out in (("real", folder), ("demo", folder / "demo")):
        m = Monitor(mode)
        m.view = m.compute(*m._data(False))
        shutil.copytree(STATIC, out / "static")
        shutil.move(out / "static" / "index.html", out / "index.html")
        (out / "api").mkdir()
        files = {"status": {"mode": mode, "server": False, "ready": True, "busy": False, "error": None,
                            "updated": m.view["time"]}, "data": m.snapshot(), "model": scores(m)}
        for name, x in files.items():
            (out / "api" / f"{name}.json").write_text(json.dumps(x, separators=(",", ":")), encoding="utf-8")
        print(f"{mode}: index for {files['data']['forecast_day']} written to {out}")
