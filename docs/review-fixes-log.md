# Step log: fixes from the review of notebook 02

One entry per step, in order. Each entry: what changed, and the numbers before and after.

## Step 1: target definition (branch `fix/target-definition`)

**Changed**

- [s8/data.py](../s8/data.py) `load_ground()`: `lai = pai − pai_min`, with `pai_min` the plot's lowest
  PAI after the 2015 instrument floor. It used WP0's `lai_subtractive_fx`, whose minimum
  included the LAI-2000 years. `pai_min` is now a column in `s8/out/pairs.csv`.
- [s8/model.py](../s8/model.py) `build()`: refuses `lai` in the `new_plot` regime. `run_ladder()` skips
  that combination; `run()` scores `new_plot` on `pai` and adds `known_plot_pai` for comparison.
- [results/\_\_init\_\_.py](../results/__init__.py) `main_scores()`: row 2 (never-measured plot) is scored on `pai`;
  new row 4 is the known-plot model on `pai`. Columns `rmse_lai`/`bias_lai` renamed to
  `rmse`/`bias` (units follow the new `target` column).
- Same change carried into [s8/findings.py](../s8/findings.py), [s8/\_\_main\_\_.py](../s8/__main__.py), [notebooks/00-start-here.ipynb](../notebooks/00-start-here.ipynb),
  [tests/test_results.py](../tests/test_results.py), and the target wording in [s8/\_\_init\_\_.py](../s8/__init__.py),
  [notebooks/01-the-data.ipynb](../notebooks/01-the-data.ipynb), [docs/predicting-forest-leaf-area.md](predicting-forest-leaf-area.md).

**Rerun** (2026-12-06): full chain, recreation steps 6–14, `.venv` Python 3.12, scikit-learn 1.8.0.
Old = `af94a98` s8 code on the same wp0/s1/s7 outputs; it reproduces the documented 0.8977 / 0.8629 / 0.7211.
The new minimum moved for 20 of the 37 paired plots (median +0.21 PAI, max +0.74). Pairs unchanged: 2,894, 37 plots, 92 campaigns.

| Table | Row | Old | New |
|---|---|---|---|
| `main_scores` | Known plot, new date (LAI) | R² 0.8977, RMSE 0.4111 | R² 0.8972, RMSE 0.4112 |
| | Never-measured plot | R² 0.8629, RMSE 0.4760 (LAI) | R² 0.8078, RMSE 0.5877 (PAI) |
| | Date only (LAI) | R² 0.7211, RMSE 0.6790 | R² 0.7236, RMSE 0.6743 |
| | Known plot, new date (PAI), new row | — | R² 0.9058, RMSE 0.4114 |
| `model_ladder` | the model | 0.8977 | 0.8972 |
| | + sun angle | 0.8971 | 0.8966 |
| | satellite + date | 0.8620 | 0.8639 |
| | EVI2 + NDVI + NIRv | 0.8452 | 0.8498 |
| | EVI2 only | 0.8224 | 0.8189 |
| | NDVI only | 0.7972 | 0.8119 |
| | date + which plot | 0.7714 | 0.7704 |
| | date only | 0.7211 | 0.7236 |
| `random_forest_check` | ridge / forest | 0.8977 / 0.8786 | 0.8972 / 0.8787 |
| `error_by_days_apart` | R² at 0/1/2/3 days | 0.893 / 0.893 / 0.894 / 0.890 | 0.893 / 0.891 / 0.894 / 0.889 |
| `rejected_inputs` | sun angle | 0.8977 → 0.8971 (−0.0006) | 0.8972 → 0.8966 (−0.0006) |
| | MODIS (1,393 pairs) | 0.9347 → 0.9351 (+0.0004) | 0.9349 → 0.9353 (+0.0004) |
| `forecast_by_horizon` | 8 d: date / carried / sat+date / +trend | 0.7762 / 0.7850 / 0.8172 / 0.8251 | 0.7752 / 0.7840 / 0.8164 / 0.8243 |
| | 16 d | 0.7707 / 0.7475 / 0.7796 / 0.7851 | 0.7696 / 0.7464 / 0.7786 / 0.7842 |
| | 32 d | 0.7755 / 0.7384 / 0.7746 / 0.7858 | 0.7741 / 0.7369 / 0.7732 / 0.7845 |
| | 64 d | 0.7784 / 0.7272 / 0.7791 / 0.7793 | 0.7771 / 0.7257 / 0.7778 / 0.7780 |

