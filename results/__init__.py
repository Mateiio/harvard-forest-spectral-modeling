"""Every headline number in this project, each made by one small function.

The notebooks in ``notebooks/`` and the README quote numbers. This module is
where those numbers come from. Each function below reads the files that the
packages write (``wp0/out``, ``s1/out``, ``s7/out``, ``s8/out``) and returns a
small table or dictionary. Where a number comes from a model, the function
refits the model here rather than reading a saved score, so you can see the
exact code that produced it.

    python -m results                 print the scorecard
    python -m results --code NAME     print the source of one function
    python -m results --list          list the functions

From Python::

    import results
    results.scorecard()               # one row per headline number
    results.model_ladder()            # any single result
    results.show_code("model_ladder") # the code behind it

Before running: ``python -m wp0 run``, the S1 pipeline, ``python -m s7 run`` and
``python -m s8 run`` must have written their ``out/`` folders. See
``docs/recreating-the-results.md``.
"""

from __future__ import annotations

import functools
import inspect
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
WP0_OUT = ROOT / "wp0" / "out"
S1_OUT = ROOT / "s1" / "out"
S7_OUT = ROOT / "s7" / "out"
S8_OUT = ROOT / "s8" / "out"

SEASONS = ["winter", "green-up", "peak", "senescence", "late"]
SEASON_BOUNDS = [0, 120, 160, 250, 300, 366]     # day of year, same as s8.model


# ---------------------------------------------------------------- the data


def ground_record() -> dict:
    """The cleaned ground measurements (Harvard Forest dataset HF069).

    One row is one plot on one date. Labels that are not real plots are
    already removed by ``python -m wp0 run``.
    """
    g = pd.read_csv(WP0_OUT / "hf069_plot_clean.csv", parse_dates=["date"])
    return {"rows": len(g),
            "plots": int(g["plot"].nunique()),
            "field_campaigns": int(g["campaign_id"].nunique()),
            "first": str(g["date"].min().date()),
            "last": str(g["date"].max().date())}


def satellite_record() -> dict:
    """The rebuilt satellite record: one row per plot per satellite pass.

    "Usable" means the plot's 30 m cell was clear (no cloud, shadow, snow,
    high aerosol, fill or impossible reflectance) on that pass.
    """
    c = pd.read_csv(S1_OUT / "hf365_v2_candidate.csv", parse_dates=["date"])
    u = c[c["single_usable"]]
    return {"plot_passes": len(c),
            "usable_plot_passes": len(u),
            "passes": int(c["date"].nunique()),
            "passes_with_a_usable_plot": int(u["date"].nunique()),
            "plots": int(c["plot"].nunique()),
            "first_usable": str(u["date"].min().date()),
            "last_usable": str(u["date"].max().date())}


def cloud_mask_funnel() -> pd.DataFrame:
    """How many 30 m cell observations survive quality masking, and why the rest don't."""
    p = pd.read_csv(S1_OUT / "hls_v2_pixels.csv", usecols=["usable", "rejected_reason"])
    reason = p["rejected_reason"].fillna("kept").replace({
        "fmask": "cloud, shadow, snow or high aerosol (quality layer)",
        "reflectance_out_of_range": "impossible reflectance",
        "fill": "missing value (fill)"})
    t = reason.value_counts().rename_axis("outcome").reset_index(name="cell_observations")
    t["percent"] = (100 * t["cell_observations"] / len(p)).round(1)
    t = t.sort_values("cell_observations", ascending=False, ignore_index=True)
    t.index = t.index + 1
    return t


def matched_pairs() -> dict:
    """Ground measurements matched to a usable satellite pass within 3 days."""
    from s8 import data as s8data
    m = s8data.load_pairs()
    return {"pairs": len(m),
            "plots": int(m["plot"].nunique()),
            "field_campaigns": int(m["campaign_id"].nunique()),
            "first": str(m["date"].min().date()),
            "last": str(m["date"].max().date()),
            "median_days_apart": float(m["days_apart"].median())}


def wood_in_winter_reading() -> dict:
    """How much of the ground instrument's reading is wood, not leaves.

    The ground instrument (LAI-2000/2200) cannot tell a leaf from a branch, so
    the column named ``lai`` in HF069 is really plant area index (PAI). The
    site-level file carries both the all-surface mean and a deciduous-leaf
    mean. Before day 100 the trees are bare, so the gap between them is wood.
    Reads ``HF069/hf069-02-lai-site.csv`` from ``HF_DATA_ROOT``.
    """
    from wp0 import io as wio
    site = pd.read_csv(wio.RAW["hf069_site"], parse_dates=["date"])
    off = site[site["doy"] < 100]
    return {"winter_readings": len(off),
            "plant_area_index": round(float(off["all_mean"].mean()), 2),
            "leaf_area_index": round(float(off["decid_mean"].mean()), 2),
            "wood": round(float(off["all_mean"].mean() - off["decid_mean"].mean()), 2)}


# --------------------------------------------------------------- the model


def _cv(m: pd.DataFrame, name: str, evaluation: str = "leave_campaign_out",
        target: str = "lai", **kw) -> tuple[np.ndarray, dict]:
    from s8 import model as s8model
    return s8model.evaluate(m, name, target, evaluation, **kw)


PLAIN_NAMES = {
    "calendar only": "Date only (no satellite)",
    "evi2 only": "EVI2 only",
    "ndvi only": "NDVI only",
    "spectral only": "EVI2 + NDVI + NIRv",
    "spectral + calendar": "Satellite + date",
    "plot offset + calendar": "Date + plot offset (no satellite)",
    "spectral + calendar + plot offset": "Satellite + date + plot offset (the model)",
    "+ sza (rejected)": "The model + sun angle",
}

