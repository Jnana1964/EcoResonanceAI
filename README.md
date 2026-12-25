# EcoResonanceAI

Real time environmental risk monitoring for India, following the paper *EcoResonanceAI: A Real Time Environmental Risk Monitoring System Using Multi Source Data*.

A CNN LSTM in PyTorch reads 14 days of weather and earthquake data for a 2 degree grid cell and its 8 neighbours. It forecasts:

* the next day's EcoResonance Index (ERI) and its state: Calm, Disturbed, Stressed or Anxious
* the probability of flood, cyclone, earthquake, forest fire weather or landslide in the next 3 days

A Flask API serves the forecasts to a JavaScript dashboard.

**Live dashboard:** https://jnana1964.github.io/EcoResonanceAI/

**Simulated stormy day:** https://jnana1964.github.io/EcoResonanceAI/demo/

The live page needs no server. GitHub Actions recalculates the forecast every night with `python run.py publish` and publishes it on GitHub Pages.

## Results on real data

Trained on 2016 to 2022, tuned on 2023, tested once on 30,000 samples from 2024 and 2025.

| Model | ERI state accuracy | ERI state macro F1 | ERI mean squared error | Hazard accuracy | Hazard macro F1 |
|---|---|---|---|---|---|
| CNN LSTM (EcoResonanceAI) | 0.909 | 0.679 | 0.00158 | 0.950 | 0.504 |
| CNN only | 0.895 | 0.682 | 0.00207 | 0.921 | 0.409 |
| LSTM only | 0.906 | 0.642 | 0.00171 | 0.933 | 0.469 |
| Random Forest | 0.903 | 0.599 | n/a | 0.925 | 0.451 |
| SVM | 0.897 | 0.597 | n/a | 0.844 | 0.373 |
| Same as today (no model) | 0.894 | 0.709 | 0.00212 | 0.942 | 0.452 |
| Always the commonest class | 0.814 | 0.299 | n/a | 0.946 | 0.162 |

How to read this:

* The CNN LSTM has the best state accuracy, the lowest index error and the best hazard macro F1.
* "Same as today" uses no model. The CNN LSTM cuts its index error by 25%, but gains only 1.5 points of state accuracy.
* "Same as today" still has the higher state macro F1, because the network is cautious about the rare Stressed state. It found 25 of 105 Stressed samples. No test sample was Anxious.

| Hazard | Precision | Recall | F1 | ROC AUC | Test samples |
|---|---|---|---|---|---|
| Flood | 0.58 | 0.45 | 0.51 | 0.95 | 396 |
| Cyclone | 0.17 | 0.31 | 0.22 | 0.99 | 13 |
| Earthquake | 0.14 | 0.09 | 0.11 | 0.78 | 425 |
| Forest fire | 0.69 | 0.80 | 0.74 | 0.99 | 620 |
| Landslide | 0.48 | 0.47 | 0.47 | 0.99 | 161 |

Forest fire weather, flood and landslide signals are useful. Cyclone rests on 13 samples, and earthquakes are not predicted reliably.

## Run it

Python 3.10 or newer. No API keys.

```
pip install -r requirements.txt
python run.py
```

The trained model is included, so this opens the live dashboard at http://127.0.0.1:5000. The first update takes a minute or two.

To repeat the training from zero:

```
python run.py collect
python run.py train
```

`collect` downloads 10 years of data for 240 locations. If it stops, run it again and it continues.

`python run.py demo` shows the dashboard on simulated data, with no downloads.

`python -m pytest` runs the tests.

## Where each part of the paper lives

| Paper | Code |
|---|---|
| III.A Data collection | `ecoresonance/sources.py` |
| III.B Interpolation, filtering, equation 1 | `clean` and `minmax` in `ecoresonance/eri.py` |
| III.C CNN LSTM, equations 2 and 3 | `ecoresonance/model.py` |
| III.D ERI and states, equations 4 and 5 | `eri` and `state` in `ecoresonance/eri.py` |
| Learnable weights w | `fit_weights` in `ecoresonance/train.py` |
| IV Temporal split, SVM, Random Forest, ablation, ROC, confusion matrix | `ecoresonance/train.py` |
| Fig. 4, 5, 7, 8, 9 | Dashboard, Monitor tab |
| Fig. 3 and Table 1 | Dashboard, Model results tab, and `artifacts/real/metrics.json` |

## Choices the paper leaves open

* **Spatial input.** The CNN sees a 3 by 3 patch of neighbouring cells, so the convolution is truly spatial.
* **Forecast, not description.** The target is the ERI of the day after the last day of data. Scoring today's ERI from today's inputs would only relearn the formula.
* **ERI weights** are learned on training data so that a high index goes with a hazard in the next 3 days. They sum to 1, each at least 0.10.
* **Live weather** comes from NASA POWER, which runs about 2 days late. Open Meteo fills the newest days, shifted to match POWER in each cell. If NASA does not answer within 4 minutes, Open Meteo is used alone, which is a little less accurate. The paper's Fig. 1 names OpenWeatherMap, which needs a key.
* **Extra baseline.** "Same as today" shows whether a model adds anything.

## Hazard labels

Labels are rules applied to the data, not records of actual disasters.

| Hazard | Rule within the next 3 days |
|---|---|
| Flood | 64.5 mm of rain in a day, or 120 mm in 3 days |
| Cyclone | Wind of 17 m/s with pressure 6 hPa below its 30 day mean, up to 26 degrees north |
| Earthquake | Magnitude 4.5 or more within 200 km |
| Forest fire | 38 °C or more, humidity 25% or less, and under 1 mm of rain in 7 days |
| Landslide | 60 mm of rain in 3 days on high ground |

## Limits

* The live dashboard uses data up to yesterday, the last complete day, so its index forecast is for today. It updates daily, not minute by minute.
* Earthquakes cannot be predicted reliably by any known method. Expect that score to be weak.
* The newest 2 days or so come from Open Meteo. Holding back days that NASA had already published, the ERI state matched NASA in 92% of cells.
* The model forecasts one point every 2 degrees, about 200 km. The map blends between those points, which looks smoother but adds no detail. This is a regional view, not a street level warning.
* This is a research project, not an official warning service.

Weather data: NASA POWER and Open Meteo (CC BY 4.0). Earthquakes: USGS. State borders: [DataMeet India maps](https://github.com/datameet/maps/tree/master/States) (CC BY 4.0), simplified. Land outline: Natural Earth.