[tests/test_results.py](../tests/test_results.py) updated to the new `main_scores`; 5 of 5 pass.

## New step (not in the review's nine steps): three evaluations, both targets, plot offsets (branch `eval-redesign`)

**Terms**

1. **plot offset:** one 0/1 input column per plot; ridge learns one coefficient per column, added to every prediction for that plot. Was "plot id", "plot identity", "which plot", "plot dummies".
2. **round:** one fit that hides some pairs, trains on the rest and predicts the hidden ones. Scores pool all rounds.
3. **leave-campaign-out** (was `known_plot`): hide 1 field campaign per round (92 rounds; was 5 folds of about 18). Blocks of 2 and 3 adjacent campaigns are also reported.
4. **leave-year-out** (new): hide 1 calendar year per round (11 rounds).
5. **leave-plot-out** (was `new_plot`): hide 1 plot per round (37 rounds; was 5 folds of about 7 plots).
   1. Version A: trained without plot offsets.
   2. Version B: trained with the other plots' offsets; the held-out plot gets their average.
   3. LAI: predicted PAI minus the average lowest PAI of the training plots, scored against the held-out plot's actual LAI.

**Changed**

1. [s8/model.py](../s8/model.py): `groups_for()`, `rounds()`, `evaluate()`; `build()` takes an evaluation and a campaign block size; `cross_validate()` runs one round per group, versions A/B, LAI for leave-plot-out, optional exclusion of pixel-sharing neighbours; scores add mean absolute error and Pearson r. `bias` is now prediction minus truth (was truth minus prediction).
2. [s8/data.py](../s8/data.py): `pixel_neighbours()`; `pair_pixels()` writes `s8/out/pair_pixels.csv` (one row per pair and covering pixel: share of the plot, mask result, index values); `pairs.csv` gains `n_pixels_touched`, `n_pixels_usable`.
3. [results/\_\_init\_\_.py](../results/__init__.py): `main_scores()` is now 14 rows (3 evaluations x LAI/PAI, model and date-only baseline); new `campaign_block_check()`, `shared_pixels()`, `shared_pixel_check()`, `pair_pixel_coverage()`; every refit uses one campaign per round.
4. Renamed everywhere: [s8/findings.py](../s8/findings.py), [s8/forecast.py](../s8/forecast.py), [s8/\_\_main\_\_.py](../s8/__main__.py), [s8/\_\_init\_\_.py](../s8/__init__.py), [results/charts.py](../results/charts.py), notebooks 00, 02, 04 and `s8/S8_GroundLAI.ipynb` (code cells).
5. [tests/test_results.py](../tests/test_results.py): new numbers; 6 of 6 pass.

**Numbers** (old = after step 1, 5 folds; new = one group per round)