EVALUATION_NAMES = {
    "leave_campaign_out": "leave-campaign-out",
    "leave_year_out": "leave-year-out",
    "leave_plot_out": "leave-plot-out",
    "leave_year_and_plot_out": "leave-year-and-plot-out",
}


def model_ladder() -> pd.DataFrame:
    """Refit every model from the matched pairs and score it, LAI, leave-campaign-out.

    Ridge regression. Each round hides one field campaign and trains on the
    other 91, so a field trip is never split between training and testing.
    Sorted best first.
    """
    from s8 import data as s8data, model as s8model
    m = s8data.load_pairs()
    rows = []
    for name in s8model.LADDER:
        _, s = _cv(m, name)
        rows.append({"model": PLAIN_NAMES[name], "inputs": name,
                     "r2": s["r2"], "rmse_lai": s["rmse"], "pearson_r": s["pearson_r"],
                     "pairs": s["n"]})
    t = pd.DataFrame(rows).sort_values("r2", ascending=False, ignore_index=True)
    t.index = t.index + 1
    return t


def main_scores() -> pd.DataFrame:
    """The model and the date-only baseline, scored on LAI and PAI in all four evaluations.

    Evaluations (defined in ``s8.model``):

    1. leave-campaign-out: one field campaign hidden per round (92 rounds).
       Every plot keeps its plot offset.
    2. leave-year-out: one calendar year hidden per round (11 rounds).
    3. leave-plot-out: one plot hidden per round (37 rounds).
       Version A: trained without plot offsets.
       Version B: trained with the other plots' offsets; the held-out plot
       gets their average.
       LAI: predicted PAI minus the average lowest PAI of the training plots,
       scored against the held-out plot's actual LAI.
    4. leave-year-and-plot-out: one calendar year and one of five plot folds hidden
       per round (55 rounds); training keeps only the other years and the other
       folds. A plot whose own readings were not used in training, on a date with
       no field campaign. Versions A and B and LAI as in leave-plot-out.

    ``rmse``, ``mae`` and ``bias`` (prediction minus truth) are in the units of
    ``target``.
    """
    from s8 import data as s8data, model as s8model
    m = s8data.load_pairs()
    model, base = PLAIN_NAMES[s8model.CHOSEN], PLAIN_NAMES["calendar only"]
    rows = [("leave_campaign_out", "", model, s8model.CHOSEN, None),
            ("leave_year_out", "", model, s8model.CHOSEN, None),
            ("leave_plot_out", "A", "Satellite + date (no plot offset)", s8model.CHOSEN, False),
            ("leave_plot_out", "B", model + ", held-out plot at average offset",
             s8model.CHOSEN, True),
            ("leave_year_and_plot_out", "A", "Satellite + date (no plot offset)",
             s8model.CHOSEN, False),
            ("leave_year_and_plot_out", "B", model + ", held-out plot at average offset",
             s8model.CHOSEN, True),
            ("leave_campaign_out", "", base, "calendar only", None),
            ("leave_year_out", "", base, "calendar only", None),
            ("leave_plot_out", "A", base, "calendar only", None),
            ("leave_year_and_plot_out", "A", base, "calendar only", None)]
    out = []
    for evaluation, version, label, name, offsets in rows:
        for target in s8model.TARGETS:
            _, s = _cv(m, name, evaluation, target, offsets=offsets)
            out.append({"evaluation": EVALUATION_NAMES[evaluation], "version": version,
                        "model": label, "target": target,
                        **{k: s[k] for k in ("r2", "rmse", "mae", "bias", "pearson_r")},
                        "pairs": s["n"], "rounds": s["rounds"]})
    t = pd.DataFrame(out)
    t.index = t.index + 1
    return t


def skill_over_calendar() -> pd.DataFrame:
    """What the model adds over a model that knows only the day of year, per evaluation.

    "Day of year only" is a ridge model whose inputs are the day-of-year terms
    (``s8.model.CALENDAR``: sine and cosine over one and over half a year), fitted and scored in
    the same rounds as the full model. "Day of year + plot offset" adds the per-plot
    constant, so the full model differs from it only by the satellite indices.
    ``error_removed`` = 1 - (RMSE_model / RMSE_baseline)², the share of the baseline's
    squared error the model removes. Reads ``s8/out/cv_results.csv``.
    """
    cv = pd.read_csv(S8_OUT / "cv_results.csv").set_index(["target", "evaluation", "features"])
    cases = [("leave_campaign_out", "", "spectral + calendar + plot offset", "plot offset + calendar"),
             ("leave_year_out", "", "spectral + calendar + plot offset", "plot offset + calendar"),
             ("leave_plot_out", "A", "spectral + calendar", "calendar only"),
             ("leave_plot_out", "B", "spectral + calendar + plot offset", "plot offset + calendar"),
             ("leave_year_and_plot_out", "A", "spectral + calendar", "calendar only"),
             ("leave_year_and_plot_out", "B", "spectral + calendar + plot offset",
              "plot offset + calendar")]
    rows = []
    for target in ("lai", "pai"):
        for ev, version, model, with_offset in cases:
            m, c = cv.loc[(target, ev, model)], cv.loc[(target, ev, "calendar only")]
            o = cv.loc[(target, ev, with_offset)]
            rows.append({"evaluation": EVALUATION_NAMES[ev], "version": version, "target": target,
                         "r2_model": m["r2"], "r2_day_of_year_only": c["r2"],
                         "r2_gain": round(m["r2"] - c["r2"], 4),
                         "error_removed": round(1 - (m["rmse"] / c["rmse"]) ** 2, 3),
                         "r2_day_of_year_plus_offset": o["r2"],
                         "r2_gain_from_satellite": round(m["r2"] - o["r2"], 4)})
    t = pd.DataFrame(rows)
    t.index = t.index + 1
    return t


