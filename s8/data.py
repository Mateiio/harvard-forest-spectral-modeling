"""Build the ground-satellite pair table. `python -m s8 build` -> s8/out/pairs.csv

One row is one HF069 plot reading matched to the nearest usable HF365 v2
observation of that same plot.

Four matching decisions, each with a measured reason:

  * **match per plot, never site-wide.** The plot dimension is the point; a
    site mean throws away the 13 % of LAI variance that lies between plots on
    the same date.
  * **nearest pass within a tolerance, not exact dates.** The two calendars
    rarely coincide -- a satellite orbit against a field crew's schedule. Same-day joining finds 580 pairs where +-8 days finds 3,986.
  * **one-to-one.** Plain ``merge_asof(direction="nearest")`` lets one satellite
    pass partner two ground readings when HF365 has a long gap (its median gap
    is 6 days, its max 57). Deduplicate on the satellite date, keeping the
    tightest match.
  * **default tolerance 3 days, not 8.** +-3 keeps 2,894 pairs, costing 27 % of
    the sample, and buys R2 +0.024 (0.8755 to 0.8999, leave-campaign-out, LAI).
    The looser windows are kept available because the shoulder seasons move
    fast enough that an 8-day gap is itself disagreement.

The instrument floor defaults to 2015. LAI-2000 runs to 2014-11-04 and LAI-2200
from 2015-04-17 with no overlap period, so anything earlier sits on the far side
of a calibration break for 155 extra pairs (HLS starts in 2013).

The target ``lai = pai - pai_min``, with ``pai_min`` the plot's lowest reading
*after* the instrument floor. The minimum is taken here, not from WP0's
``lai_subtractive_fx``, because that column's minimum spans the whole record
and so reaches back into the LAI-2000 years this table drops.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from s1 import io as sio

PKG = Path(__file__).resolve().parent
OUT = PKG / "out"

TOL_DAYS = 3
INSTRUMENT_FLOOR = "2015-01-01"     # LAI-2200 era only; see module docstring
INDICES = ["evi2", "ndvi", "nirv"]


def load_ground(instrument_floor: str | None = INSTRUMENT_FLOOR) -> pd.DataFrame:
    """WP0's cleaned HF069 after the instrument floor, with ``lai`` and ``pai_min``.

    ``pai_min`` is the plot's lowest PAI over the readings kept here (after the
    floor), so the woody offset never comes from the other instrument.
    """
    g = pd.read_csv(sio.WP0_INPUTS["field_lai"], parse_dates=["date"])
    keep = ["date", "plot", "pai", "se", "n_reps", "campaign_id", "year", "doy",
            "instrument"]
    g = g[[c for c in keep if c in g.columns]].dropna(subset=["pai"])
    if instrument_floor:
        g = g[g["date"] >= pd.Timestamp(instrument_floor)].copy()
    g["pai_min"] = g.groupby("plot")["pai"].transform("min")
    g["lai"] = g["pai"] - g["pai_min"]
    return g.sort_values(["date", "plot"], ignore_index=True)


def load_satellite() -> pd.DataFrame:
    """S1's reprocessed archive, usable observations only.

    ``single_usable`` is S1's own gate; the weighted columns are carried for a
    sensitivity check but are not the default, because S1-05 measured
    single-pixel and area-weighted assignment as indistinguishable.
    """
    h = pd.read_csv(sio.OUT / "hf365_v2_candidate.csv", parse_dates=["date"])
    h = h[h["single_usable"]].copy()
    cols = (["date", "plot", "sza", "vza", "product", "platform",
             "weight_coverage", "n_pixels_touched", "n_pixels_usable", "evi2_sd_tc"]
            + [f"{i}_single" for i in INDICES]
            + [f"{i}_weighted" for i in INDICES]
            + ["red_single", "nir_single"])
    h = h[[c for c in cols if c in h.columns]]
    return h.rename(columns={f"{i}_single": i for i in INDICES})


def match(ground: pd.DataFrame, sat: pd.DataFrame,
          tol_days: int = TOL_DAYS) -> pd.DataFrame:
    """Nearest usable pass per plot, one satellite observation used at most once."""
    out = []
    for plot, gp in ground.groupby("plot"):
        hp = sat[sat["plot"] == plot]
        if hp.empty:
            continue
        hp = hp.drop(columns="plot").sort_values("date").rename(columns={"date": "sat_date"})
        m = pd.merge_asof(gp.sort_values("date"), hp,
                          left_on="date", right_on="sat_date",
                          direction="nearest", tolerance=pd.Timedelta(days=tol_days))
        out.append(m)
    m = pd.concat(out, ignore_index=True).dropna(subset=["evi2"])
    m["days_apart"] = (m["date"] - m["sat_date"]).dt.days.abs()
    m = (m.sort_values("days_apart")
           .drop_duplicates(subset=["plot", "sat_date"], keep="first"))
    return m.sort_values(["date", "plot"], ignore_index=True)


def add_features(m: pd.DataFrame) -> pd.DataFrame:
    """Day-of-year harmonics. SZA is deliberately absent -- see the package docstring.

    ``sin_doy``/``cos_doy`` place the day on a circle (one cycle a year); weighted and
    summed by a linear model they give one symmetric seasonal wave. ``sin2_doy``/
    ``cos2_doy`` repeat twice a year and let a linear model bend that wave (flatter
    winter, lopsided rise and fall). The raw day number is not a feature: it jumps
    from 365 to 1 at New Year.
    """
    m = m.copy()
    ang = 2 * np.pi * m["doy"] / 365.0
    m["sin_doy"], m["cos_doy"] = np.sin(ang), np.cos(ang)
    m["sin2_doy"], m["cos2_doy"] = np.sin(2 * ang), np.cos(2 * ang)
    return m


def pixel_neighbours() -> dict[str, set[str]]:
    """For each plot, the other plots that share at least one 30 m pixel with it."""
    cw = pd.read_csv(sio.WP0_INPUTS["crosswalk_hls"], usecols=["plot", "hls_pixel"])
    by_pixel = cw.groupby("hls_pixel")["plot"].apply(set)
    out: dict[str, set[str]] = {}
    for plots in by_pixel:
        for p in plots:
            out.setdefault(p, set()).update(plots - {p})
    return {p: n for p, n in out.items() if n}


def pair_pixels(m: pd.DataFrame) -> pd.DataFrame:
    """One row per (pair, pixel covering the plot): how the satellite value was made.

    ``overlap_frac`` is the pixel's share of the plot's area; ``is_dominant``
    marks the pixel with the largest share (its values are the ``*_single``
    plot values the model uses). ``usable`` is that pixel's quality-mask result
    on the pass date. The pair-level ``weight_coverage`` in ``pairs.csv`` is the
    share of the plot covered by usable pixels.
    """
    cw = pd.read_csv(sio.WP0_INPUTS["crosswalk_hls"],
                     usecols=["plot", "hls_pixel", "overlap_frac", "is_dominant"])
    px = pd.read_csv(sio.OUT / "hls_v2_pixels.csv", parse_dates=["date"],
                     usecols=["hls_pixel", "date", "product", "usable", "rejected_reason"]
                     + INDICES)
    keys = m[["date", "plot", "sat_date", "product"]]
    out = (keys.merge(cw, on="plot", how="left")
               .merge(px.rename(columns={"date": "sat_date"}),
                      on=["hls_pixel", "sat_date", "product"], how="left"))
    out["usable"] = out["usable"].fillna(False).astype(bool)
    return out.sort_values(["date", "plot", "overlap_frac"], ascending=[True, True, False],
                           ignore_index=True)


def run(tol_days: int = TOL_DAYS,
        instrument_floor: str | None = INSTRUMENT_FLOOR) -> tuple[pd.DataFrame, dict]:
    g, h = load_ground(instrument_floor), load_satellite()
    m = add_features(match(g, h, tol_days))
    OUT.mkdir(exist_ok=True)
    m.to_csv(OUT / "pairs.csv", index=False)
    pair_pixels(m).to_csv(OUT / "pair_pixels.csv", index=False)
    stats = {
        "n_pairs": int(len(m)),
        "n_plots": int(m["plot"].nunique()),
        "n_ground_dates": int(m["date"].nunique()),
        "n_campaigns": int(m["campaign_id"].nunique()),
        "window": [str(m["date"].min().date()), str(m["date"].max().date())],
        "tol_days": tol_days,
        "instrument_floor": instrument_floor,
        "mean_days_apart": round(float(m["days_apart"].mean()), 3),
        "ground_rows_offered": int(len(g)),
        "match_rate": round(len(m) / len(g), 3),
        "pai_sd": round(float(m["pai"].std()), 4),
        "lai_sd": round(float(m["lai"].std()), 4),
    }
    return m, stats


def load_pairs() -> pd.DataFrame:
    return pd.read_csv(OUT / "pairs.csv", parse_dates=["date", "sat_date"])
