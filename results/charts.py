"""The charts in ``notebooks/``. Each one draws from a function in ``results``.

Static matplotlib images, so they show up on GitHub and in printouts.
"""

from __future__ import annotations

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import results

BLUE, ORANGE, AQUA, GREY = "#2a78d6", "#eb6834", "#1baf7a", "#a9a8a2"
INK, INK2, GRID = "#1b1b1a", "#52514e", "#e4e3df"

mpl.rcParams.update({
    "figure.dpi": 110, "savefig.dpi": 110,
    "axes.edgecolor": INK2, "axes.labelcolor": INK, "text.color": INK,
    "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False,
    "axes.spines.right": False, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.8, "axes.axisbelow": True, "font.size": 10,
    "axes.titlesize": 11, "axes.titleweight": "bold", "legend.frameon": False,
})


def _title(ax, title: str, subtitle: str | None = None) -> None:
    ax.set_title(title, loc="left", pad=18 if subtitle else 8)
    if subtitle:
        ax.text(0, 1.02, subtitle, transform=ax.transAxes, fontsize=9, color=INK2)


def model_ladder():
    """Horizontal bars: R² of each model, best at the top, baseline marked."""
    t = results.model_ladder().iloc[::-1]
    base = float(t.loc[t["inputs"] == "calendar only", "r2"].iloc[0])
    fig, ax = plt.subplots(figsize=(8.6, 4.0))
    colors = [BLUE if "the model)" in m else GREY for m in t["model"]]
    ax.barh(t["model"], t["r2"], color=colors, height=0.6)
    for y, v in enumerate(t["r2"]):
        ax.text(v + 0.004, y, f"{v:.3f}", va="center", fontsize=9, color=INK)
    ax.axvline(base, color=ORANGE, lw=1.5, ls="--")
    ax.text(base + 0.002, -0.75, "date-only baseline", color=ORANGE, fontsize=9, va="bottom")
    ax.set_xlim(0.6, 0.94)
    ax.set_xlabel("R² on held-out field campaigns (higher is better)")
    ax.grid(axis="y", visible=False)
    _title(ax, "How well each model predicts ground leaf area",
           "Ridge regression, 5-fold cross-validation grouped by field campaign")
    fig.tight_layout()
    return fig


def predicted_vs_measured():
    """Scatter of out-of-fold predictions against the ground value."""
    p = results.predictions()
    fig, ax = plt.subplots(figsize=(5.6, 5.2))
    ax.scatter(p["lai"], p["predicted_lai"], s=7, alpha=0.3, color=BLUE, edgecolors="none")
    lim = [0, float(max(p["lai"].max(), p["predicted_lai"].max())) * 1.03]
    ax.plot(lim, lim, color=INK2, lw=1, ls="--")
    ax.text(lim[1] * 0.97, lim[1] * 0.92, "perfect", color=INK2, fontsize=9, ha="right")
    ax.set_xlim(lim); ax.set_ylim(lim)
    ax.set_xlabel("Measured leaf area index (ground)")
    ax.set_ylabel("Predicted leaf area index (satellite model)")
    _title(ax, "Predicted vs measured", f"{len(p):,} pairs, each predicted without seeing its own campaign")
    fig.tight_layout()
    return fig


def skill_by_season():
    """Grouped bars: within-season R², with and without plot offsets."""
    t = results.skill_by_season()
    x = np.arange(len(t))
    fig, ax = plt.subplots(figsize=(8.0, 3.8))
    for off, col, colour in [(-0.18, "satellite + date", GREY),
                             (0.18, "satellite + date + plot offset", BLUE)]:
        ax.bar(x + off, t[col], width=0.34, color=colour, label=col)
        for xi, v in zip(x + off, t[col]):
            ax.text(xi, max(v, 0) + 0.015, f"{v:.2f}", ha="center", fontsize=8.5)
    ax.set_xticks(x, t["season"])
    ax.axhline(0, color=INK2, lw=0.8)
    ax.set_ylabel("R² within the season")
    ax.legend(loc="upper right")
    ax.grid(axis="x", visible=False)
    _title(ax, "Skill inside each season",
           "Same predictions as the main model, scored one season at a time")
    fig.tight_layout()
    return fig


def forecast_by_horizon():
    """Lines: R² against days ahead for each way of forecasting."""
    t = results.forecast_by_horizon()
    fig, ax = plt.subplots(figsize=(7.4, 3.8))
    styles = [("date + plot offset", ORANGE, "--"), ("last pass carried forward", GREY, ":"),
              ("satellite + date + trend", BLUE, "-")]
    for col, colour, ls in styles:
        ax.plot(t["days_ahead"], t[col], color=colour, ls=ls, lw=2, marker="o", ms=6, label=col)
    ax.legend(loc="upper right")
    ax.set_xticks(t["days_ahead"])
    ax.set_xlim(4, 68)
    ax.set_xlabel("Days ahead")
    ax.set_ylabel("R²")
    _title(ax, "Forecasting leaf area ahead of time",
           "Each model sees only what was known that many days before the ground visit")
    fig.tight_layout()
    return fig


