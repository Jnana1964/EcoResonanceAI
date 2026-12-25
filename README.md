<div align="center">

# 🌍 EcoResonanceAI

**Daily Environmental Risk Forecasting for India**

NASA POWER + USGS + Open Meteo → Preprocessing → CNN → LSTM → EcoResonance Index → Hazard Forecast → Live Map

<img src="https://img.shields.io/badge/status-live-brightgreen?style=flat-square" alt="Status: live" />
<img src="https://img.shields.io/badge/Python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10 or newer" />
<img src="https://img.shields.io/badge/PyTorch-CNN%20LSTM-EE4C2C?style=flat-square&logo=pytorch&logoColor=white" alt="PyTorch CNN LSTM" />
<img src="https://img.shields.io/badge/scikit%20learn-Baselines-F7931E?style=flat-square&logo=scikitlearn&logoColor=white" alt="scikit learn baselines" />
<img src="https://img.shields.io/badge/Flask-API-000000?style=flat-square&logo=flask&logoColor=white" alt="Flask API" />
<img src="https://img.shields.io/badge/Leaflet-Chart.js-199900?style=flat-square&logo=leaflet&logoColor=white" alt="Leaflet and Chart.js" />
<img src="https://img.shields.io/github/actions/workflow/status/Jnana1964/EcoResonanceAI/live.yml?style=flat-square&label=nightly%20forecast" alt="Nightly forecast status" />

**Observe. Forecast. Explain.**

