# Predicting Forest Leaf Area from Satellites

## The problem

A forest's **leaf area index** (LAI) is how many square meters of leaf sit above each
square meter of ground. It drives how much carbon the forest takes in and how much water
it gives off.

Measuring it means walking to a plot with an instrument. Harvard Forest has done that at a
grid of small plots since 1998, a few times a year. Satellites pass every few days and see
the whole forest at once — but they only see color.

If the satellite's color can be turned into the ground crew's number, leaf area becomes
available every few days instead of a few times a year, and everywhere instead of at 46
points.

![Two records are cleaned apart, checked, then joined by date](figures/pipeline.svg)

*how the project fits together · 4 stages*

## The two kinds of data

**The ground measurement** comes from an optical instrument held under the canopy. It looks
up and measures how much sky is blocked. It cannot tell a leaf from a branch, so what it
really measures is *plant* area index (PAI), not leaf area index.

**The satellite measurement** is reflectance — how bright the forest is in each color band.
Leaves absorb red light and reflect infrared strongly, so the gap between those two bands
tracks greenness. Three standard combinations are the model's inputs:

- `NDVI = (NIR − red) / (NIR + red)`
- `EVI2 = 2.5 × (NIR − red) / (NIR + 2.4 × red + 1)`
- `NIRv = NDVI × NIR`

The two also do not look at the same patch of ground:

![One ground plot is a 684th of a MODIS cell](figures/footprints.svg)

*the three footprints, drawn to scale*

## Getting the ground data

The source is the Harvard Forest archive dataset **HF069**. Nothing is downloaded — the
file sits on disk and is MD5-hashed, so a later run fails loudly if it changed underneath
us.

**Why it is hashed.** If the local copy of HF069 were ever replaced — archives do revise datasets
— every number below would shift and nothing in the code would notice. The fingerprint
turns that into an error instead: `python -m wp0 verify` re-checks each input against what
the stage actually consumed, and names any file that moved.

The cleaning does four things:

- **Checks plot names against the official roster.** 55 labels appear in the raw file; only
  46 are real EMS-tower plots. The other 9 hold 122 rows between them, written to a rejects
  file rather than silently dropped.
- **Collapses duplicates.** 103 rows share a date and plot with another row. These are real
  repeat measurements, so they are averaged into one row that records how many went in.
- **Groups visits into campaigns.** Visits within 3 days of each other count as one field
  campaign. The cross-validation later splits on campaigns, not rows.
- **Renames the column.** The archive calls it LAI; the archive's own metadata says plant
  area index.

Result: **9,922 clean rows across 46 plots, 1998-04-15 to 2025-11-20, over 288 campaigns.**
Nothing from 2000 to 2004 — we read the raw file to check, and that gap is real in the
archive, not something our cleaning introduced.

**Turning PAI into LAI.** The instrument counts branches as leaves. In winter a deciduous
forest has no leaves, so whatever it reads then is the woody part. Subtract each plot's own
minimum and what remains is roughly leaf:

```
LAI = PAI − (that plot's minimum PAI, from 2015 on)
```

The minimum is taken over the LAI-2200 readings only (2015 on), the same years the model
uses, so it never comes from the older instrument. A plot nobody has measured has no
minimum, so that case is scored on PAI instead.

This is a defensible estimate, not a measurement. The foundation package ships four
variants and deliberately picks none; the model uses the per-plot subtractive one. Every
result downstream inherits that choice.

## Getting the satellite data

The published Harvard Forest satellite record stops in 2020, so we rebuilt it.

**Source.** NASA's **HLS v2.0** (Harmonized Landsat Sentinel-2) — Landsat and Sentinel-2
surface reflectance on a common 30 m grid, tile T18TYN. Seven AppEEARS point-sample
requests through NASA Earthdata, split into non-overlapping date ranges: four Landsat
bundles covering 2013–2026 and three Sentinel-2 bundles covering 2015–2026. Each uploaded
the same 95 points — the centers of the 95 pixels the 40 grid plots physically touch.
Uploading pixel *centers* rather than an area is what preserves pixel identity through a
CSV export.