def campaign_block_check() -> pd.DataFrame:
    """Leave-campaign-out with 1, 2 or 3 adjacent campaigns hidden per round, and leave-year-out.

    The model with plot offsets. If neighbouring campaigns in training were
    doing the work, the score would fall as more of them are hidden.
    """
    from s8 import data as s8data, model as s8model
    m = s8data.load_pairs()
    out = []
    cases = [(f"{n} adjacent campaign{'s' if n > 1 else ''}", "leave_campaign_out", n)
             for n in s8model.CAMPAIGN_BLOCKS] + [("1 year", "leave_year_out", 1)]
    for label, evaluation, block in cases:
        row = {"hidden_per_round": label}
        for target in s8model.TARGETS:
            _, s = _cv(m, s8model.CHOSEN, evaluation, target, block=block)
            row["rounds"] = s["rounds"]
            row[f"r2_{target}"], row[f"rmse_{target}"] = s["r2"], s["rmse"]
        out.append(row)
    t = pd.DataFrame(out)
    t.index = t.index + 1
    return t


def shared_pixels() -> pd.DataFrame:
    """The 30 m pixels that cover more than one plot."""
    from s1 import io as sio
    cw = pd.read_csv(sio.WP0_INPUTS["crosswalk_hls"])
    cw = cw.sort_values(["hls_pixel", "plot"])
    cw["share"] = cw["plot"] + " " + cw["overlap_frac"].map("{:.2f}".format)
    t = (cw.groupby("hls_pixel")
           .agg(n_plots=("plot", "nunique"),
                plot_and_share_of_plot=("share", ", ".join))
           .query("n_plots > 1").reset_index())
    t.index = t.index + 1
    return t


def shared_pixel_check() -> pd.DataFrame:
    """Leave-plot-out, with and without the held-out plot's pixel-sharing neighbours in training.

    A neighbour is a plot that shares at least one 30 m pixel with the
    held-out plot (``shared_pixels()``). Training on it lets the model see
    part of the held-out plot's satellite signal.
    """
    from s8 import data as s8data, model as s8model
    m = s8data.load_pairs()
    out = []
    for version, offsets in (("A", False), ("B", True)):
        for excl in (False, True):
            row = {"version": version, "neighbours_in_training": not excl}
            for target in s8model.TARGETS:
                _, s = _cv(m, s8model.CHOSEN, "leave_plot_out", target,
                           offsets=offsets, exclude_neighbours=excl)
                row[f"r2_{target}"], row[f"rmse_{target}"] = s["r2"], s["rmse"]
            out.append(row)
    t = pd.DataFrame(out)
    t.index = t.index + 1
    return t


def pair_pixel_coverage() -> pd.DataFrame:
    """How the satellite value of each pair was made, summarised.

    Per pair: pixels covering the plot, pixels usable on the pass date, and
    the share of the plot covered by usable pixels (``weight_coverage``). The
    per-pixel detail is ``s8/out/pair_pixels.csv`` (one row per pair and
    pixel), written by ``python -m s8 build``.
    """
    from s8 import data as s8data
    m = s8data.load_pairs()
    m["coverage_band"] = pd.cut(m["weight_coverage"], [-0.01, 0.5, 0.999, 1.0],
                                labels=["under half", "half to almost all", "all"])
    m["n_pixels_touched"] = m["n_pixels_touched"].astype(int)
    t = (m.groupby(["n_pixels_touched", "coverage_band"], observed=False)
           .size().unstack(fill_value=0))
    t.columns = [f"plot covered by usable pixels: {c}" for c in t.columns]
    t["pairs"] = t.sum(axis=1)
    t = t.reset_index().rename(columns={"n_pixels_touched": "pixels_covering_plot"})
    t.index = t.index + 1
    return t


MODEL_NAMES = {"ridge": "ridge regression", "svr": "support vector regression (RBF)",
               "random_forest": "random forest", "gradient_boosting": "gradient boosting"}


def model_comparison() -> pd.DataFrame:
    """Four regressors, LAI and PAI, in every evaluation, settings tuned inside each round.

    Same inputs as the chosen model (indices, day-of-year terms ``s8.model.CALENDAR``,
    plot offsets; leave-plot-out version A drops the offsets).
    Each round tunes the regressor's settings on its training pairs only. Read from
    ``s8/out/model_comparison.csv``, which ``python -m s8 compare`` writes with
    ``s8.model.compare_models()`` (too slow to refit here).
    """
    c = pd.read_csv(S8_OUT / "model_comparison.csv", keep_default_na=False)
    c["evaluation"] = c["evaluation"].map(EVALUATION_NAMES)
    c["model"] = c["model"].map(MODEL_NAMES)
    t = c[["evaluation", "version", "target", "model", "r2", "rmse",
           "mae", "bias", "pearson_r", "rounds", "settings_most_chosen", "settings_share"]]
    t = t.sort_values(["evaluation", "version", "target", "r2"],
                      ascending=[True, True, True, False], ignore_index=True)
    t.index = t.index + 1
    return t


