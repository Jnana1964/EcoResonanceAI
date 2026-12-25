"""EcoResonanceAI

python run.py demo      see everything working on simulated data
python run.py           open the live dashboard (downloads and trains first if there is no model)
python run.py collect   only download
python run.py train     only train (real data)
python run.py serve     only open the dashboard (real model)
python run.py publish   write the page to the site folder, as GitHub does every night
"""
import sys
import threading
import webbrowser

from ecoresonance import config as C


def main():
    step = sys.argv[1] if len(sys.argv) > 1 else "all"
    if step not in ("all", "demo", "collect", "train", "serve", "publish"):
        raise SystemExit(__doc__)
    if step == "publish":
        from ecoresonance.app import publish
        return publish(C.ROOT / "site")
    mode = "demo" if step == "demo" else "real"
    trained = (C.artifact_dir(mode) / "model.pt").exists()
    if step in ("all", "collect", "demo") and not (step in ("all", "demo") and trained):
        if mode == "demo":
            from ecoresonance import demo as source
        else:
            from ecoresonance import sources as source
        source.collect()
    if step == "train" or (step in ("all", "demo") and not trained):
        if not (C.data_dir(mode) / "raw.npz").exists():
            raise SystemExit("No training data yet. Run: python run.py collect")
        from ecoresonance.train import run
        run(mode)
    if step in ("all", "demo", "serve"):
        if not (C.artifact_dir(mode) / "model.pt").exists():
            raise SystemExit("No trained model yet. Run: python run.py")
        from ecoresonance.app import create_app
        app = create_app(mode)
        url = "http://127.0.0.1:5000"
        print(f"\nDashboard: {url}   (press Ctrl+C to stop)")
        threading.Timer(1.5, webbrowser.open, [url]).start()
        app.run("127.0.0.1", 5000, threaded=True)


if __name__ == "__main__":
    main()