| Table | Row | Old | New |
|---|---|---|---|
| `main_scores` | leave-campaign-out, model, LAI | R² 0.8972, RMSE 0.4112 | R² 0.8955, RMSE 0.4146, r 0.9463 |
| | leave-campaign-out, model, PAI | R² 0.9058, RMSE 0.4114 | R² 0.9043, RMSE 0.4148, r 0.9509 |
| | leave-year-out, model, LAI / PAI | — | R² 0.8847 / 0.8943, RMSE 0.4356 / 0.4358 |
| | leave-plot-out A, LAI | — (not scorable before) | R² 0.8514, RMSE 0.4945, r 0.9228 |
| | leave-plot-out A, PAI | R² 0.8078, RMSE 0.5877 | R² 0.8017, RMSE 0.5968, r 0.8954 |
| | leave-plot-out B, LAI / PAI | — | R² 0.8618 / 0.7706, RMSE 0.4768 / 0.6421 |
| | date only, leave-campaign-out, LAI | R² 0.7236, RMSE 0.6743 | R² 0.7176, RMSE 0.6816 |
| | date only, leave-year-out / leave-plot-out, LAI | — | R² 0.7162 / 0.7363 |
| `campaign_block_check` | 1 / 2 / 3 campaigns / 1 year, LAI R² | — | 0.8955 / 0.8945 / 0.8929 / 0.8847 |
| `shared_pixel_check` | A, LAI R², neighbours in / out of training | — | 0.8514 / 0.8510 |
| | B, LAI R², neighbours in / out | — | 0.8618 / 0.8613 |
| `model_ladder` (LAI, leave-campaign-out) | the model | 0.8972 | 0.8955 |
| | + sun angle | 0.8966 | 0.8956 |
| | satellite + date | 0.8639 | 0.8623 |
| | EVI2 + NDVI + NIRv | 0.8498 | 0.8511 |
| | EVI2 only | 0.8189 | 0.8195 |
| | NDVI only | 0.8119 | 0.8138 |
| | date + plot offset | 0.7704 | 0.7653 |
| | date only | 0.7236 | 0.7176 |
| `random_forest_check` | ridge / forest | 0.8972 / 0.8787 | 0.8955 / 0.8874 |
| `error_by_days_apart` | R² at 0/1/2/3 days | 0.893 / 0.891 / 0.894 / 0.889 | 0.892 / 0.893 / 0.887 / 0.890 |
| `rejected_inputs` | sun angle | −0.0006 | +0.0001 |
| | MODIS (1,393 pairs) | 0.9349 → 0.9353 (+0.0004) | 0.9369 → 0.9354 (−0.0015) |
| `forecast_by_horizon` | 8 d: date / carried / sat+date / +trend | 0.7752 / 0.7840 / 0.8164 / 0.8243 | 0.7759 / 0.7977 / 0.8221 / 0.8239 |
| | 16 d | 0.7696 / 0.7464 / 0.7786 / 0.7842 | 0.7726 / 0.7471 / 0.7797 / 0.7810 |
| | 32 d | 0.7741 / 0.7369 / 0.7732 / 0.7845 | 0.7752 / 0.7356 / 0.7750 / 0.7779 |
| | 64 d | 0.7771 / 0.7257 / 0.7778 / 0.7780 | 0.7762 / 0.7232 / 0.7769 / 0.7759 |

Pixel coverage of the 2,894 pairs: 605 plots covered by 1 pixel, 1,141 by 2, 347 by 3, 801 by 4; in 2,874 pairs every covering pixel is usable, in 20 between half and almost all of the plot is. 8 pixels cover two plots each (`results.shared_pixels()`).

## Review step 2: model fitting (branch `model-fitting`)

**Changed**

1. [s8/model.py](../s8/model.py): every model is a pipeline. Index and date columns are standardised on each round's training pairs; plot-offset columns pass through as 0/1. Settings are tuned inside each round on its training pairs only (inner 5-fold split grouped like the round). Ridge `alpha` was fixed at 1.0 on unscaled inputs; it is now chosen from 0.001-10,000. Version B of leave-plot-out averages the predictions over every training plot's offset (identical to adding the average offset for ridge; works for any regressor).
2. `compare_models()` and `python -m s8 compare`: ridge, support vector regression (RBF), random forest and gradient boosting, in every evaluation, on LAI and PAI. Writes `s8/out/model_comparison.csv` case by case and resumes if interrupted (about 50 minutes on 32 cores with the wider ranges). Not part of `python -m s8 run`.
3. One source for random-forest numbers: `results.random_forest_check()` and finding S8-06 read `model_comparison.csv` instead of each refitting their own forest.
4. `coefficients.csv` holds coefficients on standardised inputs.
5. [tests/test_results.py](../tests/test_results.py): new numbers, and a check that the comparison has all 32 cases; 7 of 7 pass. Notebooks 00, 02 and 04 run; 11 of 11 findings reproduce.

**Numbers: ridge, before (alpha 1, unscaled) and after (scaled, alpha tuned per round)**