def random_forest_check() -> pd.DataFrame:
    """Ridge regression against a random forest: LAI, leave-campaign-out, tuned in each round.

    The two rows of ``model_comparison()`` that answer this; one source for the
    number everywhere.
    """
    t = model_comparison()
    t = t[(t["evaluation"] == "leave-campaign-out") & (t["target"] == "lai")
          & t["model"].isin(["ridge regression", "random forest"])][["model", "r2", "rmse"]]
    t = t.reset_index(drop=True)
    t.index = t.index + 1
    return t


def predictions() -> pd.DataFrame:
    """Out-of-fold predictions of the chosen model, one row per matched pair."""
    from s8 import data as s8data, model as s8model
    m = s8data.load_pairs()
    cols, _ = s8model.LADDER[s8model.CHOSEN]
    sub = m.dropna(subset=cols + ["lai", "pai"]).copy()
    sub["predicted_lai"], _ = _cv(sub, s8model.CHOSEN)
    sub["error"] = sub["predicted_lai"] - sub["lai"]
    sub["season"] = pd.cut(sub["doy"], SEASON_BOUNDS, labels=SEASONS)
    return sub[["date", "plot", "doy", "season", "lai", "predicted_lai", "error"]]


def score_interval(n_boot: int = 2000, seed: int = 0) -> pd.DataFrame:
    """95% intervals for the chosen model's R², and for what adding the sun angle changes.

    Leave-campaign-out, LAI. The held-out predictions are resampled by whole field
    campaign (a campaign's readings stay together), ``n_boot`` times; each resample
    rescored. The sun-angle row resamples both models' predictions with the same
    campaigns, so it is the interval of the difference.
    """
    from s8 import data as s8data, model as s8model
    m = s8data.load_pairs()
    base = s8model.predictions(m)
    sza = s8model.predictions(m, extra=["sza"])
    assert (base.index == sza.index).all()
    y, p0, p1 = base["lai"].to_numpy(), base["pred"].to_numpy(), sza["pred"].to_numpy()
    camp = base["campaign_id"].to_numpy()
    ids = np.unique(camp)
    rows_of = {c: np.flatnonzero(camp == c) for c in ids}
    rng = np.random.default_rng(seed)

    def r2(yy, pp):
        return 1 - ((yy - pp) ** 2).sum() / ((yy - yy.mean()) ** 2).sum()

    model, diff = [], []
    for _ in range(n_boot):
        i = np.concatenate([rows_of[c] for c in rng.choice(ids, len(ids))])
        model.append(r2(y[i], p0[i]))
        diff.append(r2(y[i], p1[i]) - r2(y[i], p0[i]))
    rows = [{"quantity": "R², the model", "value": round(r2(y, p0), 4),
             "low_95": round(float(np.percentile(model, 2.5)), 4),
             "high_95": round(float(np.percentile(model, 97.5)), 4)},
            {"quantity": "R² change from adding the sun angle", "value": round(r2(y, p1) - r2(y, p0), 4),
             "low_95": round(float(np.percentile(diff, 2.5)), 4),
             "high_95": round(float(np.percentile(diff, 97.5)), 4)}]
    return _numbered(pd.DataFrame(rows))


def error_by_days_apart() -> pd.DataFrame:
    """Validation scores split by how many days apart the ground visit and satellite pass are.

    Uses the same held-out predictions as ``main_scores()`` (nothing is refit
    differently); only the scoring is split. ``peak_share`` is the share of
    pairs in that row that fall in peak season, because the mix of seasons
    differs between rows.
    """
    from sklearn.metrics import r2_score
    from s8 import data as s8data
    p = predictions().merge(s8data.load_pairs()[["date", "plot", "days_apart"]],
                            on=["date", "plot"], how="left")
    p["days_apart"] = p["days_apart"].abs().round().astype(int)
    rows = []
    for d, g in p.groupby("days_apart"):
        rows.append({"days_apart": int(d), "pairs": len(g),
                     "r2": round(float(r2_score(g["lai"], g["predicted_lai"])), 3),
                     "rmse_lai": round(float(np.sqrt((g["error"] ** 2).mean())), 3),
                     "mae_lai": round(float(g["error"].abs().mean()), 3),
                     "bias_lai": round(float(g["error"].mean()), 3),
                     "peak_share": round(float((g["season"] == "peak").mean()), 2)})
    t = pd.DataFrame(rows)
    t.index = t.index + 1
    return t


def error_by_days_apart_within_season() -> pd.DataFrame:
    """RMSE (LAI) by days apart, inside each season, so season mix cannot drive the trend.

    The same held-out predictions as ``error_by_days_apart()``. One row per season,
    one ``rmse_<d>d`` and ``pairs_<d>d`` column per days apart (0 to 3). The last row
    weights each season equally in every column, so a column differs from the next only
    by the days apart.
    """
    from s8 import data as s8data
    p = predictions().merge(s8data.load_pairs()[["date", "plot", "days_apart"]],
                            on=["date", "plot"], how="left")
    p["days_apart"] = p["days_apart"].abs().round().astype(int)
    p["sq"] = p["error"] ** 2
    g = p.groupby(["season", "days_apart"], observed=True)
    rmse = np.sqrt(g["sq"].mean()).unstack().reindex(SEASONS)
    n = g.size().unstack().reindex(SEASONS)
    t = pd.DataFrame(index=SEASONS)
    for d in rmse.columns:
        t[f"rmse_{d}d"] = rmse[d].round(3)
        t[f"pairs_{d}d"] = n[d].astype("Int64")
    t.loc["seasons weighted equally"] = {
        **{f"rmse_{d}d": round(float(np.sqrt((rmse[d] ** 2).mean())), 3) for d in rmse.columns},
        **{f"pairs_{d}d": int(n[d].sum()) for d in rmse.columns}}
    t = t.reset_index(names="season")
    t.index = t.index + 1
    return t


