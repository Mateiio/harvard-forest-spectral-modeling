"""One function per table. Each returns a DataFrame numbered from 1.

Slopes are ordinary least squares on one mean per year (or per field campaign
where stated), so repeated readings within a year are not counted as
independent. Seasons use the same day-of-year bounds as ``s8.model``.
"""

from __future__ import annotations

import functools

import numpy as np
import pandas as pd
from scipy.stats import linregress, spearmanr

from s8 import data as s8data, model as s8model

from . import inputs

FIRST, LAST = 2015, 2025          # the LAI-2200 years the model uses
HEMLOCK_RICH = 0.20               # hemlock share of live basal area in the 2015 census
CENSUS_YEAR = 2015
LEAF_LITTER = ["ash", "beech", "birch", "cherry", "chestnut", "hemlock", "leaf", "oak",
               "other.leaves", "r.maple", "r.pine", "spruce", "str.maple", "unknown",
               "w.hazel", "w.pine"]
LITTER_YEARS_SKIPPED = {2020: "only hemlock and oak were sorted that year"}


def _numbered(t: pd.DataFrame) -> pd.DataFrame:
    t = t.reset_index(drop=True)
    t.index = t.index + 1
    return t


def _season(doy: pd.Series) -> pd.Series:
    return pd.cut(doy, s8model.SEASON_BINS, labels=s8model.SEASON_LABELS).astype(str)


def _trend(y: pd.Series) -> dict:
    """Slope per year of a series indexed by year, with its p-value."""
    y = y.dropna()
    f = linregress(y.index.astype(float), y.to_numpy(float))
    return {"slope_per_year": round(float(f.slope), 4), "p_value": round(float(f.pvalue), 4),
            "years": len(y)}


@functools.lru_cache(maxsize=None)
def ground() -> pd.DataFrame:
    """Cleaned ground PAI from 2015 on (s8's reader), with season."""
    g = s8data.load_ground()
    g["season"] = _season(g["doy"])
    return g


@functools.lru_cache(maxsize=None)
def live_trees() -> pd.DataFrame:
    """Tree census, one record per tree per year (the last one), live trees only.

    The census re-measures each tree several times a year (dendrometer bands);
    summing every record would count a tree several times.
    """
    t = pd.read_csv(inputs.EXTRA["trees"][0], parse_dates=["date"])
    last = t.sort_values("date").groupby(["year", "plottag"]).tail(1)
    return last[last["tree_type"].isin(["live", "stress", "recruit"])]


@functools.lru_cache(maxsize=None)
def plot_groups() -> pd.DataFrame:
    """Hemlock share of each plot's live basal area in the 2015 census, and its group."""
    t = live_trees()
    t = t[t["year"] == CENSUS_YEAR]
    ba = t.groupby("plot")["basal_area_cm2"].sum()
    hem = t[t["species"] == "hem"].groupby("plot")["basal_area_cm2"].sum().reindex(ba.index,
                                                                                  fill_value=0)
    out = pd.DataFrame({"basal_area_m2": (ba / 1e4).round(3),
                        "hemlock_share": (hem / ba).round(3)})
    out["group"] = np.where(out["hemlock_share"] > HEMLOCK_RICH, "hemlock-rich", "other")
    return out


def leaf_and_wood_by_year() -> pd.DataFrame:
    """Mean PAI per year: winter (leafless: wood + evergreen needles), peak, and leaf = peak - winter.

    Means are over plots of each plot's seasonal mean, so a year with more visits to
    one plot does not weigh that plot more. 2024 has no winter visit.
    """
    g = ground()
    py = g.groupby(["plot", "year", "season"])["pai"].mean().unstack()
    py["leaf"] = py["peak"] - py["winter"]
    yr = py.groupby("year")[["winter", "peak", "leaf"]].mean()
    rows = [{"year": int(y), **{c: round(float(yr.loc[y, c]), 3) for c in yr.columns}}
            for y in yr.index]
    return _numbered(pd.DataFrame(rows))


def leaf_and_wood_trend() -> pd.DataFrame:
    """Slope per year of each column of ``leaf_and_wood_by_year``."""
    yr = leaf_and_wood_by_year().set_index("year")
    return _numbered(pd.DataFrame([{"part": c, **_trend(yr[c])} for c in yr.columns]))