| Table | Row | Before | After |
|---|---|---|---|
| `main_scores` | leave-campaign-out, LAI / PAI | 0.8955 / 0.9043 | 0.8956 / 0.9048 |
| | leave-year-out, LAI / PAI | 0.8847 / 0.8943 | 0.8856 / 0.8952 |
| | leave-plot-out A, LAI / PAI | 0.8514 / 0.8017 | 0.8465 / 0.8075 |
| | leave-plot-out B, LAI / PAI | 0.8618 / 0.7706 | 0.8622 / 0.7931 |
| | date only, leave-campaign-out, LAI | 0.7176 | 0.7186 |
| `campaign_block_check` LAI | 1 / 2 / 3 campaigns / 1 year | 0.8955 / 0.8945 / 0.8929 / 0.8847 | 0.8956 / 0.8949 / 0.8925 / 0.8856 |
| `shared_pixel_check` LAI | A in / out; B in / out | 0.8514 / 0.8510; 0.8618 / 0.8613 | 0.8465 / 0.8460; 0.8622 / 0.8617 |
| `model_ladder` (LAI) | the model / + sun angle / satellite + date | 0.8955 / 0.8956 / 0.8623 | 0.8956 / 0.8963 / 0.8614 |
| | indices / EVI2 / NDVI | 0.8511 / 0.8195 / 0.8138 | 0.8510 / 0.8197 / 0.8140 |
| | date + plot offset / date only | 0.7653 / 0.7176 | 0.7636 / 0.7186 |
| `rejected_inputs` | sun angle | +0.0001 | +0.0007 |
| | MODIS (1,393 pairs) | −0.0015 | −0.0015 |
| `forecast_by_horizon` | 8 d: date / carried / sat+date / +trend | 0.7759 / 0.7977 / 0.8221 / 0.8239 | 0.7759 / 0.7977 / 0.8218 / 0.8267 |
| | 16 d | 0.7726 / 0.7471 / 0.7797 / 0.7810 | 0.7726 / 0.7489 / 0.7795 / 0.7839 |
| | 32 d | 0.7752 / 0.7356 / 0.7750 / 0.7779 | 0.7752 / 0.7299 / 0.7715 / 0.7756 |
| | 64 d | 0.7762 / 0.7232 / 0.7769 / 0.7759 | 0.7762 / 0.7302 / 0.7841 / 0.7736 |
| `skill_by_season` (sat + date / + plot offset) | peak | 0.2084 / 0.4833 | 0.2026 / 0.4718 |
| `random_forest_check` | ridge / forest | 0.8955 / 0.8874 (forest untuned) | 0.8956 / 0.8863 (both tuned) |

**Model comparison, R² (RMSE), settings tuned per round** (`results.model_comparison()`)

First run with narrow search ranges, then rerun with wider ranges because most chosen settings sat on a range edge.

| Model | Setting | Narrow range | Wide range |
|---|---|---|---|
| Ridge | alpha | 0.001 to 1000 | 0.001 to 10,000 |
| SVR | C | 1, 3, 10, 30 | 0.1, 0.3, 1, 3, 10, 30 |
| SVR | epsilon | 0.05, 0.2 | 0.05, 0.1, 0.2, 0.4, 0.8 |
| Random forest | min_samples_leaf | 1, 5, 20 | 1, 3, 10 (1 is the smallest allowed) |
| Random forest | max_features | 0.5, 1.0 | 0.33, 0.5, 1.0 |
| Gradient boosting | learning_rate | 0.05, 0.1 | 0.01, 0.02, 0.05, 0.1 |
| Gradient boosting | max_leaf_nodes | 15, 31 | 4, 8, 15, 31 |

| Evaluation | Target | Ridge | SVR narrow → wide | Random forest narrow → wide | Gradient boosting narrow → wide |
|---|---|---|---|---|---|
| leave-campaign-out | LAI | 0.8956 (0.414) | 0.9108 → **0.9101 (0.385)** | 0.8856 → 0.8863 (0.432) | 0.8949 → 0.9024 (0.401) |
| | PAI | 0.9048 (0.414) | 0.9172 → **0.9171 (0.386)** | 0.8872 → 0.8872 (0.450) | 0.8978 → 0.9068 (0.409) |
| leave-year-out | LAI | 0.8856 (0.434) | 0.8976 → **0.8979 (0.410)** | 0.8772 → 0.8764 (0.451) | 0.8857 → 0.8886 (0.428) |
| | PAI | 0.8952 (0.434) | 0.9061 → **0.9053 (0.412)** | 0.8776 → 0.8776 (0.469) | 0.8899 → 0.8937 (0.437) |
| leave-plot-out A | LAI | 0.8465 (0.502) | 0.8403 → 0.8395 (0.514) | 0.8562 → **0.8606 (0.479)** | 0.8560 → 0.8599 (0.480) |
| | PAI | 0.8075 (0.588) | 0.8184 → 0.8180 (0.572) | 0.8363 → 0.8355 (0.544) | 0.8383 → **0.8368 (0.541)** |
| leave-plot-out B | LAI | 0.8622 (0.476) | 0.8698 → 0.8646 (0.472) | 0.8670 → 0.8693 (0.464) | 0.8882 → **0.8762 (0.451)** |
| | PAI | 0.7931 (0.610) | 0.7882 → 0.8015 (0.597) | 0.8386 → **0.8385 (0.539)** | 0.8276 → 0.8285 (0.555) |