def season_bias_check() -> pd.DataFrame:
    """Does the model's lean by season (low in winter, high at green-up) go away with more shape?

    Leave-campaign-out, LAI, ridge, tuned inside each round. Three versions:

    1. the chosen model;
    2. plus index x season: each index (EVI2, NDVI, NIRv) multiplied by a 0/1 column
       per season (seasons from ``s8.model.SEASON_BINS``), so each season gets its own
       slope on each index;
    3. plus a spline on EVI2: cubic B-spline basis, 5 knots at EVI2 quantiles
       (``sklearn.preprocessing.SplineTransformer``; the knots use EVI2 only, never
       the target), so the EVI2 response can bend where the indices saturate.

    Columns: pooled R² and RMSE, then mean error (prediction minus ground) per season.
    """
    from sklearn.preprocessing import SplineTransformer
    from s8 import data as s8data, model as s8model
    m = s8data.load_pairs().copy()
    season = pd.cut(m["doy"], s8model.SEASON_BINS, labels=s8model.SEASON_LABELS).astype(str)
    inter = []
    for sn in s8model.SEASON_LABELS:
        for i in s8model.SPECTRAL:
            c = f"{i}_x_{sn}"
            m[c] = m[i] * (season == sn)
            inter.append(c)
    basis = SplineTransformer(n_knots=5, degree=3, knots="quantile").fit_transform(m[["evi2"]])
    spline = [f"evi2_spline_{k}" for k in range(basis.shape[1])]
    m[spline] = basis
    rows = []
    for name, extra in [("the model", []), ("+ index x season", inter), ("+ spline on EVI2", spline)]:
        p = s8model.predictions(m, extra=extra)
        err = p["pred"] - p["lai"]
        row = {"version": name, **{k: v for k, v in s8model.scores(p["lai"].to_numpy(),
               p["pred"].to_numpy()).items() if k in ("r2", "rmse")}}
        row.update({f"bias_{sn}": round(float(err[p["season"] == sn].mean()), 3)
                    for sn in s8model.SEASON_LABELS})
        rows.append(row)
    return _numbered(pd.DataFrame(rows))


def uncertainty_weight_check() -> pd.DataFrame:
    """Does weighting each pair by its satellite uncertainty improve the model?

    Weight = 1 / ``evi2_sd_tc``² (s7's per-sensor EVI2 error from triple collocation,
    0.0145 for Landsat and 0.0227 for Sentinel-2), scaled to mean 1, so a Landsat
    pair counts 2.4 times a Sentinel-2 pair. Leave-campaign-out, LAI, ridge tuned
    inside each round; scored unweighted, pooled and per sensor.
    """
    from s8 import data as s8data, model as s8model
    m = s8data.load_pairs()
    cols, offsets = s8model.LADDER[s8model.CHOSEN]
    sub = m.dropna(subset=cols + ["lai", "pai", "evi2_sd_tc"]).reset_index(drop=True)
    d = s8model.build(sub, cols, offsets, "lai", "leave_campaign_out")
    w = 1 / sub["evi2_sd_tc"].to_numpy() ** 2
    rows = []
    for name, weight in [("unweighted (the model)", None), ("weighted by 1 / evi2_sd_tc²", w / w.mean())]:
        pred, s = s8model.cross_validate(d, weight=weight)
        row = {"version": name, "r2": s["r2"], "rmse": s["rmse"]}
        for prod, label in [("L30", "landsat"), ("S30", "sentinel2")]:
            k = (sub["product"] == prod).to_numpy()
            row[f"rmse_{label}"] = s8model.scores(d.y_true[k], pred[k])["rmse"]
        rows.append(row)
    return _numbered(pd.DataFrame(rows))


def _five(x: pd.Series) -> dict:
    q = x.quantile([0, .25, .5, .75, 1]).to_numpy()
    return {"n": int(x.count()), "min": q[0], "q1": q[1], "median": q[2], "q3": q[3], "max": q[4]}


def five_number_summaries() -> pd.DataFrame:
    """Five-number summaries (min, Q1, median, Q3, max) for how the pairs were made.

    1. Days between the ground visit and the satellite pass, per pair. HF069
       records dates, not times, so this is in whole days.
    2. The same, with sign: satellite date minus ground date (negative means
       the pass came before the visit).
    3. 30 m cells a plot's circle touches, per plot (37 plots in the pairs).
       The model reads the one cell holding most of the plot.
    4. Of those cells, how many were clear on the pass used, per pair.
    """
    from s8 import data as s8data
    m = s8data.load_pairs()
    j = m      # pairs.csv carries n_pixels_touched and n_pixels_usable
    rows = [("days apart, per pair", m["days_apart"].abs()),
            ("satellite date minus ground date, days", (m["sat_date"] - m["date"]).dt.days),
            ("cells a plot touches, per plot", j.drop_duplicates("plot")["n_pixels_touched"]),
            ("of those, clear on the pass used, per pair", j["n_pixels_usable"])]
    t = pd.DataFrame([{"measure": name, **_five(x)} for name, x in rows])
    t.index = t.index + 1
    return t


