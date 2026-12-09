# Ground decline: why ground LAI falls while the satellite indices stay flat

A side investigation, not part of the main model. It explains the early-low, late-high
bias found in review step 3 ([`results.ground_satellite_drift()`](../../results/__init__.py)):
from 2015 to 2025 peak-season ground LAI falls about 0.056 per year while EVI2 and NDVI
stay flat, so the model reads low in 2015-2020 and high in 2021-2025.

## Run

```
python -m issues.ground_decline fetch   # once: two extra HF069 tables into HF_DATA_ROOT/HF069
python -m issues.ground_decline run     # prints every table, writes out/*.csv
```

Needs the main packages built first (`s8/out/pairs.csv`, `s1/out/hf365_v2_candidate.csv`),
as in [docs/recreating-the-results.md](../../docs/recreating-the-results.md).

## Inputs

| Table | Source | Used for |
|---|---|---|
| `hf069-01-lai-plot.csv` | already in the main registry | ground PAI, 1998-2025 |
| `hf069-05-litter.csv` | [HF069 litterfall](https://harvardforest.fas.harvard.edu/data/p06/hf069/hf069-05-litter.csv) | leaf litter per plot and year |
| `hf069-09-ems-trees.csv` | [HF069 EMS trees](https://harvardforest.fas.harvard.edu/data/p06/hf069/hf069-09-ems-trees.csv) | tree census: species, basal area, alive or dead |

HF069 is a living dataset; `inputs.py` records the checksums of the copies used on
2026-12-09 and warns if a fresh download differs.

## What the tables show (2015-2025 unless stated)

Functions are in [analysis.py](analysis.py). Plots are "hemlock-rich" when hemlock is over
20% of their live basal area in the 2015 census (8 plots: E5, F1, F3, G2, G5, H1, H2, H5).

1. **Half the decline is in the leafless reading** (`leaf_and_wood_trend`). Winter PAI
   (wood + evergreen needles) falls 0.024 per year (p = 0.0004); peak PAI 0.045 (p = 0.04);
   the leaf part, peak minus winter, 0.033 (p = 0.14, not significant).
2. **The decline starts in 2015** (`long_record`). Peak PAI rose 0.045 per year from 1998
   to 2014 (LAI-2000) and falls 0.050 per year from 2015 to 2025 (LAI-2200). Plot sets
   differ between the two eras, so this is a first look.
3. **The measurement looks steady** (`measurement_by_year`): the standard error per reading
   stays at 0.08 to 0.14 with no trend.
4. **The trees are standing** (`trees_by_year`). Live basal area stays near 39-41 m² over the
   census plots; hemlock basal area grows until 2020. The live-tree count falls from 631 to
   573 (2015 to 2022): small trees, since basal area holds.
5. **The leafless decline is in the hemlock-rich plots** (`group_trends`). Their winter PAI
   falls from 3.15 to 2.42 (−0.088 per year, p < 0.0001); in the other plots it is flat
   (1.40 to 1.37). Across plots, hemlock share and winter-PAI slope correlate at
   Spearman ρ = −0.49 (p = 0.004, `by_plot_correlations`). Hemlock still standing but
   holding fewer needles fits foliage loss on living trees; these data do not say why.
6. **The other plots lose peak PAI without losing leaf litter** (`group_trends`,
   `litter_by_group`). Their peak PAI falls from 4.60 to 4.25 (−0.040 per year, p = 0.047),
   while their leaf litter stays at 123 to 129 g per plot (2015, 2024, 2025), as in
   2005-2014. Less leaf would mean less litter, so this part of the decline looks more like
   a change in the ground measurement than in the canopy. Not proven: the instrument sees
   leaves and branches, the traps catch leaves only.
7. **The satellite sees the hemlock loss in winter, not in summer** (`leafless_satellite`).
   In leafless scenes, EVI2 of hemlock-rich plots minus the other plots falls 0.0032 per
   year (p = 0.02); in midsummer the difference has no trend. The summer model is trained
   on peak-season signal, where the deciduous canopy hides the hemlocks.
8. **For the model** (`by_plot`): its error grows fastest in the hemlock-rich plots (+0.071
   LAI per year against +0.033 in the rest).

## Open

1. Why the hemlocks lose foliage (no cause is in these data).
2. Whether the drop in the other plots is measurement or canopy: a question for the
   Harvard Forest team (operator, time of day, sky conditions, instrument settings since 2015).
3. Litter for 2016-2019 and 2021-2023 is not in the archive; 2020 sorted only hemlock and oak.
