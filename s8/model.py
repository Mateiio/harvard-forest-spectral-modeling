"""Fit and score the retrieval. `python -m s8 fit` -> s8/out/

**Terms.**

*pair*          one ground reading at one plot, matched to the nearest clear
                satellite pass of that plot within 3 days (``s8.data``).
*plot offset*   one 0/1 input column per plot. Ridge learns one coefficient per
                column: the plot's persistent difference from what the indices
                and the date predict, in units of the target.
*round*         one fit: some pairs are hidden, the model is trained on the
                rest and predicts the hidden ones. Scores pool every round's
                predictions.

**Three evaluations, because each answers a different question.**

``leave_campaign_out``  hide a block of ``block`` adjacent field campaigns per
                        round (1, 2 or 3; campaigns in date order). Every plot
                        stays in training on other dates, with its offset.
                        Answers "at a measured plot, on a date with no field
                        trip, how accurate is the model?" A campaign is one
                        field trip (visits within 3 days, WP0).
``leave_year_out``      hide one calendar year per round. Answers the same for
                        a whole year with no field data.
``leave_plot_out``      hide one plot per round (the *held-out plot*). Answers
                        "at a plot with no ground data, how accurate is it?"
                        Version A trains without plot offsets. Version B trains
                        with the offsets of the other plots and gives the
                        held-out plot their average. LAI needs the plot's own
                        lowest PAI, which the held-out plot cannot supply, so
                        LAI here is predicted PAI minus the average lowest PAI
                        of the training plots, scored against the held-out
                        plot's actual LAI. ``exclude_neighbours`` also drops,
                        from training, plots that share a 30 m pixel with the
                        held-out plot.

**Ridge, not a random forest.** Measured, not assumed; see
``results.random_forest_check()``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import r2_score

from s8 import data as s8data

PKG = Path(__file__).resolve().parent
OUT = PKG / "out"

ALPHA = 1.0
TARGETS = ["lai", "pai"]
CALENDAR = ["sin_doy", "cos_doy", "doy"]
SPECTRAL = ["evi2", "ndvi", "nirv"]
EVALUATIONS = ["leave_campaign_out", "leave_year_out", "leave_plot_out"]
CAMPAIGN_BLOCKS = [1, 2, 3]

#: The ladder every run reports. The bool toggles the plot offsets.
LADDER: dict[str, tuple[list[str], bool]] = {
    "calendar only":                     (CALENDAR, False),
    "evi2 only":                         (["evi2"], False),
    "ndvi only":                         (["ndvi"], False),
    "spectral only":                     (SPECTRAL, False),
    "spectral + calendar":               (SPECTRAL + CALENDAR, False),
    "plot offset + calendar":            (CALENDAR, True),
    "spectral + calendar + plot offset": (SPECTRAL + CALENDAR, True),
    "+ sza (rejected)":                  (SPECTRAL + CALENDAR + ["sza"], True),
}

#: The configuration S8 ships.
CHOSEN = "spectral + calendar + plot offset"


@dataclass
class Design:
    """A feature matrix, its target, and the grouping that defines the rounds."""
    X: np.ndarray
    y: np.ndarray                 # what the model is fitted to
    y_true: np.ndarray            # what predictions are scored against
    groups: np.ndarray            # one round per distinct value
    evaluation: str
    plot: np.ndarray
    pai_min: np.ndarray
    lai_from_pai: bool = False    # LAI in leave_plot_out: fit PAI, subtract training wood
    n_features: int = 0           # columns before the plot offsets
    offset_plots: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)


def groups_for(m: pd.DataFrame, evaluation: str, block: int = 1) -> np.ndarray:
    """The round each pair belongs to."""
    if evaluation == "leave_campaign_out":
        first = m.groupby("campaign_id")["date"].min().sort_values()
        rank = pd.Series(np.arange(len(first)), index=first.index)
        return (m["campaign_id"].map(rank) // block).to_numpy()
    if evaluation == "leave_year_out":
        return pd.to_datetime(m["date"]).dt.year.to_numpy()
    if evaluation == "leave_plot_out":
        return m["plot"].to_numpy()
    raise ValueError(f"unknown evaluation {evaluation!r}; one of {EVALUATIONS}")


def build(m: pd.DataFrame, cols: list[str], offsets: bool, target: str,
          evaluation: str, block: int = 1) -> Design:
    lai_from_pai = target == "lai" and evaluation == "leave_plot_out"
    m = m.dropna(subset=cols + [target, "pai"])
    blocks, names = [m[cols].to_numpy(float)], list(cols)
    offset_plots: list[str] = []
    if offsets:
        d = pd.get_dummies(m["plot"], prefix="plot")
        blocks.append(d.to_numpy(float))
        names += list(d.columns)
        offset_plots = [c.removeprefix("plot_") for c in d.columns]
    y_true = m[target].to_numpy(float)
    y = m["pai"].to_numpy(float) if lai_from_pai else y_true
    return Design(np.hstack(blocks), y, y_true, groups_for(m, evaluation, block),
                  evaluation, m["plot"].to_numpy(), m["pai_min"].to_numpy(float),
                  lai_from_pai, len(cols), offset_plots, names)


def scores(y: np.ndarray, pred: np.ndarray) -> dict:
    resid = y - pred
    return {"r2": round(float(r2_score(y, pred)), 4),
            "rmse": round(float(np.sqrt((resid ** 2).mean())), 4),
            "mae": round(float(np.abs(resid).mean()), 4),
            "bias": round(float((pred - y).mean()), 4),
            "pearson_r": round(float(np.corrcoef(y, pred)[0, 1]), 4)}


def rounds(d: Design, neighbours: dict[str, set[str]] | None = None):
    """(train mask, test mask) for each round. ``neighbours`` only for leave_plot_out."""
    for g in pd.unique(d.groups):
        te = d.groups == g
        tr = ~te
        if neighbours is not None and d.evaluation == "leave_plot_out":
            tr &= ~np.isin(d.plot, sorted(neighbours.get(g, set())))
        yield tr, te


def cross_validate(d: Design, alpha: float = ALPHA,
                   exclude_neighbours: bool = False) -> tuple[np.ndarray, dict]:
    """Predictions for every pair from the round that hid it, and their scores.

    Never refits on the hidden pairs.
    """
    nb = s8data.pixel_neighbours() if exclude_neighbours else None
    pred = np.full(len(d.y), np.nan)
    for tr, te in rounds(d, nb):
        model = Ridge(alpha=alpha).fit(d.X[tr], d.y[tr])
        pred[te] = model.predict(d.X[te])
        if d.evaluation == "leave_plot_out" and d.offset_plots:
            # version B: the held-out plot gets the training plots' average offset
            train_plots = set(d.plot[tr])
            coef = model.coef_[d.n_features:]
            seen = [i for i, p in enumerate(d.offset_plots) if p in train_plots]
            held = [i for i, p in enumerate(d.offset_plots) if p not in train_plots]
            pred[te] += coef[seen].mean() - d.X[te][:, [d.n_features + i for i in held]] @ coef[held]
        if d.lai_from_pai:
            wood = pd.Series(d.pai_min[tr], index=d.plot[tr]).groupby(level=0).first().mean()
            pred[te] -= wood
    return pred, {**scores(d.y_true, pred), "n": int(len(d.y)),
                  "rounds": int(len(pd.unique(d.groups))),
                  "target_sd": round(float(d.y_true.std()), 4)}


def evaluate(m: pd.DataFrame, name: str, target: str, evaluation: str,
             block: int = 1, offsets: bool | None = None,
             exclude_neighbours: bool = False) -> tuple[np.ndarray, dict]:
    """Score one ladder entry. ``offsets`` overrides the ladder's choice."""
    cols, plots = LADDER[name]
    plots = plots if offsets is None else offsets
    return cross_validate(build(m, cols, plots, target, evaluation, block),
                          exclude_neighbours=exclude_neighbours)