def skill_by_season() -> pd.DataFrame:
    """R² within each season, with and without the plot term.

    Shows where the satellite helps and where the plot's own average does
    the work.
    """
    from s8 import data as s8data, model as s8model
    skill = s8model.season_skill(s8data.load_pairs())
    t = skill.pivot(index="season", columns="features", values="r2").loc[SEASONS]
    t = t.rename(columns={"spectral + calendar": "satellite + date",
                          s8model.CHOSEN: "satellite + date + plot offset"})
    t.columns.name = None
    t["spread_of_lai_in_season"] = (
        skill[skill["features"] == s8model.CHOSEN].set_index("season")
        .loc[SEASONS, "target_sd"].to_numpy())
    t = t.reset_index()
    t.index = t.index + 1
    return t


@functools.lru_cache(maxsize=None)
def _predictions(target: str = "lai", evaluation: str = "leave_campaign_out",
                 extra: tuple[str, ...] = ()) -> pd.DataFrame:
    from s8 import data as s8data, model as s8model
    return s8model.predictions(s8data.load_pairs(), target, evaluation, list(extra) or None)


def _numbered(t: pd.DataFrame) -> pd.DataFrame:
    t = t.reset_index(drop=True)
    t.index = t.index + 1
    return t


def skill_by_year(evaluation: str = "leave_campaign_out", target: str = "lai") -> pd.DataFrame:
    """The chosen model's scores within each calendar year.

    Bias is prediction minus truth. Read RMSE and bias first: R² also falls when the
    year's spread of leaf area (``target_sd``) is small.
    """
    from s8 import model as s8model
    return _numbered(s8model.skill_by(_predictions(target, evaluation), "year", target))


def skill_by_period(evaluation: str = "leave_campaign_out", target: str = "lai") -> pd.DataFrame:
    """2015 to 2020 against 2021 to 2025, split at the last MODIS date (2020-12-26)."""
    from s8 import model as s8model
    return _numbered(s8model.skill_by(_predictions(target, evaluation), "period", target))


def skill_by_sensor(target: str = "lai") -> pd.DataFrame:
    """Scores by satellite (Landsat 8, 9; Sentinel-2A, B, C) and by sensor within each period.

    Leave-campaign-out. Sensors are tied to years (Landsat 9 from 2022, Sentinel-2C
    only in 2025), so a sensor row also carries its years' bias; the period x sensor
    rows separate the two.
    """
    from s8 import model as s8model
    sub = _predictions(target, "leave_campaign_out").copy()
    sub["sensor"] = sub["platform"].map({"L8": "Landsat 8", "L9": "Landsat 9",
                                         "S2A": "Sentinel-2A", "S2B": "Sentinel-2B",
                                         "S2C": "Sentinel-2C"})
    sub["sensor family"] = np.where(sub["product"] == "S30", "Sentinel-2", "Landsat")
    one = s8model.skill_by(sub, "sensor", target).rename(columns={"sensor": "group"})
    two = s8model.skill_by(sub, ["period", "sensor family"], target)
    two.insert(0, "group", two.pop("period") + ", " + two.pop("sensor family"))
    return _numbered(pd.concat([one, two]))


def ground_satellite_drift() -> pd.DataFrame:
    """Does the gap between ground LAI and the satellite grow over time?

    Slopes per year, fitted to one mean per field campaign (92 points, so repeated
    readings on one trip are not counted as independent). Peak season is day 160
    to 250, when the canopy is closed. The last row counts plots, not a slope.
    """
    from scipy.stats import linregress
    sub = _predictions("lai", "leave_campaign_out").copy()
    sub["error"] = sub["pred"] - sub["lai"]
    rows = []

    def slope(frame, col, what):
        c = frame.groupby("campaign_id")[["t_year", col]].mean()
        f = linregress(c["t_year"], c[col])
        rows.append({"quantity": what, "slope_per_year": round(float(f.slope), 4),
                     "p_value": round(float(f.pvalue), 4), "campaigns": len(c)})

    slope(sub, "error", "model error (prediction - ground), all seasons")
    peak = sub[sub["season"] == "peak"]
    slope(peak, "lai", "ground LAI, peak season")
    slope(peak, "evi2", "EVI2, peak season")
    slope(peak, "ndvi", "NDVI, peak season")
    slope(peak, "pred", "model prediction, peak season")
    per_plot = sub.groupby("plot").apply(
        lambda g: np.polyfit(g["t_year"], g["error"], 1)[0], include_groups=False)
    rows.append({"quantity": f"plots whose model error grows over time "
                             f"(of {len(per_plot)})",
                 "slope_per_year": int((per_plot > 0).sum()), "p_value": np.nan,
                 "campaigns": np.nan})
    return _numbered(pd.DataFrame(rows))


def year_term_check() -> pd.DataFrame:
    """What-if: the chosen model plus a linear year term. Not part of the shipped model.

    A year term lets the model follow the ground decline that the indices do not see
    (``ground_satellite_drift``). It assumes the decline continues at the same rate,
    which is a statement about the ground record, not something the satellite measures.
    """
    from s8 import model as s8model
    rows = []
    for evaluation in ("leave_campaign_out", "leave_year_out"):
        for name, extra in (("chosen model", ()), ("chosen model + year term", ("t_year",))):
            sub = _predictions("lai", evaluation, extra)
            for period, g in [("all years", sub), *sub.groupby("period")]:
                rows.append({"evaluation": EVALUATION_NAMES.get(evaluation, evaluation),
                             "model": name, "years": period, "pairs": len(g),
                             **s8model.scores(g["lai"].to_numpy(float), g["pred"].to_numpy(float))})
    return _numbered(pd.DataFrame(rows))