def mask_funnel():
    """Bars: what happened to every 30 m cell observation."""
    t = results.cloud_mask_funnel().iloc[::-1]
    fig, ax = plt.subplots(figsize=(8.0, 2.6))
    colors = [BLUE if o == "kept" else GREY for o in t["outcome"]]
    ax.barh(t["outcome"], t["percent"], color=colors, height=0.6)
    for y, (v, n) in enumerate(zip(t["percent"], t["cell_observations"])):
        ax.text(v + 0.8, y, f"{v:.1f} %  ({n:,})", va="center", fontsize=9)
    ax.set_xlim(0, 85)
    ax.set_xlabel("Share of cell observations")
    ax.grid(axis="y", visible=False)
    _title(ax, "What happened to every 30 m cell observation")
    fig.tight_layout()
    return fig


def passes_per_year():
    """Stacked bars: satellite passes per year by sensor."""
    from s1 import io as sio
    d = pd.read_csv(sio.OUT / "observation_density.csv")
    p = d.pivot_table(index="year", columns="platform", values="n_granules", aggfunc="sum").fillna(0)
    landsat = p.filter(like="L").sum(axis=1)
    sentinel = p.filter(like="S2").sum(axis=1)
    fig, ax = plt.subplots(figsize=(8.0, 3.4))
    ax.bar(p.index, landsat, color=BLUE, label="Landsat 8 and 9", width=0.7)
    ax.bar(p.index, sentinel, bottom=landsat, color=ORANGE, label="Sentinel-2", width=0.7)
    ax.set_ylabel("Passes over the plots")
    ax.legend(loc="upper left")
    ax.grid(axis="x", visible=False)
    _title(ax, "Satellite passes per year", "Harmonized Landsat Sentinel-2 (HLS v2.0), tile T18TYN")
    fig.tight_layout()
    return fig


def wood_and_leaves():
    """Lines: site mean plant area vs deciduous leaf area through the year."""
    from wp0 import io as wio
    site = pd.read_csv(wio.RAW["hf069_site"], parse_dates=["date"])
    fig, ax = plt.subplots(figsize=(7.6, 4.0))
    ax.scatter(site["doy"], site["all_mean"], s=10, color=GREY, label="what the instrument reads (plant area)")
    ax.scatter(site["doy"], site["decid_mean"], s=10, color=BLUE, label="leaves only (deciduous leaf area)")
    ax.set_xlabel("Day of year")
    ax.set_ylabel("Area index")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2)
    _title(ax, "Plant area vs leaf area through the year",
           "Harvard Forest site means, HF069 file 02")
    fig.tight_layout()
    return fig


def linearity():
    """Two scatters: ground PAI against EVI2 and against NDVI."""
    from s7 import collocate
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 3.8), sharex=True)
    for ax, measure, lab, colour in [(axes[0], "evi2", "EVI2: a straight line", BLUE),
                                     (axes[1], "ndvi", "NDVI: flattens at high leaf area", ORANGE)]:
        d = collocate.build(measure)
        ax.scatter(d["pai"], d["hls"], s=6, alpha=0.25, color=colour, edgecolors="none")
        x = np.linspace(d["pai"].min(), d["pai"].max(), 100)
        ax.plot(x, np.polyval(np.polyfit(d["pai"], d["hls"], 2), x), color=INK, lw=1.5)
        ax.set_xlabel("Ground plant area index")
        ax.set_title(lab, loc="left", fontsize=10)
    axes[0].set_ylabel("Satellite index")
    fig.tight_layout()
    return fig


def correlated_error_sweep():
    """Lines: each stream's correlation with the truth as satellite errors are allowed to correlate."""
    from s7 import tc
    t = pd.read_csv(results.S7_OUT / "triplet_evi2.csv")
    s = tc.sensitivity(t)
    fig, ax = plt.subplots(figsize=(7.4, 3.8))
    for n, colour, lab in [("ground", AQUA, "ground"), ("hls", BLUE, "Landsat + Sentinel-2"),
                           ("modis", ORANGE, "MODIS")]:
        ax.plot(100 * s["assumed_err_corr_frac"], s[f"rho2_truth_{n}"], color=colour,
                marker="o", lw=2, ms=6)
        ax.text(100 * s["assumed_err_corr_frac"].iloc[-1] + 1, s[f"rho2_truth_{n}"].iloc[-1],
                lab, fontsize=9, va="center")
    ax.axhline(1, color=INK2, ls="--", lw=1)
    ax.text(0, 1.01, "above 1 is impossible", fontsize=9, color=INK2, va="bottom")
    ax.set_xlim(-2, 52)
    ax.set_xlabel("Assumed share of the two satellites' agreement that is shared error (%)")
    ax.set_ylabel("Correlation² with the truth")
    _title(ax, "Triple collocation when the two satellites' errors are allowed to correlate")
    fig.tight_layout()
    return fig


def spring_autumn_gap():
    """Grouped bars: spring vs autumn EVI2 at the same measured leaf area."""
    t = results.spring_autumn_gap()
    x = np.arange(len(t))
    fig, ax = plt.subplots(figsize=(7.4, 3.6))
    ax.bar(x - 0.18, t["spring_evi2"], width=0.34, color=AQUA, label="spring (before 1 July)")
    ax.bar(x + 0.18, t["autumn_evi2"], width=0.34, color=ORANGE, label="autumn")
    ax.set_xticks(x, t["lai_bin"])
    ax.set_xlabel("Measured leaf area index on the ground")
    ax.set_ylabel("Mean EVI2")
    ax.legend(loc="upper left")
    ax.grid(axis="x", visible=False)
    _title(ax, "EVI2 in spring and autumn at the same measured leaf area")
    fig.tight_layout()
    return fig