**Live:** [jnana1964.github.io/EcoResonanceAI](https://jnana1964.github.io/EcoResonanceAI/) · **Stormy day demo:** [jnana1964.github.io/EcoResonanceAI/demo](https://jnana1964.github.io/EcoResonanceAI/demo/)

<sub>No server and no waiting. GitHub Actions recalculates the forecast every night and publishes it on GitHub Pages.</sub>

</div>

---

## 🔑 Two ways to try it

| | Link | What you get |
|---|---|---|
| **Live forecast** | [Open the live map](https://jnana1964.github.io/EcoResonanceAI/) | Real weather and earthquakes, with a new forecast every day. India looks mostly green in calm weather. |
| **Stormy day demo** | [Open the demo](https://jnana1964.github.io/EcoResonanceAI/demo/) | A simulated day with higher risk, so the other states can be seen. All data and scores on this page are simulated and marked as such. |

---
## 📸 Screenshots

### Live forecast
Real data for 25 December 2026, a calm day. Click any place in India to see its index and the reason behind it.

![Live forecast map](docs/live.png)

### Stormy day demo
Simulated data, showing the Calm, Disturbed and Stressed states.

![Simulated stormy day](docs/stormy.png)

### Model results
Scores on two years the model never saw, next to every baseline.

![Model results](docs/results.png)

---
## 🎯 What is EcoResonanceAI?

EcoResonanceAI combines weather and earthquake data into one number between 0 and 1, the **EcoResonance Index (ERI)**, and forecasts it for every part of India.

For each place it gives:

* the ERI for the day after the latest data, with its state
* the probability of flood, cyclone, earthquake, forest fire weather and landslide in the next 3 days
* a plain sentence that says which factor contributes most

| State | ERI |
|---|---|
| 🟢 Calm | below 0.25 |
| 🟡 Disturbed | 0.25 to 0.50 |
| 🟠 Stressed | 0.50 to 0.75 |
| 🔴 Anxious | 0.75 and above |

---

## 🔥 How it works

```mermaid
flowchart TD
    A[NASA POWER weather] --> D[Clean, fill gaps, min max normalise]
    B[USGS earthquakes] --> D
    C[Open Meteo, newest days] --> D
    D --> E[Five stress components]
    E --> F[CNN reads a place and its 8 neighbours]
    F --> G[LSTM reads 14 days in order]
    G --> H[ERI and state for the next day]
    G --> I[Hazard probabilities for 3 days]
    H --> J[India map]
    I --> J
```

The ERI is a weighted sum of five stress components. The weights are learned from training data, so that a high index goes with a hazard in the next 3 days.

Each component runs from 0 (nothing notable) to 1 (as extreme as the training years get).

| Component | What it really means | Learned weight |
|---|---|---|
| Temperature stress | Heat above 30 °C, and how far the day is from the normal temperature for that date | 0.47 |
| Seismic input | Energy from recent nearby earthquakes of magnitude 4 or more. It fades over about 10 days and with distance | 0.17 |
| Hydrological stress | Rain on the day and total rain over the last 7 days | 0.16 |
| Atmospheric instability | Strong wind, and air pressure falling below its 30 day average | 0.10 |
| Anomaly stress | How unusual temperature, humidity, wind, pressure and rain are together for that time of year | 0.10 |

---

## 📊 Results on real data

Trained on 2016 to 2022, tuned on 2023, tested on 30,000 samples from 2024 and 2025.

| Model | ERI state accuracy | ERI state macro F1 | ERI mean squared error | Hazard accuracy | Hazard macro F1 |
|---|---|---|---|---|---|
| **CNN LSTM** | **0.909** | 0.679 | **0.00158** | **0.950** | **0.504** |
| CNN only | 0.895 | 0.682 | 0.00207 | 0.921 | 0.409 |
| LSTM only | 0.906 | 0.642 | 0.00171 | 0.933 | 0.469 |
| Random Forest | 0.903 | 0.599 | n/a | 0.925 | 0.451 |
| SVM | 0.897 | 0.597 | n/a | 0.844 | 0.373 |
| Same as today (no model) | 0.894 | **0.709** | 0.00212 | 0.942 | 0.452 |
| Always the commonest class | 0.814 | 0.299 | n/a | 0.946 | 0.162 |

* The CNN LSTM has **25% lower index error** than using no model.
* Its accuracy lead is small: 1.5 points over "Same as today".
* It is cautious about rare high risk. It found 25 of 105 Stressed samples, so "Same as today" keeps the better state macro F1. No test sample was Anxious.

<details>
<summary><b>Hazard forecast by type</b></summary>

| Hazard | Precision | Recall | F1 | ROC AUC | Test samples |
|---|---|---|---|---|---|
| Forest fire weather | 0.69 | 0.80 | 0.74 | 0.99 | 620 |
| Flood | 0.58 | 0.45 | 0.51 | 0.95 | 396 |
| Landslide | 0.48 | 0.47 | 0.47 | 0.99 | 161 |
| Cyclone | 0.17 | 0.31 | 0.22 | 0.99 | 13 |
| Earthquake | 0.14 | 0.09 | 0.11 | 0.78 | 425 |

</details>

<details>
<summary><b>How each hazard is labelled</b></summary>

Labels are rules applied to the data, not records of actual disasters.

| Hazard | Rule within the next 3 days |
|---|---|
| Flood | 64.5 mm of rain in a day, or 120 mm in 3 days |
| Cyclone | Wind of 17 m/s with pressure 6 hPa below its 30 day mean, up to 26 degrees north |
| Earthquake | Magnitude 4.5 or more within 200 km |
| Forest fire | 38 °C or more, humidity 25% or less, and under 1 mm of rain in 7 days |
| Landslide | 60 mm of rain in 3 days on high ground |

</details>

---

## 🛠️ Tech Stack

| Layer | Technology |
|---|---|
| Model | Python, PyTorch, NumPy |
| Baselines and metrics | scikit learn |
| API | Flask |
| Dashboard | JavaScript, Leaflet, Chart.js |
| Data | NASA POWER, USGS, Open Meteo |
| Publishing | GitHub Actions, GitHub Pages |
| Tests | pytest |

---

## 🚀 Getting Started

Python 3.10 or newer. No API keys.

```
git clone https://github.com/Jnana1964/EcoResonanceAI.git
cd EcoResonanceAI
pip install -r requirements.txt
python run.py
```

The trained model is included, so this opens the dashboard at http://127.0.0.1:5000. The first update can take up to 8 minutes.

| Command | What it does |
|---|---|
| `python run.py` | Opens the live dashboard |
| `python run.py demo` | Opens the dashboard on simulated data |
| `python run.py collect` | Downloads 10 years of training data for 240 locations |
| `python run.py train` | Trains every model on that data |
| `python run.py publish` | Writes the site, as GitHub does every night |
| `python -m pytest` | Runs the tests |

---

## 📁 Project Structure

```text
ecoresonance/
  sources.py     data collection from NASA POWER, USGS and Open Meteo
  eri.py         cleaning, normalisation, stress components, ERI and hazard rules
  model.py       the CNN LSTM and its two ablation variants
  train.py       training, learned ERI weights, baselines and scores
  live.py        the daily forecast
  app.py         Flask API and site publisher
  demo.py        simulated data
static/          dashboard
artifacts/       trained models and scores
tests/           automated tests
```

---

## 📄 Research Paper

**EcoResonanceAI: A Real Time Environmental Risk Monitoring System Using Multi Source Data**
B. Jnana Keerthana, C. Chethan Kumar Reddy, Amutha B. Presented at ICSIE 2026.

This repository is a new implementation of the method in the paper. The scores above come from this code and differ from the scores in the paper.

<details>
<summary><b>Where each part of the paper lives in the code</b></summary>

| Paper | Code |
|---|---|
| III.A Data collection | `sources.py` |
| III.B Interpolation, filtering, equation 1 | `clean` and `minmax` in `eri.py` |
| III.C CNN LSTM, equations 2 and 3 | `model.py` |
| III.D ERI and states, equations 4 and 5 | `eri` and `state` in `eri.py` |
| Learnable weights | `fit_weights` in `train.py` |
| IV Temporal split, SVM, Random Forest, ablation | `train.py` |

</details>

---

## 🗺️ Known Limitations

* The forecast updates once a day. It uses data up to yesterday, the last complete day.
* The model forecasts one point about every 200 km. The map blends between points, which looks smoother but adds no detail.
* Earthquakes cannot be predicted reliably by any known method, and the score here shows it.
* NASA POWER runs about 2 days late. Open Meteo fills the newest days, adjusted to match NASA. If NASA does not answer within 4 minutes, Open Meteo is used alone.
* This is a student research project, not an official warning service. Follow IMD and NDMA for safety decisions.

---

## 👤 Author

**Bollu Jnana Keerthana**
B.Tech Computer Science and Engineering, SRM Institute of Science and Technology
[GitHub](https://github.com/Jnana1964) · [Portfolio](https://jnana1964.github.io)

<sub>Weather: NASA POWER and Open Meteo (CC BY 4.0). Earthquakes: USGS. State borders: <a href="https://github.com/datameet/maps">DataMeet</a> (CC BY 4.0), simplified. Land outline: Natural Earth.</sub>
