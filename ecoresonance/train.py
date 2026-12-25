"""Training and evaluation (Section IV): temporal split, baselines, ablation, all metrics."""
import json
import time

import numpy as np
import torch
from sklearn import metrics as M
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from torch import nn

from . import config as C
from . import eri as E
from .model import EcoResonanceNet

SIZES = {"real": dict(epoch=60000, epochs=20, val=20000, test=30000, svm=8000, rf=60000),
         "demo": dict(epoch=40000, epochs=12, val=10000, test=15000, svm=5000, rf=30000)}


class Data:
    def __init__(self, mode):
        z = np.load(C.data_dir(mode) / "raw.npz")
        self.days = z["dates"]
        D = len(self.days)
        self.n_train, self.n_val = int(D * .7), int(D * .8)
        b = E.base_signals(z["cube"], z["quakes"], self.days)
        self.stats = E.fit_stats(b, self.days, self.n_train)
        F, self.S = E.transform(b, self.days, self.stats)
        self.F = np.pad(F, ((0, 0), (1, 1), (1, 1), (0, 0)), mode="edge")
        self.today = E.hazard_today(b)
        self.y = E.hazard_ahead(self.today)

    def pick(self, split, n, rng):
        """Random (day, lat, lon). A gap keeps windows and labels from crossing a split."""
        first, gap = C.PRESSURE_DAYS + C.WINDOW, C.HAZARD_DAYS
        lo, hi = {"train": (first, self.n_train - gap),
                  "val": (self.n_train + C.WINDOW, self.n_val - gap),
                  "test": (self.n_val + C.WINDOW, len(self.days) - gap)}[split]
        H, W = self.S.shape[1:3]
        size = (hi - lo) * H * W
        k = rng.choice(size, min(n, size), replace=False)
        return np.unravel_index(k, (hi - lo, H, W))[0] + lo, *np.unravel_index(k, (hi - lo, H, W))[1:]

    def windows(self, t, i, j):
        tt = (t[:, None] + np.arange(-C.WINDOW + 1, 1))[:, :, None, None]
        ii = (i[:, None] + np.arange(3))[:, None, :, None]
        jj = (j[:, None] + np.arange(3))[:, None, None, :]
        return self.F[tt, ii, jj]


def fit_weights(S, hit):
    """Learn w in Equation 4 so that a high ERI goes with a hazard in the next 3 days.

    Weights are positive and sum to 1. Each keeps at least 0.10 so no signal is ignored.
    """
    s, y = torch.tensor(S), torch.tensor(hit, dtype=torch.float32)
    u = torch.zeros(s.shape[1], requires_grad=True)
    a, c = torch.tensor(5., requires_grad=True), torch.tensor(-2., requires_grad=True)
    balance = ((1 - y).sum() / y.sum().clamp(min=1)).clamp(max=100)
    opt = torch.optim.Adam([u, a, c], lr=.05)
    weights = lambda: .5 / len(u) + .5 * torch.softmax(u, 0)
    for _ in range(400):
        loss = nn.functional.binary_cross_entropy_with_logits(
            nn.functional.softplus(a) * (s @ weights()) + c, y, pos_weight=balance)
        opt.zero_grad(); loss.backward(); opt.step()
    return weights().detach().numpy()


def predict(net, data, idx, batch=4096):
    net.eval()
    out = [[], [], []]
    with torch.no_grad():
        for s in range(0, len(idx[0]), batch):
            r = net(torch.from_numpy(data.windows(*(a[s:s + batch] for a in idx))))
            for o, v in zip(out, (r[0], r[1], torch.softmax(r[2], 1))):
                o.append(v.numpy())
    return [np.concatenate(o) for o in out]


