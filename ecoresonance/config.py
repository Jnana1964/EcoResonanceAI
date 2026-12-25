"""Every constant in one place, with the section of the paper it comes from."""
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent

# India and its surrounding seas on a 2 degree grid. The CNN sees a cell and its 8 neighbours.
LATS = np.arange(8, 37, 2, dtype=float)
LONS = np.arange(68, 99, 2, dtype=float)
PATCH = 3

# Training period for real data (10 full years)
START, END = "2016-01-01", "2025-12-31"

# NASA POWER parameter -> name used in this project
POWER_VARS = {"T2M": "temp", "T2M_MAX": "tmax", "RH2M": "humidity",
              "WS10M_MAX": "wind", "PS": "pressure", "PRECTOTCORR": "rain"}
VARS = list(POWER_VARS.values())

WINDOW = 14          # days of history the model reads
HAZARD_DAYS = 3      # the hazard forecast covers the next 3 days
PRESSURE_DAYS = 30   # pressure is measured against its own trailing 30 day mean
HISTORY = PRESSURE_DAYS + WINDOW + 3   # days needed to make one live forecast

LIVE_DAYS = 13       # recent days taken from Open Meteo: fills the gap NASA leaves and measures the offset
NASA_SECONDS = 240   # longest wait for NASA in a live update

QUAKE_RADIUS_KM = 200.0
QUAKE_MIN_MAG = 4.0
QUAKE_DECAY_DAYS = 10.0

# Section III.D, the five components drawn in Fig. 4
COMPONENTS = ["Atmospheric instability", "Hydrological stress", "Temperature stress",
              "Seismic input", "Anomaly stress"]
# Equation 5
STATES = ["Calm", "Disturbed", "Stressed", "Anxious"]
STATE_EDGES = [0.25, 0.50, 0.75]
HAZARDS = ["Normal", "Flood", "Cyclone", "Earthquake", "Forest fire", "Landslide"]

SEED = 7


def data_dir(mode):
    d = ROOT / "data" / mode
    d.mkdir(parents=True, exist_ok=True)
    return d


def artifact_dir(mode):
    d = ROOT / "artifacts" / mode
    d.mkdir(parents=True, exist_ok=True)
    return d
