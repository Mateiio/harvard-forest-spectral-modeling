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

**Four evaluations, because each answers a different question.**

``leave_campaign_out``  hide a block of ``block`` adjacent field campaigns per
                        round (1, 2 or 3; campaigns in date order). Every plot
                        stays in training on other dates, with its offset.
                        Answers "at a measured plot, on a date with no field
                        trip, how accurate is the model?" A campaign is one
                        field trip (visits within 3 days, WP0).
``leave_year_out``      hide one calendar year per round. Answers the same for
                        a whole year with no field data.
``leave_plot_out``      hide one plot per round (the *held-out plot*). Answers
                        "at a plot whose own readings were not used in
                        training, how accurate is it?"
                        Version A trains without plot offsets. Version B trains
                        with the offsets of the other plots and gives the
                        held-out plot their average. LAI needs the plot's own
                        lowest PAI, which the held-out plot cannot supply, so
                        LAI here is predicted PAI minus the average lowest PAI
                        of the training plots, scored against the held-out
                        plot's actual LAI. ``exclude_neighbours`` also drops,
                        from training, plots that share a 30 m pixel with the
                        held-out plot.
``leave_year_and_plot_out``  hide one calendar year and one fold of plots per
                        round: the plots are split into ``PLOT_FOLDS`` fixed
                        folds, and each round tests one fold in one year and
                        trains only on the other folds in the other years.
                        Answers "at a plot whose own readings were not used in
                        training, on a date with no field campaign, how
                        accurate is it?" Versions A and B and LAI as in
                        ``leave_plot_out``. Plot folds, not single plots, keep
                        the rounds to 11 x 5 = 55.

**Fitting.** Every model is a pipeline: the index and date columns are
standardised (mean 0, SD 1, from the training pairs only), the plot-offset
columns pass through as 0/1, then the regressor. Its settings (for ridge, the
penalty ``alpha``) are tuned inside each round, on that round's training pairs
only, by an inner 5-fold split grouped the same way as the round (campaign
blocks, years or plots; years for ``leave_year_and_plot_out``). The hidden pairs never influence the choice.

``MODEL_KINDS`` lists the regressors compared by ``compare_models()``: ridge,
support vector regression (RBF kernel), random forest and gradient boosting.
Ridge is the default everywhere else.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import r2_score
from sklearn.model_selection import GridSearchCV, GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVR
from threadpoolctl import threadpool_limits

from s8 import data as s8data

PKG = Path(__file__).resolve().parent
OUT = PKG / "out"

INNER_SPLITS = 5
MODEL_KINDS = ["ridge", "svr", "random_forest", "gradient_boosting"]

#: Regressor and the settings tuned inside each round.
GRIDS = {
    "ridge": (lambda: Ridge(), {"alpha": list(np.logspace(-3, 4, 15))}),
    "svr": (lambda: SVR(kernel="rbf"), {"C": [0.1, 0.3, 1, 3, 10, 30],
                                        "epsilon": [0.05, 0.1, 0.2, 0.4, 0.8]}),
    "random_forest": (lambda: RandomForestRegressor(n_estimators=300, random_state=0, n_jobs=1),
                      {"min_samples_leaf": [1, 3, 10], "max_features": [0.33, 0.5, 1.0]}),
    "gradient_boosting": (lambda: HistGradientBoostingRegressor(max_iter=300, random_state=0),
                          {"learning_rate": [0.01, 0.02, 0.05, 0.1],
                           "max_leaf_nodes": [4, 8, 15, 31]}),
}
TARGETS = ["lai", "pai"]
#: Day-of-year inputs, the same for every regressor: one yearly cycle (sin, cos) and
#: the second harmonic, which lets a linear model bend the seasonal wave (flatter
#: winter, lopsided rise and fall). SVR and the tree models could learn that shape
#: from sin and cos alone; they get the same inputs so the comparison is like for like.
CALENDAR = ["sin_doy", "cos_doy", "sin2_doy", "cos2_doy"]
SPECTRAL = ["evi2", "ndvi", "nirv"]
EVALUATIONS = ["leave_campaign_out", "leave_year_out", "leave_plot_out",
               "leave_year_and_plot_out"]