Ridge did not change: its chosen alpha was never 10,000. The other models moved by at most 0.012 R² and the winner of each row is unchanged. Some settings still sit on a range edge (SVR C = 0.1 with epsilon = 0.05 in version B, C = 30 in version A; gradient boosting max_leaf_nodes = 4, and learning_rate = 0.01 in version B), but widening moved scores by about 0.01 at most, so the ranking is settled enough for the decision below.

**Decision (user):** ship ridge, for simplicity and readable coefficients; report SVR, random forest and gradient boosting as a comparison. None beats ridge by more than 0.015 R² on LAI; on PAI under leave-plot-out the tree models beat it by up to 0.045 (random forest, version B: 0.8385 against 0.7931).

**Docs updated to the current numbers:** README, docs/predicting-forest-leaf-area.md (scoring section rewritten for the three evaluations, model comparison table added, plot-offset claim corrected: added to the calendar it gives +0.045 R² against +0.143 for the indices), docs/recreating-the-results.md (`python -m s8 compare` added), s8/__init__.py, notebooks 00, 02 and 04 (markdown and saved outputs). docs/figures/model-ladder.svg still shows the old scores and the name "plot identity"; it has no generator in the repo.

## Review step 3: scores by year and by satellite sensor (branch `scores-by-year-sensor`)

**Question.** The model fitted and scored on pairs up to 2020-12-26 (the MODIS subset, `results.rejected_inputs`) gave R² 0.9370, against 0.8956 on all pairs (before review step 2: 0.9347 against 0.8977). Why are the later years worse?

**Changed**