def run_ladder(m: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for target in TARGETS:
        for name, (cols, plots) in LADDER.items():
            for evaluation in EVALUATIONS:
                _, s = evaluate(m, name, target, evaluation)
                rows.append({"target": target, "features": name, "evaluation": evaluation,
                             "plot_offsets": plots, **s})
    return pd.DataFrame(rows)


def season_skill(m: pd.DataFrame, target: str = "lai") -> pd.DataFrame:
    """Where the skill lives, with and without the plot offset (leave-campaign-out).

    Reported because the pooled number hides the failure: the indices saturate
    once the canopy closes, and without plot offsets the model has little skill
    there.
    """
    bins = [0, 120, 160, 250, 300, 366]
    labels = ["winter", "green-up", "peak", "senescence", "late"]
    rows = []
    for name in ("spectral + calendar", CHOSEN):
        cols, _ = LADDER[name]
        sub = m.dropna(subset=cols + [target, "pai"]).copy()
        sub["pred"], _ = evaluate(sub, name, target, "leave_campaign_out")
        sub["season"] = pd.cut(sub["doy"], bins, labels=labels)
        for s, part in sub.groupby("season", observed=True):
            rows.append({"features": name, "season": str(s), "n": len(part),
                         "r2": round(float(r2_score(part[target], part["pred"])), 4),
                         "rmse": round(float(np.sqrt(((part[target] - part["pred"]) ** 2)
                                                     .mean())), 4),
                         "target_sd": round(float(part[target].std()), 4)})
    return pd.DataFrame(rows)


def fit_final(m: pd.DataFrame, target: str = "lai",
              alpha: float = ALPHA) -> tuple[Ridge, Design]:
    cols, plots = LADDER[CHOSEN]
    d = build(m, cols, plots, target, "leave_campaign_out")
    return Ridge(alpha=alpha).fit(d.X, d.y), d


def variance_budget(m: pd.DataFrame, target: str = "lai") -> dict:
    """How the target's variance splits, before any model sees it."""
    y = m[target]
    between_date = m.groupby("date")[target].transform("mean")
    plot_mean = m.groupby("plot")[target].transform("mean")
    tot = float(y.var())
    return {"total": round(tot, 4),
            "between_date_frac": round(float(between_date.var()) / tot, 4),
            "within_date_frac": round(float((y - between_date).var()) / tot, 4),
            "static_plot_frac": round(float(plot_mean.var()) / tot, 4)}


def sza_is_the_calendar(m: pd.DataFrame) -> dict:
    """Regress SZA on a day-of-year harmonic. The reason SZA is not a feature."""
    s = m.dropna(subset=["sza"])
    X = np.c_[s["sin_doy"], s["cos_doy"], np.ones(len(s))]
    beta, *_ = np.linalg.lstsq(X, s["sza"].to_numpy(float), rcond=None)
    resid = s["sza"].to_numpy(float) - X @ beta
    return {"r2": round(1 - float(resid.var()) / float(s["sza"].var()), 4),
            "residual_sd_deg": round(float(resid.std()), 3),
            "sza_range": [round(float(s["sza"].min()), 1),
                          round(float(s["sza"].max()), 1)],
            "vza_max": round(float(m["vza"].max()), 1)}


def run() -> tuple[pd.DataFrame, dict]:
    m = s8data.load_pairs()
    OUT.mkdir(exist_ok=True)

    ladder = run_ladder(m)
    ladder.to_csv(OUT / "cv_results.csv", index=False)
    season_skill(m).to_csv(OUT / "season_skill.csv", index=False)

    cols, _ = LADDER[CHOSEN]
    pred, _ = evaluate(m, CHOSEN, "lai", "leave_campaign_out")
    oof = m.dropna(subset=cols + ["lai", "pai"])[
        ["date", "plot", "doy", "lai", "pai", "days_apart"] + cols].copy()
    oof["pred_lai"] = pred
    oof["resid"] = oof["lai"] - oof["pred_lai"]
    oof.to_csv(OUT / "oof_predictions.csv", index=False)

    fitted, dd = fit_final(m)
    pd.DataFrame({"term": dd.names, "coef": fitted.coef_}).to_csv(
        OUT / "coefficients.csv", index=False)

    ev = lambda name, t, e, **kw: evaluate(m, name, t, e, **kw)[1]
    summary = {
        "chosen": CHOSEN, "alpha": ALPHA,
        "target": "lai (= pai - min pai per plot, minimum over readings from 2015 on)",
        "n_pairs": int(len(m)), "n_plots": int(m["plot"].nunique()),
        "n_campaigns": int(m["campaign_id"].nunique()),
        "window": [str(m["date"].min().date()), str(m["date"].max().date())],
        **{f"{e}_{t}": ev(CHOSEN, t, e) for e in ("leave_campaign_out", "leave_year_out")
           for t in TARGETS},
        **{f"leave_plot_out_A_{t}": ev(CHOSEN, t, "leave_plot_out", offsets=False)
           for t in TARGETS},
        **{f"leave_plot_out_B_{t}": ev(CHOSEN, t, "leave_plot_out") for t in TARGETS},
        "baseline_calendar_only": ev("calendar only", "lai", "leave_campaign_out"),
        "variance_budget": variance_budget(m),
        "sza_vs_calendar": sza_is_the_calendar(m),
    }
    (OUT / "results_summary.json").write_text(json.dumps(summary, indent=2), "utf8")
    return ladder, summary