#: Evaluations whose test plots are absent from training (no offset, no own minimum).
PLOT_HELD_OUT = {"leave_plot_out", "leave_year_and_plot_out"}
PLOT_FOLDS = 5                                       # leave_year_and_plot_out
CAMPAIGN_BLOCKS = [1, 2, 3]
SEASON_BINS = [0, 120, 160, 250, 300, 366]          # day of year
SEASON_LABELS = ["winter", "green-up", "peak", "senescence", "late"]
#: Last MODIS date. Scores "before and after 2020" split here because the MODIS
#: comparison (``results.rejected_inputs``) only reaches pairs up to this date.
PERIOD_SPLIT = "2020-12-26"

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
    if evaluation == "leave_year_and_plot_out":
        # group = year * 10 + plot fold; folds fixed by a seeded shuffle of the plot names
        plots = np.random.default_rng(0).permutation(sorted(m["plot"].unique()))
        fold = {p: i % PLOT_FOLDS for i, p in enumerate(plots)}
        return (pd.to_datetime(m["date"]).dt.year * 10 + m["plot"].map(fold)).to_numpy()
    raise ValueError(f"unknown evaluation {evaluation!r}; one of {EVALUATIONS}")


def build(m: pd.DataFrame, cols: list[str], offsets: bool, target: str,
          evaluation: str, block: int = 1) -> Design:
    lai_from_pai = target == "lai" and evaluation in PLOT_HELD_OUT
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
        if d.evaluation == "leave_year_and_plot_out":    # other years AND other plot folds
            tr = (d.groups // 10 != g // 10) & (d.groups % 10 != g % 10)
        if neighbours is not None and d.evaluation == "leave_plot_out":
            tr &= ~np.isin(d.plot, sorted(neighbours.get(g, set())))
        yield tr, te


def make_model(kind: str, n_features: int) -> tuple[Pipeline, dict]:
    """Scaler on the first ``n_features`` columns, plot offsets passed through, regressor."""
    factory, grid = GRIDS[kind]
    scale = ColumnTransformer([("scale", StandardScaler(), list(range(n_features)))],
                              remainder="passthrough")
    return (Pipeline([("scale", scale), ("model", factory())]),
            {f"model__{k}": v for k, v in grid.items()})


def fit_tuned(kind: str, X: np.ndarray, y: np.ndarray, groups: np.ndarray,
              n_features: int, weight: np.ndarray | None = None) -> GridSearchCV:
    """Tune on (X, y) only, by an inner split grouped by ``groups``; refit on all of it.

    ``weight``, if given, is each pair's weight in the regressor's fit (tuning scores
    stay unweighted)."""
    pipe, grid = make_model(kind, n_features)
    inner = GroupKFold(min(INNER_SPLITS, len(np.unique(groups))))
    fit_params = {} if weight is None else {"model__sample_weight": weight}
    return GridSearchCV(pipe, grid, cv=inner, scoring="neg_mean_squared_error",
                        n_jobs=1).fit(X, y, groups=groups, **fit_params)


def _one_round(kind: str, d: Design, tr: np.ndarray, te: np.ndarray,
               weight: np.ndarray | None = None):
    with threadpool_limits(1):
        inner = d.groups[tr] // 10 if d.evaluation == "leave_year_and_plot_out" else d.groups[tr]
        search = fit_tuned(kind, d.X[tr], d.y[tr], inner, d.n_features,
                           None if weight is None else weight[tr])
        Xt = d.X[te]
        if d.evaluation in PLOT_HELD_OUT and d.offset_plots:
            # version B: average the predictions over every training plot's offset
            train_plots = set(d.plot[tr])
            Xt = Xt.copy()
            Xt[:, d.n_features:] = 0
            preds = []
            for i, p in enumerate(d.offset_plots):
                if p in train_plots:
                    Xp = Xt.copy()
                    Xp[:, d.n_features + i] = 1
                    preds.append(search.predict(Xp))
            pred = np.mean(preds, axis=0)
        else:
            pred = search.predict(Xt)
        if d.lai_from_pai:
            pred = pred - pd.Series(d.pai_min[tr], index=d.plot[tr]).groupby(level=0).first().mean()
    return te, pred, search.best_params_


def _plain(v):
    """A tuned setting as a plain int, float or str, for CSV and JSON."""
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return round(float(v), 4)
    return v


def cross_validate(d: Design, kind: str = "ridge", exclude_neighbours: bool = False,
                   n_jobs: int = -1, weight: np.ndarray | None = None
                   ) -> tuple[np.ndarray, dict]:
    """Predictions for every pair from the round that hid it, and their scores.

    Never refits or tunes on the hidden pairs. Rounds run in parallel. ``weight``
    (one per row of ``d``) weights the regressor's fit; scores are unweighted.
    """
    nb = s8data.pixel_neighbours() if exclude_neighbours else None
    out = Parallel(n_jobs=n_jobs)(delayed(_one_round)(kind, d, tr, te, weight)
                                  for tr, te in rounds(d, nb))
    pred = np.full(len(d.y), np.nan)
    chosen = []
    for te, p, params in out:
        pred[te] = p
        chosen.append(tuple(sorted((k.removeprefix("model__"), _plain(v))
                                   for k, v in params.items())))
    common = pd.Series(chosen).value_counts()
    return pred, {**scores(d.y_true, pred), "n": int(len(d.y)),
                  "rounds": int(len(pd.unique(d.groups))),
                  "target_sd": round(float(d.y_true.std()), 4),
                  "model": kind,
                  "settings_most_chosen": dict(common.index[0]),
                  "settings_share": round(float(common.iloc[0] / len(chosen)), 3)}


def evaluate(m: pd.DataFrame, name: str, target: str, evaluation: str,
             block: int = 1, offsets: bool | None = None,
             exclude_neighbours: bool = False, kind: str = "ridge") -> tuple[np.ndarray, dict]:
    """Score one ladder entry. ``offsets`` overrides the ladder's choice."""
    cols, plots = LADDER[name]
    plots = plots if offsets is None else offsets
    return cross_validate(build(m, cols, plots, target, evaluation, block), kind=kind,
                          exclude_neighbours=exclude_neighbours)


#: (evaluation, version, plot offsets) cases every model comparison covers.
CASES = [("leave_campaign_out", "", True), ("leave_year_out", "", True),
         ("leave_plot_out", "A", False), ("leave_plot_out", "B", True),
         ("leave_year_and_plot_out", "A", False), ("leave_year_and_plot_out", "B", True)]


def compare_models(m: pd.DataFrame, path: Path | None = None) -> pd.DataFrame:
    """Every regressor in ``MODEL_KINDS``, on LAI and PAI, in every evaluation.

    Inputs are the indices, the day-of-year terms and plot offsets per ``CASES``.
    Each finished case is appended to ``path`` at once, and cases already in
    ``path`` are skipped, so an interrupted run resumes where it stopped.
    Prints one progress line per case.
    """
    import time
    path = path or OUT / "model_comparison.csv"
    keys = ["model", "evaluation", "version", "target"]
    done = (pd.read_csv(path, keep_default_na=False) if path.exists()
            else pd.DataFrame(columns=keys))
    seen = {tuple(str(v) for v in r) for r in done[keys].itertuples(index=False)}
    todo = [(k, e, v, o, t) for k in MODEL_KINDS for e, v, o in CASES for t in TARGETS
            if (k, e, v, t) not in seen]
    print(f"model comparison: {len(seen)} cases done, {len(todo)} to run -> {path}", flush=True)
    for i, (kind, evaluation, version, offsets, target) in enumerate(todo, 1):
        t0 = time.time()
        _, s = cross_validate(build(m, SPECTRAL + CALENDAR, offsets, target, evaluation),
                              kind=kind)
        row = pd.DataFrame([{"model": kind, "evaluation": evaluation, "version": version,
                             "target": target, **{k: (json.dumps(v) if isinstance(v, dict) else v)
                                                  for k, v in s.items()}}])
        row.to_csv(path, mode="a", header=not path.exists(), index=False)
        print(f"  [{i}/{len(todo)}] {kind} {evaluation} {version or '-'} {target}: "
              f"R2 {s['r2']} ({time.time() - t0:.0f} s)", flush=True)
    return pd.read_csv(path, keep_default_na=False)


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
    rows = []
    for name in ("spectral + calendar", CHOSEN):
        cols, _ = LADDER[name]
        sub = m.dropna(subset=cols + [target, "pai"]).copy()
        sub["pred"], _ = evaluate(sub, name, target, "leave_campaign_out")
        sub["season"] = pd.cut(sub["doy"], SEASON_BINS, labels=SEASON_LABELS)
        for s, part in sub.groupby("season", observed=True):
            rows.append({"features": name, "season": str(s), "n": len(part),
                         "r2": round(float(r2_score(part[target], part["pred"])), 4),
                         "rmse": round(float(np.sqrt(((part[target] - part["pred"]) ** 2)
                                                     .mean())), 4),
                         "target_sd": round(float(part[target].std()), 4)})
    return pd.DataFrame(rows)


def predictions(m: pd.DataFrame, target: str = "lai",
                evaluation: str = "leave_campaign_out", extra: list[str] | None = None
                ) -> pd.DataFrame:
    """Every pair with the chosen model's prediction from the round that hid it.

    Adds ``season``, ``period`` (split at ``PERIOD_SPLIT``) and ``t_year`` (decimal
    year). ``extra`` appends inputs to the chosen model, for what-if checks only.
    """
    cols, offsets = LADDER[CHOSEN]
    m = m.copy()
    m["t_year"] = pd.to_datetime(m["date"]).dt.year + (m["doy"] - 1) / 365
    cols = cols + (extra or [])
    sub = m.dropna(subset=cols + [target, "pai"]).copy()
    sub["pred"], _ = cross_validate(build(sub, cols, offsets, target, evaluation))
    sub["season"] = pd.cut(sub["doy"], SEASON_BINS, labels=SEASON_LABELS).astype(str)
    sub["period"] = np.where(pd.to_datetime(sub["date"]) <= PERIOD_SPLIT,
                             "2015 to 2020", "2021 to 2025")
    return sub


def skill_by(sub: pd.DataFrame, by: str | list[str], target: str = "lai") -> pd.DataFrame:
    """Scores of ``predictions()`` output within each group, with what could explain them.

    ``target_sd`` matters: R² falls when the spread of the target falls, even at the
    same RMSE. ``peak_share`` and ``sentinel2_share`` show the season and sensor mix.
    """
    rows = []
    for key, g in sub.groupby(by, sort=True):
        key = key if isinstance(key, tuple) else (key,)
        rows.append({**dict(zip([by] if isinstance(by, str) else by, key)),
                     "pairs": len(g), "campaigns": g["campaign_id"].nunique(),
                     **scores(g[target].to_numpy(float), g["pred"].to_numpy(float)),
                     "target_sd": round(float(g[target].std()), 4),
                     "peak_share": round(float((g["season"] == "peak").mean()), 3),
                     "sentinel2_share": round(float((g["product"] == "S30").mean()), 3),
                     "mean_days_apart": round(float(g["days_apart"].abs().mean()), 2)})
    return pd.DataFrame(rows)


def fit_final(m: pd.DataFrame, target: str = "lai") -> tuple[GridSearchCV, Design]:
    """The chosen ridge model on every pair, alpha tuned by campaign-grouped inner split."""
    cols, plots = LADDER[CHOSEN]
    d = build(m, cols, plots, target, "leave_campaign_out")
    return fit_tuned("ridge", d.X, d.y, d.groups, d.n_features), d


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
    pd.DataFrame({"term": dd.names,
                  "coef_on_scaled_inputs": fitted.best_estimator_["model"].coef_}).to_csv(
        OUT / "coefficients.csv", index=False)

    ev = lambda name, t, e, **kw: evaluate(m, name, t, e, **kw)[1]
    summary = {
        "chosen": CHOSEN, "alpha_final_fit": float(fitted.best_params_["model__alpha"]),
        "target": "lai (= pai - min pai per plot, minimum over readings from 2015 on)",
        "n_pairs": int(len(m)), "n_plots": int(m["plot"].nunique()),
        "n_campaigns": int(m["campaign_id"].nunique()),
        "window": [str(m["date"].min().date()), str(m["date"].max().date())],
        **{f"{e}_{t}": ev(CHOSEN, t, e) for e in ("leave_campaign_out", "leave_year_out")
           for t in TARGETS},
        **{f"leave_plot_out_A_{t}": ev(CHOSEN, t, "leave_plot_out", offsets=False)
           for t in TARGETS},
        **{f"leave_plot_out_B_{t}": ev(CHOSEN, t, "leave_plot_out") for t in TARGETS},
        **{f"leave_year_and_plot_out_A_{t}": ev(CHOSEN, t, "leave_year_and_plot_out",
                                                offsets=False) for t in TARGETS},
        **{f"leave_year_and_plot_out_B_{t}": ev(CHOSEN, t, "leave_year_and_plot_out")
           for t in TARGETS},
        "baseline_calendar_only": ev("calendar only", "lai", "leave_campaign_out"),
        "variance_budget": variance_budget(m),
        "sza_vs_calendar": sza_is_the_calendar(m),
    }
    (OUT / "results_summary.json").write_text(json.dumps(summary, indent=2), "utf8")
    return ladder, summary