def long_record() -> pd.DataFrame:
    """Peak-season PAI per year over the whole HF069 record (LAI-2000 to 2014, LAI-2200 from 2015).

    Plots measured change over the record (40 to 46 early, 33 to 34 later), so the
    yearly mean is over different plot sets; the slopes are a first look only.
    """
    r = pd.read_csv(inputs.LAI_PLOT, parse_dates=["date"]).rename(columns={"lai": "pai"})
    r["season"] = _season(r["doy"])
    pk = r[r["season"] == "peak"].groupby("year").agg(
        peak_pai=("pai", "mean"), plots=("plot", "nunique"), visits=("date", "nunique"))
    rows = [{"period": f"{a} to {b}", "instrument": inst,
             **_trend(pk.loc[a:b, "peak_pai"])}
            for a, b, inst in [(1998, 2014, "LAI-2000"), (2015, 2025, "LAI-2200")]]
    return _numbered(pd.DataFrame(rows))


def measurement_by_year() -> pd.DataFrame:
    """How the ground was measured each year: readings, plots, campaigns, standard error."""
    g = ground()
    pk = g[g["season"] == "peak"]
    t = g.groupby("year").agg(readings=("pai", "size"), plots=("plot", "nunique"),
                              campaigns=("campaign_id", "nunique"),
                              mean_se=("se", "mean"), mean_repeats=("n_reps", "mean"))
    t["peak_se_over_pai"] = (pk["se"] / pk["pai"]).groupby(pk["year"]).mean()
    return _numbered(t.round(3).reset_index())


def trees_by_year() -> pd.DataFrame:
    """Live trees and basal area per census year, all species and hemlock.

    Basal area in m² summed over the census plots. The 2023 and 2024 censuses look
    incomplete (fewer trees re-found, basal area dips then recovers).
    """
    t = live_trees()
    t = t[t["year"] >= 2005]
    hem = t[t["species"] == "hem"]
    out = pd.DataFrame({
        "live_trees": t.groupby("year")["plottag"].nunique(),
        "live_basal_area_m2": (t.groupby("year")["basal_area_cm2"].sum() / 1e4).round(2),
        "hemlock_trees": hem.groupby("year")["plottag"].nunique(),
        "hemlock_basal_area_m2": (hem.groupby("year")["basal_area_cm2"].sum() / 1e4).round(2)})
    return _numbered(out.reset_index())


@functools.lru_cache(maxsize=None)
def _model_error_slopes() -> pd.Series:
    """Per plot: slope per year of the chosen model's error (prediction - ground), leave-campaign-out."""
    p = s8model.predictions(s8data.load_pairs())
    p["error"] = p["pred"] - p["lai"]
    return p.groupby("plot").apply(lambda d: np.polyfit(d["t_year"], d["error"], 1)[0],
                                   include_groups=False)


def by_plot() -> pd.DataFrame:
    """Per plot: hemlock share, and the slope per year of winter PAI, peak PAI and model error.

    Plots in both the census and the model's pairs (33).
    """
    g = ground()

    def slopes(season):
        q = g[g["season"] == season].groupby(["plot", "year"])["pai"].mean().reset_index()
        return q.groupby("plot").apply(
            lambda d: linregress(d["year"], d["pai"]).slope if d["year"].nunique() >= 5
            else np.nan, include_groups=False)

    t = plot_groups().join(pd.DataFrame({"winter_pai_slope": slopes("winter"),
                                         "peak_pai_slope": slopes("peak"),
                                         "model_error_slope": _model_error_slopes()}),
                           how="inner").dropna()
    return _numbered(t.round(4).reset_index().sort_values("hemlock_share", ascending=False))


def by_plot_correlations() -> pd.DataFrame:
    """Spearman rank correlation, across plots, of hemlock share with each slope in ``by_plot``."""
    t = by_plot()
    rows = []
    for c in ["winter_pai_slope", "peak_pai_slope", "model_error_slope"]:
        rho, p = spearmanr(t["hemlock_share"], t[c])
        rows.append({"hemlock share against": c, "spearman_rho": round(float(rho), 2),
                     "p_value": round(float(p), 4), "plots": len(t)})
    return _numbered(pd.DataFrame(rows))