def hazard_pool(data, n, rng):
    """Extra training samples spread evenly over the hazard types, since hazards are rare."""
    y = data.y[:data.n_train - C.HAZARD_DAYS].copy()
    y[:C.PRESSURE_DAYS + C.WINDOW] = 0
    kinds = [np.argwhere(y == k) for k in range(1, len(C.HAZARDS))]
    kinds = [a for a in kinds if len(a)]
    if not kinds:
        return tuple(np.zeros(0, int) for _ in range(3))
    return tuple(np.concatenate([a[rng.integers(0, len(a), n // len(kinds))] for a in kinds]).T)


def train_net(kind, data, w, size, freq, log=print):
    torch.manual_seed(C.SEED)
    rng = np.random.default_rng(C.SEED)
    t, i, j = data.pick("train", 50000, np.random.default_rng(5))
    change = data.S[t + 1, i, j] - data.S[t, i, j]
    e_scale = float(np.square(change @ w).mean())
    net = EcoResonanceNet(w, change.std(0) + 1e-3, kind)
    opt = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, size["epochs"])
    ce = nn.functional.cross_entropy

    def loss_of(idx, plain=None, shift=0.):
        """plain marks ordinary samples: the index is learned from those alone."""
        t, i, j = idx
        s, e, h = net(torch.from_numpy(data.windows(t, i, j)))
        target = torch.from_numpy(data.S[t + 1, i, j])
        m = torch.ones(len(t)) if plain is None else torch.from_numpy(plain)
        mean = lambda x: (x * m).sum() / m.sum().clamp(min=1)
        return (mean((((s - target) / net.scale) ** 2).mean(1)) + mean((e - target @ net.w) ** 2) / e_scale
                + .3 * ce(h + shift, torch.from_numpy(data.y[t, i, j])))

    val = data.pick("val", size["val"], np.random.default_rng(1))
    hist, best, keep, wait = [], np.inf, None, 0
    for ep in range(size["epochs"]):
        t0 = time.time()
        idx, extra = data.pick("train", size["epoch"], rng), hazard_pool(data, size["epoch"] // 4, rng)
        plain = np.concatenate([np.ones(len(idx[0])), np.zeros(len(extra[0]))]).astype(np.float32)
        order = rng.permutation(len(plain))
        idx = [np.concatenate([a, x])[order] for a, x in zip(idx, extra)]
        plain = plain[order]
        # Correct for the extra hazard samples so the output stays a true probability.
        seen = np.bincount(data.y[idx[0], idx[1], idx[2]], minlength=len(C.HAZARDS)) / len(plain)
        shift = torch.tensor(np.log((seen + 1e-6) / (freq + 1e-6)), dtype=torch.float32)
        net.train()
        total = 0.
        for s in range(0, len(idx[0]), 256):
            loss = loss_of([a[s:s + 256] for a in idx], plain[s:s + 256], shift)
            opt.zero_grad(); loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1.)
            opt.step()
            total += loss.item() * len(idx[0][s:s + 256])
        sched.step()
        net.eval()
        with torch.no_grad():
            v = np.mean([loss_of([a[s:s + 5000] for a in val]).item() for s in range(0, len(val[0]), 5000)])
        hist.append([total / len(idx[0]), float(v)])
        log(f"  {kind:8s} epoch {ep + 1:2d}  train {hist[-1][0]:.4f}  validation {v:.4f}  {time.time() - t0:.0f} s", flush=True)
        if v < best - 1e-4:
            best, wait, keep = v, 0, {k: x.clone() for k, x in net.state_dict().items()}
        else:
            wait += 1
            if wait >= 4:                                                # early stopping
                break
    net.load_state_dict(keep)
    return net, hist


def alert_limits(p, y):
    """For each hazard, the probability limit with the best F1 on validation data.

    A hazard whose alerts would be wrong more than 9 times in 10 never raises one (limit 2).
    """
    out = [0.]
    for k in range(1, len(C.HAZARDS)):
        pr, rc, th = M.precision_recall_curve(y == k, p[:, k]) if (y == k).sum() >= 5 else ([0], [0], [])
        if len(th) == 0:
            out.append(2.)
            continue
        f = 2 * pr * rc / np.maximum(pr + rc, 1e-9)
        f = np.where(pr >= .1, f, 0)[:-1]
        out.append(float(np.clip(th[f.argmax()], .01, .95)) if f.max() > 0 else 2.)
    return out


def score(name, state_true, state_pred, haz_true, haz_pred, e_true=None, e_pred=None):
    r = {"model": name,
         "state_accuracy": M.accuracy_score(state_true, state_pred),
         "state_macro_f1": M.f1_score(state_true, state_pred, average="macro", labels=np.unique(state_true), zero_division=0),
         "hazard_accuracy": M.accuracy_score(haz_true, haz_pred),
         "hazard_macro_f1": M.f1_score(haz_true, haz_pred, average="macro", labels=np.unique(haz_true), zero_division=0)}
    if e_pred is not None:
        r["eri_mse"] = M.mean_squared_error(e_true, e_pred)
        r["eri_r2"] = M.r2_score(e_true, e_pred)
    return {k: v if isinstance(v, str) else float(v) for k, v in r.items()}


def thin(x, y, n=60):
    k = np.unique(np.linspace(0, len(x) - 1, n).astype(int))
    return [[round(float(a), 4), round(float(b), 4)] for a, b in zip(x[k], y[k])]


def run(mode):
    size = SIZES[mode]
    print("Preparing features")
    data = Data(mode)
    rng = np.random.default_rng(C.SEED)
    t, i, j = data.pick("train", 200000, rng)
    w = fit_weights(data.S[t, i, j], data.y[t, i, j] > 0)
    print("ERI weights: " + ", ".join(f"{n} {x:.2f}" for n, x in zip(C.COMPONENTS, w)))
    freq = np.bincount(data.y[t, i, j], minlength=len(C.HAZARDS)) / len(t)
    print("Hazard share of training samples: " + ", ".join(f"{n} {x:.2%}" for n, x in zip(C.HAZARDS, freq)))

    test = data.pick("test", size["test"], np.random.default_rng(2))
    t, i, j = test
    e_true = E.eri(data.S[t + 1, i, j], w)
    s_true, h_true = E.state(e_true), data.y[t, i, j]

    rows, nets, probs = [], {}, None
    for kind, label in (("cnn_lstm", "CNN LSTM (EcoResonanceAI)"), ("cnn", "CNN only"), ("lstm", "LSTM only")):
        net, hist = train_net(kind, data, w, size, freq)
        val = data.pick("val", size["test"] * 2, np.random.default_rng(4))
        limits = alert_limits(predict(net, data, val)[2], data.y[val])
        _, e, h = predict(net, data, test)
        rows.append(score(label, s_true, E.state(e), h_true, E.choose_hazard(h, limits), e_true, e))
        if kind == "cnn_lstm":
            nets, history, e_hat, probs, keep_limits = net, hist, e, h, limits

    # The classical models get the same facts as flat columns: today, 14 day mean, neighbour mean.
    def table(idx):
        parts = []
        for s in range(0, len(idx[0]), 8192):
            x = data.windows(*(a[s:s + 8192] for a in idx))
            parts.append(np.concatenate([x[:, -1, 1, 1], x[:, :, 1, 1].mean(1), x[:, -1].mean((1, 2))], 1))
        return np.concatenate(parts)

    Xte = table(test)
    makers = {"Random Forest": (size["rf"], lambda cw: RandomForestClassifier(200, class_weight=cw, min_samples_leaf=3, n_jobs=-1, random_state=C.SEED)),
              "SVM": (size["svm"], lambda cw: make_pipeline(StandardScaler(), SVC(C=3, class_weight=cw, cache_size=500)))}
    for name, (n, make) in makers.items():
        print(f"  {name}", flush=True)
        a = data.pick("train", n, np.random.default_rng(3))
        X = table(a)
        ys = E.state(E.eri(data.S[a[0] + 1, a[1], a[2]], w))
        rows.append(score(name, s_true, make(None).fit(X, ys).predict(Xte),
                          h_true, make("balanced").fit(X, data.y[a]).predict(Xte)))
    e_now = E.eri(data.S[t, i, j], w)
    rows.append(score("Same as today (no model)", s_true, E.state(e_now),
                      h_true, data.y[t - C.HAZARD_DAYS, i, j], e_true, e_now))
    common = np.bincount(s_true).argmax()
    rows.append(score("Always the commonest class", s_true, np.full_like(s_true, common),
                      h_true, np.zeros_like(h_true)))

    pred = E.choose_hazard(probs, keep_limits)
    p, r, f, n = M.precision_recall_fscore_support(h_true, pred, labels=range(6), zero_division=0)
    hazards = []
    for k, name in enumerate(C.HAZARDS):
        d = {"name": name, "precision": float(p[k]), "recall": float(r[k]), "f1": float(f[k]),
             "samples": int(n[k]), "auc": None, "ap": None, "roc": [], "pr": []}
        y = h_true == k
        if 0 < y.sum() < len(y):
            fpr, tpr, _ = M.roc_curve(y, probs[:, k])
            pr, rc, _ = M.precision_recall_curve(y, probs[:, k])
            d.update(auc=float(M.roc_auc_score(y, probs[:, k])), ap=float(M.average_precision_score(y, probs[:, k])),
                     roc=thin(fpr, tpr), pr=thin(rc[::-1], pr[::-1]))
        hazards.append(d)

    day = lambda k: str(np.datetime64(int(data.days[k]), "D"))
    result = {
        "mode": mode, "weights": w.tolist(), "alert_limits": keep_limits, "history": history, "models": rows, "hazards": hazards,
        "state_confusion": M.confusion_matrix(s_true, E.state(e_hat), labels=range(4)).tolist(),
        "hazard_confusion": M.confusion_matrix(h_true, pred, labels=range(6)).tolist(),
        "split": {"train": [day(0), day(data.n_train - 1)], "validation": [day(data.n_train), day(data.n_val - 1)],
                  "test": [day(data.n_val), day(len(data.days) - 1)], "test_samples": len(t)}}
    out = C.artifact_dir(mode)
    torch.save(nets.state_dict(), out / "model.pt")
    np.savez_compressed(out / "stats.npz", **data.stats)
    (out / "metrics.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(f"\n{'Model':30s} state acc  state F1  hazard acc  hazard F1   ERI MSE")
    for r in rows:
        mse = f"{r['eri_mse']:.5f}" if "eri_mse" in r else "n/a"
        print(f"{r['model']:30s} {r['state_accuracy']:9.3f} {r['state_macro_f1']:9.3f} {r['hazard_accuracy']:11.3f} {r['hazard_macro_f1']:10.3f}   {mse}")
    if mode == "demo":
        print("\nThese scores come from SIMULATED data. Do not report them.")
    return result


def load(mode):
    d = C.artifact_dir(mode)
    result = json.loads((d / "metrics.json").read_text(encoding="utf-8"))
    net = EcoResonanceNet(result["weights"])
    net.load_state_dict(torch.load(d / "model.pt", weights_only=True))
    net.eval()
    return net, dict(np.load(d / "stats.npz")), result