**Which bands.** Red is `B04` on both satellites. Near-infrared is `B05` on Landsat but
`B8A` on Sentinel-2 — deliberately the narrow band, never the broad `B08`. The two
satellites also use the same band *names* for different physical quantities (Landsat's
`B10` is temperature in °C; Sentinel-2's `B10` is reflectance), which is why there is no
generic loop over bands anywhere in the code.

**Throwing out bad pixels.** Every observation carries a quality mask. We drop fill values,
cloud, cloud shadow, adjacent-to-cloud, snow, water, anything outside 0–1 reflectance, and
the provider's highest aerosol level.

![Cloud takes two thirds of the record; the aerosol rule takes four points](figures/quality-mask-funnel.svg)

*what survives quality masking · 5 stages*

Cloud is what costs the record. The high-aerosol rule removes a further 4 points on top of
that — but it is still right to enforce: 1,605 observations carry physically impossible
*negative* red reflectance, and 98.8% of those are flagged high-aerosol. Masking happens
**before** indices are computed, so a masked pixel produces no number rather than a wrong
one.

Aggregated from 95 pixels up to 40 plots, the rebuilt record covers **1,075 dates from
2013-04-16 to 2026-08-04**, against 261 dates in the published version.

## Checking the data

Three independent checks, none of which assume the satellite is right.

**A synthetic granule.** Testing the real pipeline would need NASA credentials and a
download every time, so the code writes its own satellite file to disk and tests against
that. It does not look realistic; it carries the defects the real files have. The main one
is the scale factor.

![The file says 3000; only the code knows it means 0.30](figures/scale-factor-trap.svg)

*the scale-factor trap · one stored number, two readings*

Reflectance is a fraction between 0 and 1, but the file stores whole numbers to save space:
0.30 is written as `3000`, and you multiply by 0.0001 to get the fraction back. That
multiplier belongs in the file's header. NASA left it out of some real HLS files — it is
item #7 on their published known-issues list, and it was never fixed.

So this pipeline never asks the header. The 0.0001 is written into the code, taken from the
documentation. And the fake file has no multiplier in its header on purpose: if anyone ever
changes the loader to read it from the file, the tests fail.

Three smaller traps are planted the same way — the true grid origin rather than a tidy
made-up one, two different markers for missing data (−9999 for reflectance, 40000 for
angles) so both decode paths run, and every cloud-mask flag that matters. The planted
values give an NDVI of exactly 0.714285…, so the test asserts a number instead of
eyeballing one.

**The cloud mask, against NASA's own decoding.** AppEEARS decodes the quality bits
independently. Ours agrees with theirs on **100.0000% of 108,949 observations**, every bit.
One discovery along the way: 236 rows are no-data, and AppEEARS decodes those as "every
flag set" rather than as missing.

**The sun angles, against physics.** The satellite reports where the sun was; we recomputed
it from astronomy. Median disagreement **+0.31°**, with only 2.8% of acquisitions off by
more than a degree.

Fifteen findings are recomputed from the files on every run, and the findings document is
rewritten with the current values. A finding that stops reproducing is marked
`Reproduces: NO` rather than dropped.

## How wrong is each measurement?

The usual way to check a satellite is to compare it against the ground and treat the ground
as correct. That catches gross errors, but it assigns *all* remaining disagreement to the
satellite — and the ground instrument here is five readings under a dark canopy at dusk.

**Triple collocation** avoids picking a winner. Each of three measurements is the truth plus
its own private error. Compare any two: the truth lines up, because it is the same truth in
both, but the errors do not, and over enough observations they cancel. So pairing any two
gives a clean read on the shared signal — and a measurement's own spread minus that shared
signal is its own error. You never need to know what the truth was.

![Nothing is called correct: each error is what one instrument does not share with the other two](figures/triple-collocation.svg)

*triple collocation · 3 instruments, no referee*

Written out, for the ground:

```
var(error_ground) = Var(ground) − Cov(ground,HLS) × Cov(ground,MODIS) / Cov(HLS,MODIS)
```

**This is the only role MODIS plays in the project** — it is the required third measurement,
not a candidate model input. And because many plots share a MODIS cell on a given date, the
effective sample size is 279 independent blocks, not 1,800; every confidence interval is
computed on blocks.

**The caveat.** Triple collocation charges each system
with everything it does not share with the other two. Look again at the footprints: every
genuine difference between what a 10-meter circle sees and what a 500-meter cell sees lands
in "ground error" by construction. So 29.5% is **disagreement with the larger footprints**,
not a verdict on the field crew's instrument. Separating the two is possible in principle
and was not done here.

**One assumption is known to be false.** The method needs the three error sources to be
independent, but Landsat and Sentinel-2 share optical physics, similar bands and similar
atmospheric correction. Rather than claim a fix, the code sweeps the unknown shared-error
fraction and reports where the answer moves: as shared error rises, estimated ground error
*falls* (0.759 to 0.481 PAI at a 20% share), and above 30% it goes negative, which is
physically impossible. That gives a hard upper bound.

**The deliverable** is a per-observation error bar on every satellite value: ±0.0145
EVI2 for Landsat, ±0.0227 for Sentinel-2. Sentinel-2 is 1.6× noisier.

## Matching ground to satellite

The ground crew visits on days of their choosing; the satellite passes on days of its own.
They rarely coincide.

![Only a fifth of pairs land on the same day; the window finds the rest](figures/pair-gaps.svg)

*how far apart the paired readings are*

Each ground reading takes the nearest satellite pass within ±3 days, and no satellite
observation is used twice. Only measurements from 2015 onward are used: the ground
instrument was replaced that year, and spanning the change would mix two calibrations.

**Result: 2,894 matched pairs, 37 plots, 92 field campaigns, 2015-07-13 to 2025-11-20.**

## Building the model

The model is **ridge regression** — a straight-line fit with a penalty that stops any one
input from dominating. The inputs are the three indices, day of year and a **plot offset**:
one learned constant per plot, entered as a 0/1 column per plot. Continuous inputs are
standardised inside each round, and the penalty is tuned inside each round on that round's
training pairs only.

**Scoring.** Four evaluations, each holding out a different thing. Every number below comes
from pairs the model never saw during training or tuning.

1. **Leave-campaign-out:** one field campaign per round, 92 rounds. Two dates from the same
   field trip are one sampling occasion and must not land on opposite sides of a split.
   This answers: a measured plot on a new date.
2. **Leave-year-out:** one calendar year per round, 11 rounds. This answers: a measured plot
   in a new year.
3. **Leave-plot-out:** one plot per round, 37 rounds. This answers: a plot whose own
   readings were not used in training. Version A trains without plot offsets. Version B
   trains with them and gives the held-out plot the average over the training plots' offsets.
4. **Leave-year-and-plot-out:** one calendar year and one fifth of the plots per round, 55
   rounds; training keeps only the other plots in the other years. This answers: a plot whose
   own readings were not used in training, on a date with no field campaign. The plots are
   split into five fixed folds rather than held out one at a time, which keeps the rounds to
   11 × 5. Versions A and B as in leave-plot-out.

| Evaluation | LAI R² | LAI RMSE | PAI R² | PAI RMSE |
|---|---|---|---|---|
| leave-campaign-out | 0.8999 | 0.406 | 0.9085 | 0.405 |
| leave-year-out | 0.8889 | 0.428 | 0.8978 | 0.429 |
| leave-plot-out, version A | 0.8483 | 0.500 | 0.8077 | 0.588 |
| leave-plot-out, version B | 0.8656 | 0.470 | 0.7961 | 0.605 |
| leave-year-and-plot-out, version A | 0.8366 | 0.519 | 0.7916 | 0.612 |
| leave-year-and-plot-out, version B | 0.8506 | 0.496 | 0.7523 | 0.667 |

Holding out a year as well as the plot costs 0.012 to 0.015 R² on LAI against leave-plot-out.
Day of year alone scores 0.7200 here, so the model still removes 42 to 47% of its squared
error.

**Other models.** Support vector regression (SVR), random forest and gradient boosting were
scored the same way, with their settings tuned inside each round
(`python -m s8 compare`, [s8/out/model_comparison.csv](../s8/out/model_comparison.csv)).
R² on LAI:

| Evaluation | Ridge | SVR | Random forest | Gradient boosting |
|---|---|---|---|---|
| leave-campaign-out | 0.8999 | **0.9057** | 0.8848 | 0.8964 |
| leave-year-out | 0.8889 | **0.8938** | 0.8790 | 0.8860 |
| leave-plot-out, version A | 0.8483 | 0.8371 | **0.8639** | 0.8614 |
| leave-plot-out, version B | 0.8656 | 0.8642 | 0.8699 | **0.8791** |
| leave-year-and-plot-out, version A | **0.8366** | 0.8185 | 0.8181 | 0.8209 |
| leave-year-and-plot-out, version B | **0.8506** | 0.8421 | 0.8213 | 0.8349 |

No model is best everywhere, and none beats ridge by more than 0.016 R² on LAI; for a plot
and year both left out, ridge is the best of the four on LAI. On PAI under leave-plot-out the
tree models beat it by up to 0.043 (random forest, version B: 0.8390 against 0.7961). Ridge is kept
because its coefficients can be read and checked; the others are reported as a comparison.

**Day-of-year inputs.** Every model gets the same four day-of-year columns: sine and cosine
of the day over one year, and over half a year (the second harmonic). A linear model draws
the seasonal curve as a weighted sum of its inputs: the first pair alone gives one symmetric
wave, and the second pair lets that wave rise fast in May, fall more slowly in autumn and stay
flat in winter. SVR and the tree models could learn that shape from the first pair alone, and
score a little lower with the second pair added (SVR 0.9101 → 0.9057, gradient boosting
0.9024 → 0.8964, leave-campaign-out, LAI); they get the same inputs anyway, so the comparison
is like for like. The raw day number is not an input: it jumps from 365 to 1 at New Year.

Rather than report one number, every run scores a whole ladder of models, so you can see
what each ingredient buys:

![The model ladder: R² for each set of inputs](figures/model-ladder.svg)

*the model ladder · what each ingredient buys · the figure predates the current scores and
calls the plot offset "plot identity"; current values (leave-campaign-out, LAI): calendar
0.7315, EVI2 0.8197, NDVI 0.8140, three indices 0.8510, indices + calendar 0.8677, plot offset
+ calendar 0.7774, indices + calendar + plot offset 0.8999, plus sun angle 0.8996*

Three results from that chart:

1. **Day of year alone reaches 72%.** In a deciduous forest leaves come and go on
   schedule, so the calendar predicts leaf area well with no satellite at all. Satellite
   skill has to be measured against this baseline, not against zero.
2. **The plot offset helps, but less than the spectra.** Added to the calendar, one learned
   constant per plot raises R² by 0.046 and the three indices raise it by 0.136. On top of
   indices and calendar, the plot offset adds a further 0.032: some plots hold more leaf than
   others, consistently.
3. **Sun angle adds nothing.** More on that below.

The chosen model is **indices + calendar + plot offset: R² 0.8999, RMSE 0.406 LAI units**
(leave-campaign-out; 95% interval 0.877 to 0.918 from 2,000 resamples of whole field
campaigns, `results.score_interval()`).

## Where the model works and where it fails

The pooled score hides a sharp seasonal split.

![Green-up is easy; at peak summer the indices stop telling leaf apart](figures/season-skill.svg)

*skill by season, with and without the plot offset*

**The model no longer leans by season.** Mean error (prediction minus ground) is −0.004 in
winter, +0.034 at green-up, −0.008 at peak, −0.018 in senescence and +0.007 late. Giving each
season its own slope on each index removes the green-up lean but lowers R² to 0.8954 (it fits
noise); a spline on EVI2 changes nothing (0.8994). Neither is used
(`results.season_bias_check()`).

**The gap between ground visit and satellite pass matters a little.** Inside each season, RMSE
rises with the gap: 0.354, 0.381, 0.404 and 0.416 LAI for 0, 1, 2 and 3 days apart, with the
seasons weighted equally (`results.error_by_days_apart_within_season()`). The pooled table
makes the 3-day row look worse than this because 57% of its pairs are in peak season.

**Weighting pairs by satellite uncertainty does not help.** Weighting each pair by 1 / its
EVI2 error variance (s7: Landsat 0.0145, Sentinel-2 0.0227) gives R² 0.8995 against 0.8999
unweighted (`results.uncertainty_weight_check()`).

**The model is excellent during green-up and weak at peak summer.** The reason is physical:
once the canopy closes, adding more leaf barely changes the reflectance — the indices
*saturate*. From above, four layers of leaf and five layers of leaf look nearly the same.

**The model reads low in the early years and high in the late ones.** Under
leave-campaign-out, RMSE is 0.376 for 2015 to 2020 and 0.434 for 2021 to 2025, and the bias
(prediction minus ground) flips from −0.12 to +0.12. The satellite is not the cause: Landsat
and Sentinel-2 show the same flip within each period. The ground is: peak-season ground LAI
falls by 0.056 per year (p = 0.0001, 25 campaigns) while EVI2 and NDVI stay flat, and the model
error grows on 31 of 37 plots. Adding a linear year term removes the bias and lifts R² from
0.8999 to 0.9103, but it assumes the decline continues, so the shipped model leaves it out.
Whether the decline is real canopy change the indices cannot see, or a change in the ground
measurement, is open (`results.skill_by_year()`, `results.skill_by_sensor()`,
`results.ground_satellite_drift()`, `results.year_term_check()`).

One more structural fact: **86.9% of the variance in leaf area is between dates**, and only
13.1% is between plots on the same date. The model is mostly doing seasonal timing, with a
modest per-plot adjustment on top.

## Forecasting ahead

The model above needs the satellite pass for the day it is predicting, so it can only fill
in dates already observed. A separate question: given everything known *h* days ago, what is
the leaf area today?

This uses a hard cutoff — only satellite observations dated on or before `today − h` are
admissible. Day-of-year is still allowed, because a calendar is legitimately known
arbitrarily far ahead. The baseline to beat is therefore **date + plot offset**: the target
date's day-of-year terms and each plot's usual level, no satellite (it scores higher than the
"date only" model above, which has no plot offsets). The harder reference is
**persistence**: run the retrieval on the last available pass and carry that value forward.

![Two months out, a wall calendar is as good as a satellite](figures/forecast-horizon.svg)

*what the satellite adds over the date and plot offset, by horizon; the figure predates the
current scores (`results.forecast_by_horizon()`): at 8 days satellite + date 0.818, date +
plot offset 0.774, last pass carried forward 0.796; at 16 days 0.777, 0.771 and 0.750*

## The sun angle question

The solar zenith angle is how far the sun sits from straight overhead. The original Harvard
Forest authors explicitly invited someone to investigate whether it biases this kind of
record. Two different questions got tangled together here, and both answers are true.

**Does sun angle help predict leaf area?** No. Adding it moves R² from 0.8999 to 0.8996,
and the 95% interval of that change, from resampling whole field campaigns, is −0.0013 to
+0.0006 (`results.score_interval()`). At a fixed latitude with a fixed overpass time, sun angle *is* the
calendar, and the model already has the calendar.

**Does sun angle bias what the satellite reads?** Enormously. At the same measured ground
leaf area, spring EVI2 runs higher than autumn EVI2 — by 0.030 to 0.101 across five
leaf-area bins (`results.spring_autumn_gap()`).

![Add the sun angle and the spring-autumn gap does not shrink, it flips sign](figures/sun-angle-flip.svg)

*the spring effect, before and after sun angle*

One caution, found while checking this for the report: the leaf-area × sun-angle interaction
is strongly significant over the full angle range (t = −12.9) but **vanishes inside the
24–40° band where spring and autumn overlap** (t = 1.5; `results.sun_angle_interaction()`). That suggests the interaction may
be an artifact of the two seasons covering different angle ranges rather than real
curvature. It needs the restricted-range version before anyone should believe it.

**What this means together:** the model works, but for a physically wrong reason. It uses
the calendar as a stand-in for illumination geometry and has no idea that is what it is
doing. At this one site that is harmless. Move to a different latitude, a different overpass
time, or a sensor whose acquisition time drifts, and the calendar shortcut breaks while a
sun-angle correction would keep working.

## What we know is weak

What this work does not establish. The largest gap is that neither reported score covers
the hard case:

![The hardest case has never been scored](figures/generalization-quadrants.svg)

*which generalization cases have a number · one is empty*

The rest:

- **The target is derived, not measured.** Everything predicts PAI-minus-plot-minimum, not
  measured leaf area. Modeling raw PAI instead gives almost identical
  error (RMSE 0.4054 against 0.4057) once the plot offset is in the model — the subtraction is
  largely absorbed by the per-plot offsets. But the target remains an estimate.
- **The satellite record covers 40 plots, not 46.** The six harvest plots were never ordered
  from AppEEARS. They are absent by omission rather than by masking, and nothing documents
  this as a deliberate scope decision.
- **The uncertainty estimate is computed and then ignored.** The per-observation error bar
  from triple collocation is written into the satellite file and loaded by the modeling code
  — and never used as a weight, a feature, or anything else. It is carried as an unused
  column.
- **One self-regenerating finding is wrong.** S1-13 reports that the high-aerosol rule costs
  55.5 points of the record. It costs 4.1. The calculation credits the rule with every
  high-aerosol pixel that was cloudy, shadowed or snow-covered anyway — 56,117 of the 60,580
  rows it counts. The conclusion survives; the magnitude does not.
- **Several code comments are stale.** Module docstrings in the reprocessing and modeling
  packages carry numbers from before the last data backfill and findings regeneration. The
  regenerated findings files and the output files agree with each other; the docstrings do
  not. The findings files are the current ones.
- **One acquisition record is incomplete.** The archived request file for the largest Landsat
  bundle (2015–2020, the entire comparison window) omits the quality mask from its layer
  list. The delivered data does contain it, so nothing is missing — but the provenance record
  does not match what arrived.

## What is not done

- **The sun-angle study itself has not been written.** The numbers in this report were
  computed for it, but no module, notebook or output file implements it. In the original
  planning document it was ranked last of five options — explicitly invited by the source
  authors and the strongest hook, but also the hardest to implement and the most likely to
  be scooped. It currently exists as analysis, not as code.
- **The light-response study is blocked.** Its code runs and its findings reproduce, but it
  concluded that six point sensors under a closed canopy measure stray sunbeams rather than
  plot-average light. That is the wrong instrument for the question, and the study stops
  there. See [`s4/`](../s4/) and its findings (`python -m s4 findings` writes `s4/FINDINGS.md`).
- **The angle study is at notebook one of several** — data loaded and quality-checked, no
  analysis yet. See [`study2/`](../study2/README.md).
- **MODIS could be extended.** Its record stops at 2020-12-26, but that is a property of how
  the data was requested, not of the product itself. Later composites exist: NASA's catalogue
  ([CMR, MCD15A2H v061](https://cmr.earthdata.nasa.gov/search/collections.json?short_name=MCD15A2H&version=061))
  lists the collection from 2002-07-04 with no end date, and has 8-day composites for this
  site's tile (h12v04) through 2025 (checked 2026-12-10). A new AppEEARS order for
  2021-2025 would cover the second half of the pairs.