1. [s8/model.py](../s8/model.py): `predictions()` (each pair's prediction from the round that hid it, with season, period and decimal year) and `skill_by()` (scores within groups, plus target spread, peak-season share, Sentinel-2 share, mean days apart). Season bounds are module constants `SEASON_BINS` and `SEASON_LABELS`; `PERIOD_SPLIT` = 2020-12-26.
2. [results/__init__.py](../results/__init__.py): `skill_by_period()`, `skill_by_year()`, `skill_by_sensor()`, `ground_satellite_drift()`, `year_term_check()`.
3. Notebook 02 §2.4: new subsection "Scores by year and by satellite"; §2.3 heading now "Three evaluations, three questions".
4. docs/predicting-forest-leaf-area.md: paragraph on the early-low, late-high bias.
5. tests/test_results.py: `test_scores_by_year_and_sensor`; 8 of 8 pass. 11 of 11 s8 findings reproduce.

**Numbers** (chosen ridge model, leave-campaign-out, LAI; bias = prediction − ground)

| Group | Pairs | R² | RMSE | Bias | LAI spread (SD) | Peak-season share |
|---|---|---|---|---|---|---|
| 2015 to 2020 | 1,459 | 0.9255 | 0.377 | −0.119 | 1.38 | 0.33 |
| 2021 to 2025 | 1,435 | 0.8501 | 0.449 | +0.117 | 1.16 | 0.21 |
| 2015 to 2020, Landsat | 882 | 0.9349 | 0.363 | −0.122 | 1.42 | 0.30 |
| 2015 to 2020, Sentinel-2 | 577 | 0.9072 | 0.398 | −0.114 | 1.31 | 0.39 |
| 2021 to 2025, Landsat | 664 | 0.8720 | 0.432 | +0.135 | 1.21 | 0.25 |
| 2021 to 2025, Sentinel-2 | 771 | 0.8278 | 0.463 | +0.102 | 1.12 | 0.18 |

| Slope per year, one mean per campaign | Slope | p |
|---|---|---|
| model error, all seasons | +0.042 | <0.0001 |
| ground LAI, peak season | −0.056 | 0.0001 |
| EVI2, peak season | −0.002 | 0.56 |
| NDVI, peak season | −0.001 | 0.42 |
| model prediction, peak season | −0.010 | 0.50 |

Model error grows over time on 31 of 37 plots.

| What-if: chosen model + linear year term | All years R² | 2015-2020 RMSE / bias | 2021-2025 RMSE / bias |
|---|---|---|---|
| leave-campaign-out, chosen model | 0.8956 | 0.377 / −0.119 | 0.449 / +0.117 |
| leave-campaign-out, + year term | 0.9064 | 0.366 / −0.001 | 0.418 / −0.004 |
| leave-year-out, chosen model | 0.8856 | 0.389 / −0.129 | 0.475 / +0.144 |
| leave-year-out, + year term | 0.8983 | 0.374 / +0.003 | 0.442 / +0.039 |

**Conclusions**

1. The drop after 2020 is a drift between ground and satellite, not a sensor effect: within each period Landsat and Sentinel-2 have the same bias, and both flip sign.
2. Ground peak LAI falls about 0.056 per year; the indices are flat. A model fitted to all years therefore reads low early and high late.
3. Sentinel-2 has about 0.03 to 0.04 higher RMSE than Landsat in both periods.
4. With the bias removed, 2021 to 2025 still has higher RMSE (0.418 against 0.366), in line with its smaller LAI spread and fewer peak-season pairs.
5. Not decided: whether to add a year term (it assumes the decline continues), and whether the decline is canopy change or a change in the ground measurement.

## New step (not in the review's nine steps): why ground LAI falls (branch `scores-by-year-sensor`, folder `issues/ground_decline/`)

**Question.** Review step 3 found peak ground LAI falling about 0.056 per year from 2015 while EVI2 and NDVI stay flat. Where is the decline, and is it the canopy or the measurement?

**Changed**

1. New side package [issues/ground_decline/](../issues/ground_decline/README.md), separate from the main packages: `inputs.py` (two extra HF069 tables, litterfall and tree census, with download URLs and checksums), `analysis.py` (ten tables), `python -m issues.ground_decline fetch|check|run`. Writes only to its own `out/`.
2. [tests/test_ground_decline.py](../tests/test_ground_decline.py): 3 tests; 11 of 11 pass in total.
3. README: one paragraph pointing to `issues/`.

**Numbers** (2015-2025; hemlock-rich = hemlock over 20% of live basal area in the 2015 census, 8 plots)

| Quantity | Hemlock-rich | Other plots |
|---|---|---|
| Winter PAI, 2015-16 → 2024-25 | 3.15 → 2.42 (−0.088/yr, p < 0.0001) | 1.40 → 1.37 (−0.005/yr, p = 0.31) |
| Peak PAI, 2015-16 → 2024-25 | 5.26 → 4.85 (−0.074/yr, p = 0.016) | 4.60 → 4.25 (−0.040/yr, p = 0.047) |
| Leaf litter per plot, 2015 → 2024 / 2025 | 98.7 → 95.7 / 108.0 g | 123.4 → 129.4 / 127.6 g |
| Model error slope (prediction − ground) | +0.071 LAI/yr | +0.033 LAI/yr |
| Leafless-scene EVI2, hemlock-rich minus other | −0.0032/yr (p = 0.02) | |

All plots: winter PAI −0.024/yr (p = 0.0004), peak −0.045/yr (p = 0.04), leaf part −0.033/yr (p = 0.14). Peak PAI rose 0.045/yr in 1998-2014 (LAI-2000) and falls 0.050/yr in 2015-2025 (LAI-2200). Live basal area steady; hemlock basal area grows to 2020.

**Conclusions**

1. Hemlock-rich plots: foliage loss on standing hemlocks; seen by the satellite in leafless scenes, hidden in summer.
2. Other plots: peak PAI falls while leaf litter does not; points to the ground measurement, not proven. Question sent to Harvard Forest.

## New step (not in the review's nine steps): day-of-year inputs (branch `paper`)

**Question.** The day-of-year inputs were sin, cos and the raw day number *d*. The raw day jumps from 365 to 1 at New Year and can only tilt the seasonal curve. Is there a better encoding, and should every model get the same one?

**Changed**

1. [s8/data.py](../s8/data.py) `add_features()`: new columns `sin2_doy`, `cos2_doy` (sine and cosine over half a year, the second harmonic).
2. [s8/model.py](../s8/model.py): `CALENDAR = ["sin_doy", "cos_doy", "sin2_doy", "cos2_doy"]`, the same for every regressor; `doy` is no longer an input. `compare_models()` builds its inputs from `SPECTRAL + CALENDAR`.
3. [s8/forecast.py](../s8/forecast.py): the references use `CALENDAR`; persistence uses the same four terms of the last pass's date.
4. [results/\_\_init\_\_.py](../results/__init__.py): docstrings of `skill_over_calendar()` and `model_comparison()`.
5. Tests, README, write-up, recreating guide, `s8` docstring, paper: new numbers. Notebooks 00, 02, 04 re-executed.

**Numbers** (LAI R²; before: sin, cos, *d*; after: sin, cos, second harmonic)

| Model | Leave-campaign-out | Leave-year-out | Leave-plot-out A | Leave-plot-out B |
|---|---|---|---|---|
| Ridge (chosen) | 0.8956 → 0.8999 | 0.8856 → 0.8889 | 0.8465 → 0.8483 | 0.8622 → 0.8656 |
| SVR | 0.9101 → 0.9057 | 0.8979 → 0.8938 | 0.8395 → 0.8371 | 0.8646 → 0.8642 |
| Random forest | 0.8863 → 0.8848 | 0.8764 → 0.8790 | 0.8606 → 0.8639 | 0.8693 → 0.8699 |
| Gradient boosting | 0.9024 → 0.8964 | 0.8886 → 0.8860 | 0.8599 → 0.8614 | 0.8762 → 0.8791 |
| Day of year only (ridge) | 0.7186 → 0.7315 | 0.7149 → 0.7309 | 0.7364 → 0.7435 | |

Other moves: error removed over day of year only, leave-campaign-out, 0.629 → 0.627; RMSE / bias 2015-2020 0.377 / −0.119 → 0.376 / −0.116, 2021-2025 0.449 / +0.117 → 0.434 / +0.119; with a year term 0.9064 → 0.9103; peak-season R² 0.47 → 0.45. 11 of 11 findings, 12 of 12 tests pass.

**Conclusions**

1. Ridge gains 0.002 to 0.004 everywhere: a linear model can only draw the seasonal shape its inputs allow, and the second harmonic lets it rise fast in May and stay flat in winter.
2. SVR and gradient boosting lose up to 0.006: they could already learn the shape from sin and cos, and the extra columns add noise. They get the same inputs anyway, so the comparison is like for like.
3. The gap between ridge and the best other model shrinks; ridge stays the chosen model.

## Step 4: a plot left out of training, on a date with no field campaign (branch `review-step-4`)

**Changed**

1. [s8/model.py](../s8/model.py): new evaluation `leave_year_and_plot_out`. Plots are split into 5 fixed folds (seeded shuffle); each round tests one fold in one year and trains only on the other folds in the other years (55 rounds). Inner tuning is grouped by year. Versions A and B and the LAI rule as in `leave_plot_out` (`PLOT_HELD_OUT`). Added to `EVALUATIONS`, `CASES` and the run summary.
2. [results/\_\_init\_\_.py](../results/__init__.py): `main_scores()` and `skill_over_calendar()` report it.
3. `python -m s8 compare` ran the 16 new cases (48 rows).

**Numbers** (R²)

| Target, version | Ridge | SVR | Random forest | Gradient boosting | Leave-plot-out, ridge |
|---|---|---|---|---|---|
| LAI, A | **0.8366** | 0.8185 | 0.8181 | 0.8209 | 0.8483 |
| LAI, B | **0.8506** | 0.8421 | 0.8213 | 0.8349 | 0.8656 |
| PAI, A | **0.7916** | 0.7823 | 0.7805 | 0.7803 | 0.8077 |
| PAI, B | 0.7523 | 0.7594 | **0.7834** | 0.7734 | 0.7961 |

Day of year only (ridge): LAI 0.7200, PAI 0.6435.

**Conclusions**

1. Holding out the year as well as the plot costs 0.012 to 0.015 R² on LAI; the model still removes 42 to 47% of the day-of-year model's squared error.
2. Ridge is the best of the four on LAI for this question.

## Step 5: labels and docs

**Changed**

1. The forecast's no-satellite reference includes plot offsets; it is now named "date + plot offset" ([results/\_\_init\_\_.py](../results/__init__.py) `forecast_by_horizon()`, [results/charts.py](../results/charts.py), [s8/forecast.py](../s8/forecast.py), finding S8-10, the write-up, notebook 02 §2.7).
2. Notebook 02's intro names the files beyond `s8/out/pairs.csv` that §2.1, §2.6 and §2.7 read.
3. Random forest against ridge: already one source since step 2 (`results.random_forest_check()`).
4. Counts in [s8/data.py](../s8/data.py) and [s8/\_\_init\_\_.py](../s8/__init__.py) recomputed.

| Quantity | Old text | Now |
|---|---|---|
| Same-day pairs | 17 | 580 |
| Pairs within ±8 days | 4,378 | 3,986 |
| Cost of ±3 days instead of ±8 | 30% | 27% (2,894 pairs) |
| R² gain of ±3 over ±8 | +0.019 | +0.024 (0.8755 → 0.8999) |
| Extra pairs without the 2015 floor | 392 | 155 |
| LAI variance between plots on the same date | 14% / 13.2% | 13.1% |

## Step 6: notebook analysis gaps

**Changed**

1. `results.error_by_days_apart_within_season()` and notebook 02 §2.4: RMSE by days apart inside each season.
2. `results.season_bias_check()` and notebook 02 §2.4: the model against index × season terms and a spline on EVI2.
3. Notebook 02 §2.7: read each horizon's row on its own; the satellite adds nothing beyond 16 days.

**Numbers**

| Days apart | 0 | 1 | 2 | 3 |
|---|---|---|---|---|
| RMSE, pooled | 0.383 | 0.401 | 0.403 | 0.435 |
| RMSE, seasons weighted equally | 0.354 | 0.381 | 0.404 | 0.416 |

| Version | R² | Bias winter | Green-up | Peak | Senescence | Late |
|---|---|---|---|---|---|---|
| The model | 0.8999 | −0.004 | +0.034 | −0.008 | −0.018 | +0.007 |
| + index × season | 0.8954 | −0.004 | +0.005 | +0.005 | +0.005 | −0.006 |
| + spline on EVI2 | 0.8994 | −0.013 | +0.035 | −0.009 | −0.014 | +0.009 |

**Conclusions**

1. The gap between visit and pass matters at every step, not only at 3 days; the pooled 3-day jump is partly season mix.
2. The lean by season the review saw (winter −0.10, green-up +0.09) is gone since steps 2 and the day-of-year change. Neither remedy is adopted.

## Step 7: cleanup

1. `results.skill_by_season()` computes `season_skill()` once.
2. Notebook 02: duplicate import removed.
3. New [pyproject.toml](../pyproject.toml); `python -m pip install -e . --no-deps` (in `.venv`) replaces the `sys.path` line in the five notebooks. Setup in [recreating-the-results.md](recreating-the-results.md) step 1.

## Step 8: generated outputs that are git-tracked

1. nbstripout in [requirements.txt](../requirements.txt); [.gitattributes](../.gitattributes) applies it to the ten notebooks (`archive/` left as is). `python -m nbstripout --install` registers the filter per clone.
2. `*/FINDINGS.md` untracked and ignored; links to them replaced by the command that writes them.
3. `docs/figures/*.svg` stay tracked (no generator).

## Step 9: carried over from the docs

**Changed**

1. `python -m s1 extract` (masking, plot aggregation, comparison tables) and `python -m s1 export` (archive tables). Rerun with `python -m s7 run` between them: `s1/out/hf365_v2_candidate.csv` is byte-identical (md5 17ab6ff2…).
2. `results.uncertainty_weight_check()` and notebook 03: weight = 1 / `evi2_sd_tc`²; `s8.model.cross_validate()` takes an optional `weight`.
3. Notebook 04 §4.3: every row resolved. The write-up quotes the code. New `results.score_interval()` for the bootstrap interval.
4. MODIS MCD15A2H v061 continues after 2020 (NASA CMR, checked 2026-12-10: collection from 2002-07-04 with no end date; 8-day composites on tile h12v04 through 2025). The 2020-12-26 end was the order's.

**Numbers**

| Report number | Old | From code |
|---|---|---|
| Spring − autumn EVI2 gap | 0.029 to 0.110 | 0.030 to 0.101 |
| Interaction t, all angles / 24–40° | −15.0 / 0.34 | −12.9 / 1.5 |
| R² 95% interval | 0.875 to 0.914 | 0.877 to 0.918 |
| R² change from sun angle, 95% interval | (none) | −0.0013 to +0.0006 |
| Weighted by satellite uncertainty: R² / RMSE | (none) | 0.8995 / 0.4066, against 0.8999 / 0.4057 |

**Conclusions**

1. Uncertainty weights do not help; the model stays unweighted.
2. A MODIS order for 2021-2025 would cover the second half of the pairs.