def forecast_by_horizon() -> pd.DataFrame:
    """Predicting a future date, from what was known h days earlier.

    Refits each reference on ``s8/out/forecast_pairs.csv`` (written by
    ``python -m s8 forecast``). "Date + plot offset" is the bar to beat: the target
    date's day-of-year terms and the plot offsets, no satellite. It is not the
    "date only" model of ``main_scores()``, which has no plot offsets. "Last pass
    carried forward" assumes nothing changes.
    """
    from s8 import forecast as s8fc, model as s8model
    fp = pd.read_csv(S8_OUT / "forecast_pairs.csv", parse_dates=["date"])
    names = {"calendar": "date + plot offset", "persistence": "last pass carried forward",
             "forecast": "satellite + date", "forecast + trend": "satellite + date + trend"}
    rows = []
    for h, m in fp.groupby("horizon"):
        row = {"days_ahead": int(h)}
        for ref, (cols, plots) in s8fc.REFERENCES.items():
            sub = m.dropna(subset=cols + ["lai"])
            _, s = s8model.cross_validate(
                s8model.build(sub, cols, plots, "lai", "leave_campaign_out"))
            row[names[ref]] = s["r2"]
        rows.append(row)
    t = pd.DataFrame(rows)
    t.index = t.index + 1
    return t


def rejected_inputs() -> pd.DataFrame:
    """Two inputs that were tried and dropped, refit here.

    Sun angle: added to the chosen model. MODIS LAI: added on the pairs that
    have a MODIS value (the MODIS data ordered ends in December 2020;
    the product itself continues).
    """
    from s8 import data as s8data, model as s8model, findings as s8f
    m = s8data.load_pairs()
    base = _cv(m, s8model.CHOSEN)[1]["r2"]
    sza = _cv(m, "+ sza (rejected)")[1]["r2"]
    rows = [{"input": "sun angle (solar zenith)", "pairs": len(m),
             "r2_without": base, "r2_with": sza}]
    if s8f.MODIS_CSV.exists():
        j, _, _ = s8f.modis_joined(m)
        base_cols = s8model.SPECTRAL + s8model.CALENDAR
        fit = lambda cols: s8model.cross_validate(
            s8model.build(j, cols, True, "lai", "leave_campaign_out"))[1]["r2"]
        rows.append({"input": "MODIS LAI and FPAR", "pairs": len(j),
                     "r2_without": fit(base_cols),
                     "r2_with": fit(base_cols + ["modis_lai", "modis_fpar"])})
    else:
        rows.append({"input": "MODIS LAI and FPAR (needs the MODIS file in HF_DATA_ROOT)",
                     "pairs": None, "r2_without": None, "r2_with": None})
    t = pd.DataFrame(rows)
    t["change"] = (t["r2_with"] - t["r2_without"]).round(4)
    t.index = t.index + 1
    return t


LAI_BINS = [-0.01, 1, 2, 3, 4, 10]
SPRING_ENDS_DOY = 182          # 1 July


def spring_autumn_gap() -> pd.DataFrame:
    """At the same ground leaf area, does spring EVI2 read higher than autumn EVI2?

    Definitions, written down so the number can be checked: pairs are binned
    by measured LAI into 0-1, 1-2, 2-3, 3-4 and 4+; spring is before day 182
    (1 July), autumn is on or after it. The gap is mean spring EVI2 minus mean
    autumn EVI2 in each bin.
    """
    from s8 import data as s8data
    m = s8data.load_pairs().dropna(subset=["evi2", "lai"])
    m["half"] = np.where(m["doy"] < SPRING_ENDS_DOY, "spring", "autumn")
    m["lai_bin"] = pd.cut(m["lai"], LAI_BINS, labels=["0-1", "1-2", "2-3", "3-4", "4+"])
    t = m.groupby(["lai_bin", "half"], observed=True)["evi2"].agg(["mean", "size"]).unstack()
    out = pd.DataFrame({"lai_bin": t.index.astype(str),
                        "spring_evi2": t[("mean", "spring")].round(3).to_numpy(),
                        "autumn_evi2": t[("mean", "autumn")].round(3).to_numpy(),
                        "gap": (t[("mean", "spring")] - t[("mean", "autumn")]).round(3).to_numpy(),
                        "spring_pairs": t[("size", "spring")].to_numpy(),
                        "autumn_pairs": t[("size", "autumn")].to_numpy()})
    out.index = out.index + 1
    return out


def sun_angle_interaction() -> pd.DataFrame:
    """Is there a leaf area x sun angle interaction in EVI2, and does it survive
    when spring and autumn cover the same sun angles?

    Ordinary least squares, EVI2 ~ LAI + SZA + LAI*SZA, on all pairs and then
    only on pairs with SZA between 24 and 40 degrees, where both halves of the
    year have data. Returns the t statistic of the interaction term.
    """
    from s8 import data as s8data
    m = s8data.load_pairs().dropna(subset=["evi2", "lai", "sza"])

    def t_interaction(d: pd.DataFrame) -> float:
        X = np.c_[np.ones(len(d)), d["lai"], d["sza"], d["lai"] * d["sza"]]
        y = d["evi2"].to_numpy(float)
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        r = y - X @ beta
        cov = (r @ r / (len(y) - X.shape[1])) * np.linalg.inv(X.T @ X)
        return round(float(beta[3] / np.sqrt(cov[3, 3])), 2)

    band = m[m["sza"].between(24, 40)]
    t = pd.DataFrame([
        {"pairs_used": "all sun angles", "pairs": len(m), "t_interaction": t_interaction(m)},
        {"pairs_used": "24 to 40 degrees only", "pairs": len(band),
         "t_interaction": t_interaction(band)}])
    t.index = t.index + 1
    return t