def group_trends() -> pd.DataFrame:
    """Hemlock-rich plots against the rest: winter and peak PAI, slope and start/end means."""
    g = ground().merge(plot_groups()[["group"]], left_on="plot", right_index=True)
    rows = []
    for (grp, season), q in g[g["season"].isin(["winter", "peak"])].groupby(["group", "season"]):
        y = q.groupby(["year", "plot"])["pai"].mean().groupby("year").mean()
        rows.append({"group": grp, "plots": q["plot"].nunique(), "season": season,
                     "pai_2015_16": round(float(y.loc[2015:2016].mean()), 2),
                     "pai_2024_25": round(float(y.loc[2024:2025].mean()), 2), **_trend(y)})
    t = pd.DataFrame(rows)
    err = by_plot().groupby("group")["model_error_slope"].mean().round(4)
    t["mean_model_error_slope"] = t["group"].map(err)
    return _numbered(t)


def litter_by_group() -> pd.DataFrame:
    """Leaf litter per plot (g, summed over the year's collections), mean per group and year.

    Leaves and needles only (seeds, cones, twigs and bark left out). 2020 is left out:
    only hemlock and oak were sorted that year.
    """
    l = pd.read_csv(inputs.EXTRA["litter"][0])
    l = l[(l["site"] == "ems") & l["spp"].isin(LEAF_LITTER) & (l["year"] >= 2005)
          & ~l["year"].isin(list(LITTER_YEARS_SKIPPED))]
    l = l.merge(plot_groups()[["group"]], left_on="plot", right_index=True)
    t = (l.groupby(["group", "year", "plot"])["wt_g"].sum()
         .groupby(["group", "year"]).mean().unstack(0).round(1))
    t.columns.name = None
    return _numbered(t.reset_index())


def leafless_satellite() -> pd.DataFrame:
    """Satellite NDVI and EVI2 trend by group, in leafless scenes and in midsummer.

    Leafless: day of year up to 105 or from 320. Midsummer: days 180 to 230. All usable
    plot observations from the rebuilt HLS record, 2015 to 2025. The last rows are
    the yearly hemlock-rich mean minus the other plots' mean, which removes what both
    groups share in a year (sensor mix, snow, sun angle).
    """
    h = s8data.load_satellite()
    h["year"] = h["date"].dt.year
    h["doy"] = h["date"].dt.day_of_year
    h = h[h["year"].between(FIRST, LAST)].merge(plot_groups()[["group"]], left_on="plot",
                                      right_index=True)
    h["scene"] = np.select([(h["doy"] <= 105) | (h["doy"] >= 320),
                            h["doy"].between(180, 230)], ["leafless", "midsummer"], "")
    rows = []
    for (grp, scene), q in h[h["scene"] != ""].groupby(["group", "scene"]):
        for v in ["ndvi", "evi2"]:
            y = q.groupby("year")[v].mean()
            rows.append({"group": grp, "scenes": scene, "index": v,
                         "mean_2015_16": round(float(y.loc[2015:2016].mean()), 3),
                         "mean_2024_25": round(float(y.loc[2024:2025].mean()), 3),
                         "observations": len(q), **_trend(y)})
    yearly = h[h["scene"] != ""].groupby(["scene", "year", "group"])[["ndvi", "evi2"]].mean()
    for scene in ["leafless", "midsummer"]:
        for v in ["ndvi", "evi2"]:
            u = yearly.loc[scene, v].unstack()
            d = u["hemlock-rich"] - u["other"]
            rows.append({"group": "hemlock-rich minus other", "scenes": scene, "index": v,
                         "mean_2015_16": round(float(d.loc[2015:2016].mean()), 3),
                         "mean_2024_25": round(float(d.loc[2024:2025].mean()), 3),
                         "observations": np.nan, **_trend(d)})
    return _numbered(pd.DataFrame(rows))


TABLES = [leaf_and_wood_by_year, leaf_and_wood_trend, long_record, measurement_by_year,
          trees_by_year, by_plot, by_plot_correlations, group_trends, litter_by_group,
          leafless_satellite]