# ---------------------------------------------------- measurement error (S7)


@functools.lru_cache(maxsize=1)
def _tc_estimates():
    from s7 import tc
    t = pd.read_csv(S7_OUT / "triplet_evi2.csv", parse_dates=["ground_date"])
    return tc.classical(t["pai"], t["hls"], t["modis_lai"]), tc.block_bootstrap(t, n_boot=2000)


def measurement_error() -> pd.DataFrame:
    """Random error of each measurement, with no stream treated as truth.

    Triple collocation on matched (ground PAI, Landsat/Sentinel EVI2, MODIS
    LAI) triplets. 95 % intervals resample whole (date, MODIS cell) blocks,
    because plots in one MODIS cell share its value. Refit here from
    ``s7/out/triplet_evi2.csv``.
    """
    from s7 import tc
    base, boot = _tc_estimates()
    labels = {"ground": ("Ground (HF069)", "PAI"),
              "hls": ("Landsat + Sentinel-2 (HLS)", "EVI2"),
              "modis": ("MODIS", "LAI")}
    rows = []
    for n in tc.NAMES:
        rows.append({"measurement": labels[n][0], "units": labels[n][1],
                     "error_sd": round(base[f"sd_err_{n}"], 4),
                     "ci_low": round(float(boot[f"sd_err_{n}"].quantile(.025)), 4),
                     "ci_high": round(float(boot[f"sd_err_{n}"].quantile(.975)), 4),
                     "share_of_variance_that_is_error":
                         round(100 * base[f"frac_var_error_{n}"], 1)})
    t = pd.DataFrame(rows)
    t.index = t.index + 1
    return t


def linearity_check() -> pd.DataFrame:
    """Is the ground-satellite relationship a straight line? (Triple collocation needs it.)

    For EVI2 and for NDVI, fits ground PAI against the index with and without
    a squared term and reports how much the curve improves the fit. Rebuilds
    both triplet tables from the S1 record, the ground file and MODIS.
    """
    from s7 import collocate, tc
    rows = []
    for measure in ("evi2", "ndvi"):
        t = collocate.build(measure)
        lin = tc.linearity(t).set_index("pair")
        r = lin.loc["pai ~ hls"]
        rows.append({"index": measure.upper(), "triplets": int(r["n"]),
                     "pearson_r": round(float(r["pearson"]), 3),
                     "curve_improves_fit_pct": round(float(r["curvature_reduces_ss_pct"]), 2),
                     "curve_p_value": round(float(r["quadratic_p"]), 4)})
    t = pd.DataFrame(rows)
    t.index = t.index + 1
    return t


# --------------------------------------------------------------- scorecard

SCORECARD = [
    # (what, function, how to read the value)
    ("Leave-campaign-out, LAI: R²", "main_scores", lambda: main_scores().loc[1, "r2"]),
    ("Leave-campaign-out, LAI: RMSE", "main_scores", lambda: main_scores().loc[1, "rmse"]),
    ("Leave-year-out, LAI: R²", "main_scores", lambda: main_scores().loc[3, "r2"]),
    ("Leave-plot-out (A), LAI: R²", "main_scores", lambda: main_scores().loc[5, "r2"]),
    ("Leave-plot-out (A), PAI: R²", "main_scores", lambda: main_scores().loc[6, "r2"]),
    ("Date only, no satellite, leave-campaign-out, LAI: R²", "main_scores",
     lambda: main_scores().loc[9, "r2"]),
    ("Matched ground-satellite pairs", "matched_pairs", lambda: matched_pairs()["pairs"]),
    ("Plots in the pairs", "matched_pairs", lambda: matched_pairs()["plots"]),
    ("Field campaigns in the pairs", "matched_pairs", lambda: matched_pairs()["field_campaigns"]),
    ("Usable plot passes, rebuilt record", "satellite_record",
     lambda: satellite_record()["usable_plot_passes"]),
    ("Satellite passes with a usable plot", "satellite_record",
     lambda: f"{satellite_record()['passes_with_a_usable_plot']} of {satellite_record()['passes']}"),
    ("Error SD, ground (PAI)", "measurement_error", lambda: measurement_error().loc[1, "error_sd"]),
    ("Error SD, HLS (EVI2)", "measurement_error", lambda: measurement_error().loc[2, "error_sd"]),
    ("Error SD, MODIS (LAI)", "measurement_error", lambda: measurement_error().loc[3, "error_sd"]),
]


def scorecard() -> pd.DataFrame:
    """Every headline number, with the function that made it."""
    rows = [{"result": what, "value": get(), "made_by": f"results.{fn}()"}
            for what, fn, get in SCORECARD]
    t = pd.DataFrame(rows)
    t.index = t.index + 1
    return t


def names() -> list[str]:
    """The functions in this module that produce a result."""
    skip = {"scorecard", "names", "show_code"}
    return [n for n, f in globals().items()
            if inspect.isfunction(f) and not n.startswith("_") and n not in skip
            and f.__module__ == __name__]


def show_code(name: str) -> None:
    """Print the source of one result function, so you can see what made a number."""
    print(inspect.getsource(globals()[name]))
